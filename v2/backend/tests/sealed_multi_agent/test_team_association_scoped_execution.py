"""Offline team receipts, real scoped association subprocess, no production enrollment."""
import asyncio
import json

import httpx
import pandas as pd
import pytest

from app.api import research_lab as api, research_team_worker as worker
from app.main import create_app
from app.research_lab import execution, model_channel, result_review_handoff as handoff, team_compute_authority as h3
from app.research_lab.admission import ASSOCIATION
from app.research_lab.planning import digest, seal
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch_summary import answer


class GeneratedAssociation(h3._IsolatedComputeWorkspace):
    def _write_fixture(self, stream):
        days = pd.bdate_range("2025-01-01", periods=100).strftime("%Y-%m-%d").tolist()
        pd.DataFrame([dict(stock_code="SIM", trade_date=day, volume=500. if i % 7 == 0 else 100.,
                           close=10. + i / 10, adj_factor=1.) for i, day in enumerate(days)]).to_parquet(stream,index=False)
        return dict(symbols=["SIM"], calendar=days, calendar_basis="Synthetic fixture calendar",
                    semantics=dict(source_label="Generated",source_basis="Synthetic fixture only",confirmed=True,
                                   research_allowed=True,volume_unit="lot",adjustment="close_times_factor",
                                   available_time="unknown",availability_basis=""))


@pytest.mark.parametrize("mode", ["fixed", "waiting", "failed"])
def test_same_project_plan_to_one_h3_attempt(tmp_path, monkeypatch, mode):
    fixture = GeneratedAssociation(tmp_path/"h3", ROUTE)
    flow = fixture.flow
    root = flow.ws.root
    question = "Compare the two synthetic cohorts retrospectively."
    params = {"lookback_sessions":20, "threshold":2, "horizon_sessions":5}
    scope = dict(question_hash=seal(question),source_hash=fixture.source_hash,symbols=["SIM"],tools=["prepare_plan"],
                 methods=[dict(method_id=ASSOCIATION,parameters={k:dict(minimum=v,maximum=v) for k,v in params.items()})])
    project, chain, grant = fixture.create_topic(question,dict(action="execute",scope=scope),
                                                confirmed_by=flow.owner,ttl_seconds=600)
    monkeypatch.setattr(api,"WORKSPACE_ROOT",root)
    monkeypatch.setattr(api,"configured_route",lambda: ROUTE)
    monkeypatch.setattr(worker,"configured_route",lambda: ROUTE)
    monkeypatch.setattr(model_channel,"send_once",lambda *a,**kw: pytest.fail("no model transport"))
    calls = []
    class Fixed:
        def lead(self, packet):
            calls.append("lead")
            assert "confirmed_association" in json.loads(packet["materials"]["dataset"])
            return dict(delivery_ref="_question",assignments=[dict(role=r,refs=["dataset"],
                checks=["source_scope" if r=="data" else "method_fit"],depends_on=["data"] if r=="method" else [])
                for r in ("data","method")])
        def role(self,role,packet):
            calls.append(role)
            if role=="data":
                return dict(observed="Metadata admits this synthetic comparison.",refs=["dataset"],limits=[])
            return dict(disposition="design",method_id=ASSOCIATION,reason="Matches registration.",decision_use="Compare means.",
                        pilot=dict(unit="Stock day",uncertainty="Coverage",stop="No pairs"),
                        delivery_change=dict(type="unchanged",affects=[],proposal="Keep.",reason="Same scope."))
        def summary(self,packet):
            calls.append("summary")
            return answer(packet["evidence"],"prepare_plan")
    fixed = Fixed()
    fixed.chain = chain
    app = create_app()
    app.dependency_overrides[api.team_review_provider] = lambda: (lambda **kw:fixed)
    monkeypatch.setattr(worker,"team_provider",lambda *a,**kw:fixed)
    asgi = httpx.ASGITransport(app=app,client=("127.0.0.1",12000))
    async def request(method,path,**kw):
        async with httpx.AsyncClient(transport=asgi,base_url="http://127.0.0.1") as c:
            return await c.request(method,f"/api/v2/research-lab/projects/{project}/"+path,**kw)
    def get(path):
        r=asyncio.run(request("GET",path))
        r.raise_for_status()
        return r.json()
    def post(path,body):
        return asyncio.run(request("POST",path,json=body))
    path="team-review/association-selection"
    fields=get(path)["fields"]
    draft=post(path+"/draft",dict(fields=fields)).json()
    post(path+"/confirm",dict(fields=fields,expected_draft=draft["draft_hash"],confirm_selection=True)).raise_for_status()
    post("team-review/jobs",dict(review_version=get("team-review")["review_version"],allow_role_projection=True)).raise_for_status()
    assert worker.consume_one(root)
    job,=get("team-review/jobs")
    plan=get("plan")
    assert job["state"]=="completed" and plan["current"] and plan["approval"] is None
    target=job["plan"]["plan_hash"]
    assert plan["plan"]["plan_hash"]==target and plan["plan"]["project_id"]==project
    assert calls==["lead","data","method","summary"]
    assert post("start",dict(approval_id=grant,chain_id=chain,round_number=1,confirm_start=True)).status_code==409
    with pytest.raises(ValueError):
        flow._start(project,grant,chain,1,scope_plan_hash="0"*64)
    with flow.ws.connection(readonly=True) as db:
        assert db.execute("SELECT consumed_plan FROM team_compute_grants").fetchone()[0] is None
        assert db.execute("SELECT count(*) FROM chain_compute_links").fetchone()[0]==0
    review_calls=[]
    class FixedResult:
        def role(self,role,packet):
            review_calls.append(role)
            assert packet["evidence"]["question"]==question
            return dict(status="ok",opinion="Synthetic review",refs=["source","coverage"] if role=="data"
                        else ["statistics","limitations"])
        def summary(self,packet):
            review_calls.append("summary")
            return {k:list(v) for k,v in packet["choices"].items()}
    if mode=="failed":
        def fail(*args,**kwargs):
            raise OSError("isolated computation failure")
        monkeypatch.setattr(execution,"execute",fail)
    run=flow._start(project,grant,chain,1,scope_plan_hash=target)
    review_path=f"runs/{grant}/team-result-review"
    if mode=="failed":
        assert run["status"]=="failed" and get(review_path)["state"]=="not_applicable"
        with flow.ws.connection(readonly=True) as db:
            assert db.execute("SELECT count(*) FROM result_review_handoffs").fetchone()[0]==0
        assert review_calls==[]
        return
    assert run["status"]=="succeeded",run
    receipt=run["run_receipt"]
    bound=run["attempt_binding"]
    if mode=="fixed":
        assert not review_calls
        from test_result_review_handoff import dispatch_fixed
        dispatch_fixed(flow.ws,project,grant,bound["attempt_id"],FixedResult())
    assert all(receipt[k]==v for k,v in bound.items()) and run["scope_grant"]==grant
    folder=root/"runs"/bound["attempt_id"]
    assert bound["inputs"]["resolved.json"]==digest(folder/"resolved.json")
    assert json.loads((folder/"resolved.json").read_bytes())["plan_binding"]["plan_hash"]==target
    assert (folder/"published"/"report.html").is_file() and (folder/"published"/"samples.parquet").is_file()
    monkeypatch.setattr(execution,"execute",lambda *a,**kw:pytest.fail("duplicate computation"))
    assert flow._start(project,grant,chain,1,scope_plan_hash=target)==run
    assert get(f"runs/{grant}/result")["provenance"]["attempt_id"]==bound["attempt_id"]
    view=get(review_path)
    assert get(review_path)==view
    handoff.deliver(flow.ws,project,grant,bound["attempt_id"],FixedResult())
    if mode=="fixed":
        assert view["state"]=="reviewed" and not view["summary"]["unresolved"]
        answered=view["summary"]["answered"]
        assert any("交集样本有效数" in text for text in answered)
        assert any("事件组=" in text for text in answered)
        assert any("等权平均收益差" in text and "百分点" in text for text in answered)
        assert review_calls==["data","method","summary"]
    else:
        assert view["state"]=="unavailable" and review_calls==[]
    with flow.ws.connection(readonly=True) as db:
        assert db.execute("SELECT consumed_plan FROM team_compute_grants").fetchone()[0]==target
        for table,count in (("flow_v2_approvals",0),("chain_compute_links",1),("flow_v2_starts",1),("model_receipts",0)):
            assert db.execute("SELECT count(*) FROM "+table).fetchone()[0]==count
        assert [r[0] for r in db.execute("SELECT state FROM result_review_handoffs")]==[
            "returned" if mode=="fixed" else "unavailable"]
    if mode=="waiting":
        # Even a pending queue row cannot substitute for the actual published artifact.
        with flow.ws.connection() as db:
            db.execute("UPDATE result_review_handoffs SET state='pending'")
        (folder/"published"/"samples.parquet").write_bytes(b"invalid")
        handoff.deliver(flow.ws,project,grant,bound["attempt_id"],FixedResult())
        assert not review_calls and get(review_path)["state"]=="conflict"
    else:
        with flow.ws.connection() as db:
            db.execute("UPDATE team_compute_grants SET consumed_plan=NULL")
        assert get(review_path)["state"]=="conflict"
        assert not asyncio.run(request("GET",f"runs/{grant}/result")).is_success
