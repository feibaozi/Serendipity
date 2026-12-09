"""Fixed GET component evidence for durable owner work; no service/autonomy claim."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


def test_owner_progress_helper_origin_and_actual_business_application_are_read_only(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    owner_id, case_id, task_id, helper_id = ('1'*64, '2'*64, '3'*64, '4'*64)
    origin = dict(stage='coordination', case_id=case_id, request_binding='5'*64)
    progress = dict(summary='已核相关方法成果并记录当前协调缺口。', unresolved='仍需核对同事的独立建议。',
        approach='先请同事检查依赖，再决定能继续哪些工作。', decision_use='据实际回信调整本协调步骤。', next_action='continue')
    request = dict(role='observer', question='请核对当前依赖是否有依据。', decision_use='决定是否让数据任务继续。')
    steps = [dict(step_binding='6'*64, status='accepted', output_kind='task_progress', value=progress,
        application=dict(kind='task_progress', binding='7'*64), safe_errors=None),
        dict(step_binding='8'*64, status='accepted', output_kind='ask_role', value=request,
        application=dict(kind='ask_role', binding='9'*64), safe_errors=None)]
    owner = dict(owner_work_id=owner_id, stage_origin=origin, state='waiting', progress=progress,
        peer_messages=[], steps=steps, application=steps[-1]['application'])
    def task(identifier, role, **changes):
        value = dict(task_id=identifier, role=role, kind='primary', parent_origin=None,
            goal='核查目录', completion_criteria='保留来源和未知。', assignment='核材料', depends_on=[], status='waiting')
        value.update(changes)
        return value
    state = dict(project_id='A', review_version='a'*64, state='dispatching', can_start=False, coordinations=[],
        tasks=[task(task_id,'data'), task(helper_id,'observer',kind='assistance', goal=request['question'], status='dispatched',
            parent_task_id=None, parent_origin=dict(kind='owner_stage',owner_work_id=owner_id,
                step_binding='8'*64,stage_origin=origin))], owner_works=[owner], summary=None)
    writes, errors = [], []
    def route(request):
        if request.request.method != 'GET':
            writes.append(request.request.url)
            return request.abort()
        if request.request.url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript',body=bundle)
        if request.request.url.endswith('/team-review/jobs'):
            return request.fulfill(json=[])
        if request.request.url.endswith('/team-review'):
            return request.fulfill(json=state)
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')
    artifact = FRONTEND.parents[1]/'_tmp'/'sop-owner-stage-ui'
    artifact.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=artifact,prefix='chromium-') as temp:
        for key in ('TEMP','TMP','TMPDIR'):
            monkeypatch.setenv(key,temp)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch()
            page=browser.new_page(service_workers='block')
            page.context.route('**/*',route)
            page.on('pageerror',lambda error: errors.append(str(error)))
            page.goto('http://review.invalid/')
            panel=page.get_by_role('region',name='负责人持续工作',exact=True)
            expect(panel).to_be_visible()
            expect(panel).to_contain_text(progress['summary'])
            expect(panel).to_contain_text(progress['unresolved'])
            expect(panel).to_contain_text(request['question'])
            expect(panel).not_to_contain_text('业务决定已实际应用')
            link=page.locator('#team-task-'+helper_id).get_by_role('link',name='负责人协调阶段')
            expect(link).to_have_attribute('href','#owner-work-'+owner_id)
            link.click()
            assert page.url.endswith('#owner-work-'+owner_id)
            owner.update(state='completed',peer_messages=[dict(request_id='b'*64,message_id='c'*64)])
            owner['steps'].append(dict(step_binding='d'*64,status='accepted',output_kind='business_decision',
                value=dict(action='revise_dependencies',reason='相关方法已可复用，按实际依赖继续。'),
                application=dict(kind='business_decision',binding='e'*64),safe_errors=None))
            page.get_by_role('button',name='刷新团队审阅').click()
            expect(panel).to_contain_text('阶段决定已应用')
            expect(panel).to_contain_text('业务决定已实际应用')
            expect(panel).to_contain_text('已接回协助消息：1 条')
            assert writes==[] and errors==[]
            browser.close()
