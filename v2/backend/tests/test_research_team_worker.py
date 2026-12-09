import asyncio
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from threading import Event

import pytest

from app.api import research_team_worker as worker
from app.research_lab import team_dispatch
from test_project_team_review_api import clients, Fixed
from test_research_lab_dialogue_u2 import env, ROUTE
from test_research_role_transport import chain
from test_research_lab_data_registration import commit, e
from test_team_dispatch_summary import answer


class Receipts(Fixed):
    chain = "a" * 32

    def summary(self, packet):
        self.calls.append("summary")
        return answer(packet["evidence"], "wait_material")


@pytest.fixture
def setup(env, monkeypatch):
    fixed = Receipts(False, None)
    monkeypatch.setattr(worker, "team_provider", lambda *args, **kwargs: fixed)
    project = env.f.create("合成课题：哪些分组有足够覆盖？", env.d["dataset_id"])
    root = env.ws.root
    chain(env, project)
    fixed.chain = worker.chain_budget.project_status(root, project)["chain"]["chain_id"]
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    client = clients(env, fixed)
    path = f"/research-lab/projects/{project}/team-review"
    body = dict(review_version=client.get(path).json()["review_version"], allow_role_projection=True)
    return root, project, fixed, client, path + "/jobs", body


def test_explicit_queue_lifespan_and_read_only_poll(setup):
    root, project, fixed, client, path, body = setup
    assert client.get(path).json() == [] and not (root / "team-jobs.sqlite").exists()
    assert client.post(path, json=dict(body, allow_role_projection=False)).status_code == 422
    assert client.post(path, json=dict(body, review_version="0"*64)).status_code == 409
    response = client.post(path, json=body)
    assert response.status_code == 202
    job = response.json()
    assert job["chain_id"] == fixed.chain and job["round_number"] == 1
    assert client.post(path, json=body).json() == job
    assert client.get(path).json() == [job] and not fixed.calls

    async def restart():
        async with worker.lifespan(None):
            for _ in range(200):
                if worker.jobs(root, project)[0].state == "completed":
                    break
                await asyncio.sleep(0.025)
    asyncio.run(restart())
    final, = client.get(path).json()
    assert final["state"] == "completed" and final["stage"] == "plan"
    assert final["decision"]["action"] == "wait_material" and final["plan"] is None
    assert client.post(path, json=body).json() == final
    assert not worker.consume_one(root)


def test_stalled_result_review_does_not_block_ordinary_team_job(setup, monkeypatch):
    from app.api import research_result_transport
    root, project, fixed, client, path, body = setup
    claimed, finish = Event(), Event()

    def stalled(workspace):
        assert workspace == root
        claimed.set()
        finish.wait(4)
        return False

    monkeypatch.setattr(research_result_transport, "consume_one", stalled)

    async def run():
        async with worker.lifespan(None):
            try:
                assert await asyncio.to_thread(claimed.wait, 2)
                response = await asyncio.to_thread(client.post, path, json=body)
                assert response.status_code == 202
                for _ in range(100):
                    if worker.jobs(root, project)[0].state == "completed":
                        break
                    await asyncio.sleep(0.025)
                response = await asyncio.to_thread(client.get, path)
                job, = response.json()
                assert job["state"] == "completed" and not finish.is_set()
                assert set(fixed.calls) == {"lead", "data", "method", "summary"}
            finally:
                finish.set()

    asyncio.run(run())
    assert sorted(fixed.calls) == ["data", "lead", "method", "summary"]


@pytest.mark.parametrize("stage", ["begin", "summary", "plan"])
def test_unknown_claim_never_reissued(setup, stage):
    root, project, fixed, client, path, body = setup
    job = client.post(path, json=body).json()
    worker._mark(root, job, "running", stage)
    token = worker._marker(root, job)
    token.parent.mkdir()
    token.touch()
    other = token.with_name("other-writer")
    other.touch()
    assert worker.consume_one(root)
    assert client.get(path).json()[0]["state"] == "needs_reconciliation"
    assert not worker.consume_one(root) and not fixed.calls
    assert not token.exists() and other.is_file()


def test_recover_committed_lead_without_resending_it(setup):
    from app.api.research_metadata_jobs import compile_jobs
    root, project, fixed, client, path, body = setup
    job = client.post(path, json=body).json()
    worker._mark(root, job, "running", "begin")
    question, materials, version, journal = worker.review.context(root, project)
    first = fixed.lead(worker.review.lead_request(question, materials, version))
    with closing(sqlite3.connect(journal)) as db, db:
        team_dispatch.start(db, version, question=question, materials=materials,
                            first_reply=compile_jobs(question, first))
    assert worker.consume_one(root)
    assert client.get(path).json()[0]["state"] == "completed"
    assert sorted(fixed.calls) == ["data", "lead", "method", "summary"]


def test_changed_chain_cannot_take_release(setup):
    root, project, fixed, client, path, body = setup
    original = client.post(path, json=body).json()
    fixed.chain = "b" * 32
    assert worker.consume_one(root)
    assert client.post(path, json=body).json()["chain_id"] == original["chain_id"]
    assert client.get(path).json()[0]["state"] == "blocked" and not fixed.calls


def test_partial_failure_preserves_success_in_disposition(setup):
    root, project, fixed, client, path, body = setup
    fixed.fail = "method"
    client.post(path, json=body).raise_for_status()
    assert worker.consume_one(root)
    job, = client.get(path).json()
    assert job["state"] == "completed" and fixed.calls.count("summary") == 1
    branches = job["decision"]["branches"]
    assert branches["data"]["state"] == "returned" and branches["method"]["outcome"] == "unresolved"


def test_waiting_oldest_job_does_not_starve_next_project(setup, env, monkeypatch):
    root, project, fixed, client, path, body = setup
    old = client.post(path, json=body).json()
    worker._mark(root, old, "running", "begin")
    assert worker.consume_one(root)
    waiting, = client.get(path).json()
    assert waiting["state"] == "needs_reconciliation" and not fixed.calls
    second = env.f.create("第二个合成分组课题", env.d["dataset_id"])
    chain(env, second)
    other = Receipts(False, None)
    other.chain = worker.chain_budget.project_status(root, second)["chain"]["chain_id"]
    monkeypatch.setattr(worker, "team_provider", lambda root, project_id, **kw: other if project_id == second else fixed)
    other_client = clients(env, other)
    new_path = path.replace(project, second)
    version = worker.review.context(root, second)[2]
    other_client.post(new_path, json=dict(body, review_version=version)).raise_for_status()
    assert worker.consume_one(root)
    assert other_client.get(new_path).json()[0]["state"] == "completed"
    assert not worker.consume_one(root) and client.get(path).json() == [waiting] and not fixed.calls


def test_process_death_releases_consumer_lock_not_send_claim(setup):
    root, project, fixed, client, path, body = setup
    job = client.post(path, json=body).json()
    child = """
import getpass, os, sys
from types import SimpleNamespace
from app.api import research_team_worker as worker
getpass.getuser = lambda: 'fixture-owner'
worker.team_provider = lambda *a, **kw: SimpleNamespace(chain=sys.argv[2])
worker.review.begin = lambda *a, **kw: os._exit(37)
worker.consume_one(sys.argv[1])
"""
    proc = subprocess.run([sys.executable, "-B", "-c", child, str(root), fixed.chain],
                          cwd=Path(__file__).resolve().parents[1], timeout=30)
    assert proc.returncode == 37 and worker._marker(root, job).is_file()
    assert client.get(path).json()[0]["state"] == "running"
    assert worker.consume_one(root)
    assert client.get(path).json()[0]["state"] == "needs_reconciliation"
    assert not worker._marker(root, job).parent.exists() and not fixed.calls


def _fixed_wire(calls, consult=False):
    from app.research_lab import team_description_plan as bridge

    def fixed_wire(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        if slot == "lead":
            raw = dict(delivery_ref="_question", assignments=[
                dict(role=r, checks=["source_scope" if r == "data" else "method_fit"],
                     refs=[bridge.SOURCE], depends_on=["data"] if r == "method" else []) for r in bridge.ROLES])
        elif slot == "data":
            raw = dict(observed="Registered scope.", refs=[bridge.SOURCE], limits=[])
        elif consult and slot == "method":
            raw = dict(ask_data=dict(question="Which source is registered?", decision_use="Confirm the scope.",
                                     refs=[bridge.SOURCE]))
        elif slot == "consult_data":
            raw = dict(status="supported", finding="Registered scope.", refs=[bridge.SOURCE])
        elif slot in ("method", "consult_method"):
            raw = dict(disposition="design", reason="Registered description.", decision_use="Report coverage.",
                       method_id=bridge.DESCRIPTION, pilot=dict(uncertainty="Coverage", unit="Stock-day", stop="Missing"),
                       delivery_change=dict(type="unchanged", affects=[], proposal="Keep.", reason="Fits."))
        else:
            assert slot == "summary"
            raw = answer(json.loads(messages[1]["content"])["evidence"], "prepare_plan")
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    return fixed_wire


@pytest.mark.parametrize(("call_limit", "internal", "interrupt"), [
    (8, False, None), (6, False, None), (10, True, None), (7, True, None),
    (10, True, "internal_check"), (10, True, "internal_review"), (10, True, "unknown"),
])
def test_intraday_worker_carries_recipe_from_tool_wire_to_pending_preview(env, tmp_path, monkeypatch, call_limit,
                                                                         internal, interrupt):
    from datetime import datetime, timezone, timedelta

    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.api import research_role_transport as transport
    from app.research_lab import intraday_catalogue as catalogue, intraday_selection
    from test_team_dispatch import sample_reply

    root = env.ws.root
    project = env.f.create("Review the feasibility of comparing two aligned minute series.", env.d["dataset_id"])
    monkeypatch.setattr(catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    path = tmp_path / "cn_index_1m/full"
    path.mkdir(parents=True)
    start = int(datetime(2026, 1, 5, 9, 31, tzinfo=timezone(timedelta(hours=8))).timestamp() * 1000)
    anchor, peer = "000300.XSHG", "399986.XSHE"
    pq.write_table(pa.table(dict(symbol=[anchor, anchor, peer, peer],
        ts=[start, start + 60_000] * 2, close=[9876., 9878., 5., 6.])), path / "2026-01.parquet")
    selected = [("index_minutes", "2026-01")]
    if internal:
        registry = tmp_path / "cn_sw_index/index_info/full"
        registry.mkdir(parents=True)
        pq.write_table(pa.table(dict(index_code=["801001.SI"], index_name=["Example"], index_type=["L1"])),
                       registry / "all.parquet")
        history = tmp_path / "cn_sw_index/index_member_history/full"
        history.mkdir(parents=True)
        pq.write_table(pa.table(dict(symbol=["PRIVATE"], l1_code=["801001.SI"], in_date=["20260105"],
            out_date=pa.array([None], type=pa.string()))), history / "all.parquet")
        selected.extend([("industry_directory", "all"), ("industry_history", "all")])
    intraday_selection.select(root, project, selected)
    chain(env, project, model_calls=call_limit, tokens=4_100_000, cost_micros=26_000_000)
    calls = []
    choices = []

    def tool(intent):
        return dict(tool_request=intent)

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        assert all("9876.0" not in m["content"] and str(tmp_path) not in m["content"] for m in messages)
        if slot == "lead":
            raw = dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["source_scope"], refs=["intraday_catalogue"], depends_on=[]),
                dict(role="method", checks=["method_fit"], refs=["intraday_catalogue"], depends_on=["data"])])
        elif slot == "data":
            raw = tool(dict(op="minute_window", table="index_minutes", day="2026-01-05",
                            start="09:31", end="09:33", symbols=[anchor, peer]))
        elif slot == "tool_data":
            assert json.loads(messages[-1]["content"])["local_tool_receipt"]["count"] == 4
            raw = sample_reply("data", "intraday_catalogue")
            if internal:
                raw["limits"] = [dict(kind="missing", text="Industry identity is unknown.",
                                      refs=["intraday_catalogue"], recheck="Resolve the industry identity.")]
        elif slot == "method":
            raw = sample_reply("method", "intraday_catalogue") if internal else tool(dict(op="discover"))
        elif slot == "tool_method":
            receipt = json.loads(messages[-1]["content"])["local_tool_receipt"]
            if receipt["status"] == "recipe_prechecked":
                choices.append(receipt["preview_hash"])
                raw = sample_reply("method", "intraday_catalogue")
            else:
                source, = receipt["available_price_receipts"]
                raw = tool(dict(op="preview_recipe", recipe=dict(operations=[
                    dict(op="paired_returns", result_refs=[source["result_ref"]], anchor=anchor,
                         peers=[peer], minimum_coverage=.9)])))
        elif slot == "internal_check":
            assert internal
            payload = json.loads(messages[1]["content"])
            bound, = payload["bound_source_evidence"]
            assert bound["receipt"]["count"] == 4
            assert bound["scope"] == dict(op="minute_window", table="index_minutes", day="2026-01-05",
                                          start="09:31", end="09:33", symbols=[anchor, peer])
            if "prior_check_result" in payload:
                candidate, = payload["prior_check_result"]["matches"]
                raw = dict(op="members", day="2026-01-05", industry=candidate["code"])
            else:
                assert payload["purpose"] == "Resolve the industry identity."
                assert "query" not in payload and "industry_directory" in json.dumps(payload["directory"])
                assert "without an intent wrapper" in messages[0]["content"]
                raw = dict(op="lookup_industry_index", query="Example")
        elif slot == "internal_review":
            payload = json.loads(messages[1]["content"])
            if payload["result"]["status"] == "matched":
                assert payload["remaining_operations"] == ["members"]
                raw = dict(evidence_ref=payload["evidence_ref"], next_step="continue_internal", next_operation="members",
                           reason="The source identity was resolved, not the number of effective constituents.",
                           unresolved="Verify effective membership.")
            else:
                assert payload["result"]["count"] == 1 and payload["remaining_operations"] == []
                assert "PRIVATE" not in json.dumps(payload)
                raw = dict(evidence_ref=payload["evidence_ref"], next_step="wait_material",
                           reason="Membership count is known, not quote coverage.",
                           unresolved="Require a supported quote mapping.")
        else:
            assert slot == "summary"
            evidence = json.loads(messages[1]["content"])["evidence"]
            if internal:
                raw = answer(evidence, "check_internal")
                raw["internal_check"] = dict(operation="lookup_industry_index", limit_index=0)
            elif call_limit == 6:
                raw = answer(evidence, "stop_round")
            else:
                raw = answer(evidence, "prepare_plan")
                raw["intraday_recipe_ref"], = choices
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    version = worker.review.context(root, project)[2]
    worker.enqueue(root, project, version, lambda **kw: worker.team_provider(root, project, **kw))
    followups = []

    def fixed_check(packet):
        followups.append(packet["binding"])
        return {"op": "lookup_industry_index", "query": "Example"}

    if interrupt:
        method = "internal_check" if interrupt == "unknown" else interrupt
        original = getattr(transport._Provider, method)

        def interrupted(provider, packet, **kwargs):
            if interrupt != "unknown":
                original(provider, packet, **kwargs)
            raise SystemExit("interrupt before journal intake")

        with monkeypatch.context() as crash:
            crash.setattr(transport._Provider, method, interrupted)
            with pytest.raises(SystemExit, match="before journal intake"):
                worker.consume_one(root, allow_internal_transport=True)
        parked, = worker.jobs(root, project)
        assert parked.state == "running" and parked.stage == "plan"
        assert calls.count(method) == int(interrupt != "unknown")

    assert worker.consume_one(root, allow_internal_transport=internal)
    job, = worker.jobs(root, project)
    expected = ["lead", "data", "tool_data", "method", "tool_method", "tool_method", "summary"]
    if interrupt == "unknown":
        assert job.state == "needs_reconciliation" and job.plan is None
        assert calls == ["lead", "data", "tool_data", "method", "summary"]
        assert not worker.consume_one(root, allow_internal_transport=True)
        return
    if internal:
        from app.api import research_internal_check
        first, second = job.decision["checks"]
        assert job.plan is None and first["result"]["status"] == "matched"
        assert first["targeted"]["review"]["next_step"] == "continue_internal"
        assert first["targeted"]["review"]["authorized_to_execute"] is False
        if call_limit == 7:
            assert job.state == "blocked" and second["state"] == "awaiting_resources"
        else:
            assert job.state == "completed", (job.reason, calls)
            assert second["result"]["count"] == 1 and job.decision["action"] == "wait_material"
        assert research_internal_check.run(root, project, version, job.chain_id, job.decision, fixed_check)[
            "result"] == first["result"]
        changed = job.decision | {"internal_check": job.decision["internal_check"] | {"operation": "members"}}
        with pytest.raises(ValueError, match="unbound internal-check"):
            research_internal_check.run(root, project, version, job.chain_id, changed, fixed_check)
        assert followups == []
        expected = ["lead", "data", "tool_data", "method", "summary", "internal_check", "internal_review",
                    "internal_check", "internal_review"]
    elif call_limit == 8:
        assert job.state == "completed", (job.reason, calls)
        assert job.plan["preview"]["preview_hash"] in choices
        assert job.plan["preview"]["execution_authorized"] is False
    else:
        assert job.plan is None and job.state == "completed" and job.decision["action"] == "round_stopped"
        assert not choices
        panel = worker.review.panel(root, project, None)
        assert panel["state"] == "summarized"
        assert {task["role"]: task["status"] for task in panel["tasks"]} == {"data": "returned", "method": "failed"}
        assert "保留" in next(task["reason"] for task in panel["tasks"] if task["role"] == "method")
        expected = expected[:5] + ["summary"]
    assert not worker.consume_one(root)
    assert calls == expected[:call_limit]
    usage = worker.chain_budget.project_status(root, project)["chain"]["usage"]
    assert usage["compute_attempts"] == 0 and usage["model_calls"] == len(calls)


def test_trade_candidate_wire_caps_results_and_preserves_unverified_semantics(env, tmp_path, monkeypatch):
    from datetime import date

    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.api import research_role_transport as transport
    from app.research_lab import intraday_catalogue as catalogue, intraday_registration

    root = env.ws.root
    monkeypatch.setattr(catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    folder = tmp_path / "cn_tick/full"
    folder.mkdir(parents=True)
    day = date(2026, 1, 5)
    codes = [str(610001 + i) for i in range(11)]
    pq.write_table(pa.table(dict(trade_date=[day]*len(codes), code=codes, t=["09:30:10"]*len(codes),
        seq=[1]*len(codes), price=[12345.67]*len(codes), volume=[1]*len(codes), bs=[0]*len(codes))),
        folder / "2026-01.parquet")
    source = intraday_registration.create_review(env.f, "Review availability, not effects.", [("trades", "2026-01")],
                                                    confirmed_dates=[day])
    project = source["project"]
    chain(env, project, model_calls=6, tokens=3_250_000, cost_micros=26_000_000)
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        assert all("12345.67" not in m["content"] and codes[-1] not in m["content"]
                   and str(tmp_path) not in m["content"] for m in messages)
        if slot == "lead":
            data = json.loads(json.loads(messages[1]["content"])["materials"]["dataset"])
            assert data["registered_calendar"] == [str(day)]
            raw = dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["coverage_limits"], refs=["intraday_catalogue", "dataset"], depends_on=[])])
        elif slot == "data":
            raw = dict(tool_request=dict(op="trade_candidates", day=str(day), start="09:30", end="09:31"))
        elif slot == "tool_data":
            result = json.loads(messages[-1]["content"])["local_tool_receipt"]
            if result["operation"] == "trade_candidates":
                assert result["observed_code_count"] == 11 and len(result["candidates"]) == 8
                assert result["coverage"] is None and "not_a_research_sample" in result["selection"]
                raw = dict(tool_request=dict(op="trade_window", day=str(day), start="09:30", end="09:31",
                                             codes=[result["candidates"][0]]))
            else:
                assert result["count"] == 1 and result["coverage"] is None
                raw = dict(observed="Counts only; source direction semantics unverified.",
                           refs=["intraday_catalogue"],
                           limits=[dict(kind="quality", text="Direction convention is not verified.",
                                        refs=["intraday_catalogue"], recheck="Verify the source direction convention.")])
        else:
            assert slot == "summary"
            evidence = json.loads(messages[1]["content"])["evidence"]
            only, = evidence["items"]
            assert [result["operation"] for result in only["local_read_evidence"]] == [
                "trade_candidates", "trade_window"]
            raw = answer(evidence, "wait_material")
        return dict(content=json.dumps(raw), finish_reason="stop",
                    usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    version = worker.review.context(root, project)[2]
    worker.enqueue(root, project, version, lambda **kw: worker.team_provider(root, project, **kw))
    assert worker.consume_one(root)
    job, = worker.jobs(root, project)
    assert job.state == "completed", (job.reason, calls)
    assert job.plan is None and job.decision["action"] == "wait_material"
    assert calls == ["lead", "data", "tool_data", "tool_data", "summary"]
    assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
    assert not worker.consume_one(root)


@pytest.mark.parametrize("mode", ["direct", "targeted", "budget", "source_changed",
                                 "interrupt_method", "interrupt_lead", "reuse", "wrong_ref", "reuse_budget", "no_need",
                                 "reuse_inspect", "stop_with_need", "method_gap", "method_gap_continue", "method_gap_repair"])
def test_ordered_windows_method_preview_is_handed_off_by_the_worker(env, tmp_path, monkeypatch, mode):
    from datetime import date, datetime, time, timedelta, timezone
    import getpass

    import pyarrow as pa
    import pyarrow.parquet as pq

    from app.api import research_role_transport as transport
    from app.research_lab import intraday_catalogue, intraday_registration
    from test_team_dispatch import sample_reply

    targeted = mode != "direct"
    gap = mode.startswith("method_gap")
    reuse = gap or mode in ("reuse", "wrong_ref", "reuse_budget", "no_need", "reuse_inspect")
    root = env.ws.root
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    folder = tmp_path / "cn_index_1m/full"
    folder.mkdir(parents=True)
    day = date(2026, 1, 5)
    t0 = int(datetime.combine(day, time(9, 30), timezone(timedelta(hours=8))).timestamp() * 1000)
    anchor, peer = "000301.XSHG", "000302.XSHG"
    frame = pa.table(dict(symbol=[anchor]*4 + [peer]*4, ts=[t0 + i*60000 for i in range(4)]*2,
                         close=[98765.43, 10., 11., 12., 9., 10., 9., 9.]))
    part = folder / "2026-01.parquet"
    pq.write_table(frame, part)
    project = intraday_registration.create_review(env.f, "Compare two ordered synthetic windows.",
        [("index_minutes", "2026-01")], confirmed_dates=[day])["project"]
    if gap:
        worker.chain_budget.ResearchChain(env.ws).create(project, worker.chain_budget.TEAM_OBSERVATION_LIMITS,
            confirmed_by=getpass.getuser(), mode="live", ttl_seconds=600,
            team_authorization=worker.seal([project, "fixed current authorization"]))
    else:
        chain(env, project, model_calls={"budget": 7, "reuse_budget": 6}.get(mode, 8),
              tokens=3_250_000, cost_micros=26_000_000)
    calls, refs, candidates = [], [], []

    def read_window(start, end):
        return dict(tool_request=dict(op="minute_window", table="index_minutes", day=str(day),
                                      start=start, end=end, symbols=[anchor, peer]))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        assert all("98765.43" not in m["content"] and str(tmp_path) not in m["content"] for m in messages)
        if slot == "lead":
            raw = dict(delivery_ref="_question", assignments=[
                dict(role="data", checks=["coverage_limits"], refs=["intraday_catalogue"], depends_on=[]),
                dict(role="method", checks=["window_definition"], refs=["intraday_catalogue"],
                     depends_on=[] if targeted else ["data"])])
        elif slot == "data":
            raw = read_window("09:30", "09:31" if targeted and not reuse else "09:32")
        elif slot == "tool_data":
            result = json.loads(messages[-1]["content"])["local_tool_receipt"]
            if mode == "reuse_inspect" and not refs:
                refs.append(result["result_ref"])
                raw = dict(tool_request=dict(op="inspect", result_ref=refs[0]))
                return dict(content=json.dumps(raw), finish_reason="stop",
                            usage=dict(prompt_tokens=10, completion_tokens=20))
            refs.append(result["result_ref"])
            raw = (read_window("09:32", "09:34") if len(refs) == 1 and not targeted else
                   dict(observed="The requested scope has recorded closes.", refs=["intraday_catalogue"], limits=[]))
        elif slot == "method":
            if targeted:
                raw = sample_reply("method", "intraday_catalogue")
                if mode != "no_need":
                    raw["evidence_need"] = {"operation": "minute_window", "purpose": "Need distinct endpoints."}
            else:
                assert "not review-only recipe previews" in messages[0]["content"]
                raw = dict(tool_request=dict(op="discover", table="index_minutes", partition="2026-01"))
        elif slot == "tool_method":
            result = json.loads(messages[-1]["content"])["local_tool_receipt"]
            if result["status"] == "recipe_prechecked":
                candidates.append(result["preview_hash"])
                raw = sample_reply("method", "intraday_catalogue")
            else:
                assert {r["result_ref"] for r in result["available_price_receipts"]} == set(refs)
                advertised, = result["preview_capabilities"]
                assert advertised["kind"] == "admission_preview_only" and advertised["execution_authorized"] is False
                assert "ordered_paired_returns" in advertised["primary"]
                assert sorted(r["checked_scope"]["start"] for r in result["available_price_receipts"]) == [
                    "09:30", "09:32"]
                raw = dict(tool_request=dict(op="preview_recipe", recipe=dict(operations=[
                    dict(op="ordered_paired_returns", earlier_refs=refs[:1], later_refs=refs[1:],
                         anchor=anchor, peers=[peer], minimum_coverage=.9)])))
        elif slot == "summary":
            evidence = json.loads(messages[1]["content"])["evidence"]
            schema = json.loads(messages[0]["content"].rsplit("\nJSON Schema: ", 1)[1])
            if mode == "no_need":
                assert "method_reuse_windows" not in evidence
                assert "check_internal" not in schema["properties"]["next_step"]["enum"]
                raw = answer(evidence, "stop_round")
            elif mode == "stop_with_need":
                method = next(item for item in evidence["items"] if item["role"] == "method")
                assert method["reply"]["evidence_need"]["operation"] == "minute_window"
                assert "check_internal" in schema["properties"]["next_step"]["enum"]
                raw = answer(evidence, "stop_round") | {
                    "reason": "The missing comparable endpoints are material, but this round stops without a preview."}
            elif targeted:
                raw = answer(evidence, "check_internal") | {"internal_check": {
                    "operation": "minute_window", "source_role": "method"}}
                if reuse:
                    offered = evidence["method_reuse_windows"]
                    assert offered == {refs[0]: read_window("09:30", "09:32")["tool_request"]}
                    reuse_options = schema["$defs"]["InternalCheck"]["properties"]["reuse_result_ref"]
                    assert reuse_options["anyOf"][0]["enum"] == sorted(set(refs))
                    raw["internal_check"]["reuse_result_ref"] = "wrong" if mode == "wrong_ref" else refs[0]
            else:
                raw = answer(evidence, "prepare_plan") | {"intraday_recipe_ref": candidates[0]}
        elif slot == "internal_check":
            body = json.loads(messages[1]["content"])
            assert not reuse or (gap and body["followup"]["different_approach"] == "Check another bounded window.")
            assert body["minimum_endpoints"] == 2
            raw = (read_window("09:34", "09:36") if mode == "method_gap_repair" else
                   read_window("09:32", "09:34"))["tool_request"]
        elif slot in ("internal_review", "internal_review_repair"):
            assert mode == "method_gap_repair"
            body = json.loads(messages[1]["content"])
            assert body["result"]["status"] == "empty"
            if slot == "internal_review_repair":
                assert "result_ref" not in body["result"]
            raw = dict(evidence_ref=body["result"]["result_ref"] if slot == "internal_review" else body["evidence_ref"],
                       next_step="stop_round", reason="The check returned no endpoints.",
                       unresolved="No comparable endpoints in the checked window.")
        elif slot == "internal_recipe":
            packet = json.loads(messages[1]["content"])
            new = packet["evidence"][-1]["receipt"]["result_ref"]
            assert packet["evidence"][0]["receipt"]["result_ref"] == refs[0]
            if reuse and (not gap or calls.count(slot) == 1):
                assert len(packet["evidence"]) == 1 and new == refs[0]
            refs.append(new)
            raw = dict(recipe=dict(operations=[dict(op="paired_returns", result_refs=[new],
                anchor=anchor, peers=[peer], minimum_coverage=.9)]), reason="Use the newly observed distinct endpoints.")
            if gap and calls.count(slot) == 1:
                raw = dict(recipe=None, reason="Missing endpoint availability by instrument.")
        else:
            assert slot == "internal_recipe_review"
            candidate = json.loads(messages[1]["content"])["candidate"]["preview"]
            if gap and candidate is None and mode == "method_gap":
                assert candidate is None
                raw = dict(next_step="wait_material", reason="No scoped read can establish the instrument meaning.",
                           reopen_condition="Obtain the instrument data dictionary.", followup=None)
            elif gap and candidate is None:
                raw = dict(next_step="continue_internal", reason="Reuse did not answer the endpoint question.",
                    reopen_condition=None, followup=dict(unresolved="Distinct endpoints.",
                    different_approach="Check another bounded window.", decision_use="A complete window admits review."))
            else:
                candidates.append(candidate["preview_hash"])
                raw = dict(recipe_ref=candidates[0], reason="This describes the checked window, not the full day.")
            if mode == "source_changed":
                pq.write_table(frame.slice(1), part)
        return dict(content=json.dumps(raw), finish_reason="stop",
                    usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    version = worker.review.context(root, project)[2]
    worker.enqueue(root, project, version, lambda **kw: worker.team_provider(root, project, **kw))
    if mode.startswith("interrupt_"):
        target = "internal_recipe" if mode == "interrupt_method" else "internal_recipe_review"
        original = transport._Provider.internal_recipe

        def interrupted(provider, slot, packet, ticket, **kwargs):
            response = original(provider, slot, packet, ticket, **kwargs)
            if slot == target:
                raise SystemExit("after durable paid receipt")
            return response

        with monkeypatch.context() as crash:
            crash.setattr(transport._Provider, "internal_recipe", interrupted)
            with pytest.raises(SystemExit, match="after durable paid receipt"):
                worker.consume_one(root, allow_internal_transport=True)
        parked, = worker.jobs(root, project)
        assert parked.state == "running" and calls.count(target) == 1
    assert worker.consume_one(root, allow_internal_transport=targeted)
    job, = worker.jobs(root, project)
    if mode == "method_gap":
        assert calls[-2:] == ["internal_recipe", "internal_recipe_review"]
        assert job.state == "completed" and job.plan is None and job.decision["action"] == "wait_material"
        assert job.decision["method_review"]["selection"]["reopen_condition"] == "Obtain the instrument data dictionary."
        assert not worker.consume_one(root, allow_internal_transport=True)
        return
    if mode == "method_gap_continue":
        assert calls[-5:] == ["internal_recipe", "internal_recipe_review", "internal_check", "internal_recipe",
                             "internal_recipe_review"]
        assert job.state == "completed" and job.plan["preview"]["execution_authorized"] is False
        assert job.decision["checks"][0]["method_review"]["state"] == "continue_internal"
        assert job.decision["method_review"]["state"] == "plan_review_needed"
        assert not worker.consume_one(root, allow_internal_transport=True)
        return
    if mode == "method_gap_repair":
        assert calls[-3:] == ["internal_check", "internal_review", "internal_review_repair"]
        assert job.state == "completed" and job.plan is None and job.decision["action"] == "round_stopped"
        assert job.decision["checks"][-1]["targeted"]["review"]["next_step"] == "stop_round"
        assert not worker.consume_one(root, allow_internal_transport=True)
        return
    if mode in ("wrong_ref", "reuse_budget", "no_need", "stop_with_need"):
        assert job.plan is None
        if mode in ("no_need", "stop_with_need"):
            assert job.state == "completed" and job.decision["action"] == "round_stopped"
        else:
            assert job.state == "blocked" and job.reason == {
                "wrong_ref": "summary_receipt_rejected", "reuse_budget": "internal_check_awaiting_resources"}[mode]
        assert len(calls) == 5 and calls[-1] == "summary"
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
        assert not worker.consume_one(root)
        return
    if mode in ("budget", "source_changed"):
        assert job.plan is None
        if mode == "budget":
            assert job.reason == "internal_method_awaiting_resources"
            assert len(calls) == 7 and "internal_recipe_review" not in calls
        else:
            assert job.state == "needs_reconciliation" and calls.count("internal_recipe_review") == 1
        assert not worker.consume_one(root, allow_internal_transport=True)
        assert worker.chain_budget.project_status(root, project)["chain"]["usage"]["compute_attempts"] == 0
        return
    assert job.state == "completed", (job.reason, calls)
    assert job.plan["preview"]["preview_hash"] == candidates[0]
    assert job.plan["preview"]["execution_authorized"] is False
    if targeted:
        assert job.plan["preview"]["paired_input"]["inputs"][0]["result_ref"] == refs[1]
        assert job.decision["method_review"]["state"] == "plan_review_needed"
    else:
        windows = job.plan["preview"]["ordered_inputs"]
        assert [windows[k]["inputs"][0]["result_ref"] for k in ("earlier", "later")] == refs
    usage = worker.chain_budget.project_status(root, project)["chain"]["usage"]
    assert usage["model_calls"] == len(calls) == (7 if reuse and mode != "reuse_inspect" else 8)
    assert usage["compute_attempts"] == 0
    assert not worker.consume_one(root)


@pytest.mark.parametrize("stale", [False, True])
def test_committed_summary_wakes_after_readback_failure(e, monkeypatch, stale):
    from app.api import research_role_transport as transport
    from app.research_lab import team_description_plan as bridge

    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    project = e.f.create(bridge.REGISTERED_QUESTION, commit(e)["dataset_id"])
    chain(e, project, model_calls=4)
    calls = []
    monkeypatch.setattr(transport.model_channel, "send_once", _fixed_wire(calls, False))
    root = e.ws.root
    version = worker.review.context(root, project)[2]
    worker.enqueue(root, project, version, lambda **kw: worker.team_provider(root, project, **kw))

    summarize = worker.review.summarize

    def interrupted(*args, **kwargs):
        summarize(*args, **kwargs)
        raise OSError("injected readback failure after commit")

    # Observe the parked state before a subsequent background discovery pass.
    with monkeypatch.context() as inject:
        inject.setattr(worker.review, "summarize", interrupted)
        inject.setattr(worker, "_wake", lambda root: False)
        assert worker.consume_one(root)
    parked, = worker.jobs(root, project)
    assert parked.state == "needs_reconciliation" and parked.stage == "summary"
    assert worker.jobs(root, project) == [parked]
    receipt = worker.review.panel(root, project, None)["summary_receipt"]
    assert receipt

    if stale:
        e.f.answer(project, "Changed scope.", expected_epoch=0, targets=["population"])
        assert worker.jobs(root, project) == [parked]
    else:
        assert worker.consume_one(root)
        job, = worker.jobs(root, project)
        assert job.state == "completed" and job.plan["summary_receipt"] == receipt
    assert not worker.consume_one(root)
    assert calls == ["lead", "data", "method", "summary"]
    with e.ws.connection(readonly=True) as db:
        for table, count in (("flow_v2_plans", int(not stale)), ("flow_v2_approvals", 0), ("flow_v2_starts", 0)):
            assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == count


def test_known_invalid_summary_stops_without_reconciliation(e, monkeypatch):
    from app.api import research_role_transport as transport
    from app.research_lab import team_description_plan as bridge

    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    project = e.f.create(bridge.REGISTERED_QUESTION, commit(e)["dataset_id"])
    chain(e, project, model_calls=4)
    calls = []
    fixture = _fixed_wire(calls, False)
    rejected = dict(next_step="execute", reason="Out of scope", items=[])

    def wire(*args, **kwargs):
        result = fixture(*args, **kwargs)
        if calls[-1] == "summary":
            result["content"] = json.dumps(rejected)
        return result

    monkeypatch.setattr(transport.model_channel, "send_once", wire)
    root = e.ws.root
    version = worker.review.context(root, project)[2]
    worker.enqueue(root, project, version, lambda **kw: worker.team_provider(root, project, **kw))
    assert worker.consume_one(root)
    job, = worker.jobs(root, project)
    assert job.state == "blocked" and job.stage == "summary"
    assert job.reason == "summary_receipt_rejected" and job.plan is None and job.decision is None
    assert not worker.consume_one(root)
    assert calls == ["lead", "data", "method", "summary"]
    panel = worker.review.panel(root, project, None)
    assert panel.get("summary_receipt") is None and {t["status"] for t in panel["tasks"]} == {"returned"}
    with e.ws.connection(readonly=True) as db:
        receipts = [json.loads(row[0]) for row in db.execute("SELECT result FROM model_receipts")]
        assert len(receipts) == 4 and any(json.loads(r.get("content") or "null") == rejected for r in receipts)
        for table in ("flow_v2_plans", "flow_v2_approvals", "flow_v2_starts"):
            assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0


@pytest.mark.parametrize("crash", [None, "lead", "summary", "stale_lead", "stale_summary", "spent_lead",
                                   "late_lead", "late_summary", "late_data", "late_method", "late_consult_data",
                                   "late_consult_method"])
def test_exhausted_calls_do_not_block_bound_local_plan(e, monkeypatch, crash):
    from app.api import research_lab as api, research_role_transport as transport
    from app.research_lab import team_description_plan as bridge
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    project = e.f.create(bridge.REGISTERED_QUESTION, commit(e)["dataset_id"])
    consult = bool(crash and "consult" in crash)
    limit = 6 if consult else 4
    chain(e, project, model_calls=1 if crash == "spent_lead" else limit)
    calls = []
    monkeypatch.setattr(transport.model_channel, "send_once", _fixed_wire(calls, consult))
    client = clients(e, None)
    path = f"/research-lab/projects/{project}/team-review"
    version = client.get(path).json()["review_version"]
    body = dict(review_version=version, allow_role_projection=True)
    client.post(path+"/jobs", json=body).raise_for_status()
    if crash:
        # Die after the transport has committed the real grant/receipt pair,
        # while begin/summarize still holds its uncommitted journal transaction.
        child = """
import os, sys
from pathlib import Path
sys.path.insert(0, 'tests')
from test_research_team_worker import _fixed_wire, ROUTE
from app.api import research_role_transport as t, research_team_worker as w
t.model_channel.configured_route = lambda: ROUTE
t.model_channel.send_once = _fixed_wire([], sys.argv[2].startswith("consult_"))
call = t._Provider._call
def interrupt(self, slot, *args, **kwargs):
    result = call(self, slot, *args, **kwargs)
    if slot == sys.argv[2]:
        os._exit(38)
    return result
t._Provider._call = interrupt
w.consume_one(Path(sys.argv[1]))
"""
        slot = crash.split("_", 1)[-1]
        result = subprocess.run([sys.executable, "-B", "-c", child, str(e.ws.root), slot],
                                cwd=Path(__file__).resolve().parents[1], timeout=45)
        assert result.returncode == 38
        assert client.get(path+"/jobs").json()[0]["state"] == "running"
        if crash.startswith("stale_"):
            e.f.answer(project, "Changed scope.", expected_epoch=0, targets=["population"])
            assert worker.consume_one(e.ws.root)
            assert client.get(path+"/jobs").json()[0]["state"] == "needs_reconciliation"
            assert client.post(path+"/jobs", json=body).status_code == 409
            assert not worker.consume_one(e.ws.root) and not calls
            return
        if crash == "spent_lead":
            assert worker.consume_one(e.ws.root)
            assert client.get(path+"/jobs").json()[0]["state"] == "blocked"
            tasks = client.get(path).json()["tasks"]
            assert tasks and all(t["status"] in ("ready", "waiting") for t in tasks)
            assert not worker.consume_one(e.ws.root) and not calls
            return
        if crash.startswith("late_"):
            with e.ws.connection() as db:
                key, saved = db.execute("SELECT request_key,result FROM model_receipts ORDER BY rowid DESC LIMIT 1").fetchone()
                db.execute("UPDATE model_receipts SET result=? WHERE request_key=?",
                           (json.dumps(dict(json.loads(saved), status="unknown")), key))
            assert worker.consume_one(e.ws.root)
            waiting, = client.get(path+"/jobs").json()
            assert waiting["state"] == "needs_reconciliation"
            assert not worker.consume_one(e.ws.root) and not calls
            assert client.get(path+"/jobs").json() == [waiting]
            with e.ws.connection() as db:
                db.execute("UPDATE model_receipts SET result=? WHERE request_key=?", (saved, key))
            # No POST or page refresh after the matching receipt arrives.
    if crash == "late_consult_method":
        async def background():
            async with worker.lifespan(None):
                for _ in range(200):
                    if worker.jobs(e.ws.root, project)[0].state == "completed":
                        return
                    await asyncio.sleep(0.05)
                pytest.fail("lifespan consumer did not wake the consultation")
        asyncio.run(background())
    else:
        assert worker.consume_one(e.ws.root)
    job, = client.get(path+"/jobs").json()
    assert job["state"] == "completed" and job["decision"]["action"] == "prepare_plan"
    assert job["plan"]["summary_receipt"] == client.get(path).json()["summary_receipt"]
    assert not job["plan"]["approved"] and not job["plan"]["execution_started"]
    # Crash after local commit but before queue completion: reusing the receipt
    # returns the same plan without a fifth grant, plan, approval, or start.
    worker._mark(e.ws.root, job, "running", "plan")
    assert worker.consume_one(e.ws.root)
    assert client.get(path+"/jobs").json() == [job]
    assert calls == {None:["lead", "data", "method", "summary"], "lead":["data", "method", "summary"],
                     "summary":[], "late_lead":["data","method","summary"], "late_summary":[],
                     "late_data":["method","summary"], "late_method":["summary"],
                     "late_consult_data":["consult_method","summary"], "late_consult_method":["summary"]}[crash]
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM model_receipts").fetchone()[0] == limit
        assert db.execute("SELECT count(*) FROM flow_v2_plans").fetchone()[0] == 1
        for table in ("flow_v2_approvals", "flow_v2_starts"):
            assert db.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0
    if crash and crash.startswith("late_"):
        assert not worker.consume_one(e.ws.root)
        with closing(worker._queue(e.ws.root, "ro")) as db:
            assert [r["ticket"] for r in db.execute("SELECT ticket FROM receipt_wakes")] == [key]
