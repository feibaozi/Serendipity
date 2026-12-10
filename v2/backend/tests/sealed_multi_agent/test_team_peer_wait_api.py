"""Independent continuation can explicitly wait for its exact peer reply or known failure."""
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


@pytest.mark.parametrize("peer_valid", [True, False])
def test_independent_continuation_waits_for_exact_peer_event_then_wakes_once(env, monkeypatch, peer_valid):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：独立核对目录口径，并协助核查覆盖。", env.d["dataset_id"])
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="1" * 64, role_design=True)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    observer_entered, observer_release = Event(), Event()
    calls, parent_bodies, request_ids = [], [], []
    independent_summary = "已核目录单位，下一步独立区分时点限制。"

    def progress(summary, next_action, wait_for=None):
        return dict(summary=summary + ' 已核登记口径；下一步依据回信保留或收窄范围，覆盖未知时保留限制，避免用目录代替观测。',
                    evidence_refs=["dataset"], unresolved="覆盖意见是否改变可交付范围？",
                    next_action=next_action, wait_for=wait_for)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        body = json.loads(messages[1]["content"])
        owner_stage = body["stage_origin"]["stage"] if slot == "owner_work" else None
        slot = owner_stage or slot
        calls.append(slot)
        if slot == "lead":
            raw = dict(initial_answer="先核对目录，缺口在任务内求助。", minimum_delivery="提供资料依据和限制。",
                assignments=[dict(task_ref="scope", role="data", goal="核查口径和实际覆盖边界。",
                    completion_criteria="提交可核查依据及缺口。", refs=sorted(body["materials"]), depends_on=[],
                    method_delivery=None)])
        elif slot == "data":
            parent_bodies.append(body)
            index = len(parent_bodies)
            if index == 1:
                assignment = json.loads(json.loads(body["minimum_delivery"])["assignment"])
                assert assignment['progress_protocol'] == 'task_progress_v2'
                raw = dict(ask_role=dict(role="observer", question="目录声明能否证明实际覆盖？",
                    decision_use="确认哪些覆盖断言仍须保留。", refs=["dataset"],
                    continuation=progress(independent_summary, "continue")))
            elif index == 2:
                assignment = json.loads(json.loads(body["minimum_delivery"])["assignment"])
                request_id, = assignment["peer_requests"]
                request_ids.append(request_id)
                assert not assignment["peer_replies"]
                assert independent_summary in json.dumps(body, ensure_ascii=False)
                raw = dict(task_progress=progress("独立时点核查已记录，等待对应覆盖答复。", "wait",
                                                 dict(kind="peer", request_id=request_id)))
            else:
                assert index == 3
                request_id, = request_ids
                assignment = json.loads(json.loads(body["minimum_delivery"])["assignment"])
                wake = assignment["wake_receipt"]
                reply = assignment["peer_replies"][request_id]
                assert wake["request_id"] == request_id and wake["peer_reply_binding"]
                raw = sample_reply("data", "dataset")
                if peer_valid:
                    assert reply["op"] == "peer_reply" and reply["reply"]["finding"] == "实际覆盖尚无观测可核。"
                    assert wake["peer_work_id"] == reply["work_id"]
                    assert wake["peer_source_binding"] == reply["source_binding"]
                    assert json.loads(body["materials"]["peer:" + request_id]) == reply["reply"]
                    raw["limits"].append(dict(kind="missing", text="依同事回信保留覆盖未知。",
                        refs=["peer:" + request_id], recheck="取得获准报价后核查。"))
                else:
                    assert reply['op'] == 'peer_repair_reply' and reply['reply']['finding'] == '补正后确认实际覆盖仍未知。'
                    history = assignment['peer_messages'][request_id]
                    assert [message['op'] for message in history] == ['peer_failure', 'peer_repair_reply']
                    assert reply['repair_of_failure'] == history[0]['message_id']
                    assert wake['peer_reply_binding'] == reply['message_id']
                    assert wake['peer_work_id'] == reply['work_id'] and wake['peer_source_binding'] == reply['source_binding']
                    assert json.loads(body['materials']['peer:' + request_id]) == reply['reply']
                    raw['limits'].append(dict(kind='missing', text='保留原失败诊断和补正后覆盖未知。',
                        refs=['peer:' + request_id], recheck='补获准覆盖证据。'))
                assert observer_release.is_set()
        elif slot == "observer":
            observer_entered.set()
            assert observer_release.wait(25), "controlled peer reply was not released"
            raw = dict(status="unknown", finding="实际覆盖尚无观测可核。", refs=["dataset" if peer_valid else "outside_scope"])
        elif slot == 'repair_observer':
            assert not peer_valid
            raw = dict(status='unknown', finding='补正后确认实际覆盖仍未知。', refs=['dataset'])
        else:
            assert owner_stage == "summary"
            evidence = body["current_business_request"]["evidence"]
            primary, = evidence["items"]
            assert primary["role"] == "data" and primary["work_id"]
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

    def read_state(version):
        journal = worker.review.context(root, project)[3]
        if not journal.is_file():
            return None
        with closing(sqlite3.connect(journal)) as db:
            rows = team_dispatch._history(db, version)
            return team_dispatch._state(rows) if rows else None

    async def wait_until(check, description):
        deadline = monotonic() + 12
        while monotonic() < deadline:
            result = check()
            if result:
                return result
            await asyncio.sleep(.025)
        raise AssertionError((description, calls))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request("GET", base)).json()["review_version"]
            queued_body = dict(review_version=version, allow_role_projection=True)
            try:
                assert (await request("POST", base + "/jobs", json=queued_body)).status_code == 202
                assert await asyncio.to_thread(observer_entered.wait, 10), calls
                def waiting():
                    state = read_state(version)
                    if state is None:
                        return None
                    primary = next(task for task in state["tasks"].values() if task["kind"] == "primary")
                    return primary if primary["state"] == "waiting_input" and primary.get("wait_basis") else None
                primary = await wait_until(waiting, "parent's explicit peer wait committed")
                assert primary["wait_basis"] == dict(request_id=request_ids[0], reply_binding=None)
                assert not primary["peer_replies"] and calls.count("data") == 2
                before = list(calls)
                assert (await request("GET", base)).status_code == 200
                assert calls == before and not observer_release.is_set()
            finally:
                observer_release.set()
            def finished():
                job, = worker.jobs(root, project)
                return job if job.state == "completed" else None
            job = await wait_until(finished, "peer event wakes the waiting parent")
            state = read_state(version)
            primary = next(task for task in state["tasks"].values() if task["kind"] == "primary")
            assert primary["state"] == "returned" and primary["work_id"]
            assert primary["wake_receipt"]["request_id"] == request_ids[0]
            with closing(sqlite3.connect(worker.review.context(root, project)[3])) as db:
                history = team_dispatch._history(db, version)
            wakes = [row["event"] for row in history if row["event"]["op"] == "wake"]
            assert len(wakes) == 1 and wakes[0]["request_id"] == request_ids[0]
            assert wakes[0]["progress_binding"] == primary["progress_binding"]
            before = list(calls)
            assert (await request("POST", base + "/jobs", json=queued_body)).json()["job_id"] == job.job_id
            assert (await request("GET", base)).status_code == 200 and calls == before
        assert calls.count("lead") == calls.count("observer") == calls.count("summary") == 1
        assert calls.count("data") == 3
        assert calls.count('repair_observer') == (0 if peer_valid else 1)
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0

    asyncio.run(run())
