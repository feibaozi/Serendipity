"""Render the current task-identity API shape with fixed read-only responses."""
import subprocess
from copy import deepcopy
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


def test_two_data_tasks_render_distinct_goals_criteria_and_reviews(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(["node", "--input-type=module", "-e", BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    tasks = [
        dict(task_id="1" * 64, role="data", kind="primary", goal="核对字段与时点口径", completion_criteria="列明目录支持的口径及未知项。",
             assignment="核对口径", depends_on=[], status="returned", opinion="口径已核，仍保留时点未知。"),
        dict(task_id="2" * 64, role="data", kind="primary", goal="核对登记来源覆盖限制", completion_criteria="区分登记范围与有效覆盖。",
             assignment="核对覆盖", depends_on=["1" * 64], status="returned", opinion="目录覆盖不能证明有效覆盖。"),
    ]
    summary = dict(items=[dict(task_id=t["task_id"], role="data", work_id=str(i + 3) * 64, outcome="adopt",
                               reason="保留该任务的独立核查。", basis="该任务证据。") for i, t in enumerate(tasks)],
                   next_step="wait_material", reason="等待可用于比较的报价材料。")
    state = dict(project_id="A", review_version="a" * 64, state="summarized", can_start=False,
                 can_summarize=False, tasks=tasks, summary_receipt="b" * 64, summary=summary, coordinations=[])
    writes, errors = [], []
    jobs = []

    def route(request):
        if request.request.method != "GET":
            writes.append(request.request.url)
            return request.abort()
        if request.request.url.endswith("/qa.js"):
            return request.fulfill(content_type="application/javascript", body=bundle)
        if request.request.url.endswith("/team-review/jobs"):
            return request.fulfill(json=jobs)
        if request.request.url.endswith("/team-review"):
            return request.fulfill(json=state)
        return request.fulfill(content_type="text/html", body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1] / "_tmp", prefix="sop-p2-browser-") as temp:
        for key in ("TEMP", "TMP", "TMPDIR"):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(service_workers="block")
            page.context.route("**/*", route)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://review.invalid/")
            review = page.get_by_role("region", name="团队审阅", exact=True)
            cards = review.locator(":scope > article")
            expect(cards).to_have_count(2)
            for i, task in enumerate(tasks):
                expect(cards.nth(i)).to_contain_text(task["goal"])
                expect(cards.nth(i)).to_contain_text(task["completion_criteria"])
                expect(cards.nth(i)).to_contain_text(task["opinion"])
            expect(cards.nth(1)).to_contain_text(tasks[0]["goal"])
            reviewed = page.get_by_role("region", name="负责人汇总建议")
            for task in tasks:
                expect(reviewed).to_contain_text(task["goal"])
            state["tasks"] = list(reversed(tasks))
            state["summary"]["items"].reverse()
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(cards.nth(0)).to_contain_text(tasks[1]["goal"])
            expect(cards.nth(0)).to_contain_text(tasks[1]["completion_criteria"])
            expect(cards.nth(1)).to_contain_text(tasks[0]["goal"])
            expect(reviewed).to_contain_text(summary["reason"])
            tasks[1].update(status="waiting_input", opinion=None, progress_binding="c" * 64,
                            progress=dict(summary="目录字段已核，等待到期再核时点。",
                                          unresolved="新的资料版本是否改变时点判断？", next_action="wait"))
            state.update(state="dispatching", summary=None, summary_receipt=None)
            jobs.append(dict(job_id="d" * 64, project_id="A", review_version="a" * 64, state="waiting",
                             stage="begin", reason="waiting_input", plan=None, decision=None, chain_id="test"))
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(cards.nth(0)).to_contain_text("工作进度")
            expect(cards.nth(0)).to_contain_text(tasks[1]["progress"]["summary"])
            expect(cards.nth(0)).to_contain_text(tasks[1]["progress"]["unresolved"])
            expect(cards.nth(0)).to_contain_text("等待任务输入")
            expect(reviewed).to_have_count(0)
            parent = dict(tasks[0], opinion="已直接采用同事回信，保留实际覆盖未知。")
            assistance = dict(task_id="5" * 64, role="observer", kind="assistance", parent_task_id=parent["task_id"],
                              request_id="6" * 64, goal="核查目录声明的覆盖依据", completion_criteria="以依据或明确未知回信。",
                              assignment="核查覆盖依据", depends_on=[], status="returned", opinion="目录声明尚不能证明实际覆盖。")
            state.update(state="summarized", tasks=[parent, assistance], summary_receipt="b" * 64,
                         summary=dict(items=[dict(task_id=parent["task_id"], work_id="3" * 64, role="data", outcome="adopt",
                                                  reason="采纳数据任务的阶段交付。", basis="含已直接使用的协助回信。")],
                                      next_step="wait_material", reason="实际覆盖仍缺观测依据。"))
            jobs.clear()
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(cards).to_have_count(2)
            expect(cards.nth(0)).to_contain_text(parent["opinion"])
            helper_card = cards.nth(1)
            expect(helper_card.get_by_role("heading")).to_contain_text("协助")
            expect(helper_card).to_contain_text(assistance["goal"])
            expect(helper_card).to_contain_text("协助对象")
            expect(helper_card).to_contain_text(parent["goal"])
            expect(helper_card).to_contain_text(assistance["opinion"])
            expect(reviewed.locator("article")).to_have_count(1)
            expect(reviewed).to_contain_text(parent["goal"])
            expect(reviewed).not_to_contain_text(assistance["goal"])
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(helper_card).to_contain_text(assistance["opinion"])
            expect(reviewed.locator("article")).to_have_count(1)
            coordination = dict(case_id="7" * 64, task_id=parent["task_id"], kind="dependency",
                state="awaiting_receipt", requirement="目录解释需要同事交付覆盖依据。",
                impact="只暂停目录解释，独立材料工作继续。", related_task_ids=[assistance["task_id"]],
                decision=None, reason=None)
            state.update(state="dispatching", summary=None, summary_receipt=None, coordinations=[coordination])
            parent.update(status="awaiting_coordination")
            page.get_by_role("button", name="刷新团队审阅").click()
            coordination_panel = page.get_by_role("region", name="负责人执行中协调", exact=True)
            expect(coordination_panel).to_contain_text(coordination["requirement"])
            expect(coordination_panel).to_contain_text(parent["goal"])
            expect(coordination_panel).to_contain_text("等待负责人回件")
            expect(cards.nth(0)).to_contain_text("等待负责人协调")
            coordination.update(state="resolved", decision=dict(action="revise_dependencies",
                reason="先取得覆盖意见，再继续解释目录。", dependencies=[dict(task_id=parent["task_id"],
                depends_on=[assistance["task_id"]])], task_order=[], stopped_task_ids=[]))
            parent.update(status="waiting", depends_on=[assistance["task_id"]])
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(coordination_panel).to_contain_text("调整任务依赖")
            expect(coordination_panel).to_contain_text(coordination["decision"]["reason"])
            expect(cards.nth(0)).to_contain_text(assistance["goal"])
            coordination.update(repair=dict(status="accepted", attempts=1, claim_binding="e" * 64,
                                            reason=None, reopen_when=None))
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(coordination_panel).to_contain_text("负责人已修订协调决定")
            parent.update(repair=dict(status="accepted", attempts=1, claim_binding="f" * 64,
                                      reason=None, reopen_when=None))
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(page.get_by_role("region", name="专员回件修订", exact=True)).to_contain_text("专员已修订回件")
            parent.update(needs_peer_review=True,peer_messages=[
                dict(request_id="6"*64,message_id="a"*64,kind="peer_failure",text="协助引用待核对。",repair_of_failure=None),
                dict(request_id="6"*64,message_id="b"*64,kind="peer_repair_reply",text="已核对获准目录的依据。",repair_of_failure="a"*64)])
            page.get_by_role("button", name="刷新团队审阅").click()
            messages = page.get_by_role("region", name="协助来回记录", exact=True)
            expect(messages).to_contain_text(parent["peer_messages"][0]["text"])
            expect(messages).to_contain_text(parent["peer_messages"][1]["text"])
            expect(review).to_contain_text("阶段交件后收到新的协助回信，待负责人审阅。")
            parent.update(progress_repairs=[dict(repair_binding="c"*64,action_kind="task_progress",progress_binding="d"*64,summary="已修正目录核查的接回安排。")])
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(page.get_by_role("region", name="进度修订记录", exact=True)).to_contain_text(parent["progress_repairs"][0]["summary"])
            parent["progress_repairs"][0].update(action_kind="ask_role")
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(page.get_by_role("region", name="进度修订记录", exact=True)).to_contain_text("协助请求中的续办进度")
            state.update(state="awaiting_summary", summary_repair=dict(status="hold", attempts=1,
                claim_binding="8" * 64, reason="需要负责人重新核对可审交付。", reopen_when="找到不同核查办法后继续。"))
            page.get_by_role("button", name="刷新团队审阅").click()
            repair_panel = page.get_by_role("region", name="负责人汇总返工", exact=True)
            expect(repair_panel).to_contain_text("负责人暂留处理")
            expect(repair_panel).to_contain_text(state["summary_repair"]["reason"])
            expect(repair_panel).to_contain_text(state["summary_repair"]["reopen_when"])
            state["summary_repair"].update(status="accepted", reason=None, reopen_when=None)
            page.get_by_role("button", name="刷新团队审阅").click()
            expect(repair_panel).to_contain_text("负责人已修订汇总")
            state.update(state="lead_repair", tasks=[], coordinations=[], summary_repair=None,
                         lead_repair=dict(status="hold", attempts=1, claim_binding="9" * 64,
                         reason="首答引用需要核清。", reopen_when="补齐目录口径后继续派工。"))
            page.get_by_role("button", name="刷新团队审阅").click()
            lead_repair = page.get_by_role("region", name="负责人首答返工", exact=True)
            expect(lead_repair).to_contain_text(state["lead_repair"]["reopen_when"])
            expect(cards).to_have_count(0)
            assert writes == [] and errors == []
            browser.close()


def test_stalled_lead_disposition_keeps_rejection_history_and_never_writes(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    data = dict(task_id='1' * 64, role='data', kind='primary', goal='核对目录字段口径', completion_criteria='保留依据与缺口',
        assignment='核对字段', depends_on=[], status='failed', reason='原引用未通过核对。',
        repair=dict(status='no_progress', attempts=1, claim_binding='c' * 64,
                    reason='本人修订仍未纠正引用范围。', reopen_when=None))
    dependent = dict(task_id='2' * 64, role='method', kind='primary', goal='按已核口径设计比较方法',
        completion_criteria='说明可执行条件', assignment='设计方法', depends_on=[data['task_id']], status='blocked')
    disposition = dict(task_kind='primary', action_kind=None, source=dict(stage='primary', request_binding='d' * 64,
        terminal_result_binding='e' * 64, terminal_status='no_progress'),
        claim_binding='f' * 64, status='claimed', reason=None, affected_task_ids=[],
        candidate_task_ids=[data['task_id'], dependent['task_id']], decision=None, successor_task_id=None)
    state = dict(project_id='A', review_version='a' * 64, state='dispatching', can_start=False,
        tasks=[data, dependent], coordinations=[], stalled_reviews=[disposition], summary=None)
    jobs = [dict(job_id='3' * 64, project_id='A', review_version='a' * 64, chain_id='fixed',
        state='needs_reconciliation', reason='outstanding_stalled_review_receipt', plan=None)]
    writes, errors = [], []

    def route(request):
        if request.request.method != 'GET':
            writes.append(request.request.url)
            return request.abort()
        if request.request.url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if request.request.url.endswith('/team-review/jobs'):
            return request.fulfill(json=jobs)
        if request.request.url.endswith('/team-review'):
            return request.fulfill(json=state)
        return request.fulfill(content_type='text/html', body='<title>Stalled review QA</title><meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-p4-stalled-ui-test'
    artifact.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=artifact, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
            page.goto('http://review.invalid/')
            assert page.url == 'http://review.invalid/' and page.title() == 'Stalled review QA'
            panel = page.get_by_role('region', name='负责人停滞处置', exact=True)
            expect(panel).to_be_visible()
            expect(panel).to_contain_text('等待负责人原票回件')
            expect(page.get_by_role('region', name='团队审阅', exact=True)).to_contain_text('负责人停滞处置原票待核，不重发')
            disposition.update(status='accepted', reason='停止未补正的两分支，保留已有依据与未决交付。',
                affected_task_ids=[data['task_id'], dependent['task_id']],
                decision=dict(action='stop_affected', reason='停止未补正的两分支，保留已有依据与未决交付。',
                              affected_task_ids=[data['task_id'], dependent['task_id']]))
            data.update(status='stopped')
            dependent.update(status='stopped')
            jobs.clear()
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人已停止受影响分支')
            expect(panel).to_contain_text(disposition['reason'])
            expect(panel).to_contain_text(data['goal'])
            expect(panel).to_contain_text(dependent['goal'])
            history = page.get_by_role('region', name='专员回件修订', exact=True)
            expect(history).to_contain_text('历史修订记录 · 已由负责人处置')
            expect(history).to_contain_text('原回件重复拒因，未获采纳')
            expect(history).to_contain_text(data['repair']['reason'])
            expect(history).not_to_contain_text('重复拒因待负责人协调')
            page.screenshot(path=str(artifact / 'accepted.png'))
            disposition.update(status='rejected', reason='本次处置目标仍待本人核清。', affected_task_ids=[], decision=None)
            data.update(status='failed')
            dependent.update(status='blocked')
            jobs.append(dict(job_id='3' * 64, project_id='A', review_version='a' * 64, chain_id='fixed',
                state='waiting', reason='stalled_review_rejected', plan=None))
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人处置回件待本人修订')
            expect(panel).to_contain_text(disposition['reason'])
            jobs[0].update(reason='stalled_review_transport_unavailable')
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(page.get_by_role('region', name='团队审阅', exact=True)).to_contain_text('负责人停滞处置运输暂不可用')
            assert writes == [] and errors == []
            expect(page.locator('vite-error-overlay')).to_have_count(0)
            browser.close()


def test_synthetic_versions_show_inputs_expected_actual_and_reuse_without_writes(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    columns = [dict(name='left', dtype='number', meaning='左侧合成输入'),
               dict(name='right', dtype='number', meaning='右侧合成输入')]
    output_columns = columns + [dict(name='difference', dtype='number', meaning='保留方向的左减右')]
    one = dict(source_ref='prototype:' + '1' * 64, prototype_hash='a' * 64, parent_prototype=None,
        status='mismatched', purpose='检查差值方向', decision_use='判断是否需要交换输入以区分方向',
        inputs=dict(sample=dict(columns=columns, rows=[dict(left=3, right=1)])),
        expected=dict(columns=output_columns, rows=[dict(left=3, right=1, difference=9)]),
        actual=dict(columns=output_columns, rows=[dict(left=3, right=1, difference=2)]),
        differences=[dict(kind='cell', row=0, column='difference', expected=9, actual=2)], safe_errors=[],
        execution=dict(kind='executed', attempt_id='d' * 64))
    two = deepcopy(one)
    two.update(source_ref='prototype:' + '2' * 64, prototype_hash='b' * 64, parent_prototype=one['source_ref'],
        status='matched', purpose='交换左右输入检验方向', decision_use='负差值支持保留方向的样例设计',
        inputs=dict(sample=dict(columns=columns, rows=[dict(left=1, right=3)])),
        expected=dict(columns=output_columns, rows=[dict(left=1, right=3, difference=-2)]),
        actual=dict(columns=output_columns, rows=[dict(left=1, right=3, difference=-2)]),
        differences=[], execution=dict(kind='executed', attempt_id='e' * 64))
    reused = deepcopy(two)
    reused.update(source_ref='prototype:' + '3' * 64, prototype_hash='c' * 64, parent_prototype=two['source_ref'],
        purpose='复核同一产物的比较条件', execution=dict(kind='reused_output', source_ref=two['source_ref'], reuse_reason='expectation_only'))
    task = dict(task_id='4' * 64, role='data', kind='primary', goal='核对比较方法样例', completion_criteria='保留样例依据及限制',
        assignment='核样例', depends_on=[], status='returned', prototypes=[one, two, reused])
    state = dict(project_id='A', review_version='a' * 64, state='awaiting_summary', can_start=False,
        can_summarize=False, tasks=[task], summary=None, coordinations=[])
    writes, errors, console_errors = [], [], []

    def route(request):
        if request.request.method != 'GET':
            writes.append(request.request.url)
            return request.abort()
        if request.request.url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if request.request.url.endswith('/team-review/jobs'):
            return request.fulfill(json=[])
        if request.request.url.endswith('/team-review'):
            return request.fulfill(json=state)
        css = (FRONTEND / 'src/pages/researchLab.css').read_text(encoding='utf-8')
        return request.fulfill(content_type='text/html', body='<title>Prototype review QA</title><meta charset="utf-8">'
            + '<style>' + css + '</style><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-p5-prototype-ui-test'
    artifact.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=artifact, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport=dict(width=1280, height=900), service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: console_errors.append(message.text) if message.type == 'error' else None)
            page.goto('http://review.invalid/')
            assert page.url == 'http://review.invalid/' and page.title() == 'Prototype review QA'
            panel = page.get_by_role('region', name='合成样例版本', exact=True)
            expect(panel).to_be_visible()
            panel.locator(':scope > details > summary').click()
            expect(panel).to_contain_text('仅验证该样例，不代表正式研究结果')
            versions = panel.locator('details[data-prototype-version]')
            expect(versions).to_have_count(3)
            versions.nth(0).locator(':scope > summary').click()
            expect(versions.nth(0)).to_contain_text(one['purpose'])
            expect(versions.nth(0)).to_contain_text(one['decision_use'])
            expect(versions.nth(0)).to_contain_text('左侧合成输入')
            expect(versions.nth(0).get_by_role('table', name='预期输出')).to_contain_text('9')
            expect(versions.nth(0).get_by_role('table', name='实际输出')).to_contain_text('2')
            expect(versions.nth(0)).to_contain_text('预期 9，实际 2')
            versions.nth(1).locator(':scope > summary').click()
            expect(versions.nth(1)).to_contain_text(two['purpose'])
            expect(versions.nth(1)).to_contain_text('父版本：版本 1')
            expect(versions.nth(1).get_by_role('table', name='实际输出')).to_contain_text('-2')
            page.screenshot(path=str(artifact / 'desktop.png'))
            versions.nth(0).locator(':scope > summary').click()
            versions.nth(2).locator(':scope > summary').click()
            expect(versions.nth(2)).to_contain_text('复用已有产物')
            versions.nth(2).locator('summary').filter(has_text='来源与执行详情').click()
            expect(versions.nth(2)).to_contain_text('仅调整预期，重新比较已有产物')
            expect(versions.nth(2)).to_contain_text(two['source_ref'])
            page.set_viewport_size(dict(width=390, height=844))
            page.screenshot(path=str(artifact / 'mobile.png'))
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_be_visible()
            expect(panel.locator('details[data-prototype-version]')).to_have_count(3)
            assert writes == [] and errors == [] and console_errors == []
            expect(page.locator('vite-error-overlay')).to_have_count(0)
            browser.close()
