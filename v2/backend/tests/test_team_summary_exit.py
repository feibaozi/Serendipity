"""Exercise the actual summary request, receipt, read-only panel and persisted action."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

from jsonschema import Draft202012Validator
import pytest

from app.api import research_lab as api, research_team_actions as actions, research_team_round as review
from app.research_lab import team_dispatch as dispatch
from test_research_lab_data_registration import commit, e
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def prepared_review(e, case):
    root = e.ws.root
    project = e.f.create("Can recorded units be aligned?", commit(e)["dataset_id"])
    question, materials, version, path = review.context(root, project)
    reason = "Aggregate counts cannot reconstruct the missing units."
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=dict(
            initial_answer="Check the metadata.", minimum_delivery="Determine comparable units.",
            assignments=[dict(role=r, refs=["dataset"], assignment="Check "+r,
                              depends_on=["data"] if r == "method" and case != "independent" else [])
                         for r in ("data", "method")]))
        for role in ("data", "method"):
            reply = sample_reply(role, "dataset")
            if role == "data":
                reply.update(observed="No pattern in the recorded labels.", refs=["dataset"])
            else:
                reply.update(disposition="stop", reason=(
                    "The minimum comparison is complete; extra rows would only extend it."
                    if case in ("side_wait", "normal") else reason))
            req = dispatch.dispatch(db, version, role)
            if case == "failed" and role == "method":
                dispatch.collect(db, version, role, binding=req["binding"], error="Synthetic role failed.")
            else:
                dispatch.collect(db, version, role, binding=req["binding"], reply=reply)
    before = review.panel(root, project, None)
    def fixed(packet):
        assert "exit_request" in packet["instruction"]
        s = answer(packet["evidence"], "wait_material" if case == "side_wait" else "stop_round")
        for choice, item in zip(s["items"], packet["evidence"]["items"], strict=True):
            assert choice["role"] == item["role"]
            scope, status = "required", "blocked"
            if case in ("side_wait", "normal"):
                scope, status = ("side", "blocked") if item["role"] == "data" else ("required", "satisfied")
            if item["role"] == "data" and case in ("side_exit", "unknown_exit"):
                scope = "side" if case == "side_exit" else "unknown"
            if item["state"] != "returned":
                scope = status = "unknown"
            choice["delivery"] = dict(scope=scope, status=status, work_id=item["work_id"])
        if case not in ("normal", "side_wait", "failed"):
            s["exit_request"] = dict(limit_index=int(case == "wrong_limit"),
                                     alternatives_insufficient="invented" if case == "foreign_reason" else reason)
        if case == "wrong_work":
            s["items"][0]["delivery"]["work_id"] = "another-round"
        Draft202012Validator(packet["schema"]).validate(s)
        return s
    def submit():
        return review.summarize(root, project, version, before["summary_version"], SimpleNamespace(summary=fixed))
    return project, version, submit


@pytest.mark.parametrize("case", ["exit", "normal", "side_wait", "wrong_work", "wrong_limit",
                                  "foreign_reason", "independent", "side_exit", "unknown_exit"])
def test_summary_scope_from_request_to_durable_action(e, case, monkeypatch):
    root = e.ws.root
    project, version, submit = prepared_review(e, case)
    if case not in ("exit", "side_wait", "normal"):
        with pytest.raises(ValueError):
            submit()
        assert review.panel(root, project, None)["state"] == "awaiting_summary"
        return
    view = submit()
    assert view["summary"] == review.panel(root, project, None)["summary"]
    args = dict(expected_version=version, expected_summary=view["summary_receipt"])
    result = actions.apply_summary(e.f, project, **args)
    assert result == actions.apply_summary(e.f, project, **args) and result["plan"] is None
    d = result["decision"]
    if case == "exit":
        brief = view["summary"]["exit_brief"]
        monkeypatch.setattr(api, "WORKSPACE_ROOT", root)
        read = api.team_review_panel(project, provider=lambda: None)
        assert json.loads(read.body)["summary"]["exit_brief"] == brief
        assert d["exit_brief"] == brief and d["scope"] == "minimum_delivery"
        assert d["action"] == "exit_brief" and d["delivery_status"] == "blocked"
        assert brief["primary_gap"]["refs"] == ["dataset"] and brief["tried"]["reason"] == "Aggregate counts cannot reconstruct the missing units."
        assert brief["findings"][0]["text"] == "No pattern in the recorded labels."
        assert brief["minimum_supplement"] == "Provide saved rows." and brief["provider"] == "unknown"
    else:
        assert "exit_brief" not in view["summary"] and "exit_brief" not in d
        assert d["delivery_status"] == "satisfied"
        assert d["action"] == ("wait_material" if case == "side_wait" else "round_stopped")
        assert set(d["gates"]) == {"data"}
    assert not d["closed"] and not d["authorized_to_execute"]
