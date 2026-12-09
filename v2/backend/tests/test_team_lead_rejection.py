"""A rejected first assignment returns to its lead using only approved question inputs."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.api.research_metadata_jobs import MetadataReferenceRejected, compile_jobs
from app.api.research_team_round import lead_request
from app.research_lab import team_rejection as rejection
from app.research_lab.planning import seal


def base():
    return lead_request('银行与科技盘中联动：先核可用目录边界。', dict(dataset='{"registered":true}'), 'v')


def answer(count=1, *, valid=False):
    return dict(initial_answer='先分派目录核查，保留未知', minimum_delivery='可核事实与缺口', assignments=[
        dict(task_ref='task-' + str(index), role='data', goal='核对目录口径', completion_criteria='保留引用与限制',
             refs=['dataset'] if valid else ['LOCAL_BAD_MATERIAL'], depends_on=[]) for index in range(count)])


def producer(slot='lead', ticket='a' * 64):
    return dict(slot=slot, ticket=ticket, wire_hash='b' * 64)


def reject(db, raw):
    with pytest.raises(MetadataReferenceRejected) as failed:
        compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])
    errors = rejection.safe_lead_errors(base(), raw, failed.value)
    return rejection.record(db, 'v', 'lead', seal(base()), raw=raw, errors=errors, producer=producer()), errors


def prepare(db):
    return rejection.prepare(db, 'v', 'lead', seal(base()), base_request=base(), project='p')


def receive(db, packet, raw, status, errors=None):
    return rejection.receive(db, 'v', 'lead', seal(base()), binding=packet['binding'], raw=raw, status=status,
        errors=errors, producer=producer('repair_lead', rejection.ticket('p', packet)))


def test_actual_first_reply_reference_rejection_has_safe_field_diagnostics():
    raw = answer()
    raw['initial_answer'] = 'LOCAL_BAD_REASON'
    with pytest.raises(MetadataReferenceRejected) as failed:
        compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])
    errors = rejection.safe_lead_errors(base(), raw, failed.value)
    assert dict(path=['assignments', 0, 'refs'], rule='material_references') in errors['issues']
    assert errors['allowed_material_refs'] == ['_question', 'dataset']
    assert 'LOCAL_BAD' not in json.dumps(errors)


def test_invalid_scalar_assignment_list_is_a_business_rejection():
    with closing(sqlite3.connect(':memory:')) as db, db:
        raw = answer() | {'assignments': 42}
        with pytest.raises(ValidationError) as failure:
            compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])
        errors = rejection.safe_lead_errors(base(), raw, failure.value)
        rejection.record(db, 'v', 'lead', seal(base()), raw=raw, errors=errors, producer=producer())
        assert receive(db, prepare(db), raw, 'rejected', errors)['status'] == 'no_progress'


def test_lead_claim_is_persistent_and_exposes_the_trusted_base_without_the_rejected_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        raw = answer()
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() is None
        original, _ = reject(db, raw)
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone() is not None
        packet = prepare(db)
        assert prepare(db) == packet
        assert packet['request_binding'] == packet['base_binding'] == seal(base())
        assert packet['evidence'] == base() and packet['stage'] == 'lead'
        assert 'LOCAL_BAD' not in json.dumps(packet)
        assert rejection.require_current_claim(db, 'v', 'lead', seal(base()), packet, base()) == packet
        state = rejection.replay(db, 'v', 'lead', seal(base()))
        assert state['rejections'][0]['raw'] == raw and len(state['claims']) == 1
        assert original['status'] == 'rejected' and state['status'] == 'claimed'


def test_lead_reference_errors_are_corrected_over_multiple_real_revisions_before_compile(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        raw = answer(6)
        reject(db, raw)
        for index in range(6):
            packet = prepare(db)
            raw['assignments'][index]['refs'] = ['dataset']
            if index < 5:
                with pytest.raises(MetadataReferenceRejected) as failed:
                    compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])
                errors = rejection.safe_lead_errors(base(), raw, failed.value)
                assert len(errors['issues']) == 5 - index
                assert receive(db, packet, raw, 'rejected', errors)['status'] == 'rejected'
            else:
                state = receive(db, packet, raw, 'accepted')
        assert state['status'] == 'accepted' and len(state['claims']) == 6
        assert len(compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])['assignments']) == 6
        assert prepare(db) is None


def test_lead_rewording_or_a_different_unknown_reference_is_not_objective_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        raw = answer()
        reject(db, raw)
        packet = prepare(db)
        raw.update(initial_answer='换一种说明，材料错误并未纠正')
        raw['assignments'][0].update(task_ref='renamed-label', refs=['ANOTHER_UNKNOWN_MATERIAL'])
        with pytest.raises(MetadataReferenceRejected) as failed:
            compile_jobs(base()['question'], raw, review_version='v', allowed_refs=base()['materials'])
        errors = rejection.safe_lead_errors(base(), raw, failed.value)
        assert receive(db, packet, raw, 'rejected', errors)['status'] == 'no_progress'
        assert prepare(db) is None


def test_accepted_lead_status_still_requires_the_real_compiler_to_accept_references(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        raw = answer()
        reject(db, raw)
        packet = prepare(db)
        with pytest.raises(MetadataReferenceRejected):
            receive(db, packet, raw, 'accepted')
        assert rejection.replay(db, 'v', 'lead', seal(base()))['status'] == 'claimed'


def test_lead_hold_and_schema_error_use_the_same_explicit_contract(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        reject(db, answer())
        packet = prepare(db)
        raw = dict(hold=True, reason='需要负责人继续核查任务拆解', reopen_when='有新的可核范围或不同安排')
        assert receive(db, packet, raw, 'hold')['status'] == 'hold'
        assert prepare(db) is None
        with pytest.raises(ValidationError) as failed:
            rejection.Hold.model_validate(dict(raw, reopen_when=None))
        errors = rejection.safe_lead_errors(base(), dict(raw, reopen_when=None), failed.value)
        assert dict(path=['reopen_when'], rule='schema_validation') in errors['issues']


def test_changed_lead_base_does_not_rebind_a_pending_repair(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        reject(db, answer())
        packet = prepare(db)
        changed = deepcopy(base())
        changed['materials']['extra'] = 'Different release'
        with pytest.raises(ValueError, match='base'):
            rejection.require_current_claim(db, 'v', 'lead', seal(base()), packet, changed)
