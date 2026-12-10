"""Lead repair wait and retry outcomes before any specialist task exists."""
import asyncio
from copy import deepcopy
import getpass
import json
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("outcome", ["hold", "no_progress", "malformed_hold_then_correct"])
def test_lead_repair_before_task_creation_lifecycle(env, monkeypatch, outcome):
    root = env.ws.root
    question = "银行与科技盘中联动：先核查登记目录的口径及限制。"
    project = env.f.create(question, env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="4" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, originals, repairs = [], [], []
    illegal_ref = "LOCAL_ILLEGAL_LEAD_REFERENCE_6928"
    raw_marker = "LOCAL_BAD_LEAD_ANSWER_2846"
    malformed_marker = "LOCAL_BAD_HOLD_ANSWER_5932"
    hold = dict(hold=True, reason="引用边界尚待负责人核清。", reopen_when="获得可核查的获准引用后重开。")
    valid = dict(initial_answer="先核目录边界。", minimum_delivery="提交目录口径与限制。",
        assignments=[dict(task_ref="scope", role="data", goal="核查登记字段与时点。",
            completion_criteria="列明依据与未决限制。", refs=["dataset"], depends_on=[])])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = deepcopy(valid)
            raw["initial_answer"] = raw_marker
            raw["assignments"][0]["refs"] = [illegal_ref]
            originals.append(deepcopy(raw))
        elif slot == "repair_lead":
            repairs.append(deepcopy(body))
            assert len(repairs) <= 3, "Lead repair made unchanged claims indefinitely"
            wire = json.dumps(messages, ensure_ascii=False)
            assert question in wire and "dataset" in wire
            assert all(marker not in wire for marker in (illegal_ref, raw_marker, malformed_marker))
            assert body["safe_errors"]["issues"]
            if outcome == "hold":
                raw = deepcopy(hold)
            elif outcome == "no_progress":
                raw = deepcopy(originals[0])
                raw["initial_answer"] = "同一引用缺口，用另一句话重新解释。"
            elif len(repairs) == 1:
                raw = dict(hold=True, reason=malformed_marker)
            else:
                assert dict(path=["reopen_when"], rule="schema_validation") in body["safe_errors"]["issues"]
                raw = deepcopy(valid)
        elif slot == "data":
            assert outcome == "malformed_hold_then_correct" and len(repairs) == 2
            raw = sample_reply("data", "dataset")
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            submit = dict(review_version=version, allow_role_projection=True)
            queued = await request("POST", base + "/jobs", json=submit)
            assert queued.status_code == 202, queued.text
            deadline = monotonic() + 12
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ("completed", "waiting", "blocked", "needs_reconciliation"):
                    break
                await asyncio.sleep(.025)
            response = await request("GET", base)
            assert response.status_code == 200, response.text
            panel = response.json()
            correction = panel.get("lead_repair")
            expected_state = "completed" if outcome == "malformed_hold_then_correct" else "waiting"
            assert job.state == expected_state, (job.state, job.reason, calls, correction)
            expected_status = "accepted" if outcome == "malformed_hold_then_correct" else outcome
            assert correction["status"] == expected_status
            assert correction["attempts"] == len(repairs)
            assert correction["claim_binding"] == repairs[-1]["binding"]
            if outcome == "malformed_hold_then_correct":
                assert calls == ["lead", "repair_lead", "repair_lead", "data", "summary"]
                assert repairs[1]["parent_claim_binding"] == repairs[0]["binding"]
                assert repairs[1]["binding"] != repairs[0]["binding"]
                task, = panel["tasks"]
                assert task["status"] == "returned"
                assert panel["summary"]["next_step"] == "wait_material"
            else:
                assert calls == ["lead", "repair_lead"]
                assert job.reason == "lead_repair_" + outcome
                assert panel["tasks"] == [] and panel["summary"] is None
                assert panel["can_start"] is False
                if outcome == "hold":
                    assert correction["reason"] == hold["reason"] and correction["reopen_when"] == hold["reopen_when"]
            before = list(calls)
            for _ in range(3):
                assert (await request("GET", base)).json()["lead_repair"] == correction
                assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == len(calls)
        assert all(result["status"] == "returned" for _, result in receipts)
        assert json.loads(receipts[0][1]["content"]) == originals[0]
        if outcome == "malformed_hold_then_correct":
            assert json.loads(receipts[1][1]["content"]) == dict(hold=True, reason=malformed_marker)
        assert not project_closure.status(root, project)["closed"]
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
