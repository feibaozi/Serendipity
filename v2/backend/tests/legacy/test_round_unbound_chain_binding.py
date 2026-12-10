import json

import pytest

from test_research_lab_dialogue_u2 import env
from app.research_lab import chain_budget
from app.research_lab.planning import canonical, seal


def make_chain(e, project):
    return chain_budget.ResearchChain(e.ws).create(
        project, dict(model_calls=2, tokens=1000, cost_micros=1000,
                      compute_attempts=0, rounds=2),
        confirmed_by="fixture-owner", ttl_seconds=600, mode="simulation")


def test_unbound_chain_is_project_scoped_and_does_not_authorize_execution(env):
    first = env.f.create("先确认研究对象。")
    second = env.f.create("先确认研究对象。")
    before = chain_budget.project_status(env.ws.root, first)
    assert before["scope_hash"] == seal(dict(project_id=first, question="先确认研究对象。",
                                            dataset_id=None, source=None))
    assert chain_budget.project_status(env.ws.root, second)["scope_hash"] != before["scope_hash"]
    chain = make_chain(env, first)
    state = chain_budget.project_status(env.ws.root, first)
    assert state["chain"]["chain_id"] == chain
    assert not state["chain"]["authorized_to_execute"]
    assert not state["chain"]["external_allowed"]
    assert "scope_changed" not in state["chain"]["resume_blockers"]
    chain_budget.check_binding(env.ws.root, first, chain, 1)
    assert not env.calls


def test_later_source_binding_invalidates_the_unbound_chain(env):
    project = env.f.create("核实资料。")
    chain = make_chain(env, project)
    selected = env.d["dataset_id"]
    session = env.f.read(project)
    session["dataset_id"] = selected
    env.f._save(session)
    assert "scope_changed" in chain_budget.project_status(env.ws.root, project)["chain"]["resume_blockers"]
    with env.ws.connection(readonly=True) as db:
        document = chain_budget._document(db, chain)
        assert chain_budget._gate(db, document, project, 1) == "scope_changed"


def test_unbound_project_owner_is_still_required(env):
    project = env.f.create("核实资料。")
    env.monkeypatch.setattr(chain_budget.getpass, "getuser", lambda: "another-owner")
    with pytest.raises(PermissionError, match="ownership"):
        chain_budget.project_status(env.ws.root, project)
    with pytest.raises(PermissionError, match="ownership"):
        chain_budget.ResearchChain(env.ws).create(project,
            dict(model_calls=0, tokens=0, cost_micros=0, compute_attempts=0, rounds=0),
            confirmed_by="another-owner", ttl_seconds=600, mode="simulation")


def test_bound_source_still_requires_its_original_registered_document(env):
    project = env.f.create("已选来源。", env.d["dataset_id"])
    make_chain(env, project)
    session = env.f.read(project)
    with env.ws.connection() as db:
        row = db.execute("SELECT document FROM flow_sources WHERE dataset_id=?",
                         (session["dataset_id"],)).fetchone()
        source = json.loads(row["document"])
        source["available_time"] = "changed"
        db.execute("UPDATE flow_sources SET document=? WHERE dataset_id=?",
                   (canonical(source), session["dataset_id"]))
    assert "scope_changed" in chain_budget.project_status(env.ws.root, project)["chain"]["resume_blockers"]
    with env.ws.connection() as db:
        db.execute("DELETE FROM flow_sources WHERE dataset_id=?", (session["dataset_id"],))
    with pytest.raises(ValueError, match="registered source required"):
        chain_budget.project_status(env.ws.root, project)

