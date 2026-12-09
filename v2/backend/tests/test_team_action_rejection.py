"""Progress repair family separates the paid author from the checkpoint application."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_role_transport import task_ticket
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab import team_workspace_roles as roles
from test_team_peer_domain import setup, ask


def progress(next_action='continue', refs=None):
    return dict(task_progress=dict(summary='LOCAL_REJECTED_ACTION_TEXT', evidence_refs=refs or ['catalog'],
        unresolved='What remains unverified?', next_action=next_action, approach='Compare approved metadata boundaries.',
        decision_use='Choose the supported scope.', wait_for=None))


def origin(db, *, assistance=False, action_kind='task_progress'):
    task_id, request, _ = setup(db)
    context = {}
    if assistance:
        helper = peer.submit_task(db, 'version', request['binding'], ask(role='data'))
        task_id = helper['task_id']
        context = {key: helper[key] for key in ('request_id', 'parent_task_id')}
        request = dispatch.dispatch(db, 'version', task_id)
    sent = dispatch._sent(dispatch._history(db, 'version'), task_id)
    packet = sent['peer_packet'] if assistance else roles._packet(db, sent['task'], (), None)[0]
    branch = next(item for item in packet['schema']['oneOf'] if action_kind in item.get('properties', {}))
    schema = dict(deepcopy(branch), **{'$defs': deepcopy(packet['schema']['$defs'])})
    base = dict(project='p', task_id=task_id, role='data', kind='assistance' if assistance else 'primary', version='version',
        origin_ticket=task_ticket('p', 'version', request), request_binding=request['binding'],
        question=sent['task']['question'], materials=sent['task']['materials'], source_versions=sent['source_versions'],
        reply_packet=packet, schema=schema, instruction=packet['instruction'], action_kind=action_kind,
        source_scope={}, existing_peer_requests=[], **context)
    base['origin_producer'] = dict(slot='data', ticket=base['origin_ticket'], wire_hash='b' * 64)
    raw = (progress('advance') if action_kind == 'task_progress' else dict(ask_role=dict(role='observer',
        question='LOCAL_REJECTED_ASK_TEXT', decision_use='Decide the coverage limitation.', refs=['LOCAL_BAD_REF'], continuation=None)))
    dispatch.collect(db, 'version', task_id, binding=request['binding'], error='Progress action rejected', rejected_reply=raw)
    return base, raw


def record(db, *, assistance=False):
    base, raw = origin(db, assistance=assistance)
    errors = rejection.safe_action_errors(base, raw, ValueError('LOCAL_BAD_EXCEPTION'))
    state = rejection.record(db, 'version', 'task_action', base['origin_ticket'], raw=raw, errors=errors,
                             producer=base['origin_producer'], origin=base)
    claim = rejection.prepare(db, 'version', 'task_action', base['origin_ticket'], base_request=base, project='p')
    return base, raw, state, claim


def receive(db, base, claim, raw, status, errors=None):
    return rejection.receive(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], raw=raw,
        producer=dict(slot='repair_data', ticket=rejection.ticket('p', claim), wire_hash='c' * 64), status=status, errors=errors)


def test_action_safe_errors_locate_enum_and_never_export_rejected_text(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, state, claim = record(db)
        assert state['origin'] == claim['evidence'] == base
        assert claim['safe_errors'] == dict(issues=[dict(path=['task_progress', 'next_action'], rule='schema_validation')],
                                           allowed_refs=['_question', 'catalog'], allowed_peer_requests=[], allowed_roles=sorted(dispatch.TARGET))
        assert 'LOCAL_' not in json.dumps(claim) and 'advance' not in json.dumps(claim)
        assert rejection.prepare(db, 'version', 'task_action', base['origin_ticket'], base_request=base, project='p') == claim
        assert rejection.replay(db, 'version', 'primary', base['origin_ticket']) is None


def test_action_accepts_original_progress_model_and_records_exact_application_once(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad, _, claim = record(db)
        for raw in (bad, progress(refs=['LOCAL_BAD_REF']), dict(observed=None, refs=[], limits=[])):
            with pytest.raises(ValueError):
                receive(db, base, claim, raw, 'accepted')
        good = progress()
        assert receive(db, base, claim, good, 'accepted')['status'] == 'accepted'
        applied = dict(kind='checkpoint', binding='d' * 64, progress_binding='e' * 64)
        state = rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=applied)
        assert state['status'] == 'accepted' and state['application']['application'] == applied
        assert state['application']['claim_binding'] == claim['binding']
        assert rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=applied)['head'] == state['head']
        with pytest.raises(ValueError):
            rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'],
                                         application=dict(applied, progress_binding='f' * 64))
        with pytest.raises(ValueError):
            rejection.record_application(db, 'version', 'primary', base['origin_ticket'], binding=claim['binding'], application=applied)


def test_action_wording_and_another_invalid_enum_are_not_contract_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _, claim = record(db)
        raw['task_progress'].update(summary='Different wording', approach='Another wording', next_action='another-invalid-enum')
        errors = rejection.safe_action_errors(base, raw, ValueError('ignored'))
        assert receive(db, base, claim, raw, 'rejected', errors)['status'] == 'no_progress'
        assert rejection.prepare(db, 'version', 'task_action', base['origin_ticket'], base_request=base, project='p') is None


def test_action_hold_or_pending_does_not_create_an_application(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, _, _, claim = record(db)
        applied = dict(kind='checkpoint', binding='d' * 64, progress_binding='e' * 64)
        with pytest.raises(ValueError):
            rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=applied)
        state = receive(db, base, claim, dict(hold=True, reason='Need clearer evidence.', reopen_when='A new supported approach.'), 'hold')
        assert state['status'] == 'hold' and state.get('application') is None


def test_action_helper_is_not_a_peer_final_and_keeps_real_task_kind(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, _, _, claim = record(db, assistance=True)
        assert base['kind'] == 'assistance' and 'repair_of_failure' not in base
        assert receive(db, base, claim, progress(), 'accepted')['status'] == 'accepted'


def test_action_own_peer_wait_ids_are_validated_and_legal_alternatives_remain_distinct(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad = origin(db)
        base['existing_peer_requests'] = ['a' * 64, 'b' * 64]
        errors = rejection.safe_action_errors(base, bad, ValueError('ignored'))
        rejection.record(db, 'version', 'task_action', base['origin_ticket'], raw=bad, errors=errors,
                         producer=base['origin_producer'], origin=base)
        claim = rejection.prepare(db, 'version', 'task_action', base['origin_ticket'], base_request=base, project='p')
        raw = progress('wait')
        raw['task_progress']['wait_for'] = dict(kind='peer', request_id='LOCAL_BAD_REQUEST')
        errors = rejection.safe_action_errors(base, raw, ValueError('ignored'))
        assert dict(path=['task_progress', 'wait_for', 'request_id'], rule='dependency_contract') in errors['issues']
        assert 'LOCAL_BAD_REQUEST' not in json.dumps(errors)
        with pytest.raises(ValueError):
            receive(db, base, claim, raw, 'accepted')
        raw['task_progress']['wait_for']['request_id'] = 'a' * 64
        other = deepcopy(raw)
        other['task_progress']['wait_for']['request_id'] = 'b' * 64
        assert rejection._signature(raw, errors, stage='task_action', origin=base) != rejection._signature(other, errors, stage='task_action', origin=base)
        assert receive(db, base, claim, raw, 'accepted')['status'] == 'accepted'


def test_action_schema_cannot_be_replaced_and_hold_errors_keep_only_safe_paths(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad = origin(db)
        altered = dict(base, schema=deepcopy(base['reply_packet']['schema']['oneOf'][0]))
        with pytest.raises(ValueError, match='schema'):
            rejection.record(db, 'version', 'task_action', base['origin_ticket'], raw=bad,
                errors=rejection.safe_action_errors(altered, bad, ValueError('ignored')),
                producer=base['origin_producer'], origin=altered)
        holding = dict(hold=True, reason='LOCAL_HOLD_PROSE')
        with pytest.raises(ValueError) as error:
            rejection.Hold.model_validate(holding)
        projected = rejection.safe_action_errors(base, holding, error.value)
        assert dict(path=['reopen_when'], rule='schema_validation') in projected['issues']
        assert 'LOCAL_HOLD_PROSE' not in json.dumps(projected)
