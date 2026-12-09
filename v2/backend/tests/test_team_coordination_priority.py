"""A lead decision changes the next real dispatch while unrelated in-flight tickets stay intact."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event, Lock
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_lead_priority_changes_next_dispatch_before_held_slots_are_released(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：协调目录核查的独立工作先后。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="5" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    release, all_entered = Event(), Event()
    lock = Lock()
    entered, identities, calls = set(), {}, []
    owner_inputs = []

    def current_assignment(body):
        return json.loads(json.loads(body["minimum_delivery"])["assignment"])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        calls.append(slot)
        if slot == "lead":
            task_refs = ["held-1", "held-2", "held-3", "owner", "queued-a", "queued-b"]
            raw = dict(initial_answer="先安排独立核查，按实际需要协调顺序。", minimum_delivery="提供目录依据及限制。",
                assignments=[dict(task_ref=ref, role="data" if ref == "owner" else "observer", goal=ref,
                    completion_criteria="提交本项目录核查意见。", refs=["dataset"], depends_on=[]) for ref in task_refs])
        elif slot == "data":
            current = current_assignment(body)
            owner_inputs.append(body)
            if len(owner_inputs) == 1:
                assert all_entered.wait(10), "three controlled slots were not occupied"
                for task in current["team_tasks"]:
                    identities[task["goal"]] = task["task_id"]
                raw = dict(coordination_request=dict(kind="priority", requirement="先完成queued-b，再核查queued-a。",
                    impact="只调整尚未领取的两项核查，三个在途检查维持原票。",
                    related_task_ids=[identities["queued-a"], identities["queued-b"]], refs=["dataset"]))
            else:
                raw = sample_reply("data", "dataset")
        elif slot == "observer":
            current = current_assignment(body)
            goal = current["goal"]
            if goal.startswith("held-"):
                with lock:
                    entered.add(goal)
                    if len(entered) == 3:
                        all_entered.set()
                assert release.wait(30), "held provider reply was not released"
            raw = sample_reply("observer", "dataset")
        elif slot == "coordination":
            assert not release.is_set() and all_entered.is_set()
            assert body["request"]["kind"] == "priority"
            raw = dict(action="set_order", reason="先核查更能决定交付范围的一项，保留在途工作。",
                dependencies=[], task_order=[identities["queued-b"], identities["queued-a"]], stopped_task_ids=[])
        else:
            assert slot == "summary"
            assert len(body["evidence"]["items"]) == 6
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    def read(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            history = team_dispatch._history(db, version)
            return team_dispatch._state(history), history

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
                assert (await request("POST", base + "/jobs", json=submit)).status_code == 202
                assert await asyncio.to_thread(all_entered.wait, 10), calls
                initial, _ = read(version)
                held = {task["task_id"]: task["binding"] for task in initial["tasks"].values() if task["goal"].startswith("held-")}
                assert len(held) == 3
                def reordered_work_committed():
                    current, history = read(version)
                    queued = [task for task in current["tasks"].values() if task["goal"] in ("queued-a", "queued-b")]
                    return (current, history) if all(task["state"] == "returned" and task["work_id"] for task in queued) else None
                current, history = await wait_until(reordered_work_committed, "both queued tasks actually submit after priority decision")
                assert not release.is_set()
                assert all(current["tasks"][task_id]["state"] == "dispatched" and
                           current["tasks"][task_id]["binding"] == binding for task_id, binding in held.items())
                def dispatch_index(task_id):
                    return next(i for i, row in enumerate(history)
                                if row["event"]["op"] == "dispatch" and row["event"]["task_id"] == task_id)
                assert dispatch_index(identities["queued-b"]) < dispatch_index(identities["queued-a"])
                applied = next(i for i, row in enumerate(history) if row["event"]["op"] == "coordination_decision")
                assert applied < dispatch_index(identities["queued-b"])
                assert calls.count("coordination") == 1 and "summary" not in calls
            finally:
                release.set()
            def finished():
                job, = worker.jobs(root, project)
                return job if job.state == "completed" else None
            job = await wait_until(finished, "held tasks finish on their existing tickets")
            before = list(calls)
            assert (await request("GET", base)).json()["summary"]
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert calls == before
        final, history = read(version)
        assert all(final["tasks"][task_id]["binding"] == binding for task_id, binding in held.items())
        assert calls.count("lead") == calls.count("coordination") == calls.count("summary") == 1
        assert calls.count("data") == 2 and calls.count("observer") == 5
        with env.ws.connection() as db:
            tickets = [row[0] for row in db.execute("SELECT request_key FROM model_receipts")]
        assert len(tickets) == len(set(tickets)) == 10
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
