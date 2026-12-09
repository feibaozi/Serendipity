"""Real component and Chromium, intercepted inbox only; no backend or H4 workspace."""
import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect, sync_playwright
from test_team_review_browser import BUILD, FRONTEND


@pytest.fixture(scope='module')
def bundle():
    entry = """
import React from 'react';import {createRoot} from 'react-dom/client';
import Form from './src/pages/ResearchTeamSupplement';
const root=createRoot(document.querySelector('main'));
window.showProject=(project,material)=>root.render(<Form project={project} version={'a'.repeat(64)}
 summary={'b'.repeat(64)} decision={'c'.repeat(64)} branch="method" material={material}/>);
window.showProject('A');"""
    return subprocess.run(['node','--input-type=module','-e',BUILD],cwd=FRONTEND,input=entry.encode(),
                          stdout=subprocess.PIPE,check=True).stdout


@pytest.fixture
def ui(bundle, tmp_path, monkeypatch):
    for name in ('TEMP','TMP','TMPDIR'):
        monkeypatch.setenv(name,str(tmp_path))
    origin = 'https://local-successor.invalid/'
    s = dict(parent='2'*64, decision='3'*64, evidence_version='4'*64, branch='method',
             round_limit=1, wake_state='successor_ready', state='proposed')
    row = dict(wake='d'*64, state='returned', version='a'*64, summary='b'*64, decision='c'*64,
               branch='method',ref='user_answer',receipt='1'*64,
               local_lead=dict(state='returned',receipt=s['parent'],specialist_receipt='1'*64,
                               outcome='unresolved',next_step='targeted_review',successor=s))
    posts, unexpected = [], []
    def route(r):
        url = r.request.url
        if url == origin:
            return r.fulfill(content_type='text/html',body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
        if url == origin+'qa.js':
            return r.fulfill(content_type='application/javascript',body=bundle)
        if url.startswith(origin+'api/v2/research-lab/projects/A/team-review/inbox/dataset-option?'):
            return r.fulfill(json=dict(ref='dataset',dataset_id='synthetic',preview_hash='e'*64))
        if url in [origin+f'api/v2/research-lab/projects/{p}/team-review/inbox' for p in ('A','B')]:
            if r.request.method=='GET':
                return r.fulfill(json=[row] if posts and '/A/' in url else [])
            if r.request.method=='POST':
                posts.append(r.request.post_data_json)
                return r.fulfill(json=dict(state='pending',wake=row['wake']))
        unexpected.append(url)
        r.abort()
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(service_workers='block')
        page.context.route('**/*',route)
        page.goto(origin)
        yield SimpleNamespace(page=page, posts=posts, successor=s, row=row)
        browser.close()
    assert not unexpected


def send(ui, opt_in):
    p = ui.page
    box=p.get_by_role('checkbox',name='另行授权',exact=False)
    expect(box).to_be_enabled()
    expect(box).not_to_be_checked()
    if opt_in:
        box.check()
    p.get_by_role('textbox').fill('保留原判断范围。')
    p.get_by_role('button',name='提交本地专员和负责人复核').evaluate('b=>{b.click();b.click()}')
    expect(box).to_have_count(0)
    assert len(ui.posts)==1 and ui.posts[0].get('local_successor_rounds',0)==int(opt_in)


def test_default_consent_and_project_switch(ui):
    p=ui.page
    p.get_by_role('checkbox').check()
    p.get_by_role('textbox').fill('旧题限定范围')
    p.evaluate("window.showProject('B')")
    expect(p.get_by_role('checkbox')).not_to_be_checked()
    expect(p.get_by_role('textbox')).to_have_value('')
    p.evaluate("window.showProject('A')")
    ui.successor.update(round_limit=0,wake_state='returned')
    send(ui, False)
    expect(p.get_by_text('已提出后继检查，本单未授权后继复核。')).to_be_visible()
    ui.successor.update(round_limit=1)
    p.get_by_role('button',name='核对收件状态').click()
    expect(p.get_by_role('alert')).to_contain_text('授权不符')


def test_challenge_is_opt_in_and_missing_source_is_not_a_verdict(ui):
    p=ui.page
    p.evaluate("window.showProject('A','dataset')")
    expect(p.get_by_text('已登记材料：synthetic')).to_be_visible()
    optional=p.get_by_role('checkbox',name='另行授权',exact=False)
    challenge=p.get_by_role('checkbox',name='该轮改为独立反证审阅',exact=False)
    expect(challenge).to_have_count(0)
    optional.check()
    expect(challenge).not_to_be_checked()
    challenge.check()
    ui.row.update(ref='dataset')
    ui.successor.update(state='held',wake_state='returned',reason='missing_independent_source')
    p.get_by_role('button',name='提交本地专员和负责人复核').click()
    expect(p.get_by_text('独立反证已暂停：缺少可核验的原断言或独立出处。')).to_be_visible()
    assert len(ui.posts)==1 and ui.posts[0]['allow_local_challenge'] is True
    assert ui.posts[0]['local_successor_rounds']==1
    expect(p.get_by_text('独立反证处置：',exact=False)).to_have_count(0)


def test_active_local_successor_refreshes_without_new_submit(ui):
    ui.row.update(local_reviewer_available=True)
    send(ui, True)
    expect(ui.page.get_by_text('后继复核：等待本地专员领取')).to_be_visible()
    final_result(ui.successor)
    expect(ui.page.get_by_text('后继负责人：采纳；带限制交付')).to_be_visible()
    assert len(ui.posts)==1


def test_challenge_disposition_does_not_require_ordinary_next_step(ui):
    p=ui.page
    p.evaluate("window.showProject('A','dataset')")
    expect(p.get_by_text('已登记材料：synthetic')).to_be_visible()
    p.get_by_role('checkbox',name='另行授权',exact=False).check()
    p.get_by_role('checkbox',name='该轮改为独立反证审阅',exact=False).check()
    ui.row.update(ref='dataset')
    s=ui.successor
    final_result(s)
    s.update(stage='independent_challenge',outcome='defer',verdict='unknown',decision_receipt='7'*64)
    del s['next_step']
    p.get_by_role('button',name='提交本地专员和负责人复核').click()
    expect(p.get_by_text('独立反证处置：保留待核；专员判定：证据不足，无法判断')).to_be_visible()
    s.update(outcome='adopt')
    p.get_by_role('button',name='核对收件状态').click()
    expect(p.get_by_role('alert')).to_contain_text('后继决定与当前回执无法核对')
    assert len(ui.posts)==1


def final_result(s):
    s.update(state='returned',wake_state='returned',outcome='adopt',next_step='limited_delivery',
             receipt='5'*64,specialist_receipt='6'*64)
    s['final_evidence_version']=hashlib.sha256(json.dumps([s['evidence_version'],s['specialist_receipt']],
                                               separators=(',',':')).encode()).hexdigest()


@pytest.mark.parametrize('step,label',[('ask_user','需要澄清'),('wait_material','等待材料')])
def test_successor_shows_bound_pause_condition_without_sending(ui, step, label):
    s=ui.successor
    final_result(s)
    s.update(next_step=step,condition='请补充缺失日期的日历口径。')
    send(ui, True)
    expect(ui.page.get_by_text(f'后继负责人：采纳；{label}：请补充缺失日期的日历口径。')).to_be_visible()
    del s['condition']
    ui.page.get_by_role('button',name='核对收件状态').click()
    expect(ui.page.get_by_role('alert')).to_contain_text('后继决定与当前回执无法核对')
    assert len(ui.posts)==1


def test_return_bound_to_parent_branch_and_specialist(ui):
    p,s=ui.page,ui.successor
    send(ui, True)
    expect(p.get_by_text('后继复核：等待本地专员领取')).to_be_visible()
    refresh=p.get_by_role('button',name='核对收件状态')
    s.update(state='branch_returned')
    refresh.click()
    expect(p.get_by_text('后继复核：专员已返回，等待负责人收束')).to_be_visible()
    final_result(s)
    p.reload()
    result=p.get_by_text('后继负责人：采纳；带限制交付')
    expect(result).to_be_visible()
    for key,bad in [('parent','7'*64),('branch','data'),('specialist_receipt','7'*64),
                    ('decision','9'*64),('next_step','prepare_plan'),('round_limit',0)]:
        original=s[key]
        s[key]=bad
        refresh.click()
        expect(p.get_by_role('alert')).to_be_visible()
        expect(result).to_have_count(0)
        s[key]=original
        refresh.click()
        expect(result).to_be_visible()
    assert len(ui.posts)==1
