"""Render the shipping card and handoff in Chromium without any listening ports."""
import subprocess

from playwright.sync_api import expect, sync_playwright
from test_research_lab_round_reading import AUDITS, frozen


def test_decision_card_lazy_read_and_bound_submission(tmp_path, monkeypatch):
    detail, previews = frozen()
    project, approval = next(k for k, v in previews.items() if v['unresolved_questions'])
    source = previews[project, approval]
    original, = source['actions']
    target, bound = 'b' * 64, 'e' * 64
    question = dict(state='confirmed', version_key=source['context_hash'], question='Reviewed question',
                    original_question='Original question', supports_followup=True)
    action = dict(original, target_hash=target, reason='Saved reason', decision_use='Scope review',
                  evidence_refs=['result.json#/groups'], can_handoff=False)
    card = dict(source, project_id=project, approval_id=approval, attempt_id='qa-attempt',
                suggestion_hash=source['decision_hash'], handoff_decision_hash=bound, scope_record_hash='c'*64,
                question_version=question, actions=[action])
    option = dict(target_hash=target, action=dict(kind=original['kind'], target_question=original['question']))
    panel = dict(preview=dict(decision_hash=bound), scope_status=dict(valid=True), options=[], handoffs=[])
    path = f'projects/{project}/runs/{approval}/followup'
    bundle = subprocess.run(['node', '--input-type=module', '-e', """
      import {build,normalizePath} from 'vite';import {resolve} from 'node:path';
      const entry=normalizePath(resolve('qa-decision-entry.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Step from './src/pages/ResearchStepHandoff';
        const root=createRoot(document.querySelector('main'));
        window.show=(path,key)=>root.render(<Step key={key} path={path} revision={0} onEvidence={()=>{}}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('qa-decision-entry.tsx')?entry:null,
          load:id=>id.endsWith('qa-decision-entry.tsx')?source:null}],
        define:{'process.env.NODE_ENV':'"production"'},build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """], cwd=AUDITS.parents[1]/'frontend', stdout=subprocess.PIPE, check=True).stdout
    origin = 'http://qa.invalid/'
    base = origin + 'api/v2/research-lab/' + path
    calls, posts, unexpected = [], [], []
    def intercept(route):
        r = route.request
        if r.method == 'GET' and r.url == origin:
            return route.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if r.method == 'GET' and r.url == origin + 'qa.js':
            return route.fulfill(content_type='application/javascript', body=bundle)
        calls.append((r.method, r.url))
        if r.method == 'GET' and r.url == base + '/decision-card':
            return route.fulfill(json=card)
        if r.method == 'GET' and r.url == base + '/scope/form':
            return route.fulfill(json=dict(valid=True, targets=[], sources=[], budget=source['budget']))
        if r.url == base + '/step-handoffs' and r.method in ('GET', 'POST'):
            if r.method == 'POST':
                posts.append(r.post_data_json)
                panel['handoffs'] = [dict(current=True, record=dict(record_hash='stored', decision_hash=bound,
                    target=option, candidate_preview=None, destination=dict(kind='existing_result', project_id=project),
                    at='2026-11-21', operator='qa'))]
                card['actions'][0]['decision_use'] = 'QA receipt after selection'
            return route.fulfill(json=panel)
        unexpected.append((r.method, r.url))
        return route.abort()

    for name in ('TEMP', 'TMP', 'TMPDIR'):
        monkeypatch.setenv(name, str(tmp_path))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers='block')
        page.context.route('**/*', intercept)
        page.goto(origin)
        show = lambda key: page.evaluate('args=>window.show(...args)', [path + '/proposals', key])
        show('completed')
        toggle = page.get_by_role('button', name='查看决策卡')
        submit = page.get_by_role('button', name='确认单步交接')
        expect(page.get_by_text('当前没有可交接动作', exact=False)).to_be_visible()
        assert ('GET', base + '/decision-card') not in calls
        toggle.click()
        region = page.get_by_role('region', name='负责人决策卡')
        for value in ('本轮可停：是', '未宣称已解决', '已完成', source['unresolved_questions'][0]['remaining_question']):
            expect(region).to_contain_text(value)
        region.get_by_text('版本与绑定', exact=True).click()
        for value in (card['input_hash'], card['suggestion_hash'], bound, question['version_key']):
            expect(region.get_by_text(value, exact=True)).to_be_visible()
        expect(submit).to_have_count(0)
        p = detail['provenance']
        empty = previews[p['project_id'], p['approval_id']]
        card.update(actions=[], decision=empty['decision'], unresolved_questions=[])
        show('empty')
        toggle.click()
        expect(region).to_contain_text('无待处理动作')
        expect(region.locator('article')).to_have_count(0)
        expect(submit).to_have_count(0)
        panel['options'] = [option]
        card.update(actions=[dict(action, can_handoff=True, processing_status='unreviewed',
                                  recommendation='read_existing_evidence', question_resolution='unresolved')],
                    decision='read_existing_evidence', round_stop_preview=False)
        for mode in ('project', 'approval', 'hash', 'stale', 'valid'):
            card.update(project_id='wrong' if mode=='project' else project,
                        approval_id='wrong' if mode=='approval' else approval,
                        handoff_decision_hash=card['suggestion_hash'] if mode=='hash' else bound,
                        question_version=dict(question, state='stale' if mode=='stale' else 'confirmed'))
            show(mode)
            page.get_by_label('选择本次动作').select_option(target)
            toggle.click()
            if mode in ('project', 'approval'):
                expect(page.get_by_role('alert')).to_contain_text('当前运行不一致')
                expect(region).to_have_count(0)
            elif mode in ('hash', 'stale'):
                expect(page.get_by_role('alert')).to_contain_text('绑定已变化')
                if mode == 'stale':
                    expect(region).to_contain_text('已失效')
            else:
                expect(region).to_contain_text('已确认追问')
            page.get_by_role('checkbox').check()
            assert not posts
            if mode != 'valid':
                expect(submit).to_be_disabled()
                toggle.click()
                expect(toggle).to_have_attribute('aria-expanded', 'false')
                page.get_by_role('checkbox').check()
                expect(submit).to_be_disabled()
            else:
                refresh = ('GET', base + '/decision-card')
                count = calls.count(refresh)
                with page.expect_response(lambda r:r.request.method=='POST'):
                    submit.click()
                expect(region).to_contain_text('QA receipt after selection')
                assert calls.count(refresh) > count
                assert refresh in calls[calls.index(('POST', base + '/step-handoffs')) + 1:]
                expect(submit).to_have_count(0)
                region.get_by_text('版本与绑定', exact=True).click()
                for value in (project, approval):
                    expect(region.get_by_text(value, exact=True)).to_be_visible()
        assert posts == [dict(decision_hash=bound, target_hash=target, confirm_handoff=True)]
        assert not unexpected
        browser.close()
