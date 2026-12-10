import os
from pathlib import Path

import pytest

from app.research_lab.admission import ASSOCIATION, DESCRIPTION
from app.research_lab.followup import Action, assess, read_handoff


def test_clarification_is_not_an_executable_action():
    handoff = {'evidence': {'existing_view': 'stock_event_groups'}, 'handoff_hash': 'frozen'}
    question = proposal('clarify', 'Can the source cover the missing comparison group?')
    review = proposal('review_evidence', 'Check existing groups.', evidence_view='stock_event_groups')
    waiting = assess(handoff, [question])
    assert waiting['decision'] == 'ask_user'
    assert waiting['selected_index'] == 0
    assert {k: waiting['actions'][0][k] for k in ('can_propose', 'can_execute', 'authorized_to_execute')} == {
        'can_propose': True, 'can_execute': False, 'authorized_to_execute': False}
    assert assess(handoff, [question, review])['selected_index'] == 1
    with pytest.raises(ValueError):
        proposal('clarify', 'Check the scope?', method_id=ASSOCIATION)


@pytest.fixture
def client(workspace, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import research_lab
    monkeypatch.setattr(research_lab, 'WORKSPACE_ROOT', workspace)
    monkeypatch.setattr(research_lab, 'ASSET_ROOT', workspace / 'assets')
    app = FastAPI()
    app.include_router(research_lab.router, prefix='/api/v2')
    app.dependency_overrides[research_lab.require_local_operator] = lambda: None
    return TestClient(app, base_url='http://127.0.0.1')


def test_single_round_read_endpoint(workspace, monkeypatch, client):
    from app.research_lab import followup

    prefix = '/api/v2/research-lab/projects/'
    description = prefix + 'd40ac1b2ffb7cc389e3092a844720900/runs/06de9ec47e334ac5a25444bcab78ff8c/followup'
    association = prefix + 'f278c91a20bd4af58edae78deaad8f2d/runs/86098dcc38ed494c9561fcd08c500d89/followup'
    before = {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    stopped = client.get(description).json()
    assert stopped['decision'] == 'stop_no_proposals'
    review = client.get(association).json()
    assert review['decision'] == 'review_existing_evidence'
    assert review['evidence_refs'][0] == 'result.json#/groups'
    assert review['actions'][0]['can_execute'] and not review['actions'][0]['authorized_to_execute']

    monkeypatch.setattr(followup, 'read_handoff', insufficient_handoff(followup.read_handoff))
    waiting = client.get(association).json()
    assert waiting['decision'] == 'ask_user'
    assert waiting['actions'][0]['blockers'] == ['user_input_required']
    assert client.post(association).status_code == 405
    assert not review['external_payloads_allowed'] and review['compute_attempt_budget'] == 0
    assert before == {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}


def insufficient_handoff(original):
    from app.research_lab.planning import seal

    def insufficient(*args):
        result = original(*args)
        result['conclusion_type'] = 'insufficient_conditions'
        result['handoff_hash'] = seal({k: v for k, v in result.items() if k != 'handoff_hash'})
        return result

    return insufficient


def test_followup_browser(workspace, monkeypatch, client):
    url = os.environ.get('LAB_FOLLOWUP_UI')
    if not url:
        pytest.skip('requires an isolated frontend')
    from urllib.parse import urlsplit
    from playwright.sync_api import expect, sync_playwright
    from app.research_lab import followup
    from app.research_lab.dialogue import read_dialogue

    requests, errors = [], []
    before = {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    description = 'd40ac1b2ffb7cc389e3092a844720900'
    association = 'f278c91a20bd4af58edae78deaad8f2d'

    def intercept(route):
        parsed = urlsplit(route.request.url)
        if route.request.method != 'GET' or not parsed.path.startswith('/api/v2/research-lab/'):
            errors.append((route.request.method, parsed.path))
            route.abort()
            return
        response = client.get(parsed.path)
        requests.append((parsed.path, response.status_code))
        route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.route('**/api/**', intercept)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
        page.goto(url + '/?tool=research-lab')
        try:
            page.get_by_role('button', name='当前课题').click(timeout=10000)
        except Exception as exc:
            raise AssertionError((page.locator('body').inner_text(), errors, requests)) from exc
        panel = page.get_by_role('tabpanel', name='本次运行下一步')

        def show(project):
            text = read_dialogue(workspace, project)['original_text']
            page.locator('.rl-topic').filter(has_text=text).click()
            page.get_by_role('button', name='查看本次报告', exact=True).click()
            page.get_by_role('tab', name='下一步').click()

        show(description)
        expect(panel).to_contain_text('本轮停止：无需追加动作')
        page.get_by_role('button', name='关闭本次结果').click()
        show(association)
        expect(panel).to_contain_text('继续复核已有证据')
        expect(panel).to_contain_text('是，仅复核已有证据')
        expect(panel.locator('.rl-binding').filter(has_text='已获准执行').locator('dd')).to_have_text('否')
        monkeypatch.setattr(followup, 'read_handoff', insufficient_handoff(followup.read_handoff))
        page.set_viewport_size({'width': 390, 'height': 844})
        page.get_by_role('tab', name='结构化结果').click()
        page.get_by_role('tab', name='下一步').click()
        expect(panel).to_contain_text('待用户澄清')
        expect(panel.locator('.rl-binding').filter(has_text='可执行').locator('dd')).to_have_text('否')
        expect(panel).to_contain_text('外发关闭')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert not panel.get_by_role('button').count()
        browser.close()
    assert [status for path, status in requests if path.endswith('/followup')] == [200, 200, 200]
    assert not errors
    assert before == {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}


def proposal(kind, topic, **kwargs):
    return Action(kind=kind, target_question=topic, reason='Distinguish two explanations.',
                  decision_use='Stop if the evidence does not distinguish them.', **kwargs)


def test_proposal_panel_browser(workspace, monkeypatch, client):
    import json
    from urllib.parse import urlsplit
    from playwright.sync_api import expect, sync_playwright
    from app.research_lab.dialogue import read_dialogue
    from app.research_lab.followup import proposals
    from app.research_lab.planning import ResearchWorkspace

    url = os.environ.get('LAB_FOLLOWUP_UI')
    if not url:
        pytest.skip('requires an isolated frontend')
    project = 'd40ac1b2ffb7cc389e3092a844720900'
    approval = '06de9ec47e334ac5a25444bcab78ff8c'
    path = f'/api/v2/research-lab/projects/{project}/runs/{approval}/followup/proposals'
    ws = ResearchWorkspace(workspace)
    route = proposals.configured_route()
    monkeypatch.setattr(proposals, 'configured_route', lambda: route)
    raw_marker = '<script>PRIVATE_FAILED_FIXTURE</script>'
    first = proposals.preview(workspace, project, approval)
    before = ws.db_path.read_bytes()
    assert client.get(path).json()['receipts'] == []
    assert ws.db_path.read_bytes() == before
    assert client.post(path).status_code == 405
    text = read_dialogue(workspace, project)['original_text']
    errors, followups = [], []

    def intercept(request_route):
        request = request_route.request
        endpoint = urlsplit(request.url).path
        if request.method != 'GET' or not endpoint.startswith('/api/v2/research-lab/'):
            errors.append((request.method, endpoint))
            request_route.abort()
            return
        response = client.get(endpoint)
        if endpoint == path:
            followups.append(response.status_code)
        request_route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={'width': 1440, 'height': 950})
        page.route('**/api/v2/**', intercept)
        page.on('pageerror', lambda error: errors.append(str(error)))
        panel = page.get_by_role('region', name='模型提案')

        def open_panel():
            page.goto(url + '/?tool=research-lab')
            page.get_by_role('button', name='当前课题').click()
            page.locator('.rl-topic').filter(has_text=text).click()
            page.get_by_role('button', name='查看本次报告', exact=True).click()
            page.get_by_role('tab', name='下一步').click()

        open_panel()
        expect(panel).to_contain_text('暂无模型提案回执')
        panel.get_by_text('发送预览（未发送）').click()
        expect(panel.locator('pre')).to_contain_text('stock_volume_distribution')
        expect(panel).to_contain_text('最高 0.05 元')
        assert ws.db_path.read_bytes() == before
        proposals.record_fixed_receipt(ws, project, approval, first, raw_marker)
        route['output_price'] = '4'
        actions = [proposal('clarify', 'Which scope?',),
                   proposal('review_evidence', 'Check coverage?', evidence_view='stock_volume_distribution')]
        proposals.record_fixed_receipt(ws, project, approval, proposals.preview(workspace, project, approval),
            json.dumps(dict(proposals=[action.model_dump() for action in actions], decision_reason='fixture')))
        route['output_price'] = '5'
        experiment = proposal('new_experiment', 'Try a different period?', method_id=DESCRIPTION)
        proposals.record_fixed_receipt(ws, project, approval, proposals.preview(workspace, project, approval),
            json.dumps(dict(proposals=[experiment.model_dump()], decision_reason='fixture')))
        before = ws.db_path.read_bytes()
        page.set_viewport_size({'width': 390, 'height': 844})
        open_panel()
        for message in ('隔离验收回执 · 非真实模型结果', '待澄清', '未获准执行',
                        '新实验提案 · 需新计划和预算', '结构校验未通过，未生成可用动作。'):
            expect(panel).to_contain_text(message)
        expect(panel).not_to_contain_text(raw_marker)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert panel.get_by_role('button').count() == 1
        panel.get_by_role('button', name='查看已有结构化证据').click()
        expect(page.get_by_role('tabpanel', name='本次结构化结果')).to_be_visible()
        browser.close()
    assert followups == [200, 200] and not errors
    assert ws.db_path.read_bytes() == before


def test_fixed_action_boundaries():
    handoff = {'scope': {'method': ASSOCIATION}, 'evidence': {'existing_view': 'stock_event_groups'},
               'handoff_hash': 'frozen'}
    assert assess(handoff, [])['decision'] == 'stop_no_proposals'
    review = proposal('review_evidence', 'Do stocks differ?', evidence_view='stock_event_groups')
    actions = assess(handoff, [review, review])
    assert actions['decision'] == 'review_existing_evidence'
    assert actions['actions'][0]['can_propose'] and actions['actions'][0]['can_execute']
    assert not actions['actions'][0]['authorized_to_execute']
    assert not actions['actions'][1]['can_execute']
    assert actions['actions'][1]['blockers'] == ['duplicate_action']
    with pytest.raises(ValueError):
        assess(handoff, [review] * 3)
    assert assess(handoff, [review], reviewed_views={'stock_event_groups'})['decision'] == 'stop_no_eligible_actions'
    unsupported = proposal('new_experiment', 'Does turnover explain it?', method_id='regression')
    supported = proposal('new_experiment', 'Does it hold with a new threshold?', method_id=ASSOCIATION)
    blocked = assess(handoff, [unsupported, supported])
    assert blocked['decision'] == 'stop_no_eligible_actions'
    assert 'method_not_supported' in blocked['actions'][0]['blockers']
    assert blocked['actions'][1]['blockers'] == ['new_plan_required', 'no_compute_budget']
    assert all(a['can_propose'] and not a['can_execute'] and not a['authorized_to_execute']
               for a in blocked['actions'])


@pytest.fixture
def workspace():
    source = os.environ.get('LAB_FOLLOWUP_FIXTURE')
    if not source:
        pytest.skip('requires a read-only acceptance copy of the two existing runs')
    return Path(source)


def test_two_existing_runs(workspace):
    before = {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
    description = read_handoff(workspace, 'd40ac1b2ffb7cc389e3092a844720900',
                               '06de9ec47e334ac5a25444bcab78ff8c')
    association = read_handoff(workspace, 'f278c91a20bd4af58edae78deaad8f2d',
                               '86098dcc38ed494c9561fcd08c500d89')
    assert description['evidence']['sample_count'] == 669
    assert description['scope']['method'] == DESCRIPTION
    assert description['conclusion_type'] == 'descriptive_result'
    assert description['original_question']
    assert assess(description, [])['decision'] == 'stop_no_proposals'
    missing = proposal('review_evidence', 'Are returns affected?', evidence_view='stock_event_groups')
    assert assess(description, [missing])['actions'][0]['blockers'] == ['evidence_view_unavailable']
    assert association['conclusion_type'] == 'no_stable_pattern'
    assert association['evidence']['sample_count'] == 654
    assert association['evidence']['validation_status'] == 'exploratory'
    assert len(association['evidence']['groups']) == 6
    contrasted = proposal('review_evidence', 'Do stocks differ?', evidence_view='stock_event_groups')
    assert assess(association, [contrasted])['decision'] == 'review_existing_evidence'
    assert description == read_handoff(workspace, 'd40ac1b2ffb7cc389e3092a844720900',
                                       '06de9ec47e334ac5a25444bcab78ff8c')
    assert before == {p: p.read_bytes() for p in workspace.rglob('*') if p.is_file()}
