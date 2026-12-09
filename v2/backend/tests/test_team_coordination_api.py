"""An in-flight task dependency is reviewed by the lead before the owner's next step."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_coordination, team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_lead_revises_runtime_dependency_while_independent_work_commits(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：分别核查目录解释、覆盖依据与材料留存。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="4" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    target_entered, target_release, decision_sent = Event(), Event(), Event()
    calls, owner_inputs, identities, coordination_inputs = [], [], {}, []
    requirement = "解释目录口径前，需要覆盖任务明确实际数据可用性。"

    def assignment(body):
        return json.loads(json.loads(body["minimum_delivery"])["assignment"])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="先分工核查资料。", minimum_delivery="提供目录解释、覆盖与留存意见。",
                assignments=[dict(task_ref=ref, role=role, goal=goal, completion_criteria="提交依据和未决项。",
                                  refs=["dataset"], depends_on=[])
                             for ref, role, goal in (("owner", "data", "解释目录可用性"),
                                                    ("coverage", "observer", "核查实际覆盖依据"),
                                                    ("archive", "custodian", "核对材料留存范围"))])
        elif slot == "data":
            current = assignment(body)
            owner_inputs.append(body)
            if len(owner_inputs) == 1:
                identities["owner"] = current["task_id"]
                assert "team_tasks" in current, "the owner needs the actual current task inventory to name a dependency"
                tasks = current["team_tasks"]
                target, = [task for task in tasks if task["role"] == "observer"]
                identities["target"] = target["task_id"]
                raw = dict(coordination_request=dict(kind="dependency", requirement=requirement,
                    impact="这项依赖只影响目录解释，材料留存可独立交付。",
                    related_task_ids=[target["task_id"]], refs=["dataset"]))
            else:
                assert target_release.is_set()
                target = current["pending_team_replies"][identities["target"]]
                assert target["role"] == "observer" and target["work_id"]
                assert target["reply"]["observed"] == "目录存在但尚无实际覆盖统计。"
                raw = sample_reply("data", "dataset")
        elif slot == "observer":
            target_entered.set()
            assert target_release.wait(25), "controlled target was not released"
            raw = sample_reply("observer", "dataset")
            raw["observed"] = "目录存在但尚无实际覆盖统计。"
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        elif slot == "coordination":
            coordination_inputs.append(body)
            visible = json.dumps(body, ensure_ascii=False)
            assert requirement in visible
            assert all(task_id in visible for task_id in identities.values())
            assert not target_release.is_set()
            raw = dict(action="revise_dependencies", reason="解释任务确需覆盖意见，其他分支继续。",
                dependencies=[dict(task_id=identities["owner"], depends_on=[identities["target"]])],
                task_order=[], stopped_task_ids=[])
            decision_sent.set()
        else:
            assert slot == "summary"
            assert len(body["evidence"]["items"]) == 3
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    def state(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            return team_dispatch.status(db, version)

    async def wait_until(check, label):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        raise AssertionError((label, calls))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            submit = dict(review_version=version, allow_role_projection=True)
            try:
                queued = await request("POST", base + "/jobs", json=submit)
                assert queued.status_code == 202, queued.text
                assert await asyncio.to_thread(target_entered.wait, 10), calls
                assert await asyncio.to_thread(decision_sent.wait, 10), calls
                def applied():
                    current = state(version)
                    owner = current["tasks"][identities["owner"]]
                    independent = next(task for task in current["tasks"].values() if task["role"] == "custodian")
                    if owner["depends_on"] == [identities["target"]] and independent["state"] == "returned":
                        return current
                    return None
                current = await wait_until(applied, "lead dependency decision and independent work committed")
                owner = current["tasks"][identities["owner"]]
                assert owner["state"] in ("waiting", "waiting_input") and owner.get("work_id") is None
                assert len(owner_inputs) == 1
                assert current["tasks"][identities["target"]]["state"] == "dispatched"
                assert "summary" not in calls and not target_release.is_set()
                case_id, = current["coordinations"]
                with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                    record = team_coordination.replay(db, version, case_id)
                assert record["status"] == "applied"
                assert record["request"]["task_id"] == identities["owner"]
                assert record["request"]["request"]["related_task_ids"] == [identities["target"]]
                assert record["claim"]["origin_request_binding"] == record["request_binding"]
                assert record["claim"]["requester"]["binding"] == record["request"]["binding"]
                claim_wire = {key: value for key, value in record["claim"].items() if key not in ("instruction", "schema")}
                assert coordination_inputs == [claim_wire]
                coordinator_ticket = transport.coordination_ticket(project, version, record["claim"])
            finally:
                target_release.set()
            def finished():
                job, = worker.jobs(root, project)
                return job if job.state == "completed" else None
            job = await wait_until(finished, "coordinated tasks finish and lead summarizes")
            assert calls.count("coordination") == 1 and calls.count("data") == 2 and calls.count("summary") == 1
            before = list(calls)
            assert (await request("GET", base)).json()["summary"]
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == len(calls)
        assert sum(ticket == coordinator_ticket for ticket, _ in receipts) == 1
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
