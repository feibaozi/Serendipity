"""Explicit pre-compute closure over a real synthetic review journal."""
from types import SimpleNamespace
from contextlib import closing
from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from app.api import research_lab as api, research_team_actions as actions, research_team_worker as worker
from app.api import research_team_round as review
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import project_closure, team_dispatch, team_dispatch_summary
from test_project_team_review_api import clients
from test_research_lab_data_registration import commit, e
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def prepared_review(e, case):
    project = e.f.create("银行与科技盘中联动：目录能否支持同窗比较？", commit(e)["dataset_id"])
    question, materials, version, path = review.context(e.ws.root, project)
    raw = dict(initial_answer="核对同窗可比性", minimum_delivery="明确当前材料是否足以比较", assignments=[
        dict(task_ref=role, role=role, goal="核对" + role, completion_criteria="保留依据和可改变判断的缺口",
             refs=["dataset"], depends_on=["data"] if role == "method" else []) for role in ("data", "method")])
    first = compile_jobs(question, raw, review_version=version, allowed_refs=materials)
    task_ids = {task["role"]: task["task_id"] for task in first["assignments"]}
    reason = "The current catalogue cannot establish same-window comparable observations."
    with closing(sqlite3.connect(path)) as db, db:
        team_dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        for role in ("data", "method"):
            task_id = task_ids[role]
            request = team_dispatch.dispatch(db, version, task_id)
            reply = sample_reply(role, "dataset")
            if role == "data":
                reply.update(observed="Only catalogue metadata are available for review.", refs=["dataset"])
            elif case == "waiting":
                team_dispatch.checkpoint(db, version, task_id, binding=request["binding"], progress=dict(
                    summary="The catalogue has been read.", evidence_refs=["dataset"], unresolved="Coverage remains unchecked.",
                    next_action="wait", approach="Check the registered coverage update.",
                    decision_use="Decide whether a same-window design is supportable.",
                    wait_for=dict(kind="due", at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                                  purpose="Check the registered coverage update.")))
                continue
            else:
                reply.update(disposition="stop", reason=reason)
            if role == "method" and case == "failed":
                team_dispatch.collect(db, version, task_id, binding=request["binding"], error="Fixed unavailable role")
            else:
                team_dispatch.collect(db, version, task_id, binding=request["binding"], reply=reply)
    before = review.panel(e.ws.root, project, None)

    def fixed(packet):
        evidence = packet["evidence"]
        response = answer(evidence, "wait_material" if case == "side_wait" else "stop_round")
        work = {item["role"]: item for item in evidence["items"]}
        for choice in response["items"]:
            scope, status = "required", "blocked"
            if case in ("normal", "side_wait"):
                scope, status = ("side", "blocked") if choice["role"] == "data" else ("required", "satisfied")
            if work[choice["role"]]["state"] != "returned":
                scope = status = "unknown"
            choice["delivery"] = dict(scope=scope, status=status, work_id=choice["work_id"])
        if case == "exit":
            response["exit_request"] = dict(data_task_id=work["data"]["task_id"], data_work_id=work["data"]["work_id"],
                method_task_id=work["method"]["task_id"], method_work_id=work["method"]["work_id"],
                limit_index=0, alternatives_insufficient=reason)
        return response

    def submit():
        return review.summarize(e.ws.root, project, version, before["summary_version"], SimpleNamespace(summary=fixed))

    return project, version, submit


def setup_case(e, monkeypatch, case="exit"):
    project, version, submit = prepared_review(e, case)
    receipt = submit()["summary_receipt"]
    args = dict(expected_version=version, expected_summary=receipt)
    decision = actions.apply_summary(e.f, project, **args)["decision"]
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    client = clients(e, None)
    path = "/research-lab/projects/" + project
    manifest = client.get(path + "/closure-manifest").json()
    body = dict(manifest_hash=manifest["manifest_hash"], exclusions=[], exit_review=dict(
        review_version=version, summary_receipt=receipt, decision_binding=decision["binding"]))
    return client, path, project, body, decision


def test_explicit_early_closure_uses_same_lock_and_no_report(e, monkeypatch):
    client, path, project, body, d = setup_case(e, monkeypatch)
    ordinary = dict(manifest_hash=body["manifest_hash"], exclusions=[])
    assert client.post(path+"/closure-preview", json=ordinary).json()["blockers"] == ["no_started_runs"]
    for key in body["exit_review"]:
        invalid = dict(body, exit_review=dict(body["exit_review"], **{key:"0"*64}))
        assert client.post(path+"/closure-preview", json=invalid).status_code == 409
    preview = client.post(path+"/closure-preview", json=body).json()
    assert preview["can_close"] and preview["exit_brief"] == d["exit_brief"]
    assert not client.get(path+"/closure-status").json()["closed"]
    command = dict(body, preview_hash=preview["preview_hash"], confirm_close=True)
    for value in (False, 1, "true"):
        assert client.post(path+"/closure-confirmation", json=dict(command, confirm_close=value)).status_code == 422
    with project_closure.project_write(e.ws.root, project):
        assert client.post(path+"/closure-confirmation", json=command).status_code == 409
    r = client.post(path+"/closure-confirmation", json=command)
    assert r.status_code == 200, r.text
    locked = r.json()
    assert locked["closed"] and locked["manifest"]["runs"] == []
    assert locked["receipt"]["exit_review"] == body["exit_review"]
    assert client.post(path+"/closure-confirmation", json=command).json() == locked == client.get(path+"/closure-status").json()
    assert client.post(path+"/closure-confirmation", json=dict(ordinary, preview_hash=preview["preview_hash"], confirm_close=True)).status_code == 409
    assert client.get(path+"/final-export/"+locked["receipt"]["receipt_hash"]).status_code == 409
    with pytest.raises(ValueError, match="already closed"), project_closure.project_write(e.ws.root, project):
        pytest.fail("closed project accepted a writer")
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM project_closures").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM flow_v2_starts").fetchone()[0] == 0


@pytest.mark.parametrize("case", ["normal","side_wait","failed"])
def test_noncritical_review_cannot_waive_no_runs(e, monkeypatch, case):
    client, path, _, body, _ = setup_case(e, monkeypatch, case)
    assert client.post(path+"/closure-preview", json=body).status_code == 409
    assert not client.get(path+"/closure-status").json()["closed"]


def test_no_disposition_or_foreign_project(e, monkeypatch):
    project, version, submit = prepared_review(e, "exit")
    receipt = submit()["summary_receipt"]
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    client = clients(e, None)
    def draft(pid):
        path = "/research-lab/projects/" + pid
        return path, dict(exclusions=[], manifest_hash=client.get(path+"/closure-manifest").json()["manifest_hash"],
                          exit_review=dict(review_version=version, summary_receipt=receipt, decision_binding="0"*64))
    path, body = draft(project)
    assert client.post(path+"/closure-preview", json=body).status_code == 409
    binding = actions.apply_summary(e.f, project, expected_version=version, expected_summary=receipt)["decision"]["binding"]
    from app.research_lab import dialogue
    other = e.f.create("Another project.", dialogue.read_dialogue(e.ws.root, project)["dataset_id"])
    path, body = draft(other)
    body["exit_review"]["decision_binding"] = binding
    assert client.post(path+"/closure-preview", json=body).status_code == 409


@pytest.mark.parametrize("change", ["queued","running","waiting","needs_reconciliation","supplement","version","compute"])
def test_rechecks_after_human_preview(e, monkeypatch, change):
    client, path, project, body, decision = setup_case(e, monkeypatch)
    preview = client.post(path+"/closure-preview", json=body).json()
    binding = body["exit_review"]
    if change == "supplement":
        actions.submit_supplement(e.ws.root, project, expected_version=binding["review_version"],
            expected_summary=binding["summary_receipt"], expected_decision=decision["binding"],
            branch=decision["exit_brief"]["primary_gap"]["branch"], ref="dataset", value="New reviewed information.")
    elif change == "version":
        e.f.answer(project, "Changed scope.", expected_epoch=0, targets=["population"])
    elif change == "compute":
        from app.research_lab.chain_budget import ResearchChain
        ResearchChain(e.ws)
        with e.ws.connection() as db:
            db.execute("INSERT INTO chain_compute_links VALUES (?,?,?,1)", ("c"*32, "a"*32, project))
        current = client.get(path+"/closure-manifest").json()
        fresh = client.post(path+"/closure-preview", json=dict(body, manifest_hash=current["manifest_hash"])).json()
        assert not fresh["can_close"] and "unreconciled_compute_reservation" in fresh["blockers"]
    else:
        job = worker.enqueue(e.ws.root, project, binding["review_version"], lambda **kw: SimpleNamespace(chain="a"*32))
        if change != "queued":
            worker._mark(e.ws.root, job.model_dump(), change, "begin")
        blocked = client.post(path+"/closure-preview", json=body).json()
        assert not blocked["can_close"] and "team_work_outstanding" in blocked["blockers"]
    assert client.post(path+"/closure-confirmation", json=dict(body, preview_hash=preview["preview_hash"], confirm_close=True)).status_code == 409
    assert not client.get(path+"/closure-status").json()["closed"]


def test_waiting_role_work_cannot_be_presented_as_a_critical_exit_brief(e, monkeypatch):
    project, version, _ = prepared_review(e, "waiting")
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    client = clients(e, None)
    path = "/research-lab/projects/" + project
    panel = client.get(path + "/team-review").json()
    assert panel["state"] == "dispatching" and panel["summary"] is None
    assert any(task["status"] == "waiting_input" for task in panel["tasks"])
    manifest = client.get(path + "/closure-manifest").json()
    forged = dict(manifest_hash=manifest["manifest_hash"], exclusions=[], exit_review=dict(
        review_version=version, summary_receipt="0" * 64, decision_binding="0" * 64))
    assert client.post(path + "/closure-preview", json=forged).status_code == 409
    assert not client.get(path + "/closure-status").json()["closed"]
