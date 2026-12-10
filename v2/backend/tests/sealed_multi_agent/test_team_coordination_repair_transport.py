"""Bind coordination repairs to their paid lead while separating reads from new sends."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import intraday_catalogue, team_coordination as coordination, team_dispatch as dispatch, team_rejection
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_coordination_transport import scenario


@pytest.fixture
def repair_scenario(scenario, monkeypatch):
    s = scenario
    s.update(repair_unknown=False, partial=False, repair_wires=[], private_bad="LOCAL_BAD_COORDINATION_REPLY_NOT_FOR_FORWARDING")
    original_send = transport.model_channel.send_once

    def decision(*, bad=False, partial=False):
        dependencies = [dict(task_id=s["data"], depends_on=[s["data"] if bad else s["observer"]])]
        if bad or partial:
            dependencies.append(dict(task_id=s["observer"], depends_on=[s["observer"]]))
        return dict(action="revise_dependencies", reason=s["private_bad"] if bad else "保留原任务，按真实状态纠正依赖。",
                    dependencies=dependencies, task_order=[], stopped_task_ids=[])

    def send(route, messages, output, *, before_send, build_messages):
        slot = build_messages.__self__.purpose.split(":")[1]
        if slot != "repair_coordination":
            return original_send(route, messages, output, before_send=before_send, build_messages=build_messages)
        before_send()
        s["calls"].append(slot)
        assert s["private_bad"] not in json.dumps(messages) and "PRIVATE_DIRECTORY_ROW_STAYS_LOCAL" not in json.dumps(messages)
        s["repair_wires"].append(deepcopy(messages))
        if s["repair_unknown"]:
            raise OSError("Fixed interruption of the original coordination repair send")
        return dict(content=json.dumps(decision(partial=s["partial"])), finish_reason="stop",
                    usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    original_prepare = s["prepare"]

    def prepare(*, tool=False, unpaid=False, wrong_raw=False):
        original, original_ticket = original_prepare(tool=tool)
        s["decision"] = decision(bad=True)
        raw = decision(bad=True) if unpaid else s["provider"].coordinate(original, original_ticket)
        with closing(sqlite3.connect(s["path"])) as db, db:
            coordination.receive(db, s["version"], original["case_id"], binding=original["binding"], raw=raw)
            record = coordination.replay(db, s["version"], original["case_id"])
            assert record["status"] == "rejected" and record["raw"] == raw
            base = coordination.repair_base(db, s["version"], original["case_id"])
            with pytest.raises(ValueError) as failed:
                coordination.Decision.model_validate(raw)
            if wrong_raw:
                raw = dict(raw, reason="Local raw never returned by the original coordination model")
            errors = team_rejection.safe_coordination_errors(base, raw, failed.value)
            producer = dict(slot="coordination", ticket=original_ticket, wire_hash=seal(s["provider"]._messages(original)))
            team_rejection.record(db, s["version"], "coordination", original["binding"],
                                  raw=raw, errors=errors, producer=producer)
            packet = team_rejection.prepare(db, s["version"], "coordination", original["binding"],
                                           base_request=base, project=s["project"])
        s.update(original=original, original_ticket=original_ticket)
        return packet, transport.coordination_repair_ticket(s["project"], s["version"], packet)

    s["prepare_repair"] = prepare
    return s


@pytest.mark.parametrize("tool", [False, True])
def test_paid_coordination_repair_has_exact_origin_and_read_only_known(repair_scenario, tool):
    s = repair_scenario
    packet, ticket = s["prepare_repair"](tool=tool)
    assert ticket == team_rejection.ticket(s["project"], packet)
    with s["workspace"].connection() as db:
        grants = db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0]
    with closing(sqlite3.connect(s["path"])) as db:
        before = list(db.iterdump())
    assert s["provider"].known_coordination_repair(packet, ticket) is None
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants
    raw = s["provider"].repair_coordination(packet, ticket)
    assert raw["dependencies"] == [dict(task_id=s["data"], depends_on=[s["observer"]])]
    assert s["provider"].known_coordination_repair(packet, ticket) == raw
    assert s["provider"].repair_coordination(packet, ticket) == raw
    assert s["calls"].count("repair_coordination") == 1
    with closing(sqlite3.connect(s["path"])) as db:
        assert list(db.iterdump()) == before


@pytest.mark.parametrize("fault", ["unpaid", "wrong_raw", "wrong_ticket", "unreleased", "stopped", "closed"])
def test_coordination_repair_refuses_wrong_paid_origin_or_new_send_permission(repair_scenario, monkeypatch, fault):
    s = repair_scenario
    packet, ticket = s["prepare_repair"](unpaid=fault == "unpaid", wrong_raw=fault == "wrong_raw")
    if fault == "wrong_ticket":
        ticket = "f" * 64
    elif fault == "unreleased":
        s["provider"].released = False
    elif fault == "stopped":
        ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    elif fault == "closed":
        monkeypatch.setattr(transport.project_closure, "status", lambda *args: dict(closed=True))
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].repair_coordination(packet, ticket)
    assert s["calls"] == before


def test_unknown_coordination_repair_preserves_original_ticket(repair_scenario):
    s = repair_scenario
    packet, ticket = s["prepare_repair"]()
    s["repair_unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].repair_coordination(packet, ticket)
    assert s["provider"].known_coordination_repair(packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original coordination repair receipt pending"):
        s["provider"].repair_coordination(packet, ticket)
    assert s["calls"].count("repair_coordination") == 1


def test_confirmed_original_can_be_read_after_phase_changes_without_new_send_release(repair_scenario):
    s = repair_scenario
    packet, ticket = s["prepare_repair"]()
    raw = s["provider"].repair_coordination(packet, ticket)
    with closing(sqlite3.connect(s["path"])) as db, db:
        dispatch.dispatch(db, s["version"], s["observer"])
    s["provider"].released = False
    before = list(s["calls"])
    assert s["provider"].known_coordination_repair(packet, ticket) == raw
    assert s["provider"].repair_coordination(packet, ticket) == raw
    assert s["calls"] == before


def test_unissued_frozen_claim_cannot_send_after_related_task_phase_changes(repair_scenario):
    s = repair_scenario
    packet, ticket = s["prepare_repair"]()
    with closing(sqlite3.connect(s["path"])) as db, db:
        dispatch.dispatch(db, s["version"], s["observer"])
    before = list(s["calls"])
    assert s["provider"].known_coordination_repair(packet, ticket) is None
    with pytest.raises(ValueError, match="facts changed before send"):
        s["provider"].repair_coordination(packet, ticket)
    assert s["calls"] == before


@pytest.mark.parametrize("parent", ["paid", "forged_raw"])
def test_next_coordination_repair_verifies_its_actual_paid_parent(repair_scenario, parent):
    s = repair_scenario
    first, first_ticket = s["prepare_repair"]()
    s["partial"] = True
    raw = s["provider"].repair_coordination(first, first_ticket)
    if parent == "forged_raw":
        raw = dict(raw, reason="Local text absent from the actual paid repair")
    producer = dict(slot="repair_coordination", ticket=first_ticket, wire_hash=seal(s["provider"]._messages(first)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        coordination.receive_repair(db, s["version"], first["evidence"]["case_id"], packet=first, raw=raw, producer=producer)
        base = coordination.repair_base(db, s["version"], first["evidence"]["case_id"])
        second = team_rejection.prepare(db, s["version"], "coordination", s["original"]["binding"],
                                       base_request=base, project=s["project"])
    assert second is not None and second["parent_claim_binding"] == first["binding"]
    ticket = transport.coordination_repair_ticket(s["project"], s["version"], second)
    s["partial"] = False
    if parent == "forged_raw":
        with pytest.raises(ValueError, match="actual paid original reply"):
            s["provider"].repair_coordination(second, ticket)
        assert s["calls"].count("repair_coordination") == 1
    else:
        assert s["provider"].repair_coordination(second, ticket)["dependencies"] == [
            dict(task_id=s["data"], depends_on=[s["observer"]])]
        assert s["calls"].count("repair_coordination") == 2


def test_effective_coordination_verifies_accepted_repair_paid_ticket(repair_scenario):
    s = repair_scenario
    packet, ticket = s["prepare_repair"]()
    raw = s["provider"].repair_coordination(packet, ticket)
    producer = dict(slot="repair_coordination", ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        coordination.receive_repair(db, s["version"], packet["evidence"]["case_id"], packet=packet, raw=raw, producer=producer)
        record = coordination.replay(db, s["version"], packet["evidence"]["case_id"])
        assert record["raw"]["reason"] == s["private_bad"] and record["effective_raw"] == raw
        assert record["repair_binding"] == packet["binding"]
        dispatch.dispatch(db, s["version"], s["observer"])
    before = list(s["calls"])
    transport.verify_coordination_completion(s["root"], s["project"], s["version"], s["chain"], s["original"], raw)
    assert s["provider"].known_coordination_repair(packet, ticket) == raw
    with pytest.raises(ValueError):
        transport.verify_coordination_completion(s["root"], s["project"], s["version"], s["chain"], s["original"],
                                                 dict(raw, reason="A different unbound effective reply"))
    assert s["calls"] == before


def test_coordination_repair_checks_actual_tool_current_before_new_send(repair_scenario, monkeypatch):
    s = repair_scenario
    packet, ticket = s["prepare_repair"](tool=True)
    preview = intraday_catalogue.preview
    monkeypatch.setattr(intraday_catalogue, "preview", lambda *args, **kwargs:
                        dict(preview(*args, **kwargs), source_version="c" * 64))
    before = list(s["calls"])
    with pytest.raises(ValueError, match="directory changed"):
        s["provider"].repair_coordination(packet, ticket)
    assert s["calls"] == before


def stop_requester_with_another_paid_case(s, monkeypatch):
    send = transport.model_channel.send_once

    def observer_request(route, messages, output, *, before_send, build_messages):
        if build_messages.__self__.purpose != "precompute_team:observer":
            return send(route, messages, output, before_send=before_send, build_messages=build_messages)
        before_send()
        s["calls"].append("observer")
        raw = dict(coordination_request=dict(kind="no_progress", requirement="请负责人裁定停止当前解释分支。",
            impact="保留已经完成的核查和原在途回件。", related_task_ids=[s["data"]], refs=["intraday_catalogue"]))
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", observer_request)
    with closing(sqlite3.connect(s["path"])) as db, db:
        observer = dispatch.dispatch(db, s["version"], s["observer"])
    raw = s["provider"].role("observer", observer)
    with closing(sqlite3.connect(s["path"])) as db, db:
        case = coordination.submit(db, s["version"], s["observer"], binding=observer["binding"],
                                   request=raw["coordination_request"])
        packet = coordination.prepare(db, s["version"], case["case_id"])
    s["decision"] = dict(action="stop_affected", reason="负责人停止相关解释任务并保留原票。",
                         dependencies=[], task_order=[], stopped_task_ids=[s["data"]])
    raw = s["provider"].coordinate(packet, transport.coordination_ticket(s["project"], s["version"], packet))
    with closing(sqlite3.connect(s["path"])) as db, db:
        state = coordination.receive(db, s["version"], case["case_id"], binding=packet["binding"], raw=raw)
        assert state["tasks"][s["data"]]["state"] == "stopped"


def test_original_paid_coordination_can_be_read_after_another_case_stops_requester(repair_scenario, monkeypatch):
    s = repair_scenario
    original, ticket = s["prepare"]()
    s["decision"] = dict(action="revise_dependencies", reason="解释任务等待覆盖意见。",
                         dependencies=[dict(task_id=s["data"], depends_on=[s["observer"]])],
                         task_order=[], stopped_task_ids=[])
    raw = s["provider"].coordinate(original, ticket)
    stop_requester_with_another_paid_case(s, monkeypatch)
    s["provider"].released = False
    before = list(s["calls"])
    assert s["provider"].known_coordination(original, ticket) == raw
    assert s["provider"].coordinate(original, ticket) == raw
    assert s["calls"] == before
    with closing(sqlite3.connect(s["path"])) as db, db:
        coordination.receive(db, s["version"], original["case_id"], binding=original["binding"], raw=raw)
        case = coordination.replay(db, s["version"], original["case_id"])
        assert case["raw"] == raw and case["status"] == "rejected" and case["superseded"]
        assert dispatch.status(db, s["version"])["tasks"][s["data"]]["state"] == "stopped"


def test_paid_repair_late_after_stop_is_read_and_archived_without_reopening_requester(repair_scenario, monkeypatch):
    s = repair_scenario
    packet, ticket = s["prepare_repair"]()
    raw = s["provider"].repair_coordination(packet, ticket)
    stop_requester_with_another_paid_case(s, monkeypatch)
    s["provider"].released = False
    before = list(s["calls"])
    assert s["provider"].known_coordination_repair(packet, ticket) == raw
    assert s["provider"].repair_coordination(packet, ticket) == raw
    assert s["calls"] == before
    producer = dict(slot="repair_coordination", ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        coordination.receive_repair(db, s["version"], packet["evidence"]["case_id"], packet=packet, raw=raw, producer=producer)
        family = team_rejection.replay(db, s["version"], "coordination", s["original"]["binding"])
        assert family["result"]["raw"] == raw and family["status"] in ("rejected", "no_progress")
        assert dispatch.status(db, s["version"])["tasks"][s["data"]]["state"] == "stopped"
