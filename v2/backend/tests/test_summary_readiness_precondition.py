"""Active branch work cannot become a ready summary through expensive fact replay."""
import pytest
from app.research_lab import team_summary_work as work


@pytest.mark.parametrize('phase,state', [('primary_assigned', 'dispatching'), ('preparing', 'awaiting_summary')])
def test_ineligible_dispatch_does_not_reconstruct_summary(monkeypatch, phase, state):
    monkeypatch.setattr(work.dispatch, 'status', lambda *a: dict(phase=phase, state=state))
    def unexpected(*a):
        raise AssertionError('ineligible dispatch should not replay summary facts')
    monkeypatch.setattr(work.summary, 'facts', unexpected)
    assert work.ready(None, 'version') is False


@pytest.mark.parametrize('eligible', [False, True])
def test_awaiting_summary_still_requires_full_eligibility(monkeypatch, eligible):
    calls = []
    monkeypatch.setattr(work.dispatch, 'status', lambda *a: dict(phase='primary_assigned', state='awaiting_summary'))
    def facts(*a):
        calls.append(a)
        return dict(eligible=eligible)
    monkeypatch.setattr(work.summary, 'facts', facts)
    assert work.ready(None, 'version') is eligible
    assert calls == [(None, 'version')]
