"""Browser -> real local ASGI routes -> isolated journal; no HTTP listener or model."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import runpy
import subprocess

from playwright.sync_api import sync_playwright, expect
from test_project_team_review_api import clients
from test_project_team_summary_api import FixedSummary
from test_research_lab_dialogue_u2 import env


def test_leave_and_return_to_partially_failed_round(env):
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    ui = runpy.run_path(str(frontend / "tests/test_team_review_browser.py"))
    project = env.f.create("合成课题：哪些分组有足够覆盖？", env.d["dataset_id"])
    entry = ui["ENTRY"].replace("['A','B']", repr([project]))
    bundle = subprocess.run(["node","--input-type=module","-e",ui["BUILD"]], cwd=frontend,
                            input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    fixed = FixedSummary(False, "method")
    client = clients(env, fixed)
    origin = "http://round.invalid"
    url = origin + "/?project=" + project
    review = f"/research-lab/projects/{project}/team-review"
    summary = review + "/summary"
    writes, reads, unexpected = [], [], []
    with ThreadPoolExecutor(1) as http, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(service_workers="block")
        def handle(route):
            request = route.request
            if request.url == url:
                return route.fulfill(body='<meta charset=utf-8><main></main><script src="/qa.js"></script>',content_type="text/html")
            if request.url == origin+"/qa.js":
                return route.fulfill(body=bundle,content_type="application/javascript")
            if not request.url.startswith(origin+"/api/v2/research-lab/"):
                return route.abort()
            path = request.url[len(origin+"/api/v2"):]
            if request.method=="POST" and path in (review, summary):
                writes.append((path, request.post_data_json))
                result = http.submit(client.post,path,json=request.post_data_json).result()
            elif request.method=="GET":
                result = http.submit(client.get,path).result()
                if path == review and result.is_success:
                    reads.append(result.json())
            else:
                unexpected.append((request.method, path))
                return route.abort()
            route.fulfill(status=result.status_code,body=result.content,content_type="application/json")
        page.context.route("**/*",handle)
        page.goto(url)
        panel = page.get_by_role("region",name="团队审阅")
        start = panel.get_by_role("button", name="启动团队审阅")
        summarize = panel.get_by_role("button", name="请求负责人汇总")
        advice = panel.get_by_role("region", name="负责人汇总建议")
        expect(start).to_be_visible()
        version = reads[-1]["review_version"]
        assert not writes
        panel.get_by_role("checkbox").check()
        start.click()
        expect(panel).to_contain_text("待汇总")
        for leave in (False, True):
            if leave:
                page.goto("about:blank")
                page.goto(url)
            else:
                page.reload()
            expect(panel).to_contain_text("No observation rows.")
            expect(panel).to_contain_text("TimeoutError")
        pending = reads[-1]
        assert pending["state"] == "awaiting_summary" and pending["review_version"] == version
        assert {t["role"]: (t["status"], t["depends_on"]) for t in pending["tasks"]} == {
            "data": ("returned", []), "method": ("failed", [])}
        assert writes == [(review, {"review_version": version, "allow_role_projection": True})]
        assert sorted(fixed.calls) == ["data", "lead", "method"]
        expect(advice).to_have_count(0)
        panel.get_by_role("checkbox").check()
        summarize.click()
        for reload in (False, True):
            if reload:
                page.reload()
            expect(panel.get_by_role("status")).to_have_text("已汇总")
            expect(advice.get_by_role("heading", name="数据 · 采纳")).to_be_visible()
            expect(advice.get_by_text("等待材料", exact=True)).to_be_visible()
            expect(panel).to_contain_text("TimeoutError")
            expect(summarize).to_have_count(0)
            expect(advice.get_by_role("button")).to_have_count(0)
        assert reads[-1]["summary"]["next_step"] == "wait_material"
        assert writes == [(review, {"review_version": version, "allow_role_projection": True}),
                          (summary, {"review_version": version, "summary_version": pending["summary_version"], "allow_role_projection": True})]
        assert not unexpected and not env.calls
        browser.close()
