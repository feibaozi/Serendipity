"""Trusted intake records exact owner intent without changing research work."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_team_round as rounds, research_team_worker as worker
from app.research_lab import chain_budget, specialist_rounds, team_dispatch, team_dispatch_summary, team_disposition
from app.research_lab import team_owner_work, team_summary_work, team_user_clarification as clarification
from app.research_lab.planning import canonical
from team_primary_fixture import current_primary
from test_research_lab_dialogue_u2 import env
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from test_team_lead_owner_work import paid


QUESTION = "Should individual issues or the market be the observation unit?"


@pytest.fixture
def approved_question(env):
    root = env.ws.root
    project = env.f.create("What does excess turnover establish?", env.d["dataset_id"])
    chain_id = chain_budget.ResearchChain(env.ws).create(project, chain_budget.TEAM_OBSERVATION_LIMITS,
        confirmed_by="fixture-owner", ttl_seconds=600, mode="live", team_authorization="b" * 64)
    question, materials, version, path = rounds.context(root, project)
    first = dict(initial_answer="The observation unit needs confirmation.", minimum_delivery="Evidence and limits.",
        assignments=[dict(task_ref="units", role="clarification", goal="Identify the unresolved unit.",
            completion_criteria="A single concrete question.", refs=["dataset"], depends_on=[])])
    with closing(sqlite3.connect(path)) as db, db:
        current_primary(db, version, question=question, materials=materials, decision=first, project=project)
        task_id, = team_dispatch.status(db, version)["task_order"]
        request = team_dispatch.dispatch(db, version, task_id)
        clarification_reply = sample_reply("clarification", "dataset")
        clarification_reply["ambiguity"] = dict(readings=["issuer", "market"], boundary_example="Different denominators.",
                                                  question=QUESTION)
        team_dispatch.collect(db, version, task_id, binding=request["binding"], reply=clarification_reply)
        selected = team_summary_work.select_episode(db, version, project)
        owner_id = team_owner_work.ensure(db, version, project, selected["stage_origin"], selected["activation"])
        packet = team_owner_work.prepare(db, version, owner_id)
        raw = answer(packet["current_business_request"]["evidence"], "ask_user")
        state = team_owner_work.receive(db, version, owner_id, step_binding=packet["binding"],
                                        raw=dict(business_decision=raw), producer=paid(packet))
        assert state["state"] == "completed"
        saved = team_dispatch_summary._saved(db, version)
        decision = team_disposition.record_summary(db, project, version, dict(receipt=saved["binding"], **saved["event"]))
    job = worker.enqueue(root, project, version, lambda **kwargs: SimpleNamespace(chain=chain_id))
    row, = worker._rows(root, "job_id=?", (job.job_id,))
    worker._mark(root, row, "completed", "plan", decision=decision)
    scope = clarification.scope(root, project, version, job.job_id, saved["binding"], task_id)
    document = dict(kind="user_research_clarification", source_kind="manual_developer_transcription",
        source_message_id="owner-message-1", owner="fixture-owner", scope=scope, answer="Analyze each separately.",
        confirmed_projection="same_review_research_intent", authorized_to_execute=False)
    return root, project, version, path, document


def record(root, project, version, document):
    evidence_bytes = canonical(document).encode("utf-8")
    return clarification._record_confirmed(root, project, version, evidence_bytes=evidence_bytes,
                                            evidence_sha256=sha256(evidence_bytes).hexdigest())


def test_confirmed_answer_is_append_only_and_exactly_projected(approved_question):
    root, project, version, path, document = approved_question
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        dispatch_prefix = team_dispatch._history(db, version)
        saved = team_dispatch_summary._saved(db, version)
    meta_before = (root / "metadata.sqlite").read_bytes()
    job_before = (root / "team-jobs.sqlite").read_bytes()
    binding = record(root, project, version, document)
    assert record(root, project, version, document) == binding
    assert record(root, project, version, dict(document, source_message_id="duplicate-confirmation")) == binding
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert clarification.bindings(db, project, version) == [binding]
        expected = dict(kind="user_research_clarification", question=QUESTION, answer=document["answer"])
        projection = dict(ref="user_clarification:" + binding, source_version=binding, value=canonical(expected))
        assert clarification.require_projection(db, project, version, binding) == projection
        assert clarification.require_evidence(db, project, version, binding) == dict(
            binding=binding, scope=document["scope"], projection=projection)
        assert team_dispatch._history(db, version) == dispatch_prefix
        assert team_dispatch_summary._saved(db, version) == saved
        with pytest.raises(ValueError, match="exact confirmed"):
            clarification.require_projection(db, project, version, "0" * 64)
    assert (root / "metadata.sqlite").read_bytes() == meta_before
    assert (root / "team-jobs.sqlite").read_bytes() == job_before


def test_confirmed_scope_is_proved_once_per_owned_read_snapshot(approved_question, monkeypatch):
    root, project, version, path, document = approved_question
    binding = record(root, project, version, document)
    checked = []
    original_scope = clarification._scope

    def count_scope(*args):
        checked.append(args[1:])
        return original_scope(*args)

    monkeypatch.setattr(clarification, '_scope', count_scope)
    with specialist_rounds.read_snapshot(path) as db:
        first = clarification.require_evidence(db, project, version, binding)
        first['scope']['question'] = 'Changed by caller.'
        assert clarification.require_evidence(db, project, version, binding)['scope']['question'] == QUESTION
        assert len(checked) == 1
        with pytest.raises(ValueError, match='exact confirmed'):
            clarification.require_evidence(db, 'other-project', version, binding)
    with specialist_rounds.read_snapshot(path) as db:
        assert clarification.require_evidence(db, project, version, binding)['scope']['question'] == QUESTION
        assert len(checked) == 2


def test_issued_summary_proof_is_reused_without_skipping_current_check(approved_question, monkeypatch):
    _, _, version, path, document = approved_question
    with specialist_rounds.read_snapshot(path) as db:
        saved = team_dispatch_summary._saved(db, version, receipt=document['scope']['previous_summary_receipt'])
        issued = saved['event']['issued_binding']
    checked = []
    original_proof = team_dispatch_summary._issued_proof

    def count_proof(db, version, row):
        checked.append(row['binding'])
        return original_proof(db, version, row)

    monkeypatch.setattr(team_dispatch_summary, '_issued_proof', count_proof)
    with specialist_rounds.read_snapshot(path) as db:
        first = team_dispatch_summary.require_issued(db, version, issued)
        first['event']['eligible'] = 'mutated by caller'
        assert team_dispatch_summary.require_issued(db, version, issued)['event']['eligible'] is True
        assert checked == [issued]
        monkeypatch.setattr(team_dispatch_summary, 'facts', lambda *args: {'eligible': False})
        with pytest.raises(ValueError, match='no longer current'):
            team_dispatch_summary.require_issued(db, version, issued, current=True)
        assert checked == [issued]
    with specialist_rounds.read_snapshot(path) as db:
        with pytest.raises(ValueError, match='no exact issued'):
            team_dispatch_summary.require_issued(db, version, '0' * 64)
        assert team_dispatch_summary.require_issued(db, version, issued)['event']['eligible'] is True
        assert checked == [issued, issued]


def test_unreviewed_or_misbound_answer_never_creates_a_clarification(approved_question):
    root, project, version, path, document = approved_question
    bad = [
        (dict(document, scope=dict(document["scope"], question="Unadopted question?")), "actual adopted"),
        (dict(document, scope=dict(document["scope"], job_id="0" * 64)), "original persisted"),
        (dict(document, scope=dict(document["scope"], work_id="0" * 64)), "actual adopted"),
        (dict(document, owner="different-operator"), "current project owner"),
        (dict(document, answer=r"C:\unreviewed\raw.csv"), "reviewed plain intent"),
        (dict(document, answer='["symbol","open",0.25]'), "reviewed plain intent"),
        (dict(document, confirmed_projection="local_only"), "same_review_research_intent"),
        (dict(document, authorized_to_execute=True), "literal_error"),
    ]
    for changed, message in bad:
        with pytest.raises((ValueError, PermissionError), match=message):
            record(root, project, version, changed)
    with pytest.raises(ValueError, match="source artifact changed"):
        clarification._record_confirmed(root, project, version, evidence_bytes=b"{}",
                                        evidence_sha256="0" * 64)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert clarification.bindings(db, project, version) == []
    binding = record(root, project, version, document)
    with pytest.raises(ValueError, match="conflicting answer"):
        record(root, project, version, dict(document, source_message_id="later-message", answer="Analyze the market."))
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert clarification.bindings(db, project, version) == [binding]
        assert json.loads(clarification.require_projection(db, project, version, binding)["value"])["answer"] == document["answer"]


def test_normal_answer_does_not_partially_persist_if_dispatch_attachment_fails(approved_question, monkeypatch):
    root, project, version, path, document = approved_question
    scope = document['scope']

    def unavailable(*args):
        raise RuntimeError('Controlled interruption before dispatch attachment')

    with monkeypatch.context() as patch:
        patch.setattr(team_dispatch, 'record_user_clarification', unavailable)
        with pytest.raises(RuntimeError, match='Controlled interruption'):
            clarification.accept_owner_answer(root, project, version, scope['previous_summary_receipt'],
                                              scope['task_id'], document['answer'])
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        assert clarification.bindings(db, project, version) == []
        assert not any(row['event']['op'] == 'user_clarification' for row in team_dispatch._history(db, version))
    binding = clarification.accept_owner_answer(root, project, version, scope['previous_summary_receipt'],
                                                 scope['task_id'], document['answer'])
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        assert clarification.bindings(db, project, version) == [binding]
        assert team_dispatch._history(db, version)[-1]['event']['clarification_binding'] == binding
