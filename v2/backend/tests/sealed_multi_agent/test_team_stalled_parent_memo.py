"""Same-transaction stalled source/parent reuse; no provider or model calls."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_stalled_review as review, team_stalled_work as stage
from app.research_lab import team_owner_work as owner, team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.planning import seal
from test_team_owner_helper_disposition_domain import terminal


def pending(db):
    _, _, _, source = terminal(db)
    episode = stage.select_episode(db, 'v', 'fixture', source, legacy_debt=[])
    wid = owner.ensure(db, 'v', 'fixture', episode['stage_origin'], episode['activation'])
    return source, episode, owner.prepare(db, 'v', wid)


def test_source_and_parent_success_reuse_exact_originals_and_return_copies(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        source, episode, packet = pending(db)
        memo = {}
        bodies = []
        parent_scopes = []
        body = review._owner_body
        scope = owner._require_input_scope
        def counted_body(*args, **kwargs):
            bodies.append(True)
            return body(*args, **kwargs)
        def counted_scope(*args, **kwargs):
            if kwargs['memo'] is memo:
                parent_scopes.append(args[2]['binding'])
            return scope(*args, **kwargs)
        monkeypatch.setattr(review, '_owner_body', counted_body)
        monkeypatch.setattr(owner, '_require_input_scope', counted_scope)
        binding = episode['activation']['source_binding']
        first = review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset())
        expected = deepcopy(first)
        first['event']['packet']['materials']['catalog'] = 'Caller mutation.'
        assert review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset()) == expected
        assert bodies == [True] and len(parent_scopes) == 1
        parent = review._owner_parent_inputs(db, 'v', source, scope_memo=memo, visiting=frozenset())
        parent['parent_ask']['input_scope']['materials']['catalog'] = 'Another caller mutation.'
        assert review._owner_parent_inputs(db, 'v', source, scope_memo=memo, visiting=frozenset())['parent_ask']['input_scope']['materials']['catalog'] != 'Another caller mutation.'
        assert len(parent_scopes) == 1
        for key, call in [
            (('stalled_source', 'v', binding), lambda visiting: review._require_owner_source(db, 'v', binding, memo=memo, visiting=visiting)),
            (('stalled_parent', 'v', seal(source)), lambda visiting: review._owner_parent_inputs(db, 'v', source, scope_memo=memo, visiting=visiting)),
        ]:
            with pytest.raises(ValueError, match='cyclic stalled'):
                call({key})
        changed = deepcopy(packet['current_business_request'])
        changed['question'] = 'Changed same-binding input.'
        with pytest.raises(ValueError, match='exact actual source snapshot'):
            stage._require_business_request(db, 'v', packet['stage_origin'], changed, current=False, scope_memo=memo, visiting=frozenset())


def test_parent_failure_is_not_cached_and_actual_source_tampering_still_fails(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        source, episode, _ = pending(db)
        memo = {}
        original = owner._require_input_scope
        def failed_scope(*args, **kwargs):
            raise ValueError('offline incomplete parent proof')
        monkeypatch.setattr(owner, '_require_input_scope', failed_scope)
        with pytest.raises(ValueError, match='offline incomplete parent proof'):
            review._owner_parent_inputs(db, 'v', source, scope_memo=memo, visiting=frozenset())
        assert ('stalled_parent', 'v', seal(source)) not in memo
        monkeypatch.setattr(owner, '_require_input_scope', original)
        binding = episode['activation']['source_binding']
        row = review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset())
        db.execute('SAVEPOINT changed_source')
        try:
            db.execute('UPDATE specialist_rounds SET body=replace(body,?,?) WHERE binding=?',
                       (row['event']['packet']['question'], 'Changed actual stored question.', binding))
            with pytest.raises(ValueError, match='invalid round history'):
                review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset())
        finally:
            db.execute('ROLLBACK TO changed_source')
            db.execute('RELEASE changed_source')
        assert review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset()) == row


def test_current_material_guard_remains_fresh_and_public_history_uses_new_memos(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, episode, packet = pending(db)
        memo = {}
        business = packet['current_business_request']
        stage._require_business_request(db, 'v', packet['stage_origin'], business, current=True, scope_memo=memo, visiting=frozenset())
        calls = []
        original = review._owner_body
        def counted(*args, **kwargs):
            calls.append(True)
            return original(*args, **kwargs)
        monkeypatch.setattr(review, '_owner_body', counted)
        binding = episode['activation']['source_binding']
        assert review.require_owner_source(db, 'v', binding) == review.require_owner_source(db, 'v', binding)
        assert len(calls) == 2
        checked = []
        editable = review._require_editable
        def check_current(*args, **kwargs):
            checked.append(True)
            return editable(*args, **kwargs)
        monkeypatch.setattr(review, '_require_editable', check_current)
        for _ in range(2):
            stage._require_business_request(db, 'v', packet['stage_origin'], business, current=True, scope_memo=memo, visiting=frozenset())
        assert len(checked) == 2
        notebook = workspace.view(db, dispatch.status(db, 'v')['notebook'])
        workspace.correct_source(db, notebook['project'], parent=notebook['head'], ref='catalog', value='Changed root.', reason='Offline current guard.')
        # Its original action-family material guard already rejects before the later current check.
        with pytest.raises(ValueError, match='original task materials changed'):
            stage._require_business_request(db, 'v', packet['stage_origin'], business, current=True, scope_memo=memo, visiting=frozenset())


def test_private_source_parent_and_adapter_need_an_existing_snapshot(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db:
        calls = [
            lambda: review._require_owner_source(db, 'v', 'missing', memo={}, visiting=frozenset()),
            lambda: review._owner_parent_inputs(db, 'v', {}, scope_memo={}, visiting=frozenset()),
            lambda: stage._require_origin(db, 'v', {}, scope_memo={}, visiting=frozenset()),
            lambda: stage._require_business_request(db, 'v', {}, {}, current=False, scope_memo={}, visiting=frozenset()),
        ]
        for call in calls:
            with pytest.raises(ValueError, match='existing database snapshot'):
                call()


def test_same_binding_mutation_of_private_source_original_is_rejected(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        _, episode, _ = pending(db)
        memo = {}
        binding = episode['activation']['source_binding']
        review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset())
        memo[('stalled_source', 'v', binding)]['event']['packet']['question'] = 'Changed cached identity.'
        with pytest.raises(ValueError, match='exact persisted original'):
            review._require_owner_source(db, 'v', binding, memo=memo, visiting=frozenset())
