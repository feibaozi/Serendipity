"""Normal service recovery reads the exact lead repair ticket, never resends it."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import project_closure, team_rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("boundary", ["returned_before_intake", "unknown"])
def test_normal_worker_recovers_only_original_lead_repair(env, monkeypatch, boundary):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：核查登记目录的引用边界。", env.d["dataset_id"])
    companion = env.f.create("早段净买：独立课题核查登记目录的口径限制。", env.d["dataset_id"])
    for selected in (project, companion):
        ResearchChain(env.ws).create(selected, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="3" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    fault_used, parked = Event(), Event()
    calls, reads, originals, snapshots = [], [], [], []
    versions = {}
    private_marker = "LOCAL_BAD_LEAD_RECOVERY_4832"
    illegal_ref = "LOCAL_UNAPPROVED_LEAD_RECOVERY_REFERENCE_5837"
    valid = dict(initial_answer="先核登记目录边界。", minimum_delivery="有据的口径和限制。",
        assignments=[dict(task_ref="source", role="data", goal="核字段与时点说明。",
            completion_criteria="保留出处与未决项。", refs=["dataset"], depends_on=[])])

    def correction_state():
        question, materials, version, path = worker.review.context(root, project)
        request_binding = seal(worker.review.lead_request(question, materials, version))
        with closing(sqlite3.connect(path)) as db:
            correction = team_rejection.replay(db, version, "lead", request_binding)
            journal = team_rejection.history(db, version, "lead", request_binding)
        return correction, journal

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        question = body["evidence"]["question"] if slot in ("summary", "repair_lead") else body["question"]
        label = "companion" if "独立课题" in question else "main"
        calls.append((label, slot))
        if slot in ("lead", "repair_lead"):
            raw = deepcopy(valid)
            if label == "main" and slot == "lead":
                raw["initial_answer"] = private_marker
                raw["assignments"][0]["refs"] = [illegal_ref]
                originals.append(deepcopy(raw))
            elif slot == "repair_lead":
                assert label == "main"
                wire = json.dumps(messages, ensure_ascii=False)
                assert private_marker not in wire and illegal_ref not in wire
                assert body["safe_errors"]["issues"]
                if boundary == "unknown":
                    raise OSError("Fixed interruption of the original lead repair transport")
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    compile_jobs = worker.review.compile_jobs

    def before_intake(question, raw, *, review_version, allowed_refs=None):
        if (boundary == "returned_before_intake" and review_version == versions.get(project)
                and raw == valid and not fault_used.is_set()):
            correction, _ = correction_state()
            assert correction["status"] == "claimed"
            with env.ws.connection(readonly=True) as ledger:
                receipt, = ledger.execute("SELECT result FROM model_receipts WHERE request_key=?",
                    (correction["claim_ticket"],)).fetchone()
            result = json.loads(receipt)
            assert result["status"] == "returned" and result["understanding"] == raw
            fault_used.set()
            raise worker.review.RoleReceiptPending("Fixed fault after paid lead repair, before task compilation")
        return compile_jobs(question, raw, review_version=review_version, allowed_refs=allowed_refs)

    monkeypatch.setattr(worker.review, "compile_jobs", before_intake)
    mark = worker._mark

    def observe_mark(root, row, state, *args, **kwargs):
        result = mark(root, row, state, *args, **kwargs)
        if row["project_id"] == project and state == "needs_reconciliation":
            correction, journal = correction_state()
            snapshots.append((correction["status"], [entry["event"]["op"] for entry in journal]))
            parked.set()
        return result

    monkeypatch.setattr(worker, "_mark", observe_mark)
    known = transport._Provider.known_lead_repair

    def read_original(provider, packet, ticket):
        raw = known(provider, packet, ticket)
        if provider.project == project and provider.route is None:
            reads.append((ticket, raw))
        return raw

    monkeypatch.setattr(transport._Provider, "known_lead_repair", read_original)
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
        raise AssertionError((label, calls, reads[-2:]))

    async def queue(selected):
        versions[selected] = (await request("GET", selected)).json()["review_version"]
        submit = dict(review_version=versions[selected], allow_role_projection=True)
        response = await request("POST", selected, "/jobs", json=submit)
        assert response.status_code == 202, response.text
        return submit

    def completed(selected):
        job, = worker.jobs(root, selected)
        return job if job.state == "completed" else None

    async def run():
        async with app.router.lifespan_context(app):
            submit = await queue(project)
            assert await asyncio.to_thread(parked.wait, 10), calls
            assert snapshots[0] == ("claimed", ["rejected", "claim"])
            await queue(companion)
            await wait_for(lambda: completed(companion), "Lead repair prevented independent project completion")
            if boundary == "returned_before_intake":
                assert fault_used.is_set()
                await wait_for(lambda: completed(project), "Paid lead repair never resumed")
                assert any(raw == valid for _, raw in reads)
            else:
                await wait_for(lambda: len(reads) >= 2, "Unknown original ticket not checked by maintenance")
                assert all(raw is None for _, raw in reads)
            correction, journal = correction_state()
            assert correction["status"] == ("accepted" if boundary == "returned_before_intake" else "claimed")
            assert len(correction["claims"]) == len(correction["rejections"]) == 1
            assert correction["rejections"][0]["raw"] == originals[0]
            ticket = correction["claim_ticket"]
            assert {seen for seen, _ in reads} == {ticket}
            assert sum(entry["event"]["op"] == "result" for entry in journal) == (boundary == "returned_before_intake")
            panel = (await request("GET", project)).json()
            job, = worker.jobs(root, project)
            if boundary == "unknown":
                assert job.state == "needs_reconciliation"
                assert panel["tasks"] == [] and panel["summary"] is None
                assert panel["lead_repair"]["status"] == "claimed"
            else:
                task, = panel["tasks"]
                assert task["status"] == "returned"
                assert panel["lead_repair"]["status"] == "accepted"
            assert [slot for label, slot in calls if label == "main"] == (
                ["lead", "repair_lead", "data", "summary"] if boundary == "returned_before_intake"
                else ["lead", "repair_lead"])
            assert [slot for label, slot in calls if label == "companion"] == ["lead", "data", "summary"]
            before = list(calls)
            for _ in range(3):
                assert (await request("GET", project)).status_code == 200
                assert (await request("POST", project, "/jobs", json=submit)).json()["job_id"] == job.job_id
            await asyncio.sleep(.7)
            assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute("SELECT request_key,result FROM model_receipts")]
        repair_receipt, = [result for key, result in receipts if key == ticket]
        assert repair_receipt["status"] == ("returned" if boundary == "returned_before_intake" else "unknown")
        assert len(receipts) == len({key for key, _ in receipts}) == len(calls)
        for selected in (project, companion):
            assert not project_closure.status(root, selected)["closed"]
            assert worker.chain_budget.project_status(root, selected)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
