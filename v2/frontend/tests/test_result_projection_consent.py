"""Fixed start-form requests; never start a real service or calculation."""
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD


def test_separate_unchecked_projection_consent():
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
      import Run from './src/pages/ResearchRun';createRoot(document.querySelector('main')).render(
      <Run project="fixture" revision={1} disabled={false} onBusy={()=>{}} onState={()=>{}}/>);"""
    js = subprocess.run(["node","--input-type=module","-e",BUILD], cwd=Path(__file__).resolve().parents[1],
                        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    posts = []
    def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/":
            return route.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/test.js"></script>')
        if path == "/test.js":
            return route.fulfill(content_type="application/javascript",body=js)
        if path.endswith("/chain"):
            return route.fulfill(json={"chain":None})
        if path.endswith("/runs"):
            return route.fulfill(json=dict(active_approval_id="a"*32,can_start=True,items=[],reasons=[]))
        if path.endswith("/start") and route.request.method=="POST":
            posts.append(route.request.post_data_json)
            return route.fulfill(json={})
        return route.abort()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(service_workers="block")
        page.context.route("**/*", serve)
        for mode in ("none","standard","correction"):
            page.goto("http://projection.invalid/")
            review = page.get_by_role("checkbox",name="可选：",exact=False)
            expect(review).not_to_be_checked()
            correction=page.get_by_role("checkbox",name="另行允许引用补正",exact=False)
            expect(correction).to_have_count(0)
            if mode!="none":
                review.check()
                expect(correction).not_to_be_checked()
                if mode=="correction":
                    correction.check()
                    review.uncheck()
                    review.check()
                    expect(correction).not_to_be_checked()
                    correction.check()
            start = page.get_by_role("button",name="启动研究",exact=True)
            expect(start).to_be_disabled()
            page.get_by_role("checkbox",name="我确认现在启动",exact=False).check()
            with page.expect_request("**/start"):
                start.click()
            expect(review).not_to_be_checked()
        browser.close()
    assert len(posts)==3 and "result_review" not in posts[0]
    assert posts[1]["result_review"]==dict(confirm_projection=True,max_calls=3,max_tokens=1281024,max_cost_micros=9639936)
    assert posts[2]["result_review"]==dict(confirm_projection=True,allow_ref_correction=True,max_calls=7,
                                           max_tokens=2989056,max_cost_micros=22493184)

