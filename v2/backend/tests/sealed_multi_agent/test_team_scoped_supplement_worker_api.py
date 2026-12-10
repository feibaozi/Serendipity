"""A trusted local supplement currently stays pending after resident delivery.

The provider and supplement review are fixed engineering inputs. No local
reviewer is installed to impersonate a resumed specialist or lead.
"""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport
from app.api import research_team_actions as actions, research_team_worker as worker
from app.main import create_app
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_scoped_local_supplement_remains_pending_after_resident_delivery(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行板块拉升时，大科技是否同步走弱，可能是资金腾挪吗？", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="a" * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls = []
    maintenance = []
    original_maintain = worker._maintain

    def observed_maintenance(*args, **kwargs):
        result = original_maintain(*args, **kwargs)
        maintenance.append(monotonic())
        return result

    monkeypatch.setattr(worker, "_maintain", observed_maintenance)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        stage = body["stage_origin"]["stage"] if slot == "owner_work" else None
        calls.append(dict(slot=slot, stage=stage))
        if stage == "lead":
            raw = dict(business_decision=dict(initial_answer="先核目录口径及留存边界。",
                minimum_delivery="说明当前能支持的比较设计和仍待核实的数据口径。",
                assignments=[dict(task_ref=role, role=role, goal="核对本职责材料及限制。",
                    completion_criteria="提交材料依据与未决条件。", refs=sorted(body["materials"]),
                    depends_on=[], method_delivery=None) for role in ("data", "custodian")]))
        elif slot == "data":
            raw = sample_reply("data", "dataset")
            raw["limits"] = [dict(kind="missing", text="目录尚缺对照口径的明确说明。",
                refs=["dataset"], recheck="收到已审的对照口径说明后，核对是否满足原比较设计。")]
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        else:
            assert stage == "summary", (slot, stage)
            raw = dict(business_decision=answer(body["current_business_request"]["evidence"], "wait_material"))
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
                submit = dict(review_version=version, allow_role_projection=True)
                response = await client.post(base + "/jobs", json=submit)
                assert response.status_code == 202, response.text
                deadline = monotonic() + 30
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ("completed", "blocked", "needs_reconciliation"):
                        break
                    await asyncio.sleep(.025)
                assert job.state == "completed", (job.reason, calls)
                assert job.decision["action"] == "wait_material" and job.plan is None
                prior_job = job.model_dump()
                prior_calls = list(calls)
                branch, = [key for key, value in job.decision["branches"].items() if value["role"] == "data"]
                assert "dataset" in job.decision["gates"][branch]
                scope = dict(expected_version=version, expected_summary=job.decision["summary_receipt"],
                    expected_decision=job.decision["binding"], branch=branch)
                # Trusted local review is represented by the fixed harness. The
                # material is a synthetic declaration and contains no observations.
                supplement = "已审合成口径补充：同一时段分别观察银行与科技板块，实际观测及资金身份仍未知。"
                pending = actions.submit_supplement(root, project, **scope, ref="dataset", value=supplement)
                assert pending["state"] == "pending" and pending["resume"]
                marker = monotonic()
                deadline = marker + 10
                while monotonic() < deadline and sum(stamp >= marker for stamp in maintenance) < 3:
                    await asyncio.sleep(.025)
                completed_scans = sum(stamp >= marker for stamp in maintenance)
                assert completed_scans >= 3
                after, = worker.jobs(root, project)
                assert after.model_dump() == prior_job
                assert calls == prior_calls
                assert actions.submit_supplement(root, project, **scope, ref="dataset", value=supplement) == pending
                assert (await client.get(base)).status_code == 200
                assert (await client.post(base + "/jobs", json=submit)).json()["job_id"] == job.job_id
                assert calls == prior_calls
                path = worker.review.context(root, project)[3]
                with closing(sqlite3.connect(path)) as db:
                    rows = db.execute("SELECT body FROM specialist_rounds").fetchall()
                    events = [json.loads(body)["event"] for (body,) in rows]
                source, = [event for event in events if event.get("decision") == scope["expected_decision"]
                           and event.get("branch") == branch and event.get("ref") == "dataset"]
                assert source["value"] == supplement and source["authorized_to_execute"] is False
                assert not any(event.get("op") == "consume" and event.get("resume") == pending["resume"]
                               for event in events)
                with env.ws.connection(readonly=True) as db:
                    receipts = [(ticket, json.loads(value)["status"])
                        for ticket, value in db.execute("SELECT request_key,result FROM model_receipts")]
                    counts = {table: db.execute("SELECT count(*) FROM " + table).fetchone()[0]
                        for table in ("flow_v2_approvals", "flow_v2_starts")}
                assert len(receipts) == 4 and all(status == "returned" for _, status in receipts)
                assert counts == dict(flow_v2_approvals=0, flow_v2_starts=0)
                evidence = dict(kind="fixed_provider_local_supplement_reproduction",
                    supplement_intake="trusted_internal_function_with_fixed_review",
                    user_http_supplement_route=False, job_id=job.job_id, project=project,
                    previous_summary=scope["expected_summary"], branch=branch, pending=pending,
                    maintenance_scans_after_intake=completed_scans, calls=calls,
                    returned_receipts=receipts, job_before=prior_job, job_after=after.model_dump(),
                    same_task_resumed=False, specialist_new_work=False, second_summary=False,
                    actual_official_model_calls=0, synthetic_runs=0, formal_counts=counts)
                (root / "scoped-supplement-reproduction.json").write_text(
                    json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    asyncio.run(run())
