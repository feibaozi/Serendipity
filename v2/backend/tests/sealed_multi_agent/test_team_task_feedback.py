from contextlib import closing
import getpass
import sqlite3

import pytest

from app.api import research_feedback_receipts as receipts, research_feedback_transport as transport
from app.api import research_team_round as review, research_team_worker as worker
from app.api.research_metadata_jobs import compile_jobs
from app.api.research_role_transport import _Wire
from app.research_lab import team_dispatch as dispatch
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.model_access import ModelAccess
from app.research_lab.planning import canonical, seal
from test_research_lab_chain_budget import desc
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch import sample_reply


def test_same_role_feedback_tickets_and_receipts_stay_on_their_tasks(desc):
    flow, project, *_ = desc
    root = flow.ws.root
    chain = ResearchChain(flow.ws).create(
        project, dict(model_calls=8, tokens=1000000, cost_micros=100000000, compute_attempts=0, rounds=1),
        confirmed_by=getpass.getuser(), ttl_seconds=600, mode="simulation")
    question, materials, version, path = review.context(root, project)
    raw = dict(initial_answer="Check both catalogue limitations.", minimum_delivery=question,
               assignments=[dict(task_ref=ref, role="data", goal="Review the catalogue.",
                                 completion_criteria="Cite the observed metadata and limits.",
                                 refs=["dataset"], depends_on=[]) for ref in ("first", "second")])
    first = compile_jobs(question, raw, review_version=version, allowed_refs=materials)
    with closing(sqlite3.connect(path)) as db, db:
        state = dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        identities = list(state["tasks"])
        for task_id in identities:
            request = dispatch.dispatch(db, version, task_id)
            state = dispatch.collect(db, version, task_id, binding=request["binding"],
                                     error="Unrecognized citation", rejected_reply=sample_reply("data", "wrong_ref"))
            dispatch.feedback(db, version, task_id, expected_head=state["head"], binding=request["binding"],
                              issue="catalogue", kind="format", note="Correct the citation key.")

    def state():
        with closing(sqlite3.connect(path)) as db:
            return dispatch.status(db, version)

    def query(task_id):
        current = state()
        task = current["tasks"][task_id]
        event = next(event for event in reversed(current["feedback"]) if event["task_id"] == task_id)
        return dict(project=project, version=version, chain_id=chain, round_number=1,
                    task_id=task_id, role="data", feedback=event["identity"],
                    task_state=task["state"], revision=task.get("revision"),
                    binding=task.get("binding"), work_id=task.get("work_id"))

    def advance(task_id):
        current = query(task_id)
        supplied = receipts.read(root, current)
        return worker.advance_feedback(root, project, version, task_id, current["feedback"],
                                       chain_id=chain, round_number=1, **supplied)

    sends = []

    def deliver(task_id, stage, raw):
        current = query(task_id)
        wire = transport.packet(root, current, stage)
        model = ModelAccess(flow.ws, ROUTE, protocol=_Wire("feedback_" + stage, wire),
                            chain_id=chain, round_number=1)
        grant = model.authorize(project, wire, approved_by=getpass.getuser(), max_calls=1,
                                max_tokens=100000, max_cost_micros=1000000, output_tokens=100)

        def fixed(*args):
            sends.append((task_id, stage))
            return dict(content=canonical(raw), finish_reason="stop",
                        usage=dict(prompt_tokens=20, completion_tokens=10))

        return transport._deliver(root, current, stage, route=ROUTE, grant_id=grant,
                                  expected_wire=seal(wire), simulate=fixed, repair=None, release=None)

    first_task, second_task = identities
    reservation = dict(mode="simulation", reserve_tokens=100, reserve_cost_micros=0)
    for task_id in identities:
        receipts.record(root, query(task_id), "permit", reservation)
    with pytest.raises(ValueError, match="role differs"):
        receipts.record(root, query(first_task) | dict(role="method"), "permit", reservation)
    with pytest.raises(ValueError, match="changed feedback event"):
        transport.packet(root, query(first_task) | dict(task_id=second_task), "specialist")
    assert advance(first_task)["state"] == "revision_claimed"
    assert state()["tasks"][second_task]["state"] == "ready"
    assert advance(second_task)["state"] == "revision_claimed"
    assert transport.request_key(query(first_task), "specialist") != transport.request_key(
        query(second_task), "specialist")
    assert deliver(first_task, "specialist", sample_reply("data", "dataset")) == "receipt_recorded"
    assert "specialist" in receipts.read(root, query(first_task))
    assert "specialist" not in receipts.read(root, query(second_task))
    assert advance(first_task)["state"] == "awaiting_targeted_review"
    assert state()["tasks"][second_task]["state"] == "dispatched"
    assert deliver(first_task, "review", dict(outcome="resolved", reason="The citation is valid.")) == "receipt_recorded"
    assert advance(first_task)["state"] == "targeted_review_recorded"
    assert deliver(second_task, "specialist", sample_reply("data", "dataset")) == "receipt_recorded"
    assert advance(second_task)["state"] == "awaiting_targeted_review"
    assert state()["tasks"][first_task]["feedback_review"]["outcome"] == "resolved"
    assert state()["tasks"][second_task].get("feedback_review") is None
    assert sends == [(first_task, "specialist"), (first_task, "review"), (second_task, "specialist")]
