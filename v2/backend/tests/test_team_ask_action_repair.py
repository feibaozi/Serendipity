"""Repaired asks use the real consultation guards and one actual action receipt."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_action_repair as action, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_workspace as workspace, team_dispatch_summary as summary, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply
from test_team_action_repair import progress


def ask(continuation=None, ref='catalog'):
    return dict(role='custodian', question='请核目录留存与引用边界。', decision_use='决定资料缺口如何交付。',
                refs=[ref], continuation=continuation)


def setup(db, kind='primary'):
    dispatch.start(db, 'v', question='核查目录边界。', materials={'catalog': 'A synthetic catalogue.'},
        first_reply=dict(initial_answer='先核资料。', minimum_delivery='有据的口径与限制。', assignments=[assignment('data')]))
    request = dispatch.dispatch(db, 'v', 'data')
    if kind == 'assistance':
        original = peer.submit_task(db, 'v', request['binding'], dict(role='observer', question='请核资料覆盖。',
            decision_use='确定覆盖限制。', refs=['catalog'], continuation=None))
        request = dispatch.dispatch(db, 'v', original['task_id'])
    task_id = request['task_id']
    bad = dict(ask_role=ask(ref='LOCAL_BAD_ASK_REF'))
    with pytest.raises(ValueError) as failed:
        peer.submit_task(db, 'v', request['binding'], bad['ask_role'])
    dispatch.collect(db, 'v', task_id, binding=request['binding'], error='Ask action rejected', rejected_reply=bad)
    base = action.base(db, 'v', task_id, project='fixture')
    rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad, origin=base,
        errors=rejection.safe_action_errors(base, bad, failed.value),
        producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
    packet = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_' + base['role'], ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return task_id, request, bad, base, packet, producer


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
@pytest.mark.parametrize('continued', [False, True])
def test_repaired_ask_generates_exact_helper_and_one_paid_action_application(tmp_path, kind, continued):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, original, bad, base, packet, producer = setup(db, kind)
        value = ask(progress() if continued else None)
        state = action.receive(db, 'v', task_id, packet=packet, raw={'ask_role': value}, producer=producer)
        family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
        assert family['status'] == 'accepted', family
        application = family['application']['application']
        assert application['kind'] == 'ask_role'
        request_id, child_id = application['request_id'], application['assistance_task_id']
        request = peer.view(db, 'v', request_id)
        receipt = request['action_receipt']
        assert receipt['action_kind'] == 'ask_role' and receipt['repair_binding'] == packet['binding']
        assert request['parent_binding'] == original['binding'] and request['parent_task_id'] == task_id
        assert state['tasks'][child_id]['role'] == value['role']
        assert action.require_application(db, 'v', receipt, value) == family['application']
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['work']
        if continued:
            assert application['checkpoint_binding'] and application['progress_binding']
            assert notebook['progress']['task/' + task_id]['action_receipt'] == receipt
        else:
            assert application['checkpoint_binding'] is application['progress_binding'] is None
            assert not notebook['progress']
        child = dispatch.dispatch(db, 'v', child_id)
        dispatch.collect(db, 'v', child_id, binding=child['binding'],
            reply=dict(status='unknown', finding='Retention scope remains explicit', refs=['catalog']))
        following = dispatch.dispatch(db, 'v', task_id)
        assert following['binding'] != original['binding']
        assert action.require_base(db, 'v', base, current=False) == base
        raw = sample_reply('data') if kind == 'primary' else dict(status='unknown', finding='Coverage remains unknown', refs=['peer:' + request_id])
        state = dispatch.collect(db, 'v', task_id, binding=following['binding'], reply=raw)
        if kind == 'assistance':
            original_id = state['tasks'][task_id]['request_id']
            output = peer.view(db, 'v', original_id)
            assert output['answer']['repair_stage'] == 'task_action'
            assert output['answer']['action_receipt']['action_kind'] == 'ask_role'
            assert output['answer']['repair_of_failure'] == output['failure']['message_id']
            parent = dispatch.dispatch(db, 'v', 'data')
            dispatch.collect(db, 'v', 'data', binding=parent['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        repaired, = evidence['action_repairs']
        assert repaired == dict(receipt=receipt, value=value, application=family['application'])
        assert 'progress' not in repaired  # A continuation is part of this same ask action.


@pytest.mark.parametrize('boundary', ['ask_dispatch', 'application'])
def test_ask_creation_checkpoint_and_accepted_result_rollback_together(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, _, _, base, packet, producer = setup(db)
        append, record = dispatch._append, rejection.record_application

        def interrupt_append(db, version, rows, event):
            if boundary == 'ask_dispatch' and event['op'] == 'ask_role':
                raise RuntimeError('Fixed failure after ask journal, helper item and continuation checkpoint')
            return append(db, version, rows, event)

        def interrupt_application(*args, **kwargs):
            if boundary == 'application':
                raise RuntimeError('Fixed failure after accepted ask before application')
            return record(*args, **kwargs)

        monkeypatch.setattr(dispatch, '_append', interrupt_append)
        monkeypatch.setattr(rejection, 'record_application', interrupt_application)
        with pytest.raises(RuntimeError):
            action.receive(db, 'v', task_id, packet=packet, raw={'ask_role': ask(progress())}, producer=producer)
        state = dispatch.status(db, 'v')
        assert len(state['tasks']) == 1 and state['tasks'][task_id]['state'] == 'failed'
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['progress'] and not notebook['work']
        assert len(notebook['items']) == 3  # original task, scope, and delivery only
        assert rejection.replay(db, 'v', 'task_action', base['origin_ticket'])['status'] == 'claimed'


def test_repaired_ask_still_rejects_unchanged_semantic_repeat(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        dispatch.start(db, 'v', question='核查目录。', materials={'catalog': 'A synthetic catalogue.'},
            first_reply=dict(initial_answer='先核资料。', minimum_delivery='边界。', assignments=[assignment('data')]))
        first = dispatch.dispatch(db, 'v', 'data')
        prior = peer.submit_task(db, 'v', first['binding'], ask(progress()))
        second = dispatch.dispatch(db, 'v', 'data')
        bad = {'ask_role': ask(ref='LOCAL_BAD_ASK_REF')}
        dispatch.collect(db, 'v', 'data', binding=second['binding'], error='Ask scope rejected', rejected_reply=bad)
        base = action.base(db, 'v', 'data', project='fixture')
        rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad, origin=base,
            errors=rejection.safe_action_errors(base, bad, ValueError('scope')),
            producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
        packet = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'], base_request=base, project='fixture')
        producer = dict(slot='repair_data', ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
        before = len(dispatch.status(db, 'v')['tasks'])
        state = action.receive(db, 'v', 'data', packet=packet, raw={'ask_role': ask()}, producer=producer)
        assert state['tasks']['data']['state'] == 'failed' and len(state['tasks']) == before
        assert len(state['tasks']['data']['peer_requests']) == 1 and prior['request_id'] in state['tasks']['data']['peer_requests']
        assert rejection.replay(db, 'v', 'task_action', base['origin_ticket'])['application'] is None
