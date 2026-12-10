"""Additional user context is a normal wake source for the original pending job."""
from types import SimpleNamespace

from app.api import research_team_worker as worker
from test_team_user_delivery_intent import source, submit


def test_pending_user_context_has_repeatable_read_only_wake(source, monkeypatch):
    recorded = submit(source)
    source.job.state = 'waiting'
    source.job.stage = 'begin'
    source.job.decision = None
    source.job.reason = 'platform_execution_blocked'
    source.job.project_id = source.project
    row = vars(source.job).copy()
    monkeypatch.setattr(worker, '_path', lambda *args: source.path)
    monkeypatch.setattr(worker, '_binding', lambda *args: dict(chain_id=source.chain))
    monkeypatch.setattr(worker, 'team_provider', lambda *args, **kwargs: SimpleNamespace(chain=source.chain))
    before = (source.path.read_bytes(), source.metadata.read_bytes())
    first = list(worker._context_tickets(source.root, row, 'user_delivery_intent'))
    assert first == [worker.seal(['user_delivery_intent', source.job.job_id,
                                  recorded['binding'], source.receipt])]
    assert list(worker._context_tickets(source.root, row, 'user_delivery_intent')) == first
    assert (source.path.read_bytes(), source.metadata.read_bytes()) == before
    assert vars(source.job) == row
    assert 'user_delivery_intent' in dict(worker._wake_sources(row))
