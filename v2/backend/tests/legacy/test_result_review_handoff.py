import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.research_lab import execution, reporting, result_review_handoff as handoff, result_team_review as core, run_results
from app.research_lab.admission import ASSOCIATION
from app.research_lab.planning import digest, seal
from test_research_lab_dialogue_u2 import env
from test_research_lab_u3_start import approved


ATTEMPT = "7"*32


def dispatch_fixed(ws,project,approval,attempt,provider):
    # Explicit isolated permission for an in-process double, never a live release.
    if provider is not None:
        with ws.connection() as db:
            db.execute("""UPDATE result_review_handoffs SET state='pending' WHERE approval_id=?
                AND project_id=? AND attempt_id=? AND state='unavailable'""",(approval,project,attempt))
        handoff.deliver(ws,project,approval,attempt,provider)


@pytest.fixture
def fixed(env, monkeypatch):
    e = env
    project, approval = approved(e)
    calls = []
    source = e.f._source(e.d["dataset_id"])
    sample = e.ws.root/"runs"/ATTEMPT/"published"/"samples.parquet"
    sample.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([dict(stock_code=source.symbols[0],trade_date=day,event=event,outcome=value)
        for day,event,value in zip(source.calendar[:2], (False,True),(1.0,2.0), strict=True)]),sample)
    sample_hash=digest(sample)
    def execute(*args, on_prepared, **kwargs):
        calls.append("execute")
        binding = dict(attempt_id=ATTEMPT, fingerprint="1"*64,
                       inputs={"resolved.json":"2"*64, "snapshot.parquet":source.sha256})
        on_prepared(binding)
        return dict(status=e.terminal, **binding)
    monkeypatch.setattr(execution, "execute", execute)
    original = e.f.read(project)["original_text"]
    e.terminal = "succeeded"
    def result(root, pid, aid):
        assert (root,pid,aid)==(e.ws.root,project,approval)
        with e.ws.connection(readonly=True) as db:
            row=db.execute("SELECT plan_hash FROM flow_v2_approvals WHERE approval_id=?", (aid,)).fetchone()
            run=json.loads(db.execute("SELECT document FROM flow_v2_starts WHERE approval_id=?", (aid,)).fetchone()[0])
        assert run["status"]=="succeeded"  # publication is visible to a second connection
        symbols, dates = source.symbols, source.calendar
        statistics=dict(sample_count=2,excluded=dict(boundary=len(dates)*len(symbols)-2,invalid_window=0),
            groups=[dict(stock_code=symbols[0],event=event,n=1,mean_pct=value)
                    for event,value in ((False,1.0),(True,2.0))],
            difference_pct=1.0,interval_pct=None,limitations=["固定限制"])
        return dict(provenance=dict(project_id=pid,approval_id=aid,attempt_id=ATTEMPT,plan_hash=row[0],
                                    snapshot_sha256=source.sha256,source_hash=seal(source.model_dump()),
                                    artifacts={"result.json":"3"*64,"samples.parquet":sample_hash}),
                    dataset=dict(symbols=symbols,calendar_count=len(dates),start=dates[0],end=dates[-1],method=ASSOCIATION),
                    metric_observation_refs=[dict(artifact_name="result.json",artifact_sha256="3"*64,method_id=ASSOCIATION)],
                    result=statistics,bundle=reporting.build_bundle(statistics))
    monkeypatch.setattr(run_results, "read_result", result)
    class Provider:
        def role(self, role, packet):
            calls.append(role)
            assert packet["evidence"]["question"]==original
            assert packet["evidence"]["facts"]["sample_footer"]==dict(artifact=sample.name,sha256=sample_hash,rows=2)
            return dict(status="ok",opinion="固定回执",refs=["source","coverage"] if role=="data" else ["statistics","limitations"])

        def summary(self, packet):
            calls.append("summary")
            return {k:list(v) for k,v in packet["choices"].items()}
    e.fixed_provider = Provider()
    return e,project,approval,calls


def test_committed_success_delivers_once_and_reads_do_not_dispatch(fixed):
    e,p,a,calls=fixed
    run=e.f.start(p,a)
    assert calls==["execute"]
    dispatch_fixed(e.ws,p,a,ATTEMPT,e.fixed_provider)
    assert run["status"]=="succeeded"
    assert calls==["execute","data","method","summary"]
    assert handoff.read_handoff(e.ws.root,p,a,ATTEMPT)["state"]=="returned"
    with e.ws.connection(readonly=True) as db:
        view=core.status(db,e.ws.root,p,a)
        assert view["state"]=="reviewed" and not view["summary"]["unresolved"]
        assert any("未形成 95% 探索区间" in text for text in view["summary"]["answered"])
        assert [r["status"] for r in view["roles"]]==["ok","ok"]
    assert e.f.start(p,a)==run
    handoff.deliver(e.ws,p,a,ATTEMPT,e.fixed_provider)
    assert calls==["execute","data","method","summary"]
    with pytest.raises(ValueError):
        handoff.read_handoff(e.ws.root,p,a,"8"*32)
    with pytest.raises(FileNotFoundError):
        handoff.trusted_result(e.ws.root,"9"*32,a,ATTEMPT)
    original=e.f.read(p)["original_text"]
    with e.ws.connection() as db:
        db.execute("UPDATE flow_sessions SET document=json_set(document,'$.original_text','later question') WHERE project_id=?",(p,))
    assert handoff.trusted_result(e.ws.root,p,a,ATTEMPT)["question"]==original
    e.monkeypatch.setattr("getpass.getuser",lambda:"other")
    with pytest.raises(PermissionError):
        handoff.read_handoff(e.ws.root,p,a,ATTEMPT)


def test_summary_and_handoff_commit_together(fixed, monkeypatch):
    e,p,a,calls=fixed
    e.f.start(p,a)
    summarize=core.summarize
    def after_commit(*args, **kwargs):
        summarize(*args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(core,"summarize",after_commit)
    with pytest.raises(KeyboardInterrupt):
        dispatch_fixed(e.ws,p,a,ATTEMPT,e.fixed_provider)
    assert handoff.read_handoff(e.ws.root,p,a,ATTEMPT)["state"]=="returned"
    result=e.client.get(f"/projects/{p}/runs/{a}/team-result-review").json()
    assert result["state"]=="reviewed" and result["summary"]
    dispatch_fixed(e.ws,p,a,ATTEMPT,e.fixed_provider)
    assert calls==["execute","data","method","summary"]


def test_summary_rolls_back_if_handoff_cannot_be_settled(fixed):
    e,p,a,_=fixed
    e.f.start(p,a)
    with e.ws.connection() as db:
        db.execute("""CREATE TRIGGER refuse_settle BEFORE UPDATE ON result_review_handoffs
            WHEN NEW.state='returned' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
    dispatch_fixed(e.ws,p,a,ATTEMPT,e.fixed_provider)
    assert handoff.read_handoff(e.ws.root,p,a,ATTEMPT)["state"]=="failed"
    result=e.client.get(f"/projects/{p}/runs/{a}/team-result-review").json()
    assert result["state"]=="partial" and result["summary"] is None


@pytest.mark.parametrize("mode",["failed","cancelled","no_provider","role_error","summary_error","conflict","ABORT","ROLLBACK"])
def test_isolated_failure_paths(fixed,mode,caplog):
    e,p,a,calls=fixed
    if mode in ("failed","cancelled"):
        e.terminal=mode
    elif mode=="no_provider":
        e.fixed_provider=None
    elif mode in ("ABORT","ROLLBACK"):
        with e.ws.connection() as db:
            db.execute(f"CREATE TRIGGER unavailable BEFORE INSERT ON result_review_handoffs BEGIN SELECT RAISE({mode},'fixture'); END")
    elif mode=="conflict":
        original=e.fixed_provider.role
        def conflict(role,packet):
            reply=original(role,packet)
            if role=="data":reply["status"]="conflict"
            return reply
        e.fixed_provider.role=conflict
    else:
        original=e.fixed_provider.role
        def fail(*args):
            if args[0]=="method":
                return original(*args)
            calls.append("broken")
            raise RuntimeError("fixture")
        setattr(e.fixed_provider,mode.split("_")[0],fail)
    assert e.f.start(p,a)["status"]==e.terminal
    if e.terminal=="succeeded":
        dispatch_fixed(e.ws,p,a,ATTEMPT,e.fixed_provider)
    with e.ws.connection(readonly=True) as db:
        assert json.loads(db.execute("SELECT document FROM flow_v2_starts").fetchone()[0])["status"]==e.terminal
        states=[r[0] for r in db.execute("SELECT state FROM result_review_handoffs")]
    if mode in ("role_error","summary_error","conflict"):
        assert states==(["returned"] if mode=="role_error" else ["failed"])
        with e.ws.connection(readonly=True) as db:
            view=core.status(db,e.ws.root,p,a)
        if mode=="role_error":
            assert [r["status"] for r in view["roles"]]==["failed","ok"] and view["summary"]
        elif mode=="summary_error":
            assert all(r["status"]=="ok" for r in view["roles"]) and view["summary"] is None
        else:
            assert view["state"]=="conflict" and "summary" not in calls
        before=list(calls)
        handoff.deliver(e.ws,p,a,ATTEMPT,e.fixed_provider)
        assert calls==before
    else:
        assert calls==["execute"]
        assert states==(["unavailable"] if mode=="no_provider" else [])
        if mode in ("ABORT","ROLLBACK"):
            assert "enqueue failed" in caplog.text
