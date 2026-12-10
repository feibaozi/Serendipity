import sqlite3
from contextlib import closing

import pytest

from app.api import research_team_round as review
from app.research_lab import team_dispatch as dispatch, team_workspace as ws
from test_research_lab_chain_budget import answer, context, desc, grant
from test_team_dispatch import inputs, sample_reply


def test_feedback_keeps_independent_work_and_replans_when_evidence_stops():
    with closing(sqlite3.connect(":memory:")) as db, db:
        start = dispatch.start(db, "p", **inputs())
        def fail_data():
            req = dispatch.dispatch(db, "p", "data")
            return req, dispatch.collect(db, "p", "data", binding=req["binding"], error="Invalid citation")

        def submit(req, state, **kwargs):
            return dispatch.feedback(db, "p", "data", expected_head=state["head"], binding=req["binding"],
                                     issue="coverage", note="Check the cited catalogue entry", **kwargs)

        req, state = fail_data()
        event = submit(req, state, kind="format")
        assert event["action"] == "correct" and event["affected"] == ["data", "method"]
        assert submit(req, state, kind="format") == event
        display = dispatch.dispatch(db, "p", "display")
        dispatch.collect(db, "p", "display", binding=display["binding"], reply=sample_reply("display"))
        revised, state = fail_data()
        assert revised["binding"] != req["binding"]
        assert submit(revised, state, kind="format")["action"] == "adjudicate"
        assert dispatch.status(db, "p")["tasks"]["display"]["state"] == "returned"

        def update(text):
            book = ws.view(db, start["notebook"])
            ws.correct_source(db, start["notebook"], parent=book["head"], ref="catalog",
                              value=text, reason="Verified catalogue revision")

        ruling = submit(revised, dispatch.status(db, "p"), kind="progress", evidence_ref="catalog")
        assert ruling["action"] == "adjudicate"
        update("Verified source version 1")
        assert submit(revised, dispatch.status(db, "p"), kind="progress", evidence_ref="catalog",
                      adjudication=ruling["identity"])["action"] == "redispatch"
        for i in range(2, 8):
            req, state = fail_data()
            update(f"Verified source version {i}")
            assert submit(req, state, kind="progress", evidence_ref="catalog")["action"] == "continue"
        req, state = fail_data()
        update("Verified source version 1")
        assert submit(req, state, kind="progress", evidence_ref="catalog")["action"] == "adjudicate"
        assert dispatch.status(db, "p")["state"] == "awaiting_feedback"
        assert submit(req, dispatch.status(db, "p"), kind="delivery_changed")["action"] == "replan"


def test_source_change_after_feedback_requires_fresh_review():
    with closing(sqlite3.connect(":memory:")) as db, db:
        start = dispatch.start(db, "p", **inputs())
        req = dispatch.dispatch(db, "p", "data")
        state = dispatch.collect(db, "p", "data", binding=req["binding"], error="Invalid citation")
        assert dispatch.feedback(db, "p", "data", expected_head=state["head"], binding=req["binding"],
            issue="coverage", note="Use the approved citation key", kind="format")["action"] == "correct"
        book = ws.view(db, start["notebook"])
        ws.correct_source(db, start["notebook"], parent=book["head"], ref="catalog",
                          value="A later source version", reason="Verified revision")
        with pytest.raises(ValueError, match="evidence changed"):
            dispatch.dispatch(db, "p", "data")


def test_budget_hold_uses_existing_ledger_and_never_spends(desc):
    flow, project, manager, chain, access = context(desc, model_calls=1)
    source_grant, packet = grant(access, project, 1)
    access.invoke(source_grant, packet, "first", simulate=answer)
    root = flow.ws.root
    question, materials, version, path = review.context(root, project)
    args = inputs()["first_reply"]
    for item in args["assignments"]:
        item["refs"] = ["dataset"]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=args)
        req = dispatch.dispatch(db, version, "data")
        state = dispatch.collect(db, version, "data", binding=req["binding"], error="Invalid citation")
    event = review.coordinate_feedback(root, project, version, "data", chain_id=chain, round_number=1,
        reservation=dict(mode="simulation", reserve_tokens=10, reserve_cost_micros=10),
        expected_head=state["head"], binding=req["binding"], issue="refs", note="Use bound key", kind="format")
    assert event["action"] == "hold_resources" and event["capacity_reason"] == "budget_exhausted"
    assert manager.read(chain)["usage"]["model_calls"] == 1
    with closing(sqlite3.connect(path)) as db:
        assert dispatch.status(db, version)["tasks"]["display"]["state"] == "ready"
        with pytest.raises(ValueError, match="unbound"):
            dispatch.feedback(db, version, "data", expected_head=state["head"], binding="foreign",
                              issue="refs", note="Not this receipt", kind="format")
