"""Paid-origin and no-resend checks for the lead's mid-task coordination slot."""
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
from app.research_lab import intraday_catalogue, intraday_selection, team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import env, ROUTE


@pytest.fixture
def scenario(env, tmp_path, monkeypatch):
    from app.research_lab import team_coordination as coordination

    root = env.ws.root
    project = env.f.create("银行与科技同窗比较：先核目录身份及协作顺序。", env.d["dataset_id"])
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    directory = tmp_path / "cn_sw_index/index_info/full"
    directory.mkdir(parents=True)
    private = "PRIVATE_DIRECTORY_ROW_STAYS_LOCAL"
    pq.write_table(pa.table(dict(index_code=["801780.SI"], index_name=["合成银行"], index_type=["L1"],
                                 private_column=[private])), directory / "all.parquet")
    intraday_selection.select(root, project, [("industry_directory", "all")])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="6" * 64)
    question, materials, version, path = rounds.context(root, project)
    first = compile_jobs(question, dict(initial_answer="分别核目录和协作边界。", minimum_delivery="可核依据及未决项。",
        assignments=[dict(task_ref=ref, role=role, goal="核" + ref + "边界。", completion_criteria="保留出处。",
                          refs=["intraday_catalogue"], depends_on=[])
                     for ref, role in (("identity", "data"), ("scope", "observer"))]),
        review_version=version, allowed_refs=materials)
    data, observer = [item["task_id"] for item in first["assignments"]]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        original = dispatch.dispatch(db, version, data)
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    state = dict(root=root, project=project, version=version, path=path, data=data, observer=observer,
                 chain=chain, original=original, provider=provider, calls=[], tool=False, unknown=False,
                 workspace=env.ws)

    def request(ref):
        return dict(kind="dependency", requirement="需要同事先核目录口径。", impact="决定当前任务可引用的边界。",
                    related_task_ids=[observer], refs=[ref])

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        state["calls"].append(slot)
        assert private not in canonical(messages) and str(tmp_path) not in canonical(messages)
        if slot == "data":
            raw = (dict(tool_request=dict(op="lookup_industry_index", query="801780.SI")) if state["tool"] else
                   dict(coordination_request=request("intraday_catalogue")))
        elif slot == "tool_data":
            ref = json.loads(messages[-1]["content"])["source_ref"]
            state["tool_ref"] = ref
            raw = dict(coordination_request=request(ref))
        else:
            assert slot == "coordination"
            state["coordination_wire"] = deepcopy(messages)
            if state["unknown"]:
                raise OSError("Fixed interruption of the original coordination ticket")
            raw = state.get("decision") or dict(action="stop_affected", reason="现有证据尚不足以继续当前分支。",
                                               dependencies=[], task_order=[], stopped_task_ids=[data])
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)

    def prepare(*, tool=False, unpaid=False):
        state["tool"] = tool
        raw = dict(coordination_request=request("intraday_catalogue")) if unpaid else provider.role("data", original)
        if tool:
            result = tools.accept(root, project, version, data, original["binding"], chain, 1, raw, turn=0)
            raw = provider.tool_turn("data", original, 0, result)
        with closing(sqlite3.connect(path)) as db, db:
            case = coordination.submit(db, version, data, binding=original["binding"], request=raw["coordination_request"])
            case_id = case["case_id"]
            packet = coordination.prepare(db, version, case_id)
        return packet, transport.coordination_ticket(project, version, packet)

    state["prepare"] = prepare
    return state


@pytest.mark.parametrize("tool", [False, True])
def test_coordinator_uses_exact_paid_role_or_tool_origin_and_read_only_known(scenario, tool):
    s = scenario
    packet, ticket = s["prepare"](tool=tool)
    before = list(s["calls"])
    with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
        history = list(db.iterdump())
    with s["workspace"].connection() as db:
        grants_before = db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0]
    assert s["provider"].known_coordination(packet, ticket) is None
    assert s["calls"] == before
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants_before
    raw = s["provider"].coordinate(packet, ticket)
    assert raw["action"] == "stop_affected"
    assert s["provider"].known_coordination(packet, ticket) == raw
    assert s["provider"].coordinate(packet, ticket) == raw
    assert s["calls"] == before + ["coordination"]
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants_before + 1
    with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
        assert list(db.iterdump()) == history
    if tool:
        assert s["tool_ref"] in canonical(s["coordination_wire"])


@pytest.mark.parametrize("fault", ["unreleased", "wrong_ticket", "fake_case", "expanded_scope", "wrong_parent", "unpaid"])
def test_coordination_rejects_unreleased_or_forged_origin_without_sending(scenario, fault):
    s = scenario
    packet, ticket = s["prepare"](unpaid=fault == "unpaid")
    if fault == "unreleased":
        s["provider"].released = False
    elif fault == "wrong_ticket":
        ticket = "0" * 64
    elif fault == "fake_case":
        packet["case_id"] = "f" * 64
    elif fault == "expanded_scope":
        packet["materials"]["unapproved"] = "PRIVATE_UNAPPROVED_PAYLOAD"
    elif fault == "wrong_parent":
        packet["requester"]["task_id"] = s["observer"]
    if fault in ("fake_case", "expanded_scope", "wrong_parent"):
        packet["binding"] = seal({key: value for key, value in packet.items() if key != "binding"})
        ticket = transport.coordination_ticket(s["project"], s["version"], packet)
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].coordinate(packet, ticket)
    assert s["calls"] == before


def test_unknown_coordination_stays_on_original_ticket_without_resend(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    s["unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].coordinate(packet, ticket)
    before = list(s["calls"])
    assert s["provider"].known_coordination(packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original coordination receipt pending"):
        s["provider"].coordinate(packet, ticket)
    assert s["calls"] == before == ["data", "coordination"]


def test_coordination_rechecks_actual_tool_source_before_sending(scenario, monkeypatch):
    s = scenario
    packet, ticket = s["prepare"](tool=True)
    before = list(s["calls"])
    preview = intraday_catalogue.preview
    monkeypatch.setattr(intraday_catalogue, "preview", lambda *args, **kwargs:
                        dict(preview(*args, **kwargs), source_version="b" * 64))
    with pytest.raises(ValueError, match="directory changed"):
        s["provider"].coordinate(packet, ticket)
    assert s["calls"] == before == ["data", "tool_data"]


def test_coordination_cannot_send_after_the_existing_chain_is_stopped(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].coordinate(packet, ticket)
    assert s["calls"] == before == ["data"]


def test_applied_coordination_verifies_original_paid_reply_after_owner_work(scenario, monkeypatch):
    from app.research_lab import team_coordination as coordination

    s = scenario
    packet, ticket = s["prepare"](tool=True)
    s["decision"] = dict(action="set_order", reason="保留独立任务并恢复当前步骤。", dependencies=[],
                         task_order=[s["observer"], s["data"]], stopped_task_ids=[])
    raw = s["provider"].coordinate(packet, ticket)
    with closing(sqlite3.connect(s["path"])) as db, db:
        coordination.receive(db, s["version"], packet["case_id"], binding=packet["binding"], raw=raw)
        later = dispatch.dispatch(db, s["version"], s["data"])
        dispatch.collect(db, s["version"], s["data"], binding=later["binding"],
                         reply=dict(observed="目录身份核查已保存，覆盖仍未知。", refs=[s["tool_ref"]], limits=[]))
        history = list(db.iterdump())
    before = list(s["calls"])
    transport.verify_coordination_completion(s["root"], s["project"], s["version"], s["chain"], packet, raw)
    assert s["calls"] == before == ["data", "tool_data", "coordination"]
    with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
        assert list(db.iterdump()) == history
    with pytest.raises(ValueError):
        transport.verify_coordination_completion(s["root"], s["project"], s["version"], s["chain"], packet,
                                                 dict(raw, reason="A different unbound reply"))
    with pytest.raises(ValueError):
        s["provider"].coordinate(packet, ticket)
    preview = intraday_catalogue.preview
    monkeypatch.setattr(intraday_catalogue, "preview", lambda *args, **kwargs:
                        dict(preview(*args, **kwargs), source_version="c" * 64))
    with pytest.raises(ValueError, match="directory changed"):
        transport.verify_coordination_completion(s["root"], s["project"], s["version"], s["chain"], packet, raw)
    assert s["calls"] == before
