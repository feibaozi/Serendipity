"""Real result page, synthetic GET projections, no server or research workspace."""
from pathlib import Path
import subprocess

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD


def test_read_only_result_review_switching():
    frontend = Path(__file__).resolve().parents[1]
    entry = """
import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
import Result from './src/pages/ResearchRunResult';
function App(){const [a,set]=useState('A');return <><button onClick={()=>set('B')}>切换批准</button>
  <Result project="P" approval={a} onClose={()=>{}}/></>}
createRoot(document.querySelector('main')).render(<App/>);
"""
    bundle = subprocess.run(["node","--input-type=module","-e",BUILD],cwd=frontend,
                            input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    origin = "http://result-review.invalid/"
    prefix = origin+"api/v2/research-lab/projects/P/runs/"
    reviews, unexpected = [], []
    data = dict(state="reviewed", reason=None,
                roles=[dict(role=r,status="returned",opinion=r+"独立意见") for r in ("method","data")],
                summary=dict(answered=["仅限甲记录"],unresolved=["口径待定"],limitations=["范围有限"]))

    def handle(route):
        req = route.request
        if req.method=="GET":
            if req.url==origin:
                return route.fulfill(body='<meta charset=utf-8><main></main><script src="/qa.js"></script>',content_type="text/html")
            if req.url==origin+"qa.js":
                return route.fulfill(body=bundle,content_type="application/javascript")
            if req.url.startswith(prefix):
                approval, path = req.url[len(prefix):].split("/",1)
                identity=dict(project_id="P",approval_id=approval,attempt_id="run"+approval,plan_hash="plan"+approval)
                if path=="result":
                    return route.fulfill(json=dict(provenance=identity,bundle=dict(schema_version="research_description_bundle_v1",
                        observation_count=0,summary="",conclusion_type="descriptive_result")))
                if path=="artifacts/report.html":
                    return route.fulfill(content_type="text/html",body="<p>合成报告</p>")
                if path=="team-result-review":
                    reviews.append(approval)
                    return route.fulfill(json={**identity,**data})
        unexpected.append((req.method,req.url))
        route.abort()

    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge")
        page=browser.new_page(service_workers="block")
        page.context.route("**/*",handle)
        page.goto(origin)
        team=page.get_by_role("tab",name="团队复核")
        report=page.get_by_role("tab",name="研究报告")
        panel=page.get_by_role("tabpanel",name="结果团队复核")
        expect(team).to_be_visible()
        assert not reviews
        team.click()
        for value in ("数据复核","方法复核","data独立意见","method独立意见","负责人复核","仅限甲记录","口径待定","范围有限"):
            expect(panel).to_contain_text(value)
        page.get_by_role("button",name="切换批准").click()
        expect(report).to_have_attribute("aria-selected","true")
        expect(page.get_by_text("仅限甲记录")).to_have_count(0)
        data.update(state="conflict",reason="证据相互矛盾")
        team.click()
        expect(panel.get_by_role("status")).to_have_text("证据冲突")
        expect(panel).to_contain_text("口径待定")
        expect(panel).not_to_contain_text("仅限甲记录")
        expect(panel).not_to_contain_text("通过")
        expect(panel.get_by_role("button")).to_have_count(0)
        for key, stale in (("project_id","other"),("approval_id","A"),("attempt_id","runA"),("plan_hash","planA")):
            report.click()
            data[key]=stale
            team.click()
            expect(panel.get_by_role("alert")).to_contain_text("不一致")
            del data[key]
        for state,label in (("not_reviewed","尚未复核"),("not_applicable","不适用"),("unavailable","未配置"),
                            ("pending","待回执"),("partial","部分复核")):
            report.click()
            data.update(state=state,reason="当前原因",roles=[],summary=None,attempt_id="runB" if state=="partial" else None)
            team.click()
            expect(panel.get_by_role("status")).to_have_text(label)
            expect(panel).to_contain_text("当前原因")
        assert reviews==["A"]+["B"]*10 and not unexpected
        report.click()
        data.update(state="pending",reason="后台已领取",attempt_id="runB")
        team.click()
        expect(panel.get_by_role("status")).to_have_text("待回执")
        data.update(state="reviewed",reason=None,
                    roles=[dict(role=r,status="ok",opinion="固定回执") for r in ("method","data")],
                    summary=dict(answered=["本次结果复核已返回"],unresolved=[],limitations=[]))
        expect(panel).to_contain_text("本次结果复核已返回")
        assert reviews==["A"]+["B"]*12 and not unexpected
        browser.close()
