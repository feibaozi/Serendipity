"""A saved owner reply can be applied after expiry without fresh transport."""
from contextlib import closing
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_role_transport as transport, research_team_worker as worker
from app.research_lab import chain_budget, team_dispatch, team_owner_work
from app.research_lab.model_access import ModelAccess
from test_team_lead_owner_transport import decision, env, initial_owner, lead_start


def test_unpaid_owner_lookup_has_no_historical_wire_to_project(initial_owner, monkeypatch):
    s = initial_owner

    def forbidden(*args, **kwargs):
        pytest.fail('unreserved owner ticket must skip historical wire reconstruction')

    monkeypatch.setattr(transport, '_owner_work_projection', forbidden)
    assert s['provider'].known_owner_work(s['packet'], team_owner_work.ticket(s['packet'])) is None
    assert s['calls'] == []


def test_expired_scan_skips_unpaid_owner_before_projecting_history(initial_owner, monkeypatch):
    s = initial_owner
    job = worker.enqueue(s['root'], s['project'], s['version'], lambda **kwargs: s['provider'])
    row, = worker._rows(s['root'], 'job_id=?', (job.job_id,))
    chain = chain_budget.project_status(s['root'], s['project'])['chain']

    def forbidden(*args, **kwargs):
        pytest.fail('an unpaid owner has no original reply to reconstruct')

    monkeypatch.setattr(transport._Provider, 'known_owner_work', forbidden)
    _, receipts = worker._expired_owner_receipts(s['root'], row, chain)
    assert receipts == []
    assert s['calls'] == []


@pytest.mark.parametrize("scope_state", ["unchanged", "user_stopped", "source_changed"])
def test_worker_recovers_returned_owner_only_after_technical_expiry(initial_owner, monkeypatch, scope_state):
    s = initial_owner
    root, project, version = s["root"], s["project"], s["version"]
    packet = s["packet"]
    reply = decision(packet)
    job = worker.enqueue(root, project, version, lambda **kwargs: s["provider"])
    row, = worker._rows(root, "job_id=?", (job.job_id,))
    worker._mark(root, row, "needs_reconciliation", "begin", "outstanding_owner_work_receipt")

    ticket = team_owner_work.ticket(packet)
    s["outputs"].append(reply)
    assert s["provider"].owner_work(packet, ticket) == reply
    assert s["calls"] == ["owner_work"]
    if scope_state == "user_stopped":
        chain_budget.ResearchChain(s["workspace"]).stop(s["chain"], "user_stop", "显式停止")
    elif scope_state == "source_changed":
        with s["workspace"].connection() as db, db:
            dataset_id, document = db.execute("SELECT dataset_id,document FROM flow_sources").fetchone()
            source = json.loads(document)
            source["external_allowed"] = not source["external_allowed"]
            db.execute("UPDATE flow_sources SET document=? WHERE dataset_id=?", (json.dumps(source), dataset_id))
    expires_at = chain_budget.project_status(root, project)["chain"]["expires_at"]
    monkeypatch.setattr(chain_budget, "time", SimpleNamespace(time=lambda: expires_at + 1))

    def deny_new_transport(*args, **kwargs):
        pytest.fail("historical owner intake attempted new transport")

    monkeypatch.setattr(ModelAccess, "authorize", deny_new_transport)
    monkeypatch.setattr(ModelAccess, "invoke", deny_new_transport)
    monkeypatch.setattr(transport.model_channel, "send_once", deny_new_transport)

    def metadata():
        with s["workspace"].connection(readonly=True) as db:
            return list(db.iterdump())

    def journal():
        with closing(sqlite3.connect(s["path"].as_uri() + "?mode=ro", uri=True)) as db:
            state = team_owner_work.replay(db, version, s["wid"])
            return state, team_dispatch.status(db, version)

    before = metadata()
    assert journal()[0]["state"] == "claimed"
    assert worker.consume_one(root) is (scope_state == "unchanged")
    state, dispatch = journal()
    current, = worker.jobs(root, project)
    if scope_state != "unchanged":
        assert state["state"] == "claimed"
        assert current.state == "needs_reconciliation"
        assert dispatch["phase"] == "preparing"
    else:
        step, = state["steps"]
        assert step["ticket"] == ticket and step["raw"] == reply and step["status"] == "accepted"
        task, = dispatch["tasks"].values()
        assert task["state"] == "ready"
        assert current.state == "waiting" and current.reason == "team_model_authorization_expired"
    assert not worker.consume_one(root)
    assert journal() == (state, dispatch)
    assert metadata() == before
