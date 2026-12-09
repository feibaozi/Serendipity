"""Helper repair keeps its exact peer request and author, without old bad prose."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_role_transport import task_ticket
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_rejection as rejection
from test_team_peer_domain import setup, ask


def setup_failure(db, *, role='observer'):
    parent, initial, _ = setup(db)
    request = peer.submit_task(db, 'version', initial['binding'], ask(role=role))
    dispatched = dispatch.dispatch(db, 'version', request['task_id'])
    sent = dispatch._sent(dispatch._history(db, 'version'), request['task_id'])
    packet = sent['peer_packet']
    schema = deepcopy(packet['schema']['oneOf'][0])
    if '$defs' in packet['schema']:
        schema['$defs'] = deepcopy(packet['schema']['$defs'])
    raw = dict(status='supported', finding='LOCAL_BAD_HELPER_PROSE', refs=['LOCAL_BAD_HELPER_REF'])
    dispatch.collect(db, 'version', request['task_id'], binding=dispatched['binding'],
                     error='Known peer contract rejection', rejected_reply=raw)
    failure = peer.view(db, 'version', request['request_id'])['failure']
    base = dict(project='p', task_id=request['task_id'], role=packet['role'], kind='assistance', version='version',
        origin_ticket=task_ticket('p', 'version', dispatched), request_binding=dispatched['binding'],
        question=sent['task']['question'], materials=sent['task']['materials'], source_versions=sent['source_versions'],
        reply_packet=packet, schema=schema, instruction=packet['instruction'], request_id=request['request_id'],
        parent_task_id=parent, repair_of_failure=failure['message_id'])
    base.update(origin_producer=dict(slot=base['role'], ticket=base['origin_ticket'], wire_hash='b' * 64), source_scope={})
    return base, raw


def producer(base, slot=None, ticket=None):
    return dict(slot=slot or base['role'], ticket=ticket or base['origin_ticket'], wire_hash='b' * 64)


def record(db):
    base, raw = setup_failure(db)
    errors = rejection.safe_assistance_errors(base, raw, ValueError('LOCAL_UNSAFE_EXCEPTION'))
    state = rejection.record(db, 'version', 'assistance', base['origin_ticket'], origin=base,
                             raw=raw, errors=errors, producer=producer(base))
    return base, raw, state


def prepare(db, base):
    return rejection.prepare(db, 'version', 'assistance', base['origin_ticket'], base_request=base, project='p')


def receive(db, base, packet, raw, status, errors=None, slot=None):
    return rejection.receive(db, 'version', 'assistance', base['origin_ticket'], binding=packet['binding'],
        raw=raw, status=status, errors=errors,
        producer=producer(base, slot or 'repair_' + base['role'], rejection.ticket('p', packet)))


def test_assistance_claim_contains_safe_scope_and_exact_failed_message(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, state = record(db)
        packet = prepare(db, base)
        assert packet['evidence'] == state['origin'] == base
        assert packet['safe_errors'] == dict(issues=[dict(path=['refs'], rule='material_references')], allowed_refs=['_question', 'catalog'])
        assert all(marker not in json.dumps(packet) for marker in ('LOCAL_BAD', 'LOCAL_UNSAFE'))
        assert rejection.replay(db, 'version', 'primary', base['origin_ticket']) is None
        repeated = rejection.record(db, 'version', 'assistance', base['origin_ticket'], origin=base, raw=raw,
            errors=packet['safe_errors'], producer=producer(base))
        assert repeated['rejections'][0]['raw'] == raw and len(repeated['claims']) == 1
        assert state['head'] == packet['rejection_binding']


def test_assistance_accepted_uses_peer_answer_and_original_scope(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad, _ = record(db)
        packet = prepare(db, base)
        for raw in (bad, dict(observed='DataReply is not PeerAnswer', refs=['catalog'], limits=[])):
            with pytest.raises(ValueError):
                receive(db, base, packet, raw, 'accepted')
        good = dict(status='unknown', finding='覆盖仍未证实。', refs=['catalog'])
        with pytest.raises(ValueError, match='producer'):
            receive(db, base, packet, good, 'accepted', slot='repair_data')
        state = receive(db, base, packet, good, 'accepted')
        assert state['status'] == 'accepted' and not state['authorized_to_execute']
        assert receive(db, base, packet, good, 'accepted')['head'] == state['head']
        assert peer.view(db, 'version', base['request_id'])['failure']['message_id'] == base['repair_of_failure']


def test_assistance_wording_or_random_bad_refs_are_not_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _ = record(db)
        packet = prepare(db, base)
        raw.update(finding='Different prose', refs=['ANOTHER_BAD_REF'])
        errors = rejection.safe_assistance_errors(base, raw, ValueError('ignored'))
        assert receive(db, base, packet, raw, 'rejected', errors)['status'] == 'no_progress'
        assert prepare(db, base) is None


def test_assistance_hold_and_origin_kind_failure_identity_are_strict(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad = setup_failure(db)
        errors = rejection.safe_assistance_errors(base, bad, ValueError('ignored'))
        for altered in (dict(base, kind='primary'), {k: v for k, v in base.items() if k != 'repair_of_failure'}):
            with pytest.raises(ValueError):
                rejection.record(db, 'version', 'assistance', base['origin_ticket'], origin=altered,
                    raw=bad, errors=errors, producer=producer(base))
        rejection.record(db, 'version', 'assistance', base['origin_ticket'], origin=base,
            raw=bad, errors=errors, producer=producer(base))
        packet = prepare(db, base)
        with pytest.raises(ValueError, match='origin|base'):
            prepare(db, dict(base, parent_task_id='another-parent'))
        assert prepare(db, base) == packet
        state = receive(db, base, packet, dict(hold=True, reason='待核缺口。', reopen_when='取得可验证证据。'), 'hold')
        assert state['status'] == 'hold' and prepare(db, base) is None


@pytest.mark.parametrize('role', ['data', 'method'])
def test_assistance_uses_peer_contract_even_for_primary_data_method_roles(tmp_path, role):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad = setup_failure(db, role=role)
        errors = rejection.safe_assistance_errors(base, bad, ValueError('ignored'))
        rejection.record(db, 'version', 'assistance', base['origin_ticket'], origin=base,
                         raw=bad, errors=errors, producer=producer(base))
        packet = prepare(db, base)
        raw = dict(status='supported', finding='原题要求先核口径。', refs=['_question'])
        assert receive(db, base, packet, raw, 'accepted')['status'] == 'accepted'
