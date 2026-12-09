"""Actual paused/resolved service DTOs rendered through the real read-only Review."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_team_review_browser import BUILD, FRONTEND


def test_actual_same_owner_pause_and_reopening_preserve_attempts_and_do_not_authorize_execution(monkeypatch):
    directory=Path(__file__).parent/'fixtures'
    manifest=json.loads((directory/'owner_stall_public.manifest.json').read_text(encoding='utf8'))
    states={}
    payloads={}
    for phase in ('paused','current'):
        name='owner_stall_'+phase+'_public.json'
        payload=(directory/name).read_bytes()
        fact=manifest['files'][name]
        assert hashlib.sha256(payload).hexdigest()==fact['sha256'] and len(payload)==fact['bytes']
        assert fact['removed_fields']==fact['modified_fields']==[]
        states[phase],payloads[phase]=json.loads(payload),payload
    paused,current=states['paused'],states['current']
    original,=paused['owner_works']
    final=next(item for item in current['owner_works'] if item['owner_work_id']==original['owner_work_id'])
    assert original['state']=='paused' and final['state']=='completed'
    assert original['stall']['case_id']==final['stall']['case_id']
    assert original['stall']['source']==final['stall']['source']
    assert original['stall']['state']=='paused' and final['stall']['state']=='resolved'
    assert original['steps']==final['steps'][:6]
    assert paused['phase']=='preparing' and paused['summary'] is None
    assert not any(item['kind']=='primary' for item in paused['tasks'])
    pause=original['steps'][-1]['value']
    assert original['steps'][-1]['output_kind']=='stall_disposition' and pause['action']=='pause'
    entry="""import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="""+json.dumps(paused['project_id'])+""" revision={0}/>);"""
    bundle=subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),stdout=subprocess.PIPE,check=True).stdout
    css=(FRONTEND/'src/styles.css').read_text(encoding='utf8')+(FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts=FRONTEND.parents[1]/'_tmp'/'sop-owner-stall-ui'
    artifacts.mkdir(parents=True,exist_ok=True)
    active=['paused']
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
            reads.append(active[0])
            return request.fulfill(content_type='application/json',body=payloads[active[0]])
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><title>实际负责人停滞处置</title>'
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
            card=page.locator('#owner-work-'+original['owner_work_id'])
            preview=card.get_by_role('region',name='负责人停滞处置预览',exact=True)
            expect(card).to_contain_text('保留原任务，等待重开依据')
            expect(card).to_contain_text(original['steps'][3]['value']['approach'])
            expect(preview).to_contain_text(pause['reason'])
            for fact in pause['known']:
                expect(preview).to_contain_text(fact['text'])
            for gap in pause['gaps']:
                expect(preview).to_contain_text(gap)
            expect(preview).to_contain_text(pause['reopen_when'])
            expect(preview).to_contain_text('退出建议须由用户决定结项')
            for step_binding in pause['attempted_steps']:
                expect(preview.locator('a[href="#owner-step-'+step_binding+'"]')).to_have_count(1)
                expect(page.locator('#owner-step-'+step_binding)).to_be_attached()
            expect(page.get_by_role('region',name='负责人汇总建议',exact=True)).to_have_count(0)
            expect(page.get_by_role('button',name=re.compile('批准|启动|结项|开始计算'))).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            page.screenshot(path=str(artifacts/'owner-stall-paused-desktop.png'),full_page=True)
            details=card.locator('details')
            expect(details.locator('summary')).to_have_text('停滞处置来源')
            details.locator('summary').click()
            expect(details).to_contain_text('同一负责人、同一任务；事项已暂停')
            expect(details).to_contain_text('尚未形成，保留原问题待负责人对齐')
            expect(details).to_contain_text(original['stall']['source']['result_binding'])
            expect(details.locator('a[href="#owner-step-'+original['stall']['source']['step_binding']+'"]')).to_have_count(1)
            page.screenshot(path=str(artifacts/'owner-stall-source-details.png'),full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            page.screenshot(path=str(artifacts/'owner-stall-paused-mobile.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),page.evaluate(
                '({phase:"paused",width:window.innerWidth,scrollWidth:document.documentElement.scrollWidth})')

            # Only replace the fixed GET response with the second preserved
            # actual service response. No synthetic action/ack is generated.
            active[0]='current'
            page.get_by_role('button',name='刷新团队审阅',exact=True).click()
            expect(card).to_contain_text('阶段决定已应用')
            expect(details).to_contain_text('同一负责人、同一任务；事项已由阶段决定接回')
            expect(details).to_contain_text(original['stall']['source']['result_binding'])
            expect(preview).to_contain_text(pause['reason'])
            expect(card).to_contain_text('已接回协助消息：1 条')
            final_decision=final['steps'][-1]['value']
            expect(card).to_contain_text(final_decision['initial_answer'])
            expect(card).to_contain_text(final_decision['minimum_delivery'])
            summary_panel=page.get_by_role('region',name='负责人汇总建议',exact=True)
            expect(summary_panel).to_contain_text(current['summary']['reason'])
            expect(summary_panel).to_contain_text('等待材料')
            expect(page.get_by_role('button',name=re.compile('批准|启动|结项|开始计算'))).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            page.screenshot(path=str(artifacts/'owner-stall-resolved-mobile.png'),full_page=True)
            assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),page.evaluate(
                '({phase:"resolved",width:window.innerWidth,scrollWidth:document.documentElement.scrollWidth})')
            page.set_viewport_size(dict(width=1280,height=960))
            page.screenshot(path=str(artifacts/'owner-stall-resolved-desktop.png'),full_page=True)
            page.wait_for_timeout(700)
            assert reads==['paused','current'] and writes==[] and errors==[] and consoles==[]
            browser.close()
