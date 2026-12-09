"""Read verified owner requests while scheduling is pending; mutations stay gated."""
import subprocess
from tempfile import TemporaryDirectory

import pytest
from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND

VERSION = 'a' * 64
SUMMARY = 'b' * 64
REQUEST = 'c' * 64
ENTRY = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
function App(){const [project,setProject]=React.useState('A');window.chooseProject=setProject;
return <Review project={project} revision={0}/>;}
createRoot(document.querySelector('main')).render(<App/>);"""


@pytest.fixture(scope='module')
def bundle():
    return subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                          input=ENTRY.encode(), stdout=subprocess.PIPE, check=True).stdout


def record():
    return dict(project_id='A', review_version=VERSION, phase='primary_assigned',
                primary_publication_binding='d' * 64, state='summarized', can_start=False,
                tasks=[], coordinations=[], local_handoffs=[], initial_answer='Coverage needs confirmation.', minimum_delivery='State knowns and gaps.',
                summary_receipt=SUMMARY, summary=dict(items=[], next_step='ask_user', reason='Need safe material scope.'),
                owner_user_requests=[dict(request_id=REQUEST, owner_work_id='owner', owner_step_binding='step',
                    kind='material', question='请说明可用材料的对象与日期范围。', reason='尚未确认材料覆盖。',
                    impact='决定后续资料核查范围。', refs=['dataset'], scope='只提供安全文字说明。',
                    state='pending', answer=None, answer_receipt=None)])


def scheduling():
    return dict(project_id='A', review_version=VERSION, project=dict(state='open', description='Research remains open.'),
                tasks=[], owner_works=[], jobs=[], research_round=None, diagnostics=[], transport=[], attention=[],
                permission_checkpoints=[], authorization=dict(state='authorized', team_authorization_present=True,
                                                               description='Current model authority only.'))


@pytest.mark.parametrize('outcome', ['ready', 'failed', 'conflicting_version'])
def test_owner_request_is_readable_before_scheduling_but_cannot_mutate(bundle, monkeypatch, outcome):
    review, schedule = record(), scheduling()
    held, writes, reads, errors = [], [], [], []
    holding = True

    def route(r):
        nonlocal holding
        url = r.request.url
        if r.request.method != 'GET':
            writes.append((url, r.request.post_data_json))
            assert url.endswith('/user-requests/' + REQUEST + '/answer')
            payload = r.request.post_data_json
            review['owner_user_requests'][0].update(state='answered', answer=payload['answer'], answer_receipt='e' * 64)
            return r.fulfill(json=dict(binding='e' * 64, authorized_to_execute=False))
        if url.endswith('/qa.js'):
            return r.fulfill(content_type='application/javascript', body=bundle)
        if url.endswith('/scheduling-status'):
            reads.append('scheduling')
            if holding:
                held.append(r)
                return
            return r.fulfill(json=schedule)
        if url.endswith('/team-review'):
            reads.append('review')
            return r.fulfill(json=review)
        return r.fulfill(content_type='text/html', body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1] / '_tmp', prefix='owner-early-read-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://review.invalid/')
            panel = page.get_by_role('region', name='负责人待答问题与答复', exact=True)
            expect(panel).to_contain_text(review['owner_user_requests'][0]['question'])
            expect(panel).to_contain_text('调度与当前状态尚未核对')
            expect(panel.get_by_role('textbox')).to_be_disabled()
            expect(panel.get_by_role('checkbox')).to_be_disabled()
            submit = panel.get_by_role('button', name='提交答复供负责人判断')
            expect(submit).to_be_disabled()
            assert reads == ['review', 'scheduling'] and len(held) == 1
            assert writes == []
            # No plan/start/closing action can appear from this early read.
            assert page.get_by_role('button', name='预览子课题计划').count() == 0
            if outcome == 'ready':
                holding = False
                held.pop().fulfill(json=schedule)
                expect(panel.get_by_role('textbox')).to_be_enabled()
                panel.get_by_role('textbox').fill('仅有经过审核的合成材料说明。')
                panel.get_by_role('checkbox').check()
                expect(submit).to_be_enabled()
                submit.click()
                expect(panel).to_contain_text('已保存的答复：仅有经过审核的合成材料说明。')
                assert len(writes) == 1
                assert writes[0][1] == dict(expected_version=VERSION, expected_summary=SUMMARY,
                    answer='仅有经过审核的合成材料说明。', confirm_official_model=True)
            else:
                if outcome == 'failed':
                    held.pop().fulfill(status=503, json=dict(detail='Fixed scheduling read failure.'))
                    expect(page.get_by_role('alert')).to_contain_text('读取失败（503）')
                else:
                    held.pop().fulfill(json=dict(schedule, review_version='f' * 64))
                    expect(page.get_by_role('alert')).to_contain_text('调度说明与当前课题版本不匹配')
                expect(panel).to_contain_text(review['owner_user_requests'][0]['question'])
                expect(submit).to_be_disabled()
                expect(panel.get_by_role('textbox')).to_be_disabled()
                submit.evaluate('(button)=>button.click()')
                assert writes == []
            assert not errors
            browser.close()


def test_unverified_or_other_project_requests_never_become_an_early_preview(bundle, monkeypatch):
    review = record()
    review['owner_user_requests'][0]['question'] = ''
    writes, scheduling_reads = [], []

    def route(r):
        if r.request.method != 'GET':
            writes.append(r.request.url)
            return r.abort()
        if r.request.url.endswith('/qa.js'):
            return r.fulfill(content_type='application/javascript', body=bundle)
        if r.request.url.endswith('/scheduling-status'):
            scheduling_reads.append(r.request.url)
            return r.fulfill(json=scheduling())
        if r.request.url.endswith('/team-review'):
            return r.fulfill(json=review)
        return r.fulfill(content_type='text/html', body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1] / '_tmp', prefix='owner-invalid-read-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.goto('http://review.invalid/')
            expect(page.get_by_role('alert')).to_contain_text('负责人用户请求或持久答复记录无效')
            expect(page.get_by_role('region', name='负责人待答问题与答复', exact=True)).to_have_count(0)
            assert not writes and not scheduling_reads
            review.update(record())
            review['project_id'] = 'B'
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(page.get_by_role('alert')).to_contain_text('审阅记录与当前课题不匹配')
            expect(page.get_by_role('region', name='负责人待答问题与答复', exact=True)).to_have_count(0)
            assert not writes and not scheduling_reads
            browser.close()


def test_refresh_and_project_switch_cannot_reuse_a_previous_submission_gate(bundle, monkeypatch):
    review, schedule = record(), scheduling()
    held, writes = [], []
    hold_schedule = False

    def route(r):
        url = r.request.url
        if r.request.method != 'GET':
            writes.append(url)
            return r.abort()
        if url.endswith('/qa.js'):
            return r.fulfill(content_type='application/javascript', body=bundle)
        if url.endswith('/scheduling-status'):
            if hold_schedule:
                held.append(r)
                return
            return r.fulfill(json=schedule)
        if url.endswith('/team-review'):
            return r.fulfill(json=review)
        return r.fulfill(content_type='text/html', body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1] / '_tmp', prefix='owner-refresh-read-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.goto('http://review.invalid/')
            panel = page.get_by_role('region', name='负责人待答问题与答复', exact=True)
            answer = panel.get_by_role('textbox')
            expect(answer).to_be_enabled()
            answer.fill('尚未提交的安全说明。')
            panel.get_by_role('checkbox').check()
            submit = panel.get_by_role('button', name='提交答复供负责人判断')
            expect(submit).to_be_enabled()
            hold_schedule = True
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(answer).to_be_disabled()
            expect(answer).to_have_value('尚未提交的安全说明。')
            expect(submit).to_be_disabled()
            page.wait_for_function('document.querySelector("section[aria-label=团队审阅]").getAttribute("aria-busy") === "true"')
            assert len(held) == 1 and not writes
            held.pop().fulfill(status=503, json=dict(detail='Fixed read failure.'))
            expect(page.get_by_role('alert')).to_contain_text('503')
            expect(submit).to_be_disabled()
            expect(answer).to_have_value('尚未提交的安全说明。')
            # A new project must validate its own read and scheduling result.
            review['project_id'] = 'B'
            review['owner_user_requests'][0]['question'] = 'B 项目的独立材料问题。'
            schedule['project_id'] = 'B'
            page.evaluate("window.chooseProject('B')")
            expect(panel).to_contain_text('B 项目的独立材料问题。')
            expect(panel).not_to_contain_text('请说明可用材料的对象与日期范围。')
            expect(answer).to_have_value('')
            expect(submit).to_be_disabled()
            assert not writes
            hold_schedule = False
            # Pump the pending scheduling route before releasing it.
            page.wait_for_timeout(50)
            assert len(held) == 1
            held.pop().fulfill(json=schedule)
            expect(answer).to_be_enabled()
            expect(submit).to_be_disabled()
            assert not writes
            browser.close()
