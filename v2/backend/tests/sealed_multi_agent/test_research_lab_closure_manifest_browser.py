"""Isolated browser contract for the project-wide, read-only closure manifest."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import re
import subprocess

import pytest
from playwright.sync_api import expect
from app.research_lab.planning import seal as digest

import test_research_lab_description_evidence_browser as parent
from test_research_lab_description_evidence_browser import API, lab
from test_research_lab_closure_preview_browser import delay_one_response
from test_research_lab_closure_manifest import get, seed
from test_research_lab_dialogue_u2 import env
from test_research_lab_live_result import published


@pytest.fixture(scope="module")
def bundle():
    build = """
      import {build,normalizePath} from 'vite'; import {resolve} from 'node:path';
      const entry=normalizePath(resolve('manifest-qa.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Manifest from './src/pages/ResearchProjectClosurePreview';
        const root=createRoot(document.querySelector('main'));
        window.show=project=>root.render(<Manifest project={project}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('manifest-qa.tsx')?entry:null,
          load:id=>id===entry?source:null}],define:{'process.env.NODE_ENV':'"production"'},
        build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """
    return subprocess.run(["node", "--input-type=module", "-e", build], cwd=parent.FRONTEND,
                          stdout=subprocess.PIPE, check=True).stdout


@pytest.fixture(autouse=True)
def package_work(monkeypatch):
    monkeypatch.setattr(parent, "WORK", parent.WORK.with_name("p4b-manifest-browser-qa"))


def no_persistence(page):
    assert page.evaluate("""async()=>[localStorage.length, sessionStorage.length,
      (await indexedDB.databases()).length,window.caches?(await caches.keys()).length:0,document.cookie]""") == [0, 0, 0, 0, ""]


def endpoint(project):
    return f"{API}projects/{project}/closure-manifest"


@pytest.fixture
def isolated(lab):
    page, _, _, _ = lab
    replies, calls, network = {}, [], []
    page.context.on("request", lambda r: network.append((r.method, r.url, r.post_data, r.headers)))
    downloads = []
    page.on("download", lambda d: downloads.append(d.suggested_filename))

    def route(r):
        if r.request.method == "GET" and r.request.url in replies:
            calls.append(r.request.url)
            return r.fulfill(json=replies[r.request.url])
        r.fallback()

    page.route("**/*", route)
    page.set_default_timeout(5000)
    yield page, replies, calls
    assert not downloads
    assert all(method == "GET" and not body for method, _, body, _ in network)
    assert all(url in {*replies, parent.ORIGIN, parent.ORIGIN+"qa.js"} for _, url, _, _ in network)
    assert "QA-LOCAL-REASON" not in repr(network)
    no_persistence(page)


def seal(m):
    for r in m["runs"]:
        r["review_hash"] = digest({k: v for k, v in r.items() if k != "review_hash"})
    m["manifest_hash"] = digest({k: v for k, v in m.items() if k != "manifest_hash"})
    return m


def projection(project, size=4):
    runs = []
    for i in range(size):
        status = ("failed", "cancelled")[i] if i < 2 else "succeeded"
        runs.append(dict(project_id=project, approval_id=f"{project}-approval-{i:03}",
                         attempt_id=f"{project}-attempt-{i:03}", status=status,
                         disposition="include" if status == "succeeded" else "history",
                         reason="verified_result" if status == "succeeded" else status, blockers=[]))
    return seal(dict(schema_version="closure_manifest_v1", project_id=project, run_count=size, runs=runs,
                     original_question="隔离清单问题", epoch=1, scope_hash=None, blockers=[]))


def show(page, project):
    page.evaluate("project=>window.show(project)", project)
    panel = page.get_by_test_id("research-project-closure-preview")
    panel.locator(":scope > summary").click()
    return panel


def row(panel, r):
    return panel.locator(f'article[data-approval-id="{r["approval_id"]}"]')


def reconcile(panel, m, excluded=()):
    # Inspect the visible disposition of every article, not just the summary or hidden JSON.
    actual = panel.locator("article").evaluate_all("""els=>els.map(el=>[
      el.dataset.approvalId,el.querySelector('h5 code').innerText,
      el.querySelector('p code').innerText,el.querySelectorAll('p')[1].innerText])""")
    labels = {"include": "纳入研究证据", "history": "仅留过程历史", "exclude": "显式排除"}
    expected = []
    for r in m["runs"]:
        aid = r["approval_id"]
        label = labels["exclude" if aid in excluded else r["disposition"]]
        expected.append((aid, aid, r["attempt_id"], "处置："+label))
    assert Counter(map(tuple, actual)) == Counter(expected)
    counts = Counter(v[-1].removeprefix("处置：") for v in expected)
    for label in labels.values():
        expect(panel).to_contain_text(re.compile(f"{label}：{counts[label]}[；。]"))
    expect(panel).to_contain_text(f"账本启动总数：{len(expected)}；已枚举：{len(expected)}")
    expect(panel).to_contain_text("计数对账一致。")


def changes(panel, added=(), removed=(), changed=()):
    diff = panel.get_by_role("region", name="审阅差异")
    for label, ids in [("新增", added), ("移除", removed), ("变更", changed)]:
        expect(diff.get_by_text(label+"：", exact=False)).to_have_text(
            f"{label}：{len(ids)}" + (" · "+"、".join(ids) if ids else ""))
    expect(diff).to_contain_text("须重新审阅" if added or removed or changed else "无变化")


def test_real_isolated_route_manifest_renders_default_dispositions(published, isolated):
    page, replies, calls = isolated
    e = published
    cancelled = seed(e, e.project, 777, "cancelled")
    with ThreadPoolExecutor(max_workers=1) as pool:
        response = pool.submit(get, e).result()
    assert response.status_code == 200, response.text
    m = response.json()
    assert m["project_id"] == e.project and m["run_count"] == len(m["runs"]) == 2
    assert {r["approval_id"]: (r["status"], r["disposition"]) for r in m["runs"]} == {
        e.aid: ("succeeded", "include"), cancelled: ("cancelled", "history")}
    url = endpoint(e.project)
    replies[url] = m
    panel = show(page, e.project)
    expect(panel.get_by_text(m["manifest_hash"], exact=True)).to_be_visible()
    reconcile(panel, m)
    for r in m["runs"]:
        item = row(panel, r)
        if r["approval_id"] == e.aid:
            expect(item.get_by_role("combobox")).to_have_value("")
            assert r["evidence"] == e.attempt["artifacts"]
        else:
            expect(item.get_by_role("combobox")).to_have_count(0)
        item.get_by_text("审阅依据与原引用", exact=True).click()
        raw = item.locator("pre").last
        expect(raw).to_be_visible()
        assert json.loads(raw.inner_text()) == r
    assert calls == [url]


def open_delta(panel, approval):
    detail = panel.get_by_role("region", name="审阅差异").locator(f'details[data-change-approval-id="{approval}"]')
    detail.locator("summary").click()
    table = detail.get_by_role("table")
    expect(table.get_by_role("columnheader")).to_have_text(["变化项", "前值", "后值"])
    return table


def before_after(table, field):
    cells = table.get_by_role("row").filter(has=table.page.get_by_role("rowheader", name=field, exact=True)).get_by_role("cell")
    expect(cells.first).to_be_visible()
    expect(cells.last).to_be_visible()
    return cells.all_inner_texts()


def test_all_starts_and_local_reason_review(isolated):
    page, replies, calls = isolated
    m = projection("QA-A", 103)
    endpoint_a = endpoint(m["project_id"])
    replies[endpoint_a] = m
    panel = show(page, m["project_id"])
    expect(panel.locator("article")).to_have_count(103)
    reconcile(panel, m)
    for r in m["runs"][:2]:
        expect(row(panel, r).get_by_role("combobox")).to_have_count(0)
    r = m["runs"][-1]
    item = row(panel, r)
    item.get_by_role("combobox").select_option("duplicate")
    expect(item).to_contain_text("尚缺具体理由，本项仍纳入")
    reason = item.get_by_role("textbox")
    original = "QA-LOCAL-REASON: first complete rationale"
    amended = "Different evidence scope"
    reason.fill(original)
    reason.blur()
    reason.focus()
    reason.press("ControlOrMeta+a")
    reason.press_sequentially(amended)
    reason.blur()
    expect(reason).to_have_value(amended)
    reconcile(panel, m, excluded=[r["approval_id"]])
    changes(panel, changed=[r["approval_id"]])
    assert before_after(open_delta(panel, r["approval_id"]), "排除理由") == [original, amended]
    item.locator("summary").click()
    assert json.loads(item.locator("pre").inner_text()) == r
    assert calls == [endpoint_a]
    no_persistence(page)
    page.reload()
    panel = show(page, m["project_id"])
    expect(row(panel, r).get_by_role("combobox")).to_have_value("")
    expect(panel.get_by_role("textbox")).to_have_count(0)
    expect(panel).not_to_contain_text("QA-LOCAL-REASON")
    reconcile(panel, m)
    assert calls == [endpoint_a]*2


def test_refresh_correction_and_order_independence(isolated):
    page, replies, calls = isolated
    m = projection("QA-B")
    r = m["runs"][-1]
    old_evidence, new_evidence = digest("first result"), digest("corrected result")
    r["evidence"] = {"result.json": old_evidence}
    first = dict(corrects_hash=None, note="原记录", evidence_refs=["result.json"], protected_refs=["result.json"])
    first["record_hash"] = digest(first)
    r["observations"] = dict(entries=[first], effective_hashes=[first["record_hash"]], protected_refs=["result.json"])
    url = endpoint("QA-B")
    replies[url] = seal(m)
    panel = show(page, "QA-B")
    expect(panel).to_contain_text(m["manifest_hash"])
    button = panel.get_by_role("button", name="刷新全课题清单")
    m["runs"].reverse()
    button.click()
    changes(panel)
    old_hash = m["manifest_hash"]
    corrected = dict(corrects_hash=first["record_hash"], note="有效更正", evidence_refs=["report.html"], protected_refs=["report.html"])
    corrected["record_hash"] = digest(corrected)
    r["observations"]["entries"].append(corrected)
    r["observations"]["effective_hashes"] = [corrected["record_hash"]]
    r["observations"]["protected_refs"] = ["report.html", "result.json"]
    r["evidence"]["result.json"] = new_evidence
    m["runs"].reverse()  # Return to the ledger's canonical order before sealing the correction.
    seal(m)
    button.click()
    changes(panel, changed=[r["approval_id"]])
    table = open_delta(panel, r["approval_id"])
    assert list(map(json.loads, before_after(table, "证据引用"))) == [
        {"result.json": old_evidence}, {"result.json": new_evidence}]
    assert list(map(json.loads, before_after(table, "保护引用"))) == [
        ["result.json"], ["report.html", "result.json"]]
    expect(panel).to_contain_text(m["manifest_hash"])
    expect(panel).not_to_contain_text(old_hash)
    item = row(panel, r)
    item.locator("summary").click()
    assert json.loads(item.locator("pre").inner_text()) == r
    assert calls == [url]*3


def test_project_only_changes_show_before_after_without_run_changes(isolated):
    page, replies, calls = isolated
    m = projection("QA-epoch")
    url = endpoint(m["project_id"])
    old_scope, new_scope = digest("original scope"), digest("revised scope")
    m.update(scope_hash=old_scope, blockers=["original_blocker"])
    replies[url] = seal(m)
    frozen_runs = deepcopy(m["runs"])
    panel = show(page, m["project_id"])
    expect(panel).to_contain_text(m["manifest_hash"])
    diff = panel.get_by_role("region", name="审阅差异")
    for field, name, value, expected in [
        ("epoch", "课题版本", 2, ["1", "2"]),
        ("scope_hash", "范围指纹", new_scope, [old_scope, new_scope]),
        ("blockers", "项目阻断", ["new_blocker"], [["original_blocker"], ["new_blocker"]]),
    ]:
        m[field] = value
        seal(m)
        assert m["runs"] == frozen_runs
        panel.get_by_role("button", name="刷新全课题清单").click()
        expect(panel.get_by_text(m["manifest_hash"], exact=True)).to_be_visible()
        expect(diff).to_contain_text("须重新审阅")
        for label in ("新增", "移除", "变更"):
            expect(diff.get_by_text(label+"：0", exact=True)).to_be_visible()
        table = diff.get_by_role("table", name="项目级差异")
        expect(table.get_by_role("rowheader")).to_have_text([name])
        expect(table.get_by_role("columnheader")).to_have_text(["变化项", "前值", "后值"])
        actual = before_after(table, name)
        assert (list(map(json.loads, actual)) if field == "blockers" else actual) == expected
    assert calls == [url]*4


@pytest.mark.parametrize("fault", ["project", "cross_row", "duplicate", "incomplete"])
def test_invalid_or_incomplete_manifest(isolated, fault):
    page, replies, calls = isolated
    m = projection("QA-A")
    url = endpoint("QA-A")
    replies[url] = m
    panel = show(page, "QA-A")
    expect(panel).to_contain_text("计数对账一致。")
    if fault == "project":
        m["project_id"] = "QA-foreign"
    elif fault == "cross_row":
        m["runs"][0]["project_id"] = "QA-foreign"
    elif fault == "duplicate":
        m["runs"][1] = deepcopy(m["runs"][0])
    else:
        m["run_count"] += 1
    seal(m)
    panel.get_by_role("button", name="刷新全课题清单").click()
    if fault == "incomplete":
        expect(panel).to_contain_text("全量计数无法对账")
    else:
        expect(panel.get_by_role("alert")).to_contain_text("须重新审阅")
        expect(panel.locator("article")).to_have_count(0)
    expect(panel).not_to_contain_text("计数对账一致。")
    assert calls == [url]*2


def test_late_refresh_cannot_replace_other_project(isolated):
    page, replies, calls = isolated
    a, b = projection("QA-A"), projection("QA-B")
    a_url, b_url = endpoint("QA-A"), endpoint("QA-B")
    replies.update({a_url: a, b_url: b})
    panel = show(page, "QA-A")
    item = row(panel, a["runs"][-1])
    item.get_by_role("combobox").select_option("outside")
    item.get_by_role("textbox").fill("QA-LOCAL-REASON: only A")
    delay_one_response(page, a_url)
    panel.get_by_role("button", name="刷新全课题清单").click()
    page.wait_for_function("!!window.deliverOld")
    panel = show(page, "QA-B")
    expect(panel).to_contain_text(b["manifest_hash"])
    page.evaluate("async()=>{window.deliverOld();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}")
    reconcile(panel, b)
    expect(panel).not_to_contain_text(a["manifest_hash"])
    expect(panel.get_by_role("textbox")).to_have_count(0)
    assert calls == [a_url, a_url, b_url]
