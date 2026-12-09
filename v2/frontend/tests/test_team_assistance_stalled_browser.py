"""Fixed GET view of a helper disposition; not a connected autonomous study."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


def test_helper_stop_is_an_owner_disposition_not_a_peer_answer(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    parent, helper = '1' * 64, '2' * 64
    reason = '协助本人修订仍未纠正引用，停止该协助，父任务保留资料缺口。'
    tasks = [dict(task_id=parent, role='data', kind='primary', goal='核目录依据与限制',
        completion_criteria='保留可核依据及未决项', assignment='核查目录', depends_on=[], status='returned',
        opinion='仅核获准目录，实际覆盖仍未知。', peer_messages=[
            dict(request_id='3' * 64, message_id='4' * 64, kind='peer_failure', text='原协助引用未通过核验。'),
            dict(request_id='3' * 64, message_id='5' * 64, kind='peer_disposition', text=reason)]),
        dict(task_id=helper, role='observer', kind='assistance', parent_task_id=parent,
            goal='核查目录能否证明实际覆盖', completion_criteria='按获准引用回信', assignment='协助核查',
            depends_on=[], status='stopped', reason=reason, repair=dict(status='no_progress', attempts=1,
                claim_binding='6' * 64, reason='本人补正仍未纠正引用。', reopen_when=None))]
    state = dict(project_id='A', review_version='a' * 64, state='summarized', can_start=False,
        tasks=tasks, coordinations=[], summary=None, stalled_reviews=[dict(task_kind='assistance', action_kind=None,
            source=dict(stage='assistance', request_binding='7' * 64,
                terminal_result_binding='8' * 64, terminal_status='no_progress'),
            claim_binding='9' * 64, status='accepted', reason=reason,
            decision=dict(action='stop_affected', reason=reason, affected_task_ids=[helper]),
            affected_task_ids=[helper], candidate_task_ids=[helper], successor_task_id=None, repair=None)])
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
        return request.fulfill(content_type='text/html', body='<title>Helper disposition QA</title>'
            '<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-p4-assistance-stalled-ui'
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
            expect(panel).to_be_visible()
            expect(panel).to_contain_text('负责人已停止这项协助')
            expect(panel).not_to_contain_text('受影响分支已停止')
            messages = page.get_by_role('region', name='协助来回记录', exact=True)
            expect(messages).to_contain_text('协助回件未通过核验')
            expect(messages).to_contain_text('收到负责人协助处置')
            expect(messages).not_to_contain_text('收到协助回信')
            expect(messages).to_contain_text(reason)
            expect(page.get_by_role('region', name='专员回件修订', exact=True)).to_contain_text('历史修订记录')
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('父任务由原角色自行接回')
            expect(page.get_by_role('alert')).to_have_count(0)
            assert writes == [] and errors == []
            browser.close()
