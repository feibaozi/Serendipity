"""Real jobs handler, durable worker, transport projection and reservation; replace HTTP only."""
import json
import pytest

from app.api import research_lab as api, research_role_transport as transport, research_team_round as review
from app.api import research_metadata_cycle as cycle, research_team_worker as worker
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_research_role_transport import chain
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from app.research_lab.planning import seal


@pytest.mark.parametrize("case", ["split", "same_role", "blocked", "multi", "budget", "bad_task", "late_lead", "late", "unknown"])
def test_bound_cycle_worker(e, monkeypatch, case):
    root = e.ws.root
    monkeypatch.setattr(api, "WORKSPACE_ROOT", root)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    monkeypatch.setattr(worker, "configured_route", lambda: ROUTE)
    question = "Compare metadata units."
    project = e.f.create(question, commit(e)["dataset_id"])
    _, _, version, path = review.context(root, project)
    chain(e, project, model_calls=4 if case == "budget" else 6)
    calls, request_ids = [], []
    raw = dict(initial_answer="Review the catalogue definitions.", minimum_delivery=question, assignments=[
        dict(task_ref="data-check", role="data", goal="Review source and label semantics.",
             completion_criteria="Retain both source and semantic limitations." if case == "multi" else "Cite the catalogue limitations.",
             refs=["dataset"], depends_on=["comparison"]),
        dict(task_ref="comparison", role="data" if case == "same_role" else "method",
             goal="Review comparability.", completion_criteria="State supported and unsupported comparisons.",
             refs=["dataset"], depends_on=["data-check"])])
    def wire(route, messages, output, *, before_send, build_messages):
        slot = build_messages.__self__.purpose.split(":")[1]
        before_send()
        calls.append(slot)
        request_ids.append((slot, seal(messages)))
        if slot == "lead":
            reply = raw
        elif slot == "cycle":
            visible = json.loads(messages[1]["content"])
            assert visible == dict(question=question, assignments=raw["assignments"])
            if case == "unknown":
                raise TimeoutError()
            reply = (dict(action="blocked", missing_premise="Need recorded units.") if case == "blocked" else
                     dict(action="first_check", task_ref="missing" if case == "bad_task" else "data-check",
                          reason="Read registered scope first."))
        elif slot == "summary":
            reply = answer(json.loads(messages[1]["content"])["evidence"], "stop_round")
        else:
            assert slot in ("data","method") and "ask_data" not in messages[0]["content"]
            reply = sample_reply(slot, "dataset")
        return dict(content=json.dumps(reply), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))
    monkeypatch.setattr(transport.model_channel, "send_once", wire)
    if case == "split":
        original = transport._Provider.adjudicate
        def guarded(self, ticket, packet):
            with pytest.raises(ValueError, match="projection changed"):
                original(self, ticket, dict(packet, materials={"foreign":"out of scope"}))
            with pytest.raises(ValueError, match="bound cycle"):
                original(self, "foreign", packet)
            assert calls == ["lead"]
            return original(self, ticket, packet)
        monkeypatch.setattr(transport._Provider, "adjudicate", guarded)
    if case in ("late","late_lead"):
        name = "adjudicate" if case == "late" else "lead"
        original = getattr(transport._Provider, name)
        def interrupted(self, *args):
            original(self, *args)
            raise TimeoutError("durable model receipt, local inbox interrupted")
        monkeypatch.setattr(transport._Provider, name, interrupted)
    args = (project, api.TeamReviewStart(review_version=version, allow_role_projection=True))
    factory = api.team_review_provider(project)
    api.queue_team_job(*args, provider=factory)
    assert worker.consume_one(root)
    if case in ("late","late_lead"):
        assert worker.consume_one(root)
    job, = worker.jobs(root, project)
    rows = cycle.saved(path, project, version)
    assert rows[0]["event"]["raw"] == raw
    if case in ("late", "late_lead", "split", "same_role", "multi"):
        expected = ["lead", "cycle", "data", "data" if case == "same_role" else "method", "summary"]
        assert job.state == "completed" and calls == expected
        assert job.decision["minimum_delivery"] == question
        assert rows[1]["event"]["result"]["pending"] == [raw["assignments"][1]]
    elif case == "unknown":
        assert job.state == "needs_reconciliation" and len(rows) == 1 and calls == ["lead","cycle"]
    else:
        assert job.state == "blocked" and calls == (["lead"] if case == "budget" else ["lead","cycle"])
        assert {"budget":"额度","blocked":"Need recorded units.","bad_task":"回执"}[case] in job.reason
    api.queue_team_job(*args, provider=factory)
    assert not worker.consume_one(root)
    assert len(set(request_ids)) == len(request_ids) and len(calls) <= 6
