"""Full local run boundary with prewritten numeric answers, never a research worker."""
import hashlib
import json
from pathlib import Path
from shutil import copyfile

import pandas as pd
import pytest

from app.api import research_lab as api
from app.research_lab import description, description_reporting, execution
from app.research_lab.admission import DESCRIPTION, definition_refs
from app.research_lab.planning import seal
from test_project_team_review_api import clients
from test_research_lab_description_plan import desc


@pytest.fixture
def synthetic_run(desc, monkeypatch):
    flow, project, pid, _, _ = desc
    root = flow.ws.root
    monkeypatch.setattr(api, "WORKSPACE_ROOT", root)
    plan = flow.prepare_plan(project, pid, expected_epoch=0)
    aid = flow.confirm_plan(project, plan["plan_hash"], expected_epoch=0)["approval_id"]
    attempt = "c"*32
    def fixed(snapshot, spec, runs, *, on_prepared, plan_binding, **_):
        out = Path(runs)/attempt
        published = out/"published"
        published.mkdir(parents=True)
        copyfile(snapshot, out/"snapshot.parquet")
        code = {f.name:execution.digest(f) for f in Path(execution.__file__).parent.glob("*.py")}
        resolved = dict(spec=spec,snapshot_sha256=execution.digest(out/"snapshot.parquet"),code=code,
                        environment={"fixture":"fixed"},python="fixture",plan_binding=plan_binding,
                        limits={k:plan["execution_budget"][k] for k in ("seconds","memory_bytes","output_bytes","threads")})
        execution.write_json(out/"resolved.json",resolved)
        scope=dict(symbols=["X"],calendar=spec["calendar"])
        result=dict(schema_version="daily_metric_description_result_v1",method=DESCRIPTION,
                    execution_status="succeeded",validation_status="exploratory",definition_ref=definition_refs(DESCRIPTION)[0],
                    scope=scope,scope_ref=seal(scope),source_ref=dict(snapshot_sha256=resolved["snapshot_sha256"],
                    execution_code_ref=seal(code),availability=spec["availability"]),sample_policy="ratio_only",unit="multiple",
                    quantile_interpolation="linear",observation_count=1,limitations=list(description.LIMITATIONS),
                    coverage=[dict(stock_code="X",candidate_count=21,valid_count=1,
                                   excluded=dict(insufficient_history=20,invalid_volume_window=0))],
                    statistics=[dict(stock_code="X",n=1,**dict.fromkeys(description.STATS,2.0))])
        execution.write_json(published/"result.json",result)
        execution.write_json(published/"bundle.json",description_reporting.build_bundle(result))
        pd.DataFrame([dict(stock_code="X",trade_date=spec["calendar"][-1],value=2.0)]).to_parquet(
            published/"observations.parquet",index=False)
        (published/"report.html").write_text("<h1>Synthetic</h1>",encoding="utf-8")
        ids=dict(attempt_id=attempt,inputs={n:execution.digest(out/n) for n in ("snapshot.parquet","resolved.json")},
                 fingerprint=hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest())
        on_prepared(ids)
        receipt=dict(**ids,status="succeeded",model_calls=0,directory=str(out),
                     artifacts={f.name:execution.digest(f) for f in published.iterdir()})
        execution.write_json(out/"attempt.json",receipt)
        return receipt
    monkeypatch.setattr(execution,"execute",fixed)
    return flow,project,aid,attempt


def _client(flow):
    from types import SimpleNamespace
    return clients(SimpleNamespace(ws=flow.ws), None)


def _url(project,aid):
    return f"/research-lab/projects/{project}/runs/{aid}/team-result-review"


class FixedReview:
    def __init__(self):
        self.calls=[]

    def role(self,role,packet):
        self.calls.append(role)
        assert packet["evidence"]["question"].startswith("只描述X")
        facts=packet["evidence"]["facts"]
        assert facts["coverage"][0]["candidate_count"]==21 and facts["statistics"][0]["n"]==1
        refs=["source","coverage"] if role=="data" else ["statistics","limitations"]
        return dict(status="ok",opinion="21 = 1 + 20。" if role=="data" else "能读本股样本，不能说明稳定性。",refs=refs)

    def summary(self,packet):
        self.calls.append("lead")
        return {key:list(values) for key,values in packet["choices"].items()}


def test_signal_to_review_and_changed_evidence(synthetic_run):
    f,p,a,t=synthetic_run
    fixed=FixedReview()
    run=f.start(p,a)
    from test_result_review_handoff import dispatch_fixed
    dispatch_fixed(f.ws,p,a,t,fixed)
    assert run["status"]=="succeeded" and sorted(fixed.calls)==["data","lead","method"]
    assert f.start(p,a)==run
    client=_client(f)
    dbhash=execution.digest(f.ws.db_path)
    def read():
        response=client.get(_url(p,a))
        assert response.status_code==200,response.text
        return response.json()
    view=read()
    assert (view["state"],view["attempt_id"],view["approval_id"])==("reviewed",t,a)
    assert any("2.0" in s for s in view["summary"]["answered"])
    assert view["summary"]["limitations"] and {i["role"] for i in view["roles"]}=={"data","method"}
    assert view==read() and dbhash==execution.digest(f.ws.db_path)
    (f.ws.root/"runs"/t/"published"/"report.html").write_text("changed fixture",encoding="utf-8")
    after=read()
    assert after["state"]=="conflict" and after["summary"] is None
    assert sorted(fixed.calls)==["data","lead","method"] and dbhash==execution.digest(f.ws.db_path)


def test_default_closed_no_transport_read_only(synthetic_run):
    f,p,a,t=synthetic_run
    assert f.start(p,a)["status"]=="succeeded"
    client=_client(f);path=_url(p,a)
    digest=execution.digest(f.ws.db_path)
    for _ in range(2):
        response=client.get(path)
        assert response.status_code==200,response.text
        v=response.json()
        assert (v["project_id"],v["approval_id"],v["attempt_id"])==(p,a,t)
        assert v["state"]=="unavailable" and v["summary"] is None
    assert digest==execution.digest(f.ws.db_path)
    assert client.get(_url("missing",a)).status_code==404
    assert client.get(_url(p,"0"*32)).status_code==404


@pytest.mark.parametrize("terminal",["failed","cancelled"])
def test_unsuccessful_run_never_enters_review(synthetic_run, terminal, monkeypatch):
    f,p,a,t=synthetic_run
    monkeypatch.setattr(execution,"execute",lambda *args,**kw:dict(status=terminal,attempt_id=t))
    assert f.start(p,a)["status"]==terminal
    with f.ws.connection(readonly=True) as db:
        assert not db.execute("SELECT 1 FROM result_review_handoffs").fetchone()
    view=_client(f).get(_url(p,a)).json()
    assert view["state"]=="not_applicable" and view["summary"] is None


def test_result_page_reads_the_triggered_review(synthetic_run):
    from concurrent.futures import ThreadPoolExecutor
    import runpy
    import subprocess
    from playwright.sync_api import expect,sync_playwright
    f,p,a,t=synthetic_run
    fixed=FixedReview()
    assert f.start(p,a)["status"]=="succeeded"
    from test_result_review_handoff import dispatch_fixed
    dispatch_fixed(f.ws,p,a,t,fixed)
    frontend=Path(__file__).resolve().parents[2]/"frontend"
    build=runpy.run_path(str(frontend/"tests/test_team_review_browser.py"))["BUILD"]
    entry=("import React from 'react'; import {createRoot} from 'react-dom/client'; "
           "import Result from './src/pages/ResearchRunResult';"
           f"createRoot(document.querySelector('main')).render(<Result project='{p}' approval='{a}' onClose={{()=>{{}}}}/>);")
    bundle=subprocess.run(["node","--input-type=module","-e",build],cwd=frontend,input=entry.encode(),
                          stdout=subprocess.PIPE,check=True).stdout
    origin="http://synthetic.invalid"
    client=_client(f)
    with ThreadPoolExecutor(1) as http,sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge")
        page=browser.new_page(service_workers="block")
        def handle(route):
            req=route.request
            if not req.url.startswith(origin+"/") or req.method!="GET":
                return route.abort()
            if req.url==origin+"/":
                return route.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
            if req.url==origin+"/qa.js":
                return route.fulfill(content_type="application/javascript",body=bundle)
            if req.url.startswith(origin+"/api/v2/research-lab/"):
                res=http.submit(client.get,req.url[len(origin+"/api/v2"):]).result()
                return route.fulfill(status=res.status_code,body=res.content,content_type=res.headers.get("content-type","application/json"))
            route.abort()
        page.route("**/*",handle)
        page.goto(origin)
        page.get_by_role("tab",name="团队复核").click()
        panel=page.get_by_role("tabpanel",name="结果团队复核")
        expect(panel).to_contain_text("21 = 1 + 20。")
        expect(panel).to_contain_text("能读本股样本，不能说明稳定性。")
        expect(panel.get_by_role("heading",name="负责人复核")).to_be_visible()
        expect(panel).to_contain_text("不代表全市场")
        assert sorted(fixed.calls)==["data","lead","method"]
        browser.close()
