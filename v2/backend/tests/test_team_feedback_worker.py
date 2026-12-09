import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from app.api import research_team_round as review, research_team_worker as worker
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from test_research_lab_chain_budget import context, desc
from test_team_dispatch import inputs, sample_reply


@pytest.fixture
def setup(desc, request):
    flow, project, manager, chain, _ = context(desc, model_calls=getattr(request, "param", 2))
    root = flow.ws.root
    question, materials, version, path = review.context(root, project)
    reply = inputs()["first_reply"]
    for assignment in reply["assignments"]:
        assignment["refs"] = ["dataset"]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=reply)
        req = dispatch.dispatch(db, version, "data")
        dispatch.collect(db, version, "data", binding=req["binding"], error="Wrong citation key")
    def advance(event, **options):
        kwargs = dict(confirm_local=True, reservation=dict(mode="simulation",
                      reserve_tokens=25, reserve_cost_micros=10))
        return worker.advance_feedback(root, project, version, "data", event["identity"],
            chain_id=chain, round_number=1, **(kwargs | options))
    return path, version, manager, chain, advance


def test_worker_resumes_only_the_affected_issue(setup):
    path, version, manager, chain, advance = setup
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="coverage", kind="format",
            note="Use the dataset citation key")
    assert advance(event, confirm_local=False)["state"] == "awaiting_authorization"
    large = dict(mode="simulation", reserve_tokens=25000, reserve_cost_micros=10)
    pause = advance(event, reservation=large)
    assert pause["state"] == "awaiting_resources" and pause["reason"] == "budget_exhausted"
    with closing(sqlite3.connect(path)) as db, db:
        request = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=request["binding"], reply=sample_reply("display", "dataset"))
    claimed = advance(event)
    assert claimed["state"] == "revision_claimed"
    assert claimed["brief"]["reason"] == "Use the dataset citation key"
    assert claimed["brief"]["rejection_reason"] == "Wrong citation key"
    assert claimed["brief"]["affected"] == ["data", "method"]
    binding = claimed["request"]["binding"]
    assert advance(event)["state"] == "awaiting_revision_receipt"
    receipt = dict(binding=binding, reply=sample_reply("data", "dataset"))
    pending = advance(event, specialist=receipt)
    assert pending["state"] == "awaiting_targeted_review"
    assert advance(event, specialist=receipt) == pending
    with closing(sqlite3.connect(path)) as db:
        state = dispatch.status(db, version)
        assert state["tasks"]["method"]["state"] == "waiting"
        assert state["tasks"]["display"]["state"] == "returned"
    lead = pending["target"] | dict(outcome="resolved", reason="Only the coverage citation was reviewed")
    with pytest.raises(ValueError, match="unbound"):
        advance(event, lead=lead | {"issue": "unrelated"})
    assert advance(event, lead=lead) == advance(event, lead=lead)
    with closing(sqlite3.connect(path)) as db:
        state = dispatch.status(db, version)
        assert state["tasks"]["method"]["state"] == "ready"
        assert sum(r["event"]["op"] == "feedback_review" for r in dispatch._history(db, version)) == 1
    assert manager.read(chain)["usage"]["model_calls"] == 0


def test_worker_gives_lead_reason_and_requires_changed_evidence(setup):
    path, version, manager, chain, advance = setup
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        event = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="coverage", kind="progress", note="Same evidence again")
    pending = advance(event)
    assert pending["state"] == "awaiting_lead" and pending["brief"]["reason"] == "Same evidence again"
    lead = dict(feedback=event["identity"], evidence_ref="dataset", reason="Use the verified correction")
    stopped = advance(event, lead=lead)
    assert stopped["state"] == "feedback_stopped"
    assert stopped["decision"]["reason"] == "No verified new evidence supports redispatch."
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        book = workspace.view(db, state["notebook"])
        workspace.correct_source(db, state["notebook"], parent=book["head"], ref="dataset",
                                 value="Verified corrected catalogue", reason="Correction bound to this issue")
    assert advance(event, lead=lead) == stopped
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        revised = dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="coverage", kind="progress",
            evidence_ref="dataset", note="Explicitly reassess the verified new catalogue")
    with pytest.raises(ValueError, match="stale"):
        advance(event, lead=lead)
    assert advance(revised)["state"] == "revision_claimed"
    assert manager.read(chain)["usage"]["model_calls"] == 0


def test_background_poll_resumes_from_journal_without_reclaim(setup, monkeypatch):
    path, version, manager, chain, _ = setup
    root = path.parent
    project = manager.read(chain)["root_project"]
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    monkeypatch.setattr(worker, "team_provider", lambda *a, **k: pytest.fail("online provider"))
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.status(db, version)
        dispatch.feedback(db, version, "data", expected_head=state["head"],
            binding=state["tasks"]["data"]["binding"], issue="coverage", kind="format",
            note="Use the bound dataset")

    def inbox(*, authorized=True, tokens=25, specialist=False, lead=False):
        def read(q):
            assert (q["role"], q["issue"], q["rejection_reason"]) == ("data", "coverage", "Wrong citation key")
            result = dict(confirm_local=authorized, reservation=dict(mode="simulation",
                reserve_tokens=tokens, reserve_cost_micros=10))
            if specialist and q["task_state"] == "dispatched":
                result["specialist"] = dict(binding=q["binding"], reply=sample_reply("data", "dataset"))
            if lead and q["task_state"] == "returned":
                result["lead"] = {k: q[k] for k in ("revision", "binding", "work_id", "issue")}
                result["lead"].update(outcome="resolved", reason="Citation is now bound")
            return result
        return read

    def poll(**options):
        # No shared inbox instance or worker connection is carried between polls.
        return worker.consume_one(root, local_feedback_inbox=inbox(**options))

    assert not poll(authorized=False)
    assert not poll(tokens=25000)
    with closing(sqlite3.connect(path)) as db, db:
        assert dispatch.status(db, version)["tasks"]["data"]["state"] == "ready"
        independent = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=independent["binding"],
                         reply=sample_reply("display", "dataset"))
    assert poll()
    assert not poll()  # Restart sees the durable claim, not a new dispatch opportunity.
    assert poll(specialist=True)
    assert not poll(specialist=True)
    with closing(sqlite3.connect(path)) as db:
        assert dispatch.status(db, version)["tasks"]["method"]["state"] == "waiting"
    assert poll(lead=True)
    assert not poll(lead=True)
    with closing(sqlite3.connect(path)) as db:
        state = dispatch.status(db, version)
        assert state["tasks"]["method"]["state"] == "ready"
        assert state["tasks"]["display"]["binding"] == independent["binding"]
        history = [r["event"] for r in dispatch._history(db, version)]
        assert sum(e["op"] == "dispatch" and e["role"] == "data" for e in history) == 2
        assert sum(e["op"] == "feedback_review" for e in history) == 1
    assert manager.read(chain)["usage"]["model_calls"] == 0
