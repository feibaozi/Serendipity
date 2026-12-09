"""Exercise only project selection and deferred history reads; all traffic is intercepted."""
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD


def test_project_selection_survives_reload_and_tab_return():
    frontend = Path(__file__).resolve().parents[1]
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
      import Lab from './src/pages/ResearchLab';createRoot(document.querySelector('main')).render(<Lab/>);"""
    js = subprocess.run(["node","--input-type=module","-e",BUILD],cwd=frontend,input=entry.encode(),
                        stdout=subprocess.PIPE,check=True).stdout
    origin = "http://navigation.invalid"
    b = "B+2"
    reads, unexpected, errors = [], [], []

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if req.method != "GET" or url.netloc != "navigation.invalid":
            unexpected.append((req.method,req.url))
            return route.abort()
        if url.path == "/":
            return route.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if url.path == "/qa.js":
            return route.fulfill(content_type="application/javascript",body=js)
        prefix = "/api/v2/research-lab/"
        if not url.path.startswith(prefix):
            unexpected.append(req.url)
            return route.abort()
        path = url.path[len(prefix):]
        reads.append(path)
        if path == "projects":
            return route.fulfill(json={"items":[dict(project_id=i,original_text=i,epoch=0) for i in ("A",b)]})
        if path == "assets":
            return route.fulfill(json={"items":[dict(asset_id="fixture",dataset=dict(symbols=[],horizon=5))]})
        if path == "datasets":
            return route.fulfill(json={"items":[]})
        if path in ("projects/A","projects/B%2B2"):
            code = "A" if path.endswith("/A") else b
            return route.fulfill(json=dict(project_id=code,original_text=code,answers=[],receipts=[],epoch=0))
        # Other panels see an unavailable service, not a live API.
        return route.fulfill(status=404,body="isolated")

    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge")
        page=browser.new_page(service_workers="block")
        page.context.route("**/*",serve)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(origin+"/?tool=research-lab&project=A&asset=fixture")
        topic=page.get_by_role("button").filter(has=page.get_by_text(b,exact=True))
        topic.click()
        expect(topic).to_have_attribute("aria-pressed","true")
        assert parse_qs(urlsplit(page.url).query)==dict(tool=["research-lab"],project=[b])
        page.reload()
        expect(topic).to_have_attribute("aria-pressed","true")
        expect(page.get_by_role("region",name="团队审阅").get_by_role("alert")).to_contain_text("404")
        assert "projects/B%2B2/team-review" in reads
        assert "assets/fixture" not in reads
        page.get_by_role("button",name="历史结果").click()
        expect(page.get_by_role("alert")).to_contain_text("404")
        assert reads.count("assets/fixture")==1
        page.get_by_role("button",name="当前课题",exact=False).click()
        expect(topic).to_have_attribute("aria-pressed","true")
        assert reads.count("assets/fixture")==1
        browser.close()
    assert not unexpected and not errors
