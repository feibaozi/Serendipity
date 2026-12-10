"""A main task can ask an idle specialist and consume independently bound replies."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch, team_workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("requests_count", [1, 2])
def test_main_data_task_asks_idle_observer_and_uses_each_reply_without_lead_reapproval(env, monkeypatch, requests_count):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：先核对目录覆盖和时点限制。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="e" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    questions = ["目录声明能否证明实际报价覆盖？", "时点未知会怎样限制事后比较？"]
    findings = ["未读取报价，实际覆盖仍未知。", "时点未知须保留为事后研究的适用限制。"]
    calls, parent_inputs, received_refs = [], [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        calls.append(slot)
        if slot == "lead":
            raw = dict(initial_answer="先核对资料边界。", minimum_delivery="提交数据可得性与限制。",
                assignments=[dict(task_ref="scope", role="data", goal="核对目录覆盖与可用时点。",
                                  completion_criteria="提供有依据的可用性意见和未决项。", refs=["dataset"], depends_on=[])])
        elif slot == "data":
            index = len(parent_inputs)
            parent_inputs.append(body)
            if index:
                serialized = json.dumps(body, ensure_ascii=False)
                assert findings[index - 1] in serialized
                materials = body["materials"]
                peer_refs = [ref for ref in materials if ref.startswith("peer:")]
                assert len(peer_refs) == index
                brief = json.loads(body["minimum_delivery"])
                assignment = json.loads(brief["assignment"])
                assert len(assignment["peer_replies"]) == index
                for request_id, reply in assignment["peer_replies"].items():
                    assert reply["ref"] == "peer:" + request_id
                    assert reply["work_id"] and reply["source_binding"]
                    assert json.loads(materials[reply["ref"]]) == reply["reply"]
                received_refs[:] = peer_refs
                assert all(ref.removeprefix("peer:") in serialized for ref in peer_refs)
            if index < requests_count:
                raw = dict(ask_role=dict(role="observer", question=questions[index],
                    decision_use="据答复决定核查范围，保留不能回答的部分。", refs=["dataset", *received_refs], continuation=None))
            else:
                raw = sample_reply("data", "dataset")
                raw["limits"].append(dict(kind="missing", refs=list(received_refs),
                    text="同事回信仅支持当前资料限制，尚无行情观测。", recheck="取得获准报价后核查覆盖。"))
        elif slot == "observer":
            index = calls.count("observer") - 1
            assert questions[index] in json.dumps(body, ensure_ascii=False)
            raw = dict(status="unknown", finding=findings[index], refs=["dataset"])
        else:
            assert slot == "summary"
            item, = body["evidence"]["items"]
            assert item["role"] == "data" and item["work_id"]
            raw = answer(body["evidence"], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            body = dict(review_version=version, allow_role_projection=True)
            assert (await request("POST", base + "/jobs", json=body)).status_code == 202
            for _ in range(500):
                job, = worker.jobs(root, project)
                if job.state in ("completed", "blocked", "needs_reconciliation"):
                    break
                await asyncio.sleep(.025)
            assert job.state == "completed", (job.reason, calls)
            panel = (await request("GET", base)).json()
            summary_item, = panel["summary"]["items"]
            assert summary_item["role"] == "data"
            _, _, _, journal = worker.review.context(root, project)
            with closing(sqlite3.connect(journal)) as db:
                state = team_dispatch.status(db, version)
                main, = [task for task in state["tasks"].values() if task.get("kind") != "assistance"]
                assistants = [task for task in state["tasks"].values() if task.get("kind") == "assistance"]
                assert len(assistants) == requests_count
                assert all(task["role"] == "observer" and task["state"] == "returned" for task in assistants)
                assert summary_item["task_id"] == main["task_id"] and summary_item["work_id"] == main["work_id"]
                assert len({task["task_id"] for task in assistants} | {main["task_id"]}) == requests_count + 1
                assert len(main["peer_replies"]) == requests_count
                for assistant in assistants:
                    peer = main["peer_replies"][assistant["request_id"]]
                    assert assistant["parent_task_id"] == main["task_id"]
                    assert peer["assistance_task_id"] == assistant["task_id"]
                    assert peer["work_id"] == assistant["work_id"]
                notebook = team_workspace.view(db, state["notebook"])
                works = [task["work_id"] for task in assistants] + [main["work_id"]]
                assert len({notebook["work"][work]["target"] for work in works}) == requests_count + 1
            before = list(calls)
            assert (await request("GET", base)).status_code == 200
            assert (await request("POST", base + "/jobs", json=body)).json()["job_id"] == job.job_id
            assert calls == before
        assert calls == ["lead", "data"] + [slot for _ in range(requests_count) for slot in ("observer", "data")] + ["summary"]
        with env.ws.connection() as db:
            tickets = [row[0] for row in db.execute("SELECT request_key FROM model_receipts")]
        assert len(tickets) == len(set(tickets)) == len(calls)
        assert len(set(received_refs)) == requests_count
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
