"""Round facts use actual owner publication and collected work fixtures."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_research_rounds as research, team_summary_work
from test_team_lead_owner_work import prepared, paid, decision
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def published(db):
    work_id, _, _, _ = prepared(db)
    packet = owner.prepare(db, "v", work_id)
    raw = decision()
    first = raw["assignments"][0]
    raw["assignments"] = [dict(first, task_ref="one"), dict(first, task_ref="two")]
    owner.receive(db, "v", work_id, step_binding=packet["binding"],
                  raw=dict(business_decision=raw), producer=paid(packet))
    publication = dispatch.require_primary_publication(db, "v")
    current = research.publish(db, "v", "fixture", publication["binding"])
    return publication, current


def complete_one(db, task_id):
    request = dispatch.dispatch(db, "v", task_id)
    dispatch.collect(db, "v", task_id, binding=request["binding"],
                     reply=sample_reply("data", "catalog"))
    return dispatch._history(db, "v")[-1]["binding"]


def test_fixed_members_and_duplicate_publication(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        publication, current = published(db)
        assert len(current["task_ids"]) == 2
        assert len(set(current["task_ids"])) == 2
        assert current["ready_binding"] is None
        before = deepcopy(research.rounds(db, "v", "fixture"))
        assert research.publish(db, "v", "fixture", publication["binding"]) == current
        assert research.rounds(db, "v", "fixture") == before
        with pytest.raises(ValueError):
            research.publish(db, "v", "wrong-project", publication["binding"])
        with pytest.raises(ValueError):
            research.publish(db, "v", "fixture", "invented-publication")
        with pytest.raises(ValueError):
            research.publish(db, "wrong-version", "fixture", publication["binding"])


def test_first_reply_updates_only_progress_and_last_reply_once_ready(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        _, current = published(db)
        identity = current["round_id"]
        first, last = current["task_ids"]
        first_collect = complete_one(db, first)
        current = research.collect(db, "v", "fixture", identity, first, first_collect)
        assert set(current["replies"]) == {first} and current["ready_binding"] is None
        assert research.collect(db, "v", "fixture", identity, first, first_collect) == current
        last_collect = complete_one(db, last)
        current = research.collect(db, "v", "fixture", identity, last, last_collect)
        assert set(current["replies"]) == {first, last}
        assert current["ready_binding"]
        assert research.collect(db, "v", "fixture", identity, last, last_collect) == current
        events = research.specialist_rounds.history(db, research._subject("v", "fixture"))
        assert sum(row["event"]["op"] == "ready" for row in events) == 1


def test_invalid_receipts_do_not_make_round_ready(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        publication, current = published(db)
        identity = current["round_id"]
        first, last = current["task_ids"]
        request = dispatch.dispatch(db, "v", first)
        dispatch.collect(db, "v", first, binding=request["binding"], error="Transport failed")
        failed = dispatch._history(db, "v")[-1]["binding"]
        for task, binding in [(first, failed), (last, publication["binding"]), ("other", failed)]:
            with pytest.raises(ValueError):
                research.collect(db, "v", "fixture", identity, task, binding)
        assert research.rounds(db, "v", "fixture")[identity]["replies"] == {}


def test_last_receipt_and_readiness_rollback_together(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        _, current = published(db)
        first, last = current["task_ids"]
        research.collect(db, "v", "fixture", current["round_id"], first, complete_one(db, first))
        last_collect = complete_one(db, last)
        actual = research._append

        def interrupted(connection, subject, event):
            if event["op"] == "ready":
                raise RuntimeError("interrupted readiness")
            return actual(connection, subject, event)

        monkeypatch.setattr(research, "_append", interrupted)
        with pytest.raises(RuntimeError):
            research.collect(db, "v", "fixture", current["round_id"], last, last_collect)
        state = research.rounds(db, "v", "fixture")[current["round_id"]]
        assert set(state["replies"]) == {first} and state["ready_binding"] is None
        monkeypatch.setattr(research, "_append", actual)
        assert research.collect(db, "v", "fixture", current["round_id"], last, last_collect)["ready_binding"]


def test_review_requires_exact_all_work_and_reads_actual_application(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        _, current = published(db)
        identity = current["round_id"]
        with pytest.raises(ValueError, match="all main replies"):
            research.record_review(db, "v", "fixture", identity, "invented", "invented")
        for task_id in current["task_ids"]:
            research.collect(db, "v", "fixture", identity, task_id, complete_one(db, task_id))
        episode = team_summary_work.select_episode(db, "v", "fixture")
        work_id = owner.ensure(db, "v", "fixture", episode["stage_origin"], episode["activation"])
        packet = owner.prepare(db, "v", work_id)
        owner.receive(db, "v", work_id, step_binding=packet["binding"],
                      raw=dict(business_decision=answer(packet["current_business_request"]["evidence"])),
                      producer=paid(packet))
        reviewed = research.record_review(db, "v", "fixture", identity, work_id, packet["binding"])
        assert reviewed["review"]["phase"] == "applied"
        assert research.record_review(db, "v", "fixture", identity, work_id, packet["binding"]) == reviewed


def test_parallel_last_receipts_produce_only_one_readiness_fact(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "journal.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        _, current = published(db)
        received = [(task, complete_one(db, task)) for task in current["task_ids"]]

    def submit(item):
        with closing(sqlite3.connect(path)) as connection, connection:
            return research.collect(connection, "v", "fixture", current["round_id"], *item)

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(submit, received))
    with closing(sqlite3.connect(path)) as db:
        saved = research.rounds(db, "v", "fixture")[current["round_id"]]
        assert len(saved["replies"]) == 2
        events = research.specialist_rounds.history(db, research._subject("v", "fixture"))
        assert sum(row["event"]["op"] == "ready" for row in events) == 1


def test_rejected_owner_result_repairs_same_review_without_a_new_round(tmp_path):
    with closing(sqlite3.connect(tmp_path / "journal.sqlite")) as db, db:
        publication, current = published(db)
        identity = current["round_id"]
        for task_id in current["task_ids"]:
            research.collect(db, "v", "fixture", identity, task_id, complete_one(db, task_id))
        with pytest.raises(ValueError, match="exact complete round"):
            research.record_review(db, "v", "fixture", identity,
                publication["event"]["owner_work_id"], publication["event"]["owner_step_binding"])
        episode = team_summary_work.select_episode(db, "v", "fixture")
        work_id = owner.ensure(db, "v", "fixture", episode["stage_origin"], episode["activation"])
        packet = owner.prepare(db, "v", work_id)
        owner.receive(db, "v", work_id, step_binding=packet["binding"],
                      raw=dict(business_decision=dict(reason="Missing review items.")),
                      producer=paid(packet))
        rejected = research.record_review(db, "v", "fixture", identity, work_id, packet["binding"])
        assert rejected["review"]["phase"] == "returned"
        repair = owner.prepare(db, "v", work_id)
        owner.receive(db, "v", work_id, step_binding=repair["binding"],
                      raw=dict(business_decision=answer(repair["current_business_request"]["evidence"])),
                      producer=paid(repair))
        result = research.record_review(db, "v", "fixture", identity, work_id, repair["binding"])
        assert result["review"]["phase"] == "applied"
        assert len(research.rounds(db, "v", "fixture")) == 1
        events = research.specialist_rounds.history(db, research._subject("v", "fixture"))
        phases = [row["event"]["phase"] for row in events if row["event"]["op"] == "review"]
        assert phases == ["returned", "returned", "accepted", "applied"]


