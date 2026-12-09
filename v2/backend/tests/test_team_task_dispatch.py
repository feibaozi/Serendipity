from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs, MetadataDependencyCycle
from app.research_lab import team_dispatch as dispatch, team_workspace as workspace
from test_team_dispatch import DATA, METHOD


def lead(*, dependent=False):
    return dict(initial_answer="Check both requested items.", minimum_delivery="Evidence and limits.",
                assignments=[
                    dict(task_ref=ref, role="data", goal="Check the catalogue.",
                         completion_criteria="Cite what the metadata supports.",
                         refs=["catalog"], depends_on=["first"] if dependent and ref == "second" else [])
                    for ref in ("first", "second")])


def start(db, raw):
    first = compile_jobs("What is supported?", raw, review_version="review-v1", allowed_refs={"catalog"})
    return dispatch.start(db, "review-v1", question="What is supported?",
                          materials={"catalog": "A synthetic catalogue."}, first_reply=first)


def test_identical_same_role_tasks_have_distinct_requests_targets_and_work():
    with closing(sqlite3.connect(":memory:")) as db, db:
        state = start(db, lead())
        first, second = state["tasks"]
        requests = {key: dispatch.dispatch(db, "review-v1", key) for key in (first, second)}
        assert first != second and all(request["role"] == "data" for request in requests.values())
        assert requests[first]["binding"] != requests[second]["binding"]
        rows = dispatch._history(db, "review-v1")
        for key, request in requests.items():
            event = dispatch._sent(rows, key)
            assert event["task_id"] == request["task_id"] == key
            assert event["task"]["target"] == "task/" + key
            assert key in json.dumps(request["messages"])
        with pytest.raises(ValueError, match="unbound"):
            dispatch.collect(db, "review-v1", second, binding=requests[first]["binding"], reply=DATA)
        for key in (first, second):
            state = dispatch.collect(db, "review-v1", key, binding=requests[key]["binding"], reply=DATA)
        assert state["state"] == "awaiting_summary"
        assert len({task["work_id"] for task in state["tasks"].values()}) == 2
        notebook = workspace.view(db, state["notebook"])
        assert {work["target"] for work in notebook["work"].values()} == {"task/" + first, "task/" + second}
        assert start(db, lead()) == state


def test_same_role_dependency_waits_for_the_exact_parent_submission():
    with closing(sqlite3.connect(":memory:")) as db, db:
        state = start(db, lead(dependent=True))
        first, second = state["tasks"]
        assert state["tasks"][second]["depends_on"] == [first]
        with pytest.raises(ValueError, match="not ready"):
            dispatch.dispatch(db, "review-v1", second)
        request = dispatch.dispatch(db, "review-v1", first)
        dispatch.collect(db, "review-v1", first, binding=request["binding"], reply=DATA)
        child = dispatch.dispatch(db, "review-v1", second)
        task = dispatch._sent(dispatch._history(db, "review-v1"), second)["task"]
        parent = json.loads(task["assignment"])["pending_team_replies"]
        assert set(parent) == {first} and parent[first]["work_id"]
        assert child["binding"] != request["binding"]


def test_method_receives_all_explicit_data_prerequisites():
    raw = lead()
    raw["assignments"].append(dict(task_ref="design", role="method", goal="Review both items.",
                                    completion_criteria="Address both limitations.", refs=["catalog"],
                                    depends_on=["first", "second"]))
    with closing(sqlite3.connect(":memory:")) as db, db:
        state = start(db, raw)
        first, second, method = state["tasks"]
        for key in (first, second):
            request = dispatch.dispatch(db, "review-v1", key)
            dispatch.collect(db, "review-v1", key, binding=request["binding"], reply=DATA)
        request = dispatch.dispatch(db, "review-v1", method)
        event = dispatch._sent(dispatch._history(db, "review-v1"), method)
        pending = event["method_packet"]["inputs"]["pending_data"]
        assert set(pending) == {first, second}
        state = dispatch.collect(db, "review-v1", method, binding=request["binding"], reply=METHOD)
        assert state["tasks"][method]["state"] == "returned"


def test_format_feedback_on_one_task_preserves_same_role_sibling():
    with closing(sqlite3.connect(":memory:")) as db, db:
        state = start(db, lead())
        first, second = state["tasks"]
        one = dispatch.dispatch(db, "review-v1", first)
        two = dispatch.dispatch(db, "review-v1", second)
        dispatch.collect(db, "review-v1", first, binding=one["binding"], error="Invalid format.")
        state = dispatch.collect(db, "review-v1", second, binding=two["binding"], reply=DATA)
        preserved = deepcopy(state["tasks"][second])
        event = dispatch.feedback(db, "review-v1", first, expected_head=state["head"],
                                  binding=one["binding"], issue="format", kind="format", note="Fix the format.")
        assert event["task_id"] == first and event["role"] == "data" and event["affected"] == [first]
        revised = dispatch.dispatch(db, "review-v1", first)
        state = dispatch.collect(db, "review-v1", first, binding=revised["binding"], reply=DATA)
        assert state["tasks"][second] == preserved
        assert revised["binding"] != one["binding"]


@pytest.mark.parametrize("bad", ["duplicate_ref", "unknown_dependency", "self_dependency", "cycle", "foreign_ref"])
def test_compilation_rejects_invalid_refs_before_journal_creation(bad):
    raw = lead()
    if bad == "duplicate_ref":
        raw["assignments"][1]["task_ref"] = "first"
    elif bad == "unknown_dependency":
        raw["assignments"][1]["depends_on"] = ["absent"]
    elif bad == "self_dependency":
        raw["assignments"][1]["depends_on"] = ["second"]
    elif bad == "cycle":
        raw["assignments"][0]["depends_on"] = ["second"]
        raw["assignments"][1]["depends_on"] = ["first"]
    else:
        raw["assignments"][0]["refs"] = ["foreign"]
    with closing(sqlite3.connect(":memory:")) as db:
        expected = MetadataDependencyCycle if bad == "cycle" else ValueError
        with pytest.raises(expected):
            start(db, raw)
        assert not db.execute("select name from sqlite_master").fetchall()
