"""Exercise the page's HTTP commands against an isolated registered snapshot."""
import json
import runpy
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

from app.api import research_lab as api, research_role_transport as transport
from app.research_lab import team_description_plan as bridge
from test_project_team_review_api import clients
from test_research_lab_data_registration import commit, e
from test_research_lab_dialogue_u2 import ROUTE
from test_team_dispatch_summary import answer
from test_research_role_transport import chain


def test_single_review_command_then_bound_pending_plan(e, monkeypatch):
    monkeypatch.setattr(api, "WORKSPACE_ROOT", e.ws.root)
    monkeypatch.setattr(api, "configured_route", lambda: ROUTE)
    calls = []

    class Fixed:
        def lead(self, packet):
            calls.append("lead")
            assert packet["question"] == bridge.REGISTERED_QUESTION
            return dict(delivery_ref="_question",
                        assignments=[dict(role=r, checks=["source_scope" if r=="data" else "method_fit"], refs=[bridge.SOURCE],
                                          depends_on=["data"] if r == "method" else []) for r in bridge.ROLES])

        def role(self, role, packet):
            calls.append(role)
            if role == "data":
                return dict(observed="Registered scope.", refs=[bridge.SOURCE], limits=[])
            return dict(disposition="design", reason="Registered description.", decision_use="Report coverage.",
                        method_id=bridge.DESCRIPTION, pilot=dict(uncertainty="Coverage", unit="Stock-day", stop="Missing"),
                        delivery_change=dict(type="unchanged", affects=[], proposal="Keep.", reason="Fits."))

        def summary(self, packet):
            calls.append("summary")
            return answer(packet["evidence"], "prepare_plan")

    pid = e.f.create(bridge.REGISTERED_QUESTION, commit(e)["dataset_id"])
    chain(e, pid)
    monkeypatch.setattr(transport.model_channel, "configured_route", lambda: ROUTE)
    def fixed_wire(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(":")[1]
        fixed = Fixed()
        if slot in ("lead", "summary"):
            raw = getattr(fixed, slot)(json.loads(messages[1]["content"]))
        else:
            raw = fixed.role(slot, messages)
        return dict(content=json.dumps(raw), finish_reason="stop", usage=dict(prompt_tokens=10, completion_tokens=20))
    monkeypatch.setattr(transport.model_channel, "send_once", fixed_wire)
    client = clients(e, None)
    path = f"/research-lab/projects/{pid}/team-review"
    version = client.get(path).json()["review_version"]
    body = dict(review_version=version, allow_role_projection=True)
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    ui = runpy.run_path(str(frontend / "tests/test_team_review_browser.py"))
    entry = """import React from 'react'; import {createRoot} from 'react-dom/client';
    import Team from './src/pages/ResearchTeamReview';
    createRoot(document.querySelector('main')).render(<Team project=%s revision={0}/>);""" % json.dumps(pid)
    bundle = subprocess.run(["node", "--input-type=module", "-e", ui["BUILD"]], cwd=frontend,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    seen = {}
    origin = "http://entry.invalid"
    with ThreadPoolExecutor(1) as http, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        page = browser.new_page(service_workers="block")
        def handle(route):
            request = route.request
            if request.url == origin+"/":
                return route.fulfill(body='<meta charset=utf-8><main></main><script src="/qa.js"></script>',content_type="text/html")
            if request.url == origin+"/qa.js":
                return route.fulfill(body=bundle,content_type="application/javascript")
            assert request.url in (origin+"/api/v2"+path, origin+"/api/v2"+path+"/plan")
            url = request.url[len(origin+"/api/v2"):]
            result = (http.submit(client.get, url) if request.method == "GET" else
                      http.submit(client.post, url, json=request.post_data_json)).result()
            assert result.is_success, result.text
            seen[(request.method,url)] = result.json()
            route.fulfill(status=result.status_code,body=result.content,content_type="application/json")
        page.route("**/*",handle)
        page.goto(origin)
        start = page.get_by_role("button",name="启动团队审阅")
        expect(start).to_be_disabled()
        page.get_by_role("checkbox").check()
        start.click()
        page.get_by_role("button",name="预览子课题计划").click()
        expect(page.get_by_role("link",name="查看子课题计划")).to_be_visible()
        expect(page.get_by_role("link",name="查看子课题计划")).to_have_attribute(
            "href","/?tool=research-lab&project="+seen[("POST",path+"/plan")]["project_id"])
        browser.close()
    state = seen[("POST",path)]
    assert state["state"] == "summarized" and state["can_prepare_plan"]
    assert client.post(path, json=body).json() == state == client.get(path).json()
    assert calls == ["lead", "data", "method", "summary"]
    binding = dict(review_version=version, summary_receipt=state["summary_receipt"])
    assert client.post(path+"/plan", json=dict(binding, summary_receipt="0"*64)).status_code == 409
    response = client.post(path+"/plan", json=binding)
    assert response.status_code == 200, response.text
    plan = response.json()
    assert plan == client.post(path+"/plan", json=binding).json()
    assert plan["project_id"] != pid and plan["status"] == "ready_for_confirmation"
    assert not plan["approved"] and not plan["execution_started"]
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT COUNT(*) FROM flow_v2_plans").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM model_receipts").fetchone()[0] == 4
        for name in ("flow_v2_approvals", "flow_v2_starts"):
            assert db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] == 0
