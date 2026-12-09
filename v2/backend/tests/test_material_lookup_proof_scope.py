"""Only successful immutable lookup proofs share the existing operation memo."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.research_lab import specialist_rounds, team_dispatch_summary as summary
from test_native_repair_current_projection import native_repair, initial_owner, env, lead_start


@pytest.mark.parametrize('native_repair', [{'lookup': True}], indirect=True)
def test_completed_lookup_scope_reuses_body_and_returns_detached_results(native_repair, monkeypatch):
    s = native_repair
    actual = tools.team_dispatch.require_input_scope
    bodies = []

    def owner_scope(*args, **kwargs):
        bodies.append(1)
        return actual(*args, **kwargs)

    monkeypatch.setattr(tools.team_dispatch, 'require_input_scope', owner_scope)
    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db):
            first = tools._prove_material_lookup(db, s['version'], s['method_packet']['task_id'],
                s['method_packet']['binding'], 'dataset', current=False)
            count = len(bodies)
            assert count > 0
            expected = first[0]['value']
            first[0]['value'] = 'caller mutation'
            first[1].result['value'] = 'private caller mutation'
            second = tools._prove_material_lookup(db, s['version'], s['method_packet']['task_id'],
                s['method_packet']['binding'], 'dataset', current=False)
            assert len(bodies) == count
            assert second[0]['value'] == second[1].result['value'] == expected
        with summary.proof_scope(db):
            tools._prove_material_lookup(db, s['version'], s['method_packet']['task_id'],
                s['method_packet']['binding'], 'dataset', current=False)
            assert len(bodies) > count


@pytest.mark.parametrize('native_repair', [{'lookup': True}], indirect=True)
def test_lookup_memo_keeps_current_failure_write_and_mutation_boundaries(native_repair, monkeypatch):
    s = native_repair
    actual = tools._material_lookup_proof_body
    calls = []

    def body(*args, **kwargs):
        calls.append((args[-1], kwargs['current']))
        return actual(*args, **kwargs)

    monkeypatch.setattr(tools, '_material_lookup_proof_body', body)

    def lookup(db, ref='dataset', current=False):
        return tools._prove_material_lookup(db, s['version'], s['method_packet']['task_id'],
                                           s['method_packet']['binding'], ref, current=current)

    with specialist_rounds.read_snapshot(s['path']) as db:
        with summary.proof_scope(db) as scope:
            lookup(db)
            count = len(calls)
            lookup(db, current=True)
            lookup(db, current=True)
            assert len(calls) == count + 2
            scope['visiting'].add((s['version'], 'fixed-active-summary-ancestor', False))
            try:
                count = len(calls)
                lookup(db)
                assert len(calls) == count + 1
            finally:
                scope['visiting'].clear()
        with summary.proof_scope(db):
            count = len(calls)
            assert lookup(db, 'unavailable-private-ref')[0]['status'] == 'rejected'
            assert lookup(db, 'unavailable-private-ref')[0]['status'] == 'rejected'
            assert len(calls) == count + 2
        with summary.proof_scope(db):
            fault = []

            def failing(*args, **kwargs):
                fault.append(1)
                if len(fault) == 1:
                    raise ValueError('Fixed incomplete lookup proof')
                return body(*args, **kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(tools, '_material_lookup_proof_body', failing)
                with pytest.raises(ValueError, match='incomplete lookup'):
                    lookup(db)
                assert lookup(db)[0]['status'] == 'available' and len(fault) == 2
        with summary.proof_scope(db):
            lookup(db)
            count = len(calls)
            db.execute('PRAGMA query_only=OFF')
            db.execute('CREATE TABLE local_probe(value TEXT)')
            db.execute("INSERT INTO local_probe VALUES ('mutation')")
            db.execute('PRAGMA query_only=ON')
            assert lookup(db)[0]['status'] == 'available'
            assert len(calls) == count + 1
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        with summary.proof_scope(db):
            count = len(calls)
            lookup(db)
            lookup(db)
            assert len(calls) == count + 2
