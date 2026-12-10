"""Compare candidate and method-determination tasks through the resident service."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab import chain_budget
from app.api.research_metadata_jobs import METHOD_VALIDATION_POLICY, compile_jobs, decision_contract
from app.research_lab import team_lead_work
from jsonschema import Draft202012Validator
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_prototype_runner import sample
from app.research_lab.planning import seal


def test_method_assignment_requires_explicit_role_appropriate_delivery():
    materials = dict(dataset=json.dumps(dict(dispatch_policy=METHOD_VALIDATION_POLICY)))
    task = dict(task_ref="method", role="method", goal="Determine method",
                completion_criteria="Provide evidence", refs=["dataset"], depends_on=[])
    raw = dict(initial_answer="Review", minimum_delivery="Method", assignments=[task])
    with pytest.raises(ValueError):
        compile_jobs("Question", raw, review_version="v", allowed_refs=materials)
    task["method_delivery"] = "candidate"
    candidate = team_lead_work.signature(raw, materials)
    task["method_delivery"] = "validated_method"
    assert team_lead_work.signature(raw, materials) != candidate
    compiled = compile_jobs("Question", raw, review_version="v", allowed_refs=materials)
    assert json.loads(compiled["assignments"][0]["assignment"])["method_delivery"] == "validated_method"
    task["role"] = "data"
    with pytest.raises(ValueError):
        decision_contract(materials).model_validate(raw)
    task["method_delivery"] = None
    decision_contract(materials).model_validate(raw)
    task["method_delivery"] = "invented"
    with pytest.raises(ValueError):
        decision_contract(materials).model_validate(raw)


@pytest.mark.parametrize("determine", [False, True])
@pytest.mark.parametrize("explicit_delivery", [False, True])
def test_text_only_method_delivery_reproduction(env, monkeypatch, determine, explicit_delivery, trial=False, tamper=False, resume=False, replace=False):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：研究比较方法。", env.d["dataset_id"])
    if not explicit_delivery:
        monkeypatch.setattr(chain_budget, "TRIAL_DISPATCH_POLICY", "synthetic_trials_v4")
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="a" * 64, role_design=True)
    if explicit_delivery:
        assert chain_budget.project_status(root, project)["chain"]["dispatch_policy"] == METHOD_VALIDATION_POLICY
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls = []
    summary_packets = []
    method_steps = []
    goal = "确定并验证可上报的实验方法。" if determine else "提出待验证的候选设计。"
    design = dict(evidence_refs=["dataset"], steps=["检查合成表的有向差值。"],
                  output="比较设计。", stop="设计完成。", execution=None)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "owner_work" and body["stage_origin"]["stage"] == "lead":
            raw = dict(business_decision=dict(initial_answer="先研究方法。",
                minimum_delivery=goal, assignments=[dict(task_ref="method", role="method",
                goal=goal, completion_criteria=goal, refs=sorted(body["materials"]), depends_on=[])]))
            if explicit_delivery:
                raw["business_decision"]["assignments"][0]["method_delivery"] = (
                    "validated_method" if determine else "candidate")
                encoded = messages[0]["content"].split("\nJSON Schema: ", 1)[1]
                schema, _ = json.JSONDecoder().raw_decode(encoded)
                assert Draft202012Validator(schema).is_valid(raw)
        elif slot in ("method", "tool_method"):
            if explicit_delivery:
                if slot == "method":
                    assignment = json.loads(json.loads(body["task"]["minimum_delivery"])["assignment"])
                    source = json.loads(assignment["assignment"])
                    assert source["method_delivery"] == ("validated_method" if determine else "candidate")
                    method_steps.append((assignment["task_id"], body["task"]["question_version"]))
            if trial and slot == "method" and not ((resume or replace) and calls.count("method") == 1):
                raw = dict(tool_request=dict(op="prototype_run", prototype=sample(), method_design=design))
                if trial == "blocked":
                    raw = dict(tool_request=dict(op="prototype_capabilities"))
                if trial == "missing":
                    del raw["tool_request"]["method_design"]
                elif trial == "foreign":
                    raw["tool_request"]["method_design"] = dict(design, evidence_refs=["outside"])
                encoded = messages[0]["content"].split("严格按 JSON Schema 只返回一个 JSON 对象：", 1)[1]
                schema, _ = json.JSONDecoder().raw_decode(encoded)
                assert Draft202012Validator(schema).is_valid(raw) == (trial != "missing")
                return dict(content=json.dumps(raw), finish_reason="stop", usage=None)
            if trial and slot == "tool_method":
                receipt = json.loads(messages[-1]["content"])
                if trial == "blocked":
                    assert receipt["local_tool_receipt"]["operators"]
                elif trial in ("missing", "foreign"):
                    assert receipt["local_tool_receipt"]["status"] == "rejected"
                    assert "execution" not in receipt["local_tool_receipt"]
                else:
                    assert receipt["method_version"] == seal(design)
                    assert receipt["local_tool_receipt"]["status"] == "matched"
                    assert receipt["local_tool_receipt"]["execution"]["kind"] == "executed"
            raw = sample_reply("method", "dataset")
            raw.update(disposition="design", reason="方法已确定，可上报。",
                research_design=design)
            if trial is True and slot == "tool_method":
                raw["validation"] = dict(method_version=receipt["method_version"],
                    trial_ref=receipt["source_ref"], finding="有向差值样例与预期一致。")
                if tamper:
                    raw["research_design"] = dict(design, steps=["改为另一份未试跑的方法。"])
            elif trial == "blocked":
                raw.update(disposition="partial", research_design=None,
                    reason="已核工具目录，尚未确定可执行方法，样例未运行。",
                    method_blocked=dict(approaches=["核对实际工具目录的支持范围。"],
                        evidence_refs=[receipt["source_ref"]], unresolved="原交付仍缺正式执行能力。",
                        decision_needed="请负责人核对继续补能力或收窄交付。"))
        elif slot == "repair_method":
            rules = {item["rule"] for item in body["safe_errors"]["issues"]}
            assert ("method_version_mismatch" if tamper else "method_trial_required") in rules
            if resume:
                raw = dict(task_progress=dict(summary="收到试跑依据缺项，继续原方法验证。",
                    evidence_refs=["dataset"], unresolved="需实际验证有向差值。",
                    next_action="continue", approach="构造内联合成样例并核对输出。",
                    decision_use="匹配预期则提交对应版本的方法推荐。", wait_for=None))
            else:
                raw = dict(hold=True, reason="推荐缺少有效试跑依据。",
                           reopen_when="原任务可补做方法试验。")
        elif slot == "owner_work" and body["stage_origin"]["stage"] == "stalled_review":
            request = body["current_business_request"]
            if replace:
                raw = dict(business_decision=dict(action="replace_task", reason="原角色尚未验证，交替换任务继续试验。",
                    new_task=dict(role="method", goal=goal, completion_criteria=goal,
                        method_delivery="validated_method", refs=sorted(body["materials"]), depends_on=[],
                        approach="自拟合成输入验证有向差值。",
                        decision_use="验证通过才推荐方法，未通过则保留缺口。"), redirects=[]))
            else:
                raw = dict(business_decision=dict(action="stop_affected",
                    affected_task_ids=request["affected_task_ids"], reason="记录未验证的方法缺口，停止该分支。"))
        else:
            assert slot == "owner_work" and body["stage_origin"]["stage"] == "summary"
            evidence = body["current_business_request"]["evidence"]
            summary_packets.append(evidence)
            raw = dict(business_decision=answer(evidence, "wait_material"))
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        base = f"/api/v2/research-lab/projects/{project}/team-review"
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                        base_url="http://127.0.0.1") as client:
                version = (await client.get(base)).json()["review_version"]
                response = await client.post(base + "/jobs", json=dict(
                    review_version=version, allow_role_projection=True))
                assert response.status_code == 202, response.text
                deadline = monotonic() + (60 if replace else 20)
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ("completed", "blocked", "needs_reconciliation"):
                        break
                    await asyncio.sleep(.025)
                assert job.state == "completed", (job.reason, calls)
                if replace:
                    item, = [value for value in summary_packets[0]["items"] if value["state"] == "returned"]
                    assert len(method_steps) == 2 and method_steps[0][0] != method_steps[1][0]
                else:
                    item, = summary_packets[0]["items"]
                rejected = explicit_delivery and determine and (trial not in (True, "blocked") or tamper)
                if rejected:
                    assert item["state"] != "returned" and not item.get("work_id")
                else:
                    assert item["state"] == "returned"
                    assert item["reply"]["disposition"] == ("partial" if trial == "blocked" else "design")
                    expected_reason = ("已核工具目录，尚未确定可执行方法，样例未运行。" if trial == "blocked"
                                       else "方法已确定，可上报。")
                    assert item["reply"]["reason"] == expected_reason
                expected = ["owner_work", "method", "tool_method", "owner_work"] if trial else [
                    "owner_work", "method", "owner_work"]
                if rejected:
                    expected.insert(-1, "repair_method")
                    expected.insert(-1, "owner_work")
                if resume:
                    expected = ["owner_work", "method", "repair_method", "method", "tool_method", "owner_work"]
                    assert len(method_steps) == 2
                    assert method_steps[0][0] == method_steps[1][0]
                    assert method_steps[0][1] != method_steps[1][1]
                if replace:
                    expected = ["owner_work", "method", "repair_method", "owner_work", "method", "tool_method", "owner_work"]
                assert calls == expected
                assert (root / "prototype-attempts").exists() == (trial is True)
                with env.ws.connection(readonly=True) as db:
                    assert db.execute("SELECT count(*) FROM flow_v2_starts").fetchone()[0] == 0
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    events = db.execute("SELECT body FROM specialist_rounds").fetchall()
                    if resume:
                        from app.research_lab import team_dispatch, team_primary_repair, team_rejection, team_action_repair
                        rows = team_dispatch._history(db, version)
                        resumed, = [row["event"]["action_receipt"] for row in rows
                                    if row["event"]["op"] == "action_repair_begin"]
                        family = team_action_repair.action_family(db, version, resumed)
                        assert family["status"] == "accepted" and family["application"]
                        assert sum(row["event"]["op"] == "checkpoint" for row in rows) == 1
                        with pytest.raises(ValueError):
                            team_action_repair.action_family(db, version, dict(resumed, origin_stage="task_action"))
                        final_only = dict(family["origin"], schema=family["origin"]["schema"]["oneOf"][0])
                        with pytest.raises(ValueError):
                            team_rejection.validate_task_continuation(final_only, family["result"]["raw"])
                        bad = dict(family["result"]["raw"]["task_progress"], next_action="wait")
                        with pytest.raises(ValueError):
                            team_rejection.validate_task_continuation(family["origin"], dict(task_progress=bad))
                        before_rows = db.execute("SELECT count(*) FROM specialist_rounds").fetchone()[0]
                        with db:
                            team_primary_repair.receive(db, version, resumed["task_id"],
                                packet=family["claim"], raw=family["result"]["raw"], producer=resumed["producer"])
                        assert db.execute("SELECT count(*) FROM specialist_rounds").fetchone()[0] == before_rows
                assert events
                before = list(calls)
                assert (await client.get(base)).status_code == 200
                assert (await client.post(base + "/jobs", json=dict(
                    review_version=version, allow_role_projection=True))).json()["job_id"] == job.job_id
                assert calls == before
                (root / "method-delivery-reproduction.json").write_text(json.dumps(dict(
                    task_goal=goal, job=job.model_dump(), owner_evidence=summary_packets,
                    calls=calls, synthetic_attempts=int(trial is True), formal_starts=0), ensure_ascii=False), encoding="utf-8")

    asyncio.run(run())


def test_method_trial_binds_design_before_actual_execution(env, monkeypatch):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial=True)


@pytest.mark.parametrize("invalid", ["missing", "foreign"])
def test_invalid_method_trial_never_launches_runner(env, monkeypatch, invalid):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial=invalid)


def test_changed_recommendation_cannot_borrow_original_trial(env, monkeypatch):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial=True, tamper=True)


def test_method_capability_gap_reaches_owner_with_actual_evidence(env, monkeypatch):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial="blocked")


def test_rejected_method_resumes_original_task_then_runs_trial(env, monkeypatch):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial=True, resume=True)


def test_owner_replacement_preserves_method_contract_then_receives_trial(env, monkeypatch):
    test_text_only_method_delivery_reproduction(env, monkeypatch, True, True, trial=True, replace=True)
