"""P2b: synthetic published run, in-process ASGI and portless Chromium."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
from threading import Barrier

import pytest
from playwright.sync_api import expect, sync_playwright

from app.api import research_lab as api
from app.research_lab.followup import proposal_context
from test_research_lab_decision_card import snapshot
from test_research_lab_live_result import env, published, url
from test_research_lab_dialogue_u2 import create


def endpoint(e):
    return url(e) + '/followup/process-observations'


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def panel(e):
    return ok(e.client.get(endpoint(e)))


def packet(p):
    ref = p['allowed_refs'][0]
    return dict(binding=p['binding'], category='counterexample', expected='Positive difference',
                observed='No stable difference', impact='Bound the claim', disposition='Retain result',
                recognition='Check interval first', evidence_refs=[ref], protected_refs=[ref],
                corrects_hash=None, confirm_record=True)


def post(e, body):
    return e.client.post(endpoint(e), json=body)


def rejected(e, body):
    before = snapshot(e.ws)
    response = post(e, body)
    assert 400 <= response.status_code < 500, response.text
    assert snapshot(e.ws) == before


def other_tables(ws):
    with ws.connection(readonly=True) as db:
        schema = [tuple(r) for r in db.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE tbl_name != ? ORDER BY type,name",
            ('research_process_observations',))]
        rows = {}
        for kind, name, _, _ in schema:
            if kind == 'table':
                quoted = '"' + name.replace('"', '""') + '"'
                rows[name] = sorted(map(tuple, db.execute('SELECT * FROM ' + quoted)), key=repr)
        return schema, rows


def test_empty_get_does_not_bootstrap(env, tmp_path, monkeypatch):
    root = tmp_path / 'empty'
    root.mkdir()
    monkeypatch.setattr(api, 'WORKSPACE_ROOT', root)
    for existing_db in (False, True):
        db = root / 'metadata.sqlite'
        if existing_db:
            sqlite3.connect(db).close()
        p = ok(env.client.get('/projects/p/runs/a/followup/process-observations'))
        assert p['entries'] == p['allowed_refs'] == [] and p['can_record'] is False
        assert set(root.iterdir()) == ({db} if existing_db else set())
        if existing_db:
            assert db.read_bytes() == b''


def test_concurrent_identical_confirmation(published):
    e = published
    before = snapshot(e.ws)
    p = panel(e)
    assert snapshot(e.ws) == before
    assert p['entries'] == [] and p['can_record'] is True
    assert p['binding'] == dict(project_id=e.project, approval_id=e.aid,
                                attempt_id=e.attempt['attempt_id'], version_key=p['binding']['version_key'])
    assert p['binding']['version_key']
    body = packet(p)
    untouched = other_tables(e.ws)
    gate = Barrier(3)

    def submit():
        gate.wait(timeout=10)
        return ok(post(e, body))['entries']

    with ThreadPoolExecutor(3) as pool:
        futures = [pool.submit(submit) for _ in range(3)]
        results = [f.result() for f in futures]
    entries = panel(e)['entries']
    original, = entries
    assert results == [entries] * 3
    assert original['category'] == 'counterexample'
    assert original['protected_refs'] == original['evidence_refs'] == body['evidence_refs']
    assert other_tables(e.ws) == untouched
    after = snapshot(e.ws)
    db = e.ws.db_path.relative_to(e.ws.root)
    assert before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == {db}


def test_wrong_bindings_and_foreign_refs(published):
    e = published
    other = create(e)
    p = panel(e)
    body = packet(p)
    for key in ('project_id', 'approval_id', 'attempt_id'):
        rejected(e, dict(body, binding=dict(body['binding'], **{key: other})))
    foreign = f'projects/{other}/result.json#/groups'
    assert foreign not in p['allowed_refs']
    for key in ('evidence_refs', 'protected_refs'):
        rejected(e, dict(body, **{key: [foreign]}))
    rejected(e, dict(body, confirm_record=False))


def test_protection_requires_evidence_in_same_packet(published):
    e = published
    p = panel(e)
    body = packet(p)
    rejected(e, dict(body, protected_refs=[next(r for r in p['allowed_refs'] if r not in body['evidence_refs'])]))


@pytest.fixture
def reviewable_run(monkeypatch, request):
    import test_research_lab_live_result as fixture
    build = fixture.build_bundle

    def build_complete(result):
        for row in result['groups']:
            # Each synthetic group has exactly one sample.
            row.update(dict.fromkeys(('median_pct', 'q25_pct', 'q75_pct'), row['mean_pct']))
        return build(result)

    monkeypatch.setattr(fixture, 'build_bundle', build_complete)
    return request.getfixturevalue('published')


def test_previously_current_version_rejected(reviewable_run):
    e = reviewable_run
    body = packet(panel(e))
    q = proposal_context.prepare(e.ws.root, e.project, e.aid, 'Review the interval')
    proposal_context.confirm(e.ws, e.project, e.aid, q['question'], expected_hash=q['context_hash'],
                             operator='fixture-owner', confirmed=True, expected_previous_hash=None)
    assert panel(e)['binding']['version_key'] != body['binding']['version_key']
    rejected(e, body)


def test_correction_replay_and_fork(published):
    e = published
    body = packet(panel(e))
    first, = ok(post(e, body))['entries']
    correction = dict(body, category='design_gap', observed='Missing comparator', corrects_hash=first['record_hash'])
    saved = ok(post(e, correction))['entries']
    assert len(saved) == 2 and first in saved
    second, = [entry for entry in saved if entry != first]
    assert second['corrects_hash'] == first['record_hash'] != second['record_hash']
    before = snapshot(e.ws)
    assert ok(post(e, correction))['entries'] == saved
    assert snapshot(e.ws) == before
    rejected(e, dict(correction, category='confirmed_defect'))
    assert panel(e)['entries'] == saved


def test_browser_explicit_append_then_correct(published, tmp_path, monkeypatch):
    e = published
    for var in ('TEMP', 'TMP', 'TMPDIR'):
        monkeypatch.setenv(var, str(tmp_path))
    bundle = subprocess.run(['node', '--input-type=module', '-e', """
      import {build,normalizePath} from 'vite';import {resolve} from 'node:path';
      const entry=normalizePath(resolve('qa-observation.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Panel from './src/pages/ResearchProcessObservations';
        createRoot(document.querySelector('main')).render(<Panel base={window.base} expectedAttempt={window.attempt}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('qa-observation.tsx')?entry:null,
          load:id=>id.endsWith('qa-observation.tsx')?source:null}],
        define:{'process.env.NODE_ENV':'"production"'},build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """], cwd=Path(__file__).resolve().parents[2]/'frontend', stdout=subprocess.PIPE, check=True).stdout
    origin = 'http://qa.invalid/'
    path = endpoint(e)
    calls = []
    wrong_attempt = False
    with ThreadPoolExecutor(1) as pool, sync_playwright() as pw:
        page = pw.chromium.launch().new_page(service_workers='block')
        def intercept(route):
            r = route.request
            if r.url == origin:
                return route.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
            if r.url == origin + 'qa.js':
                return route.fulfill(content_type='application/javascript', body=bundle)
            calls.append((r.method, r.url))
            if r.url != origin + 'api/v2/research-lab' + path or r.method not in ('GET', 'POST'):
                return route.abort()
            response = (pool.submit(e.client.get, path) if r.method == 'GET' else
                        pool.submit(e.client.post, path, json=r.post_data_json)).result()
            payload = response.json()
            if wrong_attempt and r.method == 'GET':
                payload['binding']['attempt_id'] = 'b' * 32
            return route.fulfill(status=response.status_code, json=payload)

        page.context.route('**/*', intercept)
        page.add_init_script(f'window.base="{path[1:]}"; window.attempt="{e.directory.name}"')
        page.goto(origin)
        button = lambda name: page.get_by_role('button', name=name, exact=True)
        toggle = button('过程异常记录')
        expect(toggle).to_be_visible()
        assert calls == []
        toggle.click()
        expect(page.get_by_text('尚无过程异常记录。')).to_be_visible()
        button('新增过程记录').click()
        binding = pool.submit(panel, e).result()['binding']
        for value in (binding['attempt_id'], binding['version_key']):
            expect(page.locator('fieldset')).to_contain_text(value)
        for name, value in zip(('预期', '实际情况', '影响', '处置', '下次如何识别'),
                               ('Stable', 'Original finding', 'Limited', 'Retain', 'Review')):
            page.get_by_label(name, exact=True).fill(value)
        page.get_by_role('checkbox', name='result.json#/groups', exact=True).check()
        consent = page.get_by_label('我已核对内容与依据，确认仅追加本地记录')
        submit = button('确认追加')
        expect(submit).to_be_disabled()
        consent.check()
        assert [m for m, _ in calls] == ['GET']
        submit.click()
        button('追加更正').click()
        page.get_by_label('实际情况').fill('Corrected finding')
        expect(submit).to_be_disabled()
        consent.check()
        assert [m for m, _ in calls] == ['GET', 'POST']
        submit.click()
        expect(page.get_by_role('article')).to_have_count(2)
        button('只读刷新记录').click()
        for value in ('Original finding', 'Corrected finding'):
            expect(page.get_by_text('正常反例 · ' + value, exact=True)).to_be_visible()
        assert [m for m, _ in calls] == ['GET', 'POST', 'POST', 'GET']
        article = page.get_by_role('article').filter(has_text='Original finding')
        article.locator('summary').click()
        expect(article.get_by_text(binding['version_key'], exact=True)).to_be_visible()
        wrong_attempt = True
        button('只读刷新记录').click()
        expect(page.get_by_role('alert')).to_be_visible()
        expect(button('新增过程记录')).to_have_count(0)
        expect(button('追加更正')).to_have_count(0)
        expect(page.locator('fieldset')).to_have_count(0)
        assert [m for m, _ in calls] == ['GET', 'POST', 'POST', 'GET', 'GET']
    original, correction = sorted(panel(e)['entries'], key=lambda item: item['corrects_hash'] is not None)
    assert correction['corrects_hash'] == original['record_hash']


@pytest.fixture(scope='module')
def run_result_bundle():
    return subprocess.run(['node', '--input-type=module', '-e', """
      import {build,normalizePath} from 'vite';import {resolve} from 'node:path';
      const entry=normalizePath(resolve('qa-result-parent.tsx'));
      const source=`import React from 'react';import {createRoot} from 'react-dom/client';
        import Result from './src/pages/ResearchRunResult';
        const root=createRoot(document.querySelector('main'));
        window.show=approval=>root.render(<Result project="synthetic" approval={approval} onClose={()=>{}}/>);`;
      const out=await build({configFile:false,publicDir:false,logLevel:'silent',
        plugins:[{name:'qa',enforce:'pre',resolveId:id=>id.endsWith('qa-result-parent.tsx')?entry:null,
          load:id=>id.endsWith('qa-result-parent.tsx')?source:null}],
        define:{'process.env.NODE_ENV':'"production"'},build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """], cwd=Path(__file__).resolve().parents[2]/'frontend', stdout=subprocess.PIPE, check=True).stdout


@pytest.mark.parametrize('scenario', ['missing-attempt', 'late-A-after-B'])
def test_run_result_parent_isolates_observations(scenario, run_result_bundle, tmp_path, monkeypatch):
    for var in ('TEMP', 'TMP', 'TMPDIR'):
        monkeypatch.setenv(var, str(tmp_path))
    origin = 'http://qa.invalid/'
    api_base = origin + 'api/v2/research-lab/'
    runs = api_base + 'projects/synthetic/runs/'
    calls, unexpected = [], []
    with sync_playwright() as pw:
        page = pw.chromium.launch().new_page(service_workers='block')
        def intercept(route):
            r = route.request
            if r.method == 'GET':
                if r.url == origin:
                    return route.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
                if r.url == origin + 'qa.js':
                    return route.fulfill(content_type='application/javascript', body=run_result_bundle)
                if r.url.startswith(runs):
                    approval, _, tail = r.url[len(runs):].partition('/')
                    binding = dict(project_id='synthetic', approval_id=approval)
                    if scenario != 'missing-attempt':
                        binding['attempt_id'] = 'attempt-' + approval
                    if tail == 'result':
                        return route.fulfill(json=dict(provenance=binding, result={},
                            bundle=dict(conclusion_type='descriptive_result', summary='Result ' + approval,
                                        schema_version='research_description_bundle_v1', observation_count=1)))
                    if tail == 'artifacts/report.html':
                        return route.fulfill(content_type='text/html', body='<p>Fixture</p>')
                    if tail == 'followup/process-observations':
                        calls.append(approval)
                        return route.fulfill(json=dict(binding=dict(binding, version_key='version-' + approval),
                            allowed_refs=['evidence-' + approval], entries=[], can_record=True))
                    if tail == 'followup' or tail.startswith('followup/'):
                        return route.fulfill(status=409, json={'detail': 'unrelated panel'})
                if r.url == api_base + 'projects/synthetic/chain':
                    return route.fulfill(status=409, json={'detail': 'no chain'})
            unexpected.append((r.method, r.url))
            return route.abort()

        page.context.route('**/*', intercept)
        if scenario == 'late-A-after-B':
            # Delay delivery of an already decoded body, so abort cannot suppress the race.
            page.add_init_script("""const nativeFetch=window.fetch.bind(window);
              window.fetch=async (...args)=>{
                const response=await nativeFetch(...args);
                if(response.url.endsWith('/runs/A/followup/process-observations')){
                  const decode=response.json.bind(response);
                  response.json=async ()=>{
                    const body=await decode();
                    await new Promise(resolve=>window.releaseA=resolve);
                    window.deliveredA=body.binding.attempt_id;
                    return body;
                  };
                }
                return response;
              };""")
        page.goto(origin)
        def open_run(approval):
            page.evaluate('a=>window.show(a)', approval)
            expect(page.get_by_text('Result ' + approval, exact=True)).to_be_visible()
            page.get_by_role('tab', name='下一步').click()
            page.get_by_role('button', name='过程异常记录', exact=True).click()

        open_run('A')
        section = page.get_by_role('region', name='过程异常记录', exact=True)
        add = section.get_by_role('button', name='新增过程记录')
        if scenario == 'missing-attempt':
            expect(section.get_by_text('未绑定本页运行，不能追加记录。')).to_be_visible()
            expect(add).to_have_count(0)
            assert calls == []
        else:
            page.wait_for_function('typeof window.releaseA === "function"')
            open_run('B')
            add.click()
            fieldset = section.locator('fieldset')
            expect(fieldset).to_contain_text('attempt-B')
            page.evaluate('''async ()=>{window.releaseA();
                await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}''')
            assert page.evaluate('window.deliveredA') == 'attempt-A'
            for value in ('attempt-B', 'version-B', 'evidence-B'):
                expect(fieldset).to_contain_text(value)
            for value in ('attempt-A', 'version-A', 'evidence-A'):
                expect(section).not_to_contain_text(value)
            expect(section.get_by_role('alert')).to_have_count(0)
            assert calls == ['A', 'B']
        assert unexpected == []
