"""Actual service public DTO; component-only GET replay grants no research authority."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect,sync_playwright
from test_team_review_browser import BUILD,FRONTEND


def test_actual_stalled_owner_replacement_preserves_source_application_and_successor_links(monkeypatch):
    directory=Path(__file__).parent/'fixtures'
    payload=(directory/'stalled_owner_current_public.json').read_bytes()
    manifest=json.loads((directory/'stalled_owner_current_public.manifest.json').read_text(encoding='utf8'))
    assert hashlib.sha256(payload).hexdigest()==manifest['sha256'] and len(payload)==manifest['bytes']
    assert manifest['removed_fields']==manifest['modified_fields']==[]
    record=json.loads(payload)
    review,=record['stalled_reviews']
    assert review['origin']['kind']=='owner_work' and review['decision']['action']=='replace_task'
    lead=next(item for item in record['owner_works'] if item['owner_work_id']==review['origin']['owner_work_id'])
    assert lead['stage_origin']['stage']=='stalled_review' and lead['state']=='completed'
    progress,ask,decision=lead['steps']
    assert [step['output_kind'] for step in lead['steps']]==['task_progress','ask_role','business_decision']
    assert decision['value']==review['decision']
    old=next(item for item in record['tasks'] if item['replaced_by']==review['successor_task_id'])
    successor=next(item for item in record['tasks'] if item['task_id']==review['successor_task_id'])
    method=next(item for item in record['tasks'] if item['role']=='method')
    helper=next(item for item in record['tasks'] if item['parent_origin'] and item['parent_origin']['kind']=='owner_stage')
    assert old['status']=='stopped' and successor['status']==method['status']=='returned'
    assert successor['predecessor_task_id']==old['task_id'] and method['depends_on']==[successor['task_id']]
    assert successor['creator_application']==review['application']['binding']
    assert review['decision']['new_task']['refs']==['dataset']
    entry="""import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="""+json.dumps(record['project_id'])+""" revision={0}/>);"""
    bundle=subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    css=(FRONTEND/'src/styles.css').read_text(encoding='utf8')+(FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts=FRONTEND.parents[1]/'_tmp'/'sop-stalled-owner-ui'
    artifacts.mkdir(parents=True,exist_ok=True)
    reads,writes,errors,consoles=[],[],[],[]

    def route(request):
        url,method=request.request.url,request.request.method
        if method!='GET':
            writes.append((method,url))
            return request.abort()
        if url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript',body=bundle)
        if url.endswith('/qa.css'):
            return request.fulfill(content_type='text/css',body=css)
        if url.endswith('/team-review/jobs'):
            return request.fulfill(json=[])
        if url.endswith('/team-review'):
            reads.append(record['summary_receipt'])
            return request.fulfill(content_type='application/json',body=payload)
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><title>实际专员停滞持续裁决</title>'
            '<link rel="stylesheet" href="/qa.css"><main class="rl-page"></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=artifacts,prefix='chromium-') as temporary:
        for key in ('TEMP','TMP','TMPDIR'):
            monkeypatch.setenv(key,temporary)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch()
            page=browser.new_page(viewport=dict(width=1280,height=960),service_workers='block')
            page.context.route('**/*',route)
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('console',lambda message:consoles.append(message.text) if message.type in ('error','warning') else None)
            page.goto('http://review.invalid/')
            panel=page.get_by_role('region',name='负责人停滞处置',exact=True)
            expect(panel).to_contain_text('负责人已安排后继任务')
            expect(panel).to_contain_text(review['decision']['reason'])
            expect(panel).to_contain_text(review['decision']['new_task']['approach'])
            expect(panel).to_contain_text(review['decision']['new_task']['decision_use'])
            expect(panel).to_contain_text('原任务保留，新任务按负责人明确方案接续')
            expect(panel.get_by_text('负责人已停止受影响分支',exact=True)).to_have_count(0)
            expect(panel.locator('a[href="#owner-work-'+lead['owner_work_id']+'"]')).to_have_count(1)
            owner_card=page.locator('#owner-work-'+lead['owner_work_id'])
            expect(owner_card).to_contain_text(progress['value']['summary'])
            expect(owner_card).to_contain_text(progress['value']['approach'])
            expect(owner_card).to_contain_text(ask['value']['question'])
            expect(owner_card).to_contain_text(ask['value']['decision_use'])
            expect(owner_card).to_contain_text('已接回协助消息：1 条')
            expect(page.locator('#team-task-'+helper['task_id']).locator('a[href="#owner-work-'+lead['owner_work_id']+'"]')).to_have_count(1)
            for task in (old,successor,method):
                expect(panel.locator('a[href="#team-task-'+task['task_id']+'"]')).not_to_have_count(0)
            old_card=page.locator('#team-task-'+old['task_id'])
            successor_card=page.locator('#team-task-'+successor['task_id'])
            expect(old_card.locator('a[href="#team-task-'+successor['task_id']+'"]')).to_have_count(1)
            expect(successor_card.locator('a[href="#team-task-'+old['task_id']+'"]')).to_have_count(1)
            expect(old_card).to_contain_text('历史修订记录 · 已由负责人处置')
            expect(page.locator('#team-task-'+method['task_id'])).to_contain_text(successor['goal'])
            summary_panel=page.get_by_role('region',name='负责人汇总建议',exact=True)
            expect(summary_panel).to_contain_text(record['summary']['reason'])
            expect(summary_panel).to_contain_text('等待材料')
            expect(page.get_by_role('button',name=re.compile('批准|启动|结项|开始计算'))).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            page.screenshot(path=str(artifacts/'stalled-owner-desktop.png'),full_page=True)
            details=panel.locator('details')
            expect(details.locator('summary')).to_have_text('裁决来源')
            details.locator('summary').click()
            for binding in (review['source']['request_binding'],review['source']['terminal_result_binding'],
                            review['origin']['source_binding'],review['origin']['owner_result_binding']):
                expect(details).to_contain_text(binding)
            page.screenshot(path=str(artifacts/'stalled-owner-source-details.png'),full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            page.screenshot(path=str(artifacts/'stalled-owner-mobile.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),page.evaluate(
                '({width:window.innerWidth,scrollWidth:document.documentElement.scrollWidth})')
            expect(details).to_contain_text(review['application']['binding'])
            page.get_by_role('button',name='刷新团队审阅',exact=True).click()
            expect(panel).to_contain_text(review['decision']['reason'])
            page.wait_for_timeout(700)
            assert len(reads)==2 and writes==[] and errors==[] and consoles==[]
            browser.close()
