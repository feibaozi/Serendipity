"""Normal persistent consumers reconcile paid coordination without resending it."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import specialist_rounds, team_coordination, team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("receipt_state", ["returned_before_intake", "unknown"])
def test_lifespan_recovers_only_confirmed_coordination_and_preserves_independent_work(env, monkeypatch, receipt_state):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：核目录解释与材料留存的协作顺序。", env.d["dataset_id"])
    companion = (env.f.create("银行与科技盘中联动：独立课题核对材料目录的留存范围。", env.d["dataset_id"])
                 if receipt_state == "unknown" else None)
    for selected in [project] + ([companion] if companion else []):
        ResearchChain(env.ws).create(selected, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="7" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    independent_collected, fault_used, parked = Event(), Event(), Event()
    calls, owner_inputs, identities, reads = [], [], {}, []
    versions = {}
    original_collect = team_dispatch.collect

    def collect(db, version, task_id, **kwargs):
        result = original_collect(db, version, task_id, **kwargs)
        if version == versions.get(project) and result["tasks"][task_id]["role"] == "custodian":
            assert result["tasks"][task_id]["state"] == "returned"
            independent_collected.set()
        return result

    monkeypatch.setattr(team_dispatch, "collect", collect)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        question = body["evidence"]["question"] if slot == "summary" else body["question"]
        label = "companion" if "独立课题" in question else "main"
        calls.append((label, slot))
        if slot == "lead":
            jobs = [("archive", "custodian")] if label == "companion" else [("owner", "data"), ("archive", "custodian")]
            raw = dict(initial_answer="分工核对目录与留存。", minimum_delivery="有据的目录说明及未决项。",
                assignments=[dict(task_ref=ref, role=role, goal="核对" + ref + "边界。",
                    completion_criteria="保留依据和未决项。", refs=["dataset"], depends_on=[]) for ref, role in jobs])
        elif slot == "data":
            current = json.loads(json.loads(body["minimum_delivery"])["assignment"])
            owner_inputs.append(body)
            if len(owner_inputs) == 1:
                target, = [task for task in current["team_tasks"] if task["role"] == "custodian"]
                identities.update(owner=current["task_id"], target=target["task_id"])
                raw = dict(coordination_request=dict(kind="dependency", requirement="解释需先核留存边界。",
                    impact="只影响当前解释任务，留存核查独立推进。", related_task_ids=[target["task_id"]], refs=["dataset"]))
            else:
                parent = current["pending_team_replies"][identities["target"]]
                assert parent["role"] == "custodian" and parent["work_id"]
                raw = sample_reply("data", "dataset")
        elif slot == "custodian":
            raw = sample_reply("custodian", "dataset")
        elif slot == "coordination":
            assert independent_collected.wait(10), "independent work did not commit while coordination was in flight"
            if receipt_state == "unknown":
                raise OSError("Fixed interruption of the original coordination send")
            raw = dict(action="revise_dependencies", reason="解释任务依赖确切留存任务，独立工作已保留。",
                dependencies=[dict(task_id=identities["owner"], depends_on=[identities["target"]])],
                task_order=[], stopped_task_ids=[])
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    receive = worker.review._receive_coordination

    def before_intake(db, root, selected, version, packet, raw):
        if selected == project and receipt_state == "returned_before_intake" and not fault_used.is_set():
            ticket = transport.coordination_ticket(project, version, packet)
            with env.ws.connection() as ledger:
                result, = ledger.execute("SELECT result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
            assert json.loads(result)["status"] == "returned"
            fault_used.set()
            raise worker.review.RoleReceiptPending("Fixed fault after paid coordination receipt, before intake")
        return receive(db, root, selected, version, packet, raw)

    monkeypatch.setattr(worker.review, "_receive_coordination", before_intake)
    mark = worker._mark

    def observe_mark(root, row, state, *args, **kwargs):
        result = mark(root, row, state, *args, **kwargs)
        if row["project_id"] == project and state == "needs_reconciliation":
            parked.set()
        return result

    monkeypatch.setattr(worker, "_mark", observe_mark)
    known = transport._Provider.known_coordination

    def read_original(provider, packet, ticket):
        result = known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, result))
        return result

    monkeypatch.setattr(transport._Provider, "known_coordination", read_original)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def request(method, selected, suffix="", **kwargs):
        base = f"/api/v2/research-lab/projects/{selected}/team-review"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, base + suffix, **kwargs)

    async def wait_for(check, label):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        raise AssertionError((label, calls, reads))

    def state():
        path = worker.review.context(root, project)[3]
        with closing(sqlite3.connect(path)) as db:
            current = team_dispatch.status(db, versions[project])
            case_id, = current["coordinations"]
            record = team_coordination.replay(db, versions[project], case_id)
            return current, record, specialist_rounds.history(db, team_coordination._subject(versions[project], case_id))

    async def run():
        async with app.router.lifespan_context(app):
            versions[project] = (await request("GET", project)).json()["review_version"]
            queued = await request("POST", project, "/jobs", json=dict(review_version=versions[project], allow_role_projection=True))
            assert queued.status_code == 202, queued.text
            assert await asyncio.to_thread(parked.wait, 10), calls
            if receipt_state == "returned_before_intake":
                assert fault_used.is_set()
                def completed():
                    job, = worker.jobs(root, project)
                    return job if job.state == "completed" else None
                await wait_for(completed, "confirmed coordination restored and summarized")
                current, record, journal = state()
                assert record["status"] == "applied" and record["raw"] == record["decision"]
                assert sum(row["event"]["op"] == "applied" for row in journal) == 1
                assert current["tasks"][identities["owner"]]["depends_on"] == [identities["target"]]
                assert all(task["state"] == "returned" for task in current["tasks"].values())
                assert len(owner_inputs) == 2 and any(raw is not None for _, raw in reads)
                assert calls.count(("main", "coordination")) == calls.count(("main", "summary")) == 1
            else:
                versions[companion] = (await request("GET", companion)).json()["review_version"]
                queued_other = await request("POST", companion, "/jobs", json=dict(
                    review_version=versions[companion], allow_role_projection=True))
                assert queued_other.status_code == 202, queued_other.text
                def independent_finished():
                    job, = worker.jobs(root, companion)
                    return job if job.state == "completed" and len(reads) >= 2 else None
                await wait_for(independent_finished, "unknown original stays pending while another project finishes")
                job, = worker.jobs(root, project)
                assert job.state == "needs_reconciliation"
                current, record, journal = state()
                assert current["tasks"][identities["owner"]]["state"] == "awaiting_coordination"
                assert current["tasks"][identities["target"]]["state"] == "returned"
                assert record["status"] == "claimed" and record["raw"] is None
                assert [row["event"]["op"] for row in journal] == ["claim"]
                assert len(owner_inputs) == 1 and all(raw is None for _, raw in reads)
                assert calls.count(("main", "coordination")) == 1 and ("main", "summary") not in calls
                assert calls.count(("companion", "summary")) == 1
            ticket = transport.coordination_ticket(project, versions[project], record["claim"])
            assert {seen for seen, _ in reads} == {ticket}
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
        original, = [result for key, result in receipts if key == ticket]
        assert original["status"] == ("returned" if receipt_state == "returned_before_intake" else "unknown")
        assert len(receipts) == len({key for key, _ in receipts}) == len(calls)
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
