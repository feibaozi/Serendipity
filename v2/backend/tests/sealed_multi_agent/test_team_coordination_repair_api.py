"""A rejected lead coordination decision must return to that lead, preserving other work."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds, team_coordination, team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_rejected_coordination_returns_to_lead_and_keeps_independent_work(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：核目录解释、覆盖依据及独立留存范围。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="b" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    target_entered, target_release, independent_committed = Event(), Event(), Event()
    calls, identities, original_inputs, bad_replies, repair_inputs, owner_inputs = [], {}, [], [], [], []
    private = "LOCAL_BAD_COORDINATION_RAW_STAYS_LOCAL"
    collect = team_dispatch.collect

    def observe_collect(db, version, task_id, **kwargs):
        result = collect(db, version, task_id, **kwargs)
        if result["tasks"][task_id]["role"] == "custodian":
            assert result["tasks"][task_id]["state"] == "returned"
            independent_committed.set()
        return result

    monkeypatch.setattr(team_dispatch, "collect", observe_collect)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="分别核目录解释、覆盖与留存。", minimum_delivery="有据的目录边界及未决项。",
                assignments=[dict(task_ref=ref, role=role, goal="核" + ref + "边界。", completion_criteria="保留证据与未知。",
                    refs=["dataset"], depends_on=[]) for ref, role in
                    (("owner", "data"), ("coverage", "observer"), ("archive", "custodian"))])
        elif slot == "data":
            assignment = json.loads(json.loads(body["minimum_delivery"])["assignment"])
            owner_inputs.append(body)
            if len(owner_inputs) == 1:
                target, = [item for item in assignment["team_tasks"] if item["role"] == "observer"]
                identities.update(owner=assignment["task_id"], target=target["task_id"])
                raw = dict(coordination_request=dict(kind="dependency", requirement="解释前需要覆盖任务的边界意见。",
                    impact="只影响当前解释；留存工作独立继续。", related_task_ids=[target["task_id"]], refs=["dataset"]))
            else:
                assert target_release.is_set()
                target = assignment["pending_team_replies"][identities["target"]]
                assert target["role"] == "observer" and target["work_id"]
                raw = sample_reply("data", "dataset")
        elif slot == "observer":
            target_entered.set()
            assert target_release.wait(25), "held original target was not released"
            raw = sample_reply("observer", "dataset")
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        elif slot == "coordination":
            assert target_entered.wait(10) and independent_committed.wait(10)
            assert not target_release.is_set()
            original_inputs.append(deepcopy(body))
            raw = dict(action="revise_dependencies", reason=private,
                dependencies=[dict(task_id=identities["target"], depends_on=[identities["owner"]])],
                task_order=[], stopped_task_ids=[])
            bad_replies.append(deepcopy(raw))
        elif slot == "repair_coordination":
            visible = json.dumps(body, ensure_ascii=False)
            assert private not in visible and original_inputs[0]["binding"] in visible
            assert all(task_id in visible for task_id in identities.values())
            assert not target_release.is_set()
            repair_inputs.append(deepcopy(body))
            raw = dict(action="revise_dependencies", reason="保留在途覆盖任务，只调整等待它的解释任务。",
                dependencies=[dict(task_id=identities["owner"], depends_on=[identities["target"]])],
                task_order=[], stopped_task_ids=[])
        else:
            assert slot == "summary"
            assert len(body["evidence"]["items"]) == 3
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, suffix="", **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, base + suffix, **kwargs)

    def snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            state = team_dispatch.status(db, version)
            cases = list(state["coordinations"])
            if not cases:
                return state, None, []
            case_id, = cases
            record = team_coordination.replay(db, version, case_id)
            journal = specialist_rounds.history(db, team_coordination._subject(version, case_id))
            return state, record, journal

    async def wait_for(check, label, version):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            value = check()
            if value:
                return value
            await asyncio.sleep(.025)
        state, record, _ = snapshot(version)
        jobs = [(job.state, job.reason) for job in worker.jobs(root, project)]
        raise AssertionError((label, calls, record["status"] if record else None,
                              {job["role"]: job["state"] for job in state["tasks"].values()}, jobs))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET")).json()["review_version"]
            submit = dict(review_version=version, allow_role_projection=True)
            queued = await request("POST", "/jobs", json=submit)
            assert queued.status_code == 202, queued.text
            try:
                assert await asyncio.to_thread(target_entered.wait, 10), calls
                def rejected_and_preserved():
                    state, record, journal = snapshot(version)
                    old = [row for row in journal if row["event"]["op"] == "rejected"]
                    independent = [job for job in state["tasks"].values() if job["role"] == "custodian"]
                    return (state, record, old) if old and independent[0]["state"] == "returned" else None
                state, record, old = await wait_for(rejected_and_preserved, "original lead rejection was not preserved", version)
                assert old[0]["event"]["raw"] == bad_replies[0]
                original_claim = original_inputs[0]
                original_ticket = transport.coordination_ticket(project, version, original_claim)
                with env.ws.connection(readonly=True) as ledger:
                    value, = ledger.execute("SELECT result FROM model_receipts WHERE request_key=?", (original_ticket,)).fetchone()
                receipt = json.loads(value)
                assert receipt["status"] == "returned" and receipt["understanding"] == bad_replies[0]
                assert state["tasks"][identities["target"]]["state"] == "dispatched"
                def corrected():
                    state, _, _ = snapshot(version)
                    owner = state["tasks"][identities["owner"]]
                    return state if repair_inputs and owner["depends_on"] == [identities["target"]] else None
                state = await wait_for(corrected, "rejected lead decision never returned to its original lead for repair", version)
                assert len(owner_inputs) == 1 and not target_release.is_set()
                assert state["tasks"][identities["owner"]]["state"] in ("waiting", "waiting_input")
                assert state["tasks"][identities["target"]]["state"] == "dispatched"
                assert any(job["role"] == "custodian" and job["state"] == "returned" for job in state["tasks"].values())
            finally:
                target_release.set()
            def finished():
                job, = worker.jobs(root, project)
                return job if job.state == "completed" else None
            job = await wait_for(finished, "repaired coordination did not unblock the owner and summary", version)
            state, record, journal = snapshot(version)
            assert [row["event"]["raw"] for row in journal if row["event"]["op"] == "rejected"] == [bad_replies[0]]
            assert calls.count("coordination") == calls.count("repair_coordination") == calls.count("summary") == 1
            assert calls.count("data") == 2 and calls.count("observer") == calls.count("custodian") == 1
            assert all(task["state"] == "returned" for task in state["tasks"].values())
            before = list(calls)
            assert (await request("GET")).json()["summary"]
            assert (await request("POST", "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert calls == before
        with env.ws.connection(readonly=True) as ledger:
            receipts = [(row[0], json.loads(row[1])) for row in ledger.execute("SELECT request_key,result FROM model_receipts")]
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == len(calls)
        assert sum(ticket == original_ticket for ticket, _ in receipts) == 1
        assert all(result["status"] == "returned" for _, result in receipts)
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
