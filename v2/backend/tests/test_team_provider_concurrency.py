"""Exercise provider concurrency with real dispatch and atomic model reservations."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Barrier, Event

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import chain_budget, team_dispatch
from test_team_lead_owner_transport import accept, env, initial_owner, lead_start
from test_team_dispatch import sample_reply


@pytest.fixture
def dispatched(initial_owner):
    s = initial_owner
    first = dict(initial_answer="并行核查两项目录条件", minimum_delivery="口径与覆盖限制", assignments=[
        dict(task_ref=ref, role="data", goal=ref, completion_criteria="引用明确目录依据。",
             refs=["dataset"], depends_on=[]) for ref in ("semantics", "coverage")])
    accept(s, s["packet"], dict(business_decision=first))
    with closing(sqlite3.connect(s["path"])) as db, db:
        state = team_dispatch.status(db, s["version"])
        packets = [team_dispatch.dispatch(db, s["version"], task_id) for task_id in state["task_order"]]
    assert s["calls"] == ["owner_work"]
    return s["workspace"], s["project"], s["version"], s["chain"], packets, s["provider"]


def data_rows(db, table):
    return db.execute(f"""SELECT record.* FROM {table} AS record JOIN model_grants USING(grant_id)
        WHERE json_extract(model_grants.document, '$.purpose')='precompute_team:data'""").fetchall()


def returned():
    return dict(content=json.dumps(sample_reply("data", "dataset")), finish_reason="stop",
                usage=dict(prompt_tokens=10, completion_tokens=20))


def test_distinct_tasks_enter_transport_before_the_first_reply_returns(dispatched, monkeypatch):
    ws, project, version, _, packets, provider = dispatched
    entered, release, second = Event(), Event(), Event()
    sent = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        body = json.loads(messages[1]["content"])
        goal = json.loads(json.loads(body["minimum_delivery"])["assignment"])["goal"]
        assert str(ws.root) not in json.dumps(messages)
        sent.append(goal)
        if goal == "semantics":
            entered.set()
            assert release.wait(10), "test did not release the first fixed reply"
        else:
            second.set()
        return returned()

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(provider.role, "data", packets[0])
        assert entered.wait(5)
        another = pool.submit(provider.role, "data", packets[1])
        try:
            assert second.wait(3), "second distinct task is blocked by provider's first transport"
            assert not first.done()
        finally:
            release.set()
        assert first.result(5) == another.result(5) == sample_reply("data", "dataset")
    assert sorted(sent) == ["coverage", "semantics"]
    with ws.connection(readonly=True) as db:
        rows = data_rows(db, "model_receipts")
    assert len(rows) == 2 and len({r["request_key"] for r in rows}) == 2
    for packet in packets:
        assert provider.known_reply("data", transport.task_ticket(project, version, packet), packet) == sample_reply("data", "dataset")


@pytest.mark.parametrize("shared_provider", [False, True])
def test_same_ticket_reserves_once_even_when_both_grants_are_prepared(dispatched, monkeypatch, shared_provider):
    ws, project, version, _, packets, provider = dispatched
    second_provider = provider if shared_provider else transport.team_provider(
        ws.root, project, confirm_external=True, review_version=version)
    grants_ready = Barrier(2)
    original = transport.ModelAccess.authorize
    sent = []

    def authorize(access, *args, **kwargs):
        grant = original(access, *args, **kwargs)
        grants_ready.wait(timeout=5)
        return grant

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        sent.append(1)
        return returned()

    monkeypatch.setattr(transport.ModelAccess, "authorize", authorize)
    monkeypatch.setattr(transport.model_channel, "send_once", send)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(p.role, "data", packets[0]) for p in (provider, second_provider)]
        values, errors = [], []
        for future in futures:
            try:
                values.append(future.result(8))
            except ValueError as exc:
                errors.append(str(exc))
    assert values == [sample_reply("data", "dataset")] and errors == ["team slot already attempted"]
    assert sent == [1]
    with ws.connection(readonly=True) as db:
        assert len(data_rows(db, "chain_model_links")) == len(data_rows(db, "model_receipts")) == 1
        assert db.execute("SELECT count(*) FROM model_grants WHERE revoked=0").fetchone()[0] == 0


def test_unknown_request_remains_on_its_ticket_while_independent_task_sends(dispatched, monkeypatch):
    ws, project, version, _, packets, provider = dispatched
    entered, release = Event(), Event()
    sent = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        goal = json.loads(json.loads(json.loads(messages[1]["content"])["minimum_delivery"])["assignment"])["goal"]
        sent.append(goal)
        if goal == "semantics":
            entered.set()
            assert release.wait(8)
            raise TimeoutError("Fixed transport outcome is unknown")
        return returned()

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(provider.role, "data", packets[0])
        assert entered.wait(5)
        ticket = transport.task_ticket(project, version, packets[0])
        try:
            assert provider.known_reply("data", ticket, packets[0]) is None
            with pytest.raises(ValueError, match="already attempted"):
                provider.role("data", packets[0])
            assert provider.role("data", packets[1]) == sample_reply("data", "dataset")
        finally:
            release.set()
        with pytest.raises(rounds.RoleReceiptPending, match="original ticket pending"):
            first.result(5)
    assert sorted(sent) == ["coverage", "semantics"]
    assert provider.known_reply("data", ticket, packets[0]) is None
    with pytest.raises(ValueError, match="already attempted"):
        provider.role("data", packets[0])
    with ws.connection(readonly=True) as db:
        row = db.execute("SELECT request_key,result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
        assert row["request_key"] == ticket and json.loads(row["result"])["status"] == "unknown"
        assert len(data_rows(db, "chain_model_links")) == 2


def test_permission_change_before_transport_prevents_send(dispatched, monkeypatch):
    ws, project, version, chain_id, packets, provider = dispatched
    reserved, release = Event(), Event()
    original = transport.ModelAccess.authorize
    sent = []

    def authorize(access, *args, **kwargs):
        grant = original(access, *args, **kwargs)
        reserved.set()
        assert release.wait(8)
        return grant

    monkeypatch.setattr(transport.ModelAccess, "authorize", authorize)
    monkeypatch.setattr(transport.model_channel, "send_once", lambda *args, **kwargs: sent.append(1))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(provider.role, "data", packets[0])
        assert reserved.wait(5)
        try:
            chain_budget.ResearchChain(ws).stop(chain_id, "user_stop", "Fixed permission-change test")
        finally:
            release.set()
        with pytest.raises(ValueError):
            future.result(8)
    assert not sent
    with ws.connection(readonly=True) as db:
        assert data_rows(db, "chain_model_links") == data_rows(db, "model_receipts") == []
        assert db.execute("SELECT count(*) FROM model_grants WHERE revoked=0").fetchone()[0] == 0


def test_commit_between_projection_and_reservation_revalidates_original_task(dispatched, monkeypatch):
    ws, project, version, _, packets, provider = dispatched
    packet = packets[0]
    path = rounds.context(ws.root, project)[3]
    invoke = transport.ModelAccess.invoke
    reservation_rechecks = []

    def commit_before_reserving(access, grant, wire, request_key):
        with closing(sqlite3.connect(path)) as db, db:
            team_dispatch.collect(db, version, packet["task_id"], binding=packet["binding"],
                                  error="Fixed local transition before reservation")
        try:
            return invoke(access, grant, wire, request_key)
        except transport._ReservationProjectionChanged:
            reservation_rechecks.append(request_key)
            raise

    def fail_send(*args, **kwargs):
        pytest.fail("stale role dispatch reached outbound transport")

    monkeypatch.setattr(transport.ModelAccess, "invoke", commit_before_reserving)
    monkeypatch.setattr(transport.model_channel, "send_once", fail_send)
    with pytest.raises(ValueError, match="role not dispatched"):
        provider.role("data", packet)
    assert reservation_rechecks == [transport.task_ticket(project, version, packet)]
    with ws.connection(readonly=True) as db:
        assert data_rows(db, "chain_model_links") == data_rows(db, "model_receipts") == []
        assert db.execute("SELECT count(*) FROM model_grants WHERE revoked=0").fetchone()[0] == 0
