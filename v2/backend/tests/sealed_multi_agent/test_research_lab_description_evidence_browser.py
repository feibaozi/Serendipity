import json
import subprocess
from tempfile import TemporaryDirectory

import pytest
from playwright.sync_api import expect, sync_playwright

from test_research_lab_round_reading import AUDITS, frozen


ORIGIN = "http://qa.invalid/"
API = ORIGIN + "api/v2/research-lab/"
FRONTEND = AUDITS.parents[1] / "frontend"
WORK = FRONTEND.parents[1] / "_tmp/lab-lifecycle/p3a-description-evidence-browser"


def key(detail):
    p = detail["provenance"]
    return p["project_id"], p["approval_id"]


@pytest.fixture(scope="module")
def bundle():
    entry = """
      import React from 'react';
      import {createRoot} from 'react-dom/client';
      import Result from './src/pages/ResearchRunResult';
      const root=createRoot(document.querySelector('main'));
      window.show=([project,approval])=>root.render(
        <Result project={project} approval={approval} onClose={()=>{}}/>);
    """
    build = """
      import {build,normalizePath} from 'vite';
      import {readFileSync} from 'node:fs';
      import {resolve} from 'node:path';
      const source=readFileSync(0,'utf8'), entry=normalizePath(resolve('qa-entry.tsx'));
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa-entry',enforce:'pre',resolveId:id=>id.endsWith('qa-entry.tsx')?entry:null,
          load:id=>id===entry?source:null}],
        define:{'process.env.NODE_ENV':'"production"'},
        build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """
    return subprocess.run(["node", "--input-type=module", "-e", build], cwd=FRONTEND,
                          input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout


@pytest.fixture
def lab(bundle, monkeypatch):
    description, previews = frozen()
    records = json.loads((AUDITS / "2026-11-17-research-lab-live-result-formal/api.json")
                         .read_text(encoding="utf8"))["requests"]
    other = next(r["body"] for r in records if r["method"] == "GET" and r["status"] == 200
                 and r["url"].endswith("/86098dcc38ed494c9561fcd08c500d89/result"))
    calls, unexpected, errors = [], [], []
    replies = {}
    for detail in (description, other):
        project, approval = key(detail)
        base = f"{API}projects/{project}/runs/{approval}/"
        replies[base+"result"] = detail
        replies[base+"followup/round-preview"] = previews[project, approval]
        replies[base+"artifacts/report.html"] = "QA report " + detail["provenance"]["attempt_id"]

    def route(r):
        url = r.request.url
        if url.startswith(API):
            calls.append((r.request.method, url))
        if r.request.method == "GET":
            if url == ORIGIN:
                return r.fulfill(content_type="text/html", body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
            if url == ORIGIN+"qa.js":
                return r.fulfill(content_type="application/javascript", body=bundle)
            if url in replies:
                body = replies[url]
                if isinstance(body, str):
                    return r.fulfill(content_type="text/html", body=body)
                return r.fulfill(json=body)
        unexpected.append((r.request.method, url))
        r.abort()

    WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORK) as work:
        for name in ("TEMP", "TMP", "TMPDIR"):
            monkeypatch.setenv(name, work)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers="block")
            page.context.route("**/*", route)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(ORIGIN)
            yield page, description, other, calls
            browser.close()
    assert not unexpected
    assert not errors


def open_review(page, detail):
    page.evaluate("k=>window.show(k)", key(detail))
    attempt = detail["provenance"]["attempt_id"]
    expect(page.frame_locator('iframe[title="本次运行原报告"]').locator("body")).to_have_text("QA report " + attempt)
    page.get_by_role("tab", name="结构化结果").click()
    assert json.loads(page.get_by_role("tabpanel").locator("pre").first.inner_text()) == detail["result"]
    page.get_by_role("tab", name="本轮审阅").click()
    expect(page.get_by_text("建议版本：", exact=False)).to_be_visible()


def evidence(page):
    return page.get_by_role("tabpanel", name="本轮审阅", exact=True).get_by_role("region", name="量比分布证据")


def stat_row(section, code):
    return section.get_by_role("row").filter(has=section.page.get_by_role("rowheader", name=code, exact=True))


def test_frozen_chart_table_and_valid_run_switch(lab):
    page, detail, other, _ = lab
    open_review(page, detail)
    section = evidence(page)
    stats = detail["result"]["statistics"]
    assert len(stats) == 3
    expect(section.get_by_role("rowheader")).to_have_count(3)
    expect(section.get_by_role("columnheader", name="量比区间（倍）")).to_be_visible()
    axis = None
    for s in stats:
        row = stat_row(section, s["stock_code"])
        values = [s[k] for k in ("q25", "median", "q75")]
        assert row.get_by_role("cell").all_inner_texts()[1:] == [str(s["n"]), *(f"{v:.3f}" for v in values)]
        svg = row.get_by_role("img")
        expect(svg).to_be_visible()
        reference = svg.locator("line[stroke-dasharray]")
        zero = float(svg.locator("line").first.get_attribute("x1"))
        one = float(reference.get_attribute("x1"))
        assert one > zero
        current = (zero, one, svg.get_attribute("viewBox"))
        assert axis is None or current == axis
        axis = current
        interval = svg.locator("line").last
        coords = [interval.get_attribute("x1"), svg.locator("circle").get_attribute("cx"),
                  interval.get_attribute("x2")]
        assert [(float(x)-zero)/(one-zero) for x in coords] == pytest.approx(values)

    open_review(page, other)
    expect(page.get_by_text("该方法的计算口径见原报告。")).to_be_visible()
    expect(page.get_by_role("region", name="量比分布证据")).to_have_count(0)


def test_shuffled_coverage_missing_marks_and_request_budget(lab):
    page, detail, _, calls = lab
    result = detail["result"]
    first, second, third = result["coverage"]
    second["candidate_count"] += 3
    second["excluded"]["invalid_volume_window"] += 3
    # A rotated subset catches positional joins and distinguishes absent counts from zero.
    result["coverage"] = [second, first]
    stats = result["statistics"]
    del stats[0]["median"]
    stats[1]["q25"] = None
    open_review(page, detail)
    section = evidence(page)
    row = stat_row(section, stats[0]["stock_code"])
    expect(row.get_by_role("cell").nth(3)).to_have_text("未记录")
    expect(row.locator("circle")).to_have_count(0)
    expect(row.locator("line")).to_have_count(3)
    row = stat_row(section, stats[1]["stock_code"])
    expect(row.get_by_role("cell").nth(2)).to_have_text("未记录")
    expect(row.locator("line")).to_have_count(2)
    expect(row.locator("circle")).to_have_count(1)

    details = section.locator("details")
    assert not details.evaluate("el=>el.open")
    before = list(calls)
    details.get_by_text("计算明细", exact=True).click()
    expect(details.locator("dl")).to_be_visible()
    for c in (first, second, third):
        counts = details.get_by_text(c["stock_code"], exact=True).locator("xpath=following-sibling::dd[1]")
        if c is third:
            for label in ("候选", "有效", "排除"):
                expect(counts).to_contain_text(f"{label}：未记录")
        else:
            for label, value in [("候选", c["candidate_count"]), ("有效", c["valid_count"]),
                                 ("历史不足", c["excluded"]["insufficient_history"]),
                                 ("成交量窗口无效", c["excluded"]["invalid_volume_window"])]:
                expect(counts).to_contain_text(f"{label}：{value}")
    for value in ("669", result["unit"], result["quantile_interpolation"], *result["limitations"]):
        expect(details).to_contain_text(value)
    page.wait_for_load_state("networkidle")
    assert calls == before


@pytest.mark.parametrize("field", ["project_id", "approval_id"])
def test_reject_misbound_main_result(lab, field):
    page, detail, other, calls = lab
    selected = key(detail)
    detail["provenance"][field] = other["provenance"][field]
    page.evaluate("k=>window.show(k)", selected)
    expect(page.get_by_role("alert")).to_contain_text("结果与当前课题或批准不一致")
    expect(page.get_by_role("tab")).to_have_count(0)
    expect(page.locator("iframe")).to_have_count(0)
    expect(page.get_by_role("region", name="量比分布证据")).to_have_count(0)
    assert calls == [("GET", f"{API}projects/{selected[0]}/runs/{selected[1]}/result")]


def test_reject_misbound_snapshot_evidence(lab):
    page, detail, _, _ = lab
    wrong = "0" * 64
    assert wrong != detail["provenance"]["snapshot_sha256"]
    detail["result"]["source_ref"]["snapshot_sha256"] = wrong
    open_review(page, detail)
    expect(page.get_by_role("tabpanel", name="本轮审阅", exact=True)).to_be_visible()
    expect(page.get_by_role("region", name="量比分布证据")).to_have_count(0)
