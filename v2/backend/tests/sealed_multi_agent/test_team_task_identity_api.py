"""Two E-case data assignments remain distinct through the real application worker."""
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
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply


@pytest.mark.parametrize("dependent", [False, True])
def test_same_role_tasks_keep_distinct_tickets_submissions_and_reviews(env, monkeypatch, dependent):
    root = env.ws.root
    question = "银行与科技盘中联动：核查目录口径与覆盖限制，暂不计算行情。"
    project = env.f.create(question, env.d["dataset_id"])
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="b" * 64)
    assignments = [
        dict(task_ref="semantics", role="data", goal="核对字段与时点口径", completion_criteria="列明目录支持的口径及未知项。",
             refs=["dataset"], depends_on=[]),
        dict(task_ref="coverage", role="data", goal="核对登记来源覆盖限制", completion_criteria="区分登记范围与尚未验证的有效覆盖。",
             refs=["dataset"], depends_on=["semantics"] if dependent else []),
    ]
    first = dict(initial_answer="先核两项独立的数据条件。", minimum_delivery="分别报告目录口径和覆盖边界。",
                 assignments=assignments)
    calls = []
    evidence_seen = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            assert body["question"] == question
            raw = first
        elif slot == "data":
            brief = json.loads(body["minimum_delivery"])
            current = json.loads(brief["assignment"])
            chosen = next(a for a in assignments if a["goal"] == current["goal"])
            raw = sample_reply("data", "dataset")
            raw["observed"] = "该任务已核 " + chosen["task_ref"]
            raw["refs"] = ["dataset"]
        else:
            assert slot == "summary"
            evidence = body["evidence"]
            evidence_seen.append(evidence)
            assert len(evidence["items"]) == 2
            raw = dict(items=[dict(task_id=item["task_id"], work_id=item["work_id"], role=item["role"],
                                  outcome="adopt", reason="采纳该任务的目录核查，未启动研究计算。",
                                  basis="该任务提交记录及其资料引用。") for item in evidence["items"]],
                       next_step="wait_material", reason="两项基础核查分别保留，行情比较尚待材料。")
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
            submit = dict(review_version=version, allow_role_projection=True)
            queued = await request("POST", base + "/jobs", json=submit)
            assert queued.status_code == 202, queued.text
            for _ in range(400):
                job, = worker.jobs(root, project)
                if job.state in ("completed", "blocked", "needs_reconciliation"):
                    break
                await asyncio.sleep(.025)
            assert job.state == "completed", (job.reason, calls)
            assert job.decision["action"] == "wait_material" and job.plan is None
            panel = (await request("GET", base)).json()
            tasks = panel["tasks"]
            expected = {seal([version, seal(first), a["task_ref"]]): a for a in assignments}
            assert len(tasks) == 2 and {t["task_id"] for t in tasks} == set(expected)
            for task in tasks:
                assert task["role"] == "data" and task["status"] == "returned"
                assert task["goal"] == expected[task["task_id"]]["goal"]
                assert task["completion_criteria"] == expected[task["task_id"]]["completion_criteria"]
            assert {i["task_id"] for i in panel["summary"]["items"]} == set(expected)
            _, _, _, journal = worker.review.context(root, project)
            with closing(sqlite3.connect(journal)) as db:
                rows = team_dispatch._history(db, version)
                state = team_dispatch._state(rows)
                sent = [team_dispatch._sent(rows, task_id)["request"] for task_id in expected]
                works = [state["tasks"][task_id]["work_id"] for task_id in expected]
                notebook = team_workspace.view(db, state["notebook"])
                assert len(set(works)) == 2
                assert len({notebook["work"][work]["packet"]["target"] for work in works}) == 2
                assert len({packet["binding"] for packet in sent}) == 2
                if dependent:
                    semantics, coverage = expected
                    collected = next(i for i, r in enumerate(rows)
                                     if r["event"].get("op") == "collect" and r["event"]["task_id"] == semantics)
                    started = next(i for i, r in enumerate(rows)
                                   if r["event"].get("op") == "dispatch" and r["event"]["task_id"] == coverage)
                    assert collected < started
            tickets = [seal(["precompute_team_task", project, version, task_id, packet["binding"]])
                       for task_id, packet in zip(expected, sent)]
            with env.ws.connection() as db:
                receipts = {row[0] for row in db.execute("SELECT request_key FROM model_receipts")}
            assert len(set(tickets)) == 2 and set(tickets) <= receipts
            provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
            assert provider is not None
            with pytest.raises(ValueError, match="misbound team slot ticket"):
                provider.known_reply("data", tickets[0], sent[1])
            with pytest.raises(ValueError, match="misbound team slot ticket"):
                provider.known_reply("data", tickets[1], sent[0])
            with pytest.raises(ValueError):
                transport._known_reply(root, project, "data", tickets[0], job.chain_id, expected_wire_hash=seal(provider._messages(sent[1])))
            assert {item["work_id"] for item in panel["summary"]["items"]} == set(works)
            before = list(calls)
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert (await request("GET", base)).json()["tasks"] == tasks
            assert calls == before
        async with app.router.lifespan_context(app):
            assert (await request("GET", base)).json()["tasks"] == tasks
        assert calls.count("lead") == 1 and calls.count("data") == 2 and calls.count("summary") == 1
        assert len(evidence_seen) == 1
        usage = worker.chain_budget.project_status(root, project)["chain"]["usage"]
        assert usage["model_calls"] == 4 and usage["compute_attempts"] == 0

    asyncio.run(run())
