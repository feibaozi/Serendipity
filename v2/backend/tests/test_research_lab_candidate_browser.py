import subprocess
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright


def test_candidate_forms_browser():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1',
                             '--port','5187','--strictPort'],cwd=frontend,
        creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated Vite failed')
            try:
                urlopen('http://127.0.0.1:5187',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport=dict(width=1200,height=900))
            candidate=dict(candidate_hash='a'*64,question='Fixed isolated description.',
                           method_candidate='daily_metric_description_v1',parent=dict(project_id='parent',run_locator='run'))
            source=dict(dataset_id='fixture',source_hash='b'*64,symbols=['X'],start='2025-01-01',end='2025-01-31')
            writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def api(route):
                path=route.request.url.rsplit('/',1)[1]
                if route.request.url.endswith('/scope/form'):
                    route.fulfill(json=dict(targets=[],sources=[],original_dataset_id='fixture',valid=True,review=None,
                        budget=dict(chain_id='chain',limits=dict(rounds=1),state='active')))
                    return
                if route.request.method=='POST':
                    writes.append((path,route.request.post_data_json))
                    if path=='candidate-registration':response=dict(project_id='fixture-project')
                    elif path=='candidate-parameters':response=dict(epoch=1,approved=False,execution_started=False)
                    else:raise AssertionError('unexpected write '+path)
                elif path=='candidate-sources':response=dict(items=[source])
                elif path=='candidate':response=dict(candidate=candidate,dataset_id='fixture',source_hash='b'*64,source_changes=[],
                    scope_status=dict(valid=True,binding=dict(scope_record_hash='e'*64),reason=None))
                else:raise AssertionError('unexpected read '+path)
                route.fulfill(json=response)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__candidate*',lambda r:r.fulfill(content_type='text/html',body="""
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
              window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const C=await import('/src/pages/ResearchCandidate.tsx');
              const parameters=location.search.includes('parameters');
              DOM.createRoot(document.getElementById('root')).render(React.createElement(
                parameters?C.CandidateParameters:C.CandidateRegistration,parameters?
                {project:'fixture-project',epoch:0,onChanged:()=>{}}:
                {path:'projects/parent/runs/run/followup/proposals',requestHash:'c'.repeat(64),
                 handoffHash:'d'.repeat(64),index:0,initialCandidate:{candidate_hash:'a'.repeat(64),
                   question:'Fixed isolated description.',method_candidate:'daily_metric_description_v1'}}));
              </script>"""))
            page.goto('http://127.0.0.1:5187/__candidate')
            page.get_by_text('已通过单步交接接受研究原意；候选尚未登记，计划未批准。').wait_for()
            assert not writes
            page.get_by_label('候选登记数据').select_option('fixture')
            page.get_by_role('button',name='登记独立候选课题').evaluate('(e)=>{e.click();e.click()}')
            link=page.get_by_role('link',name='补齐新课题参数')
            link.wait_for()
            assert 'project=fixture-project' in link.get_attribute('href')
            page.goto('http://127.0.0.1:5187/__candidate?parameters')
            save=page.get_by_role('button',name='保存人工参数（不批准）')
            save.wait_for();assert save.is_disabled()
            page.get_by_role('checkbox',name='X',exact=True).check()
            page.get_by_label('均量窗口（交易日）').fill('20')
            page.get_by_role('checkbox',name='我确认上述参数及固定口径',exact=False).check()
            save.evaluate('(e)=>{e.click();e.click()}')
            page.get_by_role('status').wait_for()
            assert [x[0] for x in writes]==['candidate-registration','candidate-parameters']
            assert writes[-1][1]['symbols']==['X'] and writes[-1][1]['horizon_sessions'] is None
            assert save.is_disabled() and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
