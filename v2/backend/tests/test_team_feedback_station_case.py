from contextlib import closing
import getpass
import json
import sqlite3
from types import SimpleNamespace

import pytest

from app.api import research_feedback_transport as transport, research_team_round as review
from app.api import research_team_worker as worker
from app.research_lab import chain_budget, dialogue, model_channel, team_workspace
from app.research_lab import team_dispatch as dispatch
from app.research_lab.model_access import estimate
from app.research_lab.planning import canonical
from test_research_lab_description_plan import desc


QUESTION = "这批虚构传感站迁移前后的告警记录，哪些站可以做同站对照？先判断可比范围，不算告警变化。"
OLD = "合成目录 v1：迁移前后各列西区、东区站号，无跨期映射；未登记覆盖。"
NEW = ("合成目录 v2：西区 A17 与 N04 是同一站，单位与记录频率不变；"
       "东区 E03 与 N09 没有核实映射；各站覆盖仍未知。")
INDEPENDENT = "合成字段目录：告警类型和记录频率字段已登记；不含逐条记录。"
LIMITS = dict(model_calls=3, rounds=1, compute_attempts=0, tokens=1_606_000, cost_micros=10_000_000)


@pytest.mark.parametrize(("verified", "repair"),
                         [(True, None), (False, None), (True, "fix"), (True, "change"), (True, "repeat"),
                          (True, "hold"), (True, "review"), (True, "budget"), (True, "live-boundary"),
                          (True, "reassess"), (False, "reassess"), (True, "source-change"), (True, "unknown")],
                         ids=["continue", "stop", "lead-repairs", "lead-changes", "lead-repeats", "lead-holds",
                              "review-repairs", "repair-budget", "live-boundary", "reassess-new", "reassess-unchanged",
                              "inflight-source-change", "unknown-transport"])
def test_station_evidence_controls_unattended_rework(desc, monkeypatch, verified, repair):
    flow, seed_project, *_ = desc
    root = flow.ws.root
    project = flow.create(QUESTION, dialogue.read_dialogue(root, seed_project)["dataset_id"])
    ledger = chain_budget.ResearchChain(flow.ws)
    owner = getpass.getuser()
    limits = LIMITS | {"model_calls": 4, "cost_micros": 13_000_000} if repair else LIMITS
    if repair == "budget":
        limits = limits | {"model_calls": 1}
    live = repair == "live-boundary"
    chain = ledger.create(project, limits, confirmed_by=owner, ttl_seconds=600, mode="live" if live else "simulation")
    _, _, version, path = review.context(root, project)
    worker.enqueue(root, project, version, lambda **_: SimpleNamespace(chain=chain))
    with closing(worker._queue(root, "rw")) as db, db:
        db.execute("UPDATE jobs SET state='needs_reconciliation'")
    materials = dict(mapping=OLD, fields=INDEPENDENT)
    assignments = [
        dict(role="data", assignment="核验两期站号对应", refs=["mapping"], depends_on=[]),
        dict(role="method", assignment="等身份复核后判断比较范围", refs=["mapping"], depends_on=["data"]),
        dict(role="display", assignment="只整理独立字段覆盖", refs=["fields"], depends_on=[]),
    ]
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=QUESTION, materials=materials, first_reply=dict(
            initial_answer="两期站点身份尚未能对齐。", minimum_delivery="说明可比范围和未决项", assignments=assignments))
        data = dispatch.dispatch(db, version, "data")
        dispatch.collect(db, version, "data", binding=data["binding"], error="目录缺少已核的跨期站号映射")
        display = dispatch.dispatch(db, version, "display")
        before = dispatch.collect(db, version, "display", binding=display["binding"], reply=dict(
            refs=["fields"], form="text", unit=None, denominator=None, caveat="只有字段目录"))["tasks"]["display"]
        state = dispatch.status(db, version)
        dispatch.feedback(db, version, "data", expected_head=state["head"], binding=data["binding"],
                          issue="station_identity", kind="progress", note="只复核新目录能否解决西区身份")
        if verified:
            book = team_workspace.view(db, state["notebook"])
            team_workspace.correct_source(db, state["notebook"], parent=book["head"], ref="mapping",
                                          value=NEW, reason="核实西区跨期映射；不扩大到东区或覆盖")

    def forbidden(*args, **kwargs):
        pytest.fail("live transport must not run")
    monkeypatch.setattr(worker, "team_provider", forbidden)
    route = model_channel.configured_route()
    sends = []
    released = {}

    def fixture(stage, selected_route, messages, output):
        assert selected_route == route
        body = json.loads(messages[1]["content"])
        assert body["issue"] == "station_identity"
        assert INDEPENDENT not in canonical(messages)
        assert ("A17" in canonical(messages)) == verified
        if stage == "adjudication":
            assert body["available_evidence"] == {"mapping": NEW if verified else OLD}
        if stage == "review":
            assert body["revision_reply"]["limits"][0]["text"] == "东区映射与各站覆盖仍未核实。"
        sends.append((stage, estimate(route, messages, route["max_output"], build_messages=list)))
        if repair == "source-change":
            with closing(sqlite3.connect(path)) as db, db:
                current = dispatch.status(db, version)
                book = team_workspace.view(db, current["notebook"])
                team_workspace.correct_source(db, current["notebook"], parent=book["head"], ref="mapping",
                    value="The previous identification was withdrawn.", reason="Correction arrived while in flight")
            return dict(content=canonical(dict(evidence_ref="mapping", reason="Old mapping")), finish_reason="stop",
                        usage=dict(prompt_tokens=15, completion_tokens=5))
        if repair == "unknown":
            raise TimeoutError("Provider state unknown")
        response = {
            "adjudication": dict(evidence_ref="mapping" if verified else None,
                                 reason="西区映射改变身份判断。" if verified else "没有已核的跨期映射。"),
            "specialist": dict(observed="西区 A17 与 N04 同站，单位和记录频率一致。", refs=["mapping"],
                               limits=[dict(kind="missing", text="东区映射与各站覆盖仍未核实。",
                                            refs=["mapping"], recheck=None)]),
            "review": dict(outcome="resolved", reason="仅确认西区身份及记录口径；保留东区与覆盖未决，不下效果结论。"),
        }[stage]
        if repair and repair != "review" and stage == "adjudication":
            if len(sends) == 1:
                response["evidence_ref"] = "available_evidence.mapping"
            else:
                assert body["rejected_reply"]["evidence_ref"] == "available_evidence.mapping"
                assert body["rejection_errors"] == [
                    {"field": "evidence_ref", "rule": "exact value", "allowed": ["mapping", None]}]
                if repair == "change":
                    response["reason"] = "改判：东区覆盖也已证实。"
                elif repair == "repeat":
                    response["evidence_ref"] = body["rejected_reply"]["evidence_ref"]
                response = (dict(action="hold", reason="不能仅通过格式改动解决。",
                                 reopen_when="取得可复核的口径声明。") if repair == "hold"
                            else response)
                if repair == "reassess":
                    response = dict(action="reassess", evidence_ref="mapping", reason="新目录需要重新审核。")
        if repair == "review" and stage == "review":
            if len(sends) == 3:
                response["extra"] = None
            else:
                assert body["rejection_errors"][0]["rule"] == "exact field set"
        return dict(content=canonical(response), finish_reason="stop", usage=dict(prompt_tokens=15, completion_tokens=5))

    def release(release_root, query, stage, wire):
        assert release_root == root and query["chain_id"] == chain
        assert INDEPENDENT not in canonical(wire)
        wire_id = canonical(wire)
        released[wire_id] = stage

    def fake_http(selected_route, messages, output, *, before_send, **kwargs):
        before_send()
        assert output == route["max_output"]
        return fixture(released[canonical(messages)], selected_route, messages, output)

    monkeypatch.setattr(model_channel, "send_once", fake_http if live else forbidden)

    def adapter():
        return transport.FeedbackContinuation(scope=dict(project=project, version=version, chain_id=chain, round_number=1),
            issue="station_identity", role="data", route=route, approved_by=owner,
            **({"release": release} if live else {"simulate": fixture}))

    for _ in range(8):
        if not worker.consume_one(root, fixed_feedback_transport=adapter()):
            break
    assert not worker.consume_one(root, fixed_feedback_transport=adapter())
    with closing(sqlite3.connect(path)) as db:
        tasks = dispatch.status(db, version)["tasks"]
    assert tasks["display"] == before
    if repair in ("budget", "source-change", "unknown"):
        assert [stage for stage, _ in sends] == ["adjudication"]
        if repair == "unknown":
            stop = tasks["data"]["feedback_stop"]
            assert stop["reason"] == "transport_held"
            assert stop["unresolved"] == ["data", "method"]
            assert stop["completed"] == [dict(role="display", work_id=before["work_id"])]
            assert "Reconcile" in stop["reopen_when"]
        else:
            assert not tasks["data"].get("feedback_stop")
        assert tasks["method"]["state"] == "blocked"
    elif repair in ("change", "repeat", "hold"):
        assert [stage for stage, _ in sends] == ["adjudication", "adjudication"]
        reason = tasks["data"]["feedback_stop"]["reason"]
        if repair == "hold":
            assert reason == "不能仅通过格式改动解决。\nReopen when: 取得可复核的口径声明。"
        else:
            assert reason == "repair_rejected"
        assert tasks["method"]["state"] == "blocked"
    elif verified:
        expected = (["adjudication", "specialist", "review", "review"] if repair == "review"
                    else ["adjudication"] * (2 if repair else 1) + ["specialist", "review"])
        assert [stage for stage, _ in sends] == expected
        assert "保留东区与覆盖未决" in tasks["data"]["feedback_review"]["reason"]
        assert tasks["method"]["state"] == "ready"
    elif repair == "reassess":
        assert [stage for stage, _ in sends] == ["adjudication", "adjudication"]
        assert tasks["data"]["feedback_stop"]["reason"] == "No verified new evidence supports redispatch."
        assert tasks["method"]["state"] == "blocked"
    else:
        assert [stage for stage, _ in sends] == ["adjudication"]
        assert tasks["data"]["feedback_stop"]["reason"] == "没有已核的跨期映射。"
        assert tasks["method"]["state"] == "blocked"
    tokens = sum(quote[0] for _, quote in sends)
    cost = sum(quote[1] for _, quote in sends)
    assert tokens <= limits["tokens"] and cost <= limits["cost_micros"]
    print(f"full-output reservation: {len(sends)} calls, {tokens} tokens, {cost} micro-yuan")
    usage = ledger.read(chain)["usage"]
    assert usage["model_calls"] == len(sends) and usage["rounds"] == 1 and usage["compute_attempts"] == 0
    if repair == "unknown":
        assert usage["unknown"] and usage["cost_micros"] > 0
    if live:
        with dialogue.connection(root) as db:
            grants = db.execute(
                "SELECT g.revoked FROM model_grants g JOIN chain_model_links l USING (grant_id) WHERE l.chain_id=?",
                (chain,)).fetchall()
        assert len(grants) == len(sends) and all(g["revoked"] for g in grants)
