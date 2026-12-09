"""Render the preserved actual public GET; fixed HTTP is component evidence only."""
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from test_team_review_browser import BUILD, FRONTEND


def test_actual_peer_owner_initial_and_targeted_records_keep_their_sources_and_links(monkeypatch):
    directory=Path(__file__).parent/'fixtures'
    payload=(directory/'peer_owner_current_public.json').read_bytes()
    manifest=json.loads((directory/'peer_owner_current_public.manifest.json').read_text(encoding='utf8'))
    assert hashlib.sha256(payload).hexdigest()==manifest['sha256']==manifest['preservation']['source_public_sha256']
    assert manifest['preservation']['removed_fields']==manifest['preservation']['modified_fields']==[]
    record=json.loads(payload)
    initial,targeted=record['peer_update_reviews']
    assert initial['phase']=='initial' and targeted['phase']=='targeted'
    assert initial['source']==targeted['source'] and initial['origin']['kind']==targeted['origin']['kind']=='owner_work'
    assert initial['origin']['owner_work_id']!=targeted['origin']['owner_work_id']
    assert record['summary_receipt']==manifest['provenance']['summary_receipt']
    owners={item['owner_work_id']:item for item in record['owner_works']}
    author=next(item for item in record['tasks'] if item['task_id']==initial['source']['task_id'])
    original_owner=owners[initial['origin']['owner_work_id']]
    followup_owner=owners[targeted['origin']['owner_work_id']]
    helper=next(item for item in record['tasks'] if item['parent_origin'] and item['parent_origin']['kind']=='owner_stage'
        and item['parent_origin']['owner_work_id']==original_owner['owner_work_id'])
    progress,ask,decision=original_owner['steps']
    assert [item['output_kind'] for item in original_owner['steps']]==['task_progress','ask_role','business_decision']
    assert followup_owner['steps'][0]['value']['action']=='accept_revision'
    entry="""import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="""+json.dumps(record['project_id'])+""" revision={0}/>);"""
    bundle=subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),
        stdout=subprocess.PIPE,check=True).stdout
    css=(FRONTEND/'src/styles.css').read_text(encoding='utf8')+(FRONTEND/'src/pages/researchLab.css').read_text(encoding='utf8')
    artifacts=FRONTEND.parents[1]/'_tmp'/'sop-peer-owner-ui'
    artifacts.mkdir(parents=True,exist_ok=True)
    writes,errors,consoles,reads=[],[],[],[]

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
        return request.fulfill(content_type='text/html',body='<meta charset="utf-8"><title>实际增量复核回件</title>'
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
            panel=page.get_by_role('region',name='阶段后协助更新复核',exact=True)
            expect(panel.locator('article')).to_have_count(2)
            expect(panel).to_contain_text('负责人已要求原角色局部复核')
            expect(panel).to_contain_text('修订已通过负责人审核')
            expect(panel).to_contain_text(initial['source']['old_work_id'][:8])
            expect(panel).to_contain_text(targeted['new_work_id'][:8])
            expect(panel).to_contain_text(decision['value']['reason'])
            expect(panel).to_contain_text(decision['value']['focus'])
            expect(panel).to_contain_text(decision['value']['decision_use'])
            expect(panel.get_by_role('region',name='原局部复核要求')).to_have_count(1)
            for item in (initial,targeted):
                link=panel.locator('a[href="#owner-work-'+item['origin']['owner_work_id']+'"]')
                expect(link).to_have_count(1)
                expect(page.locator('#owner-work-'+item['origin']['owner_work_id'])).to_be_attached()
            expect(panel.locator('a[href="#team-task-'+author['task_id']+'"]')).to_have_count(2)
            owner_card=page.locator('#owner-work-'+original_owner['owner_work_id'])
            expect(owner_card).to_contain_text(progress['value']['summary'])
            expect(owner_card).to_contain_text(progress['value']['approach'])
            expect(owner_card).to_contain_text(ask['value']['question'])
            expect(owner_card).to_contain_text(ask['value']['decision_use'])
            expect(owner_card).to_contain_text('已接回协助消息：1 条')
            expect(owner_card.get_by_role('region')).to_have_count(3)
            helper_card=page.locator('#team-task-'+helper['task_id'])
            expect(helper_card.locator('a[href="#owner-work-'+original_owner['owner_work_id']+'"]')).to_have_count(1)
            expect(page.locator('#owner-work-'+followup_owner['owner_work_id'])).to_contain_text(targeted['decision']['reason'])
            result=page.get_by_role('region',name='负责人汇总建议',exact=True)
            expect(result).to_contain_text(record['summary']['reason'])
            expect(result).to_contain_text('等待材料')
            for item in record['summary']['items']:
                expect(result).to_contain_text(item['reason'])
            expect(panel.get_by_role('button')).to_have_count(0)
            expect(page.get_by_role('alert')).to_have_count(0)
            page.screenshot(path=str(artifacts/'peer-owner-desktop.png'),full_page=True)
            page.set_viewport_size(dict(width=390,height=844))
            expect(panel).to_contain_text(decision['value']['focus'])
            page.screenshot(path=str(artifacts/'peer-owner-mobile.png'),full_page=True)
            # Inspect source identities in explicit details, without placing
            # hashes throughout the normal research-reading flow.
            for index,item in enumerate((initial,targeted)):
                card=panel.locator('article').nth(index)
                details=card.locator('details')
                expect(details.locator('summary')).to_have_text('复核来源')
                details.locator('summary').click()
                expect(details).to_contain_text(item['origin']['source_binding'])
                expect(details).to_contain_text(item['origin']['owner_result_binding'])
            page.screenshot(path=str(artifacts/'peer-owner-source-details.png'),full_page=True)
            page.get_by_role('button',name='刷新团队审阅',exact=True).click()
            expect(panel).to_contain_text(targeted['decision']['reason'])
            page.wait_for_timeout(700)
            assert len(reads)==2 and writes==[] and errors==[] and consoles==[]
            browser.close()
