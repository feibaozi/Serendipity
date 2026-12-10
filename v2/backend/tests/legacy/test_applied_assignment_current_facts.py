"""An applied owner decision is an exact fact, not a second research-source review."""
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as team, team_owner_work as owner
from app.research_lab import team_work_assignment as assignment, team_workspace as workspace
from app.research_lab.planning import seal
from test_round_attached_assignments import assigned


def no_ancestry(*args, **kwargs):
    raise AssertionError('applied assignment repeated its input ancestry or compilation')


def guard_applied_reads(patch):
    patch.setattr(assignment, '_owner', no_ancestry)
    patch.setattr(assignment, 'require_context', no_ancestry)
    patch.setattr(assignment, 'plan', no_ancestry)
    patch.setattr(owner, 'require_input_scope', no_ancestry)
    patch.setattr(owner, 'require_step', no_ancestry)
    patch.setattr(team, '_history', no_ancestry)
    patch.setattr(workspace, 'history', no_ancestry)


def receipt_for(db, binding):
    event = team._record(db, team._subject('v'), binding)['event']
    receipt = owner.require_result(db, 'v', event['owner_work_id'], event['owner_step_binding'])
    return event, receipt


def test_apply_and_record_application_share_exact_fact_checks(monkeypatch):
    checked = []
    prove = assignment.require_application
    def exact(db, version, receipt, binding):
        with monkeypatch.context() as patch:
            guard_applied_reads(patch)
            result = prove(db, version, receipt, binding)
        checked.append(receipt['application'])
        return result
    monkeypatch.setattr(assignment, 'require_application', exact)
    with sqlite3.connect(':memory:') as db:
        _, binding = assigned(db)
        event, receipt = receipt_for(db, binding)
        assert checked == [None, None]
        assert assignment.require_application(db, 'v', receipt, binding)['event'] == event
        before = db.total_changes
        assert owner.record_application(db, 'v', receipt['owner_work_id'], step_binding=receipt['step_binding'],
            application=receipt['application']) == receipt
        assert db.total_changes == before


@pytest.mark.parametrize('fault', ['scope', 'producer', 'workspace_item', 'task_creation'])
def test_applied_assignment_rejects_mismatched_exact_facts(monkeypatch, fault):
    with sqlite3.connect(':memory:') as db:
        _, binding = assigned(db)
        event, receipt = receipt_for(db, binding)
        task_id = event['assignments'][0]['task_id']
        original = team._record
        if fault == 'task_creation':
            state = team.status(db, 'v')
            state['tasks'][task_id]['owner_assignment'] = 'another-publication'
            monkeypatch.setattr(team, 'status', lambda *args: deepcopy(state))
        else:
            def changed(db, subject, exact_binding):
                record = original(db, subject, exact_binding)
                if exact_binding == binding:
                    if fault == 'scope':
                        record['event']['input_scope']['materials']['catalog'] = 'Different frozen material.'
                    elif fault == 'producer':
                        record['event']['producer']['wire_hash'] = 'f' * 64
                elif fault == 'workspace_item' and exact_binding in event['item_bindings'].values():
                    record['event']['item']['text'] = 'Another assigned goal.'
                return record
            monkeypatch.setattr(team, '_record', changed)
        with pytest.raises(ValueError):
            assignment.require_application(db, 'v', receipt, binding)


def test_later_mutable_task_changes_do_not_rewrite_an_old_application(monkeypatch):
    with sqlite3.connect(':memory:') as db:
        _, binding = assigned(db)
        event, receipt = receipt_for(db, binding)
        task_id = event['assignments'][0]['task_id']
        document = json.loads(db.execute('SELECT document FROM dispatch_current').fetchone()[0])
        document['state']['tasks'][task_id].update(state='stopped', refs=['_question'], depends_on=[],
            binding='later-dispatch', replaced_by='later-owner-successor', goal='Later revised task.',
            completion_criteria='Later reviewed criterion.', assignment='Later task context.')
        db.execute('UPDATE dispatch_current SET document=?,digest=?', (json.dumps(document), seal(document)))
        with monkeypatch.context() as patch:
            guard_applied_reads(patch)
            assert assignment.require_application(db, 'v', receipt, binding)['event'] == event
