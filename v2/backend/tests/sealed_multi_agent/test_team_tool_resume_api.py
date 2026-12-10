"""Recover a confirmed tool-model reply before local role intake without resending its ticket."""
import asyncio
import getpass
import json
from threading import Event
from time import monotonic

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import intraday_catalogue as catalogue, intraday_selection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_confirmed_tool_reply_wakes_normal_worker_and_is_not_resent(env, tmp_path, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：先从登记目录核实银行行业身份。", env.d["dataset_id"])
    monkeypatch.setattr(catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    directory = tmp_path / "cn_sw_index/index_info/full"
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["银行"], index_type=["L1"])),
                   directory / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="2" * 64)
    calls, tool_sources = [], []
    interrupted, parked = Event(), Event()

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="先核行业目录身份。", minimum_delivery="提供登记身份和限制。",
                assignments=[dict(task_ref="identity", role="data", goal="核对银行行业身份。",
                    completion_criteria="返回目录证据及未核限制。", refs=["intraday_catalogue"], depends_on=[])])
        elif slot == "data":
            raw = dict(tool_request=dict(op="lookup_industry_index", query="银行"))
        elif slot == "tool_data":
            body = json.loads(messages[-1]["content"])
            assert body["local_tool_receipt"]["status"] == "matched"
            assert body["source_ref"].startswith("tool:")
            tool_sources.append(body["source_ref"])
            raw = sample_reply("data", "intraday_catalogue")
        else:
            assert slot == "summary"
            item, = body["evidence"]["items"]
            assert item["state"] == "returned" and item["work_id"]
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    original_tool_turn = transport._Provider.tool_turn

    def interrupt_after_confirmed_reply(provider, role, packet, turn, result):
        raw = original_tool_turn(provider, role, packet, turn, result)
        if not interrupted.is_set():
            interrupted.set()
            raise worker.review.RoleReceiptPending("fixed fault after tool-model receipt committed")
        return raw

    monkeypatch.setattr(transport._Provider, "tool_turn", interrupt_after_confirmed_reply)
    original_mark = worker._mark

    def observe_mark(root, row, state, *args, **kwargs):
        result = original_mark(root, row, state, *args, **kwargs)
        if row["project_id"] == project and state == "needs_reconciliation":
            parked.set()
        return result

    monkeypatch.setattr(worker, "_mark", observe_mark)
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
            assert (await request("POST", base + "/jobs", json=submit)).status_code == 202
            assert await asyncio.to_thread(parked.wait, 10), calls
            assert interrupted.is_set()
            with env.ws.connection() as db:
                before_receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                    "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
            assert len(before_receipts) >= 3 and before_receipts[2][1]["status"] == "returned"
            confirmed_tool_ticket = before_receipts[2][0]
            deadline = monotonic() + 6
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state in ("completed", "blocked"):
                    break
                await asyncio.sleep(.025)
            assert job.state == "completed", (job.state, job.reason, calls)
            assert calls == ["lead", "data", "tool_data", "summary"]
            assert len(tool_sources) == 1
            saved = list(calls)
            assert (await request("GET", base)).json()["summary"]
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert calls == saved
        with env.ws.connection() as db:
            final_tickets = [row[0] for row in db.execute("SELECT request_key FROM model_receipts")]
        assert len(final_tickets) == len(set(final_tickets)) == 4
        assert final_tickets.count(confirmed_tool_ticket) == 1
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())


def test_resuming_known_tool_chain_does_not_delay_an_already_ready_task(env, tmp_path, monkeypatch):
    """Setup exits one real consumer after commit, then the normal app resumes its persisted work."""
    from contextlib import closing
    import sqlite3
    from app.research_lab import team_dispatch

    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：恢复工具核查与独立口径检查。", env.d["dataset_id"])
    monkeypatch.setattr(catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    directory = tmp_path / "cn_sw_index/index_info/full"
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["银行"], index_type=["L1"])),
                   directory / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="3" * 64)
    confirmed, resumed_tool_entered, resumed_tool_release = Event(), Event(), Event()
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="独立核查资料身份与口径。", minimum_delivery="提交身份依据及口径限制。",
                assignments=[dict(task_ref=role, role=role, goal="核查" + role + "边界。",
                    completion_criteria="提供依据和未决项。", refs=["intraday_catalogue"], depends_on=[])
                    for role in ("data", "observer")])
        elif slot == "data":
            raw = dict(tool_request=dict(op="lookup_industry_index", query="银行"))
        elif slot == "tool_data":
            if calls.count("tool_data") == 1:
                assert json.loads(messages[-1]["content"])["local_tool_receipt"]["status"] == "matched"
                raw = dict(tool_request=dict(op="discover"))
            else:
                resumed_tool_entered.set()
                assert resumed_tool_release.wait(25), "held continuation was not released"
                raw = sample_reply("data", "intraday_catalogue")
        elif slot == "observer":
            if calls.count("observer") == 1:
                assert confirmed.wait(10), "initial tool receipt was not confirmed"
                raw = dict(task_progress=dict(summary="已核目录字段，继续独立核查时点限制。",
                    evidence_refs=["intraday_catalogue"], unresolved="时点限制如何影响可交付范围？",
                    next_action="continue", approach="比较目录声明与事后描述的适用边界。",
                    decision_use="若时点未知，仅保留可有据交付的部分。", wait_for=None))
            else:
                raw = sample_reply("observer", "intraday_catalogue")
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    original_turn, original_checkpoint = transport._Provider.tool_turn, team_dispatch.checkpoint

    def interrupt_initial_tool_intake(provider, role, packet, turn, result):
        raw = original_turn(provider, role, packet, turn, result)
        if not confirmed.is_set():
            confirmed.set()
            raise worker.review.RoleReceiptPending("fixed setup fault after confirmed tool reply")
        return raw

    def exit_after_ready_checkpoint(db, *args, **kwargs):
        result = original_checkpoint(db, *args, **kwargs)
        db.commit()
        raise SystemExit("fixed consumer exit after independent continue committed")

    monkeypatch.setattr(transport._Provider, "tool_turn", interrupt_initial_tool_intake)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def queue():
        version = (await request("GET", base)).json()["review_version"]
        result = await request("POST", base + "/jobs", json=dict(review_version=version, allow_role_projection=True))
        assert result.status_code == 202, result.text
        return version

    version = asyncio.run(queue())
    # Setup uses the existing consumer and two genuine persisted model replies. No task state is edited.
    with monkeypatch.context() as fault:
        fault.setattr(team_dispatch, "checkpoint", exit_after_ready_checkpoint)
        with pytest.raises(SystemExit, match="consumer exit"):
            worker.consume_one(root)
    journal = worker.review.context(root, project)[3]

    def state():
        with closing(sqlite3.connect(journal)) as db:
            return team_dispatch.status(db, version)

    initial = state()
    assert confirmed.is_set()
    assert {task["role"]: task["state"] for task in initial["tasks"].values()} == dict(data="dispatched", observer="ready")
    assert calls.count("data") == calls.count("tool_data") == calls.count("observer") == 1

    async def resume():
        async with app.router.lifespan_context(app):
            try:
                assert await asyncio.to_thread(resumed_tool_entered.wait, 10), calls
                deadline = monotonic() + 7
                while monotonic() < deadline:
                    current = state()
                    observer = next(task for task in current["tasks"].values() if task["role"] == "observer")
                    if observer["state"] == "returned":
                        break
                    await asyncio.sleep(.025)
                assert observer["state"] == "returned" and observer["work_id"], (observer["state"], calls)
                assert not resumed_tool_release.is_set()
                assert next(task for task in current["tasks"].values() if task["role"] == "data")["state"] == "dispatched"
            finally:
                resumed_tool_release.set()
            deadline = monotonic() + 7
            while monotonic() < deadline:
                job, = worker.jobs(root, project)
                if job.state == "completed":
                    break
                await asyncio.sleep(.025)
            assert job.state == "completed", (job.state, job.reason, calls)
        assert calls.count("lead") == calls.count("data") == calls.count("summary") == 1
        assert calls.count("observer") == calls.count("tool_data") == 2
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(resume())
