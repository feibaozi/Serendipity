"""A capability fact can hide an old summary without authorizing its use."""
from app.research_lab import team_dispatch_summary as summary
from app.research_lab import team_method_capability_reassessment as capability


def test_active_task_display_invalidates_old_summary_without_replaying_capability(monkeypatch):
    receipt = 'a' * 64
    rows = [dict(event=dict(op=capability.OP, previous_summary_receipt=receipt))]
    monkeypatch.setattr(summary.dispatch, '_history', lambda *a: rows)
    monkeypatch.setattr(summary.dispatch, '_state', lambda *a: dict(state='dispatching'))
    saved = dict(binding=receipt, event=dict(summary={'next_step': 'prepare_plan'}, evidence={}, binding='b' * 64))
    monkeypatch.setattr(summary, '_saved', lambda *a: saved)
    from app.research_lab import team_contract_continuation, team_context_reassessment
    monkeypatch.setattr(team_contract_continuation, 'pending_summary', lambda *a: False)
    monkeypatch.setattr(team_context_reassessment, 'summary_records', lambda *a: [])
    def never_authorize(*args):
        raise AssertionError('display invalidation must not consume capability authority')
    monkeypatch.setattr(capability, 'summary_records', never_authorize)
    result = summary.status(None, 'review')
    assert result['state'] == 'dispatching'
    assert result['summary'] is None and result['receipt'] is None
    assert result['authorized_to_execute'] is False
