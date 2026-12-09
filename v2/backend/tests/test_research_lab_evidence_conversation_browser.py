from collections import Counter
import subprocess

import pytest
from playwright.sync_api import expect

import test_research_lab_description_evidence_browser as parent
from test_research_lab_description_evidence_browser import API, key, lab, open_review


@pytest.fixture(scope="module")
def bundle():
    # Keep the isolated parent fixture; also expose the actual owner of the close callback.
    build = """
      import {build,normalizePath} from 'vite'; import {resolve} from 'node:path';
      const entry=normalizePath(resolve('conversation-qa.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Result from './src/pages/ResearchRunResult';import Run from './src/pages/ResearchRun';
        const root=createRoot(document.querySelector('main'));
        window.show=([project,approval])=>root.render(approval
          ? <Result project={project} approval={approval} onClose={()=>root.render(null)}/>
          : <Run project={project} revision={0} disabled onBusy={()=>{}} onState={()=>{}}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('conversation-qa.tsx')?entry:null,
          load:id=>id===entry?source:null}],define:{'process.env.NODE_ENV':'"production"'},
        build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """
    return subprocess.run(["node", "--input-type=module", "-e", build], cwd=parent.FRONTEND,
                          stdout=subprocess.PIPE, check=True).stdout


@pytest.fixture(autouse=True)
def package_work(monkeypatch):
    monkeypatch.setattr(parent, "WORK", parent.WORK.with_name("p3b-conversation-qa"))


def no_registration(page):
    for name in ("确认单步交接", "登记独立候选课题", "审阅问题与已有证据"):
        expect(page.get_by_role("button", name=name)).to_have_count(0)


def install_navigation(page, detail, calls, destination):
    project, approval = key(detail)
    base = f"{API}projects/{project}/runs/{approval}/followup"
    attempt = detail["provenance"]["attempt_id"]
    # Replay the already-confirmed destination shape of the single-step browser fixture.
    handoffs, options = [], []
    if destination:
        kind = {"existing_result": "review_evidence", "manual_dialogue": "clarify",
                "candidate_review": "new_experiment"}[destination]
        target = dict(target_hash="b"*64, request_hash="a"*64, handoff_hash="h"*64, action_index=0,
                      action=dict(kind=kind, target_question="Selected question"))
        options.append(target)
        candidate = (dict(candidate_hash="f"*64, question="New bounded question",
                          method_candidate="daily_volume_association_v1") if kind == "new_experiment" else None)
        handoffs.append(dict(current=True, record=dict(
            record_hash="stored", decision_hash="d"*64, candidate_preview=candidate, target=target,
            destination=dict(kind=destination, project_id=project, question="Which scope?"),
            operator="fixture", at="2026-11-19")))
    replies = {
        base: dict(attempt_id=attempt, decision="stop_no_proposals", actions=[], evidence_refs=[],
                   compute_attempt_budget=0, external_payloads_allowed=False),
        base+"/proposals": dict(attempt_id=attempt, receipts=[]),
        base+"/context": dict(supported=False),
        base+"/action-history": dict(targets=[], entries=[]),
        base+"/scope/form": dict(targets=[], sources=[], valid=False, budget=dict(state="unbound")),
        base+"/step-handoffs": dict(preview=dict(decision_hash="d"*64), options=options,
                                    scope_status=dict(valid=bool(destination)), handoffs=handoffs),
        f"{API}projects/{project}/chain": dict(chain=None),
    }
    if destination == "candidate_review":
        replies[API+"candidate-sources"] = dict(items=[])

    def route(r):
        if r.request.method == "GET" and r.request.url in replies:
            calls.append(("GET", r.request.url))
            return r.fulfill(json=replies[r.request.url])
        r.fallback()

    page.route("**/*", route)


def navigation_ready(page):
    expect(page.get_by_text("暂无模型提案回执。")).to_be_visible()
    expect(page.get_by_text("此类报告暂未开放后续问题证据投影。")).to_be_visible()
    page.wait_for_load_state("networkidle")


def conversation(page):
    page.set_default_timeout(5000)
    panel = page.get_by_role("tabpanel", name="本轮审阅", exact=True)
    section = panel.locator("details").filter(has=page.get_by_text("交付后续谈", exact=True))
    section.locator("summary").click()
    return section


def read(section, field):
    section.get_by_role("combobox", name="股票", exact=True).select_option("000001")
    section.get_by_label("证据项").select_option(field)
    return section.locator("[aria-live]")


def no_cached_draft(page):
    assert page.evaluate("async()=>[localStorage.length,sessionStorage.length,"
                         "(await indexedDB.databases()).length]") == [0, 0, 0]


def test_mixed_reading_and_unsaved_intent(lab):
    page, detail, _, calls = lab
    open_review(page, detail)
    before = list(calls)
    section = conversation(page)
    answer = read(section, "coverage")
    expect(answer).to_contain_text("coverage[stock_code=000001]")
    expect(answer).to_contain_text("insufficient_history）：20")
    expect(answer).to_contain_text("候选日：243；有效日：223")
    read(section, "median")
    median = detail["result"]["statistics"][0]["median"]
    expect(answer).to_contain_text(f"{median:.3f} 倍")
    expect(answer).to_contain_text(str(median))
    expect(answer).to_contain_text("result.json · statistics[stock_code=000001].median")
    expect(answer).to_contain_text("不是上涨概率")
    draft, goal = section.get_by_label("用户原话"), section.get_by_label("目标变化")
    for question, intent, gap in [
        ("同股改用 5 日均量呢？", "window", "新窗口的量比尚未统计"),
        ("再加一只股票呢？", "scope", "新范围所需的样本和覆盖情况尚未核实"),
        ("这个中位数高不高？放量后收益是多少？", "outcome", "本轮描述不能回答收益预测"),
    ]:
        draft.fill(question)
        goal.select_option(intent)
        expect(draft).to_have_value(question)
        expect(section).to_contain_text(gap)
        expect(section).to_contain_text("基准待明确")
        expect(section).to_contain_text("未保存、未登记")
        expect(answer).to_contain_text(f"{median:.3f} 倍")
        expect(section).to_contain_text(detail["provenance"]["attempt_id"])
    baseline = section.get_by_label("“高或低”要与什么比较？")
    baseline.fill("上季度")
    expect(section).to_contain_text("本轮未据此比较")
    no_registration(page)
    section.locator("summary").dblclick()
    assert calls == before
    if not section.evaluate("el=>el.open"):
        section.locator("summary").click()
    expect(draft).to_have_value(question)
    no_cached_draft(page)
    section.get_by_role("button", name="取消草稿").click()
    for control in (draft, goal, baseline):
        expect(control).to_have_value("")
    draft.fill("刷新不得恢复")
    page.wait_for_load_state("networkidle")
    assert calls == before
    page.reload()
    open_review(page, detail)
    expect(conversation(page).get_by_label("用户原话")).to_have_value("")
    no_cached_draft(page)
    assert calls[len(before):] == before


def test_close_and_reopen_from_run_list(lab):
    page, detail, _, calls = lab
    project, approval = key(detail)
    p = detail["provenance"]
    routes = {f"{API}projects/{project}/runs": dict(reasons=[], can_start=False, items=[
        dict(approval_id=approval, plan_hash=p["plan_hash"], status="succeeded",
             receipt=dict(attempt_id=p["attempt_id"]))]),
        f"{API}projects/{project}/chain": dict(chain=None)}

    def reply(r):
        if r.request.method == "GET" and r.request.url in routes:
            calls.append(("GET", r.request.url))
            return r.fulfill(json=routes[r.request.url])
        r.fallback()

    page.route("**/*", reply)
    page.evaluate("project=>window.show([project,null])", project)
    show = page.get_by_role("button", name="查看本次报告")
    for first in (True, False):
        show.click()
        page.get_by_role("tab", name="本轮审阅").click()
        expect(page.get_by_text("建议版本：", exact=False)).to_be_visible()
        section = conversation(page)
        draft = section.get_by_label("用户原话")
        expect(draft).to_have_value("")
        if first:
            draft.fill("关闭后不应保存")
            before = list(calls)
            page.get_by_role("button", name="关闭本次结果").click()
            expect(page.get_by_role("region", name="本次运行结果")).to_have_count(0)
            expect(show).to_have_attribute("aria-expanded", "false")
            page.wait_for_load_state("networkidle")
            assert calls == before
            no_cached_draft(page)


@pytest.mark.parametrize("fault", ["snapshot", "reference", "median"])
def test_run_switch_and_invalid_evidence(lab, fault):
    page, detail, other, calls = lab
    open_review(page, detail)
    section = conversation(page)
    expect(read(section, "median")).to_contain_text("0.912 倍")
    draft = "只属于 A 的意愿"
    section.get_by_label("用户原话").fill(draft)
    open_review(page, other)
    section = conversation(page)
    expect(section).not_to_contain_text("0.912")
    expect(section.get_by_label("用户原话")).to_have_value("")
    expect(section).to_contain_text(other["provenance"]["attempt_id"])
    if fault == "snapshot":
        detail["result"]["source_ref"]["snapshot_sha256"] = "0"*64
    elif fault == "reference":
        detail["metric_observation_refs"] = []
    else:
        next(s for s in detail["result"]["statistics"] if s["stock_code"] == "000001").pop("median")
    open_review(page, detail)
    before = list(calls)
    section = conversation(page)
    expect(section.get_by_label("用户原话")).to_have_value("")
    if fault == "median":
        answer = read(section, "median")
        expect(answer.locator("p").first).to_have_text("本轮未记录")
        expect(answer).to_contain_text("statistics[stock_code=000001].median")
    else:
        expect(section).to_contain_text("本轮未记录")
        expect(section.get_by_label("证据项")).to_have_count(0)
    expect(section).not_to_contain_text("0.912")
    assert calls == before


@pytest.mark.parametrize("destination", [None, "existing_result", "manual_dialogue", "candidate_review"])
def test_only_original_navigation(lab, destination):
    page, detail, _, calls = lab
    install_navigation(page, detail, calls, destination)
    open_review(page, detail)
    start = len(calls)
    page.get_by_role("tab", name="下一步", exact=True).click()
    navigation_ready(page)
    baseline = Counter(calls[start:])
    assert baseline and all(method == "GET" for method, _ in baseline)
    page.get_by_role("tab", name="本轮审阅").click()
    expect(page.get_by_text("建议版本：", exact=False)).to_be_visible()
    section = conversation(page)
    start = len(calls)
    section.get_by_role("button", name="查看结构化结果").click()
    expect(page.get_by_role("tabpanel", name="本次结构化结果")).to_be_visible()
    assert len(calls) == start
    page.get_by_role("tab", name="本轮审阅").click()
    expect(page.get_by_text("建议版本：", exact=False)).to_be_visible()
    start = len(calls)
    section = conversation(page)
    section.get_by_label("用户原话").fill("请登记新股票")
    no_registration(page)
    section.get_by_role("button", name="查看原下一步").click()
    navigation_ready(page)
    assert Counter(calls[start:]) == baseline
    if destination is None:
        expect(page.get_by_text("当前没有可交接动作，不制造下一步。")).to_be_visible()
        no_registration(page)
    elif destination == "existing_result":
        page.get_by_role("button", name="打开已有结构化结果").click()
        expect(page.get_by_role("tabpanel", name="本次结构化结果")).to_be_visible()
    elif destination == "manual_dialogue":
        expect(page.get_by_role("link", name="进入原课题人工澄清")).to_have_attribute(
            "href", "/?tool=research-lab&project=" + key(detail)[0])
    else:
        expect(page.get_by_role("button", name="登记独立候选课题")).to_be_disabled()
        expect(page.get_by_text("已通过单步交接接受研究原意；候选尚未登记，计划未批准。")).to_be_visible()
    no_cached_draft(page)
