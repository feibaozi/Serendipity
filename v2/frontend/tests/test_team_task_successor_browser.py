"""Fixed GET component evidence for accepted successors, not a service or autonomous study run."""
import subprocess
import pytest
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, FRONTEND


@pytest.mark.parametrize('stage', ['primary', 'task_action'])
def test_successor_decision_distinguishes_candidates_actual_targets_and_task_lineage(monkeypatch, stage):
    entry = """import React from 'react';import {createRoot} from 'react-dom/client';
import Review from './src/pages/ResearchTeamReview';
createRoot(document.querySelector('main')).render(<Review project="A" revision={0}/>);"""
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=entry.encode(), stdout=subprocess.PIPE, check=True).stdout
    old_id, new_id, method_id = '1' * 64, '2' * 64, '3' * 64
    shared_goal = '核对目录比较口径'

    def task(task_id, role, **changes):
        value = dict(task_id=task_id, role=role, kind='primary', goal=shared_goal, completion_criteria='保留出处及未知项。',
            assignment='核查目录', depends_on=[], status='failed', predecessor_task_id=None, replaced_by=None,
            creator_application=None, approach=None, decision_use=None)
        value.update(changes)
        return value

    old = task(old_id, 'data', repair=dict(status='no_progress', attempts=1, claim_binding='c' * 64,
        reason='原引用补正仍未通过。', reopen_when=None))
    method = task(method_id, 'method', goal='根据目录口径核查方法条件', depends_on=[old_id], status='blocked')
    disposition = dict(task_kind='primary', action_kind='task_progress' if stage=='task_action' else None,
        source=dict(stage=stage, request_binding='d' * 64,
        terminal_result_binding='e' * 64, terminal_status='no_progress'), claim_binding='f' * 64,
        status='claimed', reason=None, affected_task_ids=[], candidate_task_ids=[old_id, method_id],
        decision=None, successor_task_id=None, repair=None)
    state = dict(project_id='A', review_version='a' * 64, state='dispatching', can_start=False,
                 tasks=[old, method], coordinations=[], stalled_reviews=[disposition], summary=None)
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
        css = (FRONTEND / 'src/pages/researchLab.css').read_text(encoding='utf-8')
        return request.fulfill(content_type='text/html', body='<title>Successor review QA</title><meta charset="utf-8">'
            + '<style>' + css + '</style><main></main><script src="/qa.js"></script>')

    artifact = FRONTEND.parents[1] / '_tmp' / 'sop-p4-successor-ui-test'
    artifact.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=artifact, prefix='chromium-') as temp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, temp)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport=dict(width=1200, height=900), service_workers='block')
            page.context.route('**/*', route)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
            page.goto('http://review.invalid/')
            assert page.url == 'http://review.invalid/' and page.title() == 'Successor review QA'
            panel = page.get_by_role('region', name='负责人停滞处置', exact=True)
            expect(panel).to_be_visible()
            expect(panel).to_contain_text('候选范围')
            expect(panel).to_contain_text('尚无已接受处置')
            expect(panel).to_contain_text(method['goal'])
            decision = dict(action='replace_task', reason='改用字段说明核查，不从目录推断实际覆盖。',
                new_task=dict(role='data', goal=shared_goal, completion_criteria='按字段给出可核口径及资料缺口。', refs=['dataset'],
                    depends_on=[], approach='逐字段核对获准说明，单独标出实际覆盖未知。',
                    decision_use='据字段条件决定正式计算方案还缺哪些材料。'),
                redirects=[dict(task_id=method_id, refs=['dataset'])])
            successor = task(new_id, 'data', status='ready', predecessor_task_id=old_id, creator_application='9' * 64,
                approach=decision['new_task']['approach'], decision_use=decision['new_task']['decision_use'])
            old.update(status='stopped', replaced_by=new_id)
            method.update(status='waiting', depends_on=[new_id])
            state['tasks'] = [old, successor, method]
            disposition.update(status='accepted', reason=decision['reason'], decision=decision, successor_task_id=new_id,
                affected_task_ids=[old_id, method_id], repair=dict(status='accepted', attempts=1, claim_binding='8' * 64,
                    reason=None, reopen_when=None))
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人已安排后继任务')
            expect(panel).not_to_contain_text('负责人已停止受影响分支')
            expect(panel).not_to_contain_text('受影响分支已停止')
            expect(panel).to_contain_text('实际影响任务')
            expect(panel).to_contain_text('负责人已修订处置决定')
            old_card, new_card = page.locator('#team-task-' + old_id), page.locator('#team-task-' + new_id)
            expect(old_card).to_contain_text('已由后继任务接续')
            expect(new_card).to_contain_text(successor['approach'])
            expect(new_card).to_contain_text(successor['decision_use'])
            next_link = old_card.get_by_role('link').filter(has_text=new_id[:8])
            prior_link = new_card.get_by_role('link').filter(has_text=old_id[:8])
            expect(next_link).to_have_attribute('href', '#team-task-' + new_id)
            expect(prior_link).to_have_attribute('href', '#team-task-' + old_id)
            next_link.click()
            assert page.url.endswith('#team-task-' + new_id)
            prior_link.click()
            assert page.url.endswith('#team-task-' + old_id)
            expect(page.get_by_role('region', name='专员回件修订', exact=True)).to_contain_text('历史修订记录')
            page.screenshot(path=str(artifact / 'successor.png'), full_page=True)
            # A different accepted action uses its own wording rather than treating every review as replacement.
            old.update(replaced_by=None)
            state['tasks'] = [old, method]
            method.update(status='stopped', depends_on=[old_id])
            disposition.update(decision=dict(action='stop_affected', reason='等待关键材料，先停止这两分支。', affected_task_ids=[old_id, method_id]),
                reason='等待关键材料，先停止这两分支。', successor_task_id=None, repair=None)
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人已停止受影响分支')
            expect(panel).not_to_contain_text('负责人已安排后继任务')
            # Rejected owner decisions expose their actual owner repair, not a guessed applied target.
            old.update(status='failed')
            method.update(status='blocked')
            disposition.update(status='rejected', affected_task_ids=[], decision=None, reason='负责人处置回件仍待本人补正。',
                repair=dict(status='hold', attempts=2, claim_binding='7' * 64,
                    reason='负责人需要核查更宽材料能否共享。', reopen_when='核清共享范围后再提交决定。'))
            page.get_by_role('button', name='刷新团队审阅').click()
            expect(panel).to_contain_text('负责人暂留处理')
            expect(panel).to_contain_text(disposition['repair']['reopen_when'])
            expect(panel).to_contain_text('尚无已接受处置')
            assert writes == [] and errors == []
            expect(page.locator('vite-error-overlay')).to_have_count(0)
            browser.close()
