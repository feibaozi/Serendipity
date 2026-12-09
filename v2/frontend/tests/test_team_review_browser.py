"""Render the real dialogue with synthetic responses; no server or workspace access."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import pytest

from playwright.sync_api import expect, sync_playwright


FRONTEND = Path(__file__).resolve().parents[1]
ENTRY = """
import React from 'react';
import {createRoot} from 'react-dom/client';
import Dialogue from './src/pages/ResearchDialogue';
createRoot(document.querySelector('main')).render(<Dialogue revision={0} onChanged={()=>{}}
  projects={['A','B'].map(project_id=>({project_id,original_text:project_id,epoch:0}))}/>);
"""
BUILD = """
import {build,normalizePath} from 'vite';import {resolve} from 'node:path';
import {readFileSync} from 'node:fs';
const entry=normalizePath(resolve('qa-entry.tsx')),source=readFileSync(0,'utf8');
const out=await build({configFile:false,publicDir:false,logLevel:'silent',
  plugins:[{name:'entry',enforce:'pre',resolveId:id=>id.endsWith('qa-entry.tsx')?entry:null,load:id=>id===entry?source:null}],
  define:{'process.env.NODE_ENV':'"production"'},
  build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
process.stdout.write(out[0].output.find(o=>o.type==='chunk').code);
"""


def test_intraday_team_preview_stays_read_only_and_round_bound(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(["node", "--input-type=module", "-e", BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    version, receipt, fingerprint = "a"*64, "b"*64, "c"*64
    ref = "1"*64
    scope = dict(project="A", chain="chain", review_version=version, round_number=1, day="2026-01-05",
                 start_close="09:31", end_close="09:35", anchor="000301.XSHG", peers=["000302.XSHG"],
                 minimum_coverage=.9, execution_authorized=False,
                 inputs=[dict(result_ref=ref, source_version="2"*64)])
    aggregate = dict(op="peer_aggregate", denominator="valid_pairs", metric="median_return_pct")
    preview = dict(preview_hash=fingerprint, execution_authorized=False, paired_input=scope,
                   recipe=dict(operations=[dict(op="paired_returns", result_refs=[ref]), aggregate]))
    state = dict(project_id="A", review_version=version, state="summarized", can_start=False, tasks=[],
                 summary_receipt=receipt, summary=dict(items=[], next_step="check_internal", reason="使用已有覆盖摘要"))
    job = dict(job_id="d"*64, chain_id="chain", project_id="A", review_version=version, state="completed", reason="",
               decision=dict(project="A", version=version, summary_receipt=receipt, action="plan_review_needed",
                             gates={}, closed=False, authorized_to_execute=False),
               plan=dict(kind="intraday_review_preview", summary_receipt=receipt, preview=preview))
    writes, errors = [], []

    def route(r):
        if r.request.method != "GET":
            writes.append(r.request.url)
            return r.abort()
        if r.request.url.endswith("/qa.js"):
            return r.fulfill(content_type="application/javascript", body=bundle)
        if r.request.url.endswith("/team-review/jobs"):
            return r.fulfill(json=[job])
        if r.request.url.endswith("/team-review"):
            return r.fulfill(json=state)
        return r.fulfill(content_type="text/html", body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp", prefix="tmp-intraday-preview-") as tmp:
        for key in ("TEMP", "TMP", "TMPDIR"):
            monkeypatch.setenv(key, tmp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers="block")
            page.context.route("**/*", route)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://review.invalid/")
            panel = page.get_by_role("region", name="日内方案预览")
            expect(panel).to_contain_text(fingerprint)
            expect(panel).to_contain_text("09:31")
            expect(panel).to_contain_text("90%")
            expect(panel).to_contain_text("未获执行权限")
            expect(panel).to_contain_text("对照收益中位数")
            expect(panel).to_contain_text("有效配对")
            expect(panel).to_contain_text(ref)
            expect(panel.get_by_role("button")).to_have_count(0)
            state["summary_receipt"] = "e"*64
            refresh = page.get_by_role("button", name="刷新团队审阅")
            refresh.click()
            expect(panel).to_have_count(0)
            expect(page.get_by_role("region", name="负责人汇总建议")).to_contain_text("使用已有覆盖摘要")
            state["summary_receipt"] = receipt
            del preview["paired_input"]
            later_ref = "3"*64
            preview["ordered_inputs"] = dict(earlier=scope, later=dict(scope, start_close="10:00", end_close="10:05",
                inputs=[dict(result_ref=later_ref, source_version="2"*64)]))
            preview["recipe"]["operations"][0] = dict(op="ordered_paired_returns", earlier_refs=[ref], later_refs=[later_ref])
            refresh.click()
            expect(panel).to_contain_text("10:05")
            expect(panel).to_contain_text(later_ref)
            preview["recipe"]["operations"][0]["later_refs"] = [ref]
            refresh.click()
            expect(panel).to_have_count(0)
            expect(page.get_by_role("alert")).to_contain_text("后台计划回执无效")
            preview["recipe"]["operations"][0]["later_refs"] = [later_ref]
            preview["ordered_inputs"]["later"]["project"] = "B"
            refresh.click()
            expect(panel).to_have_count(0)
            expect(page.get_by_role("alert")).to_contain_text("后台计划回执无效")
            job['plan'] = dict(kind='role_design_preview',summary_receipt=receipt,preview=dict(
                project='A',review_version=version,execution_authorized=False,blockers=['execution_operator_not_selected'],
                design=dict(evidence_refs=['dataset'],steps=['比较同窗变化'],output='对照说明',stop='缺端点即停止')))
            refresh.click()
            design_panel=page.get_by_role('region',name='只读研究设计')
            expect(design_panel).to_contain_text('比较同窗变化')
            expect(design_panel).to_contain_text('缺少与该设计匹配的受控执行算子')
            expect(design_panel.get_by_role('button')).to_have_count(0)
            state['summary_receipt']='e'*64
            refresh.click()
            expect(design_panel).to_have_count(0)
            assert not writes and not errors
            browser.close()


def test_confirmed_team_answer_sends_only_bound_intent(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    version, receipt, task_id = 'a'*64, 'b'*64, 'c'*64
    question = '个股和市场整体是否分别分析？'
    item = dict(task_id=task_id, role='clarification', work_id='work', outcome='adopt', reason='待确认', basis='任务回件')
    panel = dict(project_id='A', review_version=version, state='summarized', can_start=False, phase='primary_assigned',
        initial_answer='需确认观察单位。', minimum_delivery='明确观察口径。', primary_publication_binding='1'*64,
        coordinations=[], local_handoffs=[], tasks=[dict(task_id=task_id, role='clarification', kind='primary',
            status='returned', depends_on=[], assignment='核查口径', goal='核对观察单位', completion_criteria='明确观察单位')],
        summary_receipt=receipt, clarification_questions=[dict(task_id=task_id, question=question)],
        summary=dict(items=[item], next_step='ask_user', reason='当前有两种观察口径'))
    job = dict(job_id='d'*64, chain_id='chain', project_id='A', review_version=version, state='completed', reason='',
        decision=dict(project='A', version=version, summary_receipt=receipt, action='ask_user',
                      gates={}, closed=False, authorized_to_execute=False), plan=None)
    posts, errors = [], []

    def route(call):
        request = call.request
        if request.method == 'POST':
            posts.append((request.url, request.post_data_json))
            return call.fulfill(status=202, json=dict(binding='e'*64, authorized_to_execute=False))
        if request.url.endswith('/team-review/jobs'):
            return call.fulfill(json=[job])
        if request.url.endswith('/team-review'):
            return call.fulfill(json=panel)
        if request.url.endswith('/qa.js'):
            return call.fulfill(content_type='application/javascript', body=bundle)
        return call.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1]/'_tmp', prefix='tmp-team-answer-') as tmp:
        for name in ('TMP', 'TEMP', 'TMPDIR'):
            monkeypatch.setenv(name, tmp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://review.invalid/')
            region = page.get_by_role('region', name='向团队确认研究意图')
            expect(region.get_by_text(question)).to_be_visible()
            submit = region.get_by_role('button', name='提交答复并继续原任务')
            region.get_by_role('textbox').fill('个股和市场整体分别分析。')
            expect(submit).to_be_disabled()
            assert not posts
            region.get_by_role('checkbox').check()
            submit.evaluate('button=>{button.click();button.click()}')
            expect(region.get_by_role('status')).to_contain_text('答复已收件')
            job['state'] = 'running'
            job['decision']['action'] = 'plan_review_needed'
            job['plan'] = dict(kind='role_design_preview', summary_receipt=receipt, preview=dict(project='A',
                review_version=version, execution_authorized=False, blockers=['execution_operator_not_selected'],
                design=dict(evidence_refs=['dataset'], steps=['明确观察单位'], output='研究设计', stop='缺项即停')))
            expect(region).to_have_count(0)
            expect(page.get_by_role('region', name='只读研究设计')).to_be_visible()
            expect(page.get_by_role('alert')).to_have_count(0)
            browser.close()
    assert not errors
    assert posts == [('http://review.invalid/api/v2/research-lab/projects/A/team-review/clarification',
        dict(expected_version=version, expected_summary=receipt, branch=task_id,
             answer='个股和市场整体分别分析。', confirm_official_model=True))]


def test_early_end_requires_two_explicit_steps(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import End from './src/pages/ResearchEarlyEnd';
import Closure from './src/pages/ResearchProjectClosurePreview';
createRoot(document.querySelector('main')).render(location.search ? <Closure project="A"/> : <End project="A" version={'a'.repeat(64)}
summary={'b'.repeat(64)} decision={'c'.repeat(64)} evidenceBinding={'9'.repeat(64)}/>);"""
    bundle = subprocess.run(["node","--input-type=module","-e",BUILD],cwd=FRONTEND,input=entry.encode(),
                            stdout=subprocess.PIPE,check=True).stdout
    binding = dict(review_version="a"*64,summary_receipt="b"*64,decision_binding="c"*64)
    brief = dict(question="原题",minimum_delivery="可核交付",findings=[],
                 primary_gap=dict(text="服务端缺口",refs=["dataset"],work_id="data-work"),
                 tried=dict(reason="方法已核",reviewed_data_work="data-work",work_id="method-work",attempted_alternatives="unknown"),
                 minimum_supplement="需登记资料",provider="unknown",question_binding="9"*64)
    manifest = dict(project_id="A", original_question="原题",epoch=0,runs=[],blockers=[],run_count=0,manifest_hash="d"*64)
    closed = dict(project_id="A",closed=True,manifest=manifest,receipt=dict(project_id="A",exclusions=[],
                  epoch=0,manifest_hash="d"*64,exit_review=binding,preview_hash="e"*64,receipt_hash="f"*64,exit_brief=brief))
    writes = []
    exports = []
    def route(r):
        suffix = r.request.url.split("?")[0].split("/")[-1]
        if "/final-export" in r.request.url:
            exports.append(suffix)
            return r.abort()
        if suffix=="":return r.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if suffix=="qa.js":return r.fulfill(content_type="application/javascript",body=bundle)
        assert "/projects/A/closure-" in r.request.url
        if suffix=="closure-status":return r.fulfill(json=closed if "closure-confirmation" in writes else dict(project_id="A",closed=False,manifest=None,receipt=None))
        if suffix=="closure-manifest":return r.fulfill(json=manifest)
        body=r.request.post_data_json
        assert body["exit_review"]==binding and body["exclusions"]==[] and body["manifest_hash"]=="d"*64
        writes.append(suffix)
        if suffix=="closure-preview":return r.fulfill(json=dict(body,project_id="A",can_close=True,blockers=[],preview_hash="e"*64,
            exit_brief=brief if len(writes)>1 else dict(brief,question_binding="0"*64)))
        assert suffix=="closure-confirmation" and body["confirm_close"] is True and body["preview_hash"]=="e"*64
        return r.fulfill(json=closed)
    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp",prefix="tmp-early-end-") as tmp:
        for key in ("TEMP","TMP","TMPDIR"):monkeypatch.setenv(key,tmp)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers="block")
            page.context.route("**/*",route)
            page.goto("http://review.invalid/")
            preview=page.get_by_role("button",name="预览按现状结束")
            expect(preview).to_be_enabled()
            assert not writes
            preview.click()
            confirm=page.get_by_role("button",name="确认按现状结束课题")
            expect(page.get_by_role("status")).to_contain_text("无法核对")
            expect(confirm).to_have_count(0)
            preview.click()
            expect(page.get_by_role("region",name="待确认的退出简报")).to_contain_text("服务端缺口")
            expect(confirm).to_be_visible()
            assert writes==["closure-preview"]*2
            confirm.click()
            expect(page.get_by_role("status")).to_contain_text("未生成计算报告")
            page.reload()
            expect(page.get_by_role("status")).to_contain_text("课题已结束")
            expect(preview).to_be_disabled()
            expect(page.get_by_role("region",name="已锁定的退出简报")).to_contain_text("需登记资料")
            page.goto("http://review.invalid/?closure")
            page.get_by_text("全课题结项清单预览",exact=True).click()
            page.get_by_role("button",name="查询结项状态").click()
            expect(page.get_by_role("region",name="已锁定的退出简报")).to_contain_text("服务端缺口")
            expect(page.get_by_role("region",name="最终报告导出")).to_have_count(0)
            assert not exports
            assert writes==["closure-preview","closure-preview","closure-confirmation"]
            browser.close()


def test_association_selection_never_approves_or_starts(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Selection from './src/pages/ResearchAssociationSelection';
createRoot(document.querySelector('main')).render(<Selection project="A" revision={0} disabled={false} onChanged={()=>{}}/>);"""
    bundle = subprocess.run(["node","--input-type=module","-e",BUILD],cwd=FRONTEND,input=entry.encode(),
                            stdout=subprocess.PIPE,check=True).stdout
    base="http://review.invalid/"
    fields=dict(symbols=["SYNTH"],signal=dict(lookback_sessions=20,threshold=2,exclude_current=True,comparison="greater_or_equal"),
                outcome=dict(anchor="signal_close",price_basis="adjusted_close",horizon_sessions=5))
    writes=[]
    def route(r):
        req=r.request
        if req.url==base:
            return r.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if req.url==base+"qa.js":return r.fulfill(content_type="application/javascript",body=bundle)
        assert "/projects/A/team-review/association-selection" in req.url
        if req.method=="GET":
            return r.fulfill(json=dict(project_id="A",epoch=0,available=True,fields=fields,
                                       selection_hash="c"*64 if len(writes)==2 else None))
        action=req.url.rsplit("/",1)[-1]
        writes.append(action)
        assert req.post_data_json==dict(fields=fields,**({"expected_draft":"d"*64,"confirm_selection":True} if action=="confirm" else {}))
        return r.fulfill(json=dict(project_id="A",epoch=0,draft_hash="d"*64,admission_hash="b"*64,selection=fields,
                                   dataset_id="synthetic",selection_hash="c"*64 if action=="confirm" else None))
    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp",prefix="tmp-association-selection-") as tmp:
        for key in ("TEMP","TMP","TMPDIR"):monkeypatch.setenv(key,tmp)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers="block")
            page.context.route("**/*",route)
            page.goto(base)
            form=page.get_by_role("region",name="关联法研究规格")
            expect(form).to_contain_text("信号日复权收盘到后第 5 个交易日复权收盘")
            assert not writes
            form.get_by_role("button",name="预览规格确认").click()
            assert writes==["draft"]
            form.get_by_role("button",name="确认此研究规格").click()
            expect(form.get_by_role("status")).to_contain_text("未批准计算")
            page.reload()
            expect(form.get_by_role("status")).to_contain_text("未批准计算")
            assert writes==["draft","confirm"]
            browser.close()


def test_bound_review(monkeypatch):
    bundle = subprocess.run(["node", "--input-type=module", "-e", BUILD], cwd=FRONTEND,
                            input=ENTRY.encode(), stdout=subprocess.PIPE, check=True).stdout
    origin = "http://review.invalid/"
    version = "a"*64
    state = dict(project_id="A", state="empty", tasks=[], reason="未配置运输", review_version=version, can_start=False)
    writes, unexpected, errors = [], [], []
    summary_writes = []
    summary = dict(items=[dict(role="data", outcome="adopt", reason="数据理由", basis="登记材料"),
                          dict(role="method", outcome="maintain", reason="方法理由", basis="方法回执")],
                   next_step="wait_material", reason="缺少待核材料")
    response_status = 200

    def route(r):
        req = r.request
        if req.url == origin+"?project=A":
            return r.fulfill(content_type="text/html", body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if req.url == origin+"qa.js":
            return r.fulfill(content_type="application/javascript", body=bundle)
        base = origin+"api/v2/research-lab/"
        if req.url.startswith(base):
            path = req.url[len(base):]
            if path.endswith("/team-review/jobs") and req.method=="GET":
                return r.fulfill(json=[])
            if path=="projects/A/team-review/jobs" and req.method=="POST":
                writes.append((path,req.post_data_json))
                if response_status==200:
                    state.update(state="awaiting_summary",can_start=False,initial_answer="隔离初答",minimum_delivery="隔离交付",
                        reason=None,tasks=[dict(role="data",assignment="隔离任务",depends_on=["method"],
                            status="returned",reason=None,opinion="仅供隔离验收")])
                return r.fulfill(status=response_status,json=dict(project_id="A",review_version=state["review_version"],
                    job_id="1"*64,state="completed",plan=None,reason=""))
            if path=="projects/A/team-review/summary" and req.method=="POST":
                summary_writes.append(req.post_data_json)
                if response_status==200:
                    state.update(state="summarized",summary=summary,can_summarize=False)
                return r.fulfill(status=response_status,json=state)
            if path in ("projects/A/team-review", "projects/B/team-review"):
                if req.method == "POST":
                    writes.append((path, req.post_data_json))
                    return r.fulfill(status=response_status, json={**state, "state":"awaiting_summary","can_start":False,
                        "initial_answer":"隔离初答","minimum_delivery":"隔离交付",
                        "reason":None,"tasks":[dict(role="data", assignment="隔离任务", depends_on=["method"],
                                                   status="returned", reason=None, opinion="仅供隔离验收") ]})
                if req.method == "GET":
                    return r.fulfill(status=response_status, json=state if "/A/" in path else
                                     {**state,"project_id":"B","can_start":False,"reason":"B 已结项"})
            if req.method == "GET":
                if path == "datasets":
                    return r.fulfill(json={"items":[]})
                if path in ("projects/A","projects/B"):
                    return r.fulfill(json=dict(project_id=path[-1], original_text=path[-1], epoch=0, answers=[], receipts=[]))
                return r.fulfill(status=404, body="isolated")
        unexpected.append((req.method, req.url))
        r.abort()

    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp",prefix="tmp-team-review-") as tmp:
        for key in ("TEMP","TMP","TMPDIR"):
            monkeypatch.setenv(key,tmp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(5000)
            page.context.route("**/*", route)
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin+"?project=A")
            panel = page.get_by_role("region", name="团队审阅")
            start = panel.get_by_role("button",name="启动团队审阅")
            consent = panel.get_by_role("checkbox",name="我同意发送",exact=False)
            refresh = panel.get_by_role("button",name="刷新团队审阅")
            expect(panel).to_contain_text("未配置运输")
            expect(start).to_have_count(0)
            state.update(state="blocked")
            refresh.click()
            expect(panel).to_contain_text("受阻")
            expect(start).to_have_count(0)
            state.update(project_id="B", can_start=True)
            refresh.click()
            expect(panel.get_by_role("alert")).to_contain_text("不匹配")
            expect(start).to_have_count(0)
            state.update(project_id="A",state="empty", reason=None, review_version="bad")
            refresh.click()
            expect(panel.get_by_role("alert")).to_contain_text("格式无效")
            expect(start).to_have_count(0)
            state.update(review_version="b"*64)
            page.reload()
            expect(start).to_be_visible()
            assert not writes
            response_status=409
            expect(start).to_be_disabled()
            consent.check()
            start.click()
            expect(panel.get_by_role("alert")).to_contain_text("刷新")
            expect(start).to_have_count(0)
            response_status=200
            state.update(review_version="c"*64)
            refresh.click()
            consent.check()
            start.evaluate("b=>{b.click();b.click()}")
            expect(panel).to_contain_text("待汇总")
            expect(panel).to_contain_text("仅供隔离验收")
            expect(panel).to_contain_text("隔离任务")
            for value in ("隔离初答","隔离交付","数据 · 已返回"):
                expect(panel).to_contain_text(value)
            # Hold an old GET past navigation to a different project.
            page.evaluate("""()=>{const real=window.fetch;window.fetch=async(...args)=>{
              const r=await real(...args);if(String(args[0]).endsWith('/A/team-review')){
              window.fetch=real;await new Promise(resolve=>window.oldReply=resolve)}return r}}""")
            refresh.click()
            page.wait_for_function("typeof oldReply==='function'")
            page.get_by_role("button").filter(has=page.get_by_text("B",exact=True)).click()
            expect(panel).to_contain_text("B 已结项")
            page.evaluate("oldReply()")
            expect(start).to_have_count(0)
            state.update(state="blocked",can_start=False,reason="返回后的记录",tasks=[])
            page.get_by_role("button").filter(has=page.get_by_text("A",exact=True)).click()
            expect(panel).to_contain_text("返回后的记录")
            expect(panel).not_to_contain_text("仅供隔离验收")
            for status, expected in (("waiting","等待依赖"),("ready","待派发"),("dispatched","已派发"),
                                     ("failed","失败"),("blocked","受阻")):
                state.update(state="dispatching",tasks=[dict(role="method",assignment="隔离任务",
                                                           depends_on=[],status=status,opinion=None)])
                refresh.click()
                expect(panel).to_contain_text("派工中")
                expect(panel).to_contain_text("方法 · "+expected)
            response_status=503
            refresh.click()
            expect(panel.get_by_role("alert")).to_contain_text("503")
            response_status=200
            summarize=panel.get_by_role("button",name="请求负责人汇总")
            state.update(state="awaiting_summary",reason=None)
            refresh.click()
            expect(panel).to_contain_text("待汇总")
            expect(summarize).to_have_count(0)  # old service
            state.update(summary=None,can_summarize=True,summary_version="bad")
            refresh.click()
            expect(panel).to_contain_text("待汇总")
            expect(summarize).to_have_count(0)
            state.update(summary_version="d"*64,can_summarize=False)
            refresh.click()
            expect(panel).to_contain_text("待汇总")
            expect(summarize).to_have_count(0)
            state.update(can_summarize=True)
            refresh.click()
            expect(summarize).to_be_visible()
            assert not summary_writes
            response_status=409
            expect(summarize).to_be_disabled()
            consent.check()
            summarize.click()
            expect(panel.get_by_role("alert")).to_contain_text("刷新")
            expect(summarize).to_have_count(0)
            response_status=200
            state.update(summary_version="e"*64)
            refresh.click()
            consent.check()
            summarize.evaluate("b=>{b.click();b.click()}")
            advice=panel.get_by_role("region",name="负责人汇总建议")
            for value in ("数据 · 采纳","方法 · 维持原判断","数据理由","登记材料","方法理由",
                          "方法回执","等待材料","缺少待核材料"):
                expect(advice).to_contain_text(value)
            expect(summarize).to_have_count(0)
            expect(advice.get_by_role("button")).to_have_count(0)
            summary["items"][0].update(plan_readiness="ready",delivery=dict(status="unknown"))
            summary["items"][1].update(delivery=dict(status="blocked"))
            page.reload()
            expect(advice).to_contain_text("等待材料")
            expect(advice).to_contain_text("支持编译待审计划")
            expect(advice).to_contain_text("尚未确认交付")
            expect(advice).to_contain_text("未记录")
            expect(advice).to_contain_text("交付受阻")
            expect(advice.get_by_role("link")).to_have_count(0)
            summary["items"][1]["outcome"]="unresolved"
            for step,title in (("ask_user","询问用户"),("stop_round","停止本轮"),("prepare_plan","准备计划")):
                summary["next_step"]=step
                refresh.click()
                expect(advice).to_contain_text(title)
                expect(advice).to_contain_text("方法 · 未决")
                expect(advice.get_by_role("link")).to_have_count(0)
            summary.update(next_step="stop_round",exit_brief=dict(question_binding="e"*64,minimum_delivery="区分缺报",
                findings=[],primary_gap=dict(text="缺少当时的交付登记",refs=["dataset"],work_id="data-work"),
                tried=dict(reason="无法用当前资料识别缺报",reviewed_data_work="data-work",work_id="method-work",
                           attempted_alternatives="unknown"),minimum_supplement="补充当次交付清单"))
            refresh.click()
            brief=panel.get_by_role("region",name="阶段性退出简报")
            for text in ("区分缺报","缺少当时的交付登记","补充当次交付清单","未记录","不等于课题结项"):
                expect(brief).to_contain_text(text)
            summary["exit_brief"]["question_binding"]="0"*64
            refresh.click()
            expect(advice.get_by_role("alert")).to_contain_text("无法核对")
            expect(brief).to_have_count(0)
            browser.close()
    assert summary_writes==[{"review_version":"c"*64,"summary_version":v*64,"allow_role_projection":True} for v in ("d","e")]
    assert writes == [("projects/A/team-review/jobs",{"review_version":v*64,"allow_role_projection":True}) for v in ("b","c")]
    assert not unexpected and not errors


@pytest.mark.parametrize("same_project",[False,True])
def test_begin_auto_summary_then_bound_plan(monkeypatch,same_project):
    entry = """
    import React,{useState} from 'react';import {createRoot} from 'react-dom/client';
    import Review from './src/pages/ResearchTeamReview';
    function App(){const [p,set]=useState('A');return <><button onClick={()=>set('B')}>换题</button>
      <Review key={p} project={p} revision={0}/></>}
    createRoot(document.querySelector('main')).render(<App/>);
    """
    bundle=subprocess.run(["node","--input-type=module","-e",BUILD],cwd=FRONTEND,
                          input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    version, receipt, plan_hash=("a"*64,"b"*64,"c"*64)
    empty=dict(project_id="A",review_version=version,state="empty",tasks=[],can_start=True)
    review=dict(**{**empty,"state":"summarized","can_start":False},can_prepare_plan=True,summary_receipt=receipt,
                summary=dict(items=[],next_step="prepare_plan",reason="固定汇总"))
    child=dict(project_id="child+one",plan_hash=plan_hash,approved=False,execution_started=False)
    if same_project:
        child.update(project_id="A",epoch=0,source_hash="e"*64,method_admission=dict(admission_hash="f"*64),
                     understanding_provenance=dict(origin="human_team_association_v1",project_id="A",epoch=0,
                       review_version=version,summary_receipt=receipt,selection_hash="9"*64,
                       source_hash="e"*64,admission_hash="f"*64))
    job=dict(project_id="A",review_version=version,job_id="1"*64,state="queued",reason="",plan=None)
    origin="http://team-plan.invalid/"
    base=origin+"api/v2/research-lab/projects/"
    requests,unexpected=[],[]
    started=False
    def route(r):
        nonlocal started
        method,url=r.request.method,r.request.url
        if method=="GET":
            if url==origin:
                return r.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
            if url==origin+"qa.js":
                return r.fulfill(content_type="application/javascript",body=bundle)
            if url==base+"A/team-review":
                return r.fulfill(json=review if started else empty)
            if url==base+"A/team-review/jobs":
                return r.fulfill(json=[job] if started else [])
            if url==base+"B/team-review/jobs":
                return r.fulfill(json=[])
            if url==base+"B/team-review":
                return r.fulfill(json={**empty,"project_id":"B","can_start":False,"reason":"课题 B"})
        if method=="POST" and url==base+"A/team-review/jobs":
            requests.append((url,r.request.post_data_json))
            started=True
            return r.fulfill(json=job)
        unexpected.append((method,url))
        r.abort()

    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp",prefix="tmp-team-plan-") as tmp:
        for name in ("TMP","TEMP","TMPDIR"):
            monkeypatch.setenv(name,tmp)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers="block")
            page.context.route("**/*",route)
            page.goto(origin)
            button=lambda name:page.get_by_role("button",name=name)
            preview=button("预览子课题计划")
            child_link=page.get_by_role("link",name="查看子课题计划")
            link=page.get_by_text("本课题待审计划已生成，请在下方核对。") if same_project else child_link
            expect(button("启动团队审阅")).to_be_disabled()
            page.get_by_role("checkbox",name="不发送快照数据行",exact=False).check()
            button("启动团队审阅").evaluate("b=>{b.click();b.click()}")
            expect(page.get_by_text("固定汇总")).to_be_visible()
            expect(button("请求负责人汇总")).to_have_count(0)
            assert requests==[(base+"A/team-review/jobs",{"review_version":version,"allow_role_projection":True})]
            expect(page.get_by_text("等待后台领取")).to_be_visible()
            expect(preview).to_have_count(0)
            job.update(state="completed",plan={**child,"summary_receipt":receipt})
            if same_project:
                expect(link).to_be_visible()
                expect(child_link).to_have_count(0)
            else:
                expect(link).to_have_attribute("href","/?tool=research-lab&project=child%2Bone")
            expect(page.get_by_text(plan_hash)).to_be_visible()
            button("刷新团队审阅").click()
            expect(link).to_be_visible()
            expect(preview).to_have_count(0)
            assert len(requests)==1
            # A new receipt invalidates the old child link. Delay this response past a project switch.
            review.update(summary_receipt="d"*64,can_prepare_plan=False)
            button("刷新团队审阅").click()
            expect(button("刷新团队审阅")).to_be_enabled()
            expect(link).to_have_count(0)
            expect(preview).to_have_count(0)
            review.update(can_prepare_plan=True)
            page.evaluate("""()=>{const real=window.fetch;window.fetch=async(...a)=>{
              const r=await real(...a);if(String(a[0]).endsWith('/A/team-review/jobs')){
              await new Promise(resolve=>window.releasePlan=resolve)}return r}}""")
            button("刷新团队审阅").click()
            page.wait_for_function("typeof releasePlan==='function'")
            button("换题").click()
            expect(page.get_by_text("课题 B")).to_be_visible()
            page.evaluate("releasePlan()")
            expect(link).to_have_count(0)
            expect(preview).to_have_count(0)
            assert len(requests)==1
            browser.close()
    assert not unexpected


@pytest.mark.parametrize('material',['user_answer','dataset'])
def test_user_supplement_is_bound_local_and_survives_reload(monkeypatch,material):
    entry="""
    import React from 'react';import {createRoot} from 'react-dom/client';
    import Form from './src/pages/ResearchTeamSupplement';
    createRoot(document.querySelector('main')).render(<Form project="A" version={'a'.repeat(64)}
      summary={'b'.repeat(64)} decision={'c'.repeat(64)} branch="method" material="MATERIAL"/>);
    """.replace("MATERIAL",material)
    bundle=subprocess.run(["node","--input-type=module","-e",BUILD],cwd=FRONTEND,
                          input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    origin="http://team-inbox.invalid/"
    posts,unexpected=[],[]
    row=dict(wake="d"*64,state="pending",version="a"*64,summary="b"*64,decision="c"*64,
             branch="method",ref=material)
    def route(r):
        if r.request.url==origin:
            return r.fulfill(content_type="text/html",body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if r.request.url==origin+"qa.js":
            return r.fulfill(content_type="application/javascript",body=bundle)
        if r.request.url.startswith(origin+"api/v2/research-lab/projects/A/team-review/inbox/dataset-option?") and material=='dataset':
            return r.fulfill(json=dict(ref='dataset',dataset_id='registered-sample',preview_hash='f'*64))
        if r.request.url==origin+"api/v2/research-lab/projects/A/team-review/inbox":
            if r.request.method=="GET":
                return r.fulfill(json=[row] if posts else [{**row,"decision":"e"*64}])
            if r.request.method=="POST":
                posts.append(r.request.post_data_json)
                return r.fulfill(json={"state":"pending","wake":row["wake"]})
        unexpected.append(r.request.url)
        r.abort()
    with TemporaryDirectory(dir=FRONTEND.parents[1]/"_tmp",prefix="tmp-team-inbox-") as tmp:
        for name in ("TMP","TEMP","TMPDIR"):
            monkeypatch.setenv(name,tmp)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers="block")
            page.context.route("**/*",route)
            page.goto(origin)
            if material=='user_answer':
                page.get_by_role("textbox").fill("只看事后描述。")
            else:
                expect(page.get_by_text("已登记材料：registered-sample")).to_be_visible()
                expect(page.get_by_role("textbox")).to_have_count(0)
            send=page.get_by_role("button",name="提交本地专员和负责人复核")
            expect(send).to_be_enabled()
            send.evaluate("b=>{b.click();b.click()}")
            expect(page.get_by_text("等待本地审阅")).to_be_visible()
            row.update(state='returned',receipt='7'*64,local_lead=dict(state='returned',receipt='8'*64,
                specialist_receipt='7'*64,outcome='unresolved',next_step='wait_material'))
            page.reload()
            expect(page.get_by_text("负责人：仍未决；等待材料")).to_be_visible()
            expect(send).to_have_count(0)
            row['local_lead']['specialist_receipt']='9'*64
            page.get_by_role("button",name="核对收件状态").click()
            expect(page.get_by_role("alert")).to_contain_text("无法核对")
            browser.close()
    assert not unexpected and posts==[dict(expected_version="a"*64,expected_summary="b"*64,
        expected_decision="c"*64,branch="method",allow_local_review=True,allow_local_lead=True,
        material=dict(ref="user_answer",value="只看事后描述。") if material=='user_answer' else
        dict(ref='dataset',preview_hash='f'*64))]
