"""The lead can inspect the exact evidence scope of a peer-informed submission."""
from contextlib import closing
import sqlite3

from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary
from test_team_peer_domain import setup, ask, reply


def test_lead_receives_exact_frozen_material_scope_without_expanding_global_sources():
    with closing(sqlite3.connect(":memory:")) as db, db:
        task_id, original, _ = setup(db)
        request = peer.submit_task(db, "version", original["binding"], ask())
        reply(db, request)
        current = dispatch.dispatch(db, "version", task_id)
        sent = dispatch._sent(dispatch._history(db, "version"), task_id)
        ref = "peer:" + request["request_id"]
        dispatch.collect(db, "version", task_id, binding=current["binding"],
                         reply=dict(observed="同事核对了获准的目录说明。", refs=[ref], limits=[]))
        packet = summary.preview(db, "version")
        item, = packet["items"]
        assert item["material_scope"] == dict(materials=sent["task"]["materials"],
                                            source_versions=sent["source_versions"])
        assert ref in item["material_scope"]["materials"]
        assert set(packet["materials"]) == {"catalog", "_question"}
        assistant, = packet["peer_assistance"]
        assert assistant["work_id"] == item["peer_replies"][request["request_id"]]["work_id"]
