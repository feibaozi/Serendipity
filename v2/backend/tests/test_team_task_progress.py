from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from test_team_task_dispatch import lead
from team_primary_fixture import current_primary
from test_team_dispatch import sample_reply

DATA = sample_reply("data")


def start(db, assignments):
    return current_primary(db, "review-v1", question="What is supported?",
        materials={"catalog": "A synthetic catalogue."}, decision=assignments)["state"]


def progress(*, wait=None, summary="The catalogue scope is recorded."):
    return dict(summary=summary, evidence_refs=["catalog"],
                unresolved="Whether the registered definitions support the requested comparison.",
                next_action="wait" if wait else "continue", wait_for=wait)


def test_checkpoint_resumes_same_task_with_its_bound_progress_and_new_request():
    with closing(sqlite3.connect(":memory:")) as db, db:
        initial = start(db, lead())
        first, second = initial["tasks"]
        original = dispatch.dispatch(db, "review-v1", first)
        sibling = dispatch.dispatch(db, "review-v1", second)
        state = dispatch.checkpoint(db, "review-v1", first, binding=original["binding"], progress=progress())
        checkpoint = state["tasks"][first]
        assert checkpoint["state"] == "ready" and checkpoint["progress_binding"]
        assert dispatch._sent(dispatch._history(db, "review-v1"), first) is None
        assert dispatch.checkpoint(db, "review-v1", first, binding=original["binding"], progress=progress()) == state
        request = dispatch.dispatch(db, "review-v1", first)
        assert request["task_id"] == original["task_id"] and request["binding"] != original["binding"]
        task = dispatch._sent(dispatch._history(db, "review-v1"), first)["task"]
        assert task["progress"]["binding"] == checkpoint["progress_binding"]
        wire = json.dumps(request["messages"])
        assert checkpoint["progress_binding"] in wire and progress()["unresolved"] in wire
        with pytest.raises(PlatformExecutionBlocked, match="role_receipt_binding_invalid") as stale:
            dispatch.collect(db, "review-v1", first, binding=original["binding"], reply=DATA)
        assert "unbound role receipt" in str(stale.value.__cause__)
        dispatch.collect(db, "review-v1", second, binding=sibling["binding"], reply=DATA)
        state = dispatch.collect(db, "review-v1", first, binding=request["binding"], reply=DATA)
        assert state["state"] == "awaiting_summary"
        book = workspace.view(db, state["notebook"])
        assert len(book["work"]) == 2 and len(book["progress"]) == 1
        work = book["work"][state["tasks"][first]["work_id"]]
        assert work["packet"]["progress"]["binding"] == checkpoint["progress_binding"]
        assert work["packet"]["progress"]["source_scope"] == {}
        event = next(row["event"] for row in dispatch._history(db, "review-v1")
                     if row["event"]["op"] == "checkpoint")
        assert event["source_scope"] == {}
        from app.research_lab import team_dispatch_summary
        assert team_dispatch_summary.preview(db, "review-v1")["binding"]


def test_due_wait_wakes_once_and_never_reissues_dispatched_request():
    now = datetime(2026, 11, 27, tzinfo=timezone.utc)
    due = now + timedelta(minutes=5)
    wait = dict(kind="due", at=due.isoformat(), purpose="Recheck the registered material status.")
    with closing(sqlite3.connect(":memory:")) as db, db:
        initial = start(db, lead())
        first, second = initial["tasks"]
        original = dispatch.dispatch(db, "review-v1", first)
        state = dispatch.checkpoint(db, "review-v1", first, binding=original["binding"], progress=progress(wait=wait))
        assert state["tasks"][first]["state"] == "waiting_input"
        assert not dispatch.wake_ready(db, "review-v1", now=now)
        sibling = dispatch.dispatch(db, "review-v1", second)
        dispatch.collect(db, "review-v1", second, binding=sibling["binding"], reply=DATA)
        assert dispatch.wake_ready(db, "review-v1", now=due)
        assert not dispatch.wake_ready(db, "review-v1", now=due + timedelta(days=1))
        request = dispatch.dispatch(db, "review-v1", first)
        assert request["binding"] != original["binding"]
        assert not dispatch.wake_ready(db, "review-v1", now=due + timedelta(days=2))
        assert dispatch.dispatch(db, "review-v1", first) == request
        rows = dispatch._history(db, "review-v1")
        assert sum(row["event"]["op"] == "wake" for row in rows) == 1


def test_progress_is_reconstructed_after_database_reopen(tmp_path):
    path = tmp_path / "review.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        initial = start(db, lead())
        first = next(iter(initial["tasks"]))
        original = dispatch.dispatch(db, "review-v1", first)
        saved = dispatch.checkpoint(db, "review-v1", first, binding=original["binding"], progress=progress())
    with closing(sqlite3.connect(path)) as db, db:
        assert dispatch.status(db, "review-v1") == saved
        request = dispatch.dispatch(db, "review-v1", first)
        assert saved["tasks"][first]["progress_binding"] in json.dumps(request["messages"])
        assert request["binding"] != original["binding"]
        assert dispatch.dispatch(db, "review-v1", first) == request


def test_only_author_task_receives_its_private_checkpoint():
    assignments = lead()
    assignments["assignments"][1]["role"] = "display"
    with closing(sqlite3.connect(":memory:")) as db, db:
        initial = start(db, assignments)
        tasks = {t["role"]: t["task_id"] for t in initial["tasks"].values()}
        original = dispatch.dispatch(db, "review-v1", tasks["data"])
        checkpoint = dict(summary="Author-only assessment of coverage.", evidence_refs=["catalog"],
                          unresolved="Which fields have usable units?", next_action="continue")
        dispatch.checkpoint(db, "review-v1", tasks["data"], binding=original["binding"], progress=checkpoint)
        for role in ("display", "data"):
            request = dispatch.dispatch(db, "review-v1", tasks[role])
            assert (checkpoint["summary"] in json.dumps(request["messages"])) == (role == "data")


def test_progress_content_and_dispatch_transition_commit_atomically(monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db, db:
        initial = start(db, lead())
        first = next(iter(initial["tasks"]))
        request = dispatch.dispatch(db, "review-v1", first)
        state = dispatch.status(db, "review-v1")
        before = workspace.view(db, state["notebook"])

        def interrupted(*args):
            raise RuntimeError("Crash before checkpoint transition.")

        with monkeypatch.context() as patch:
            patch.setattr(dispatch, "_append", interrupted)
            with pytest.raises(RuntimeError):
                dispatch.checkpoint(db, "review-v1", first, binding=request["binding"], progress=progress())
        assert workspace.view(db, state["notebook"]) == before
        assert dispatch.status(db, "review-v1") == state
        assert dispatch._sent(dispatch._history(db, "review-v1"), first)["request"] == request


def test_progress_rejects_foreign_evidence_conflicts_and_no_change():
    with closing(sqlite3.connect(":memory:")) as db, db:
        first = next(iter(start(db, lead())["tasks"]))
        request = dispatch.dispatch(db, "review-v1", first)
        with pytest.raises(ValueError, match="outside assigned"):
            dispatch.checkpoint(db, "review-v1", first, binding=request["binding"],
                                progress=progress() | dict(evidence_refs=["foreign"]))
        state = dispatch.checkpoint(db, "review-v1", first, binding=request["binding"], progress=progress())
        with pytest.raises(PlatformExecutionBlocked, match="role_receipt_binding_invalid") as conflicting:
            dispatch.checkpoint(db, "review-v1", first, binding=request["binding"],
                                progress=progress(summary="Different content on the same receipt."))
        assert "conflicting task progress" in str(conflicting.value.__cause__)
        next_request = dispatch.dispatch(db, "review-v1", first)
        with pytest.raises(ValueError, match="repeated task progress"):
            dispatch.checkpoint(db, "review-v1", first, binding=next_request["binding"], progress=progress())
        assert state["tasks"][first]["progress_binding"] == dispatch.status(db, "review-v1")["tasks"][first]["progress_binding"]


def test_rejected_submission_returns_to_the_same_task_with_its_progress():
    with closing(sqlite3.connect(":memory:")) as db, db:
        first = next(iter(start(db, lead())["tasks"]))
        request = dispatch.dispatch(db, "review-v1", first)
        saved = dispatch.checkpoint(db, "review-v1", first, binding=request["binding"], progress=progress())
        submitted = dispatch.dispatch(db, "review-v1", first)
        failed = dispatch.collect(db, "review-v1", first, binding=submitted["binding"], error="Invalid citation.")
        dispatch.feedback(db, "review-v1", first, expected_head=failed["head"], binding=submitted["binding"],
                          issue="citation", kind="format", note="Use an assigned source key.")
        resumed = dispatch.dispatch(db, "review-v1", first)
        state = dispatch.status(db, "review-v1")
        assert state["tasks"][first]["progress_binding"] == saved["tasks"][first]["progress_binding"]
        wire = json.dumps(resumed["messages"])
        assert progress()["unresolved"] in wire and "Use an assigned source key." in wire


@pytest.mark.parametrize("wait", [
    dict(kind="due", at="2026-11-27T00:00:00", purpose="Recheck."),
    dict(kind="due", at="2026-11-27T08:00:00+08:00", purpose="Recheck."),
    dict(kind="colleague", message_ref="unknown", purpose="Recheck."),
    dict(kind="evidence", ref="catalog", version="unknown", purpose="Recheck."),
])
def test_unverifiable_wait_does_not_become_a_checkpoint(wait):
    with closing(sqlite3.connect(":memory:")) as db, db:
        first = next(iter(start(db, lead())["tasks"]))
        request = dispatch.dispatch(db, "review-v1", first)
        before = dispatch.status(db, "review-v1")
        with pytest.raises(ValueError):
            dispatch.checkpoint(db, "review-v1", first, binding=request["binding"], progress=progress(wait=wait))
        assert dispatch.status(db, "review-v1") == before
