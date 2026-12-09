"""The local operator explicitly opens one data task. Public renders do not fetch private notes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
from test_owner_request_early_read_browser import bundle, record, scheduling, VERSION


def test_private_note_loads_only_for_selected_task(bundle, monkeypatch):
    review = record()
    tasks = [dict(task_id=digit*64, kind='primary', role=role, assignment='Inspect coverage',
                  goal='Inspect '+digit, completion_criteria='Cite one receipt', status='returned',
                  depends_on=[], reason=None, opinion=None) for digit,role in (('1','data'),('2','method'))]
    review['tasks'] = tasks
    calls = []
    correct = True
    damaged = False
    repairs = []

    def route(r):
        url = r.request.url
        if url.endswith('/note/repair'):
            assert r.request.method=='POST' and r.request.post_data_json=={'review_version':VERSION}
            repairs.append(url)
            return r.fulfill(json={'repaired':True})
        assert r.request.method == 'GET'
        if url.endswith('/qa.js'):
            return r.fulfill(content_type='application/javascript',body=bundle)
        if url.endswith('/scheduling-status'):
            return r.fulfill(json=scheduling())
        if url.endswith('/team-review'):
            return r.fulfill(json=review)
        if '/note?' in url:
            assert url.endswith('/'+tasks[0]['task_id']+'/note?review_version='+VERSION)
            calls.append(url)
            if damaged and not repairs:
                return r.fulfill(status=409,json={'detail':'task_note_repair_required'})
            return r.fulfill(json=dict(project_id='A', review_version=VERSION, role='data',
                assignment_relation=dict(predecessor_task_id=tasks[1]['task_id'],replaced_by=None),
                inbox=[dict(message_id='m',request_id='req1',origin_task_id=tasks[1]['task_id'],
                    recipient_task_id=tasks[0]['task_id'],source_ref='evidence1',kind='reply',state='read')],
                task_id=tasks[0 if correct else 1]['task_id'],
                note=dict(binding='f'*64,progress=dict(summary='Private coverage assessment',
                    unresolved='Unit unknown', next_action='continue', evidence_refs=['source'])),
                data_facts=dict(counts=dict(qualified_nonempty=1,registered=1,inspected=0,adopted=0))))
        return r.fulfill(content_type='text/html',body='<meta charset="utf-8"><main></main><script src="/qa.js"></script>')

    with TemporaryDirectory(dir=Path(__file__).resolve().parents[3]/'_tmp',prefix='note-browser-') as temp:
        for key in ('TEMP','TMP','TMPDIR'):
            monkeypatch.setenv(key,temp)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(service_workers='block')
            page.context.route('**/*',route)
            page.goto('http://review.invalid/')
            buttons=page.get_by_text('数据专员任务笔记',exact=True)
            expect(buttons).to_have_count(1)
            home=page.get_by_role('region',name='角色工作区')
            home.get_by_role('combobox').select_option('method')
            expect(home.get_by_role('link')).to_have_count(1)
            expect(home.get_by_role('link')).to_have_attribute('href','#team-task-'+tasks[1]['task_id'])
            home.get_by_role('combobox').select_option('data')
            expect(home.get_by_role('link')).to_have_attribute('href','#team-task-'+tasks[0]['task_id'])
            assert calls==[]
            buttons.first.click()
            expect(page.get_by_text('Private coverage assessment')).to_be_visible()
            expect(page.get_by_role('region',name='本任务来信')).to_contain_text('已读待处置')
            correct=False
            page.get_by_role('button',name='刷新笔记').click()
            expect(page.get_by_role('alert')).to_contain_text('任务或审阅版本已变化')
            expect(page.get_by_text('Private coverage assessment')).to_have_count(0)
            assert len(calls)==2
            correct=True
            damaged=True
            page.get_by_role('button',name='刷新笔记').click()
            expect(page.get_by_role('alert')).to_contain_text('按本任务原件修复')
            assert not repairs
            page.get_by_role('button',name='按原件修复本任务笔记').click()
            expect(page.get_by_text('Private coverage assessment')).to_be_visible()
            assert len(repairs)==1
            browser.close()
