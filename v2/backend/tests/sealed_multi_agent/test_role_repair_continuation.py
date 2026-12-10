"""A failed step can return its author to the same task without inventing success."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import team_action_repair as action, team_assistance_repair as assistance
from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_rejection as rejection, team_workspace as workspace
from app.research_lab import team_primary_repair as primary
from app.research_lab.planning import seal
from app.research_lab.team_execution_errors import PlatformExecutionBlocked, RoleContractRejected
from test_team_dispatch import assignment, sample_reply
from team_primary_fixture import current_primary
from test_current_role_repair_send import current_repair
from test_library_metadata_tools import initial_owner, env, lead_start

GOOD = dict(status='unknown', finding='Coverage remains unknown', refs=['catalog'])


def continuation(ref='catalog'):
    return dict(task_progress=dict(summary='现有说明不能完成当前证据核查', evidence_refs=[ref],
        unresolved='回到原任务检查获准来源的实际覆盖，再按结果决定采用或上报缺口',
        next_action='continue', wait_for=None))


def setup(db, stage, *, frozen_final_only=False):
    published = current_primary(db, 'v', project='fixture', question='核查已审目录覆盖。',
        materials={'catalog': 'Synthetic catalogue.'}, decision=dict(initial_answer='先核目录。',
        minimum_delivery='报告实际依据和限制。', assignments=[assignment('data')]))
    task_id = published['task_ids']['data']
    sent = dispatch.dispatch(db, 'v', task_id)
    if stage == 'assistance':
        request = peer.submit_task(db, 'v', sent['binding'], dict(role='observer', question='请核目录覆盖。',
            decision_use='决定覆盖限制。', refs=['catalog'], continuation=None))
        task_id = request['task_id']
        sent = dispatch.dispatch(db, 'v', task_id)
    bad = (dict(ask_role=dict(role='observer', question='请核目录。', decision_use='决定覆盖。',
        refs=['foreign'], continuation=None)) if stage == 'task_action' else dict(unexpected='Bad fixed reply.'))
    dispatch.collect(db, 'v', task_id, binding=sent['binding'], error='Fixed contract rejection', rejected_reply=bad)
    domain = dict(primary=primary, assistance=assistance, task_action=action)[stage]
    base = domain.base(db, 'v', task_id, project='fixture')
    if frozen_final_only:
        base['schema'] = dict(deepcopy(base['schema']['oneOf'][0]),
                              **{'$defs': deepcopy(base['schema']['$defs'])})
        base['instruction'] = 'Frozen original final-only repair contract.'
    safe_errors = dict(primary=rejection.safe_primary_errors, assistance=rejection.safe_assistance_errors,
                       task_action=rejection.safe_action_errors)[stage]
    with pytest.MonkeyPatch.context() as historical_builder:
        if frozen_final_only:
            # Capture a historical builder's contract, then validate it with today's readers.
            historical_builder.setattr(domain, 'base', lambda *args, **kwargs: deepcopy(base))
        rejection.record(db, 'v', stage, base['origin_ticket'], raw=bad, origin=base,
            errors=safe_errors(base, bad, ValueError('Fixed contract rejection')), producer=base['origin_producer'])
    packet = rejection.prepare(db, 'v', stage, base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_' + base['role'], ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return domain, task_id, sent, base, packet, producer


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_author_continues_original_task_then_submits_a_real_final(tmp_path, stage):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, sent, base, packet, producer = setup(db, stage)
        raw = continuation()
        Draft202012Validator(packet['schema']).validate(raw)
        peers_before = set(dispatch.status(db, 'v')['tasks'])
        state = domain.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][task_id]['state'] == 'ready'
        assert set(state['tasks']) == peers_before
        assert not workspace.view(db, state['notebook'])['work']
        family = rejection.replay(db, 'v', stage, base['origin_ticket'])
        assert family['status'] == 'accepted'
        assert family['application']['application']['kind'] == 'checkpoint'
        row = next(row['event'] for row in dispatch._history(db, 'v')
                   if row['event']['op'] == 'action_repair_begin')
        receipt = row['action_receipt']
        assert receipt['action_kind'] == 'task_progress'
        assert receipt.get('origin_stage', 'task_action') == stage
        assert action.require_application(db, 'v', receipt, raw['task_progress']) == family['application']
        head = state['head']
        assert domain.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)['head'] == head
        next_request = dispatch.dispatch(db, 'v', task_id)
        assert next_request['binding'] != sent['binding']
        reply = GOOD if stage == 'assistance' else sample_reply('data')
        state = dispatch.collect(db, 'v', task_id, binding=next_request['binding'], reply=reply)
        assert state['tasks'][task_id]['state'] == 'returned'
        if stage == 'assistance':
            answer = peer.view(db, 'v', base['request_id'])['answer']
            assert answer['reply'] == GOOD
            assert answer['action_receipt']['origin_stage'] == 'assistance'


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
@pytest.mark.parametrize('invalid', ['foreign_ref', 'wait'])
def test_continuation_cannot_expand_scope_or_hide_a_wait(tmp_path, stage, invalid):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, _, base, packet, producer = setup(db, stage)
        raw = continuation('foreign' if invalid == 'foreign_ref' else 'catalog')
        if invalid == 'wait':
            raw['task_progress'].update(next_action='wait', wait_for=dict(kind='due', at='2099-01-01T00:00:00Z'))
        state = domain.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][task_id]['state'] == 'failed'
        assert not workspace.view(db, state['notebook'])['work']
        family = rejection.replay(db, 'v', stage, base['origin_ticket'])
        assert family['status'] == 'rejected'
        assert family['application'] is None
        assert not any(row['event']['op'] == 'action_repair_begin' for row in dispatch._history(db, 'v'))


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_changed_material_cannot_be_resumed_by_an_old_repair(tmp_path, stage):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, _, base, packet, producer = setup(db, stage)
        notebook = workspace.view(db, dispatch.status(db, 'v')['notebook'])
        workspace.correct_source(db, notebook['project'], parent=notebook['head'], ref='catalog',
            value='Changed catalogue.', reason='Fixed current material replacement.')
        before = dispatch._history(db, 'v')
        with pytest.raises(PlatformExecutionBlocked):
            domain.receive(db, 'v', task_id, packet=packet, raw=continuation(), producer=producer)
        assert dispatch._history(db, 'v') == before
        assert rejection.replay(db, 'v', stage, base['origin_ticket'])['status'] == 'claimed'


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_failed_checkpoint_rolls_back_the_resume_before_recording_rejection(tmp_path, stage, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, _, base, packet, producer = setup(db, stage)
        checkpoint = dispatch.checkpoint
        def reject_after_checkpoint(*args, **kwargs):
            checkpoint(*args, **kwargs)
            raise RoleContractRejected('Fixed failure after checkpoint storage.')
        monkeypatch.setattr(dispatch, 'checkpoint', reject_after_checkpoint)
        state = domain.receive(db, 'v', task_id, packet=packet, raw=continuation(), producer=producer)
        assert state['tasks'][task_id]['state'] == 'failed'
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['work'] and not notebook['progress']
        assert not any(row['event']['op'] == 'action_repair_begin' for row in dispatch._history(db, 'v'))
        assert rejection.replay(db, 'v', stage, base['origin_ticket'])['status'] == 'rejected'


@pytest.mark.parametrize('stage', ['primary', 'assistance', 'task_action'])
def test_hold_preserves_the_failed_step_for_owner_disposition(tmp_path, stage):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, _, base, packet, producer = setup(db, stage)
        raw = dict(hold=True, reason='当前职责内没有可行补证方法。', reopen_when='负责人决定调整范围或改派。')
        state = domain.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][task_id]['state'] == 'failed'
        assert rejection.replay(db, 'v', stage, base['origin_ticket'])['status'] == 'hold'
        assert not any(row['event']['op'] == 'action_repair_begin' for row in dispatch._history(db, 'v'))


def test_fixed_supplier_continuation_returns_to_normal_transport(current_repair):
    from app.api import research_role_transport as transport, research_team_round as rounds
    from app.research_lab import team_research_rounds
    s = current_repair
    packet = s['data_claim']
    with closing(sqlite3.connect(s['path'])) as db, db:
        publication = dispatch.require_primary_publication(db, s['version'])
        team_research_rounds.publish(db, s['version'], s['project'], publication['binding'])
    raw = continuation('dataset')
    ticket = rejection.ticket(s['project'], packet)
    s['outputs'].append(raw)
    assert s['provider'].repair_role('data', packet, ticket) == raw
    producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_role_repair(db, s['root'], s['project'], s['version'], packet, raw, producer=producer)
        state = dispatch.status(db, s['version'])
        assert state['tasks'][s['data_task']['task_id']]['state'] == 'ready'
        receipt = workspace.view(db, state['notebook'])['progress']['task/' + s['data_task']['task_id']]['action_receipt']
    transport.verify_action_repair_completion(s['root'], s['project'], s['version'], s['chain'], receipt, raw['task_progress'])
    with closing(sqlite3.connect(s['path'])) as db, db:
        following = dispatch.dispatch(db, s['version'], s['data_task']['task_id'])
    good = sample_reply('data', 'dataset')
    s['outputs'].append(good)
    assert s['provider'].role('data', following) == good
    with closing(sqlite3.connect(s['path'])) as db, db:
        rounds._receive_project_role(db, s['root'], s['project'], s['version'], 'data', following, good)
        assert dispatch.status(db, s['version'])['tasks'][s['data_task']['task_id']]['state'] == 'returned'


@pytest.mark.parametrize('stage', ['primary', 'assistance'])
def test_frozen_final_only_origin_keeps_its_original_contract(tmp_path, stage):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        domain, task_id, _, base, packet, producer = setup(db, stage, frozen_final_only=True)
        frozen = deepcopy(base)
        assert not rejection.allows_task_continuation(base)
        assert not Draft202012Validator(packet['schema']).is_valid(continuation())
        reply = GOOD if stage == 'assistance' else sample_reply('data')
        state = domain.receive(db, 'v', task_id, packet=packet, raw=reply, producer=producer)
        assert state['tasks'][task_id]['state'] == 'returned'
        family = rejection.replay(db, 'v', stage, base['origin_ticket'])
        assert family['status'] == 'accepted' and family['origin'] == frozen
        assert family['claim'] == packet
