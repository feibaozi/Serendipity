"""A primary author repair keeps its FIFO slot and counts toward round readiness."""
import asyncio
from copy import deepcopy
import getpass
import json
import sqlite3
from threading import Event, Lock
from time import monotonic

import httpx

from app.api import research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_research_rounds as rounds
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE, quote, grant, invoke
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_primary_author_repair_precedes_later_task_and_completes_round(env, monkeypatch):
    e = env
    project = e.client.post("/projects", json={"original_text": e.p["original_text"]}).json()["project_id"]
    assert invoke(e, project, grant(e, project, quote(e, project))).status_code == 200
    alignment = e.client.get("/projects/" + project + "/intent-alignment").json()
    confirmation = e.client.post("/projects/" + project + "/intent-confirmations", json=dict(
        expected_epoch=0, **alignment["proposal"], minimum_delivery="Coverage and access.", confirm_intent=True))
    assert confirmation.status_code == 200, confirmation.text
    ResearchChain(e.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=1200, mode="live", team_authorization="a"*64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: deepcopy(ROUTE))
    monkeypatch.setattr(worker, "configured_route", lambda: deepcopy(ROUTE))
    first_entered, other_entered, release = Event(), Event(), Event()
    repair_entered, release_repair = Event(), Event()
    calls = []
    mutex = Lock()
    data_calls = []
    active_data = 0
    maximum_data = 0

    def sender(route, messages, output, *, before_send, build_messages, native_request=False):
        nonlocal active_data, maximum_data
        before_send()
        purpose = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        calls.append(purpose)
        if purpose == "owner_work":
            if body["stage_origin"]["stage"] == "lead":
                raw = dict(business_decision=dict(initial_answer="Check scope.", minimum_delivery="Coverage and access.",
                    assignments=[dict(task_ref=ref, role=role, goal="Report scope.", completion_criteria="State the boundary.",
                        refs=sorted(body["materials"]), depends_on=[], method_delivery=None)
                        for ref, role in [("first-data", "data"), ("second-data", "data"), ("parallel", "custodian")]]))
            else:
                raw = dict(business_decision=answer(body["current_business_request"]["evidence"], "stop_round"))
        elif purpose == "data":
            with mutex:
                data_calls.append(body)
                index = len(data_calls)
                active_data += 1
                maximum_data = max(maximum_data, active_data)
            try:
                if index == 1:
                    first_entered.set()
                    assert release.wait(45), "first task was never released"
                raw = sample_reply("data", "_question")
                if index == 1:
                    raw["unexpected_field"] = "Fixed schema failure, returned to its original author."
            finally:
                with mutex:
                    active_data -= 1
        elif purpose == "repair_data":
            repair_entered.set()
            assert release_repair.wait(45), "Original author repair was never released."
            raw = sample_reply("data", "_question")
        else:
            assert purpose == "custodian"
            other_entered.set()
            assert release.wait(45), "parallel task was never released"
            raw = sample_reply("custodian", "_question")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=None)

    monkeypatch.setattr(transport.model_channel, "send_once", sender)
    app = create_app()
    base = "/api/v2/research-lab/projects/" + project + "/team-review"
    checked = False
    repair_checked = False

    async def run():
        nonlocal checked, repair_checked
        try:
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                    panel = await client.get(base)
                    response = await client.post(base + "/jobs", json=dict(
                        review_version=panel.json()["review_version"], allow_role_projection=True))
                    assert response.status_code == 202, response.text
                version = panel.json()["review_version"]
                path = e.ws.root / ("team-review-" + version + ".sqlite")
                deadline = monotonic() + 35
                while monotonic() < deadline:
                    if not checked and first_entered.is_set() and other_entered.is_set():
                        path = next(e.ws.root.glob("team-review-*.sqlite"))
                        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
                            state = dispatch.status(db, panel.json()["review_version"])
                        data_states = [task["state"] for task in state["tasks"].values() if task["role"] == "data"]
                        assert sorted(data_states) == ["dispatched", "ready"]
                        assert len(data_calls) == 1
                        checked = True
                        release.set()
                    if repair_entered.is_set() and not repair_checked:
                        assert len(data_calls) == 1, "Later same-role task preempted original author repair."
                        assert maximum_data == 1
                        repair_checked = True
                        release_repair.set()
                    jobs = worker.jobs(e.ws.root, project)
                    if jobs and jobs[0].state == "completed":
                        break
                    if repair_checked and len(data_calls) == 2 and jobs and jobs[0].state in ("waiting", "blocked", "needs_reconciliation"):
                        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
                            tasks = dispatch.status(db, version)["tasks"]
                        if all(task["state"] == "returned" for task in tasks.values()):
                            break
                    await asyncio.sleep(0.02)
                assert checked, "independent role did not proceed while first data task was active"
                assert repair_checked, dict(calls=calls, jobs=[j.model_dump() for j in jobs])
                with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
                    facts = rounds.rounds(db,version,project)
                    round_ops = [op for op, in db.execute(
                        "SELECT json_extract(body,'$.event.op') FROM specialist_rounds WHERE subject=? ORDER BY seq",
                        (seal(rounds._subject(version,project)),))]
                    events = [row['event'] for row in dispatch._history(db,version)]
                    task_states = dispatch.status(db,version)['tasks']
                current, = facts.values()
                proof = dict(round_ops=round_ops, calls=calls, jobs=[j.model_dump() for j in jobs], round=current,
                    task_states={key:task['state'] for key,task in task_states.items()},
                    events=[{key:event[key] for key in ('op','task_id','error','work_id') if key in event} for event in events])
                (e.ws.root.parent/'repair-fifo-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
                assert all(task['state']=='returned' for task in task_states.values()), proof
                assert len([event for event in events if event['op']=='repair_success']) == 1, proof
                assert len(current['replies']) == 3, proof
                assert current['ready_binding'] is not None, proof
                assert round_ops.count('ready') == 1, proof
                assert current['review']['phase'] == 'applied', proof
                assert calls.count('repair_data') == 1, proof
                assert calls.index('repair_data') < len(calls)-1-calls[::-1].index('data'), proof
                assert calls.count('owner_work') == 2, proof
                assert jobs[0].state == "completed", proof
        finally:
            release.set()
            release_repair.set()

    asyncio.run(run())
    assert len(data_calls) == 2 and maximum_data == 1

