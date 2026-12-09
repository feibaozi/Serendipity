"""Summary repair must return a known rejection to its actual paid producer."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_workspace as workspace
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def scenario(env, monkeypatch):
    from app.research_lab import team_rejection as rejection

    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：核对登记目录支持的交付边界。", env.d["dataset_id"])
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="8" * 64)
    question, materials, version, path = rounds.context(root, project)
    first = compile_jobs(question, dict(initial_answer="先核目录。", minimum_delivery="有据的口径及限制。",
        assignments=[dict(task_ref="source", role="data", goal="核登记资料边界。", completion_criteria="保留依据。",
                          refs=["dataset"], depends_on=[])]), review_version=version, allowed_refs=materials)
    task_id = first["assignments"][0]["task_id"]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        task = dispatch.dispatch(db, version, task_id)
    s = dict(root=root, project=project, chain=chain, version=version, path=path, task_id=task_id,
             calls=[], wires=[], workspace=env.ws, unmetered=False, bad_repair=False, unknown=False)
    s["private_bad"] = "LOCAL_REJECTED_RAW_MUST_NOT_BE_FORWARDED"

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        s["calls"].append(slot)
        body = json.loads(messages[1]["content"])
        if slot == "data":
            raw = sample_reply("data", "dataset")
        else:
            assert slot in ("summary", "repair_summary")
            raw = answer(body["evidence"], "wait_material")
            if slot == "summary":
                raw["items"][0]["work_id"] = "invalid-work-reference"
                raw["items"][0]["role"] = "method"
                raw["reason"] = s["private_bad"]
                s["original_raw"] = deepcopy(raw)
            else:
                assert s["private_bad"] not in json.dumps(messages)
                assert "LOCAL_BAD_REPAIR_REPLY" not in json.dumps(messages)
                s["wires"].append(deepcopy(messages))
                if s["unknown"]:
                    raise OSError("Fixed interruption of the original summary repair ticket")
                if s["bad_repair"]:
                    raw["items"][0]["role"] = "method"
                    raw["reason"] = "LOCAL_BAD_REPAIR_REPLY"
        return dict(content=json.dumps(raw), finish_reason="stop",
                    usage=None if s["unmetered"] else dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    raw = provider.role("data", task)
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.collect(db, version, task_id, binding=task["binding"], reply=raw)
        evidence = summary.preview(db, version)
    s.update(evidence=evidence, base=rounds.summary_request(evidence), request_binding=evidence["binding"])
    s["provider"] = transport.team_provider(root, project, confirm_external=True, review_version=version,
                                           summary_version=evidence["binding"])

    def prepare(*, unpaid=False, wrong_raw=False):
        bad = (answer(evidence, "wait_material") if unpaid else s["provider"].summary(s["base"]))
        if unpaid:
            bad["items"][0]["work_id"] = "invalid-work-reference"
            bad["reason"] = s["private_bad"]
        if wrong_raw:
            bad = dict(bad, reason="A local value that was never returned by that model ticket")
        producer = dict(slot="summary", ticket=s["provider"]._slot_ticket("summary"),
                        wire_hash=seal(s["provider"]._messages(s["base"])))
        with closing(sqlite3.connect(path)) as db, db:
            with pytest.raises(ValueError) as failed:
                summary.submit(db, version, binding=evidence["binding"], reply=bad)
            errors = rejection.safe_errors(evidence, bad, failed.value)
            rejection.record(db, version, "summary", evidence["binding"], raw=bad, errors=errors, producer=producer)
            packet = rejection.prepare(db, version, "summary", evidence["binding"], base_request=s["base"], project=project)
        return packet, transport.summary_repair_ticket(project, version, packet)

    s["prepare"] = prepare
    return s


def test_paid_summary_repair_sends_only_safe_errors_and_reuses_confirmed_reply(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    with s["workspace"].connection() as db:
        grants = db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0]
    assert s["provider"].known_summary_repair(packet, ticket) is None
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants
    raw = s["provider"].repair_summary(packet, ticket)
    assert raw["items"][0]["work_id"] == s["evidence"]["items"][0]["work_id"]
    assert s["provider"].known_summary_repair(packet, ticket) == raw
    assert s["provider"].repair_summary(packet, ticket) == raw
    assert s["calls"] == ["data", "summary", "repair_summary"]
    wire = json.dumps(s["wires"][0])
    assert "work_identity" in wire and s["evidence"]["items"][0]["work_id"] in wire
    assert s["private_bad"] not in wire and "invalid-work-reference" not in wire


def test_forged_repair_claim_without_a_rejection_is_refused_without_sending(scenario):
    s = scenario
    body = dict(project=s["project"], version=s["version"], stage="summary",
                request_binding=s["request_binding"], rejection_binding="f" * 64, parent_claim_binding=None,
                evidence=s["evidence"], base_binding=seal(s["base"]), attempt=1,
                safe_errors={}, instruction="Forged caller instruction", schema={})
    packet = dict(body, binding=seal(body))
    ticket = transport.summary_repair_ticket(s["project"], s["version"], packet)
    with pytest.raises(ValueError, match="outstanding exact frozen claim"):
        s["provider"].repair_summary(packet, ticket)
    assert s["calls"] == ["data"]


@pytest.mark.parametrize("fault", ["unpaid", "wrong_raw", "wrong_ticket", "unreleased", "closed", "changed_scope", "stopped_chain"])
def test_summary_repair_rejects_wrong_origin_or_current_permission_without_send(scenario, monkeypatch, fault):
    s = scenario
    packet, ticket = s["prepare"](unpaid=fault == "unpaid", wrong_raw=fault == "wrong_raw")
    if fault == "wrong_ticket":
        ticket = "f" * 64
    elif fault == "unreleased":
        s["provider"].released = False
    elif fault == "closed":
        monkeypatch.setattr(transport.project_closure, "status", lambda *args: dict(closed=True))
    elif fault == "stopped_chain":
        ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    elif fault == "changed_scope":
        with closing(sqlite3.connect(s["path"])) as db, db:
            book = workspace.view(db, dispatch.status(db, s["version"])["notebook"])
            workspace.correct_source(db, book["project"], parent=book["head"], ref="dataset",
                                     value="An isolated changed source", reason="Guard fixture")
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].repair_summary(packet, ticket)
    assert s["calls"] == before


def test_unknown_summary_repair_keeps_original_claim_and_ticket(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    s["unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].repair_summary(packet, ticket)
    assert s["provider"].known_summary_repair(packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original summary repair receipt pending"):
        s["provider"].repair_summary(packet, ticket)
    assert s["calls"] == ["data", "summary", "repair_summary"]


def test_valid_unmetered_repair_reply_is_still_a_confirmed_reply(scenario):
    from app.research_lab import team_rejection as rejection

    s = scenario
    s["unmetered"] = True
    packet, ticket = s["prepare"]()
    raw = s["provider"].repair_summary(packet, ticket)
    assert s["provider"].known_summary_repair(packet, ticket) == raw
    with s["workspace"].connection() as db:
        result, = db.execute("SELECT result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
    assert json.loads(result)["usage"] is None and json.loads(result)["status"] == "returned"
    producer = dict(slot="repair_summary", ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        summary.submit(db, s["version"], binding=s["request_binding"], reply=raw)
        rejection.receive(db, s["version"], "summary", s["request_binding"], binding=packet["binding"],
                          raw=raw, producer=producer, status="accepted")
        assert rejection.replay(db, s["version"], "summary", s["request_binding"])["status"] == "accepted"


@pytest.mark.parametrize("parent", ["paid", "forged_raw"])
def test_second_repair_rejection_is_bound_to_its_actual_paid_repair_parent(scenario, parent):
    from app.research_lab import team_rejection as rejection

    s = scenario
    first, first_ticket = s["prepare"]()
    s["bad_repair"] = True
    bad = s["provider"].repair_summary(first, first_ticket)
    if parent == "forged_raw":
        bad = dict(bad, reason="Local text that was never returned by the repair model")
    producer = dict(slot="repair_summary", ticket=first_ticket, wire_hash=seal(s["provider"]._messages(first)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        with pytest.raises(ValueError) as failed:
            summary.submit(db, s["version"], binding=s["request_binding"], reply=bad)
        errors = rejection.safe_errors(s["evidence"], bad, failed.value)
        rejection.receive(db, s["version"], "summary", s["request_binding"], binding=first["binding"],
                          raw=bad, producer=producer, status="rejected", errors=errors)
        second = rejection.prepare(db, s["version"], "summary", s["request_binding"],
                                   base_request=s["base"], project=s["project"])
    second_ticket = transport.summary_repair_ticket(s["project"], s["version"], second)
    assert second_ticket != first_ticket and second["parent_claim_binding"] == first["binding"]
    s["bad_repair"] = False
    if parent == "forged_raw":
        with pytest.raises(ValueError, match="actual paid original reply"):
            s["provider"].repair_summary(second, second_ticket)
        assert s["calls"] == ["data", "summary", "repair_summary"]
        return
    raw = s["provider"].repair_summary(second, second_ticket)
    assert raw["items"][0]["role"] == "data"
    assert s["calls"] == ["data", "summary", "repair_summary", "repair_summary"]
    assert "role_identity" in json.dumps(s["wires"][-1])
