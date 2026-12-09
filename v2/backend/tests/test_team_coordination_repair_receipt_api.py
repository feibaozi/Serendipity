"""A pending correction belongs to the lead even when the requester is a specialist."""
import asyncio
import json
from time import monotonic

import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_task_progress_api import create_progress_project, enqueue, request


@pytest.mark.parametrize("outcome", ["hold", "unknown", "returned_before_intake"])
def test_coordination_repair_keeps_original_ticket_and_wait_reason(env, monkeypatch, outcome):
    root = env.ws.root
    project = create_progress_project(env, "银行与科技盘中联动：核查目录与留存边界。")
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, reads, repairs, faults = [], [], [], []
    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        calls.append(slot)
        if slot == "lead":
            raw = dict(initial_answer="先核登记目录。", minimum_delivery="目录证据及未知。",
                       assignments=[dict(task_ref=role, role=role, goal="核来源和限制。",
                           completion_criteria="保留依据。", refs=["dataset"], depends_on=[])
                           for role in ("data","custodian")])
        elif slot == "data" and calls.count("data") == 1:
            task = json.loads(json.loads(body["minimum_delivery"])["assignment"])
            other, = [t for t in task["team_tasks"] if t["role"] == "custodian"]
            raw = dict(coordination_request=dict(kind="dependency", requirement="需要核对留存口径。",
                impact="影响解释目录的范围。", related_task_ids=[other["task_id"]], refs=["dataset"]))
        elif slot in ("data", "custodian"):
            raw = sample_reply(slot, "dataset")
        elif slot == "coordination":
            raw = dict(action="stop_affected", reason="LOCAL_ORIGINAL_ONLY", dependencies=[],
                       task_order=[], stopped_task_ids=["unregistered"])
        elif slot == "repair_coordination":
            assert not repairs and "LOCAL_ORIGINAL_ONLY" not in json.dumps(messages)
            repairs.append(body["binding"])
            if outcome == "unknown":
                raise OSError("fixed transport lost its reply after send")
            if outcome == "hold":
                raw = dict(hold=True, reason="需要进一步核实依赖。", reopen_when="新的目录依据到达。")
            else:
                base = body["evidence"]
                raw = dict(action="revise_dependencies", reason="等待同题留存依据。",
                    dependencies=[dict(task_id=base["requester"]["task_id"],
                                       depends_on=base["request"]["related_task_ids"])],
                    task_order=[], stopped_task_ids=[])
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)
    monkeypatch.setattr(transport.model_channel, "send_once", send)
    known = transport._Provider.known_coordination_repair
    def observe_read(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.route is None:
            reads.append((ticket, raw is not None))
        return raw
    monkeypatch.setattr(transport._Provider, "known_coordination_repair", observe_read)
    receive = worker.review._receive_coordination_repair
    def receive_after_fault(db, root, project, version, claim, raw):
        if outcome == "returned_before_intake" and not faults:
            faults.append(claim["binding"])
            raise worker.review.RoleReceiptPending("fixed interruption after paid return")
        return receive(db, root, project, version, claim, raw)
    monkeypatch.setattr(worker.review, "_receive_coordination_repair", receive_after_fault)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    async def run():
        async with app.router.lifespan_context(app):
            base, submit = await enqueue(app, project)
            deadline = monotonic() + 18
            while monotonic() < deadline:
                row, = worker.jobs(root, project)
                if row.state in ("completed","blocked","waiting") or (
                    row.state == "needs_reconciliation" and outcome == "unknown" and len(reads) >= 2):
                    break
                await asyncio.sleep(.025)
            expected = {"hold":"waiting", "unknown":"needs_reconciliation", "returned_before_intake":"completed"}
            assert row.state == expected[outcome], (calls, row, reads)
            case, = (await request(app, "GET", base)).json()["coordinations"]
            assert case["repair"]["attempts"] == 1 and case["repair"]["claim_binding"] == repairs[0]
            if outcome == "unknown":
                assert row.reason == "outstanding_coordination_repair_receipt"
                assert len(reads) >= 2 and all(not paid for _,paid in reads)
            elif outcome == "hold":
                assert case["repair"]["status"] == "hold" and case["repair"]["reopen_when"]
            else:
                assert case["repair"]["status"] == "accepted" and faults == repairs
                assert any(paid for _,paid in reads)
            original_calls = list(calls)
            assert (await request(app, "POST", base+"/jobs", json=submit)).json()["job_id"] == row.job_id
            await asyncio.sleep(.7)
            assert calls == original_calls
        with env.ws.connection() as db:
            receipts = dict(db.execute("SELECT request_key,result FROM model_receipts"))
        assert len(receipts) == len(calls) and calls.count("repair_coordination") == 1
        if reads:
            tickets = {ticket for ticket, paid in reads}
            assert len(tickets) == 1 and json.loads(receipts[tickets.pop()])["status"] == (
                "unknown" if outcome == "unknown" else "returned")
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
    asyncio.run(run())
