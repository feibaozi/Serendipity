"""Real dialogue form, intercepted HTTP, no model or application service."""
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, ENTRY, FRONTEND


def test_explicit_intent_confirmation_refresh_and_stale_conflict(monkeypatch):
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=ENTRY.encode(), stdout=subprocess.PIPE, check=True).stdout
    text = '核对两组记录的变化方向。'
    slot = dict(value=None, origin='unresolved', evidence=[])
    understanding = dict(minimum_delivery='比较结果并列出局限。', narrative=dict(question='比较两个记录集合', purpose='description',
                                       requested_mode='retrospective'), population=slot, metric=slot, issues=[])
    proposal = dict(proposal_id='p0', epoch=0, is_current=True, origin=None, understanding=understanding)
    session = dict(project_id='A', original_text=text, dataset_id=None, epoch=0,
                   answers=[], receipts=[], status='proposal_ready', proposal=proposal)
    state = dict(project_id='A', original_text=text, epoch=0,
                 proposal=dict(proposal_id='p0', proposal_hash='a'*64), confirmation=None, confirmed=False)
    writes, errors = [], []
    conflict = False

    def serve(route):
        req = route.request
        if req.url.endswith('/qa.js'):
            return route.fulfill(content_type='application/javascript', body=bundle)
        if req.url.endswith('/datasets'):
            return route.fulfill(json=dict(items=[]))
        if req.url.endswith('/projects/A'):
            return route.fulfill(json=session)
        if req.url.endswith('/intent-alignment'):
            return route.fulfill(json=state)
        if req.method == 'POST':
            writes.append((req.url, req.post_data_json))
            assert req.url.endswith('/intent-confirmations')
            if conflict:
                return route.fulfill(status=409, json=dict(detail='stale proposal'))
            state.update(confirmed=True, confirmation=dict(binding='confirmed',
                         minimum_delivery=req.post_data_json['minimum_delivery']))
            return route.fulfill(json=state['confirmation'])
        if '/api/' in req.url:
            return route.fulfill(status=404, body='isolated panel')
        return route.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1]/'_tmp', prefix='intent-confirm-browser-') as tmp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, tmp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', serve)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://intent.invalid/?project=A')
            panel = page.get_by_role('region', name='意图确认', exact=True)
            minimum = panel.get_by_role('textbox', name='本次最低交付', exact=True)
            expect(minimum).to_have_value('比较结果并列出局限。')
            assert not writes
            minimum.fill('给出各类天数及一个可核对的例子。')
            button = panel.get_by_role('button', name='确认理解与交付', exact=True)
            expect(button).to_be_enabled()
            button.evaluate('(button)=>{button.click();button.click();}')
            expect(panel).to_contain_text('当前理解已确认')
            assert writes == [('http://intent.invalid/api/v2/research-lab/projects/A/intent-confirmations',
                              dict(expected_epoch=0, proposal_id='p0', proposal_hash='a'*64,
                                   minimum_delivery='给出各类天数及一个可核对的例子。', confirm_intent=True))]
            page.reload()
            expect(panel).to_contain_text('当前理解已确认')
            assert len(writes) == 1
            session.update(epoch=1, answers=['补充一个范围'])
            proposal.update(epoch=1, proposal_id='p1')
            understanding['minimum_delivery'] = None
            # Even a late old alignment response must not display an old confirmation.
            page.reload()
            expect(minimum).to_be_visible()
            expect(minimum).to_have_value('')
            expect(button).to_be_disabled()
            expect(panel).not_to_contain_text('当前理解已确认')
            state.update(epoch=1, proposal=dict(proposal_id='p1', proposal_hash='b'*64),
                         confirmed=False, confirmation=None)
            page.reload()
            minimum.fill('新的最低交付。')
            expect(button).to_be_enabled()
            conflict = True
            button.click()
            expect(page.get_by_role('alert').filter(has_text='研究状态、数据或授权已变更')).to_be_visible()
            expect(minimum).to_have_value('新的最低交付。')
            expect(page.get_by_text(text, exact=True)).to_be_visible()
            expect(panel).not_to_contain_text('当前理解已确认')
            assert len(writes) == 2
            assert not errors
            browser.close()
