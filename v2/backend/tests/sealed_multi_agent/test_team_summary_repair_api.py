"""The lead receives a summary receipt rejection without resending successful specialist work."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_rejected_summary_work_reference_returns_to_lead_without_replaying_data(env, monkeypatch):
    root = env.ws.root
    question = "银行与科技盘中联动：先核查登记目录的口径及限制。"
    minimum_delivery = "提交目录口径与限制。"
    project = env.f.create(question, env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="7" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, saved_evidence, rejected_raw = [], [], []
    local_bad_marker = "LOCAL_BAD_SUMMARY_MARKER_5394"

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="先核目录边界。", minimum_delivery=minimum_delivery,
                assignments=[dict(task_ref="scope", role="data", goal="核查登记字段与时点。",
                    completion_criteria="列明依据与未决限制。", refs=["dataset"], depends_on=[])])
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        elif slot == "summary":
            evidence = body["evidence"]
            saved_evidence.append(evidence)
            raw = answer(evidence, "wait_material")
            raw["items"][0]["work_id"] = "f" * 64
            raw["reason"] = local_bad_marker
            rejected_raw.append(raw)
        else:
            assert slot == "repair_summary"
            visible = json.dumps(body, ensure_ascii=False)
            good, = saved_evidence[0]["items"]
            assert question in visible and minimum_delivery in visible
            assert good["task_id"] in visible and good["work_id"] in visible
            assert "work_id" in visible
            assert local_bad_marker not in visible
            assert "rejected_reply" not in body and "original_reply" not in body
            raw = answer(saved_evidence[0], "wait_material")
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
                if job.state in ("completed", "blocked", "needs_reconciliation"):
                    break
                await asyncio.sleep(.025)
            assert job.state == "completed", (job.state, job.reason, calls)
            assert calls == ["lead", "data", "summary", "repair_summary"]
            panel = (await request("GET", base)).json()
            good, = saved_evidence[0]["items"]
            accepted, = panel["summary"]["items"]
            assert accepted["task_id"] == good["task_id"] and accepted["work_id"] == good["work_id"]
            assert panel["summary"]["next_step"] == "wait_material"
            assert panel["summary_repair"]["status"] == "accepted" and panel["summary_repair"]["attempts"] == 1
            from app.research_lab import team_dispatch_summary, team_rejection
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as journal:
                repaired = team_rejection.replay(journal, version, "summary", panel["summary_version"])
                saved = team_dispatch_summary._saved(journal, version)
                assert saved["event"]["repair_binding"] == repaired["claim"]["binding"]
                assert repaired["result"]["producer"]["slot"] == "repair_summary"
            before = list(calls)
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert (await request("GET", base)).json()["summary"] == panel["summary"]
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == 4
        assert all(result["status"] == "returned" for _, result in receipts)
        assert json.loads(receipts[2][1]["content"]) == rejected_raw[0]
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
