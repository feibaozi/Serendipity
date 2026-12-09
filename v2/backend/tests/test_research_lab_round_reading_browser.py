import subprocess
import hashlib
import json
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from test_research_lab_round_reading import AUDITS, frozen
from test_research_lab_dialogue_u2 import env
from test_research_lab_live_result import published


def test_reading_page(published):
    e = published
    detail, states = frozen()
    p = detail['provenance']
    key = (p['project_id'],p['approval_id'])
    preview = states[key]
    frontend = Path(__file__).resolve().parents[2]/'frontend'
    server = subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5197','--strictPort'],
                              cwd=frontend, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:
                urllib.request.urlopen('http://127.0.0.1:5197',timeout=1).close()
                break
            except OSError:
                time.sleep(.1)
        with sync_playwright() as pw, ThreadPoolExecutor(1) as pool:
            browser=pw.chromium.launch()
            page=browser.new_page()
            methods=[]
            mode='normal'
            def api(route):
                req=route.request
                methods.append(req.method)
                path=req.url.split('/research-lab/')[-1]
                if req.method!='GET':
                    return route.abort()
                if path.startswith(f'projects/{e.project}/runs/{e.aid}/'):
                    r=pool.submit(e.client.get,'/'+path).result()
                    return route.fulfill(status=r.status_code,content_type=r.headers['content-type'],body=r.content)
                if path.endswith('/result'):
                    if mode=='missing':return route.fulfill(status=404,body='run unavailable')
                    return route.fulfill(json=detail)
                if path.endswith('/round-preview'):
                    if mode=='error':return route.fulfill(status=503,body='offline')
                    return route.fulfill(json=dict(preview,decision='wait_for_user') if mode=='clarify' else preview)
                return route.fulfill(content_type='text/html',body='Frozen report')
            page.route('**/api/v2/**',api)
            page.route('**/__reading',lambda r:r.fulfill(content_type='text/html',body="""
            <meta charset=utf-8><div id="root"></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
            window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
            window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');
            const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Panel}=await import('/src/pages/ResearchRunResult.tsx');
            const root=D.createRoot(document.querySelector('#root'));
            window.show=([project,approval])=>root.render(R.createElement(Panel,{key:project+approval,project,approval,onClose:()=>{}}));
            const original=window.fetch;window.fetch=async(...args)=>{
              const response=await original(...args);
              if(window.delay && String(args[0]).endsWith('/round-preview')){
                const bytes=await response.arrayBuffer();await new Promise(r=>window.release=r);return new Response(bytes);
              }return response;};
            </script>"""))
            page.goto('http://127.0.0.1:5197/__reading')
            page.wait_for_function('!!window.show')
            show=lambda k:page.evaluate('k=>window.show(k)',list(k))
            tab=lambda name:page.get_by_role('tab',name=name,exact=True)
            show(key)
            tab('本轮审阅').click()
            expect(page.get_by_text('无待处理动作，本轮可停')).to_be_visible()
            expect(page.get_by_text('有效股票日：669',exact=False)).to_be_visible()
            mode='error'
            tab('研究报告').click()
            tab('本轮审阅').click()
            expect(page.get_by_text('建议不可读',exact=False)).to_be_visible()
            tab('结构化结果').click()
            expect(page.get_by_role('heading',name='计算结果')).to_be_visible()
            mode='clarify'
            tab('本轮审阅').click()
            expect(page.get_by_text('待用户澄清或审阅')).to_be_visible()
            tab('来源链').click()
            page.evaluate('window.delay=true')
            tab('本轮审阅').click()
            page.wait_for_function('!!window.release')
            show(('wrong',key[1]))
            expect(page.get_by_role('alert')).to_contain_text('不一致')
            page.evaluate('window.delay=false;window.release()')
            expect(tab('本轮审阅')).to_have_count(0)
            mode='missing'
            show(('empty','no-success'))
            expect(page.get_by_role('alert')).to_be_visible()
            expect(tab('本轮审阅')).to_have_count(0)
            # Last hop uses both actual ASGI read routes against an isolated synthetic run.
            calls=len(e.calls)
            def signature():
                return {p.relative_to(e.ws.root):hashlib.sha256(p.read_bytes()).digest()
                        for p in e.ws.root.rglob('*') if p.is_file()}
            before=signature()
            show((e.project,e.aid))
            tab('本轮审阅').click()
            expect(page.get_by_text('无待处理动作，本轮可停')).to_be_visible()
            assert methods and set(methods)=={'GET'} and len(e.calls)==calls
            assert signature()==before
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_p1_section9_isolated_round_review(monkeypatch):
    description, previews = frozen()
    records = json.loads((AUDITS / '2026-11-17-research-lab-live-result-formal/api.json')
                         .read_text(encoding='utf8'))['requests']
    related = next(r['body'] for r in records if r['method'] == 'GET' and r['status'] == 200
                   and r['url'].endswith('/86098dcc38ed494c9561fcd08c500d89/result'))

    def run_path(detail):
        p = detail['provenance']
        return f"projects/{p['project_id']}/runs/{p['approval_id']}"

    replies = {'projects/no-success/runs': {'items': [], 'reasons': [], 'can_start': False},
               'projects/no-success/chain': {'chain': None}}
    for detail in (description, related):
        p = detail['provenance']
        base = run_path(detail)
        replies[base + '/result'] = detail
        replies[base + '/followup/round-preview'] = previews[p['project_id'], p['approval_id']]
        replies[base + '/followup'] = dict(attempt_id=p['attempt_id'], decision='stop_no_proposals',
                                           actions=[], evidence_refs=[], compute_attempt_budget=0,
                                           external_payloads_allowed=False)
        replies[base + '/followup/proposals'] = dict(attempt_id=p['attempt_id'], receipts=[])
        replies[base + '/followup/context'] = {'supported': False}
        replies[base + '/followup/action-history'] = {'targets': [], 'entries': []}
        replies[base + '/followup/scope/form'] = {
            'valid': False, 'budget': {'state': 'unbound'}, 'targets': [], 'sources': []}
        replies[base + '/followup/step-handoffs'] = {
            'handoffs': [], 'options': [], 'scope_status': {'valid': False},
            'preview': replies[base + '/followup/round-preview']}
        replies[f"projects/{p['project_id']}/chain"] = {'chain': None}

    # Bundle real components in memory. Every browser request ends at the route below.
    harness = """
      import React from 'react';
      import {createRoot} from 'react-dom/client';
      import Run from './src/pages/ResearchRun';
      import Result from './src/pages/ResearchRunResult';
      const root=createRoot(document.querySelector('main'));
      window.show=([project,approval])=>root.render(approval
        ? <Result key={project+approval} project={project} approval={approval} onClose={()=>{}}/>
        : <Run project={project} revision={0} disabled onBusy={()=>{}} onState={()=>{}}/>);
      const fetchOriginal=window.fetch.bind(window);
      window.fetch=async (url,opts)=>{
        const response=await fetchOriginal(url,opts);
        if(!window.hold || !url.endsWith(window.hold)) return response;
        const body=await response.text(); window.hold=null;
        await new Promise(resolve=>window.release=resolve);
        return new Response(body);
      };
    """
    frontend = AUDITS.parents[1] / 'frontend'
    bundle = subprocess.run(['node', '--input-type=module', '-e', """
      import {build,normalizePath} from 'vite';
      import {readFileSync} from 'node:fs';
      import {resolve} from 'node:path';
      const source=readFileSync(0,'utf8'), entry=normalizePath(resolve('qa-entry.tsx'));
      const out=await build({configFile:false,logLevel:'silent',publicDir:false,
        plugins:[{name:'qa-entry',enforce:'pre',resolveId:id=>id.endsWith('qa-entry.tsx')?entry:null,
          load:id=>id.endsWith('qa-entry.tsx')?source:null}],
        define:{'process.env.NODE_ENV':'"production"'},
        build:{write:false,lib:{entry,formats:['iife'],name:'QA'}}});
      process.stdout.write(out[0].output[0].code);
    """], cwd=frontend, input=harness.encode(), stdout=subprocess.PIPE, check=True).stdout
    temp = frontend.parents[1] / '_tmp/lab-lifecycle'
    temp.mkdir(parents=True, exist_ok=True)
    unexpected = []
    origin = 'http://qa.invalid/'
    prefix = origin + 'api/v2/research-lab/'

    def route(request_route):
        req = request_route.request
        if req.method == 'GET':
            if req.url == origin:
                return request_route.fulfill(content_type='text/html', body='<meta charset=utf-8><main></main><script src="/qa.js"></script>')
            if req.url == origin + 'qa.js':
                return request_route.fulfill(content_type='application/javascript', body=bundle)
            if req.url.startswith(prefix):
                path = req.url[len(prefix):]
                if path in replies:
                    return request_route.fulfill(json=replies[path])
                if path.removesuffix('/artifacts/report.html') + '/result' in replies and path.endswith('/artifacts/report.html'):
                    return request_route.fulfill(content_type='text/html', body='Frozen report')
        unexpected.append((req.method, req.url))
        request_route.abort()

    with tempfile.TemporaryDirectory(dir=temp) as work:
        for name in ('TEMP', 'TMP', 'TMPDIR'):
            monkeypatch.setenv(name, work)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(service_workers='block')
            page.context.route('**/*', route)
            page.goto(origin)
            tab = lambda name: page.get_by_role('tab', name=name, exact=True)
            panel = page.get_by_role('tabpanel', name='本轮审阅')

            def show(detail):
                p = detail['provenance']
                page.evaluate('k=>show(k)', [p['project_id'], p['approval_id']])
                expect(page.get_by_text(p['attempt_id'], exact=True)).to_be_visible()

            def release():
                page.wait_for_function('!!window.release')
                page.evaluate("""async()=>{window.release();window.release=null;
                    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));}""")

            page.evaluate("show(['no-success',null])")
            expect(page.get_by_text('尚无启动记录')).to_be_visible()
            expect(page.get_by_role('button', name='查看本次报告')).to_have_count(0)
            expect(tab('本轮审阅')).to_have_count(0)
            page.evaluate("window.hold='/result'")
            p = related['provenance']
            page.evaluate('k=>show(k)', [p['project_id'], p['approval_id']])
            expect(page.get_by_role('status')).to_contain_text('读取已保存结果')
            release()
            expect(page.get_by_text(p['attempt_id'], exact=True)).to_be_visible()
            tab('下一步').click()
            expect(page.get_by_role('heading', name='本轮停止：无需追加动作')).to_be_visible()
            tab('本轮审阅').click()
            old = replies[run_path(related) + '/followup/round-preview']
            question = old['unresolved_questions'][0]['remaining_question']
            expect(panel).to_contain_text(question)
            related_text = panel.inner_text()
            tab('来源链').click()
            page.evaluate("window.hold='/round-preview'")
            tab('本轮审阅').click()
            page.wait_for_function('!!window.release')
            expect(panel.get_by_role('status')).to_contain_text('正在读取建议')
            show(description)
            tab('本轮审阅').click()
            path = run_path(description) + '/followup/round-preview'
            current = replies[path]
            expect(panel).to_contain_text(current['decision_hash'])
            release()
            expect(panel).to_contain_text(current['decision_hash'])
            expect(panel).to_contain_text('有效股票日：669')
            expect(panel).not_to_contain_text(question)
            expect(panel).not_to_contain_text(old['decision_hash'])
            description_text = panel.inner_text()

            # Counterfactual receipt keeps decision unchanged; flags alone must change the labels.
            replies[path] = dict(current, round_stop_preview=False, research_problem_solved=True)
            tab('研究报告').click()
            tab('本轮审阅').click()
            expect(panel).to_contain_text(current['decision_hash'])
            changed_text = panel.inner_text()
            browser.close()
    assert not unexpected, unexpected
    checks = [
        ('关联冻结', related_text, ('动作状态：已完成', '本轮可停：是', '问题结论：未宣称已解决', '用户结项：无结项凭据')),
        ('描述冻结', description_text, ('本轮可停：是', '问题结论：未宣称已解决', '用户结项：无结项凭据')),
        ('字段翻转', changed_text, ('本轮可停：否', '问题结论：已解决（回执）', '用户结项：无结项凭据')),
    ]
    missing = [(case, label) for case, content, labels in checks for label in labels if label not in content]
    assert not missing, missing
