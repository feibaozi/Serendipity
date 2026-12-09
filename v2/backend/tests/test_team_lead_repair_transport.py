"""A lead rejection can be repaired before any dispatch seed exists."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_dispatch, team_rejection
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE


@pytest.fixture
def scenario(env, monkeypatch):
    root = env.ws.root
    project = env.f.create("银行与科技盘中联动：先核登记目录与协作边界。", env.d["dataset_id"])
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode="live", team_authorization="a" * 64)
    question, materials, version, path = rounds.context(root, project)
    base = rounds.lead_request(question, materials, version)
    s = dict(root=root, project=project, chain=chain, version=version, path=path, base=base,
             request_binding=seal(base), calls=[], wires=[], workspace=env.ws, unknown=False,
             partial=False, unmetered=False, private="LOCAL_BAD_LEAD_RAW_STAYS_LOCAL")
    s["valid"] = dict(initial_answer="先核目录和边界。", minimum_delivery="可核依据与未决项。",
        assignments=[dict(task_ref=ref, role=role, goal="核对" + ref + "边界。", completion_criteria="保留依据。",
                          refs=["dataset"], depends_on=[]) for ref, role in (("source", "data"), ("scope", "observer"))])

    def bad_lead():
        raw = deepcopy(s["valid"])
        raw["initial_answer"] = s["private"]
        raw["assignments"][0]["refs"] = ["LOCAL_INVALID_REFERENCE_ONE"]
        raw["assignments"][1]["refs"] = ["LOCAL_INVALID_REFERENCE_TWO"]
        return raw

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        s["calls"].append(slot)
        if slot == "lead":
            raw = bad_lead()
        else:
            assert slot == "repair_lead"
            visible = json.dumps(messages)
            assert s["private"] not in visible and "LOCAL_INVALID_REFERENCE" not in visible
            s["wires"].append(deepcopy(messages))
            if s["unknown"]:
                raise OSError("Fixed interruption of the original lead repair send")
            raw = deepcopy(s["valid"])
            if s["partial"]:
                raw["assignments"][1]["refs"] = ["LOCAL_INVALID_REFERENCE_TWO"]
        return dict(content=json.dumps(raw), finish_reason="stop",
                    usage=None if s["unmetered"] else dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, "send_once", send)
    s["provider"] = transport.team_provider(root, project, confirm_external=True, review_version=version)

    def checked(raw):
        return compile_jobs(question, raw, review_version=version, allowed_refs=materials)

    def prepare(*, unpaid=False, wrong_raw=False):
        raw = bad_lead() if unpaid else s["provider"].lead(base)
        if wrong_raw:
            raw = dict(raw, minimum_delivery="A local value absent from the actual paid reply")
        producer = dict(slot="lead", ticket=s["provider"]._slot_ticket("lead"),
                        wire_hash=seal(s["provider"]._messages(base)))
        with closing(sqlite3.connect(path)) as db, db:
            with pytest.raises(ValueError) as failed:
                checked(raw)
            errors = team_rejection.safe_lead_errors(base, raw, failed.value)
            team_rejection.record(db, version, "lead", s["request_binding"], raw=raw, errors=errors, producer=producer)
            packet = team_rejection.prepare(db, version, "lead", s["request_binding"], base_request=base, project=project)
            assert team_dispatch._history(db, version) == []
        return packet, transport.lead_repair_ticket(project, version, packet)

    s.update(prepare=prepare, checked=checked)
    return s


def test_paid_lead_repair_works_without_dispatch_seed_and_known_is_read_only(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    assert packet["evidence"] == s["base"] and ticket == team_rejection.ticket(s["project"], packet)
    with s["workspace"].connection() as db:
        grants = db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0]
    with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
        before = list(db.iterdump())
    assert s["provider"].known_lead_repair(packet, ticket) is None
    with s["workspace"].connection() as db:
        assert db.execute("SELECT COUNT(*) FROM model_grants").fetchone()[0] == grants
    raw = s["provider"].repair_lead(packet, ticket)
    assert s["checked"](raw)["assignments"]
    assert s["provider"].known_lead_repair(packet, ticket) == raw
    assert s["provider"].repair_lead(packet, ticket) == raw
    assert s["calls"] == ["lead", "repair_lead"]
    with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
        assert list(db.iterdump()) == before and team_dispatch._history(db, s["version"]) == []
    assert "material_references" in json.dumps(s["wires"][0])
    assert "allowed_material_refs" in json.dumps(s["wires"][0])


def test_a_lead_repair_without_a_persisted_claim_cannot_send(scenario):
    s = scenario
    body = dict(project=s["project"], version=s["version"], stage="lead", request_binding=s["request_binding"],
                evidence=s["base"], base_binding=seal(s["base"]), rejection_binding="f" * 64,
                parent_claim_binding=None, attempt=1, instruction="An unclaimed caller request", schema={}, safe_errors={})
    packet = dict(body, binding=seal(body))
    ticket = seal(["precompute_team_repair", s["project"], s["version"], "lead", s["request_binding"], packet["binding"]])
    with pytest.raises(ValueError):
        s["provider"].repair_lead(packet, ticket)
    assert s["calls"] == []


@pytest.mark.parametrize("fault", ["unpaid", "wrong_raw", "wrong_ticket", "unreleased", "stopped", "closed", "changed_base"])
def test_lead_repair_refuses_wrong_origin_or_current_permission_without_send(scenario, monkeypatch, fault):
    s = scenario
    packet, ticket = s["prepare"](unpaid=fault == "unpaid", wrong_raw=fault == "wrong_raw")
    if fault == "wrong_ticket":
        ticket = "f" * 64
    elif fault == "unreleased":
        s["provider"].released = False
    elif fault == "stopped":
        ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "Isolated permission fixture")
    elif fault == "closed":
        monkeypatch.setattr(transport.project_closure, "status", lambda *args: dict(closed=True))
    elif fault == "changed_base":
        context = rounds.context
        def changed(root, project):
            question, materials, version, path = context(root, project)
            dataset = json.loads(materials["dataset"])
            dataset["available_time"] = "after_close"
            return question, dict(materials, dataset=json.dumps(dataset)), version, path
        monkeypatch.setattr(rounds, "context", changed)
    before = list(s["calls"])
    with pytest.raises(ValueError):
        s["provider"].repair_lead(packet, ticket)
    assert s["calls"] == before


def test_unknown_lead_repair_never_opens_another_ticket(scenario):
    s = scenario
    packet, ticket = s["prepare"]()
    s["unknown"] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s["provider"].repair_lead(packet, ticket)
    assert s["provider"].known_lead_repair(packet, ticket) is None
    with pytest.raises(rounds.RoleReceiptPending, match="original lead repair receipt pending"):
        s["provider"].repair_lead(packet, ticket)
    assert s["calls"] == ["lead", "repair_lead"]


@pytest.mark.parametrize("parent", ["paid", "forged_raw"])
def test_next_lead_repair_uses_exact_paid_parent_after_objective_partial_correction(scenario, parent):
    s = scenario
    first, first_ticket = s["prepare"]()
    s["partial"] = True
    raw = s["provider"].repair_lead(first, first_ticket)
    if parent == "forged_raw":
        raw = dict(raw, minimum_delivery="Local text absent from the paid repair reply")
    producer = dict(slot="repair_lead", ticket=first_ticket, wire_hash=seal(s["provider"]._messages(first)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        with pytest.raises(ValueError) as failed:
            s["checked"](raw)
        errors = team_rejection.safe_lead_errors(s["base"], raw, failed.value)
        team_rejection.receive(db, s["version"], "lead", s["request_binding"], binding=first["binding"],
                               raw=raw, producer=producer, status="rejected", errors=errors)
        second = team_rejection.prepare(db, s["version"], "lead", s["request_binding"],
                                       base_request=s["base"], project=s["project"])
    assert second is not None and second["parent_claim_binding"] == first["binding"]
    second_ticket = transport.lead_repair_ticket(s["project"], s["version"], second)
    assert second_ticket != first_ticket
    s["partial"] = False
    if parent == "forged_raw":
        with pytest.raises(ValueError, match="actual paid original reply"):
            s["provider"].repair_lead(second, second_ticket)
        assert s["calls"] == ["lead", "repair_lead"]
    else:
        fixed = s["provider"].repair_lead(second, second_ticket)
        assert s["checked"](fixed)["assignments"] and s["calls"] == ["lead", "repair_lead", "repair_lead"]


def test_unmetered_valid_lead_repair_is_accepted_without_research_computation(scenario):
    s = scenario
    s["unmetered"] = True
    packet, ticket = s["prepare"]()
    raw = s["provider"].repair_lead(packet, ticket)
    assert s["checked"](raw)["assignments"]
    producer = dict(slot="repair_lead", ticket=ticket, wire_hash=seal(s["provider"]._messages(packet)))
    with closing(sqlite3.connect(s["path"])) as db, db:
        team_rejection.receive(db, s["version"], "lead", s["request_binding"], binding=packet["binding"],
                               raw=raw, producer=producer, status="accepted")
        assert team_rejection.replay(db, s["version"], "lead", s["request_binding"])["status"] == "accepted"
        assert team_dispatch._history(db, s["version"]) == []
    with s["workspace"].connection() as db:
        result, = db.execute("SELECT result FROM model_receipts WHERE request_key=?", (ticket,)).fetchone()
    assert json.loads(result)["usage"] is None and json.loads(result)["status"] == "returned"
    assert ResearchChain(s["workspace"]).read(s["chain"])["usage"]["compute_attempts"] == 0
