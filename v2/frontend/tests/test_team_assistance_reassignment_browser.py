"""Read-only fixed GET view of a newly assigned helper, not its actual service chain."""
import subprocess
import pytest
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


@pytest.mark.parametrize('stage', ['assistance', 'task_action'])
def test_helper_reassignment_keeps_original_request_and_is_not_an_answer(monkeypatch, stage):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    parent, old, new = '1' * 64, '2' * 64, '3' * 64
    reason = '保留原求助问题，改请复核职责核材料边界。'
    spec = dict(role='challenge', goal='核目录声明与实际覆盖的区别', completion_criteria='给有出处的边界意见',
        refs=['dataset'], depends_on=[], approach='逐条区分声明与已核观测。', decision_use='决定哪些缺口仍需保留。')
    tasks = [dict(task_id=parent, role='data', kind='primary', goal='核资料覆盖依据', completion_criteria='保留可核依据和缺口',
        assignment='核查目录', depends_on=[], status='waiting_input', peer_messages=[
            dict(request_id='4' * 64, message_id='5' * 64, kind='peer_failure', text='原协助引用未通过核验。'),
            dict(request_id='4' * 64, message_id='6' * 64, kind='peer_reassignment', text=reason)]),
        dict(task_id=old, role='observer', kind='assistance', parent_task_id=parent, goal='核目录声明与实际覆盖的区别',
            completion_criteria='给出依据', assignment='原协助', depends_on=[], status='stopped', replaced_by=new),
        dict(task_id=new, role='challenge', kind='assistance', parent_task_id=parent, goal=spec['goal'],
            completion_criteria=spec['completion_criteria'], assignment='同请求新承办', depends_on=[], status='ready',
            predecessor_task_id=old, creator_application='7' * 64, approach=spec['approach'], decision_use=spec['decision_use'])]
    state = dict(project_id='A', review_version='a' * 64, state='dispatching', can_start=False, tasks=tasks,
        coordinations=[], summary=None, stalled_reviews=[dict(task_kind='assistance', action_kind='task_progress' if stage=='task_action' else None, source=dict(stage=stage, request_binding='8' * 64,
            terminal_result_binding='9' * 64, terminal_status='no_progress'), claim_binding='b' * 64,
            status='accepted', reason=reason, decision=dict(action='replace_task', reason=reason, new_task=spec, redirects=[]),
            affected_task_ids=[old], candidate_task_ids=[old], successor_task_id=new, repair=None)])
    writes, errors = [], []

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
        return request.fulfill(content_type='text/html', body='<title>Helper reassignment QA</title>'
            '<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-p4-assistance-reassignment-ui'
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
            panel = page.get_by_role('region', name='负责人停滞处置', exact=True)
            expect(panel).to_contain_text('负责人已改派这项协助')
            expect(panel).to_contain_text('原求助请求保留')
            expect(panel).not_to_contain_text('受影响分支已停止')
            messages = page.get_by_role('region', name='协助来回记录', exact=True)
            expect(messages).to_contain_text('收到负责人协助改派')
            expect(messages).not_to_contain_text('收到协助回信')
            old_card, new_card = page.locator('#team-task-' + old), page.locator('#team-task-' + new)
            expect(old_card.get_by_role('link').filter(has_text=new[:8])).to_have_attribute('href', '#team-task-' + new)
            expect(new_card.get_by_role('link').filter(has_text=old[:8])).to_have_attribute('href', '#team-task-' + old)
            expect(new_card).to_contain_text(spec['approach'])
            expect(new_card).to_contain_text(spec['decision_use'])
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人已改派这项协助')
            expect(page.get_by_role('alert')).to_have_count(0)
            assert writes == [] and errors == []
            browser.close()
