import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from threading import Barrier

import pytest
import pyarrow as pa
import pyarrow.parquet as pq

from app.research_lab import execution, result_review_handoff as handoff, result_team_review as review
from app.research_lab.flow_v2 import execution_budget
from app.research_lab.planning import canonical, seal
from app.research_lab.reporting import build_bundle
from app.research_lab import description, description_reporting
from test_research_lab_data_registration import e, spec


@pytest.fixture
def saved(e, request):
    # Publish fixed bytes/receipts directly: no worker, approval action or model in this fixture.
    project, approval, attempt = ("1"*32, "2"*32, "3"*32)
    root = e.ws.root
    folder = root / "runs" / attempt
    published = folder / "published"
    published.mkdir(parents=True)
    (folder / "snapshot.parquet").write_bytes(e.path.read_bytes())
    code = {"reporting.py": "a"*64}
    days = spec()["calendar"]
    scenario = getattr(request, "param", None)
    desc = scenario in ("description_ok", "description_bad_rows")
    symbols = ["000001", "000002"] if scenario == "empty_stock" or desc else ["000001"]
    source = dict(dataset_id="fixed", sha256=execution.digest(e.path), symbols=symbols, calendar=days)
    budget = execution_budget()
    resolved = dict(spec=dict(execution.FIXED, calendar=days, symbols=source["symbols"]),
                    snapshot_sha256=source["sha256"], code=code,
                    limits={k: budget[k] for k in ("seconds", "memory_bytes", "output_bytes", "threads")})
    execution.write_json(folder / "resolved.json", resolved)
    result = dict(sample_count=2, excluded=dict(boundary=25, invalid_window=3),
                  groups=[dict(stock_code="000001", event=bool(n), n=1, mean_pct=float(n)) for n in (0, 1)],
                  difference_pct=1., interval_pct=None, limitations=["Fixture only."])
    if scenario == "missing_exclusions":
        del result["excluded"]
    elif scenario == "empty_stock":
        result["excluded"] = dict(boundary=50, invalid_window=8)
    if desc:
        code["description_reporting.py"] = "b"*64
        resolved["spec"] = dict(execution.DESCRIPTION_FIXED, symbols=symbols, calendar=days, availability="unknown")
        scope = dict(symbols=symbols, calendar=days)
        result = dict(schema_version="daily_metric_description_result_v1", method=description.DESCRIPTION,
                      execution_status="succeeded", validation_status="exploratory",
                      definition_ref=resolved["spec"]["metric_definition_refs"][0], scope=scope, scope_ref=seal(scope),
                      source_ref=dict(snapshot_sha256=source["sha256"], execution_code_ref=seal(code), availability="unknown"),
                      sample_policy="ratio_only", unit="multiple", quantile_interpolation="linear", observation_count=2,
                      coverage=[dict(stock_code=s, candidate_count=30, valid_count=n,
                                     excluded=dict(insufficient_history=20, invalid_volume_window=10-n))
                                for s, n in zip(symbols, (2, 0))],
                      statistics=[dict(stock_code=s, n=n, **dict.fromkeys(description.STATS, 1. if n else None))
                                  for s, n in zip(symbols, (2, 0))], limitations=list(description.LIMITATIONS))
    execution.write_json(published / "result.json", result)
    execution.write_json(published / "bundle.json", (description_reporting.build_bundle if desc else build_bundle)(result))
    (published / "report.html").write_bytes(b"<html></html>")
    if scenario == "broken_footer":
        (published / "samples.parquet").write_bytes(b"invalid parquet despite matching published hash")
    else:
        pq.write_table(pa.table({"stock_code": ["000001"]*(1 if scenario in ("wrong_rows","description_bad_rows") else 2)}),
                       published / ("observations.parquet" if desc else "samples.parquet"))
    receipt = dict(status="succeeded", attempt_id=attempt, model_calls=0,
                   fingerprint=hashlib.sha256(json.dumps(resolved, sort_keys=True, allow_nan=False).encode()).hexdigest(),
                   inputs={n: execution.digest(folder / n) for n in ("snapshot.parquet", "resolved.json")},
                   artifacts={f.name: execution.digest(f) for f in published.iterdir()})
    execution.write_json(folder / "attempt.json", receipt)
    plan = dict(project_id=project, proposal_id="old", epoch=0, execution_spec=resolved["spec"], execution_budget=budget,
                source_hash=seal(source), analysis_source_hash=seal(source), capability_ref="a"*64, execution_code_ref=seal(code))
    if desc:
        adm = dict(ready=True, source_ref=seal(source))
        plan["method_admission"] = dict(adm, admission_hash=seal(adm))
    plan["plan_hash"] = seal(plan)
    if desc:
        resolved["plan_binding"] = execution.binding_for_plan(plan, approval)
        execution.write_json(folder / "resolved.json", resolved)
        receipt["inputs"]["resolved.json"] = execution.digest(folder / "resolved.json")
        receipt["fingerprint"] = hashlib.sha256(json.dumps(resolved, sort_keys=True, allow_nan=False).encode()).hexdigest()
        execution.write_json(folder / "attempt.json", receipt)
    auth = dict(project_id=project, epoch=0, plan_hash=plan["plan_hash"], confirmed_by=e.f.owner,
                budget_hash=seal(budget), model_calls_allowed=0, execution_started=False, approval_id=approval)
    run = dict(approval_id=approval, status="succeeded", plan_hash=plan["plan_hash"], run_receipt=receipt,
               attempt_binding={k: receipt[k] for k in ("attempt_id", "fingerprint", "inputs")})
    with e.ws.connection() as c:
        c.execute("INSERT INTO flow_sources VALUES (?,?)", ("fixed", canonical(source)))
        c.execute("INSERT INTO flow_sessions VALUES (?,?,?)", (project, e.f.owner, canonical(dict(
            dataset_id="fixed", proposal_id=None, original_text="Wrong current question"))))
        c.execute("INSERT INTO flow_proposals VALUES (?,?,?,?,?)", ("old", project, 0, seal(source),
                  canonical(dict(understanding=dict(original_text="Frozen question")))))
        c.execute("INSERT INTO flow_v2_plans VALUES (?,?,?)", (project, plan["plan_hash"], canonical(plan)))
        c.execute("INSERT INTO flow_v2_approvals VALUES (?,?,?,?)", (approval, project, plan["plan_hash"], canonical(auth)))
        c.execute("INSERT INTO flow_v2_starts VALUES (?,?)", (approval, canonical(run)))
        c.execute(handoff.TABLE)
        assert handoff.enqueue(c, project, run, enabled=True) == attempt
    e.args = root, project, approval
    e.attempt = attempt
    e.journal = e.tmp / "journal.sqlite"
    e.run = run
    return e


def record(db, e, packets, role, state="ok"):
    refs = ["source", "coverage"] if role == "data" else ["statistics", "limitations"]
    return review.collect(db, *e.args, role=role, binding=packets[role]["binding"],
                          reply=dict(status=state, opinion="Checked the cited entries.", refs=refs))


def selection(packet):
    return dict({"answered":list(packet["choices"]["answered"])[:1]}, **packet["required"])


def test_real_handoff_and_selected_summary(saved):
    e = saved
    with closing(sqlite3.connect(e.journal)) as db:
        assert review.status(db, *e.args)["state"] == "not_reviewed"
        assert not db.execute("SELECT name FROM sqlite_master").fetchall()
        class Provider:
            def role(self, role, packet):
                packets[role] = packet
                refs = ["source", "coverage"] if role == "data" else ["statistics", "limitations"]
                return dict(status="ok", opinion="Checked the cited entries.", refs=refs)

            def summary(self, packet):
                return selection(packet)

        packets = {}
        handoff.deliver(e.ws, *e.args[1:], e.attempt, Provider())
        handoff.deliver(e.ws, *e.args[1:], e.attempt, lambda _: pytest.fail("duplicate delivery"))
        assert handoff.read_handoff(*e.args, e.attempt)["state"] == "returned"
    with e.ws.connection() as db:
        assert packets["method"]["evidence"]["question"] == "Frozen question"
        assert packets["method"]["binding"] != packets["data"]["binding"]
        assert not review.trigger(db, *e.args)["packets"]
        with pytest.raises(ValueError, match="unbound"):
            review.collect(db, *e.args, role="method", binding=packets["data"]["binding"],
                           reply=dict(status="ok", opinion="Read.", refs=["statistics","limitations"]))
        assert record(db, e, packets, "data")["state"] == "reviewed"
        p = review.summary_packet(db, *e.args)
        reply = selection(p)
        assert p["choices"]["answered"]["effect"] == (
            "等权平均收益差（放量组减对照组）：1.0 个百分点。未形成 95% 探索区间。")
        assert all("有效 " in p["choices"]["answered"][key] for key in ("statistics.0","statistics.1"))
        for bad in (dict(reply, answered=["invented: 98%"]), dict(reply, answered=["reading"]), dict(reply, limitations=[])):
            with pytest.raises(ValueError):
                review.summarize(db, *e.args, binding=p["binding"], reply=bad)
        v = review.summarize(db, *e.args, binding=p["binding"], reply=reply)
        assert v == review.summarize(db, *e.args, binding=p["binding"], reply=reply)
        assert v["state"] == "reviewed" and len(v["summary"]["answered"]) == 1
        assert v["summary"]["limitations"] == list(p["choices"]["limitations"].values())
        assert set(v) == {"state","reason","roles","summary","project_id","approval_id","attempt_id","plan_hash"}
        (e.ws.root/"runs"/e.attempt/"published"/"result.json").write_bytes(b"changed")
        v = review.status(db, *e.args)
        assert v["state"] == "conflict" and v["summary"] is None and v["plan_hash"] == e.run["plan_hash"]


def test_concurrent_and_interrupted_reservation(saved):
    gate = Barrier(2)
    def reserve(_):
        with closing(sqlite3.connect(saved.journal)) as db:
            gate.wait()
            return review.trigger(db, *saved.args)
    with ThreadPoolExecutor(2) as pool:
        both = list(pool.map(reserve, range(2)))
    assert sorted(len(x["packets"]) for x in both) == [0, 2]
    with closing(sqlite3.connect(saved.journal)) as db:
        assert review.trigger(db, *saved.args)["view"]["state"] == "pending"
        assert not review.trigger(db, *saved.args)["created"]


@pytest.mark.parametrize("outcome", ["conflict", "failed", "partial"])
def test_no_false_complete_review(saved, outcome):
    with closing(sqlite3.connect(saved.journal)) as db:
        packets = review.trigger(db, *saved.args)["packets"]
        record(db, saved, packets, "method")
        v = record(db, saved, packets, "data", outcome)
        if outcome == "conflict":
            assert v["state"] == "conflict" and v["summary"] is None
            with pytest.raises(ValueError):
                review.summary_packet(db, *saved.args)
        else:
            p = review.summary_packet(db, *saved.args)
            v = review.summarize(db, *saved.args, binding=p["binding"], reply=selection(p))
            assert v["state"] == "partial" and v["summary"]["unresolved"]


def test_unavailable_failed_and_forged_handoff(saved):
    e = saved
    assert review.status(None, *e.args)["state"] == "unavailable"
    with closing(sqlite3.connect(e.journal)) as db:
        p = handoff.trusted_result(*e.args, e.attempt)
        with pytest.raises(ValueError):
            review.trigger_handoff(db, e.ws.root, dict(p, question="Substituted"))
        assert review.status(db, *e.args)["state"] == "not_reviewed"
        with e.ws.connection() as c:
            c.execute("UPDATE flow_v2_starts SET document=?", (canonical(dict(e.run, status="failed")),))
        v = review.trigger(db, *e.args)["view"]
        assert v["state"] == "not_applicable" and "failed" in v["reason"] and v["summary"] is None


def test_exclusion_missing_is_unknown_conflicting_is_rejected(saved):
    d = deepcopy(handoff.trusted_result(*saved.args, saved.attempt)["result"])
    del d["result"]["excluded"]
    facts = review._facts(d)
    assert facts["coverage"]["excluded"] is None and "不能认定为零" in facts["limitations"][-1]
    d["result"]["excluded"] = dict(boundary=0, invalid_window=0)
    with pytest.raises(ValueError, match="exclusion"):
        review._facts(d)


@pytest.mark.parametrize("saved,gap", [("missing_exclusions", "excluded"), ("empty_stock", "empty.000002"),
                                       ("description_ok", "empty.000002"), ("method_gap", "method.0")], indirect=["saved"])
def test_ok_receipts_do_not_close_unanswered_question(saved, gap):
    with closing(sqlite3.connect(saved.journal)) as db:
        packets = review.trigger(db, *saved.args)["packets"]
        record(db, saved, packets, "data")
        review.collect(db, *saved.args, role="method", binding=packets["method"]["binding"],
                       reply=dict(status="ok", refs=["statistics","limitations"], opinion="Read published results.",
                                  unresolved=["The original comparison is unanswered."] if gap=="method.0" else []))
        packet = review.summary_packet(db, *saved.args)
        assert gap in packet["required"]["unresolved"]
        with pytest.raises(ValueError, match="mandatory"):
            review.summarize(db, *saved.args, binding=packet["binding"], reply=dict(selection(packet), unresolved=[]))
        view = review.summarize(db, *saved.args, binding=packet["binding"], reply=selection(packet))
        assert view["state"] == "partial" and all(r["status"] == "ok" for r in view["roles"])
        assert view["summary"]["answered"] and packet["choices"]["unresolved"][gap] in view["summary"]["unresolved"]


@pytest.mark.parametrize("saved", ["wrong_rows", "broken_footer", "description_bad_rows"], indirect=True)
def test_successful_hash_check_is_not_a_sample_count(saved, monkeypatch):
    monkeypatch.setattr(pq, "read_table", lambda *a, **kw: pytest.fail("no sample rows"))
    result = handoff.trusted_result(*saved.args, saved.attempt)["result"]["result"]
    assert result.get("sample_count", result.get("observation_count")) == 2
    with closing(sqlite3.connect(saved.journal)) as db:
        out = review.trigger(db, *saved.args)
        assert out["view"]["state"] == "conflict" and out["view"]["summary"] is None
        assert not out["packets"] and not out["created"]


@pytest.mark.parametrize("saved", ["description_ok"], indirect=True)
def test_rejected_original_reaches_lead_without_repair_retry_or_dependent_claim(saved):
    raw = (Path(__file__).parent/"fixtures/49_29_result_data_content.json").read_text(encoding="utf8").rstrip("\n")
    assert hashlib.sha256(raw.encode()).hexdigest() == "0253accf86f044e96417054d14207b7d5490f668ce332b80c53ffb6fa22c2658"
    original = json.loads(raw)
    calls = []
    class Fixed:
        def role(self, role, packet):
            calls.append(role)
            return original if role == "data" else dict(status="ok", opinion="独立阅读固定统计。",
                                                        refs=["statistics","limitations"])

        def summary(self, packet):
            calls.append("summary")
            assert list(packet["choices"]["answered"]) == ["statistics.0"]
            assert "data" in packet["required"]["unresolved"]
            assert packet["roles"][0]["status"] == "rejected"
            return dict(selection(packet), next_step=["stop"])

    for _ in range(2):
        handoff.deliver(saved.ws, *saved.args[1:], saved.attempt, Fixed())
    assert calls == ["data", "method", "summary"]
    with saved.ws.connection(readonly=True) as db:
        view = review.status(db, *saved.args)
        assert view["state"] == "partial" and view["summary"]["next_step"] == ["本轮停止，保留未决事项。"]
        events = [r["event"] for r in review._history(db, review._subject(*saved.args[1:]))]
        assert [e["op"] for e in events] == ["reserve", "reject", "collect", "summary"]
        assert events[1]["reply_hash"] == seal(original) and events[1]["reason"] == "refs"


@pytest.mark.parametrize("error", [PermissionError, ValueError])
def test_result_guard_is_not_a_local_receipt(saved, error):
    calls = []
    class Fixed:
        def role(self, role, packet):
            calls.append(role)
            raise error("fixed binding/authorization guard")
    handoff.deliver(saved.ws, *saved.args[1:], saved.attempt, Fixed())
    assert calls == ["data"]
    assert handoff.read_handoff(*saved.args, saved.attempt)["state"] == "failed"
