import json
import sqlite3
from contextlib import closing

import pytest

from app.research_lab import team_description_plan as bridge, team_workspace as team
from app.api import research_team_round
from app.research_lab import team_dispatch, team_dispatch_summary
from app.research_lab.data_registration import register_snapshot
from app.research_lab.planning import canonical, seal
from test_research_lab_data_registration import commit, e
from test_research_lab_qdc_review import qdc
from test_team_dispatch_summary import answer


@pytest.fixture
def registered(e, qdc):
    stage = qdc[1]
    record = json.loads((stage / "admission-receipt.json").read_bytes())["registration_fixture_preview"]
    return register_snapshot(e.f, stage / "three-stocks-2026.parquet", record["spec"],
                             expected_preview_hash=record["preview_hash"], confirm_registration=True)["dataset_id"]


def notebook(db, material, *, defect=None):
    team.initialize(db)
    source = bridge.SOURCE
    items = {"description_" + r: dict(kind="open", text="Review required", refs=[source]) for r in bridge.ROLES}
    project = "local-team"
    head = team.seed(db, project, "v1", bridge.QUESTION, {source: material}, items)
    for role in bridge.ROLES:
        target = "description_" + role
        packet = team.task(db, project, role, target, [source], "Review fixed spec")
        binding = "bad" if role == "method" and defect == "wrong_binding" else material["binding"]
        raw = bridge.review_entry(role, binding)
        work = team.submit(db, packet, raw, refs=[source], proposal=canonical(raw))
        head = team.view(db, project)["head"]
        if role == "method" and defect == "pending":
            break
        adopt = role != "method" or defect != "rejected"
        head = team.decide(db, project, parent=head, work_id=work["id"], outcome="adopt" if adopt else "reject",
                           text=canonical(raw) if adopt else None, reason="Checked fixed description")
    if defect == "stale":
        head = team.correct_source(db, project, parent=head, ref=source, value={}, reason="Correction")
        head = team.correct_source(db, project, parent=head, ref=source, value=material, reason="Restore")
    return head


@pytest.mark.parametrize("scenario", ["ready", "wait_material", "stop_round", "ask_user",
                                     "wrong_version", "wrong_receipt", "changed_evidence", "changed_source",
                                     "changed_delivery", "maintain_data", "accepted_summary"])
def test_round_handoff(e, registered, scenario):
    project = e.f.create(bridge.QUESTION, registered)
    question, materials, version, path = research_team_round.context(e.ws.root, project)
    with closing(sqlite3.connect(path)) as db, db:
        team_dispatch.start(db, version, question=question, materials=materials,
            first_reply=dict(initial_answer="Use the fixed scope.", minimum_delivery="Per-stock distribution.",
            assignments=[dict(task_id=r, task_ref=r, role=r, goal="Review fixed spec.",
                              completion_criteria="Record structural readiness.", assignment="Review fixed spec.",
                              depends_on=["data"] if r == "method" else [], refs=[bridge.SOURCE])
                         for r in bridge.ROLES]))
        method = dict(disposition="design", reason="Fixed description fits.", decision_use="Report coverage.",
                      method_id=bridge.DESCRIPTION, pilot=dict(uncertainty="Coverage", unit="Stock-day", stop="Missing data"),
                      delivery_change=dict(type="unchanged", affects=[], proposal="Keep the scope.", reason="Fits."))
        if scenario == "changed_delivery":
            method["delivery_change"].update(type="alternative_metric", affects=["outcome"])
        choice = scenario == "ask_user"
        if choice:
            method.update(disposition="clarify", method_id=None, pilot=None)
        for role, reply in [("data", dict(observed="Registration matches the fixed scope.",
                                        refs=[bridge.SOURCE], limits=[])), ("method", method)]:
            request = team_dispatch.dispatch(db, version, role)
            team_dispatch.collect(db, version, role, binding=request["binding"], reply=reply)
        packet = team_dispatch_summary.preview(db, version)
        step = scenario if scenario in ("ask_user", "wait_material", "stop_round") else "prepare_plan"
        if scenario == "wait_material":
            with pytest.raises(ValueError, match="admission passed"):
                team_dispatch_summary.submit(db, version, binding=packet["binding"], reply=answer(packet, step))
            assert team_dispatch_summary.status(db, version)["state"] == "awaiting_summary"
            return
        raw = answer(packet, step)
        if scenario == "maintain_data":
            next(item for item in raw["items"] if item["role"] == "data")["outcome"] = "maintain"
            with pytest.raises(ValueError, match="selected plan submissions must be adopted"):
                team_dispatch_summary.submit(db, version, binding=packet["binding"], reply=raw)
            assert team_dispatch_summary.status(db, version)["state"] == "awaiting_summary"
            return
        saved = team_dispatch_summary.submit(db, version, binding=packet["binding"], reply=raw)
        if scenario == "accepted_summary":
            assert saved["state"] == "summarized" and not saved["authorized_to_execute"]
            return
        if scenario == "changed_evidence":
            journal = team_dispatch.status(db, version)["notebook"]
            team.correct_source(db, journal, parent=packet["notebook_head"], ref=bridge.SOURCE,
                                value="corrected", reason="New evidence")
    if scenario == "changed_source":
        e.f.answer(project, "Changed scope.", expected_epoch=0, targets=["population"])
    kwargs = dict(expected_version="other" if scenario == "wrong_version" else version,
                  expected_summary="other" if scenario == "wrong_receipt" else saved["receipt"])
    if scenario == "ready":
        before = e.f.read(project)
        plan = bridge.prepare_from_round(e.f, project, **kwargs)
        assert plan == bridge.prepare_from_round(e.f, project, **kwargs)
        assert plan["project_id"] != project and e.f.read(project) == before
        assert not plan["approved"] and not plan["execution_started"]
        spec = json.loads(materials[bridge.SOURCE])["spec"]
        assert plan["execution_spec"] == spec["execution_spec"]
        assert plan["execution_budget"] == spec["execution_budget"]
    else:
        with pytest.raises(ValueError):
            bridge.prepare_from_round(e.f, project, **kwargs)
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM flow_v2_plans").fetchone()[0] == (scenario == "ready")
        for table in ("flow_v2_approvals", "flow_v2_starts", "model_receipts"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_saved_review_prepares_only_new_pending_plan(e, registered):
    old = e.f.create("old", registered)
    before = e.f.read(old)
    material = bridge.preview(e.f, registered)
    assert bridge.preview(e.f, registered) == material
    path = e.tmp / "team.sqlite"
    with closing(sqlite3.connect(path)) as db:
        head = notebook(db, material)
        db.commit()
    args = (e.f, registered, path, "local-team")
    plan = bridge.prepare(*args, expected_head=head)
    assert plan == bridge.prepare(*args, expected_head=head)
    spec = material["spec"]
    for key in ("execution_spec", "execution_budget", "execution_code_ref"):
        assert spec[key] == plan[key]
    assert plan["method_admission"]["admission_hash"] == spec["admission_ref"]
    assert plan["project_id"] != old and e.f.read(old) == before
    assert plan["status"] == "ready_for_confirmation" and not plan["approved"] and not plan["execution_started"]
    assert "q25" in spec["report"]["statistics"] and "q75" in spec["report"]["statistics"]
    with closing(sqlite3.connect(path)) as db:
        assert team.view(db, "local-team")["head"] == head
    with e.ws.connection(readonly=True) as db:
        for table in ("flow_v2_approvals", "flow_v2_starts", "model_grants", "model_receipts"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


@pytest.mark.parametrize("defect", ["pending", "rejected", "wrong_binding", "stale", "changed_head", "extra_output"])
def test_reject_before_creating_project(e, registered, defect):
    material = bridge.preview(e.f, registered)
    if defect == "extra_output":
        material["spec"]["report"]["statistics"].append("future_return")
        material["binding"] = seal(material["spec"])
    path = e.tmp / "team.sqlite"
    with closing(sqlite3.connect(path)) as db:
        head = notebook(db, material, defect=defect)
        db.commit()
    with pytest.raises(ValueError):
        bridge.prepare(e.f, registered, path, "local-team", expected_head="old" if defect == "changed_head" else head)
    with e.ws.connection(readonly=True) as db:
        for table in ("projects", "flow_sessions", "flow_proposals", "flow_v2_plans"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_other_registered_source_is_not_qdc(e, qdc):
    with pytest.raises(ValueError, match="QDC"):
        bridge.preview(e.f, commit(e)["dataset_id"])


def test_failed_plan_save_rolls_back_only_flow(e, registered, monkeypatch):
    path = e.tmp / "team.sqlite"
    with closing(sqlite3.connect(path)) as db:
        head = notebook(db, bridge.preview(e.f, registered))
        db.commit()

    def fail_save(*args):
        raise RuntimeError("injected save failure")

    monkeypatch.setattr(type(e.f), "_save", fail_save)
    with pytest.raises(RuntimeError, match="injected"):
        bridge.prepare(e.f, registered, path, "local-team", expected_head=head)
    with e.ws.connection(readonly=True) as db:
        for table in ("projects", "flow_sessions", "flow_proposals", "flow_v2_plans"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    with closing(sqlite3.connect(path)) as db:
        assert team.view(db, "local-team")["head"] == head
