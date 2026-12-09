from contextlib import closing
import getpass
import json
import os
import sqlite3

import pytest

from app.api import research_feedback_receipts as receipts, research_feedback_transport as transport
from app.api import research_team_round as review, research_team_worker as worker
from app.api.research_role_transport import _Wire
from app.research_lab import team_dispatch as dispatch, team_workspace
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.model_access import ModelAccess
from app.research_lab.model_access import estimate
from app.research_lab.model_channel import configured_route
from app.research_lab.planning import canonical, seal
from test_research_lab_chain_budget import desc
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import inputs, sample_reply


@pytest.mark.parametrize("changes_meaning", [False, True])
def test_fixed_feedback_transport(desc, changes_meaning):
    flow, old, _, _, _ = desc
    root = flow.ws.root
    from app.research_lab.dialogue import read_dialogue
    question = "这批虚构门店资料，能否比较同店促销周与平常周？哪些只能描述覆盖、不能比较？"
    project = flow.create(question, read_dialogue(root, old)["dataset_id"])
    manager = ResearchChain(flow.ws)
    chain = manager.create(project, dict(model_calls=4, tokens=20000, cost_micros=100000,
        compute_attempts=0, rounds=1), confirmed_by=getpass.getuser(), ttl_seconds=600, mode="simulation")
    _, _, version, path = review.context(root, project)
    first = inputs()["first_reply"]
    for a in first["assignments"]:
        a["refs"] = ["dataset"]
    original = sample_reply("data", "wrong_ref")
    with closing(sqlite3.connect(path)) as db, db:
        start = dispatch.start(db, version, question=question,
            materials={"dataset": "Synthetic catalogue: coverage and total sales; no matched-store key confirmed."},
            first_reply=first)
        req = dispatch.dispatch(db, version, "data")
        failed = dispatch.collect(db, version, "data", binding=req["binding"],
                                  error="Unrecognized citation", rejected_reply=original)
        event = dispatch.feedback(db, version, "data", expected_head=failed["head"], binding=req["binding"],
                                  issue="comparable_store", kind="format", note="Correct citation only")
        independent = dispatch.dispatch(db, version, "display")
        dispatch.collect(db, version, "display", binding=independent["binding"], reply=sample_reply("display", "dataset"))

    def state():
        with closing(sqlite3.connect(path)) as db:
            return dispatch.status(db, version)

    scope = dict(project=project, version=version, chain_id=chain, round_number=1, role="data")
    reserve = dict(mode="simulation", reserve_tokens=5000, reserve_cost_micros=10000)
    fixed_sends = []
    frozen_wires = []

    def current_scope():
        return scope | dict(feedback=state()["feedback"][-1]["identity"])

    def permit():
        receipts.record(root, current_scope(), "permit", reserve)

    def advance():
        s = current_scope()
        job = state()["tasks"]["data"]
        supplied = receipts.read(root, dict(s, task_state=job["state"], revision=job.get("revision"),
            binding=job.get("binding"), work_id=job.get("work_id")))
        identifier = s.pop("feedback")
        return worker.advance_feedback(root, **s, feedback_id=identifier, **supplied)

    def send(stage, raw):
        s = current_scope()
        wire = transport.packet(root, s, stage)
        frozen_wires.append(dict(stage=stage, messages=wire, sha256=seal(wire)))
        model = ModelAccess(flow.ws, ROUTE, protocol=_Wire("feedback_" + stage, wire), chain_id=chain, round_number=1)
        grant = model.authorize(project, wire, approved_by=getpass.getuser(), max_calls=1,
            max_tokens=10000, max_cost_micros=10000, output_tokens=100)
        def reply(*args):
            fixed_sends.append(stage)
            return dict(content=canonical(raw), finish_reason="stop", usage=dict(prompt_tokens=20, completion_tokens=10))
        def deliver(g, expected=seal(wire)):
            return transport._deliver(root, s, stage, route=ROUTE, grant_id=g, expected_wire=expected,
                                      simulate=reply, repair=None, release=None)
        with pytest.raises(ValueError, match="changed wire"):
            deliver(grant, "foreign")
        return deliver(grant), deliver, grant, model, wire

    permit()
    assert advance()["state"] == "revision_claimed"
    corrected = sample_reply("data", "dataset")
    raw = sample_reply("data", "dataset")
    if changes_meaning:
        raw["limits"][0]["text"] = "The data proves a sales impact."
    outcome, repeat, grant, model, wire = send("specialist", raw)
    if changes_meaning:
        assert outcome == "needs_lead_review" and state()["tasks"]["data"]["state"] == "failed"
        assert state()["feedback"][-1]["action"] == "replan"
        permit()
        with closing(sqlite3.connect(path)) as db, db:
            book = team_workspace.view(db, start["notebook"])
            team_workspace.correct_source(db, start["notebook"], parent=book["head"], ref="dataset",
                value="Synthetic correction: a matched-store key exists, but coverage still needs review.",
                reason="Verified catalogue change")
        assert send("adjudication", dict(evidence_ref="dataset", reason="Review the changed key scope"))[0] == "receipt_recorded"
        assert advance()["state"] == "lead_recorded"
        permit()
        assert advance()["state"] == "revision_claimed"
        assert send("specialist", corrected)[0] == "receipt_recorded"
    else:
        assert outcome == repeat(grant) == "receipt_recorded"
        other = model.authorize(project, wire, approved_by=getpass.getuser(), max_calls=1,
            max_tokens=10000, max_cost_micros=10000, output_tokens=100)
        with pytest.raises(ValueError, match="already reserved"):
            repeat(other)
    assert advance()["state"] == "awaiting_targeted_review"
    assert state()["tasks"]["method"]["state"] == "waiting"
    assert send("review", dict(outcome="resolved", reason="Only this citation and catalogue scope were reviewed"))[0] == "receipt_recorded"
    assert advance()["state"] == "targeted_review_recorded"
    assert state()["tasks"]["display"]["binding"] == independent["binding"]
    assert fixed_sends == (["specialist", "adjudication", "specialist", "review"] if changes_meaning else ["specialist", "review"])
    assert manager.read(chain)["usage"]["model_calls"] == len(fixed_sends)
    if os.environ.get("SERENDIPITY_FREEZE_FEEDBACK_WIRE") == "1":
        route = configured_route()
        for item in frozen_wires:
            item["reserved_tokens"], item["reserved_micros"] = estimate(
                route, item["messages"], route["max_output"], build_messages=list)
        total = sum(item["reserved_micros"] for item in frozen_wires)
        assert len(frozen_wires) <= 4 and total <= 13_000_000
        public_route = {k: v for k, v in route.items() if k != "key_env"}
        document = dict(route=public_route, messages=frozen_wires, total_micros=total, external_allowed=False,
                        model_calls=4, rounds=1, cost_micros=13_000_000, compute_attempts=0)
        output = root.parent.parent / ("wire-replan.json" if changes_meaning else "wire-correction.json")
        with output.open("x", encoding="utf-8") as file:
            json.dump(dict(fingerprint=seal(document), document=document), file, indent=2, ensure_ascii=False)
        if changes_meaning:
            with (output.parent / "wire-first.json").open("x", encoding="utf-8") as file:
                json.dump(frozen_wires[0]["messages"], file, indent=2, ensure_ascii=False)
