"""Recover only the original paid summary repair in the normal application worker."""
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
from app.research_lab import team_dispatch, team_dispatch_summary as summary, team_rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("boundary", ["returned_before_intake", "unknown"])
def test_normal_lifespan_reconciles_summary_repair_without_resending_successful_work(env, monkeypatch, boundary):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：接回负责人汇总的提交引用拒因。", env.d["dataset_id"])
    companion = (env.f.create("早段净买：独立课题核对登记目录的口径限制。", env.d["dataset_id"])
                 if boundary == "unknown" else None)
    for selected in [project] + ([companion] if companion else []):
        ResearchChain(env.ws).create(selected, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="9" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    fault_used, parked = Event(), Event()
    calls, reads, evidence = [], [], {}
    versions = {}
    private = "LOCAL_BAD_SUMMARY_STAYS_IN_ORIGINAL_RECEIPT"

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        question = body["evidence"]["question"] if slot in ("summary", "repair_summary") else body["question"]
        label = "companion" if "独立课题" in question else "main"
        calls.append((label, slot))
        if slot == "lead":
            raw = dict(initial_answer="先核登记目录边界。", minimum_delivery="有据的口径和限制。",
                assignments=[dict(task_ref="source", role="data", goal="核字段与时点说明。",
                    completion_criteria="保留出处与未决项。", refs=["dataset"], depends_on=[])])
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        elif slot == "summary":
            evidence[label] = body["evidence"]
            raw = answer(body["evidence"], "wait_material")
            if label == "main":
                raw["items"][0]["work_id"] = "f" * 64
                raw["reason"] = private
        else:
            assert label == "main" and slot == "repair_summary"
            assert private not in json.dumps(messages)
            assert body["evidence"] == evidence["main"]
            assert "work_identity" in json.dumps(body["safe_errors"])
            if boundary == "unknown":
                raise OSError("Fixed interruption of the original repair send")
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    submit = summary.submit

    def before_intake(db, version, **kwargs):
        if (version == versions.get(project) and kwargs.get("repair_binding") is not None
                and boundary == "returned_before_intake" and not fault_used.is_set()):
            correction = team_rejection.replay(db, version, "summary", kwargs["binding"])
            assert correction["status"] == "claimed" and correction["claim"]["binding"] == kwargs["repair_binding"]
            with env.ws.connection(readonly=True) as ledger:
                receipt, = ledger.execute("SELECT result FROM model_receipts WHERE request_key=?",
                                          (correction["claim_ticket"],)).fetchone()
            result = json.loads(receipt)
            assert result["status"] == "returned" and result["understanding"] == kwargs["reply"]
            fault_used.set()
            raise worker.review.RoleReceiptPending("Fixed fault after paid repair, before summary intake")
        return submit(db, version, **kwargs)

    monkeypatch.setattr(summary, "submit", before_intake)
    mark = worker._mark

    def observe_mark(root, row, state, *args, **kwargs):
        result = mark(root, row, state, *args, **kwargs)
        if row["project_id"] == project and state == "needs_reconciliation":
            parked.set()
        return result

    monkeypatch.setattr(worker, "_mark", observe_mark)
    known = transport._Provider.known_summary_repair

    def read_original(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, raw))
        return raw

    monkeypatch.setattr(transport._Provider, "known_summary_repair", read_original)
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
        raise AssertionError((label, calls, dict(read_count=len(reads), last_reads=reads[-2:])))

    def correction_state():
        _, _, version, path = worker.review.context(root, project)
        with closing(sqlite3.connect(path)) as db:
            tasks = team_dispatch.status(db, version)
            original_binding = evidence["main"]["binding"]
            correction = team_rejection.replay(db, version, "summary", original_binding)
            journal = team_rejection.history(db, version, "summary", original_binding)
        return tasks, correction, journal

    async def queue(selected):
        versions[selected] = (await request("GET", selected)).json()["review_version"]
        result = await request("POST", selected, "/jobs", json=dict(
            review_version=versions[selected], allow_role_projection=True))
        assert result.status_code == 202, result.text

    async def run():
        async with app.router.lifespan_context(app):
            await queue(project)
            assert await asyncio.to_thread(parked.wait, 10), calls
            if boundary == "returned_before_intake":
                assert fault_used.is_set()
                def completed():
                    job, = worker.jobs(root, project)
                    return job if job.state == "completed" else None
                await wait_for(completed, "confirmed repair did not recover to acceptance")
                tasks, correction, journal = correction_state()
                assert correction["status"] == "accepted"
                assert sum(row["event"]["op"] == "result" for row in journal) == 1
                assert any(raw is not None for _, raw in reads)
                panel = (await request("GET", project)).json()
                assert panel["summary"]["items"][0]["work_id"] == evidence["main"]["items"][0]["work_id"]
            else:
                await queue(companion)
                def independent_completed():
                    job, = worker.jobs(root, companion)
                    return job if job.state == "completed" and len(reads) >= 2 else None
                await wait_for(independent_completed, "unknown repair blocked an independent project")
                tasks, correction, journal = correction_state()
                assert correction["status"] == "claimed" and correction["result"] is None
                assert [row["event"]["op"] for row in journal] == ["rejected", "claim"]
                assert all(raw is None for _, raw in reads)
                job, = worker.jobs(root, project)
                assert job.state == "needs_reconciliation"
                assert calls.count(("companion", "summary")) == 1
            assert all(task["state"] == "returned" for task in tasks["tasks"].values())
            assert len(correction["claims"]) == len(correction["rejections"]) == 1
            ticket = correction["claim_ticket"]
            assert {seen for seen, _ in reads} == {ticket}
            assert [slot for label, slot in calls if label == "main"] == ["lead", "data", "summary", "repair_summary"]
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
        result, = [result for key, result in receipts if key == ticket]
        assert result["status"] == ("returned" if boundary == "returned_before_intake" else "unknown")
        assert len(receipts) == len({key for key, _ in receipts}) == len(calls)
        assert correction["rejections"][0]["raw"]["reason"] == private
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
