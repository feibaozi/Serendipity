"""Ordinary helper repair keeps the parent ask, original failure and real paid producer."""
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
from app.research_lab import intraday_catalogue, intraday_selection, team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_assistance_repair as assistance, team_rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE


@pytest.fixture
def scenario(env, tmp_path, monkeypatch):
    def create(*, tool_parent=False, helper_role="observer", helper_tool=False):
        root = env.ws.root
        project = env.f.create("银行与科技盘中联动：核目录证据与同事协助边界。", env.d["dataset_id"])
        monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
        local = tool_parent or helper_tool
        if local:
            monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
            directory = tmp_path / "cn_sw_index/index_info/full"
            directory.mkdir(parents=True, exist_ok=True)
            pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["合成银行"], index_type=["L1"])),
                           directory / "all.parquet")
            intraday_selection.select(root, project, [("industry_directory", "all")])
        chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode="live", team_authorization="d" * 64)
        question, materials, version, path = rounds.context(root, project)
        ref = "intraday_catalogue" if local else "dataset"
        first = compile_jobs(question, dict(initial_answer="先核目录，再请同事核对边界。", minimum_delivery="有据的限制意见。",
            assignments=[dict(task_ref="source", role="data", goal="核目录可用范围。", completion_criteria="保留协作证据。",
                refs=[ref], depends_on=[])]), review_version=version, allowed_refs=materials)
        parent = first["assignments"][0]["task_id"]
        with closing(sqlite3.connect(path)) as db, db:
            dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        s = dict(root=root, project=project, chain=chain, version=version, path=path, parent=parent,
                 role=helper_role, ref=ref, calls=[], helpers=[], parent_asks=0, wires=[], unknown=False,
                 intent=False, answer_ref=ref, marker="LOCAL_BAD_HELPER_REPLY_STAYS_LOCAL", workspace=env.ws)

        def ask():
            index = s["parent_asks"]
            s["parent_asks"] += 1
            return dict(ask_role=dict(role=helper_role, question="核对第" + str(index + 1) + "项目录边界。",
                decision_use="据回信判断可保留范围和未决项。", refs=[s["answer_ref"]], continuation=None))

        def bad():
            return dict(status="supported", finding=s["marker"], refs=["LOCAL_BAD_HELPER_REF"])

        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(":")[1]
            s["calls"].append(slot)
            helper = "本任务是同事的具体协助请求" in messages[0]["content"]
            if slot == "repair_" + helper_role:
                assert s["marker"] not in json.dumps(messages) and "LOCAL_BAD_HELPER_REF" not in json.dumps(messages)
                s["wires"].append(deepcopy(messages))
                if s["unknown"]:
                    raise OSError("Fixed interruption of the original assistance repair")
                raw = dict(status="supported", finding="只保留材料能支持的边界意见。",
                           refs=["_question"] if s["intent"] else [s["answer_ref"]])
            elif helper:
                raw = (dict(tool_request=dict(op="lookup_industry_index", query="801780.SI"))
                       if helper_tool and slot == helper_role else bad())
            elif slot == "tool_data":
                s["answer_ref"] = json.loads(messages[-1]["content"])["source_ref"]
                raw = ask()
            else:
                assert slot == "data"
                raw = (dict(tool_request=dict(op="lookup_industry_index", query="801780.SI"))
                       if tool_parent and not s["parent_asks"] else ask())
            return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

        monkeypatch.setattr(transport.model_channel, "send_once", send)
        s["provider"] = transport.team_provider(root, project, confirm_external=True, review_version=version)

        def failed_helper(*, unpaid=False):
            with closing(sqlite3.connect(path)) as db, db:
                original = dispatch.dispatch(db, version, parent)
            parent_raw = s["provider"].role("data", original)
            if set(parent_raw) == {"tool_request"}:
                result = tools.accept(root, project, version, parent, original["binding"], chain, 1, parent_raw, turn=0)
                parent_raw = s["provider"].tool_turn("data", original, 0, result)
            with closing(sqlite3.connect(path)) as db, db:
                request = peer.submit_task(db, version, original["binding"], parent_raw["ask_role"])
                helper = dispatch.dispatch(db, version, request["task_id"])
            raw = bad() if unpaid else s["provider"].role(helper_role, helper)
            producer = None
            if set(raw) == {"tool_request"}:
                result = tools.accept(root, project, version, helper["task_id"], helper["binding"], chain, 1, raw, turn=0)
                raw = s["provider"].tool_turn(helper_role, helper, 0, result)
                producer = transport.confirm_tool_completion(root, project, version, chain, helper, 0, raw)
            with closing(sqlite3.connect(path)) as db, db:
                with pytest.raises(ValueError) as failed:
                    dispatch.collect(db, version, helper["task_id"], binding=helper["binding"], reply=raw, producer=producer)
                dispatch.collect(db, version, helper["task_id"], binding=helper["binding"],
                                 error="Fixed original helper final rejection", rejected_reply=raw, producer=producer)
                failure = peer.view(db, version, request["request_id"])["failure"]
            item = dict(request=request, helper=helper, raw=raw, error=failed.value, failure=failure)
            s["helpers"].append(item)
            return item

        def prepare(*, unpaid=False, wrong_wire=False, wrong_failure=False):
            item = failed_helper(unpaid=unpaid)
            actual = (tools.messages(helper_role, item["helper"]) if helper_role in ("data", "method") and local
                      else item["helper"]["messages"])
            wire_hash = seal(actual)
            if wrong_wire:
                second = failed_helper()
                wire_hash = seal(second["helper"]["messages"])
            with closing(sqlite3.connect(path)) as db, db:
                base = assistance.base(db, version, item["helper"]["task_id"], project=project)
                assert base["repair_of_failure"] == item["failure"]["message_id"]
                if wrong_failure:
                    base = dict(base, repair_of_failure="f" * 64)
                errors = team_rejection.safe_assistance_errors(base, item["raw"], item["error"])
                producer = dict(slot=helper_role, ticket=base["origin_ticket"], wire_hash=wire_hash)
                team_rejection.record(db, version, "assistance", base["origin_ticket"], raw=item["raw"],
                                      errors=errors, producer=producer, origin=base)
                packet = team_rejection.prepare(db, version, "assistance", base["origin_ticket"], base_request=base, project=project)
            s["base"], s["item"] = base, item
            return packet, transport.role_repair_ticket(project, version, packet)

        s.update(prepare=prepare, failed_helper=failed_helper)
        return s
    return create


@pytest.mark.parametrize("tool_parent", [False, True])
def test_assistance_repair_checks_paid_helper_parent_ask_and_frozen_claim(scenario, tool_parent):
    s = scenario(tool_parent=tool_parent)
    packet, ticket = s["prepare"]()
    assert packet["stage"] == "assistance" and ticket == team_rejection.ticket(s["project"], packet)
    assert s["provider"].known_role_repair(s["role"], packet, ticket) is None
    raw = s["provider"].repair_role(s["role"], packet, ticket)
    assert s["provider"].known_role_repair(s["role"], packet, ticket) == raw
    assert s["provider"].repair_role(s["role"], packet, ticket) == raw
    assert s["calls"].count("repair_" + s["role"]) == 1
    if tool_parent:
        assert s["answer_ref"].startswith("tool:") and s["answer_ref"] in json.dumps(s["wires"][0])


@pytest.mark.parametrize("fault", ["unpaid", "wrong_wire", "wrong_failure", "wrong_stage", "wrong_role", "wrong_ticket", "unreleased", "stopped", "closed"])
def test_assistance_repair_refuses_wrong_helper_or_fresh_permission(scenario, monkeypatch, fault):
    s = scenario()
    if fault == 'wrong_wire':
        with pytest.raises(ValueError):
            s['prepare'](wrong_wire=True)
        assert not any(slot.startswith('repair_') for slot in s['calls'])
        return
    packet, ticket = s["prepare"](unpaid=fault == "unpaid", wrong_wire=fault == "wrong_wire", wrong_failure=fault == "wrong_failure")
    role = "data" if fault == "wrong_role" else s["role"]
    if fault == "wrong_stage":
        packet["stage"] = "primary"
        packet["binding"] = seal({key: value for key, value in packet.items() if key != "binding"})
        ticket = transport.role_repair_ticket(s["project"], s["version"], packet)
    elif fault == "wrong_ticket":
        ticket = "f" * 64
    elif fault == "unreleased":
        s["provider"].released = False
    elif fault == "stopped":
        ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    elif fault == "closed":
        monkeypatch.setattr(transport.project_closure, "status", lambda *args: dict(closed=True))
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].repair_role(role, packet, ticket)
    assert s["calls"] == before


def test_unknown_assistance_repair_keeps_original_ticket(scenario):
    s = scenario()
    packet, ticket = s["prepare"]()
    s["unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].repair_role(s["role"], packet, ticket)
    assert s["provider"].known_role_repair(s["role"], packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original assistance repair receipt pending"):
        s["provider"].repair_role(s["role"], packet, ticket)
    assert s["calls"].count("repair_" + s["role"]) == 1


def test_repaired_assistance_preserves_failure_and_has_paid_success_proof(scenario):
    s = scenario()
    packet, ticket = s["prepare"]()
    raw = s["provider"].repair_role(s["role"], packet, ticket)
    producer = dict(slot="repair_" + s["role"], ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    helper = s["item"]["helper"]
    with closing(sqlite3.connect(s["path"])) as db, db:
        assistance.receive(db, s["version"], helper["task_id"], packet=packet, raw=raw, producer=producer)
        request = peer.view(db, s["version"], s["item"]["request"]["request_id"])
        assert request["failure"]["message_id"] == packet["evidence"]["repair_of_failure"]
        assert request["answer"]["repair_binding"] == packet["binding"] and request["answer"]["reply"] == raw
        assert len(request["messages"]) == 2
    s["provider"].released = False
    before = list(s["calls"])
    assert s["provider"].known_role_repair(s["role"], packet, ticket) == raw
    transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                            helper["task_id"], helper["binding"], raw, producer)
    with pytest.raises(ValueError):
        transport.verify_role_repair_completion(s["root"], s["project"], s["version"], s["chain"],
                                                s["parent"], helper["binding"], raw, producer)
    assert s["calls"] == before


def test_intent_only_assistance_repair_does_not_become_parent_observational_evidence(scenario):
    s = scenario()
    packet, ticket = s["prepare"]()
    s["intent"] = True
    raw = s["provider"].repair_role(s["role"], packet, ticket)
    producer = dict(slot="repair_" + s["role"], ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        state = assistance.receive(db, s["version"], s["item"]["helper"]["task_id"], packet=packet, raw=raw, producer=producer)
        reply = state["tasks"][s["parent"]]["peer_replies"][s["item"]["request"]["request_id"]]
        assert reply["ref"] and reply["reply"]["refs"] == ["_question"]
        parent = dispatch.dispatch(db, s["version"], s["parent"])
        with pytest.raises(ValueError, match="research intent relayed by a peer"):
            dispatch.collect(db, s["version"], s["parent"], binding=parent["binding"],
                             reply=dict(observed="A forbidden observation claim", refs=[reply["ref"]], limits=[]))


def test_helper_tool_continuation_retains_its_explicit_producer_scope(scenario):
    s = scenario(helper_role="data", helper_tool=True)
    item = s["failed_helper"]()
    with closing(sqlite3.connect(s["path"])) as db:
        base = assistance.base(db, s["version"], item["helper"]["task_id"], project=s["project"])
        assert base['origin_producer']['slot'] == 'tool_data'
        assert base['source_scope'] == base['origin_producer']['source_scope']
    assert s["calls"] == ["data", "data", "tool_data"]
