from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_consultation as consult, team_dispatch as dispatch
from test_team_dispatch import assignment, METHOD


ASK = dict(question="Does the label mark the end?", decision_use="Determine window alignment.", refs=["dictionary"])


def make_round(tmp_path, outcome="supported", *, private=False):
    connect = lambda: sqlite3.connect(tmp_path/"round.sqlite")
    with closing(connect()) as db, db:
        dispatch.start(db,"v",question="Do the two sensor series share an observation window?",
            materials={"dictionary":"Samples are labelled by interval end." if outcome=="supported" else "Time zone is UTC; label boundary not stated.",
                       "only_method":"Private method note."},
            first_reply=dict(initial_answer="Check clock and coverage.",minimum_delivery="Two branch readings.",
                assignments=[dict(assignment("data"),refs=["dictionary"]),
                             dict(assignment("method"),refs=["dictionary","only_method"] if private else ["dictionary"])]))
        parent=dispatch.dispatch(db,"v","method",consultation=True)["binding"]
    return connect,parent


@pytest.mark.parametrize("outcome",["supported","unknown","lost"])
def test_reply_returns_once_to_original_owner(tmp_path,outcome):
    connect,parent=make_round(tmp_path,outcome)
    ask=ASK
    with closing(connect()) as db,db:
        with pytest.raises(ValueError,match="scope"):
            consult.submit_task(db,"v",parent,dict(ask,refs=["only_method"]))
        child=consult.submit_task(db,"v",parent,ask)
    calls=[]
    def provider(role,ticket,packet):
        calls.append((role,ticket))
        assert packet["parent"]==parent and set(packet["materials"])=={"dictionary"}
        if role=="data":
            if outcome=="lost":raise TimeoutError()
            return dict(status=outcome,finding=packet["materials"]["dictionary"],
                        refs=["dictionary"])
        assert packet["answer"]["status"]==outcome and packet["original"]
        return dict(METHOD,reason=packet["answer"]["finding"],decision_use=(
            "Align both series on interval end." if outcome=="supported" else "Report coverage only; withhold alignment."))
    if outcome=="lost":
        with pytest.raises(TimeoutError):consult.advance(connect,"v",parent,provider)
    expected="claimed" if outcome=="lost" else "returned"
    assert consult.advance(connect,"v",parent,provider)==expected
    with closing(connect()) as db,db:
        assert consult.submit_task(db,"v",parent,ask)==child
        state=dispatch.status(db,"v")
        assert state["tasks"]["method"]["state"]==("dispatched" if outcome=="lost" else "returned")
        assert state["tasks"]["data"]["state"]=="ready"
    assert consult.advance(connect,"v",parent,provider)==expected
    assert [r for r,_ in calls]==(["data"] if outcome=="lost" else ["data","method"])
    assert len(set(t for _,t in calls))==len(calls)


def test_method_private_origin_cannot_forward_free_text(tmp_path):
    connect, parent = make_round(tmp_path, private=True)
    with closing(connect()) as db, db:
        with pytest.raises(ValueError, match="scope"):
            consult.submit_task(db, "v", parent, dict(ASK, question="Is the unpublished assumption valid?"))
        assert not consult.history(db, consult._subject("v", parent))


@pytest.mark.parametrize("stage", ["submit", "data", "method"])
def test_stale_workspace_before_send(tmp_path, stage):
    connect, parent = make_round(tmp_path)
    with closing(connect()) as db, db:
        if stage != "submit":
            consult.submit_task(db, "v", parent, ASK)
        if stage == "method":
            db.commit()
            tickets = []
            def interrupt(role, ticket, packet):
                tickets.append(ticket)
                raise TimeoutError()
            with pytest.raises(TimeoutError):
                consult.advance(connect, "v", parent, interrupt)
            consult.reconcile(db, "v", parent, tickets[0], dict(status="unknown", finding="Unknown.", refs=[]))
        task = dispatch._sent(dispatch._history(db, "v"), "method")["task"]
        consult.workspace.submit(db, task, {}, refs=["dictionary"], proposal="Other pending work.")
    with closing(connect()) as db, db, pytest.raises(ValueError, match="stale"):
        if stage == "submit":
            consult.submit_task(db, "v", parent, ASK)
        else:
            consult.advance(connect, "v", parent, lambda *a: pytest.fail("sent stale task"))


def test_reconcile_each_committed_claim_without_resend(tmp_path):
    connect, parent = make_round(tmp_path)
    with closing(connect()) as db, db:
        consult.submit_task(db, "v", parent, ASK)
    calls = []
    def interrupt(role, ticket, packet):
        calls.append((role, ticket))
        raise TimeoutError()
    for role, op, raw in [("data", "answer", dict(status="unknown", finding="Unknown.", refs=[])),
                          ("method", "returned", METHOD)]:
        with pytest.raises(TimeoutError):
            consult.advance(connect, "v", parent, interrupt)
        assert consult.advance(connect, "v", parent, interrupt) == "claimed"
        actual, ticket = calls[-1]
        assert actual == role
        with closing(connect()) as db, db:
            with pytest.raises(ValueError, match="unbound"):
                consult.reconcile(db, "v", parent, "wrong", raw)
            assert consult.reconcile(db, "v", parent, ticket, raw) == op
            assert consult.reconcile(db, "v", parent, ticket, raw) == op
            with pytest.raises(ValueError, match="conflicting"):
                consult.reconcile(db, "v", parent, ticket, {})
    assert consult.advance(connect, "v", parent, interrupt) == "returned"
    assert [role for role, _ in calls] == ["data", "method"]
