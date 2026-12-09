"""Actual component, fixed GETs: first-stage phase is not inferred from helper count.

Browser plugin not available; use the project's existing Playwright workflow.
This is component evidence, not a live backend or autonomous research run.
"""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


def test_lead_preparation_helper_and_real_publication_remain_read_only(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    css = (FRONTEND/'src/styles.css').read_text(encoding='utf-8') + (FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf-8')
    artifact = FRONTEND.parents[1]/'_tmp'/'sop-lead-owner-ui'
    artifact.mkdir(parents=True, exist_ok=True)
    progress = dict(summary='先记录题意与材料之间的未决口径。', unresolved='目录是否足以证明实际覆盖？',
        approach='点名观察职责核其解释边界。', decision_use='决定首轮主任务的目标和完成判据。', next_action='continue')
    ask = dict(role='observer', question='目录能够证明实际同窗覆盖吗？', decision_use='保留缺项并据此派工。')
    origin = dict(stage='lead', request_binding='1'*64)
    steps = [dict(step_binding='2'*64, status='accepted', output_kind='task_progress', value=progress,
                  application=dict(kind='task_progress', binding='3'*64), safe_errors=None)]
    owner = dict(owner_work_id='4'*64, stage_origin=origin, state='ready', progress=progress, peer_messages=[],
                 steps=steps, application=steps[0]['application'])
    state = dict(project_id='A', review_version='a'*64, phase='not_started', state='empty', can_start=True,
        primary_publication_binding=None, initial_answer=None, minimum_delivery=None, tasks=[], coordinations=[],
        owner_works=[], local_handoffs=[], can_summarize=False, can_prepare_plan=False, summary=None)
    writes, errors, consoles = [], [], []

    def route(request):
        if request.request.method != 'GET':
            writes.append(request.request.url)
            return request.abort()
        path = request.request.url
        if path.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if path.endswith('/qa.css'):
            return request.fulfill(content_type='text/css', body=css)
        if path.endswith('/team-review/jobs'):
            return request.fulfill(json=[])
        if path.endswith('/team-review'):
            return request.fulfill(json=state)
        return request.fulfill(content_type='text/html', body='<meta charset="utf-8"><title>研究团队准备阶段验收</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=artifact, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport=dict(width=1280, height=900), service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: consoles.append(message.text) if message.type in ('error', 'warning') else None)
            page.goto('http://review.invalid/')
            assert page.title() == '研究团队准备阶段验收' and page.url == 'http://review.invalid/'
            expect(page.get_by_text('尚未派主任务', exact=False)).to_be_visible()
            expect(page.get_by_role('button', name='启动团队审阅')).to_be_visible()
            page.screenshot(path=str(artifact/'not-started.png'), full_page=False)
            state.update(phase='preparing', state='awaiting_lead', can_start=False, owner_works=[owner])
            page.get_by_role('button', name='刷新团队审阅').click()
            panel = page.get_by_role('region', name='负责人持续工作', exact=True)
            expect(panel).to_contain_text('派工准备阶段')
            expect(panel).to_contain_text(progress['summary'])
            expect(page.get_by_text('负责人正在准备派工，协助可继续', exact=False)).to_be_visible()
            expect(page.get_by_text('最低交付', exact=True)).to_have_count(0)
            expect(page.get_by_role('button', name='启动团队审阅')).to_have_count(0)
            expect(page.get_by_role('button', name='请求负责人汇总')).to_have_count(0)
            steps.append(dict(step_binding='5'*64, status='accepted', output_kind='ask_role', value=ask,
                application=dict(kind='ask_role', binding='6'*64), safe_errors=None))
            owner.update(state='waiting', application=steps[-1]['application'])
            helper = dict(task_id='7'*64, role='observer', kind='assistance', parent_task_id=None,
                parent_origin=dict(kind='owner_stage', owner_work_id=owner['owner_work_id'], step_binding='5'*64, stage_origin=origin),
                goal=ask['question'], completion_criteria='说明有据部分与限制。', assignment='检查题意和目录边界。',
                depends_on=[], status='returned', opinion='目录不能证明实际覆盖。')
            state['tasks'] = [helper]
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text(ask['question'])
            link = page.locator('#team-task-'+helper['task_id']).get_by_role('link', name='负责人派工准备阶段')
            link.click()
            assert page.url.endswith('#owner-work-'+owner['owner_work_id'])
            expect(page.get_by_text('首轮任务已发布', exact=False)).to_have_count(0)
            page.screenshot(path=str(artifact/'preparing-helper.png'), full_page=False)
            decision = dict(initial_answer='先核目录身份及解释边界，实际覆盖未证。', minimum_delivery='有据部分与计算前缺项。',
                assignments=[dict(task_ref='identity', role='data', goal='核身份与材料边界。', completion_criteria='说明依据与缺项。',
                    refs=['dataset', 'peer:'+'b'*64], depends_on=[])])
            publication = '8'*64
            steps.append(dict(step_binding='9'*64, status='accepted', output_kind='business_decision', value=decision,
                application=dict(kind='business_decision', binding=publication), safe_errors=None))
            owner.update(state='completed', peer_messages=[dict(request_id='b'*64, message_id='c'*64)], application=steps[-1]['application'])
            state.update(phase='primary_assigned', state='dispatching', initial_answer=decision['initial_answer'],
                minimum_delivery=decision['minimum_delivery'], primary_publication_binding=publication)
            state['tasks'].append(dict(task_id='d'*64, role='data', kind='primary', parent_origin=None,
                goal=decision['assignments'][0]['goal'], completion_criteria='说明依据与缺项。', assignment='核目录。', depends_on=[], status='ready'))
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(page.get_by_text('首轮任务已发布', exact=False)).to_be_visible()
            expect(page.get_by_text('最低交付', exact=True)).to_be_visible()
            expect(panel).to_contain_text('负责人初答：'+decision['initial_answer'])
            expect(panel).to_contain_text('业务决定已实际应用')
            expect(panel).not_to_contain_text('undefined')
            expect(page.get_by_role('alert')).to_have_count(0)
            page.screenshot(path=str(artifact/'primary-published.png'), full_page=False)
            page.set_viewport_size(dict(width=390, height=844))
            page.screenshot(path=str(artifact/'mobile-published.png'), full_page=False)
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('阶段决定已应用')
            assert writes == [] and errors == [] and consoles == []
            assert page.locator('vite-error-overlay, nextjs-portal').count() == 0
            browser.close()
