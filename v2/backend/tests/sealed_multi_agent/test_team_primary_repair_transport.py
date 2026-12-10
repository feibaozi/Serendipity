"""Paid ordinary role finals return to their exact primary task and actual wire."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import intraday_catalogue, intraday_selection, team_dispatch as dispatch, team_rejection
from app.research_lab import team_primary_repair as primary
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import METHOD, sample_reply


@pytest.fixture
def scenario(env, tmp_path, monkeypatch):
    def create(*, intraday=False, role="data"):
        root = env.ws.root
        project = env.f.create("银行与科技盘中联动：核对登记目录支持的角色终态。", env.d["dataset_id"])
        monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
        if intraday:
            monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
            directory = tmp_path / "cn_sw_index/index_info/full"
            directory.mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["合成银行"], index_type=["L1"])),
                           directory / "all.parquet")
            intraday_selection.select(root, project, [("industry_directory", "all")])
        chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="c" * 64)
        question, materials, version, path = rounds.context(root, project)
        ref = "intraday_catalogue" if intraday else "dataset"
        first = compile_jobs(question, dict(initial_answer="分别核角色资料边界。", minimum_delivery="有据的口径和限制。",
            assignments=[dict(task_ref=key, role=role, goal="核同一登记口径。", completion_criteria="保留出处。",
                refs=[ref], depends_on=[]) for key in ("first", "second")]), review_version=version, allowed_refs=materials)
        task_id, sibling = [item["task_id"] for item in first["assignments"]]
        with closing(sqlite3.connect(path)) as db, db:
            dispatch.start(db, version, question=question, materials=materials, first_reply=first)
            request = dispatch.dispatch(db, version, task_id)
        s = dict(root=root, project=project, chain=chain, version=version, path=path, role=role, task_id=task_id,
                 sibling=sibling, request=request, ref=ref, calls=[], wires=[], partial=False, unknown=False,
                 unmetered=False, tool=False, workspace=env.ws, marker="LOCAL_BAD_PRIMARY_REPLY_STAYS_LOCAL")

        def bad_reply(*, partial=False):
            if role == "method":
                raw = deepcopy(METHOD)
                raw.update(method_id="LOCAL_INVALID_METHOD_ID", reason=s["marker"])
                return raw
            return dict(observed=None, refs=[], limits=[
                dict(kind="missing", text=s["marker"], refs=[ref if partial else "LOCAL_BAD_REF_ONE"], recheck=None),
                dict(kind="quality", text="尚需核对口径。", refs=["LOCAL_BAD_REF_TWO"], recheck=None)])

        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(":")[1]
            s["calls"].append(slot)
            if slot == role:
                s["original_wire"] = deepcopy(messages)
                raw = dict(tool_request=dict(op="lookup_industry_index", query="801780.SI")) if s["tool"] else bad_reply()
            elif slot == "tool_" + role:
                raw = bad_reply()
            else:
                assert slot == "repair_" + role
                visible = json.dumps(messages)
                assert s["marker"] not in visible and "LOCAL_BAD_REF" not in visible and "LOCAL_INVALID_METHOD_ID" not in visible
                s["wires"].append(deepcopy(messages))
                if s["unknown"]:
                    raise OSError("Fixed interruption of the original primary repair ticket")
                raw = bad_reply(partial=True) if s["partial"] else sample_reply(role, ref)
            return dict(content=json.dumps(raw), finish_reason="stop",
                        usage=None if s["unmetered"] else dict(prompt_tokens=10, completion_tokens=20))

        monkeypatch.setattr(transport.model_channel, "send_once", send)
        s["provider"] = transport.team_provider(root, project, confirm_external=True, review_version=version)

        def fail(*, unpaid=False, wrong_raw=False, consumed=False):
            s["tool"] = consumed
            raw = bad_reply() if unpaid else s["provider"].role(role, request)
            producer = None
            if consumed:
                result = tools.accept(root, project, version, task_id, request["binding"], chain, 1, raw, turn=0)
                raw = s["provider"].tool_turn(role, request, 0, result)
                producer = transport.confirm_tool_completion(root, project, version, chain, request, 0, raw)
            with closing(sqlite3.connect(path)) as db, db:
                with pytest.raises(ValueError) as failed:
                    dispatch.collect(db, version, task_id, binding=request["binding"], reply=raw, producer=producer)
                dispatch.collect(db, version, task_id, binding=request["binding"], error="Fixed retained final rejection",
                                 rejected_reply=raw)
            return raw, failed.value

        def prepare(*, unpaid=False, wrong_raw=False, wrong_wire=False):
            raw, exception = fail(unpaid=unpaid)
            if wrong_raw:
                raw = dict(raw, observed="Local text absent from the original paid reply")
            actual_messages = tools.messages(role, request) if intraday and role in ("data", "method") else request["messages"]
            wire_hash = seal(actual_messages)
            if wrong_wire:
                with closing(sqlite3.connect(path)) as db, db:
                    second = dispatch.dispatch(db, version, sibling)
                s["provider"].role(role, second)
                wire_hash = seal(s["original_wire"])
            with closing(sqlite3.connect(path)) as db, db:
                base = primary.base(db, version, task_id, project=project)
                errors = team_rejection.safe_primary_errors(base, raw, exception)
                producer = dict(slot=role, ticket=base["origin_ticket"], wire_hash=wire_hash)
                team_rejection.record(db, version, "primary", base["origin_ticket"],
                                      raw=raw, errors=errors, producer=producer, origin=base)
                packet = team_rejection.prepare(db, version, "primary", base["origin_ticket"], base_request=base, project=project)
            s["base"] = base
            return packet, transport.role_repair_ticket(project, version, packet)

        s.update(prepare=prepare, fail=fail)
        return s
    return create


def test_primary_repair_without_persisted_claim_cannot_send(scenario):
    s = scenario()
    body = dict(project=s["project"], version=s["version"], stage="primary",
                request_binding=transport.task_ticket(s["project"], s["version"], s["request"]),
                evidence=dict(role=s["role"], task_id=s["task_id"]), instruction="Unclaimed", schema={})
    packet = dict(body, binding=seal(body))
    ticket = team_rejection.ticket(s["project"], packet)
    with pytest.raises(ValueError):
        s["provider"].repair_role(s["role"], packet, ticket)
    assert s["calls"] == []


@pytest.mark.parametrize("intraday,role", [(False, "data"), (True, "data"), (True, "method")])
def test_primary_repair_uses_exact_original_paid_wire_and_read_only_known(scenario, intraday, role):
    s = scenario(intraday=intraday, role=role)
    packet, ticket = s["prepare"]()
    assert ticket == team_rejection.ticket(s["project"], packet)
    if intraday:
        assert s["original_wire"] == tools.messages(role, s["request"])
        assert s["original_wire"] != s["request"]["messages"]
    with s["workspace"].connection() as db:
        grants = db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0]
    assert s["provider"].known_role_repair(role, packet, ticket) is None
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants
    raw = s["provider"].repair_role(role, packet, ticket)
    assert s["provider"].known_role_repair(role, packet, ticket) == raw
    assert s["provider"].repair_role(role, packet, ticket) == raw
    assert s["calls"] == [role, "repair_" + role]


@pytest.mark.parametrize("fault", ["unpaid", "wrong_raw", "wrong_wire", "wrong_role", "wrong_ticket", "unreleased", "closed", "stopped"])
def test_primary_repair_refuses_wrong_origin_identity_or_fresh_permission(scenario, monkeypatch, fault):
    s = scenario()
    if fault == 'wrong_wire':
        with pytest.raises(ValueError):
            s['prepare'](wrong_wire=True)
        assert not any(slot.startswith('repair_') for slot in s['calls'])
        return
    packet, ticket = s["prepare"](unpaid=fault == "unpaid", wrong_raw=fault == "wrong_raw", wrong_wire=fault == "wrong_wire")
    role = "observer" if fault == "wrong_role" else s["role"]
    if fault == "wrong_ticket":
        ticket = "f" * 64
    elif fault == "unreleased":
        s["provider"].released = False
    elif fault == "closed":
        monkeypatch.setattr(transport.project_closure, "status", lambda *args: dict(closed=True))
    elif fault == "stopped":
        ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].repair_role(role, packet, ticket)
    assert s["calls"] == before


def test_unknown_primary_repair_keeps_original_ticket(scenario):
    s = scenario()
    packet, ticket = s["prepare"]()
    s["unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].repair_role(s["role"], packet, ticket)
    assert s["provider"].known_role_repair(s["role"], packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original primary repair receipt pending"):
        s["provider"].repair_role(s["role"], packet, ticket)
    assert s["calls"] == [s["role"], "repair_" + s["role"]]


@pytest.mark.parametrize("parent", ["paid", "forged_raw"])
def test_primary_repair_ancestry_requires_paid_parent_after_partial_correction(scenario, parent):
    s = scenario()
    first, first_ticket = s["prepare"]()
    s["partial"] = True
    raw = s["provider"].repair_role(s["role"], first, first_ticket)
    if parent == "forged_raw":
        raw["limits"][0]["text"] = "Local text absent from the paid repair reply"
    producer = dict(slot="repair_" + s["role"], ticket=first_ticket, wire_hash=seal(s["provider"]._messages(first)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        primary.receive(db, s["version"], s["task_id"], packet=first, raw=raw, producer=producer)
        base = primary.base(db, s["version"], s["task_id"], project=s["project"])
        second = team_rejection.prepare(db, s["version"], "primary", s["base"]["origin_ticket"], base_request=base, project=s["project"])
    assert second is not None and second["parent_claim_binding"] == first["binding"]
    ticket = transport.role_repair_ticket(s["project"], s["version"], second)
    s["partial"] = False
    if parent == "forged_raw":
        with pytest.raises(ValueError, match="actual paid original reply"):
            s["provider"].repair_role(s["role"], second, ticket)
    else:
        assert s["provider"].repair_role(s["role"], second, ticket)["limits"][0]["refs"] == [s["ref"]]


def test_accepted_primary_repair_can_be_verified_after_task_success(scenario):
    s = scenario()
    packet, ticket = s["prepare"]()
    raw = s["provider"].repair_role(s["role"], packet, ticket)
    producer = dict(slot="repair_" + s["role"], ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        state = primary.receive(db, s["version"], s["task_id"], packet=packet, raw=raw, producer=producer)
        assert state["tasks"][s["task_id"]]["state"] == "returned"
    s["provider"].released = False
    before = list(s["calls"])
    assert s["provider"].known_role_repair(s["role"], packet, ticket) == raw
    transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                               s["task_id"], s["request"]["binding"], raw, producer)
    with pytest.raises(ValueError):
        transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                                   s["sibling"], s["request"]["binding"], raw, producer)
    assert s["calls"] == before


def test_tool_continuation_is_not_silently_treated_as_ordinary_primary(scenario):
    s = scenario(intraday=True)
    s["fail"](consumed=True)
    with closing(sqlite3.connect(s["path"])) as db:
        with pytest.raises(ValueError, match="retained actual producer"):
            primary.base(db, s["version"], s["task_id"], project=s["project"])
    assert s["calls"] == ["data", "tool_data"]


def test_valid_unmetered_primary_repair_is_accepted_and_verifiable(scenario):
    s = scenario()
    s["unmetered"] = True
    packet, ticket = s["prepare"]()
    raw = s["provider"].repair_role(s["role"], packet, ticket)
    producer = dict(slot="repair_" + s["role"], ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        state = primary.receive(db, s["version"], s["task_id"], packet=packet, raw=raw, producer=producer)
        assert state["tasks"][s["task_id"]]["state"] == "returned"
    transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                               s["task_id"], s["request"]["binding"], raw, producer)
    with pytest.raises(ValueError):
        transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                                   s["task_id"], s["request"]["binding"], dict(raw, observed="Unbound raw"), producer)
    with s["workspace"].connection() as db:
        result, = db.execute("SELECT result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
    assert json.loads(result)["usage"] is None and json.loads(result)["status"] == "returned"
    assert ResearchChain(s["workspace"]).read(s["chain"])["usage"]["compute_attempts"] == 0
