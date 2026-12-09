"""Current writes retire per-submission owner approval; sealed decoders stay explicit."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs, RetiredReviewDependency, DEPENDENCY_PROTOCOL
from app.research_lab import team_owner_work as owner, team_dispatch as dispatch
from app.research_lab import team_work_assignment as assignment
from test_team_lead_owner_work import prepared, paid, decision
from test_team_work_assignment_contract import contract


def test_new_owner_schema_and_instruction_only_offer_peer_reply_dependencies(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, "v", work_id)
        assert "dependency_protocol" not in packet
        assert "review_dependencies" not in str(packet["schema"])
        assert "review_dependencies" not in packet["instruction"]
        assert "depends_on" in packet["instruction"]


def test_new_submission_cannot_inject_retired_field_even_empty(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, "v", work_id)
        raw = decision()
        raw["assignments"][0]["review_dependencies"] = []
        result = owner.receive(db, "v", work_id, step_binding=packet["binding"],
                              raw=dict(business_decision=raw), producer=paid(packet))
        assert result["state"] == "rejected"
        known = owner.require_known_result(db, "v", work_id, packet["binding"])
        assert known["safe_errors"] == dict(issues=[dict(
            path=["business_decision", "assignments", 0, "review_dependencies"],
            rule="retired_review_dependency")])
        assert not dispatch.status(db, "v")["tasks"]


def test_peer_dependencies_compile_without_owner_review_gate():
    raw = decision()
    first = deepcopy(raw["assignments"][0])
    raw["assignments"] = [dict(first, task_ref="a"),
                          dict(first, task_ref="b", depends_on=["a"])]
    compiled = compile_jobs("核对资料。", raw, review_version="v", allowed_refs={"catalog": "metadata"})
    a, b = compiled["assignments"]
    assert b["depends_on"] == [a["task_id"]]
    assert "review_dependencies" not in b
    raw["assignments"][1]["review_dependencies"] = ["a"]
    with pytest.raises(RetiredReviewDependency):
        compile_jobs("核对资料。", raw, review_version="v", allowed_refs={"catalog": "metadata"})


def test_explicit_historical_compiler_does_not_relax_confirmed_rounds():
    raw = decision()
    raw["assignments"][0]["review_dependencies"] = []
    legacy = compile_jobs("核对资料。", raw, review_version="v",
                          allowed_refs={"catalog": "metadata"}, historical=True)
    assert legacy["assignments"][0]["review_dependencies"] == []
    with pytest.raises(RetiredReviewDependency):
        compile_jobs("核对资料。", raw, review_version="v",
                     allowed_refs={"catalog": "metadata", "intent_confirmation": "{}"}, historical=True)


def test_old_frozen_owner_packet_can_be_decoded_but_not_republished(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        work_id, _, _, _ = prepared(db)
        packet = owner.prepare(db, "v", work_id)
        frozen = dict(packet, dependency_protocol=DEPENDENCY_PROTOCOL)
        raw = decision()
        raw["assignments"][0]["review_dependencies"] = []
        kind, value = owner._parse(frozen, dict(business_decision=raw))
        assert kind == "business_decision"
        assert value["assignments"][0]["review_dependencies"] == []
        with pytest.raises(RetiredReviewDependency):
            compile_jobs(frozen["question"], value, review_version="v", allowed_refs=frozen["materials"])


def test_followup_writes_reject_review_dependency_and_legacy_decode_is_explicit():
    packet, raw, scope = contract()
    raw["tasks"][0]["review_dependencies"] = []
    with pytest.raises(RetiredReviewDependency):
        assignment.parse_decision(raw)
    decoded = assignment.parse_decision(raw, historical=True)
    assert decoded["tasks"][0]["review_dependencies"] == []
    with pytest.raises(RetiredReviewDependency):
        assignment.plan("v", packet, raw, scope, dict(tasks={}))


def test_true_team_capabilities_select_policy_without_a_fake_dataset():
    import json
    from app.api.research_metadata_jobs import effective_dispatch_policy, RESEARCH_CONTINUATION_POLICY
    material = dict(dispatch_policy=RESEARCH_CONTINUATION_POLICY, role_design=True,
                    authorized_to_execute=False)
    assert effective_dispatch_policy({"team_capabilities": json.dumps(material)}) == RESEARCH_CONTINUATION_POLICY
    assert effective_dispatch_policy({}) is None
    for field, value in [("role_design", False), ("role_design", 1),
                         ("authorized_to_execute", True), ("authorized_to_execute", 0),
                         ("dispatch_policy", "different")]:
        changed = dict(material, **{field: value})
        with pytest.raises(ValueError, match="invalid team capabilities"):
            effective_dispatch_policy({"team_capabilities": json.dumps(changed)})
    for value in [dict(material), "{bad json", json.dumps({**material, "extra": True}),
                  json.dumps({key: val for key, val in material.items() if key != "role_design"})]:
        with pytest.raises(ValueError, match="team capabilities"):
            effective_dispatch_policy({"team_capabilities": value})


def test_current_lead_schema_is_frozen_after_its_material_protocol_is_set(tmp_path):
    import json
    from app.api.research_team_round import lead_request
    from app.research_lab.planning import seal
    from app.api.research_metadata_jobs import RESEARCH_CONTINUATION_POLICY

    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        question = "核对资料范围。"
        materials = dict(team_capabilities=json.dumps(dict(
            dispatch_policy=RESEARCH_CONTINUATION_POLICY, role_design=True,
            authorized_to_execute=False)))
        bare = lead_request(question, materials, "v")
        dispatch.bootstrap(db, "v", project="fixture", question=question, materials=materials,
            lead_request_binding=seal(bare), authorization_binding=seal(["fixed-authorization"]))
        first = dispatch._history(db, "v")[0]
        work_id = owner.ensure(db, "v", "fixture",
            dict(stage="lead", request_binding=seal(bare)),
            dict(stage="lead", prepare_binding=first["binding"]))
        packet = owner.prepare(db, "v", work_id)
        assert packet["task_material_protocol"] == assignment.TASK_MATERIAL_PROTOCOL
        assert "dependency_protocol" not in packet
        assert owner.require_step(db, "v", packet, current=True) == packet



