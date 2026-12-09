"""Actual issued history may be reused while current work facts still advance."""
from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab import team_owner_work as owner, team_summary_work as adapter
from test_team_dispatch_summary import complete
from test_team_summary_owner_work import paid


@pytest.mark.parametrize('change', ['source', 'pending_helper'])
def test_cached_actual_issued_history_rechecks_current_facts_after_real_write(tmp_path, monkeypatch, change):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        state = complete(db)
        issued = summary.capture(db, 'p')
        calls = []
        original = summary._issued_proof

        def counted(*args, **kwargs):
            calls.append(args[2]['binding'])
            return original(*args, **kwargs)

        monkeypatch.setattr(summary, '_issued_proof', counted)
        with summary.proof_scope(db):
            assert summary.require_issued(db, 'p', issued['binding']) == issued
            assert summary.require_issued(db, 'p', issued['binding']) == issued
            assert calls == [issued['binding']]
            if change == 'source':
                workspace.correct_source(db, state['notebook'],
                    parent=workspace.view(db, state['notebook'])['head'], ref='catalog',
                    value='A newly approved local source version.', reason='Engineering source-change boundary.')
            else:
                episode = adapter.select_episode(db, 'p', 'local-domain-fixture')
                work_id = owner.ensure(db, 'p', 'local-domain-fixture', episode['stage_origin'], episode['activation'])
                packet = owner.prepare(db, 'p', work_id)
                receipt = owner.receive(db, 'p', work_id, step_binding=packet['binding'],
                    raw=dict(ask_role=dict(role='observer', question='Review the existing scope.',
                        decision_use='Determine which limitations remain.', refs=['catalog'], continuation=None)),
                    producer=paid(packet))
                assert receipt['state'] == 'waiting'
                assert any(task['kind'] == 'assistance' for task in dispatch.status(db, 'p')['tasks'].values())
                assert summary.facts(db, 'p')['eligible'] is False
            before = len(calls)
            assert summary.require_issued(db, 'p', issued['binding']) == issued
            assert len(calls) > before
            with pytest.raises(ValueError):
                summary.require_issued(db, 'p', issued['binding'], current=True)
