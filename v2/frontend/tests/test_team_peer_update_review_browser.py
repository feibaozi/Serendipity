"""Fixed GET component evidence; no autonomous research or service-loop claim."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


def test_peer_update_distinguishes_requested_revision_from_targeted_acceptance(monkeypatch):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
        input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    tid, old, new = '1' * 64, '2' * 64, '3' * 64
    source = dict(task_id=tid, old_work_id=old, request_binding='4' * 64,
        updates=[dict(request_id='5' * 64, message_id='6' * 64)])
    record = dict(source=source, phase='initial', claim_binding='7' * 64, status='accepted',
        new_work_id=None, current=True, repair_binding=None, repair=None, reopen=None, continued_by=None, revision_decision=None,
        decision=dict(action='request_revision', reason='新回信需原作者核对。',
            focus='区分目录口径与实际覆盖。', decision_use='决定还需哪些证据。', refs=['dataset']),
        application=dict(kind='peer_revision_requested', binding='8' * 64))
    state = dict(project_id='A', review_version='a' * 64, state='awaiting_peer_update_review', can_start=False,
        tasks=[dict(task_id=tid, role='data', kind='primary', goal='核查覆盖依据', completion_criteria='保留来源和未知。',
            assignment='核目录', depends_on=[], status='returned', needs_peer_review=True)],
        coordinations=[], peer_update_reviews=[record], summary=None)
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
        return request.fulfill(content_type='text/html', body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-peer-update-ui'
    artifact.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=artifact, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://review.invalid/')
            panel = page.get_by_role('region', name='阶段后协助更新复核', exact=True)
            expect(panel).to_be_visible()
            expect(panel).to_contain_text('等待原角色局部复核')
            expect(panel).to_contain_text(record['decision']['focus'])
            expect(panel).not_to_contain_text('修订已通过负责人审核')
            expect(panel).to_contain_text(old[:8])
            prior = dict(record, current=False)
            record.update(phase='targeted', new_work_id=new, claim_binding='9' * 64, revision_decision=prior['decision'],
                decision=dict(action='accept_revision', reason='新成果已区分口径与覆盖未知。'),
                application=dict(kind='peer_revision_accepted', binding='b' * 64))
            state['peer_update_reviews'] = [prior, record]
            state['tasks'][0]['needs_peer_review'] = False
            state['state'] = 'awaiting_summary'
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('修订已通过负责人审核')
            expect(panel).to_contain_text('负责人已要求原角色局部复核')
            expect(panel).not_to_contain_text('等待原角色局部复核')
            expect(panel.get_by_role('region', name='原局部复核要求')).to_contain_text(prior['decision']['focus'])
            expect(panel.get_by_role('region', name='原局部复核要求')).to_contain_text(prior['decision']['decision_use'])
            expect(panel).to_contain_text(new[:8])
            record.update(status='hold', decision=dict(action='hold', reason='尚缺覆盖依据。', reopen_when='取得可核覆盖资料后。'), application=None)
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('增量复核暂留')
            expect(panel).to_contain_text(record['decision']['reopen_when'])
            expect(panel).not_to_contain_text('修订已通过负责人审核')
            record.update(status='rejected', decision=None,
                repair=dict(status='no_progress', attempts=2, claim_binding='c' * 64,
                    reason='负责人引用修订仍未覆盖完整输入。', reopen_when='核清获准共享范围后。'))
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('增量复核回件未通过核验')
            expect(panel).to_contain_text(record['repair']['reason'])
            expect(panel).to_contain_text(record['repair']['reopen_when'])
            record.update(status='accepted', phase='initial', new_work_id=None, revision_decision=None,
                decision=dict(action='maintain', reason='本人补正后明确维持旧成果。'),
                repair_binding='d' * 64)
            record['repair'].update(status='accepted', reason=None, reopen_when=None)
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人已修订增量复核决定')
            expect(panel).to_contain_text('负责人已审阅并维持原成果')
            prior.update(status='hold', decision=dict(action='hold', reason='原证据不足。', reopen_when='取得新消息后。'),
                continued_by=record['claim_binding'])
            record['reopen'] = {'from': dict(source=source, claim_binding=prior['claim_binding'],
                hold_result_binding='e' * 64, repair_binding=None),
                'facts': dict(updates=[dict(request_id='f' * 64, message_id='a' * 64)], binding='b' * 64)}
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('保留原暂留，已有新事实续审')
            expect(panel).to_contain_text('本次续审依据：1 条实际新增协助消息')
            assert writes == [] and errors == []
            browser.close()
