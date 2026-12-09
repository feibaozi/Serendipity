from contextlib import closing
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_internal_check as checks, research_internal_wake as wake
from app.research_lab import specialist_rounds, team_disposition
from test_research_lab_dialogue_u2 import env


@pytest.fixture
def parked(tmp_path, monkeypatch):
    path = tmp_path / "review.sqlite"
    project, version, chain_id = "project", "version", "chain"
    row = dict(project_id=project, review_version=version, chain_id=chain_id, stage="plan")
    chain = dict(chain_id=chain_id, owner="operator")
    request = dict(binding="first", evidence_refs=[])
    decision_subject = ["team_disposition", project, version, "summary"]
    with closing(sqlite3.connect(path)) as db, db:
        specialist_rounds.initialize(db)
        team_disposition._append(db, decision_subject, [],
            dict(action="internal_check_pending", internal_check=request))
    monkeypatch.setattr(wake.review, "context", lambda *args: ("question", {}, version, path))
    monkeypatch.setattr(wake.team_dispatch_summary, "status", lambda *args: dict(state="summarized", receipt="summary"))
    monkeypatch.setattr(checks, "bound_source_evidence", lambda *args: [])
    monkeypatch.setattr(checks, "_current_result", lambda *args: None)
    calls = []
    responses = {}

    class ReadOnlyProvider:
        def __init__(self, root, project, version, chain_id, owner, route, released, summary):
            assert route is None

        def internal_check(self, request, *, recover_only):
            assert recover_only is True
            calls.append(("check", request["binding"]))
            return responses.get("check")

        def internal_review(self, packet, *, recover_only):
            assert recover_only is True
            calls.append(("review", packet))
            return responses.get("review")

        def internal_recipe(self, slot, packet, ticket, *, recover_only):
            assert recover_only is True
            calls.append((slot, ticket))
            return responses.get(slot)

    monkeypatch.setattr(wake, "_Provider", ReadOnlyProvider)

    def append(request, event):
        subject = checks._subject(project, version, chain_id, request)
        with closing(sqlite3.connect(path)) as db, db:
            rows = specialist_rounds.history(db, subject)
            return team_disposition._append(db, subject, rows, event)

    return SimpleNamespace(root=tmp_path, row=row, chain=chain, request=request,
                           append=append, calls=calls, responses=responses, path=path)


@pytest.mark.parametrize("claim,slot", [
    ("claim", "check"), ("review_claim", "review"), ("review_repair_claim", "review"),
    ("recipe_claim", "internal_recipe"), ("recipe_review_claim", "internal_recipe_review")])
def test_only_confirmed_original_receipt_wakes_parked_claim(parked, claim, slot):
    p = parked
    p.append(p.request, dict(op="claim", request=p.request))
    if claim != "claim":
        p.append(p.request, dict(op="result", result={"result_ref": "local"}))
        p.append(p.request, dict(op=claim, packet={"binding": "first"}, ticket="original-ticket"))
    assert list(wake.tickets(p.root, p.row, p.chain)) == []
    p.responses[slot] = dict(reason="Confirmed original response")
    first = list(wake.tickets(p.root, p.row, p.chain))
    assert len(first) == 1 and first == list(wake.tickets(p.root, p.row, p.chain))
    assert all(call[0] == slot for call in p.calls)
    p.responses[slot] = None
    assert list(wake.tickets(p.root, p.row, p.chain)) == []


def test_pending_child_does_not_wake_from_its_completed_parent(parked):
    p = parked
    child = dict(binding="second", parent_check="first")
    p.append(p.request, dict(op="claim", request=p.request))
    p.append(p.request, dict(op="result", result={}))
    p.append(p.request, dict(op="review_claim", packet={}, ticket="review"))
    p.append(p.request, dict(op="review", review=dict(next_request=child)))
    before_claim = list(wake.tickets(p.root, p.row, p.chain))
    assert len(before_claim) == 1 and not p.calls
    p.append(child, dict(op="claim", request=child))
    assert list(wake.tickets(p.root, p.row, p.chain)) == []
    assert p.calls == [("check", "second")]
    p.responses["check"] = {"op": "defer"}
    after_claim = list(wake.tickets(p.root, p.row, p.chain))
    assert len(after_claim) == 1 and after_claim != before_claim


@pytest.mark.parametrize("op", ["result", "recipe", "review", "recipe_review"])
def test_committed_local_transition_has_stable_wake_identity(parked, op):
    p = parked
    p.append(p.request, dict(op="claim", request=p.request))
    p.append(p.request, dict(op="result", result={}))
    if op != "result":
        event = dict(op=op, **({"review": {}} if op == "review" else {"value": {}}))
        p.append(p.request, event)
    expected = list(wake.tickets(p.root, p.row, p.chain))
    assert len(expected) == 1 and expected == list(wake.tickets(p.root, p.row, p.chain))
    assert not p.calls


def test_changed_evidence_cannot_wake_a_confirmed_receipt(parked, monkeypatch):
    p = parked
    p.append(p.request, dict(op="claim", request=p.request))
    p.responses["check"] = {"op": "defer"}

    def changed(*args):
        raise ValueError("source changed")

    monkeypatch.setattr(checks, "bound_source_evidence", changed)
    with pytest.raises(ValueError, match="source changed"):
        list(wake.tickets(p.root, p.row, p.chain))
    assert not p.calls


@pytest.mark.parametrize("mode", ["interrupt_method", "interrupt_review"])
def test_plan_discovery_recovers_exact_paid_method_receipt(env, tmp_path, monkeypatch, mode):
    from app.api import research_team_worker as worker
    from test_research_team_worker import test_ordered_windows_method_preview_is_handed_off_by_the_worker as scenario

    consume = worker.consume_one
    parked_once = False

    def discover_after_process_death(root, **kwargs):
        nonlocal parked_once
        rows = worker._rows(root, "state='running' AND stage='plan'")
        if rows and not parked_once:
            parked_once = True
            row, = rows
            worker._mark(root, row, "needs_reconciliation", "plan", "confirmed_receipt_not_collected")
            wakes = list(worker._wake_tickets(root, worker._rows(root, "state='needs_reconciliation'")[0]))
            assert len(wakes) == 1
        return consume(root, **kwargs)

    monkeypatch.setattr(worker, "consume_one", discover_after_process_death)
    # This existing scenario uses actual ModelAccess and exact _Provider projections.
    # Only the final model responses are fixed; it asserts each paid slot runs once.
    scenario(env, tmp_path, monkeypatch, mode)
    assert parked_once
