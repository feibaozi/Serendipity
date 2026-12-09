"""Real summary-owner component with fixed GETs, not a live research chain."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_team_review_browser import BUILD, FRONTEND


def test_summary_owner_business_and_helper_render_without_writes(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    css = (FRONTEND/'src/styles.css').read_text(encoding='utf8') + (FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts = FRONTEND.parents[1]/'_tmp'/'sop-summary-owner-ui'
    artifacts.mkdir(parents=True, exist_ok=True)
    origin = dict(stage='summary', request_binding='1'*64)
    progress = dict(summary='已核专员回件，继续检查解释边界。', unresolved='目录尚不能证明研究已完成。',
        approach='请观察职责复查。', decision_use='据此汇总实际依据和限制。', next_action='continue')
    ask = dict(role='observer', question='目录能证明同窗比较已完成吗？', decision_use='保留计算前的证据缺项。')
    primary = dict(task_id='2'*64, role='data', kind='primary', goal='核目录口径。',
        completion_criteria='说明依据及缺项。', assignment='核登记说明。', depends_on=[], status='returned', opinion='实际观测仍缺。')
    result = dict(items=[dict(task_id=primary['task_id'], work_id='3'*64, role='data', outcome='adopt',
        reason='采用实际材料边界。', basis='登记摘要未包含研究结果。')], next_step='wait_material', reason='保留缺项，尚未启动正式计算。')
    kinds = [('task_progress', progress), ('ask_role', ask), ('business_decision', result)]
    owner = dict(owner_work_id='4'*64, stage_origin=origin, state='completed', progress=progress,
        peer_messages=[dict(request_id='5'*64, message_id='6'*64)], application=dict(kind='business_decision', binding='7'*64),
        steps=[dict(step_binding=format(index+8, 'x')*64, status='accepted', output_kind=kind, value=value,
            application=dict(kind=kind, binding='7'*64), safe_errors=None) for index,(kind,value) in enumerate(kinds)])
    helper = dict(task_id='b'*64, role='observer', kind='assistance', parent_task_id=None,
        parent_origin=dict(kind='owner_stage', owner_work_id=owner['owner_work_id'], step_binding='9'*64, stage_origin=origin),
        goal=ask['question'], completion_criteria='独立检查证据边界。', assignment='复查目录。', depends_on=[],
        status='returned', opinion='目录只提供设计线索。')
    state = dict(project_id='A', review_version='a'*64, phase='primary_assigned', state='summarized',
        initial_answer='先核目录边界。', minimum_delivery='实际依据与计算前缺项。', primary_publication_binding='c'*64,
        tasks=[primary,helper], coordinations=[], owner_works=[owner], local_handoffs=[], can_start=False, can_summarize=False,
        can_prepare_plan=False, summary=result, summary_receipt='7'*64)
    writes, errors, consoles = [], [], []

    def route(request):
        if request.request.method != 'GET':
            writes.append(request.request.url)
            return request.abort()
        url = request.request.url
        if url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if url.endswith('/qa.css'):
            return request.fulfill(content_type='text/css', body=css)
        if url.endswith('/team-review/jobs'):
            return request.fulfill(json=[])
        if url.endswith('/team-review'):
            return request.fulfill(json=state)
        return request.fulfill(content_type='text/html', body='<meta charset="utf-8"><title>汇总阶段验收</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=artifacts, prefix='chromium-') as temp:
        for key in ('TEMP','TMP','TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport=dict(width=1280,height=900), service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: consoles.append(message.text) if message.type in ('error','warning') else None)
            page.goto('http://review.invalid/')
            assert page.title() == '汇总阶段验收'
            panel = page.get_by_role('region', name='负责人持续工作', exact=True)
            expect(panel).to_contain_text('汇总阶段')
            expect(panel).to_contain_text('负责人汇总：审阅 1 项成果')
            expect(panel).to_contain_text(result['reason'])
            expect(panel).not_to_contain_text('undefined')
            page.locator('#team-task-'+helper['task_id']).get_by_role('link', name='负责人汇总阶段').click()
            assert page.url.endswith('#owner-work-'+owner['owner_work_id'])
            expect(page.get_by_role('button', name='请求负责人汇总')).to_have_count(0)
            page.screenshot(path=str(artifacts/'summary-owner-desktop.png'), full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            page.screenshot(path=str(artifacts/'summary-owner-mobile.png'), full_page=True)
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('阶段决定已应用')
            expect(page.get_by_role('alert')).to_have_count(0)
            assert writes == [] and errors == [] and consoles == []
            browser.close()
