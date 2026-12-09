from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab.planning import seal
from test_team_peer_domain import setup, ask, reply


def continuation():
    return dict(summary="已识别需要同事核对的单位。", evidence_refs=["catalog"], unresolved="覆盖仍可独立核查。",
                next_action="continue", approach="先独立检查目录覆盖声明。", decision_use="区分单位和覆盖缺口。",
                wait_for=None)


def wait_for(request_id):
    return dict(summary="已完成独立目录核查。", evidence_refs=["catalog"], unresolved="等待已发出的单位核查回复。",
                next_action="wait", approach="接回这份回复后决定如何组合两项局限。",
                decision_use="可支持的单位信息会改变下一阶段交付。",
                wait_for=dict(kind="peer", request_id=request_id))


@pytest.mark.parametrize("outcome", ["supported", "unknown", "failure"])
@pytest.mark.parametrize("arrival", ["before_wait", "after_wait"])
def test_parent_can_wait_after_independent_work_and_consume_exact_peer_receipt_once(tmp_path, outcome, arrival):
    with closing(sqlite3.connect(tmp_path / "review.sqlite")) as db, db:
        parent_id, original, _ = setup(db)
        request = peer.submit_task(db, "version", original["binding"], ask(continuation=continuation()))
        independent = dispatch.dispatch(db, "version", parent_id)
        frozen = seal(deepcopy(independent))

        def answer():
            if outcome == "failure":
                child = dispatch.dispatch(db, "version", request["task_id"])
                dispatch.collect(db, "version", request["task_id"], binding=child["binding"],
                                 error="Known peer reply failed contract validation.")
            else:
                reply(db, request, dict(status=outcome, finding="单位已核。" if outcome == "supported" else "单位未知。",
                                        refs=["catalog"] if outcome == "supported" else []))

        if arrival == "before_wait":
            answer()
            assert seal(dispatch._sent(dispatch._history(db, "version"), parent_id)["request"]) == frozen
        state = dispatch.checkpoint(db, "version", parent_id, binding=independent["binding"],
                                    progress=wait_for(request["request_id"]))
        assert state["tasks"][parent_id]["state"] == "waiting_input"
        if arrival == "after_wait":
            assert not dispatch.wake_ready(db, "version")
            answer()
        assert dispatch.status(db, "version")["tasks"][parent_id]["state"] == "waiting_input"
        assert dispatch.wake_ready(db, "version")
        assert not dispatch.wake_ready(db, "version")
        state = dispatch.status(db, "version")
        notified = state["tasks"][parent_id]["peer_replies"][request["request_id"]]
        receipt = state["tasks"][parent_id]["wake_receipt"]
        assert receipt["request_id"] == request["request_id"]
        assert receipt["peer_reply_binding"] == notified['message_id']
        assert receipt["peer_source_binding"] == notified.get("source_binding")
        assert receipt["peer_work_id"] == notified.get("work_id")
        resumed = dispatch.dispatch(db, "version", parent_id)
        assert resumed["binding"] != independent["binding"] and resumed["task_id"] == parent_id
        assert receipt["peer_reply_binding"] in resumed["messages"][1]["content"]
        assert request["request_id"] in resumed["messages"][1]["content"]
        assert dispatch.dispatch(db, "version", parent_id) == resumed
        assert not dispatch.wake_ready(db, "version")
        wakes = [row for row in dispatch._history(db, "version") if row["event"]["op"] == "wake"]
        assert len(wakes) == 1
        if outcome == "failure":
            task = dispatch._sent(dispatch._history(db, "version"), parent_id)["task"]
            assert "peer:" + request["request_id"] not in task["materials"]


def test_dispatched_peer_without_reply_is_not_a_wake_or_a_resend(tmp_path):
    with closing(sqlite3.connect(tmp_path / "review.sqlite")) as db, db:
        parent_id, original, _ = setup(db)
        request = peer.submit_task(db, "version", original["binding"], ask(continuation=continuation()))
        independent = dispatch.dispatch(db, "version", parent_id)
        dispatch.checkpoint(db, "version", parent_id, binding=independent["binding"],
                            progress=wait_for(request["request_id"]))
        unknown_request = dispatch.dispatch(db, "version", request["task_id"])
        for _ in range(3):
            assert not dispatch.wake_ready(db, "version")
            assert dispatch.dispatch(db, "version", request["task_id"]) == unknown_request
        assert dispatch.status(db, "version")["tasks"][parent_id]["state"] == "waiting_input"
        assert dispatch.status(db, "version")["tasks"][request["task_id"]]["state"] == "dispatched"


def test_peer_wait_rejects_another_tasks_request_and_preserves_current_request(tmp_path):
    with closing(sqlite3.connect(tmp_path / "review.sqlite")) as db, db:
        parent_id, original, _ = setup(db)
        request = peer.submit_task(db, "version", original["binding"], ask(continuation=continuation()))
        independent = dispatch.dispatch(db, "version", parent_id)
        with pytest.raises(ValueError, match="outside this task"):
            dispatch.checkpoint(db, "version", parent_id, binding=independent["binding"],
                                progress=wait_for("not-a-request-of-this-task"))
        assert dispatch._sent(dispatch._history(db, "version"), parent_id)["request"] == independent
        child = dispatch.dispatch(db, "version", request["task_id"])
        with pytest.raises(ValueError, match="outside this task"):
            dispatch.checkpoint(db, "version", request["task_id"], binding=child["binding"],
                                progress=wait_for(request["request_id"]))


def test_peer_wait_checkpoint_reopens_without_losing_its_bound_receipt(tmp_path):
    path = tmp_path / "review.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        parent_id, original, _ = setup(db)
        request = peer.submit_task(db, "version", original["binding"], ask(continuation=continuation()))
        independent = dispatch.dispatch(db, "version", parent_id)
        reply(db, request, dict(status="unknown", finding="当前证据无法核实。", refs=[]))
        saved = dispatch.checkpoint(db, "version", parent_id, binding=independent["binding"],
                                    progress=wait_for(request["request_id"]))
    with closing(sqlite3.connect(path)) as db, db:
        assert dispatch.status(db, "version") == saved
        assert dispatch.wake_ready(db, "version")
        resumed = dispatch.dispatch(db, "version", parent_id)
        task = dispatch._sent(dispatch._history(db, "version"), parent_id)["task"]
        assert json.loads(task["assignment"])["wake_receipt"]["request_id"] == request["request_id"]
        assert "当前证据无法核实。" in resumed["messages"][1]["content"]
