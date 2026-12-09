"""Primary repair identity comes from a frozen task, not its rejected text."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.api.research_role_transport import task_ticket
from app.research_lab import team_dispatch as dispatch, team_rejection as rejection, team_workspace_roles as roles
from app.research_lab.planning import seal
from app.research_lab.specialist_skills import read_role_result
from test_team_dispatch import sample_reply


def setup(db):
    question, materials = '银行与科技盘中联动：核查目录口径。', dict(catalog='Approved synthetic metadata')
    first = compile_jobs(question, dict(initial_answer='核对目录', minimum_delivery='口径与限制', assignments=[
        dict(task_ref='scope', role='data', goal='核查可用目录', completion_criteria='保留出处与限制', refs=['catalog'], depends_on=[])]),
        review_version='v', allowed_refs=materials)
    dispatch.start(db, 'v', question=question, materials=materials, first_reply=first)
    request = dispatch.dispatch(db, 'v', first['assignments'][0]['task_id'])
    sent = dispatch._sent(dispatch._history(db, 'v'), request['task_id'])
    packet, _ = roles._packet(db, sent['task'], (), None)
    schema = deepcopy(packet['schema']['oneOf'][0])
    schema['$defs'] = deepcopy(packet['schema']['$defs'])
    base = dict(project='p', task_id=request['task_id'], role='data', kind='primary', version='v', origin_ticket=task_ticket('p', 'v', request),
        request_binding=request['binding'], question=question, materials=sent['task']['materials'],
        source_versions=sent['source_versions'], reply_packet=packet, schema=schema, instruction=packet['instruction'])
    base.update(origin_producer=dict(slot='data', ticket=base['origin_ticket'], wire_hash='b' * 64), source_scope={})
    raw = sample_reply('data', 'catalog')
    raw['limits'][0].update(refs=['LOCAL_BAD_REF'], text='LOCAL_BAD_TEXT')
    with pytest.raises(ValueError) as failed:
        read_role_result(packet, raw)
    dispatch.collect(db, 'v', request['task_id'], binding=request['binding'], error='Known contract rejection', rejected_reply=raw)
    return base, raw, failed.value


def producer(base, *, repair=False, ticket=None, role=None):
    return dict(slot=('repair_' if repair else '') + (role or base['role']),
                ticket=ticket or base['origin_ticket'], wire_hash='b' * 64)


def record(db):
    base, raw, error = setup(db)
    errors = rejection.safe_primary_errors(base, raw, error)
    state = rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                             producer=producer(base), origin=base)
    return base, raw, state


def prepare(db, base):
    return rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='p')


def receive(db, base, claim, raw, status, errors=None, role=None):
    return rejection.receive(db, 'v', 'primary', base['origin_ticket'], binding=claim['binding'], raw=raw, status=status,
        errors=errors, producer=producer(base, repair=True, ticket=rejection.ticket('p', claim), role=role))


def test_primary_bad_refs_have_safe_fields_and_only_trusted_allowed_refs(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = setup(db)
        errors = rejection.safe_primary_errors(base, raw, error)
        assert dict(path=['limits', 0, 'refs'], rule='material_references') in errors['issues']
        assert errors['allowed_refs'] == ['_question', 'catalog']
        assert 'LOCAL_BAD' not in json.dumps(errors)


def test_primary_origin_role_and_ticket_are_checked_independently_of_bad_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = setup(db)
        errors = rejection.safe_primary_errors(base, raw, error)
        with pytest.raises(ValueError, match='producer'):
            rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                             producer=producer(base, role='custodian'), origin=base)
        state = rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                                 producer=producer(base), origin=base)
        claim = prepare(db, base)
        assert state['origin'] == base and claim['evidence'] == base
        assert 'LOCAL_BAD' not in json.dumps(claim)
        assert claim['request_binding'] == base['origin_ticket'] != base['request_binding']


def test_primary_repaired_reply_uses_the_original_parser_and_new_correct_author(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _ = record(db)
        claim = prepare(db, base)
        with pytest.raises(ValueError):
            receive(db, base, claim, raw, 'accepted')
        good = sample_reply('data', 'catalog')
        with pytest.raises(ValueError, match='producer'):
            receive(db, base, claim, good, 'accepted', role='custodian')
        state = receive(db, base, claim, good, 'accepted')
        assert state['status'] == 'accepted' and not state['authorized_to_execute']
        assert state['result']['producer']['slot'] == 'repair_data'


def test_primary_wording_and_another_invalid_reference_do_not_create_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _ = record(db)
        claim = prepare(db, base)
        raw['limits'][0].update(refs=['ANOTHER_UNKNOWN_REF'], text='Changed wording only', recheck='Another wording')
        with pytest.raises(ValueError) as failed:
            read_role_result(base['reply_packet'], raw)
        errors = rejection.safe_primary_errors(base, raw, failed.value)
        assert receive(db, base, claim, raw, 'rejected', errors)['status'] == 'no_progress'
        assert prepare(db, base) is None


def test_primary_hold_is_local_and_pending_claim_does_not_rebind_sources(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, _, _ = record(db)
        claim = prepare(db, base)
        altered = deepcopy(base)
        altered['materials']['extra'] = 'Another scope'
        with pytest.raises(ValueError, match='origin|base'):
            prepare(db, altered)
        assert prepare(db, base) == claim
        raw = dict(hold=True, reason='原角色暂留核对', reopen_when='有新证据或明确不同办法')
        assert receive(db, base, claim, raw, 'hold')['status'] == 'hold'


def test_primary_slot_cannot_open_dynamic_assistance_or_tool_producer(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = setup(db)
        errors = rejection.safe_primary_errors(base, raw, error)
        for kind, slot in (('assistance', 'data'), ('primary', 'tool_data')):
            altered = dict(base, kind=kind)
            with pytest.raises(ValueError):
                rejection.record(db, 'v', 'primary', base['origin_ticket'], raw=raw, errors=errors,
                    producer=dict(producer(base), slot=slot), origin=altered)
