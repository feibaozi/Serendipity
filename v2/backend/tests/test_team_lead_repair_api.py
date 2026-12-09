"""The ordinary service returns a rejected paid lead reply to that lead."""
import asyncio
from copy import deepcopy
import getpass
import json
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_paid_lead_illegal_refs_returns_for_safe_repair_before_dispatch(env, monkeypatch):
    root = env.ws.root
    question = "银行与科技盘中联动：先核查登记目录的口径及限制。"
    project = env.f.create(question, env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="5" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, originals, repairs = [], [], []
    invalid_ref = "LOCAL_UNAPPROVED_LEAD_REFERENCE_4821"
    private_marker = "LOCAL_REJECTED_LEAD_ANSWER_7356"

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot in ("lead", "repair_lead"):
            raw = dict(initial_answer="先核目录边界。", minimum_delivery="提交目录口径与限制。",
                assignments=[dict(task_ref="scope", role="data", goal="核查登记字段与时点。",
                    completion_criteria="列明依据与未决限制。", refs=["dataset"], depends_on=[])])
            if slot == "lead":
                raw["initial_answer"] = private_marker
                raw["assignments"][0]["refs"] = [invalid_ref]
                originals.append(deepcopy(raw))
            else:
                repairs.append(deepcopy(body))
                wire = json.dumps(messages, ensure_ascii=False)
                assert question in wire and "dataset" in wire
                assert invalid_ref not in wire and private_marker not in wire
                assert "original_reply" not in body and "rejected_reply" not in body
                assert body["safe_errors"]["issues"]
                assert any("refs" in issue["path"] for issue in body["safe_errors"]["issues"])
        elif slot == "data":
            assert len(repairs) == 1, "No specialist should be dispatched before lead repair succeeds"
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
        # The POST client leaves immediately; the application service owns continuation.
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
            panel_response = await request("GET", base)
            assert panel_response.status_code == 200, panel_response.text
            panel = panel_response.json()
            with env.ws.connection() as db:
                receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                    "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
            # Retention of the paid rejected original is part of the red reproduction.
            assert receipts[0][1]["status"] == "returned"
            assert json.loads(receipts[0][1]["content"]) == originals[0]
            assert job.state == "completed", (job.state, job.reason, calls, panel["tasks"], panel.get("lead_repair"))
            assert calls == ["lead", "repair_lead", "data", "summary"]
            correction = panel["lead_repair"]
            assert set(correction) == {"status", "attempts", "claim_binding", "reason", "reopen_when"}
            assert correction["status"] == "accepted" and correction["attempts"] == 1
            assert correction["claim_binding"] == repairs[0]["binding"]
            task, = panel["tasks"]
            assert task["status"] == "returned" and task["role"] == "data"
            accepted, = panel["summary"]["items"]
            assert accepted["task_id"] == task["task_id"]
            before = list(calls)
            for _ in range(3):
                assert (await request("GET", base)).json()["lead_repair"] == correction
                assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == 4
        assert all(result["status"] == "returned" for _, result in receipts)
        assert not project_closure.status(root, project)["closed"]
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
