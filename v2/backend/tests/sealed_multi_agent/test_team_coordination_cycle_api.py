"""Two same-role tasks expose a real dependency reversal to the lead during execution."""
import asyncio
from contextlib import closing
import getpass
import json
import sqlite3
from threading import Event
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_coordination, team_dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_lead_resolves_task_dependency_reversal_without_treating_same_role_as_a_cycle(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：分别核对口径、覆盖与独立材料记录。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="6" * 64)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    beta_entered, beta_release = Event(), Event()
    calls, identities, owner_inputs, decisions, owner_packets = [], {}, {}, [], {}

    def send(route, messages, output, *, before_send, build_messages, native_request=False):
        before_send()
        assert not native_request
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        owner_stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        if owner_stage == 'coordination':
            owner_packets[body['current_business_request']['case_id']] = body
            assert body['progress_protocol'] == 'task_progress_v2'
            body = body['current_business_request']
        elif owner_stage == 'summary':
            body = body['current_business_request']
        slot = owner_stage or slot
        calls.append(slot)
        if slot == "lead":
            raw = dict(initial_answer="先独立核查，再按实际依赖协调。", minimum_delivery="分别交付口径、覆盖与记录。",
                assignments=[dict(task_ref=goal, role=role, goal=goal, completion_criteria="提交有来源的阶段意见。",
                                  refs=["dataset"], depends_on=[])
                             for goal, role in (("alpha", "data"), ("beta", "data"), ("independent", "observer"))])
        elif slot == "data":
            current = json.loads(json.loads(body["minimum_delivery"])["assignment"])
            assert current['progress_protocol'] == 'task_progress_v2'
            goal = current["goal"]
            owner_inputs.setdefault(goal, []).append(body)
            identities.update({task["goal"]: task["task_id"] for task in current["team_tasks"]})
            if len(owner_inputs[goal]) == 1:
                if goal == "beta":
                    beta_entered.set()
                    assert beta_release.wait(25), "beta first response was not released"
                target = "beta" if goal == "alpha" else "alpha"
                raw = dict(coordination_request=dict(kind="dependency", requirement=goal + "需要" + target + "的具体交付。",
                    impact="请负责人核对实际依赖，独立记录继续。", related_task_ids=[identities[target]], refs=["dataset"]))
            else:
                assert goal in ("alpha", "beta") and len(owner_inputs[goal]) == 2
                if goal == "alpha":
                    assert not current["pending_team_replies"]
                else:
                    alpha = current["pending_team_replies"][identities["alpha"]]
                    assert alpha["role"] == "data" and alpha["work_id"] and alpha["reply"]["observed"] is None
                raw = sample_reply("data", "dataset")
        elif slot == "observer":
            raw = sample_reply("observer", "dataset")
        elif slot == "coordination":
            requester = body["requester"]["task_id"]
            tasks = {task["task_id"]: task for task in body["tasks"]}
            assert tasks[identities["alpha"]]["role"] == tasks[identities["beta"]]["role"] == "data"
            if not decisions:
                assert requester == identities["alpha"]
                dependencies = [dict(task_id=identities["alpha"], depends_on=[identities["beta"]])]
            else:
                assert len(decisions) == 1 and requester == identities["beta"]
                assert body["request"]["related_task_ids"] == [identities["alpha"]]
                assert tasks[identities["alpha"]]["depends_on"] == [identities["beta"]]
                assert tasks[identities["beta"]]["depends_on"] == []
                dependencies = [dict(task_id=identities["alpha"], depends_on=[]),
                                dict(task_id=identities["beta"], depends_on=[identities["alpha"]])]
            raw = dict(action="revise_dependencies", reason="按具体任务解除相互等待，先由alpha独立核查再交beta使用。",
                       dependencies=dependencies, task_order=[], stopped_task_ids=[])
            decisions.append((body, raw))
        else:
            assert slot == "summary"
            evidence = body["evidence"]
            assert len(evidence["items"]) == 3
            retained = evidence["coordination_decisions"]
            assert len(retained) == 2
            assert {case["case_id"] for case in retained} == {packet["case_id"] for packet, _ in decisions}
            for case in retained:
                assert case["request"]["request"]["kind"] == "dependency"
                assert case["decision"] == next(raw for packet, raw in decisions if packet["case_id"] == case["case_id"])
            raw = answer(evidence, "wait_material")
        if owner_stage:
            raw = dict(business_decision=raw)
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    base = f"/api/v2/research-lab/projects/{project}/team-review"

    async def request(method, path, **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            return await client.request(method, path, **kwargs)

    def read(version):
        with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
            history = team_dispatch._history(db, version)
            return team_dispatch._state(history), history

    async def wait_until(check, label):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        raise AssertionError((label, calls))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            submit = dict(review_version=version, allow_role_projection=True)
            try:
                assert (await request("POST", base + "/jobs", json=submit)).status_code == 202
                assert await asyncio.to_thread(beta_entered.wait, 10), calls
                def first_applied():
                    current, history = read(version)
                    alpha = current["tasks"][identities["alpha"]]
                    independent = current["tasks"][identities["independent"]]
                    return (current, history) if alpha["depends_on"] == [identities["beta"]] and independent["state"] == "returned" else None
                current, history = await wait_until(first_applied, "first real dependency and independent work committed")
                assert len(decisions) == 1 and len(owner_inputs["alpha"]) == 1
                original_beta = next(row["event"]["request"] for row in history if row["event"]["op"] == "dispatch"
                                     and row["event"]["task_id"] == identities["beta"])
                assert current["tasks"][identities["beta"]]["state"] == "dispatched"
                assert current["tasks"][identities["beta"]]["binding"] == original_beta["binding"]
            finally:
                beta_release.set()
            def finished():
                job, = worker.jobs(root, project)
                return job if job.state == "completed" else None
            job = await wait_until(finished, "second lead decision resolves the dependency reversal")
            current, history = read(version)
            assert current["tasks"][identities["alpha"]]["depends_on"] == []
            assert current["tasks"][identities["beta"]]["depends_on"] == [identities["alpha"]]
            assert all(task["state"] == "returned" and task["work_id"] for task in current["tasks"].values())
            original_again = next(row["event"]["request"] for row in history if row["event"]["op"] == "dispatch"
                                  and row["event"]["task_id"] == identities["beta"])
            assert original_again == original_beta
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                for packet, raw in decisions:
                    record = team_coordination.replay(db, version, packet["case_id"])
                    assert record["status"] == "applied" and record["effective_raw"] == raw
                    assert record['effective_origin'] == 'owner_work' and record['raw'] is None
            before = list(calls)
            assert (await request("GET", base)).json()["summary"]
            assert (await request("POST", base + "/jobs", json=submit)).json()["job_id"] == job.job_id
            assert calls == before
        with env.ws.connection() as db:
            tickets = [row[0] for row in db.execute("SELECT request_key FROM model_receipts")]
        coordinator_tickets = [transport.owner_work_ticket(project, version, owner_packets[packet['case_id']])
            for packet, _ in decisions]
        assert len(coordinator_tickets) == len(set(coordinator_tickets)) == 2
        assert all(tickets.count(ticket) == 1 for ticket in coordinator_tickets)
        assert len(tickets) == len(set(tickets)) == len(calls) == 9
        assert calls.count("data") == 4 and calls.count("coordination") == 2 and calls.count("summary") == 1
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
        with env.ws.connection(readonly=True) as db:
            assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0] == 0
            assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0] == 0
        (root / 'owner-cycle-proof.json').write_text(json.dumps(dict(
            evidence_level='fixed-provider-owner-coordination-normal-service', calls=calls,
            task_ids=identities, decisions=decisions, owner_tickets=coordinator_tickets,
            final=job.model_dump(), formal_approvals=0, formal_starts=0, official_model_calls=0),
            ensure_ascii=False, indent=2), encoding='utf-8')

    asyncio.run(run())
