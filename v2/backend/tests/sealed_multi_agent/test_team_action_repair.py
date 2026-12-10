"""A repaired progress action creates a checkpoint and application, never a work."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_action_repair as action, team_dispatch as dispatch, team_consultation as peer
from app.research_lab import team_workspace as workspace, team_dispatch_summary as summary, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_dispatch import assignment, sample_reply
from team_primary_fixture import current_primary


@pytest.mark.parametrize("role,kind", [("data","primary"),("method","primary"),("method","assistance")])
def test_repair_accepts_only_changes_in_its_original_note_contract(role,kind):
    note = dict(summary="Original finding.", unresolved="Coverage unknown.", evidence_refs=["catalog"])
    assignment = dict(allow_note_changes=True, progress=note)
    delivery = dict(minimum_delivery=json.dumps(dict(assignment=json.dumps(assignment))))
    inputs = dict(task=delivery) if (role,kind)==("method","primary") else delivery
    packet = dict(role=role,kind=kind,inputs=inputs,progress_protocol=dispatch.TASK_PROGRESS_PROTOCOL)
    evidence = dict(reply_packet=packet,action_kind="task_progress",materials={"catalog":"Metadata."})
    raw = dict(next_action="continue",unresolved="Units unknown.")
    applied = rejection._validate_action(evidence, {"task_progress":raw}).model_dump()
    assert applied["summary"]==note["summary"] and applied["evidence_refs"]==note["evidence_refs"]
    assert action.proven_progress(evidence,raw,raw)==applied==action.proven_progress(evidence,raw,applied)
    assert set(raw)=={"next_action","unresolved"}
    with pytest.raises(ValueError,match="differs"):
        action.proven_progress(evidence,raw,dict(applied,summary="Another task's finding."))
    delivery["minimum_delivery"] = json.dumps(dict(assignment=json.dumps({"progress":note})))
    with pytest.raises(ValueError):
        rejection._validate_action(evidence, {"task_progress":raw})


def progress(ref='catalog'):
    return dict(summary='已核目录定义', evidence_refs=[ref], unresolved='仍需核查实际覆盖', next_action='continue',
        wait_for=None)


def setup(db, kind='primary'):
    primary = current_primary(db, 'v', project='fixture', question='核查目录边界。', materials={'catalog': 'A synthetic catalogue.'},
        decision=dict(initial_answer='先核资料。', minimum_delivery='有据的口径与限制。', assignments=[assignment('data')]))
    request = dispatch.dispatch(db, 'v', primary['task_ids']['data'])
    if kind == 'assistance':
        asked = peer.submit_task(db, 'v', request['binding'], dict(role='observer', question='请核覆盖。',
            decision_use='确定限制。', refs=['catalog'], continuation=None))
        request = dispatch.dispatch(db, 'v', asked['task_id'])
    task_id = request['task_id']
    bad = dict(task_progress=progress('LOCAL_BAD_ACTION_REF'))
    with pytest.raises(ValueError) as failed:
        dispatch.checkpoint(db, 'v', task_id, binding=request['binding'], progress=bad['task_progress'])
    dispatch.collect(db, 'v', task_id, binding=request['binding'], error='Progress action rejected', rejected_reply=bad)
    base = action.base(db, 'v', task_id, project='fixture')
    rejection.record(db, 'v', 'task_action', base['origin_ticket'], raw=bad, origin=base,
        errors=rejection.safe_action_errors(base, bad, failed.value),
        producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
    packet = rejection.prepare(db, 'v', 'task_action', base['origin_ticket'], base_request=base, project='fixture')
    producer = dict(slot='repair_' + base['role'], ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
    return task_id, request, bad, base, packet, producer


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
def test_repaired_progress_has_exact_checkpoint_application_and_normal_successor(tmp_path, kind):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, request, bad, base, packet, producer = setup(db, kind)
        state = action.receive(db, 'v', task_id, packet=packet, raw={'task_progress': progress()}, producer=producer)
        family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
        assert state['tasks'][task_id]['state'] == 'ready', family
        assert family['status'] == 'accepted' and family['application']
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['work']
        receipt = notebook['progress']['task/' + task_id]['action_receipt']
        assert receipt['repair_binding'] == packet['binding'] and receipt['producer'] == producer
        assert receipt['origin_request_binding'] == request['binding']
        application = action.require_application(db, 'v', receipt, progress())
        assert application['application']['progress_binding'] == state['tasks'][task_id]['progress_binding']
        assert application['binding'] not in application['application'].values()
        following = dispatch.dispatch(db, 'v', task_id)
        assert following['binding'] != request['binding']
        assert action.require_base(db, 'v', base, current=False) == base
        assert action.require_application(db, 'v', receipt, progress()) == application
        if kind == 'primary':
            raw = sample_reply('data')
        else:
            raw = dict(status='unknown', finding='Coverage remains unknown', refs=['catalog'])
        state = dispatch.collect(db, 'v', task_id, binding=following['binding'], reply=raw)
        work = workspace.view(db, state['notebook'])['work'][state['tasks'][task_id]['work_id']]
        assert work['raw'].get('producer') is None and work['raw']['request_binding'] == following['binding']
        if kind == 'assistance':
            request_id = state['tasks'][task_id]['request_id']
            messages = peer.view(db, 'v', request_id)
            assert messages['failure']['binding'] == request['binding']
            assert messages['answer']['repair_stage'] == 'task_action'
            assert messages['answer']['action_receipt'] == receipt
            assert messages['answer']['binding'] == following['binding']
            parent = dispatch.dispatch(db, 'v', messages['parent_task_id'])
            dispatch.collect(db, 'v', parent['task_id'], binding=parent['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        item, = evidence['action_repairs']
        assert item == dict(receipt=receipt, value=progress(), application=application)
        head = dispatch.status(db, 'v')['head']
        assert action.receive(db, 'v', task_id, packet=packet, raw={'task_progress': progress()}, producer=producer)['head'] == head


@pytest.mark.parametrize('outcome', ['hold', 'malformed_hold', 'no_progress'])
def test_action_wait_or_reject_does_not_restore_or_checkpoint_failed_task(tmp_path, outcome):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, _, bad, base, packet, producer = setup(db)
        raw = (dict(hold=True, reason='Need scope clarification', reopen_when='Approved scope arrives') if outcome == 'hold'
               else dict(hold=True, reason='Missing reopening condition') if outcome == 'malformed_hold' else deepcopy(bad))
        state = action.receive(db, 'v', task_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][task_id]['state'] == 'failed'
        notebook = workspace.view(db, state['notebook'])
        assert not notebook['progress'] and not notebook['work']
        assert not any(row['event']['op'] == 'action_repair_begin' for row in dispatch._history(db, 'v'))
        family = rejection.replay(db, 'v', 'task_action', base['origin_ticket'])
        assert family['status'] == ('rejected' if outcome == 'malformed_hold' else outcome)


@pytest.mark.parametrize('boundary', ['checkpoint', 'application'])
def test_restore_checkpoint_accepted_application_rollback_together(tmp_path, monkeypatch, boundary):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, _, _, base, packet, producer = setup(db)
        append, record = dispatch._append, rejection.record_application

        def interrupt_append(db, version, rows, event):
            if boundary == 'checkpoint' and event['op'] == 'checkpoint':
                raise RuntimeError('Fixed failure after workspace progress before dispatch checkpoint')
            return append(db, version, rows, event)

        def interrupt_application(*args, **kwargs):
            if boundary == 'application':
                raise RuntimeError('Fixed failure after accepted action before application')
            return record(*args, **kwargs)

        monkeypatch.setattr(dispatch, '_append', interrupt_append)
        monkeypatch.setattr(rejection, 'record_application', interrupt_application)
        with pytest.raises(RuntimeError):
            action.receive(db, 'v', task_id, packet=packet, raw={'task_progress': progress()}, producer=producer)
        state = dispatch.status(db, 'v')
        assert state['tasks'][task_id]['state'] == 'failed'
        assert not workspace.view(db, state['notebook'])['progress']
        assert rejection.replay(db, 'v', 'task_action', base['origin_ticket'])['status'] == 'claimed'


def test_helper_different_step_failure_keeps_both_messages_and_exact_repair_lineage(tmp_path):
    from app.research_lab import team_assistance_repair as assistance

    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        task_id, first, _, action_base, action_packet, action_producer = setup(db, 'assistance')
        action.receive(db, 'v', task_id, packet=action_packet, raw={'task_progress': progress()}, producer=action_producer)
        first_application = rejection.replay(db, 'v', 'task_action', action_base['origin_ticket'])['application']
        second = dispatch.dispatch(db, 'v', task_id)
        bad_final = dict(status='supported', finding='LOCAL_BAD_SECOND_STEP', refs=['LOCAL_SECOND_REF'])
        with pytest.raises(ValueError):
            dispatch.collect(db, 'v', task_id, binding=second['binding'], reply=bad_final)
        dispatch.collect(db, 'v', task_id, binding=second['binding'], error='Second step final rejected', rejected_reply=bad_final)
        state = dispatch.status(db, 'v')
        request_id = state['tasks'][task_id]['request_id']
        messages = peer.view(db, 'v', request_id)
        first_failure, second_failure = messages['messages']
        assert first_failure['binding'] == first['binding'] and second_failure['binding'] == second['binding']
        assert first_failure['message_id'] != second_failure['message_id']
        assert messages['failure'] == second_failure
        before = state['head']
        peer.publish_failure(db, 'v', task_id)
        assert dispatch.status(db, 'v')['head'] == before
        base = assistance.base(db, 'v', task_id, project='fixture')
        assert base['repair_of_failure'] == second_failure['message_id']
        assert action.require_base(db, 'v', action_base, current=False) == action_base
        rejection.record(db, 'v', 'assistance', base['origin_ticket'], origin=base, raw=bad_final,
            errors=rejection.safe_assistance_errors(base, bad_final, ValueError('final refs outside scope')),
            producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
        packet = rejection.prepare(db, 'v', 'assistance', base['origin_ticket'], base_request=base, project='fixture')
        producer = dict(slot='repair_observer', ticket=rejection.ticket('fixture', packet), wire_hash=seal(packet))
        assistance.receive(db, 'v', task_id, packet=packet,
            raw=dict(status='unknown', finding='Final coverage remains unknown', refs=['catalog']), producer=producer)
        messages = peer.view(db, 'v', request_id)
        assert [item['op'] for item in messages['messages']] == ['failure', 'failure', 'repair_answer']
        assert messages['answer']['repair_of_failure'] == second_failure['message_id']
        assert messages['answer']['repair_stage'] == 'assistance'
        assert rejection.replay(db, 'v', 'task_action', action_base['origin_ticket'])['application'] == first_application
        parent = dispatch.dispatch(db, 'v', messages['parent_task_id'])
        dispatch.collect(db, 'v', parent['task_id'], binding=parent['binding'], reply=sample_reply('data'))
        evidence = summary.preview(db, 'v')
        assert len(evidence['action_repairs']) == 1 and len(evidence['peer_assistance'][0]['messages']) == 3
