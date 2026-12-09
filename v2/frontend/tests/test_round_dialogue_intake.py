"""Exercise original-text intake through the real form with local HTTP fixtures."""
import subprocess
from tempfile import TemporaryDirectory

import pytest
from playwright.sync_api import expect, sync_playwright

from test_team_review_browser import BUILD, ENTRY, FRONTEND


@pytest.mark.parametrize('source_count,choose_source', [(0, False), (2, False), (2, True)])
def test_question_does_not_require_or_implicitly_choose_a_dataset(monkeypatch, source_count, choose_source):
    bundle = subprocess.run(['node', '--input-type=module', '-e', BUILD], cwd=FRONTEND,
                            input=ENTRY.encode(), stdout=subprocess.PIPE, check=True).stdout
    sources = [dict(dataset_id=f'source-{i}', research_allowed=True, external_allowed=False,
                    symbols=['synthetic'], calendar=['2026-01-01']) for i in range(source_count)]
    submitted = []

    def route(request):
        if request.request.url.endswith('/qa.js'):
            return request.fulfill(content_type='application/javascript', body=bundle)
        if request.request.url.endswith('/datasets'):
            return request.fulfill(json=dict(items=sources))
        if request.request.method == 'POST':
            submitted.append(request.request.post_data_json)
            return request.fulfill(status=409, json=dict(detail='请重试创建课题'))
        return request.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=FRONTEND.parents[1]/'_tmp', prefix='round-intake-browser-') as tmp:
        for key in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(key, tmp)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.goto('http://intake.invalid/')
            data = page.get_by_role('combobox', name='研究数据', exact=True)
            expect(data).to_be_enabled()
            expect(data).to_have_value('')
            if choose_source:
                data.select_option('source-1')
            question = '请核对这两组记录的变化方向。'
            page.get_by_role('textbox', name='研究想法', exact=True).fill(question)
            create = page.get_by_role('button', name='创建课题', exact=True)
            expect(create).to_be_enabled()
            create.click()
            expect(page.get_by_role('alert')).to_contain_text('研究状态、数据或授权已变更')
            expected = dict(original_text=question)
            if choose_source:
                expected['dataset_id'] = 'source-1'
            assert submitted == [expected]
            expect(page.get_by_role('textbox', name='研究想法', exact=True)).to_have_value(question)
            browser.close()
