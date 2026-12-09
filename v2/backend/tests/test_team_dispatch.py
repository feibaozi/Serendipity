import json
import sqlite3
from contextlib import closing
from copy import deepcopy

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as ws, team_owner_work as owner
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from team_primary_fixture import current_primary, prepare_lead


def assignment(role, *parents):
    return dict(task_ref=role, role=role, goal="Check " + role,
                completion_criteria="Cite evidence and limitations.",
                refs=["catalog"], depends_on=list(parents))


def inputs():
    return dict(question="Which items have coverage?", materials={"catalog": "A synthetic catalogue."},
                decision=dict(initial_answer="Coverage needs checking.", minimum_delivery="Coverage table",
                                 assignments=[assignment("method", "data"), assignment("data"),
                                              assignment("display")]))


DATA = dict(observed="Catalogue exists.", refs=["catalog"], limits=[])
METHOD = dict(disposition="partial", reason="Coverage not measured.", decision_use="Only report the catalogue.",
              method_id=None, pilot=None, delivery_change=dict(type="unchanged", affects=[],
              proposal="Keep the coverage table.", reason="Same deliverable."))


def sample_reply(role, ref="catalog", quote="A synthetic catalogue."):
    """Synthetic raw replies for HTTP integration tests only, never a live default."""
    return {
        "data": dict(observed=None, refs=[], limits=[dict(kind="missing", text="No observation rows.",
                                                          refs=[ref], recheck="Provide saved rows.")]),
        "method": deepcopy(METHOD),
        "clarification": dict(refs=[ref], reason="No scope choice needed.", ambiguity=None),
        "display": dict(refs=[ref], form="text", unit=None, denominator=None, caveat="No rows."),
        "challenge": dict(refs=[ref], claim_ref=ref, quote=quote, verdict="unknown", basis=None,
                          reason="No independent comparison."),
        "observer": dict(refs=[ref], category="design_gap", expected="Rows.", observed="Catalogue only.",
                         impact="No counts.", disposition="Pending review.", recognition="Check coverage."),
        "custodian": dict(refs=[ref], asset_ref=ref, disposition="retain", reason="Referenced material.",
                          unresolved_checks=[]),
    }[role]


def test_partial_note_replay_requires_the_same_authored_fields(tmp_path):
    with closing(sqlite3.connect(tmp_path / "notes.sqlite")) as db, db:
        task = current_primary(db, "p", **inputs())["task_ids"]["data"]
        original = dict(summary="Catalogue examined.", evidence_refs=["catalog"],
                        unresolved="Coverage unknown.", next_action="continue")
        first = dispatch.dispatch(db, "p", task)
        dispatch.checkpoint(db, "p", task, binding=first["binding"], progress=original)
        second = dispatch.dispatch(db, "p", task)
        change = dict(unresolved="Units still unknown.", next_action="continue")
        def save(fields):
            return dispatch.checkpoint(db, "p", task, binding=second["binding"], progress=fields)

        state = save(change)
        assert state["tasks"][task]["progress"]["summary"] == original["summary"]
        assert save(change) == state
        with pytest.raises(PlatformExecutionBlocked):
            save({**original, **change})
        third = dispatch.dispatch(db, "p", task)
        dispatch.checkpoint(db, "p", task, binding=third["binding"], progress=original)
        with pytest.raises(PlatformExecutionBlocked):
            dispatch.checkpoint(db, "p", task, binding=third["binding"],
                                progress=dict(unresolved=original["unresolved"], next_action="continue"))


def test_durable_dependency_round_and_duplicate_posts(tmp_path):
    path = tmp_path / "local.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        published = current_primary(db, "p", **inputs())
        initial, ids, receipt = (published[key] for key in ("state", "task_ids", "receipt"))
        assert dispatch.publish_primary(db, "p", receipt) == published["publication"]["binding"]
        assert initial["tasks"][ids["method"]]["state"] == "waiting"
        with pytest.raises(ValueError, match="not ready"):
            dispatch.dispatch(db, "p", ids["method"])
        req = dispatch.dispatch(db, "p", ids["data"])
        assert req["manifest"]["skills"] == ["K2"] and "K2：" in req["messages"][0]["content"]
        assert req == dispatch.dispatch(db, "p", ids["data"])
    with closing(sqlite3.connect(path)) as db, db:
        assert dispatch.dispatch(db, "p", ids["data"]) == req
        with pytest.raises(PlatformExecutionBlocked, match="role_receipt_binding_invalid") as unbound:
            dispatch.collect(db, "p", ids["display"], binding=req["binding"], reply=DATA)
        assert "unbound" in str(unbound.value.__cause__)
        with pytest.raises(ValueError):
            dispatch.collect(db, "p", ids["data"], binding=req["binding"], reply=dict(DATA, refs=["foreign"]))
        with pytest.raises(ValueError, match="not observational"):
            dispatch.collect(db, "p", ids["data"], binding=req["binding"], reply=dict(DATA, refs=["_question"]))
        with pytest.raises(ValueError):
            dispatch.collect(db, "p", ids["data"], binding=req["binding"], reply=dict(DATA, refs=None))
        assert dispatch.status(db, "p")["tasks"][ids["data"]]["state"] == "dispatched"
        state = dispatch.collect(db, "p", ids["data"], binding=req["binding"], reply=DATA)
        assert state == dispatch.collect(db, "p", ids["data"], binding=req["binding"], reply=DATA)
        with pytest.raises(PlatformExecutionBlocked, match="role_receipt_binding_invalid") as conflicting:
            dispatch.collect(db, "p", ids["data"], binding=req["binding"], error="lost")
        assert "conflicting" in str(conflicting.value.__cause__)
        m = dispatch.dispatch(db, "p", ids["method"])
        assert m["manifest"]["skills"] == ["K3"] and "K3：" in m["messages"][0]["content"]
        opinion = json.loads(m["messages"][1]["content"])["dependency_opinions"][ids["data"]]
        assert opinion["source_work_id"] == state["tasks"][ids["data"]]["work_id"]
        assert opinion["evidence_refs"] == ["catalog"] and not opinion["full_submission_included"]
        assert opinion["opinion"]["data_tool_counts"] == dict(qualified_nonempty=0, registered=0, inspected=0, adopted=0)
        dispatch.collect(db, "p", ids["method"], binding=m["binding"], reply=METHOD)
        d = dispatch.dispatch(db, "p", ids["display"])
        state = dispatch.collect(db, "p", ids["display"], binding=d["binding"], error="Unavailable")
        assert state["state"] == "awaiting_summary"
        assert {ref:state["tasks"][task_id]["state"] for ref,task_id in ids.items()} == dict(
            method="returned", data="returned", display="failed")
        history = deepcopy(dispatch._history(db, "p"))
        assert dispatch.publish_primary(db, "p", receipt) == published["publication"]["binding"]
        assert owner.receive(db, "p", receipt["owner_work_id"], step_binding=receipt["step_binding"],
            raw=dict(business_decision=inputs()["decision"]), producer=receipt["producer"])["state"] == "completed"
        assert dispatch._history(db, "p") == history and dispatch.status(db, "p") == state
        s = ws.view(db, state["notebook"])
        assert len(s["work"]) == 2 and not s["decisions"] and not state["authorized_to_execute"]
        basis = ws.work_basis(s["work"][state["tasks"][ids["method"]]["work_id"]])
        assert basis["scope_refs"] == ["_question"] and not basis["evidence_refs"]


def test_all_fixed_http_samples_are_collectable():
    with closing(sqlite3.connect(":memory:")) as db, db:
        data = inputs()
        data["decision"]["assignments"] = [assignment(r) for r in dispatch.TARGET]
        published = current_primary(db, "p", **data)
        for ref,task_id in published["task_ids"].items():
            req = dispatch.dispatch(db, "p", task_id)
            state = dispatch.collect(db, "p", task_id, binding=req["binding"], reply=sample_reply(ref))
        assert state["state"] == "awaiting_summary"


def test_failure_blocks_only_descendants():
    with closing(sqlite3.connect(":memory:")) as db, db:
        data = inputs()
        data["decision"]["assignments"].append(assignment("observer", "method"))
        published = current_primary(db, "p", **data)
        ids = published["task_ids"]
        r = dispatch.dispatch(db, "p", ids["data"])
        s = dispatch.collect(db, "p", ids["data"], binding=r["binding"], error="Unavailable")
        assert [s["tasks"][ids[k]]["state"] for k in ("method", "observer", "display")] == ["blocked", "blocked", "ready"]
        with pytest.raises(ValueError, match="not ready"):
            dispatch.dispatch(db, "p", ids["observer"])
        d = dispatch.dispatch(db, "p", ids["display"])
        s = dispatch.collect(db, "p", ids["display"], binding=d["binding"], reply=dict(
            refs=["catalog"], form="text", unit=None, denominator=None, caveat="No rows."))
        assert s["state"] == "awaiting_summary"


@pytest.mark.parametrize("bad", ["cycle", "unknown", "duplicate", "scope", "extra"])
def test_invalid_first_decision_keeps_preparation_and_known_rejection_without_publication(bad, tmp_path):
    data = inputs()
    jobs = data["decision"]["assignments"]
    if bad == "cycle":
        jobs[1]["depends_on"] = ["method"]
    elif bad == "unknown":
        jobs[0]["depends_on"] = ["other"]
    elif bad == "duplicate":
        jobs.append(deepcopy(jobs[1]))
    elif bad == "scope":
        jobs[0]["refs"] = ["_question"]
    else:
        jobs[0]["execute"] = True
    with closing(sqlite3.connect(tmp_path / "invalid.sqlite")) as db, db:
        claim = prepare_lead(db, "p", question=data["question"], materials=data["materials"])
        original = deepcopy(dispatch._history(db, "p"))
        raw = dict(business_decision=data["decision"])
        result = owner.receive(db, "p", claim["owner_work_id"], step_binding=claim["packet"]["binding"],
            raw=raw, producer=claim["producer"])
        known = owner.require_known_result(db, "p", claim["owner_work_id"], claim["packet"]["binding"])
        assert result["state"] == known["status"] == "rejected"
        assert known["safe_errors"]["issues"]
        assert owner.replay(db, "p", claim["owner_work_id"])["steps"][0]["raw"] == raw
        state = dispatch.status(db, "p")
        assert state["phase"] == "preparing" and not state["tasks"] and state["first_reply"] is None
        assert state["primary_publication"] is None and dispatch._history(db, "p") == original
        notebook = ws.view(db, state["notebook"])
        assert set(notebook["items"]) == {"scope"} and not notebook["work"]
        db.commit()  # Preserve the known rejection if a later assertion exposes a fixture mismatch.


def test_caller_rollback_and_conflicting_publication(tmp_path):
    with closing(sqlite3.connect(tmp_path / "publication.sqlite")) as db:
        with pytest.raises(ValueError, match="not initialized"):
            dispatch.status(db, "p")
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()
        published = current_primary(db, "p", **inputs())
        initial = published["state"]
        db.commit()
        receipt = published["receipt"]
        changed_raw = deepcopy(inputs()["decision"])
        changed_raw["initial_answer"] = "Replace the round"
        with pytest.raises(PlatformExecutionBlocked, match="owner_step_binding_invalid") as conflict:
            owner.receive(db, "p", receipt["owner_work_id"], step_binding=receipt["step_binding"],
                raw=dict(business_decision=changed_raw), producer=receipt["producer"])
        assert "conflicting owner response" in str(conflict.value.__cause__)
        changed_receipt = deepcopy(receipt)
        changed_receipt["result_binding"] = "f" * 64
        with pytest.raises(ValueError, match="conflicting second primary publication"):
            dispatch.publish_primary(db, "p", changed_receipt)
        assert dispatch.require_primary_publication(db, "p") == published["publication"]
        dispatch.dispatch(db, "p", published["task_ids"]["data"])
        db.rollback()
        assert dispatch.status(db, "p") == initial
