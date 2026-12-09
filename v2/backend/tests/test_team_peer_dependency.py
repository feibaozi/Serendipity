from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_workspace as workspace
from test_team_dispatch import METHOD
from test_team_peer_domain import ask
from test_team_peer_wait import continuation, wait_for


def pair(db, *, alignment=False):
    materials = dict(catalog="Synthetic directory with recorded units.")
    if alignment:
        materials["alignment"] = "Synthetic lead interpretation of the intended comparison."
    raw = dict(initial_answer="核对数据依据后再评估方法。", minimum_delivery="说明可以比较什么及局限。", assignments=[
        dict(task_ref="data", role="data", goal="核对目录及单位。", completion_criteria="给出可核依据。",
             refs=list(materials), depends_on=[]),
        dict(task_ref="method", role="method", goal="据数据回件核对比较方式。", completion_criteria="保留依据和限制。",
             refs=list(materials), depends_on=["data"])])
    first = compile_jobs("银行与科技同窗比较的边界是什么？", raw, review_version="v", allowed_refs=materials)
    state = dispatch.start(db, "v", question="银行与科技同窗比较的边界是什么？",
                           materials=materials, first_reply=first)
    return tuple(state["tasks"]), state["notebook"]


def assistance(db, parent, *, refs=None, question="核对单位说明。"):
    request = peer.submit_task(db, "v", parent["binding"], ask(question=question))
    child = dispatch.dispatch(db, "v", request["task_id"])
    dispatch.collect(db, "v", request["task_id"], binding=child["binding"],
                     reply=dict(status="supported", finding="所引资料支持本项口径说明。",
                                refs=refs if refs is not None else ["catalog"]))
    return request, "peer:" + request["request_id"]


def test_method_dependency_receives_peer_source_cited_by_its_primary_data_submission():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), notebook = pair(db)
        original = dispatch.dispatch(db, "v", data)
        _, ref = assistance(db, original)
        resumed = dispatch.dispatch(db, "v", data)
        state = dispatch.collect(db, "v", data, binding=resumed["binding"],
                                  reply=dict(observed="同事核对了资料中的单位。", refs=[ref], limits=[]))
        dispatch.dispatch(db, "v", method)
        event = dispatch._sent(dispatch._history(db, "v"), method)
        materials = event["task"]["materials"]
        assert ref in materials, "dependent method receives the cited peer finding without its evidence source"
        source = workspace.view(db, notebook)
        assert materials[ref] == source["sources"][ref]
        assert event["source_versions"][ref] == source["source_versions"][ref]
        parent = event["method_packet"]["inputs"]["pending_data"][data]
        assert parent["work_id"] == state["tasks"][data]["work_id"]
        dispatch.collect(db, "v", method, binding=event["request"]["binding"], reply=METHOD)
        evidence = summary.preview(db, "v")
        method_item = next(item for item in evidence["items"] if item["task_id"] == method)
        assert method_item["work_id"] and any(
            item["request_id"] in ref for item in evidence["peer_assistance"])


def test_alignment_intent_cannot_become_observation_through_two_peer_hops():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), _ = pair(db, alignment=True)
        original = dispatch.dispatch(db, "v", data)
        _, first_ref = assistance(db, original, refs=["alignment"], question="核对题意范围。")
        resumed = dispatch.dispatch(db, "v", data)
        _, second_ref = assistance(db, resumed, refs=[first_ref], question="复核同事题意说明。")
        current = dispatch.dispatch(db, "v", data)
        with pytest.raises(ValueError, match="intent relayed"):
            dispatch.collect(db, "v", data, binding=current["binding"],
                             reply=dict(observed="误将两次题意转述写成观测。", refs=[second_ref], limits=[]))
        dispatch.collect(db, "v", data, binding=current["binding"], reply=dict(observed=None, refs=[],
            limits=[dict(kind="missing", text="题意可核，观测仍未取得。", refs=[second_ref], recheck=None)]))
        assert dispatch.status(db, "v")["tasks"][method]["state"] == "ready"


def test_dependency_inherits_cited_peer_ancestry_but_not_other_peer_sources():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), notebook = pair(db)
        original = dispatch.dispatch(db, "v", data)
        _, first_ref = assistance(db, original, question="先核目录单位。")
        current = dispatch.dispatch(db, "v", data)
        _, second_ref = assistance(db, current, refs=[first_ref], question="据单位回件复核可比性。")
        current = dispatch.dispatch(db, "v", data)
        _, unrelated_ref = assistance(db, current, question="单独整理一个未用于本交付的说明。")
        current = dispatch.dispatch(db, "v", data)
        dispatch.collect(db, "v", data, binding=current["binding"],
                         reply=dict(observed="引用可比性核查。", refs=[second_ref], limits=[]))
        dispatch.dispatch(db, "v", method)
        event = dispatch._sent(dispatch._history(db, "v"), method)
        sources = event["task"]["materials"]
        assert {first_ref, second_ref} <= sources.keys()
        assert unrelated_ref not in sources
        versions = workspace.view(db, notebook)["source_versions"]
        assert event["source_versions"][first_ref] == versions[first_ref]
        assert event["source_versions"][second_ref] == versions[second_ref]


def test_dependency_rejects_a_peer_source_changed_after_the_parent_submission():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), notebook = pair(db)
        original = dispatch.dispatch(db, "v", data)
        _, ref = assistance(db, original)
        current = dispatch.dispatch(db, "v", data)
        dispatch.collect(db, "v", data, binding=current["binding"],
                         reply=dict(observed="引用目录单位。", refs=[ref], limits=[]))
        book = workspace.view(db, notebook)
        workspace.correct_source(db, notebook, parent=book["head"], ref=ref,
                                 value="Changed after the frozen data submission.", reason="Test source correction.")
        with pytest.raises(ValueError, match="dependency evidence version"):
            dispatch.dispatch(db, "v", method)


def test_forwarded_parent_prose_cannot_hide_a_wider_actual_input_scope():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), notebook = pair(db)
        original = dispatch.dispatch(db, "v", data)
        state = dispatch.collect(db, "v", data, binding=original["binding"],
                                 reply=dict(observed="已读合成目录。", refs=["catalog"], limits=[]))
        book = deepcopy(workspace.view(db, notebook))
        work = book["work"][state["tasks"][data]["work_id"]]
        # Exercise the input-scope invariant against a wider runtime snapshot:
        # a narrow reply.refs must never authorize forwarding wider prose.
        book["sources"]["unassigned"] = "An unassigned synthetic note."
        book["source_versions"]["unassigned"] = "version-of-unassigned"
        work["packet"]["materials"]["unassigned"] = book["sources"]["unassigned"]
        work["packet"]["material_versions"]["unassigned"] = book["source_versions"]["unassigned"]
        with pytest.raises(ValueError, match="outside assigned material scope"):
            dispatch._dependency_peer_refs(db, "v", state["tasks"][method], state, book)


def test_summary_rejects_wake_receipt_not_supported_by_the_waited_peer_reply():
    with closing(sqlite3.connect(":memory:")) as db, db:
        (data, method), _ = pair(db)
        original = dispatch.dispatch(db, "v", data)
        request = peer.submit_task(db, "v", original["binding"], ask(continuation=continuation()))
        independent = dispatch.dispatch(db, "v", data)
        child = dispatch.dispatch(db, "v", request["task_id"])
        dispatch.collect(db, "v", request["task_id"], binding=child["binding"],
                         reply=dict(status="unknown", finding="尚未核实单位。", refs=[]))
        saved = dispatch.checkpoint(db, "v", data, binding=independent["binding"],
                                    progress=wait_for(request["request_id"]))
        # Simulate a scheduler association bug, preserving the genuine peer
        # source and checkpoint while assigning the wrong receipt to the wake.
        dispatch._append(db, "v", dispatch._history(db, "v"), dict(
            op="wake", task_id=data, role="data", progress_binding=saved["tasks"][data]["progress_binding"],
            wait_for=dict(kind="peer", request_id=request["request_id"]), request_id=request["request_id"],
            peer_reply_binding="not-the-recorded-reply", peer_source_binding="not-the-recorded-source",
            peer_work_id="not-the-recorded-work"))
        with pytest.raises(ValueError, match="peer|wake|wait"):
            current = dispatch.dispatch(db, "v", data)
            dispatch.collect(db, "v", data, binding=current["binding"],
                             reply=dict(observed="合成目录已经登记。", refs=["catalog"], limits=[]))
            design = dispatch.dispatch(db, "v", method)
            dispatch.collect(db, "v", method, binding=design["binding"], reply=METHOD)
            summary.preview(db, "v")
