"""Independent checks of tool provenance at the final lead evidence boundary."""
from contextlib import closing
import json
import sqlite3

import pytest

from app.api import research_team_round as rounds
from app.api import research_team_worker as worker
from app.research_lab import intraday_catalogue, team_consultation as peer
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from test_team_tool_dependency import tool_read, checkpoint
from test_research_lab_dialogue_u2 import env


def test_failed_parent_does_not_hide_its_returned_helpers_stale_tool_scope(tool_read, monkeypatch):
    root, path, version, data, method, original, tool_ref, sources = tool_read
    with closing(sqlite3.connect(path)) as db, db:
        checkpoint(db, version, data, original, tool_ref)
        resumed = dispatch.dispatch(db, version, data)
        request = peer.submit_task(db, version, resumed["binding"], dict(
            role="observer", question="实际目录核查说明了什么？", decision_use="决定后续覆盖核查。",
            refs=[tool_ref], continuation=None))
        helper = dispatch.dispatch(db, version, request["task_id"])
        dispatch.collect(db, version, request["task_id"], binding=helper["binding"],
                         reply=dict(status="supported", finding="目录支持行业身份，覆盖仍未知。", refs=[tool_ref]))
        parent = dispatch.dispatch(db, version, data)
        dispatch.collect(db, version, data, binding=parent["binding"], error="Known role contract failure.")
        packet = summary.preview(db, version)
        assert packet["peer_assistance"][0]["state"] == "returned"
        assert packet["peer_assistance"][0]["reply"]["refs"] == [tool_ref]
        assert not any(tool_ref in item.get("material_scope", {}).get("materials", {}) for item in packet["items"])
    preview = intraday_catalogue.preview
    monkeypatch.setattr(intraday_catalogue, "preview", lambda *args, **kwargs:
                        dict(preview(*args, **kwargs), source_version="a" * 64))
    with pytest.raises(ValueError, match="directory changed"):
        rounds.verify_summary_tools(root, "fixed-project", version, "fixed-chain", packet)


def test_confirmed_tool_discovery_is_read_only_and_unknown_does_not_wake(tool_read, monkeypatch):
    root, path, version, data, method, original, tool_ref, sources = tool_read
    monkeypatch.setattr(worker, "_binding", lambda *args: dict(chain_id="fixed-chain", owner="fixed-owner"))
    monkeypatch.setattr(worker, "_known", lambda *args: dict(
        tool_request=dict(op="lookup_industry_index", query="801780.SI")))
    expected_result = json.loads(sources[tool_ref]["value"])
    seen = []
    confirmed = False

    def known(provider, role, packet, turn, result):
        seen.append((role, packet["task_id"], packet["binding"], turn, result))
        return dict(task_progress={}) if confirmed else None

    def no_send(*args, **kwargs):
        raise AssertionError("read-only discovery acquired send capability")

    monkeypatch.setattr(worker._Provider, "known_tool_reply", known)
    monkeypatch.setattr(worker._Provider, "_call", no_send)
    row = dict(project_id="fixed-project", review_version=version)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        before = list(db.iterdump())
        assert list(worker._confirmed_tool_tickets(db, root, row)) == []
        confirmed = True
        ticket, = worker._confirmed_tool_tickets(db, root, row)
        assert ticket and list(worker._confirmed_tool_tickets(db, root, row)) == [ticket]
        assert list(db.iterdump()) == before
        assert dispatch.status(db, version)["tasks"][data]["state"] == "dispatched"
    assert seen == [("data", data, original["binding"], 0, expected_result)] * 3
