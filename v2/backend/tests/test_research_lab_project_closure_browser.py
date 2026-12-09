"""Browser QA for explicit, version-bound closure; no route reaches a live service."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass, field
import json
import re

import pytest
from playwright.sync_api import expect

import test_research_lab_description_evidence_browser as parent
from test_research_lab_description_evidence_browser import API, lab
from test_research_lab_closure_manifest_browser import bundle, digest, projection, seal, show
from test_research_lab_closure_preview_browser import delay_one_response
from test_research_lab_dialogue_u2 import env
from test_research_lab_live_result import published


@pytest.fixture(autouse=True)
def package_work(monkeypatch):
    monkeypatch.setattr(parent, "WORK", parent.WORK.with_name("p4b-project-closure-browser-qa"))


@dataclass
class Replay:
    page: object
    manifests: dict = field(default_factory=lambda: {p: projection(p) for p in ("QA-A", "QA-B")})
    calls: list = field(default_factory=list)
    handlers: dict = field(default_factory=dict)
    statuses: dict = field(default_factory=dict)
    reviews: dict = field(default_factory=dict)
    lose_confirmation: bool = False

    def on(self, method, project, route, handler):
        self.handlers[method, f"{API}projects/{project}/{route}"] = handler

    def dispatch(self, route):
        req = route.request
        handler = self.handlers.get((req.method, req.url))
        if handler is None:
            return route.fallback()
        body = req.post_data_json if req.post_data else None
        self.calls.append((req.method, req.url, body))
        return handler(route, body)

    def bodies(self, method, project, route):
        url = f"{API}projects/{project}/{route}"
        return [body for verb, path, body in self.calls if (verb, path) == (method, url)]

    def preview(self, project, route, body):
        decision = dict(project_id=project, manifest_hash=body["manifest_hash"], exclusions=body["exclusions"])
        review = dict(decision, preview_hash=digest(decision), can_close=True, blockers=[])
        self.reviews[project] = review
        route.fulfill(json=review)

    def confirm(self, project, route, body):
        review = self.reviews[project]
        receipt = {k: review[k] for k in ("project_id", "manifest_hash", "preview_hash", "exclusions")}
        manifest = deepcopy(self.manifests[project])
        receipt.update(epoch=manifest["epoch"], operator="qa", at="2026-11-21T10:30:00+00:00")
        receipt["receipt_hash"] = digest(receipt)
        self.statuses[project] = dict(project_id=project, closed=True, manifest=manifest, receipt=receipt)
        if self.lose_confirmation:
            return route.abort("failed")
        route.fulfill(json=self.statuses[project])


@pytest.fixture
def qa(lab):
    page, _, _, other_calls = lab
    replay = Replay(page)
    for project in replay.manifests:
        for run in replay.manifests[project]["runs"]:
            run["approval_id"] = digest(run["approval_id"])[:32]
            run["attempt_id"] = digest(run["attempt_id"])[:32]
        seal(replay.manifests[project])
        replay.statuses[project] = dict(project_id=project, closed=False, manifest=None, receipt=None)
        replay.on("GET", project, "closure-manifest",
                  lambda route, _, p=project: route.fulfill(json=replay.manifests[p]))
        replay.on("GET", project, "closure-status",
                  lambda route, _, p=project: route.fulfill(json=replay.statuses[p]))
        replay.on("POST", project, "closure-preview",
                  lambda route, body, p=project: replay.preview(p, route, body))
        replay.on("POST", project, "closure-confirmation",
                  lambda route, body, p=project: replay.confirm(p, route, body))
    downloads = []
    page.on("download", lambda d: downloads.append(d.suggested_filename))
    page.route("**/*", replay.dispatch)
    page.set_default_timeout(5000)
    yield replay
    assert not other_calls, "Unexpected API outside the closure contract"
    assert not downloads
    expect(page.locator("a[download]")).to_have_count(0)
    expect(page.get_by_role("button", name=re.compile("导出|生成最终"))).to_have_count(0)


def posts(qa, route, project="QA-A"):
    return qa.bodies("POST", project, route)


def double_activate(button):
    # Two synchronous activations also exercise the pre-render request lock.
    button.evaluate("b=>{b.click(); b.click()}")


def generate(panel):
    return panel.get_by_role("button", name="生成服务端结项预览")


def confirm(panel):
    return panel.get_by_role("button", name="确认结束此课题版本")


def open_panel(qa, project="QA-A"):
    panel = show(qa.page, project)
    expect(panel).to_contain_text(qa.manifests[project]["manifest_hash"])
    return panel


def test_explicit_preview_edit_and_new_source_clear_consent(qa):
    panel = open_panel(qa)
    m = qa.manifests["QA-A"]
    initial = m["manifest_hash"]
    assert qa.calls == [("GET", f"{API}projects/QA-A/closure-manifest", None)]
    generate(panel).click()
    consent = panel.get_by_test_id("closure-consent")
    expect(consent).not_to_be_checked()
    consent.check()
    expect(confirm(panel)).to_be_enabled()
    run = m["runs"][-1]
    item = panel.locator(f'article[data-approval-id="{run["approval_id"]}"]')
    item.get_by_role("combobox").select_option("duplicate")
    item.get_by_role("textbox").fill("已在前次证据中引用")
    expect(consent).to_have_count(0)
    assert posts(qa, "closure-preview") == [dict(manifest_hash=initial, exclusions=[])]
    generate(panel).click()
    expect(consent).not_to_be_checked()
    consent.check()
    item.get_by_role("textbox").fill("修订后的排除理由")
    expect(confirm(panel)).to_have_count(0)
    generate(panel).click()
    expect(consent).not_to_be_checked()
    consent.check()
    m["scope_hash"] = digest("updated source scope")
    seal(m)
    panel.get_by_role("button", name="刷新全课题清单").click()
    expect(panel).to_contain_text(m["manifest_hash"])
    expect(consent).to_have_count(0)
    expect(confirm(panel)).to_have_count(0)
    assert len(posts(qa, "closure-preview")) == 3
    generate(panel).click()
    expect(consent).not_to_be_checked()
    expect(confirm(panel)).to_be_disabled()
    assert posts(qa, "closure-preview")[-1] == dict(manifest_hash=m["manifest_hash"], exclusions=[])
    assert not posts(qa, "closure-confirmation")


@pytest.mark.parametrize("lost_response", [False, True], ids=["receipt", "unknown-then-status"])
def test_one_bound_confirmation_and_read_only_receipt(qa, lost_response):
    qa.lose_confirmation = lost_response
    panel = open_panel(qa)
    m = qa.manifests["QA-A"]
    aid = m["runs"][-1]["approval_id"]
    item = panel.locator(f'article[data-approval-id="{aid}"]')
    item.get_by_role("combobox").select_option("outside")
    item.get_by_role("textbox").fill("当前结项问题不覆盖该窗口")
    draft = dict(manifest_hash=m["manifest_hash"],
                 exclusions=[dict(approval_id=aid, kind="outside", reason="当前结项问题不覆盖该窗口")])
    double_activate(generate(panel))
    consent = panel.get_by_test_id("closure-consent")
    expect(consent).to_be_visible()
    expect(confirm(panel)).to_be_disabled()
    assert posts(qa, "closure-preview") == [draft]
    assert not posts(qa, "closure-confirmation")
    consent.check()
    expect(confirm(panel)).to_be_enabled()
    bound = dict(draft, preview_hash=qa.reviews["QA-A"]["preview_hash"], confirm_close=True)
    assert not posts(qa, "closure-confirmation")
    double_activate(confirm(panel))
    if lost_response:
        expect(panel).to_contain_text("不会自动重试")
        expect(generate(panel)).to_be_disabled()
        expect(confirm(panel)).to_have_count(0)
        assert not qa.bodies("GET", "QA-A", "closure-status")
        panel.get_by_role("button", name="查询结项状态").click()
    receipt = panel.get_by_test_id("closure-receipt")
    expect(receipt).to_be_visible()
    assert json.loads(receipt.locator(":scope > pre").inner_text()) == qa.statuses["QA-A"]["receipt"]
    frozen = panel.get_by_test_id("closure-frozen-manifest")
    frozen.locator("summary").click()
    assert json.loads(frozen.locator("pre").inner_text()) == m
    assert posts(qa, "closure-confirmation") == [bound]
    assert posts(qa, "closure-preview") == [draft]
    assert len(qa.bodies("GET", "QA-A", "closure-status")) == int(lost_response)
    expect(confirm(panel)).to_have_count(0)


def test_refresh_rejects_late_preview_and_foreign_response(qa):
    page = qa.page
    panel = open_panel(qa)
    url = f"{API}projects/QA-A/closure-preview"
    delay_one_response(page, url)
    generate(panel).click()
    page.wait_for_function("!!window.deliverOld")
    old = qa.reviews["QA-A"]["preview_hash"]
    m = qa.manifests["QA-A"]
    m["epoch"] += 1
    seal(m)
    panel.get_by_role("button", name="刷新全课题清单").click()
    expect(panel).to_contain_text(m["manifest_hash"])
    page.evaluate("async()=>{window.deliverOld();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
    expect(panel).not_to_contain_text(old)
    expect(panel.get_by_test_id("closure-consent")).to_have_count(0)
    qa.on("POST", "QA-A", "closure-preview", lambda r, body: r.fulfill(json=dict(
        body, project_id="QA-B", can_close=True, blockers=[], preview_hash=digest("foreign"))))
    generate(panel).click()
    expect(panel).to_contain_text("不一致")
    expect(panel.get_by_test_id("closure-consent")).to_have_count(0)
    assert not posts(qa, "closure-confirmation")


def test_foreign_or_late_status_never_unlocks_selected_project(qa):
    page = qa.page
    panel = open_panel(qa)
    status_url = f"{API}projects/QA-A/closure-status"
    delay_one_response(page, status_url)
    panel.get_by_role("button", name="查询结项状态").click()
    page.wait_for_function("!!window.deliverOld")
    panel = open_panel(qa, "QA-B")
    generate(panel).click()
    consent = panel.get_by_test_id("closure-consent")
    consent.check()
    page.evaluate("async()=>{window.deliverOld();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
    expect(consent).to_be_checked()
    expect(confirm(panel)).to_be_enabled()
    expect(panel).not_to_contain_text("未查到结项回执")
    qa.statuses["QA-B"] = qa.statuses["QA-A"]
    panel.get_by_role("button", name="查询结项状态").click()
    expect(panel).to_contain_text("归属")
    expect(panel.get_by_test_id("closure-receipt")).to_have_count(0)
    expect(confirm(panel)).to_have_count(0)
    assert not posts(qa, "closure-confirmation", "QA-B")
    assert not posts(qa, "closure-confirmation")


def test_two_pages_recover_actual_winner_after_lost_conflict(published, lab):
    e = published
    winner = lab[0]
    with winner.expect_popup() as popup:
        winner.evaluate("window.open(location.href, '_blank'); void 0")
    loser = popup.value
    loser.wait_for_function("!!window.show")
    pages = (winner, loser)
    reasons = ("已在同期样本复核中引用", "样本窗口不覆盖本次问题")
    pending, intents, traces = {}, {}, {p: [] for p in pages}
    base = f"/projects/{e.project}/"
    allowed = {"closure-manifest": "GET", "closure-preview": "POST",
               "closure-confirmation": "POST", "closure-status": "GET"}
    corrupt_owner = True
    with ThreadPoolExecutor(max_workers=1) as asgi:
        def handle(route):
            req = route.request
            suffix = req.url.removeprefix(API.rstrip("/") + base)
            if allowed.get(suffix) != req.method:
                return route.fallback()
            page = req.frame.page
            traces[page].append(suffix)
            if suffix == "closure-confirmation":
                intents[page] = req.post_data_json
                pending[page] = route
                return
            if req.method == "POST":
                result = asgi.submit(e.client.post, base+suffix, json=req.post_data_json).result()
            else:
                result = asgi.submit(e.client.get, base+suffix).result()
            if suffix == "closure-status" and corrupt_owner:
                # Correct envelope and winning hash, but the nested receipt is foreign.
                body = result.json()
                body["receipt"]["project_id"] = "0"*32
                return route.fulfill(json=body)
            route.fulfill(status=result.status_code, content_type="application/json", body=result.content)

        panels = []
        for page, reason in zip(pages, reasons):
            page.route("**/*", handle)
            panel = show(page, e.project)
            item = panel.locator(f'article[data-approval-id="{e.aid}"]')
            item.get_by_role("combobox").select_option("outside")
            item.get_by_role("textbox").fill(reason)
            generate(panel).click()
            panel.get_by_test_id("closure-consent").check()
            panels.append(panel)

        # Both pages have confirmed their own preview before either response is delivered.
        for page, panel in zip(pages, panels):
            with page.expect_request(API.rstrip("/") + base + "closure-confirmation"):
                confirm(panel).click()
        assert set(pending) == set(pages)
        assert intents[winner]["manifest_hash"] == intents[loser]["manifest_hash"]
        assert intents[winner]["preview_hash"] != intents[loser]["preview_hash"]
        for page, reason in zip(pages, reasons):
            assert intents[page]["exclusions"] == [dict(approval_id=e.aid, kind="outside", reason=reason)]
        path = base + "closure-confirmation"
        won = asgi.submit(e.client.post, path, json=intents[winner]).result()
        conflict = asgi.submit(e.client.post, path, json=intents[loser]).result()
        assert (won.status_code, conflict.status_code) == (200, 409)
        pending[winner].fulfill(json=won.json())
        pending[loser].abort("failed")
        w, l = panels
        expect(w.get_by_test_id("closure-receipt")).to_be_visible()
        expect(l).to_contain_text("不会自动重试")
        expect(l.get_by_test_id("closure-receipt")).to_have_count(0)
        query = l.get_by_role("button", name="查询结项状态")
        query.click()
        expect(l.get_by_role("status")).to_contain_text(re.compile("归属|不一致"))
        expect(l.get_by_test_id("closure-receipt")).to_have_count(0)
        expect(l.get_by_test_id("closure-frozen-manifest")).to_have_count(0)
        expect(l.get_by_test_id("closure-conflict")).to_have_count(0)
        corrupt_owner = False
        query.click()
        receipt = l.get_by_test_id("closure-receipt")
        expect(receipt).to_be_visible()
        expect(l.get_by_test_id("closure-conflict")).to_have_text("另一份清单已锁定，本次提交未生效")
        actual = json.loads(receipt.locator("pre").inner_text())
        assert actual == won.json()["receipt"]
        assert actual["exclusions"] == intents[winner]["exclusions"]
        frozen = l.get_by_test_id("closure-frozen-manifest")
        frozen.locator("summary").click()
        assert json.loads(frozen.locator("pre").inner_text()) == won.json()["manifest"]
        expect(confirm(l)).to_have_count(0)
        requests = ["closure-manifest", "closure-preview", "closure-confirmation"]
        assert traces == {winner: requests, loser: requests + ["closure-status"]*2}
        loser.close()
