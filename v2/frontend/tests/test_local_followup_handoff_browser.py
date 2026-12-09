"""Fixed HTTP source views through the real component; no research execution."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_team_review_browser import BUILD, FRONTEND


def test_returned_supplement_refreshes_common_records_without_remount_loop(monkeypatch):
    _returned_supplement(monkeypatch, delayed_capture=False)


def test_returned_supplement_waits_for_delayed_public_capture_then_stops_polling(monkeypatch):
    _returned_supplement(monkeypatch, delayed_capture=True)


def _returned_supplement(monkeypatch, *, delayed_capture):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    css = (FRONTEND/'src/styles.css').read_text(encoding='utf8') + (FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts = FRONTEND.parents[1]/'_tmp'/'sop-local-handoff-ui'
    artifacts.mkdir(parents=True, exist_ok=True)
    version, summary, task, decision = 'a'*64, 'b'*64, 'c'*64, 'd'*64
    primary = dict(task_id=task, role='data', kind='primary', goal='核目录边界。',
        completion_criteria='保留实际缺项。', assignment='核登记说明。', depends_on=[], status='returned', opinion='仍缺观测。')
    result = dict(items=[dict(task_id=task, work_id='e'*64, role='data', outcome='adopt',
        reason='保留原始汇总意见。', basis='登记材料不含研究结果。')], next_step='wait_material', reason='等待补料，未启动计算。')
    state = dict(project_id='A', review_version=version, phase='primary_assigned', state='summarized',
        initial_answer='先核材料。', minimum_delivery='核实依据与缺项。', primary_publication_binding='f'*64,
        tasks=[primary], coordinations=[], owner_works=[], local_handoffs=[], can_start=False,
        can_summarize=False, can_prepare_plan=False, summary=result, summary_receipt=summary)
    job = dict(job_id='1'*64, chain_id='chain', project_id='A', review_version=version,
        state='completed', reason='plan', plan=None, decision=dict(action='wait_material', project='A',
        version=version, summary_receipt=summary, binding=decision, reason='需核实登记材料。',
        gates={task:dict(dataset=['请补充已登记材料。'])}, closed=False, authorized_to_execute=False))
    handoff = dict(state='verified', binding='2'*64, handoff_id='3'*64, project_id='A', review_version=version,
        source_kind='local_followup', permission=dict(local_only=True, external_allowed=False, authorized_to_execute=False),
        source_current=True, effective_summary=False, wake='4'*64, summary_receipt=summary, task_id=task, role='data',
        specialist=dict(ticket='5'*64, receipt='6'*64, outcome='revise', reason='本地新增口径仍缺实际观测。', ref='dataset'),
        lead=dict(ticket='7'*64, receipt='8'*64, specialist_receipt='6'*64, outcome='adopt',
        reason='采用局部意见，保留缺项。', next_step='wait_material'), successor=None)
    rows, writes, errors, consoles, reads, returned_reads = [], [], [], [], [], []

    def route(request):
        url, method = request.request.url, request.request.method
        if method != 'GET':
            writes.append((url, request.request.post_data_json))
            assert method == 'POST' and url.endswith('/team-review/inbox')
            assert request.request.post_data_json == dict(expected_version=version, expected_summary=summary,
                expected_decision=decision, branch=task, material=dict(ref='dataset', preview_hash='9'*64),
                allow_local_review=True, allow_local_lead=True)
            rows.append(dict(wake='4'*64, handoff_id='3'*64, state='returned', version=version, summary=summary, decision=decision,
                branch=task, ref='dataset', receipt='6'*64, local_reviewer_available=True,
                local_lead=dict(state='returned', receipt='8'*64, specialist_receipt='6'*64,
                    outcome='adopt', next_step='wait_material')))
            if not delayed_capture:
                state['local_handoffs'] = [handoff]
            return request.fulfill(status=202, json=dict(state='pending', wake='4'*64))
        if url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if url.endswith('/qa.css'):
            return request.fulfill(content_type='text/css', body=css)
        if '/inbox/dataset-option?' in url:
            return request.fulfill(json=dict(ref='dataset', dataset_id='registered-synthetic', preview_hash='9'*64))
        if url.endswith('/team-review/inbox'):
            if rows:
                returned_reads.append(rows[0]['receipt'])
                # The real worker can commit its local return before its next
                # maintenance capture. Only a later read makes that capture
                # visible; the first returned notification still sees [] .
                if delayed_capture and len(returned_reads) == 2:
                    state['local_handoffs'] = [handoff]
            return request.fulfill(json=rows)
        if url.endswith('/team-review/jobs'):
            return request.fulfill(json=[job])
        if url.endswith('/team-review'):
            reads.append(url)
            return request.fulfill(json=state)
        return request.fulfill(content_type='text/html', body='<meta charset="utf-8"><title>本地交接验收</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=artifacts, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport=dict(width=1280, height=900), service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: consoles.append(message.text) if message.type in ('error', 'warning') else None)
            page.goto('http://review.invalid/')
            submit = page.get_by_role('button', name='提交本地专员和负责人复核')
            expect(submit).to_be_enabled()
            submit.click()
            panel = page.get_by_role('region', name='补料复审交接', exact=True)
            expect(panel).to_contain_text(handoff['specialist']['reason'], timeout=15000 if delayed_capture else 5000)
            expect(panel).to_contain_text(handoff['lead']['reason'])
            expect(panel).to_contain_text('局部意见尚未纳入当前汇总')
            expect(panel).to_contain_text('仅限本地使用，不授权外发或研究计算')
            expect(page.get_by_text('保留原始汇总意见。', exact=True)).to_be_visible()
            # The completed job has no parent poll. A returned child must refresh once,
            # retaining its receipt observer rather than remounting indefinitely.
            if delayed_capture:
                assert len(returned_reads) >= 2 and len(reads) >= 3
                captured_reads, captured_inbox_reads = len(reads), len(returned_reads)
                page.wait_for_timeout(4500)
                assert len(reads) == captured_reads and len(returned_reads) == captured_inbox_reads
            else:
                assert len(reads) == 2
            page.get_by_role('button', name='核对收件状态').click()
            page.wait_for_timeout(500)
            assert len(reads) == (captured_reads if delayed_capture else 2) and len(writes) == 1
            page.screenshot(path=str(artifacts/'local-handoff-desktop.png'), full_page=True)
            page.set_viewport_size(dict(width=390, height=844))
            page.screenshot(path=str(artifacts/'local-handoff-mobile.png'), full_page=True)
            handoff['source_current'] = False
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('历史局部复审')
            expect(panel).to_contain_text(handoff['specialist']['reason'])
            state['local_handoffs'] = [{key: value for key, value in handoff.items() if key in (
                'binding', 'handoff_id', 'project_id', 'review_version', 'source_kind', 'permission',
                'source_current', 'effective_summary')} | dict(state='unverified', reason='source_unverified')]
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('本地复审原件待核')
            expect(panel).not_to_contain_text(handoff['specialist']['reason'])
            expect(panel).not_to_contain_text(handoff['lead']['reason'])
            expect(page.get_by_role('alert')).to_have_count(0)
            assert len(writes) == 1 and errors == [] and consoles == []
            browser.close()
