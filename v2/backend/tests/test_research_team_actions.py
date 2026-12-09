from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_actions as actions, research_team_round
from app.research_lab import team_description_plan as bridge, team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_workspace
from test_research_lab_data_registration import commit, e
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def saved_round(e, step, fixed=False, no_pattern=False):
    project = e.f.create(bridge.REGISTERED_QUESTION if fixed else 'Which measurements have known units?',
                         commit(e)['dataset_id'])
    question, materials, version, path = research_team_round.context(e.ws.root, project)
    ref = bridge.SOURCE if fixed else 'dataset'
    roles = ['data', 'method']
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials,
            first_reply=dict(initial_answer='Inspect units first.', minimum_delivery='Coverage by unit.',
                             assignments=[dict(role=r, depends_on=[], refs=[ref], assignment='Review '+r)
                                          for r in roles]))
        for role in roles:
            request = dispatch.dispatch(db, version, role)
            reply = sample_reply(role, ref)
            if no_pattern and role == 'data':
                reply.update(observed='Reviewed coverage shows no recurring pattern.', refs=[ref], limits=[])
            if role == 'method' and step == 'ask_user':
                reply.update(disposition='clarify', reason='Which unit do you mean?')
            if step == 'prepare_plan':
                if role == 'method':
                    reply.update(disposition='design', method_id=bridge.DESCRIPTION,
                                 pilot=dict(uncertainty='Coverage', unit='Day', stop='Missing rows'))
                else:
                    reply.update(observed='Definition registered.', refs=[ref], limits=[])
            dispatch.collect(db, version, role, binding=request['binding'], reply=reply)
        packet = summary.preview(db, version)
        raw = answer(packet, step)
        if no_pattern:
            raw['reason'] = 'Requested comparison returned; no recurring pattern.'
        saved = summary.submit(db, version, binding=packet['binding'], reply=raw)
    return project, dict(expected_version=version, expected_summary=saved['receipt']), materials


@pytest.mark.parametrize('step,action,branch,ref', [
    ('wait_material', 'wait_material', 'data', 'dataset'),
    ('ask_user', 'ask_user', 'method', 'user_answer'),
    ('stop_round', 'round_stopped', 'data', 'dataset'),
])
def test_only_bound_branch_can_consume_once(e, step, action, branch, ref):
    project, args, materials = saved_round(e, step)
    apply = lambda: actions.apply_summary(e.f, project, **args)
    result = apply()
    assert result == apply() and result['plan'] is None
    decision = result['decision']
    assert decision['action'] == action and not decision['closed']
    assert decision['scope'] == ('round' if step == 'stop_round' else 'branch')
    assert decision['delivery_status'] == 'unknown' and 'exit_brief' not in decision
    assert set(decision['gates']) == {branch}
    assert decision['minimum_delivery'] == 'Coverage by unit.'
    args = dict(args, expected_decision=decision['binding'], branch=branch)
    def submit(**changes):
        return actions.submit_supplement(e.ws.root, project, **(args | dict(ref=ref, value='units per day') | changes))
    for changes in (dict(branch='display'), dict(ref='_question'), dict(expected_decision='foreign'),
                    dict(expected_summary='foreign'), dict(expected_version='old')):
        with pytest.raises(ValueError):
            submit(**changes)
    if ref == 'dataset':
        assert submit(value=json.dumps(json.loads(materials[ref]), indent=2))['state'] == 'unchanged'
    else:
        assert submit(value=decision['gates'][branch][ref][0])['state'] == 'unchanged'
    pending = submit()
    assert pending == submit() and pending['state'] == 'pending'
    restored = actions.apply_summary(e.f, project, expected_version=args['expected_version'],
                                     expected_summary=args['expected_summary'])['decision']
    assert restored['binding'] == decision['binding'] and restored['needs_re_review']
    assert restored['resumes'] == {branch: dict(receipt=pending['resume'], state='pending')}
    with pytest.raises(ValueError):
        submit(value='different before review')
    def take(**changes):
        return actions.consume_resume(e.ws.root, project, **(args | dict(expected_resume=pending['resume']) | changes))
    with pytest.raises(ValueError):
        take(branch='display')
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: take(), range(2)))
    assert sorted(r['state'] for r in results) == ['already_consumed', 'review']
    work, = [r['work'] for r in results if r['work']]
    assert work['branch'] == branch and work['value'] == 'units per day'
    assert work['prior_work'] == decision['branches'][branch]['work_id'] and not work['authorized_to_execute']
    assert submit()['state'] == 'already_consumed'
    assert take() == dict(state='already_consumed', work=None)


def test_stop_with_reviewed_null_finding_is_not_an_evidence_gap(e):
    project, args, _ = saved_round(e, 'stop_round', no_pattern=True)
    decision = actions.apply_summary(e.f, project, **args)['decision']
    assert decision['action'] == 'round_stopped' and decision['gates'] == {}
    assert decision['delivery_status'] == 'unknown' and not decision['closed']
    assert decision['branches']['data']['observed'] == 'Reviewed coverage shows no recurring pattern.'
    assert decision['branches']['data']['refs'] == ['dataset'] and 'exit_brief' not in decision


def test_material_wait_without_identified_branch_does_not_block_whole_round(e):
    project, args, _ = saved_round(e, 'wait_material', no_pattern=True)
    decision = actions.apply_summary(e.f, project, **args)['decision']
    assert decision['action'] == 'wait_material' and decision['scope'] == 'unknown'
    assert not decision['gates'] and decision['delivery_status'] == 'unknown'


@pytest.mark.parametrize('fixed', [True, False])
def test_prepare_goes_only_to_admitted_preview(e, fixed):
    project, args, _ = saved_round(e, 'prepare_plan', fixed)
    result = actions.apply_summary(e.f, project, **args)
    assert result == actions.apply_summary(e.f, project, **args)
    if fixed:
        assert result['decision']['action'] == 'prepare_plan'
        assert result['plan']['status'] == 'ready_for_confirmation'
        assert not result['plan']['approved'] and not result['plan']['execution_started']
    else:
        assert result['decision']['action'] == 'plan_review_needed' and result['plan'] is None
    with e.ws.connection(readonly=True) as db:
        assert db.execute('select count(*) from flow_v2_plans').fetchone()[0] == int(fixed)
        for table in ('flow_v2_approvals', 'flow_v2_starts', 'model_receipts'):
            assert db.execute('select count(*) from '+table).fetchone()[0] == 0


def test_late_notebook_edit_invalidates_pending_consumption(e):
    project, args, _ = saved_round(e, 'stop_round')
    decision = actions.apply_summary(e.f, project, **args)['decision']
    args.update(expected_decision=decision['binding'], branch='data')
    root = e.ws.root
    pending = actions.submit_supplement(root, project, **args, ref='dataset', value='verified unit')
    _, _, version, path = research_team_round.context(root, project)
    with closing(sqlite3.connect(path)) as db, db:
        notebook = dispatch.status(db, version)['notebook']
        team_workspace.correct_source(db, notebook, parent=team_workspace.view(db, notebook)['head'],
                                      ref='dataset', value='corrected', reason='late evidence')
    with pytest.raises(ValueError, match='current committed summary'):
        actions.consume_resume(root, project, **args, expected_resume=pending['resume'])
