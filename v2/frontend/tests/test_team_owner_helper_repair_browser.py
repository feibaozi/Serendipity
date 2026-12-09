"""Actual service DTOs; component GET replay adds no model or research authority."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect,sync_playwright
from test_team_review_browser import BUILD,FRONTEND


def test_actual_owner_helper_terminal_keeps_hold_conditions_and_pending_disposition_read_only(monkeypatch):
    directory=Path(__file__).parent/'fixtures'
    payload=(directory/'owner_helper_terminal_public.json').read_bytes()
    manifest=json.loads((directory/'owner_helper_terminal_public.manifest.json').read_text(encoding='utf8'))
    assert hashlib.sha256(payload).hexdigest()==manifest['sha256'] and len(payload)==manifest['bytes']
    assert manifest['removed_fields']==manifest['modified_fields']==[]
    assert manifest['source']['sql_unchanged'] and not manifest['source']['lifespan_started']
    record=json.loads(payload)
    terminal,=record['owner_helper_terminals']
    helper,=record['tasks']
    owner,=record['owner_works']
    assert terminal['status']=='hold' and terminal['task_id']==helper['task_id']
    assert terminal['parent_origin']['owner_work_id']==owner['owner_work_id']
    assert helper['kind']=='assistance' and helper['parent_task_id'] is None and helper['status']=='failed'
    assert record['phase']=='preparing' and record['summary'] is None
    assert not record['can_start'] and not record['can_summarize'] and not record['can_prepare_plan']
    entry="""import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="""+json.dumps(record['project_id'])+""" revision={0}/>);"""
    bundle=subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    css=(FRONTEND/'src/styles.css').read_text(encoding='utf8')+(FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts=FRONTEND.parents[1]/'_tmp'/'sop-owner-helper-repair-ui'
    artifacts.mkdir(parents=True,exist_ok=True)
    reads,writes,errors,consoles=[],[],[],[]
    def route(request):
        url,method=request.request.url,request.request.method
        if method!='GET':
            writes.append((method,url));return request.abort()
        if url.endswith('/qa.js'):return request.fulfill(content_type='application/javascript',body=bundle)
        if url.endswith('/qa.css'):return request.fulfill(content_type='text/css',body=css)
        if url.endswith('/team-review/jobs'):return request.fulfill(json=[])
        if url.endswith('/team-review'):
            reads.append(terminal['message_id'])
            return request.fulfill(content_type='application/json',body=payload)
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><title>真实协助终态待处置</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')
    with TemporaryDirectory(dir=artifacts,prefix='chromium-') as temporary:
        for key in ('TEMP','TMP','TMPDIR'):monkeypatch.setenv(key,temporary)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch()
            page=browser.new_page(viewport=dict(width=1280,height=960),service_workers='block')
            page.context.route('**/*',route)
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('console',lambda message:consoles.append(message.text) if message.type in ('error','warning') else None)
            page.goto('http://review.invalid/')
            assert page.url=='http://review.invalid/' and page.title()=='真实协助终态待处置'
            panel=page.get_by_role('region',name='协助待负责人处置',exact=True)
            expect(panel).to_contain_text('本人暂留')
            for text in terminal['hold_opinion'].values():expect(panel).to_contain_text(text)
            expect(panel).to_contain_text('尚未形成停止或改派决定；独立工作可继续')
            expect(panel.locator('a[href="#team-task-'+helper['task_id']+'"]')).to_have_count(1)
            expect(panel.locator('a[href="#owner-work-'+owner['owner_work_id']+'"]')).to_have_count(1)
            expect(page.locator('#team-task-'+helper['task_id'])).to_contain_text(helper['goal'])
            owner_card=page.locator('#owner-work-'+owner['owner_work_id'])
            expect(owner_card).to_contain_text(owner['steps'][0]['value']['question'])
            expect(owner_card).to_contain_text(owner['steps'][0]['value']['decision_use'])
            expect(page.get_by_role('button',name=re.compile('批准|启动|结项|开始计算'))).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            expect(page.locator('vite-error-overlay')).to_have_count(0)
            page.screenshot(path=str(artifacts/'owner-helper-terminal-desktop.png'),full_page=True)
            details=panel.locator('details')
            expect(details.locator('summary')).to_have_text('终态来源')
            details.locator('summary').click()
            for binding in (terminal['request_id'],terminal['claim_binding'],terminal['result_binding']):
                expect(details).to_contain_text(binding)
            page.screenshot(path=str(artifacts/'owner-helper-terminal-source.png'),full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),page.evaluate(
                '({width:window.innerWidth,scrollWidth:document.documentElement.scrollWidth})')
            page.screenshot(path=str(artifacts/'owner-helper-terminal-mobile.png'),full_page=True)
            page.get_by_role('button',name='刷新团队审阅',exact=True).click()
            expect(panel).to_contain_text(terminal['hold_opinion']['reason'])
            page.wait_for_timeout(650)
            assert len(reads)==2 and writes==[] and errors==[] and consoles==[]
            browser.close()
    (artifacts/'terminal-browser-report.json').write_text(json.dumps(dict(reads=len(reads),writes=writes,
        page_errors=errors,console_errors=consoles,viewport_mobile=390,source_sha256=manifest['sha256'],
        source_kind=manifest['source']['kind'],model_calls=0,research_compute=0,
        browser='Playwright: Browser plugin not available'),ensure_ascii=False,indent=2),encoding='utf8')


def test_actual_owner_helper_corrected_progress_and_ordinary_answer_reach_the_original_owner(monkeypatch):
    directory=Path(__file__).parent/'fixtures'
    payload=(directory/'owner_helper_repair_current_public.json').read_bytes()
    manifest=json.loads((directory/'owner_helper_repair_current_public.manifest.json').read_text(encoding='utf8'))
    assert hashlib.sha256(payload).hexdigest()==manifest['sha256'] and len(payload)==manifest['bytes']
    assert manifest['removed_fields']==manifest['modified_fields']==[]
    assert manifest['source']['receipt_count']==9 and set(manifest['source']['model_statuses'])=={'returned'}
    assert manifest['source']['final_ordinary_ticket']!=manifest['source']['action_repair_ticket']
    record=json.loads(payload)
    helper=next(task for task in record['tasks'] if task['kind']=='assistance')
    primary=next(task for task in record['tasks'] if task['kind']=='primary')
    lead=next(item for item in record['owner_works'] if item['stage_origin']['stage']=='lead')
    summary=next(item for item in record['owner_works'] if item['stage_origin']['stage']=='summary')
    assert helper['status']==primary['status']=='returned' and len(helper['progress_repairs'])==1
    assert lead['state']==summary['state']=='completed' and len(lead['peer_messages'])==2
    assert [step['output_kind'] for step in lead['steps']]==['ask_role','task_progress','business_decision']
    assert lead['steps'][1]['value']['wait_for']==dict(kind='peer',request_id=helper['request_id'])
    assert not record.get('owner_helper_terminals') and not record['can_start'] and not record['can_prepare_plan']
    entry="""import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="""+json.dumps(record['project_id'])+""" revision={0}/>);"""
    bundle=subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    css=(FRONTEND/'src/styles.css').read_text(encoding='utf8')+(FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts=FRONTEND.parents[1]/'_tmp'/'sop-owner-helper-repair-ui'
    artifacts.mkdir(parents=True,exist_ok=True)
    reads,writes,errors,consoles=[],[],[],[]
    def route(request):
        url,method=request.request.url,request.request.method
        if method!='GET':
            writes.append((method,url));return request.abort()
        if url.endswith('/qa.js'):return request.fulfill(content_type='application/javascript',body=bundle)
        if url.endswith('/qa.css'):return request.fulfill(content_type='text/css',body=css)
        if url.endswith('/team-review/jobs'):return request.fulfill(json=[])
        if url.endswith('/team-review'):
            reads.append(record['summary_receipt'])
            return request.fulfill(content_type='application/json',body=payload)
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><title>真实协助本人补正与普通交件</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')
    with TemporaryDirectory(dir=artifacts,prefix='chromium-') as temporary:
        for key in ('TEMP','TMP','TMPDIR'):monkeypatch.setenv(key,temporary)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch()
            page=browser.new_page(viewport=dict(width=1280,height=960),service_workers='block')
            page.context.route('**/*',route)
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('console',lambda message:consoles.append(message.text) if message.type in ('error','warning') else None)
            page.goto('http://review.invalid/')
            assert page.title()=='真实协助本人补正与普通交件'
            helper_card=page.locator('#team-task-'+helper['task_id'])
            expect(helper_card).to_contain_text(helper['opinion'])
            repair=helper_card.get_by_role('region',name='进度修订记录',exact=True)
            expect(repair).to_contain_text('已应用修订进度')
            expect(repair).to_contain_text(helper['progress_repairs'][0]['summary'])
            expect(helper_card.locator('a[href="#owner-work-'+lead['owner_work_id']+'"]')).to_have_count(1)
            lead_card=page.locator('#owner-work-'+lead['owner_work_id'])
            expect(lead_card).to_contain_text(lead['steps'][0]['value']['question'])
            expect(lead_card).to_contain_text(lead['steps'][0]['value']['decision_use'])
            expect(lead_card).to_contain_text(lead['steps'][1]['value']['summary'])
            expect(lead_card).to_contain_text('已接回协助消息：2 条')
            expect(lead_card).to_contain_text(record['initial_answer'])
            expect(lead_card).to_contain_text(record['minimum_delivery'])
            expect(lead_card).to_contain_text('业务决定已实际应用')
            expect(page.locator('#team-task-'+primary['task_id'])).to_contain_text(primary['opinion'])
            expect(page.locator('#owner-work-'+summary['owner_work_id'])).to_contain_text('负责人汇总：审阅 1 项成果')
            expect(page.get_by_role('region',name='负责人汇总建议',exact=True)).to_contain_text(record['summary']['reason'])
            expect(page.get_by_role('region',name='协助待负责人处置',exact=True)).to_have_count(0)
            expect(page.get_by_role('button',name=re.compile('批准|启动|结项|开始计算'))).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            expect(page.locator('vite-error-overlay')).to_have_count(0)
            page.screenshot(path=str(artifacts/'owner-helper-repair-desktop.png'),full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),page.evaluate(
                '({width:window.innerWidth,scrollWidth:document.documentElement.scrollWidth})')
            page.screenshot(path=str(artifacts/'owner-helper-repair-mobile.png'),full_page=True)
            page.get_by_role('button',name='刷新团队审阅',exact=True).click()
            expect(helper_card).to_contain_text(helper['opinion'])
            page.wait_for_timeout(650)
            assert len(reads)==2 and writes==[] and errors==[] and consoles==[]
            browser.close()
    (artifacts/'strong-browser-report.json').write_text(json.dumps(dict(reads=len(reads),writes=writes,
        page_errors=errors,console_errors=consoles,viewport_mobile=390,source_sha256=manifest['sha256'],
        backend_source_session=22795,actual_paid_receipts=9,model_calls=0,research_compute=0,
        browser='Playwright: Browser plugin not available'),ensure_ascii=False,indent=2),encoding='utf8')
