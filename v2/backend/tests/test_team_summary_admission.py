import json
from contextlib import closing
import sqlite3

from jsonschema import Draft202012Validator
import pytest

from app.research_lab import team_dispatch_summary as summary
from app.research_lab.planning import canonical, seal
from test_team_dispatch_summary import answer, complete


@pytest.mark.parametrize("step,valid", [("wait_material", False), ("prepare_plan", True), ("stop_round", True)])
def test_admitted_round_schema_and_guard_agree(step, valid):
    spec = dict(schema="team_description_spec_v1", question="Describe the registered scope.",
                source_ref="source", registration_ref="registration", admission_ref="admission")
    packet = dict(question=spec["question"], items=[dict(role="data")], materials={
        "description_spec": canonical(dict(spec=spec, binding=seal(spec)))})
    raw = dict(items=[dict(role="data", outcome="adopt", reason="Metadata only.", basis="Registered.")],
               next_step=step, reason="No statistics have been generated.")
    parsed = summary.Summary.model_validate(raw)
    assert Draft202012Validator(summary.output_schema(packet)).is_valid(raw) == valid
    if valid:
        summary.validate_admission_choice(packet, parsed)
    else:
        with pytest.raises(ValueError, match="uncomputed results"):
            summary.validate_admission_choice(packet, parsed)
    bad = json.loads(packet["materials"]["description_spec"])
    bad["spec"]["source_ref"] = "wrong"
    packet["materials"]["description_spec"] = canonical(bad)
    with pytest.raises(ValueError, match="invalid fixed"):
        summary.output_schema(packet)


@pytest.mark.parametrize("roles,outcome,valid", [
    (["data", "method"], "adopt", True),
    (["method", "data"], "adopt", True),
    (["data", "method", "admission"], "adopt", False),
    (["data", "admission"], "adopt", False),
    (["data", "data"], "adopt", False),
    (["method"], "adopt", False),
    (["data", "method"], "maintain", False),
])
def test_role_schema_and_fixed_handoff(roles, outcome, valid):
    spec = dict(schema="team_description_spec_v1", question="Registered scope",
                source_ref="source", registration_ref="registration", admission_ref="admission")
    packet = dict(question=spec["question"], items=[dict(role=r) for r in ("data", "method")],
                  materials={"description_spec": canonical(dict(spec=spec, binding=seal(spec)))})
    raw = dict(next_step="prepare_plan", reason="Based on the registered specification.",
               items=[dict(role=r, outcome=outcome if r=="data" else "adopt",
                           reason="Planning evidence only.", basis="Registration.") for r in roles])
    assert Draft202012Validator(summary.output_schema(packet)).is_valid(raw) == valid


def test_real_missing_rows_can_still_wait_without_admission():
    with closing(sqlite3.connect(":memory:")) as db, db:
        complete(db)
        packet = summary.preview(db, "p")
        raw = answer(packet, "wait_material")
        assert Draft202012Validator(summary.output_schema(packet)).is_valid(raw)
        assert summary.submit(db, "p", binding=packet["binding"], reply=raw)["state"] == "summarized"
