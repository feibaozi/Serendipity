"""Direct assistance through real resident dispatch, with fixed provider replies."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
import traceback
from threading import Event
from time import monotonic

import httpx
import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_research_rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.mark.parametrize("waiting_head", [False, True])
def test_direct_reply_respects_active_role_and_round_receipts(env, monkeypatch, waiting_head):
    e = env
    project = e.client.post("/projects", json={"original_text": e.p["original_text"]}).json()["project_id"]
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get("/projects/" + project + "/intent-alignment").json()
    response = e.client.post("/projects/" + project + "/intent-confirmations", json=dict(
        expected_epoch=0, **alignment["proposal"], minimum_delivery="Coverage and limitations.", confirm_intent=True))
    assert response.status_code == 200, response.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode="live", team_authorization="a"*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, "configured_route", lambda: deepcopy(ROUTE))
    main_release, helper_release, observer_release = Event(), Event(), Event()
    main_entered, helper_entered, observer_entered = Event(), Event(), Event()
    data_calls, custodian_calls, owner_summaries = [], [], []
    marker = "同事核实资料覆盖仍未知。"

    def read_state():
        path = next(e.ws.root.glob("team-review-*.sqlite"), None)
        if path is None:
            return dict(tasks={}), []
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                return dict(tasks={}), []
            version = path.stem.removeprefix("team-review-")
            return dispatch.status(db, version), list(team_research_rounds.rounds(db, version, project).values())

    def ask(role):
        return dict(ask_role=dict(role=role, question="目录能证明实际覆盖吗？",
            decision_use="依据回信说明材料限制。", refs=["_question"], continuation=None))

    def fixed_sender(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        purpose = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        if purpose == "owner_work":
            if body["stage_origin"]["stage"] == "lead":
                raw = dict(business_decision=dict(initial_answer="Check scope.", minimum_delivery="Coverage and limitations.",
                    assignments=[dict(task_ref=role, role=role, goal="Report scope.",
                        completion_criteria="State evidence and limitations.", refs=sorted(body["materials"]),
                        depends_on=[], method_delivery=None) for role in ("data", "custodian")]))
            else:
                owner_summaries.append(body)
                raw = dict(business_decision=answer(body["current_business_request"]["evidence"], "stop_round"))
        elif purpose == "data":
            data_calls.append(body)
            brief = json.loads(body["minimum_delivery"])
            assignment = json.loads(brief["assignment"])
            if assignment["kind"] == "assistance":
                helper_entered.set()
                if waiting_head:
                    assert helper_release.wait(45), "helper was never released"
                else:
                    state, _ = read_state()
                    main = next(task for task in state["tasks"].values() if task["role"] == "data" and task["kind"] == "primary")
                    assert main["work_id"], "helper preempted unfinished main work"
                raw = dict(status="unknown", finding=marker, refs=["_question"])
            elif waiting_head and len(data_calls) == 1:
                raw = ask("observer")
            else:
                if not waiting_head:
                    main_entered.set()
                    assert main_release.wait(45), "main task was never released"
                if waiting_head:
                    assert marker in json.dumps(body, ensure_ascii=False)
                raw = sample_reply("data", "_question")
        elif purpose == "custodian":
            custodian_calls.append(body)
            if len(custodian_calls) == 1:
                raw = ask("data")
            else:
                assert marker in json.dumps(body, ensure_ascii=False)
                raw = sample_reply("custodian", "_question")
                raw["refs"].extend(ref for ref in body["materials"] if ref.startswith("peer:"))
        else:
            assert waiting_head and purpose == "observer"
            observer_entered.set()
            assert observer_release.wait(45), "observer was never released"
            raw = dict(status="unknown", finding=marker, refs=["_question"])
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)

    def sender(*args, **kwargs):
        try:
            return fixed_sender(*args, **kwargs)
        except Exception:
            (e.ws.root.parent / 'fixed-sender-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
            raise

    monkeypatch.setattr(transport.model_channel, "send_once", sender)
    app = create_app()
    base = "/api/v2/research-lab/projects/" + project + "/team-review"
    checked = []

    async def run():
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                    panel = await client.get(base)
                    response = await client.post(base + "/jobs", json=dict(
                        review_version=panel.json()["review_version"], allow_role_projection=True))
                    assert response.status_code == 202, response.text
                deadline = monotonic() + 100
                while monotonic() < deadline:
                    state, rounds = read_state()
                    tasks = list(state["tasks"].values())
                    data_main = next((t for t in tasks if t["role"] == "data" and t["kind"] == "primary"), None)
                    data_helper = next((t for t in tasks if t["role"] == "data" and t["kind"] == "assistance"), None)
                    if not waiting_head:
                        if not checked and main_entered.is_set() and data_helper:
                            assert data_helper["state"] == "ready"
                            assert not helper_entered.is_set() and not owner_summaries
                            assert data_main.get("work_id") is None
                            current_job, = worker.jobs(e.ws.root, project)
                            assert not worker._consume_job(e.ws.root, current_job.job_id)
                            checked.append("helper_waited_for_active_main")
                            main_release.set()
                    else:
                        if "head_skipped" not in checked and helper_entered.is_set() and observer_entered.is_set():
                            assert data_main["state"] == "waiting_input"
                            assert data_helper["state"] == "dispatched"
                            assert not owner_summaries and rounds[-1]["replies"] == {}
                            checked.append("head_skipped")
                            observer_release.set()
                        if "head_skipped" in checked and "no_preemption" not in checked and data_main["state"] == "ready":
                            assert data_helper["state"] == "dispatched"
                            assert len(data_calls) == 2, "resumed main preempted its active helper"
                            checked.append("no_preemption")
                            helper_release.set()
                    jobs = worker.jobs(e.ws.root, project)
                    if jobs and (jobs[0].state in ('blocked', 'needs_reconciliation', 'failed')
                                 or jobs[0].reason == 'platform_execution_blocked'):
                        raise AssertionError(jobs[0].model_dump())
                    if jobs and jobs[0].state == "completed":
                        break
                    await asyncio.sleep(0.03)
                assert checked
                if waiting_head:
                    assert checked == ["head_skipped", "no_preemption"]
                assert jobs[0].state == "completed", jobs[0].model_dump()
        finally:
            main_release.set()
            helper_release.set()
            observer_release.set()

    asyncio.run(run())
    state, rounds = read_state()
    assert len(owner_summaries) == 1
    assert len(rounds) == 1 and len(rounds[0]["task_ids"]) == 2 and len(rounds[0]["replies"]) == 2
    assert all(task["work_id"] for task in state["tasks"].values())
    path = next(e.ws.root.glob("team-review-*.sqlite"))
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        events = [json.loads(raw)["event"] for raw, in db.execute("SELECT body FROM specialist_rounds ORDER BY rowid")]
    for task_id in rounds[0]["task_ids"]:
        assert sum(event.get("op") == "collect" and event.get("task_id") == task_id
                   and event.get("error") is None for event in events) == 1

