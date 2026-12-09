"""A corrected coordination request proposes a real case; the lead still decides."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_action_repair as action, team_coordination as coordination
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply


def request(target, *, ref='catalog', requirement='请负责人核对依赖后安排目录解释。'):
    return dict(kind='dependency', requirement=requirement, impact='影响解释任务，其他分支继续。',
                related_task_ids=[target], refs=[ref])


def setup(db, kind='primary', bad_target=False):
    dispatch.start(db, 'v', question='核查已审目录与覆盖依据。', materials={'catalog': 'Synthetic catalogue'},
        first_reply=dict(initial_answer='并行核查。', minimum_delivery='依据及未决限制。',
                         assignments=[assignment('data'), assignment('custodian')]))
    sent = dispatch.dispatch(db, 'v', 'data')
    if kind == 'assistance':
        asked = peer.submit_task(db, 'v', sent['binding'], dict(role='observer', question='核查覆盖依据。',
            decision_use='决定覆盖限制。', refs=['catalog'], continuation=None))
        sent = dispatch.dispatch(db, 'v', asked['task_id'])
    task_id = sent['task_id']
    bad = dict(coordination_request=request('LOCAL_UNKNOWN_TASK' if bad_target else 'custodian',
        ref='catalog' if bad_target else 'LOCAL_BAD_COORD_REF', requirement='LOCAL_BAD_REQUEST_PROSE'))
    with pytest.raises(ValueError) as failure:
        coordination.submit(db, 'v', task_id, binding=sent['binding'], request=bad['coordination_request'])
    dispatch.collect(db, 'v', task_id, binding=sent['binding'], error='Coordination action rejected', rejected_reply=bad)
    base = action.base(db, 'v', task_id, project='fixture')
    rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad, origin=base,
        errors=rejection.safe_action_errors(base, bad, failure.value),
        producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
    packet = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_' + base['role'], ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return task_id, sent, bad, base, packet, producer


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
def test_coordination_repair_opens_exact_case_and_lead_decides_before_same_task_continues(tmp_path, kind):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, original, bad, base, packet, producer = setup(db, kind)
        value = request('custodian', requirement='以另一种方法检查目录解释所需覆盖证据。')
        state = action.receive(db, 'v', task_id, packet=packet, raw={'coordination_request': value}, producer=producer)
        family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
        assert family['status'] == 'accepted', family
        application = family['application']['application']
        assert set(application) == {'kind', 'binding', 'case_id'}
        case = coordination.replay(db, 'v', application['case_id'])
        receipt = case['request']['action_receipt']
        assert receipt['action_kind'] == 'coordination_request' and receipt['repair_binding'] == packet['binding']
        assert application['kind'] == 'coordination_request' and case['request_binding'] == application['binding']
        assert case['status'] == 'pending' and case['decision'] is None
        assert state['tasks'][task_id]['state'] == 'awaiting_coordination'
        assert not workspace.view(db, state['notebook'])['work']
        assert not workspace.view(db, state['notebook'])['progress']
        assert action.require_application(db, 'v', receipt, value) == family['application']
        lead = coordination.prepare(db, 'v', application['case_id'])
        coordination.receive(db, 'v', application['case_id'], binding=lead['binding'], raw=dict(
            action='revise_dependencies', reason='先取得留存边界依据。',
            dependencies=[dict(task_id=task_id, depends_on=['custodian'])], task_order=[], stopped_task_ids=[]))
        target = dispatch.dispatch(db, 'v', 'custodian')
        dispatch.collect(db, 'v', 'custodian', binding=target['binding'], reply=sample_reply('custodian'))
        following = dispatch.dispatch(db, 'v', task_id)
        assert following['task_id'] == task_id and following['binding'] != original['binding']
        raw = sample_reply('data') if kind == 'primary' else dict(status='unknown', finding='覆盖证据仍不足。', refs=['catalog'])
        state = dispatch.collect(db, 'v', task_id, binding=following['binding'], reply=raw)
        assert action.require_base(db, 'v', base, current=False) == base
        assert action.require_application(db, 'v', receipt, value) == family['application']
        if kind == 'assistance':
            output = peer.view(db, 'v', state['tasks'][task_id]['request_id'])
            assert output['answer']['repair_stage'] == 'task_action'
            assert output['answer']['action_receipt'] == receipt
            assert output['answer']['repair_of_failure'] == output['failure']['message_id']
            parent = dispatch.dispatch(db, 'v', 'data')
            dispatch.collect(db, 'v', 'data', binding=parent['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        corrected, = evidence['action_repairs']
        assert corrected == dict(receipt=receipt, value=value, application=family['application'])
        assert evidence['coordination_decisions'][0]['decision']['reason'] == '先取得留存边界依据。'


@pytest.mark.parametrize('boundary', ['coordination', 'application'])
def test_coordination_case_action_receipt_and_acceptance_rollback_together(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, _, _, base, packet, producer = setup(db)
        submit, record = coordination.submit, rejection.record_application

        def interrupt_submit(*args, **kwargs):
            result = submit(*args, **kwargs)
            if boundary == 'coordination':
                raise RuntimeError('Controlled interruption after real coordination case append')
            return result

        def interrupt_application(*args, **kwargs):
            if boundary == 'application':
                raise RuntimeError('Controlled interruption after accepted before application')
            return record(*args, **kwargs)

        monkeypatch.setattr(coordination, 'submit', interrupt_submit)
        monkeypatch.setattr(rejection, 'record_application', interrupt_application)
        with pytest.raises(RuntimeError):
            action.receive(db, 'v', task_id, packet=packet, raw={'coordination_request': request('custodian')}, producer=producer)
        state = dispatch.status(db, 'v')
        assert state['tasks'][task_id]['state'] == 'failed' and not state['coordinations']
        assert not any(row['event']['op'] == 'action_repair_begin' for row in dispatch._history(db, 'v'))
        assert rejection.replay(db, 'v', 'task_action', base['origin_ticket'])['status'] == 'claimed'


def test_bad_task_identity_wording_change_is_not_progress_but_valid_new_approach_can_apply(tmp_path):
    for name, target, expected in [('wording', 'ANOTHER_UNKNOWN_TASK', 'no_progress'), ('new_approach', 'custodian', 'accepted')]:
        with closing(sqlite3.connect(tmp_path / (name + '.sqlite'))) as db, db:
            task_id, _, bad, base, packet, producer = setup(db, bad_target=True)
            safe = rejection.safe_action_errors(base, bad, ValueError('identity'))
            assert any(issue['path'] == ['coordination_request', 'related_task_ids'] for issue in safe['issues'])
            assert {item['task_id'] for item in safe['allowed_team_tasks']} == {'data', 'custodian'}
            assert 'LOCAL_BAD_REQUEST_PROSE' not in str(safe)
            raw = {'coordination_request': request(target, requirement='用另一种核对方法检查覆盖。')}
            action.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)
            family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
            assert family['status'] == expected, family
            assert (family['application'] is not None) == (expected == 'accepted')


def test_coordination_request_has_no_implicit_continuation_or_second_paid_action(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, _, _, base, packet, producer = setup(db)
        value = dict(request('custodian'), continuation=None)
        action.receive(db, 'v', task_id, packet=packet, raw={'coordination_request': value}, producer=producer)
        family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
        assert family['status'] == 'rejected' and family['application'] is None
        assert not dispatch.status(db, 'v')['coordinations']
