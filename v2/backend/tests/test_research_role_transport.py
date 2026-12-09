import getpass
import json
import sqlite3
import traceback

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab.chain_budget import ResearchChain
from test_project_team_summary_api import FixedSummary
from test_research_lab_dialogue_u2 import env
from test_team_dispatch import sample_reply


def setup_project(env):
    flow = env.f
    source = flow._source(env.d["dataset_id"]).model_copy(update={"external_allowed": False})
    flow.register_dataset(source)
    return flow.create("合成课题：哪些分组有足够覆盖？", source.dataset_id)


def chain(env, project, mode="live", allow_unmetered=False, **changes):
    limits = dict(model_calls=4, tokens=2000000, cost_micros=16000000, compute_attempts=0, rounds=1)
    return ResearchChain(env.ws).create(project, dict(limits, **changes), confirmed_by=getpass.getuser(),
                                        mode=mode, ttl_seconds=600, allow_unmetered_receipt=allow_unmetered)


@pytest.mark.parametrize("mode,limits", [(None, {}), ("simulation", {}), ("live", {"tokens": 1}),
                                         ("live", {"cost_micros": 1}), ("live", {"model_calls": 0})])
def test_probe_fails_closed_without_writes(env, mode, limits):
    project = setup_project(env)
    if mode:
        chain(env, project, mode, **limits)
    before = env.ws.db_path.read_bytes()
    assert transport.team_provider(env.ws.root, project) is None
    assert env.ws.db_path.read_bytes() == before
    missing = env.ws.root / "absent"
    assert transport.team_provider(missing, project) is None and not missing.exists()


@pytest.mark.parametrize("unmetered", [False, True])
def test_projected_round_requires_separate_bound_releases(env, monkeypatch, unmetered):
    project = setup_project(env)
    chain(env, project, allow_unmetered=unmetered)
    root = env.ws.root
    q, materials, v, _ = rounds.context(root, project)
    factory = lambda **kw: transport.team_provider(root, project, **kw)
    fixed = FixedSummary(False, None)
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        calls.append(slot)
        if slot == "lead":
            payload = json.loads(messages[1]["content"])
            assert payload == dict(question=q, materials=materials, review_version=v)
            reply = fixed.lead(dict(payload, schema=True, instruction=messages[0]["content"]))
        elif slot == "summary":
            reply = fixed.summary(json.loads(messages[1]["content"]))
        else:
            reply = sample_reply(slot, ref="dataset")
        return dict(content=json.dumps(reply), finish_reason="stop",
                    usage=None if unmetered else dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    with pytest.raises(ValueError, match="release"):
        rounds.begin(root, project, v, factory())
    assert factory(confirm_external=True, review_version="stale") is None
    release = dict(confirm_external=True, review_version=v)
    start = factory(**release)
    with pytest.raises(ValueError, match="projection"):
        start.lead(dict(question=q, materials=dict(materials, rows=["private"]), review_version=v))
    def checked(p, slot, packet, run):
        ticket = p._slot_ticket(slot, packet)
        with pytest.raises(ValueError, match="ticket"):
            p.known_reply(slot, "wrong", packet)
        assert p.known_reply(slot, ticket, packet) is None
        try:
            reply = run()
        except ValueError:
            pytest.fail('Unexpected transport failure in ' + slot + ':\n' + traceback.format_exc())
        assert p.known_reply(slot, ticket, packet) == reply
        return reply

    class CheckedStart:
        def lead(self, packet):
            return checked(start, "lead", packet, lambda: start.lead(packet))

        def role(self, role, packet):
            return checked(start, role, packet, lambda: start.role(role, packet))

    state = rounds.begin(root, project, v, CheckedStart())
    assert sorted(calls) == ["data", "lead", "method"]
    binding = state["summary_version"]
    with pytest.raises(ValueError, match="release"):
        rounds.summarize(root, project, v, binding, start)
    with pytest.raises(ValueError, match="evidence changed"):
        rounds.summarize(root, project, v, binding, factory(**release, summary_version="stale"))
    summary = factory(**release, summary_version=binding)
    class CheckedSummary:
        def summary(self, packet):
            return checked(summary, "summary", packet, lambda: summary.summary(packet))
    result = rounds.summarize(root, project, v, binding, CheckedSummary())
    assert result["state"] == "summarized" and calls[-1] == "summary" and len(calls) == 4
    assert not env.f._source(env.d["dataset_id"]).external_allowed
    assert factory() is None


def test_rejected_lead_cannot_be_resent_by_fresh_provider(env, monkeypatch):
    project = setup_project(env)
    chain(env, project)
    root = env.ws.root
    v = rounds.context(root, project)[2]
    calls = []

    def reject(*args, before_send, **kwargs):
        before_send()
        calls.append(1)
        return dict(content="{}", finish_reason="length", usage=dict(prompt_tokens=1, completion_tokens=1))

    monkeypatch.setattr(transport.model_channel, "send_once", reject)
    for reason in ("unsuccessful", "already attempted"):
        p = transport.team_provider(root, project, confirm_external=True, review_version=v)
        with pytest.raises(ValueError, match=reason):
            rounds.begin(root, project, v, p)
    assert calls == [1]


def test_observation_authorization_keeps_receipts_and_independent_work(env, monkeypatch):
    from app.research_lab import chain_budget

    project = setup_project(env)
    root = env.ws.root
    version = rounds.context(root, project)[2]
    chain_id = ResearchChain(env.ws).create(
        project, dict(model_calls=None, tokens=None, cost_micros=None, compute_attempts=0, rounds=None),
        confirmed_by=getpass.getuser(), mode="live", ttl_seconds=600,
        team_authorization=transport.seal([project, version, "current user authorization"]),
    )
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    packet = rounds.lead_request(*rounds.context(root, project)[:3])
    slots = []

    def fixed(route, messages, output, *, before_send, build_messages):
        assert output is None
        before_send()
        slots.append(build_messages.__self__.purpose)
        if len(slots) == 1:
            raise TimeoutError
        usage = None if len(slots) == 2 else dict(prompt_tokens=50_000_000, completion_tokens=1)
        return dict(content='{}', finish_reason='stop', usage=usage)

    monkeypatch.setattr(transport.model_channel, 'send_once', fixed)
    monkeypatch.setattr(provider, '_projected', lambda slot, packet, claim=None: packet)
    with pytest.raises(ValueError, match='unsuccessful'):
        provider._call('lead', packet)
    with pytest.raises(ValueError, match='already attempted'):
        provider._call('lead', packet)
    for i in range(10):
        assert provider._call('tool_data', packet, claim=f'new-evidence-{i}') == {}
    state = chain_budget.project_status(root, project)['chain']
    assert len(slots) == 11 and state['effective_state'] == 'active' and state['usage']['unknown']
    with env.ws.connection(readonly=True) as conn:
        assert chain_budget.model_capacity_reason(conn, chain_id, dict(
            project_id=project, mode='live', purpose='precompute_team:data'), 2) is None
        assert chain_budget.model_capacity_reason(conn, chain_id, dict(
            project_id=project, mode='live', purpose='understanding_card_only'), 2) == 'scope_changed'
    with pytest.raises(ValueError, match='compute'):
        chain_budget.before_compute(root, chain_id, project, 1)


def test_changed_project_while_queued_never_crosses_send_boundary(env, monkeypatch):
    project = setup_project(env)
    chain(env, project)
    root = env.ws.root
    version = rounds.context(root, project)[2]
    p = transport.team_provider(root, project, confirm_external=True, review_version=version)
    queued, sent = [], []

    def wait_for_account(*args, before_send, **kwargs):
        env.f.answer(project, "Changed scope", expected_epoch=0, targets=["population"])
        queued.append(1)
        before_send()
        sent.append(1)

    monkeypatch.setattr(transport.model_channel, "send_once", wait_for_account)
    with pytest.raises(ValueError, match="unsuccessful"):
        rounds.begin(root, project, version, p)
    assert queued == [1] and not sent
    assert rounds.context(root, project)[2] != version
    assert transport.team_provider(root, project) is None


# Current-contract successors of the removed ask_data/consult transport cases:
# success and parent uptake -> test_team_peer_api; scoped refs -> test_team_peer_domain;
# exact paid origin/tool scope -> test_team_peer_tool_origin; independent progress ->
# test_team_peer_wait_api; paid/unknown role repair -> test_team_assistance_repair_lifecycle_api.
# The transport negatives below remain executable here, including the legacy bounded budget.
@pytest.mark.parametrize("stop", ["none", "budget", "scope", "interrupted", "unknown", "conflict"])
def test_peer_transport_uses_exact_task_tickets_and_paid_parent_origin(env, monkeypatch, stop):
    from contextlib import closing
    from app.api.research_metadata_jobs import compile_jobs
    from app.research_lab import team_consultation as peer, team_dispatch as dispatch

    project = setup_project(env)
    chain(env, project, model_calls=2 if stop == "budget" else 5)
    root = env.ws.root
    question, materials, version, path = rounds.context(root, project)
    release = dict(confirm_external=True, review_version=version)
    provider = transport.team_provider(root, project, **release)
    ask = dict(role="observer", question="Does the source establish availability?",
               decision_use="Limit the design.", refs=["dataset"], continuation=None)
    reply = dict(status="unknown", finding="Row availability is not established.", refs=["dataset"])
    calls = []

    def send(route, messages, output, *, before_send, build_messages):
        slot = build_messages.__self__.purpose.split(":")[1]
        if slot == "observer" and stop == "scope":
            env.f.answer(project, "New scope", expected_epoch=0, targets=["population"])
        before_send()
        calls.append(slot)
        assert all(set(message) == {"role", "content"} for message in messages)
        if slot == "lead":
            raw = dict(initial_answer="Check the directory.", minimum_delivery="Source and design limits.", assignments=[
                dict(task_ref="design", role="method", goal="Check the source limit.",
                     completion_criteria="Keep evidence and unknowns.", refs=["dataset"], depends_on=[])])
        elif slot == "method":
            raw = {"ask_role": ask} if calls.count("method") == 1 else sample_reply("method", "dataset")
        else:
            assert slot == "observer"
            body = json.loads(messages[1]["content"])
            brief = json.loads(body["minimum_delivery"])
            assert brief["peer_request"] == ask and body["materials"] == dict(materials, _question=question)
            if stop == "unknown":
                raise TimeoutError("Controlled unknown peer transport")
            raw = reply
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    first = provider.lead(rounds.lead_request(question, materials, version))
    compiled = compile_jobs(question, first, review_version=version, allowed_refs=materials)
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.start(db, version, question=question, materials=materials, first_reply=compiled)
        task_id, = state["tasks"]
        parent = dispatch.dispatch(db, version, task_id)
    original = provider.role("method", parent)
    assert original == {"ask_role": ask}
    with closing(sqlite3.connect(path)) as db, db:
        request = peer.submit_task(db, version, parent["binding"], original["ask_role"])
        helper = dispatch.dispatch(db, version, request["task_id"])
    parent_ticket = transport.task_ticket(project, version, parent)
    helper_ticket = transport.task_ticket(project, version, helper)
    assert helper_ticket != parent_ticket
    with pytest.raises(ValueError, match="ticket"):
        provider.known_reply("observer", parent_ticket, helper)
    assert provider.known_reply("observer", helper_ticket, helper) is None

    if stop in ("budget", "scope", "unknown"):
        with pytest.raises(ValueError, match="budget" if stop == "budget" else "unsuccessful"):
            provider.role("observer", helper)
        assert calls.count("observer") == int(stop == "unknown")
        if stop == "unknown":
            assert provider.known_reply("observer", helper_ticket, helper) is None
            with pytest.raises(ValueError, match="already attempted"):
                provider.role("observer", helper)
        elif stop == 'budget':
            with env.ws.connection() as db:
                assert db.execute("SELECT 1 FROM model_receipts WHERE request_key=?", (helper_ticket,)).fetchone() is None
        else:
            with env.ws.connection() as db:
                retained, = db.execute('SELECT result FROM model_receipts WHERE request_key=?', (helper_ticket,)).fetchone()
            assert json.loads(retained)['status'] == 'unknown'
            with pytest.raises(ValueError, match='materials outside team release'):
                provider.known_reply('observer', helper_ticket, helper)
        assert calls.count("method") == 1
        return

    def consume():
        result = provider.role('observer', helper)
        if stop == 'interrupted':
            raise InterruptedError('Controlled consumer interruption after paid helper reply, before collect')
        return result

    if stop == 'interrupted':
        with pytest.raises(InterruptedError):
            consume()
    else:
        assert consume() == reply
    before = list(calls)
    fresh = transport.team_provider(root, project, **release)
    if stop == "conflict":
        with env.ws.connection() as db:
            db.execute("UPDATE model_receipts SET input_document='[]' WHERE request_key=?", (helper_ticket,))
        with pytest.raises(ValueError, match="misbound"):
            fresh.known_reply("observer", helper_ticket, helper)
        assert calls == before
        return
    # An interrupted consumer reads the original paid task ticket; it never resends it.
    assert fresh.known_reply("observer", helper_ticket, helper) == reply
    assert calls == before
    with pytest.raises(ValueError, match="already attempted"):
        fresh.role("observer", helper)
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.collect(db, version, helper["task_id"], binding=helper["binding"], reply=reply)
        following = dispatch.dispatch(db, version, task_id)
        assignment = json.loads(dispatch._sent(dispatch._history(db, version), task_id)["task"]["assignment"])
        assert assignment["peer_replies"][request["request_id"]]["reply"] == reply
    final = fresh.role("method", following)
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.collect(db, version, task_id, binding=following["binding"], reply=final)
    assert state["tasks"][task_id]["state"] == "returned"
    assert calls == ["lead", "method", "observer", "method"]
    with env.ws.connection() as db:
        receipts = list(db.execute("SELECT request_key FROM model_receipts"))
    assert len(receipts) == len({row[0] for row in receipts}) == 4
