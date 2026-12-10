"""Ask repairs keep actual role/source contracts and bind the one applied peer request."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_rejection as rejection
from test_team_action_rejection import origin, progress, receive


def record(db, *, continuation=None):
    base, raw = origin(db, action_kind='ask_role')
    if continuation is not None:
        raw['ask_role']['continuation'] = continuation
    errors = rejection.safe_action_errors(base, raw, ValueError('LOCAL_UNSAFE_REASON'))
    state = rejection.record(db, 'version', 'task_action', base['origin_ticket'], origin=base, raw=raw,
                             producer=base['origin_producer'], errors=errors)
    claim = rejection.prepare(db, 'version', 'task_action', base['origin_ticket'], base_request=base, project='p')
    return base, raw, state, claim


def good(continuation=None):
    return dict(ask_role=dict(role='observer', question='Can metadata establish actual coverage?',
                decision_use='Choose which coverage limitations remain.', refs=['catalog'], continuation=continuation))


def application(*, continuation=False):
    return dict(kind='ask_role', binding='d' * 64, request_id='e' * 64, assistance_task_id='f' * 64,
                dispatch_binding='1' * 64, checkpoint_binding='2' * 64 if continuation else None,
                progress_binding='3' * 64 if continuation else None)


def test_ask_claim_uses_exact_branch_registered_roles_and_safe_reference_errors(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, state, claim = record(db)
        assert claim['evidence'] == base == state['origin']
        assert claim['safe_errors']['allowed_roles'] == sorted(dispatch.TARGET)
        assert claim['safe_errors']['allowed_refs'] == ['_question', 'catalog']
        assert dict(path=['ask_role', 'refs'], rule='material_references') in claim['safe_errors']['issues']
        assert 'LOCAL_' not in json.dumps(claim)
        assert claim['schema']['oneOf'][0]['required'] == ['ask_role']


def test_ask_accepts_original_ask_model_scope_and_kind_specific_application(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, bad, _, claim = record(db)
        for raw in (bad, progress(), dict(ask_role=dict(good()['ask_role'], role='not-a-registered-role')),
                    good(dict(progress()['task_progress'], evidence_refs=['LOCAL_BAD_REF']))):
            with pytest.raises(ValueError):
                receive(db, base, claim, raw, 'accepted')
        assert receive(db, base, claim, good(), 'accepted')['status'] == 'accepted'
        app = application()
        for invalid in (dict(kind='checkpoint', binding='d' * 64, progress_binding='e' * 64), application(continuation=True)):
            with pytest.raises(ValueError):
                rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=invalid)
        state = rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=app)
        assert state['application']['application'] == app
        assert rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=app)['head'] == state['head']
        with pytest.raises(ValueError):
            rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'],
                                         application=dict(app, assistance_task_id='4' * 64))


def test_ask_wording_and_random_invalid_refs_do_not_create_contract_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _, claim = record(db)
        raw['ask_role'].update(question='Another question wording', decision_use='Another impact wording', refs=['ANOTHER_BAD_REF'])
        errors = rejection.safe_action_errors(base, raw, ValueError('ignored'))
        assert receive(db, base, claim, raw, 'rejected', errors)['status'] == 'no_progress'


def test_ask_valid_role_or_independent_continuation_choices_stay_distinct(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, _, claim = record(db)
        errors = rejection.safe_action_errors(base, raw, ValueError('ignored'))
        changed_role = deepcopy(raw)
        changed_role['ask_role']['role'] = 'challenge'
        changed_continuation = deepcopy(raw)
        changed_continuation['ask_role']['continuation'] = progress()['task_progress']
        before = rejection._signature(raw, errors, stage='task_action', origin=base)
        assert before != rejection._signature(changed_role, errors, stage='task_action', origin=base)
        assert before != rejection._signature(changed_continuation, errors, stage='task_action', origin=base)
        assert receive(db, base, claim, changed_role, 'rejected', errors)['status'] == 'rejected'


def test_ask_continuation_application_requires_both_actual_checkpoint_records(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, _, _, claim = record(db)
        raw = good(progress()['task_progress'])
        assert receive(db, base, claim, raw, 'accepted')['status'] == 'accepted'
        for invalid in (application(), dict(application(continuation=True), progress_binding=None)):
            with pytest.raises(ValueError):
                rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=invalid)
        state = rejection.record_application(db, 'version', 'task_action', base['origin_ticket'], binding=claim['binding'], application=application(continuation=True))
        assert state['status'] == 'accepted'
