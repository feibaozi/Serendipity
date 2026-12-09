"""Real synthetic metadata and registered tool receipts; no research execution."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import library_metadata, specialist_rounds, team_dispatch_summary as summary
from test_library_metadata_tools import initial_owner, lead_start, env, metadata
from test_team_role_receipt_boundaries import prepare_data


@pytest.fixture
def registered(initial_owner, metadata, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    raw = dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'],
        packet['binding'], s['chain'], 1, raw, turn=0)
    with specialist_rounds.read_snapshot(s['path']) as db:
        materials = {key: value['value'] for key, value in tools.consumed_sources(
            db, s['version'], task['task_id'], packet['binding']).items()}
    original = library_metadata._build_catalogue
    counts = []
    def counted(*args, **kwargs):
        counts.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(library_metadata, '_build_catalogue', counted)
    def require(db, values=None):
        transport._require_tool_scope(db, s['root'], s['project'], s['version'],
            s['chain'], materials if values is None else values)
    return s, metadata, result, materials, counts, require


def mutate(root, kind):
    path = root / ('数据字典.json' if kind == 'dictionary' else 'alpha/.sku.json')
    value = json.loads(path.read_text(encoding='utf-8'))
    if kind == 'dictionary':
        value['数据集'][0]['描述'] = 'Changed synthetic description'
    else:
        value['lib_epoch'] += 1
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def test_unique_metadata_verified_at_outer_exit_and_immediate_without_scope(registered):
    s, _, _, _, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db) as outer:
            require(db)
            with summary.proof_scope(db) as inner:
                assert inner is outer
                require(db)
            assert counts == []
        assert counts == [1]
        require(db)
        assert counts == [1, 1]


@pytest.mark.parametrize('kind', ['dictionary', 'sku'])
def test_changed_external_metadata_rolls_back_only_this_proof(registered, kind, monkeypatch):
    s, root, _, _, counts, require = registered
    monkeypatch.setattr(summary, '_require_owner_summary', lambda *args, **kwargs: dict(binding='fixed-history'))
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('CREATE TABLE proof_write (value TEXT)')
        db.commit()
        db.execute("INSERT INTO proof_write VALUES ('before')")
        with pytest.raises(ValueError, match='metadata result changed'):
            with summary.proof_scope(db):
                require(db)
                summary.require_owner_summary(db, s['version'], 'fixed-history')
                db.execute("INSERT INTO proof_write VALUES ('unverified')")
                # Pending metadata must survive total_changes memo invalidation.
                summary.require_owner_summary(db, s['version'], 'fixed-history')
                mutate(root, kind)
        db.commit()
        assert db.execute('SELECT value FROM proof_write').fetchall() == [('before',)]
    assert counts == [1]


def test_new_proof_same_snapshot_rechecks_and_clears_failed_positive_proofs(registered):
    s, root, _, _, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db):
            require(db)
            db.proofs['pending-positive'] = True
        with summary.proof_scope(db):
            assert db.proofs == {}
            require(db)
        assert counts == [1, 1]
        with pytest.raises(ValueError, match='metadata result changed'):
            with summary.proof_scope(db):
                require(db)
                db.proofs['unverified-positive'] = True
                mutate(root, 'dictionary')
        assert db.proofs == {}


def test_body_exception_preserves_original_write_contract_but_clears_cache(registered):
    s, _, _, _, counts, require = registered
    with closing(sqlite3.connect(s['path'], factory=specialist_rounds._ReadSnapshot)) as db:
        db.proofs = {}
        db.execute('CREATE TABLE proof_rejection (value TEXT)')
        db.commit()
        db.execute('BEGIN')
        with pytest.raises(RuntimeError, match='body rejected'):
            with summary.proof_scope(db):
                require(db)
                db.proofs['unverified'] = True
                db.execute("INSERT INTO proof_rejection VALUES ('existing-contract')")
                raise RuntimeError('body rejected')
        assert db.proofs == {}
        assert counts == []
        db.commit()
        assert db.execute('SELECT value FROM proof_rejection').fetchall() == [('existing-contract',)]


def test_source_value_is_checked_before_exit_and_nonmetadata_stays_immediate(registered, monkeypatch):
    s, _, _, materials, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db):
            tampered = deepcopy(materials)
            key = next(iter(tampered))
            tampered[key] = '{}'
            with pytest.raises(ValueError, match='registered source'):
                require(db, tampered)
            assert counts == []
            other = dict(operation='library_register', status='available', dataset_id='gone')
            # Only substitute the source boundary for this separate permission check.
            monkeypatch.setattr(tools, 'validate_source', lambda *args: dict(value=json.dumps(other)))
            from app.research_lab import library_qualification
            def revoked(*args):
                raise ValueError('registration revoked now')
            monkeypatch.setattr(library_qualification, 'verify_registered', revoked)
            with pytest.raises(ValueError, match='revoked now'):
                require(db, {key: json.dumps(other)})


def test_complete_summary_cache_cannot_hide_metadata_in_a_later_call(registered, monkeypatch):
    s, root, _, _, counts, require = registered
    def actual_metadata_proof(db, *args, **kwargs):
        require(db)
        return dict(binding='synthetic-summary')
    # Isolate the summary proof boundary; metadata source and filesystem
    # verification still use the real registered normal tool result.
    monkeypatch.setattr(summary, '_require_owner_summary', actual_metadata_proof)
    with specialist_rounds.read_snapshot(s['path']) as db:
        summary.require_owner_summary(db, s['version'], 'synthetic-summary')
        summary.require_owner_summary(db, s['version'], 'synthetic-summary')
        assert counts == [1, 1]
        mutate(root, 'dictionary')
        with pytest.raises(ValueError, match='metadata result changed'):
            summary.require_owner_summary(db, s['version'], 'synthetic-summary')
        assert db.proofs == {}


def test_flagged_snapshot_paid_memo_does_not_escape_its_proof(registered):
    s, root, _, _, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db):
            memo = transport._owner_history_memo(db, s['root'], None)
            memo['fixed-paid-positive'] = True
            require(db)
        assert transport._owner_history_memo(db, s['root'], memo) == {}
        mutate(root, 'dictionary')
        with pytest.raises(ValueError, match='metadata result changed'):
            require(db)
        assert counts == [1, 1]


def test_nested_other_database_flushes_independently(registered):
    s, _, _, _, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as first, specialist_rounds.read_snapshot(s['path']) as second:
        with summary.proof_scope(first):
            require(first)
            with summary.proof_scope(second):
                require(second)
                assert counts == []
            assert counts == [1]
        assert counts == [1, 1]


def test_immediate_metadata_also_marks_external_dependency_for_next_proof(registered):
    s, _, _, _, counts, require = registered
    with specialist_rounds.read_snapshot(s['path']) as db:
        old_memo = transport._owner_history_memo(db, s['root'], None)
        require(db)
        old_memo['already-paid'] = True
        with summary.proof_scope(db):
            assert transport._owner_history_memo(db, s['root'], None) == {}
            require(db)
        assert counts == [1, 1]
