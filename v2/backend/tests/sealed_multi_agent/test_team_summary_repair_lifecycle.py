"""Normal worker repair outcomes; fixed supplier replies, no research calculation."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker, research_team_round as rounds
from app.main import create_app
from app.research_lab import project_closure, team_dispatch as dispatch, team_rejection as rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("outcome", ["malformed_hold_then_correct", "hold", "wording_only"])
def test_summary_repair_worker_lifecycle(env, monkeypatch, outcome):
    root = env.ws.root
    question = "银行与科技盘中联动：先核查登记目录的口径及限制。"
    minimum = "提交目录口径与限制。"
    project = env.f.create(question, env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="6" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    calls, evidence, bad_originals, repair_inputs = [], [], [], []
    private_marker = "LOCAL_REJECTED_SUMMARY_LIFECYCLE_8127"
    hold_marker = "LOCAL_MALFORMED_HOLD_REASON_4538"
    hold = dict(hold=True, reason="目录缺少可核查时点，暂留负责人。", reopen_when="补入获准的时点说明后重开。")

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "lead":
            raw = dict(initial_answer="先核目录边界。", minimum_delivery=minimum,
                assignments=[dict(task_ref="scope", role="data", goal="核查登记字段与时点。",
                    completion_criteria="列明依据与未决限制。", refs=["dataset"], depends_on=[])])
        elif slot == "data":
            raw = sample_reply("data", "dataset")
        elif slot == "summary":
            evidence.append(deepcopy(body["evidence"]))
            raw = answer(evidence[0], "wait_material")
            raw["items"][0]["work_id"] = "f" * 64
            raw["reason"] = private_marker
            bad_originals.append(deepcopy(raw))
        else:
            assert slot == "repair_summary"
            repair_inputs.append(deepcopy(body))
            assert len(repair_inputs) <= 3, "Unchanged rejection created unbounded repair claims"
            wire = json.dumps(messages, ensure_ascii=False)
            assert private_marker not in wire and hold_marker not in wire
            assert bad_originals[0]["items"][0]["work_id"] not in wire
            assert question in wire and minimum in wire
            good, = evidence[0]["items"]
            assert body["safe_errors"]["allowed_task_work"] == [
                {key: good[key] for key in ("task_id", "role", "work_id")}]
            assert body["evidence"] == evidence[0]
            assert "rejected_reply" not in body and "original_reply" not in body
            if outcome == "hold":
                raw = deepcopy(hold)
            elif outcome == "wording_only":
                raw = deepcopy(bad_originals[0])
                raw["reason"] = "重新解释相同判断，第%s次换一个说法。" % len(repair_inputs)
            elif len(repair_inputs) == 1:
                raw = dict(hold=True, reason=hold_marker)
            else:
                raw = answer(evidence[0], "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                version = (await client.get(base)).json()["review_version"]
                submit = dict(review_version=version, allow_role_projection=True)
                queued = await client.post(base + "/jobs", json=submit)
                assert queued.status_code == 202, queued.text
                deadline = monotonic() + 12
                while monotonic() < deadline:
                    job, = worker.jobs(root, project)
                    if job.state in ("completed", "waiting", "blocked", "needs_reconciliation"):
                        break
                    await asyncio.sleep(.025)
                panel = (await client.get(base)).json()
                expected = "completed" if outcome == "malformed_hold_then_correct" else "waiting"
                assert job.state == expected, (job.state, job.reason, calls, panel.get("summary_repair"))
                correction = panel["summary_repair"]
                expected_status = {"malformed_hold_then_correct": "accepted", "hold": "hold", "wording_only": "no_progress"}[outcome]
                assert correction["status"] == expected_status
                expected_attempts = 2 if outcome == "malformed_hold_then_correct" else 1
                assert correction["attempts"] == expected_attempts
                assert calls == ["lead", "data", "summary"] + ["repair_summary"] * expected_attempts
                task, = panel["tasks"]
                good, = evidence[0]["items"]
                assert task["task_id"] == good["task_id"] and task["status"] == "returned"
                with closing(sqlite3.connect(rounds.context(root, project)[3])) as journal:
                    saved_task = dispatch.status(journal, version)["tasks"][good["task_id"]]
                    assert saved_task["work_id"] == good["work_id"]
                    history = rejection.replay(journal, version, "summary", evidence[0]["binding"])
                    assert history["rejections"][0]["raw"] == bad_originals[0]
                    if outcome == "malformed_hold_then_correct":
                        assert history["rejections"][1]["raw"] == dict(hold=True, reason=hold_marker)
                if outcome == "malformed_hold_then_correct":
                    accepted, = panel["summary"]["items"]
                    assert accepted["work_id"] == good["work_id"]
                    first, second = repair_inputs
                    assert second["parent_claim_binding"] == first["binding"]
                    assert second["binding"] != first["binding"]
                    assert dict(path=["reopen_when"], rule="schema_validation") in second["safe_errors"]["issues"]
                else:
                    assert job.reason == "summary_repair_" + expected_status
                    assert panel["summary"] is None
                    if outcome == "hold":
                        assert correction["reason"] == hold["reason"] and correction["reopen_when"] == hold["reopen_when"]
                before = list(calls)
                for _ in range(3):
                    assert (await client.get(base)).json()["summary_repair"] == correction
                    repeated = await client.post(base + "/jobs", json=submit)
                    assert repeated.json()["job_id"] == job.job_id
                # Cross a normal maintenance tick to catch autonomous claim churn.
                await asyncio.sleep(.7)
                assert calls == before
        with env.ws.connection() as db:
            receipts = [(row[0], json.loads(row[1])) for row in db.execute(
                "SELECT request_key,result FROM model_receipts ORDER BY rowid")]
        assert len(receipts) == len({ticket for ticket, _ in receipts}) == len(calls)
        assert all(result["status"] == "returned" for _, result in receipts)
        assert json.loads(receipts[2][1]["content"]) == bad_originals[0]
        assert not project_closure.status(root, project)["closed"]
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
