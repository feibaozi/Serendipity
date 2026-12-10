import sqlite3
import json
from contextlib import closing
from copy import deepcopy

import pytest

from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as ws
from app.research_lab.admission import DESCRIPTION, method_catalogue
from test_team_dispatch import assignment, inputs, sample_reply
from team_primary_fixture import current_primary


def complete(db, *, fail=False, roles=("method", "data", "display"), choice=False):
    data = inputs()
    if roles != ("method", "data", "display"):
        data["decision"]["assignments"] = [assignment(r) for r in roles]
    state = current_primary(db, "p", **data)["state"]
    assert summary.status(db, "p")["state"] == "dispatching"
    with pytest.raises(ValueError, match="not awaiting"):
        summary.preview(db, "p")
    while state["state"] == "dispatching":
        task_id = next(key for key, task in state["tasks"].items() if task["state"] == "ready")
        role = state["tasks"][task_id]["role"]
        request = dispatch.dispatch(db, "p", task_id)
        reply = sample_reply(role)
        if role == "data":
            reply["limits"].append(dict(kind="quality", text="Units are unverified.", refs=["catalog"], recheck=None))
        if role == "clarification" and choice:
            reply["ambiguity"] = dict(readings=["per row", "per group"], boundary_example="Two rows in one group",
                                      question="Which denominator do you mean?")
        payload = dict(error="unavailable") if fail and role == "data" else dict(reply=reply)
        state = dispatch.collect(db, "p", task_id, binding=request["binding"], **payload)
    return state


def answer(packet, next_step="wait_material"):
    result = dict(items=[dict(task_id=i["task_id"], work_id=i["work_id"], role=i["role"], outcome="adopt" if i["state"] == "returned" else "unresolved",
                            reason="Recorded as returned." if i["state"] == "returned" else "No work available.",
                            basis=i.get("proposal") or i.get("error") or "Dependency unavailable.")
                       for i in packet["items"]], next_step=next_step, reason="Lead recommendation only.")
    if next_step == "prepare_plan":
        pairs = [(data, method) for data in packet["items"] for method in packet["items"]
                 if data["role"] == "data" and method["role"] == "method" and data["state"] == "returned"
                 and method["state"] == "returned"]
        if len(pairs) != 1:
            raise ValueError("fixed response requires an explicitly arranged unique task pair")
        data, method = pairs[0]
        result["plan_selection"] = dict(data_task_id=data["task_id"], data_work_id=data["work_id"],
                                        method_task_id=method["task_id"], method_work_id=method["work_id"])
    if next_step == "prepare_plan" and summary.confirmed_association_scope(packet):
        for item, work in zip(result["items"], packet["items"], strict=True):
            item.update(plan_readiness="ready", delivery=dict(scope="required", status="unknown", work_id=work["work_id"]))
    return result


def test_confirmed_clarification_can_preserve_revised_design_at_a_safe_stop(tmp_path):
    from app.research_lab import team_design_handoff

    with closing(sqlite3.connect(tmp_path / 'review.sqlite')) as db, db:
        complete(db)
        packet = summary.preview(db, 'p')
    binding = '7' * 64
    continued = dict(packet, user_clarifications=[dict(binding=binding, summary_receipt='a' * 64)])
    raw = dict(answer(continued, 'stop_round'), design_revision=dict(
        clarification_binding=binding, design=dict(evidence_refs=['catalog'],
            steps=['Keep separate observation units'], output='Two distinct design sections',
            stop='No matching controlled operator', execution=None)))
    normalized = summary.normalize(continued, raw)
    assert team_design_handoff.adopted(continued, normalized)['execution'] is None
    with pytest.raises(ValueError, match='exact clarification'):
        summary.normalize(continued, dict(raw, design_revision=dict(raw['design_revision'], clarification_binding='8' * 64)))
    with pytest.raises(ValueError):
        summary.normalize(packet, raw)


def test_internal_check_is_a_bound_branch_not_external_wait_or_retry():
    from app.research_lab import team_disposition

    item = dict(task_id="data", role="data", state="returned", work_id="data-work", refs=['intraday_catalogue'], depends_on=[], reply=dict(
        observed="The industry catalogue is registered.", refs=["intraday_catalogue"],
        limits=[dict(refs=["intraday_catalogue"], text="Identity not resolved.", recheck="Resolve the identity.")]))
    packet = dict(items=[item], materials={"intraday_catalogue": json.dumps(dict(partitions=[
        dict(reading_contract=dict(read_operation="lookup_industry_index"))]))}, question="Source question",
        first_reply=dict(minimum_delivery="Scope", assignments=[dict(task_id="data", role="data", refs=["intraday_catalogue"])]))
    raw = answer(packet, "check_internal") | {
        "internal_check": {"operation": "lookup_industry_index", "limit_index": 0,
                           "source_task_id": "data", "source_work_id": "data-work",
                           "data_task_id": "data", "data_work_id": "data-work"}}
    summary.validate_admission_choice(packet, summary.Summary.model_validate(raw))
    saved = dict(evidence=packet, summary=raw, receipt="summary-receipt")
    decision = team_disposition.summary_decision("project", "v1", saved)
    assert decision["action"] == "internal_check_pending" and not decision["authorized_to_execute"]
    assert decision["internal_check"]["work_id"] == "data-work" and decision["scope"] == "branch"
    assert team_disposition.summary_decision("project", "v1", saved) == decision
    different = team_disposition.summary_decision("project", "v2", saved)
    assert different["internal_check"]["binding"] != decision["internal_check"]["binding"]
    assert team_disposition.summary_decision("project", "v1", dict(saved, summary=answer(packet)))["action"] == "wait_material"
    item["local_read_evidence"] = [dict(operation="lookup_industry_index", status="not_found")]
    assert "check_internal" not in summary.output_schema(packet)["properties"]["next_step"]["enum"]
    with pytest.raises(ValueError, match="exact source"):
        summary.validate_admission_choice(packet, summary.Summary.model_validate(raw))


def test_method_evidence_need_can_request_a_new_window_after_one_point():
    from app.research_lab import team_disposition

    roles = ("data", "method")
    packet = dict(question="Synthetic window comparison", materials={"intraday_catalogue": json.dumps(
        dict(partitions=[dict(reading_contract=dict(read_operation="minute_window"))]))},
        first_reply=dict(minimum_delivery="An evidence-bound preview", assignments=[
            dict(task_id=role, role=role, refs=["intraday_catalogue"]) for role in roles]),
        items=[
            dict(task_id="data", role="data", state="returned", work_id="d", refs=['intraday_catalogue'], depends_on=[], reply=dict(observed="One point", refs=["intraday_catalogue"],
                limits=[]), local_read_evidence=[dict(operation="minute_window", status="available", result_ref="point")]),
            dict(task_id="method", role="method", state="returned", work_id="m", refs=['intraday_catalogue'], depends_on=["data"], reply=dict(evidence_need={
                "operation": "minute_window", "purpose": "Need distinct endpoint minutes."}))])
    for item in packet['items']:
        item['material_scope'] = dict(materials=deepcopy(packet['materials']),
            source_versions={ref: 'fixed-unit-scope' for ref in packet['materials']})
    raw = answer(packet, "check_internal") | {"internal_check": {"operation": "minute_window",
        "source_task_id": "method", "source_work_id": "m", "data_task_id": "data", "data_work_id": "d"}}
    assert summary.internal_check_options(packet, "data") == {}
    assert "check_internal" in summary.output_schema(packet)["properties"]["next_step"]["enum"]
    summary.validate_admission_choice(packet, summary.Summary.model_validate(raw))
    decision = team_disposition.summary_decision("p", "v", dict(evidence=packet, summary=raw, receipt="r"))
    assert decision["internal_check"]["evidence_refs"] == ["point"]
    assert decision["internal_check"]["minimum_endpoints"] == 2
    raw["items"][1]["outcome"] = "maintain"
    with pytest.raises(ValueError, match="exact source"):
        summary.validate_admission_choice(packet, summary.Summary.model_validate(raw))


def test_durable_summary_retains_all_evidence_and_is_order_idempotent(tmp_path):
    path = tmp_path / "journal.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        state = complete(db)
        data_id = next(job["task_id"] for job in state["first_reply"]["assignments"] if job["task_ref"] == "data")
        packet = summary.preview(db, "p")
        pending = summary.status(db, "p")
        assert pending["binding"] == packet["binding"] and pending["evidence"] == packet
        raw = answer(packet)
        raw["items"][0]["outcome"] = "maintain"
        saved = summary.submit(db, "p", binding=pending["binding"], reply=raw)
        assert saved["summary"] == raw and not saved["authorized_to_execute"]
        item = next(i for i in saved["evidence"]["items"] if i["role"] == "data")
        assert item["reply"] == state["tasks"][data_id]["reply"] and len(item["reply"]["limits"]) == 2
        assert item["work_id"] == state["tasks"][data_id]["work_id"]
        assert dispatch.status(db, "p") == state
        assert not ws.view(db, state["notebook"])["decisions"]
    with closing(sqlite3.connect(path)) as db, db:
        before = db.total_changes
        assert summary.status(db, "p") == saved
        raw["items"].reverse()
        assert summary.submit(db, "p", binding=packet["binding"], reply=raw) == saved
        raw["reason"] = "different"
        with pytest.raises(ValueError, match="conflicting"):
            summary.submit(db, "p", binding=packet["binding"], reply=raw)
        assert db.total_changes == before


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "basis", "failed_adopt", "blocked_maintain",
                                     "prepare_plan", "ask_user", "wrong_head"])
def test_partial_failure_preserves_valid_work_and_rejects_false_completeness(invalid):
    with closing(sqlite3.connect(":memory:")) as db, db:
        complete(db, fail=True)
        packet = summary.preview(db, "p")
        good = answer(packet)
        raw = deepcopy(good)
        by_role = {i["role"]: i for i in raw["items"]}
        binding = packet["binding"]
        if invalid == "missing":
            raw["items"].remove(by_role["display"])
        elif invalid == "duplicate":
            raw["items"].append(by_role["data"])
        elif invalid == "basis":
            by_role["display"]["basis"] = " "
        elif invalid == "failed_adopt":
            by_role["data"]["outcome"] = "adopt"
        elif invalid == "blocked_maintain":
            by_role["method"]["outcome"] = "maintain"
        elif invalid == "wrong_head":
            binding = packet["round_head"]
        else:
            raw["next_step"] = invalid
        with pytest.raises(ValueError):
            summary.submit(db, "p", binding=binding, reply=raw)
        assert summary.status(db, "p")["state"] == "awaiting_summary"
        saved = summary.submit(db, "p", binding=packet["binding"], reply=good)
        assert {i["role"]: i["state"] for i in saved["evidence"]["items"]} == {
            "method": "blocked", "data": "failed", "display": "returned"}


@pytest.mark.parametrize("saved_first", [False, True])
def test_source_edit_and_restore_invalidates_even_exact_retry(saved_first, tmp_path):
    with closing(sqlite3.connect(tmp_path / "source-restored.sqlite")) as db, db:
        state = complete(db)
        packet = summary.preview(db, "p")
        raw = answer(packet)
        if saved_first:
            summary.submit(db, "p", binding=packet["binding"], reply=raw)
        n = state["notebook"]
        original_versions = deepcopy(ws.view(db, n)["source_versions"])
        head = ws.correct_source(db, n, parent=packet["notebook_head"], ref="catalog", value="changed", reason="edit")
        ws.correct_source(db, n, parent=head, ref="catalog", value=packet["materials"]["catalog"], reason="restore")
        restored = ws.view(db, n)
        assert restored["sources"]["catalog"] == packet["materials"]["catalog"]
        assert restored["source_versions"]["catalog"] != original_versions["catalog"]
        db.commit()
        with pytest.raises(summary._VersionChanged):
            summary.submit(db, "p", binding=packet["binding"], reply=raw)
        read = summary.status(db, "p")
        assert read["state"] == "stale" and read["summary"] == (raw if saved_first else None)


@pytest.mark.parametrize("disposition,step,gaps_only", [
    ("clarify", "ask_user", False), ("design", "prepare_plan", False),
    ("wait", "wait_material", True), ("stop", "stop_round", False),
    ("design", "prepare_plan", True),
])
def test_paired_next_step_is_advice_and_rollback_is_caller_owned(disposition, step, gaps_only, monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db:
        data = inputs()
        data["question"] = "Can daily volume ratios be described per stock?"
        data["materials"]["catalog"] = "Saved schema: stock_code, trade_date, volume. No rows provided."
        data["decision"]["minimum_delivery"] = "Per-stock daily volume ratio coverage."
        data["decision"]["assignments"] = [assignment("data"), assignment("method", "data")]
        published = current_primary(db, "p", **data)
        ids = published["task_ids"]
        d = dispatch.dispatch(db, "p", ids["data"])
        evidence = sample_reply("data")
        if not gaps_only:
            evidence.update(observed="Saved schema lists stock_code, trade_date and volume.", refs=["catalog"])
        dispatch.collect(db, "p", ids["data"], binding=d["binding"], reply=evidence)
        m = dispatch.dispatch(db, "p", ids["method"])
        assert not m["authorized_to_execute"]
        wire = json.loads(m["messages"][-1]["content"])
        assert wire["methods"] == [item["method_id"] for item in method_catalogue()["items"]]
        assert [item["method_id"] for item in wire["method_scope"]] == wire["methods"]
        assert wire["catalogue_is_admission"] is False and wire["pending_data"][ids["data"]]["reply"] == evidence
        raw_method = dict(sample_reply("method"), disposition=disposition)
        if disposition == "design":
            raw_method.update(method_id=DESCRIPTION, pilot=dict(uncertainty="Coverage unknown.",
                              unit="Stock and date.", stop="Stop if no valid observations."))
            with pytest.raises(ValueError, match="unsupported method"):
                dispatch.collect(db, "p", ids["method"], binding=m["binding"], reply=dict(raw_method, method_id="other"))
        # Receipt validation must not re-open the current catalogue.
        monkeypatch.setattr("app.research_lab.specialist_pilot.method_catalogue", lambda: {"items": []})
        state = dispatch.collect(db, "p", ids["method"], binding=m["binding"], reply=raw_method)
        assert state["tasks"][ids["method"]]["reply"] == raw_method
        db.commit()
        p = summary.preview(db, "p")
        raw = answer(p, step)
        if step == "prepare_plan" and gaps_only:
            with pytest.raises(ValueError, match="cited data|visible"):
                summary.submit(db, "p", binding=p["binding"], reply=raw)
            assert summary.status(db, "p")["summary"] is None
            return
        result = summary.submit(db, "p", binding=p["binding"], reply=raw)
        assert result["summary"]["next_step"] == step and not result["authorized_to_execute"]
        db.rollback()
        assert summary.status(db, "p")["state"] == "awaiting_summary"
