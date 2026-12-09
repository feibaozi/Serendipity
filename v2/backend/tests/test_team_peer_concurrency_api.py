"""Controlled provider waits prove independent work commits before the held reply returns."""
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
from app.research_lab import team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("scope", ["same_job", "other_job"])
def test_held_method_reply_does_not_block_ready_peer_or_independent_job(env, monkeypatch, scope):
    root = env.ws.root
    question_e = "银行与科技盘中联动：并行核查数据和方法限制。"
    question_f = "早段净买：独立核查登记资料边界。"
    projects = {q: env.f.create(q, env.d["dataset_id"]) for q in (question_e, question_f)}
    for project in projects.values():
        ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="f" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    method_entered, method_release = Event(), Event()
    calls, data_inputs = [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        question = body.get("question") or body.get("task", {}).get("question") or body["evidence"]["question"]
        calls.append((question, slot))
        if slot == "lead":
            roles = ["method", "data"] if question == question_e else ["data"]
            raw = dict(initial_answer="按资料需要安排独立任务。", minimum_delivery="各自提交依据和限制。",
                assignments=[dict(task_ref=role, role=role, goal="核查" + role + "限制。",
                                  completion_criteria="提交可核查的阶段意见。", refs=["dataset"], depends_on=[]) for role in roles])
        elif slot == "method":
            assert question == question_e
            method_entered.set()
            assert method_release.wait(25), "controlled held reply was not released"
            raw = sample_reply("method", "dataset")
        elif slot == "data":
            if question == question_e:
                data_inputs.append(body)
                if len(data_inputs) == 1:
                    raw = dict(ask_role=dict(role="observer", question="目录声明能证明实际覆盖吗？",
                        decision_use="根据答复决定保留哪些资料限制。", refs=["dataset"], continuation=None))
                else:
                    assert "实际覆盖仍未知" in json.dumps(body, ensure_ascii=False)
                    raw = sample_reply("data", "dataset")
                    raw["limits"].append(dict(kind="missing", refs=[ref for ref in body["materials"] if ref.startswith("peer:")],
                        text="同事确认目录未能证明实际覆盖。", recheck="取得获准报价后核查覆盖。"))
            else:
                raw = sample_reply("data", "dataset")
        elif slot == "observer":
            raw = dict(status="unknown", finding="目录已登记，实际覆盖仍未知。", refs=["dataset"])
        else:
            assert slot == "summary"
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def enqueue(question):
        base = f"/api/v2/research-lab/projects/{projects[question]}/team-review"
        version = (await request("GET", base)).json()["review_version"]
        queued = await request("POST", base + "/jobs", json=dict(review_version=version, allow_role_projection=True))
        assert queued.status_code == 202, queued.text
        return version

    async def wait_until(check, description):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        raise AssertionError((description, calls))

    def e_commits(version):
        journal = worker.review.context(root, projects[question_e])[3]
        if not journal.is_file():
            return None
        with closing(sqlite3.connect(journal)) as db:
            state = team_dispatch.status(db, version)
        tasks = list(state["tasks"].values())
        data = next(task for task in tasks if task["role"] == "data" and task["kind"] == "primary")
        observer = next((task for task in tasks if task["role"] == "observer"), None)
        if data["state"] == "returned" and observer and observer["state"] == "returned":
            method = next(task for task in tasks if task["role"] == "method")
            assert method["state"] == "dispatched"
            assert data["work_id"] and observer["work_id"]
            return state
        return None

    async def run():
        async with app.router.lifespan_context(app):
            try:
                version_e = await enqueue(question_e)
                assert await asyncio.to_thread(method_entered.wait, 10), calls
                assert not method_release.is_set()
                if scope == "same_job":
                    await wait_until(lambda: e_commits(version_e), "peer and parent commits while method held")
                    assert len(data_inputs) == 2
                    assert (question_e, "summary") not in calls
                else:
                    await enqueue(question_f)
                    def other_completed():
                        rows = worker.jobs(root, projects[question_f])
                        return rows and rows[0].state == "completed"
                    await wait_until(other_completed, "independent job completes while E method held")
                    assert (question_f, "summary") in calls
                assert not method_release.is_set()
            finally:
                method_release.set()
            await wait_until(lambda: worker.jobs(root, projects[question_e])[0].state == "completed", "E finishes after release")
            assert (question_e, "summary") in calls
        for project in projects.values():
            assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
