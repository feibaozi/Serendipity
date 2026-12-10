"""Persistent task progress through normal application entry points and fixed model replies."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import getpass
import json
from pathlib import Path
import sqlite3

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


PROGRESS_SUMMARY = "目录字段已核，拟进一步核对时点限制。"


def create_progress_project(env, question):
    project = env.f.create(question, env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="c" * 64, role_design=True)
    return project


def read_calls(root):
    trace = Path(root) / "progress-wire.jsonl"
    return [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()] if trace.exists() else []


def checkpoints(root, project):
    _, _, version, journal = worker.review.context(root, project)
    with closing(sqlite3.connect(journal)) as db:
        return [r for r in team_dispatch._history(db, version) if r["event"]["op"] == "checkpoint"]


class ProgressWire:
    def __init__(self, root, modes):
        self.root, self.modes = Path(root), modes

    def __call__(self, route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        owner_stage = body["stage_origin"]["stage"] if slot == "owner_work" else None
        evidence = body["current_business_request"]["evidence"] if owner_stage == "summary" else None
        question = evidence["question"] if evidence is not None else body["question"]
        slot = owner_stage or slot
        mode = self.modes[question]
        prior = [row for row in read_calls(self.root) if row["question"] == question and row["slot"] == "data"]
        with (self.root / "progress-wire.jsonl").open("a", encoding="utf-8") as trace:
            trace.write(json.dumps(dict(slot=slot, question=question), ensure_ascii=False) + "\n")
        if slot == "lead":
            raw = dict(initial_answer="先核查目录支持范围。", minimum_delivery="提供口径和限制的阶段意见。",
                       assignments=[dict(task_ref="source", role="data", goal="核对登记资料的字段与时点。",
                                         completion_criteria="列出已核范围和剩余限制。", refs=sorted(body["materials"]), depends_on=[])])
        elif slot == "data" and mode != "direct" and not prior:
            raw = dict(task_progress=dict(summary=PROGRESS_SUMMARY, evidence_refs=["dataset"],
                unresolved="时点未知是否影响这项事后描述？", next_action="wait" if mode in ("wait", "due") else "continue",
                approach="已阅读字段说明，下一步比较事后描述与按当时可知的适用条件。",
                decision_use="若时点仅限制实时可得性，则保留事后描述并记录限制。",
                wait_for=dict(kind="due", at=(datetime.now(timezone.utc) + timedelta(seconds=3)).isoformat()
                              if mode == "due" else "2099-01-01T00:00:00Z",
                              purpose="检查已登记来源的版本是否更新。") if mode in ("wait", "due") else None))
        elif slot == "data":
            if mode != "direct":
                serialized = json.dumps(body, ensure_ascii=False)
                assert PROGRESS_SUMMARY in serialized
                assert "时点未知是否影响这项事后描述？" in serialized
                project = next(row[0] for row in self._projects() if row[1] == question)
                checkpoint, = checkpoints(self.root, project)
                assert checkpoint["event"]["progress_binding"] in serialized
                if mode == "due":
                    _, _, version, journal = worker.review.context(self.root, project)
                    with closing(sqlite3.connect(journal)) as db:
                        task, = team_dispatch.status(db, version)["tasks"].values()
                    assert task["wake_binding"] in serialized
            raw = sample_reply("data", "dataset")
            raw["observed"], raw["refs"] = "目录元信息支持字段定义，实际观测未读。", ["dataset"]
        else:
            assert owner_stage == "summary"
            item, = evidence["items"]
            assert item["state"] == "returned" and item["work_id"]
            raw = answer(evidence, "wait_material")
        if owner_stage:
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    def _projects(self):
        with closing(sqlite3.connect(self.root / "metadata.sqlite")) as db:
            return db.execute("SELECT project_id, json_extract(document,'$.original_text') FROM flow_sessions").fetchall()


def install_progress_transport(monkeypatch, root, modes):
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(transport.model_channel, "send_once", ProgressWire(root, modes))


async def request(app, method, path, **kwargs):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        return await client.request(method, path, **kwargs)


async def enqueue(app, project):
    base = f"/api/v2/research-lab/projects/{project}/team-review"
    version = (await request(app, "GET", base)).json()["review_version"]
    body = dict(review_version=version, allow_role_projection=True)
    queued = await request(app, "POST", base + "/jobs", json=body)
    assert queued.status_code == 202, queued.text
    return base, body


async def completed(root, project):
    for _ in range(500):
        job, = worker.jobs(root, project)
        if job.state in ("completed", "blocked", "needs_reconciliation"):
            break
        await asyncio.sleep(.025)
    assert job.state == "completed", (job.reason, read_calls(root))
    return job


def test_role_continues_from_its_durable_progress_then_submits(env, monkeypatch):
    question = "银行与科技盘中联动：先核对目录时点与口径。"
    project = create_progress_project(env, question)
    install_progress_transport(monkeypatch, env.ws.root, {question: "continue"})
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        async with app.router.lifespan_context(app):
            base, body = await enqueue(app, project)
            job = await completed(env.ws.root, project)
            panel = (await request(app, "GET", base)).json()
            item, = panel["summary"]["items"]
            assert item["work_id"]
            assert len(checkpoints(env.ws.root, project)) == 1
            _, _, version, journal = worker.review.context(env.ws.root, project)
            with closing(sqlite3.connect(journal)) as db:
                history = team_dispatch._history(db, version)
            submitted = [row["event"] for row in history if row["event"]["op"] == "collect"]
            assert len(submitted) == 1 and submitted[0]["work_id"] == item["work_id"]
            dispatched = [row["event"]["request"] for row in history if row["event"]["op"] == "dispatch"]
            assert len(dispatched) == 2 and dispatched[0]["binding"] != dispatched[1]["binding"]
            before = read_calls(env.ws.root)
            assert (await request(app, "POST", base + "/jobs", json=body)).json()["job_id"] == job.job_id
            assert (await request(app, "GET", base)).json()["summary"] == panel["summary"]
            assert read_calls(env.ws.root) == before
        assert [row["slot"] for row in read_calls(env.ws.root)] == ["lead", "data", "data", "summary"]
        with env.ws.connection() as db:
            tickets = [r[0] for r in db.execute("SELECT request_key FROM model_receipts")]
        assert len(tickets) == len(set(tickets)) == 4
        assert worker.chain_budget.project_status(env.ws.root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())


def test_wait_without_new_input_does_not_send_and_another_job_finishes(env, monkeypatch):
    waiting_question = "银行与科技盘中联动：等待目录口径更新。"
    independent_question = "早段净买：独立核对登记资料边界。"
    waiting = create_progress_project(env, waiting_question)
    independent = create_progress_project(env, independent_question)
    install_progress_transport(monkeypatch, env.ws.root, {waiting_question: "wait", independent_question: "direct"})
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        async with app.router.lifespan_context(app):
            await enqueue(app, waiting)
            for _ in range(400):
                if checkpoints_ready(env.ws.root, waiting):
                    break
                await asyncio.sleep(.025)
            assert checkpoints_ready(env.ws.root, waiting)
            await enqueue(app, independent)
            await completed(env.ws.root, independent)
            assert [row["slot"] for row in read_calls(env.ws.root) if row["question"] == waiting_question] == ["lead", "data"]
            with closing(sqlite3.connect(worker.review.context(env.ws.root, waiting)[3])) as db:
                state = team_dispatch.status(db, worker.review.context(env.ws.root, waiting)[2])
            task, = state["tasks"].values()
            assert task["state"] == "waiting_input" and task.get("work_id") is None

    asyncio.run(run())


def checkpoints_ready(root, project):
    path = worker.review.context(root, project)[3]
    if not path.is_file():
        return False
    return bool(checkpoints(root, project))


def test_due_wait_wakes_once_in_the_normal_application(env, monkeypatch):
    question = "银行与科技盘中联动：到期接回目录口径核查。"
    project = create_progress_project(env, question)
    install_progress_transport(monkeypatch, env.ws.root, {question: "due"})
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def run():
        async with app.router.lifespan_context(app):
            base, body = await enqueue(app, project)
            for _ in range(400):
                if checkpoints_ready(env.ws.root, project):
                    break
                await asyncio.sleep(.025)
            assert checkpoints_ready(env.ws.root, project)
            _, _, version, journal = worker.review.context(env.ws.root, project)
            with closing(sqlite3.connect(journal)) as db:
                task, = team_dispatch.status(db, version)["tasks"].values()
            assert task["state"] == "waiting_input"
            job = await completed(env.ws.root, project)
            assert job.decision["action"] == "wait_material"
            with closing(sqlite3.connect(journal)) as db:
                history = team_dispatch._history(db, version)
            assert sum(row["event"]["op"] == "wake" for row in history) == 1
            assert [row["slot"] for row in read_calls(env.ws.root)] == ["lead", "data", "data", "summary"]
            before = read_calls(env.ws.root)
            assert (await request(app, "GET", base)).status_code == 200
            assert (await request(app, "POST", base + "/jobs", json=body)).json()["job_id"] == job.job_id
            assert read_calls(env.ws.root) == before

    asyncio.run(run())
