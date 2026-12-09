import subprocess
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright


def test_source_change_confirmation_browser():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5187','--strictPort'],
        cwd=frontend,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated Vite failed')
            try:urlopen('http://127.0.0.1:5187',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page(viewport=dict(width=1200,height=900))
            old=dict(dataset_id='old',source_hash='a'*64,symbols=['X'],start='2025-01-01',end='2025-01-31',
                     volume_unit='lot',adjustment='close_times_factor',available_time='unknown')
            new=dict(old,dataset_id='new',source_hash='b'*64,symbols=['Y'])
            preview=dict(preview_hash='c'*64,old=old,new=new,old_source_drifted=False)
            data=dict(candidate=dict(candidate_hash='d'*64,question='Isolated description.',
                method_candidate='daily_metric_description_v1'),dataset_id='old',source_hash='a'*64,source_changes=[])
            writes=[];errors=[]
            page.on('pageerror',lambda e:(errors.append(str(e)),print(str(e))))
            def api(route):
                path=route.request.url.rsplit('/',1)[1]
                if route.request.method=='POST':
                    writes.append(path)
                    if path=='candidate-source-preview':result=preview
                    elif path=='candidate-source':
                        assert route.request.post_data_json['preview_hash']=='c'*64
                        data.update(dataset_id='new',source_hash='b'*64,source_changes=[dict(
                            epoch_after=2,changed_at='2026-11-18',changed_by='fixture',preview=preview)])
                        result=dict(epoch=2,approved=False,execution_started=False)
                    else:raise AssertionError('unexpected write '+path)
                else:result=dict(items=[old,new]) if path=='candidate-sources' else data
                route.fulfill(json=result)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__source',lambda r:r.fulfill(content_type='text/html',body="""
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const C=await import('/src/pages/ResearchCandidate.tsx');
              const root=DOM.createRoot(document.getElementById('root'));let epoch=1;
              function render(){root.render(React.createElement(C.CandidateParameters,
                {project:'fixture',epoch,onChanged:()=>{epoch++;render();}}));}
              render();
              </script>"""))
            page.goto('http://127.0.0.1:5187/__source')
            page.get_by_label('均量窗口（交易日）').fill('20')
            page.get_by_role('checkbox',name='X',exact=True).check()
            page.get_by_label('候选新来源').select_option('new')
            page.get_by_role('button',name='审阅换源影响').click()
            confirm=page.get_by_role('button',name='确认换源（不启动）')
            confirm.wait_for();assert confirm.is_disabled()
            assert page.get_by_text('换源将清空当前参数和计划',exact=False).is_visible()
            page.get_by_role('checkbox',name='我已审阅新旧来源并确认上述失效影响').check()
            confirm.evaluate('(e)=>{e.click();e.click()}')
            page.get_by_role('checkbox',name='Y',exact=True).wait_for()
            assert page.get_by_label('均量窗口（交易日）').input_value()==''
            assert not page.get_by_role('checkbox',name='Y',exact=True).is_checked()
            assert page.get_by_role('button',name='保存人工参数（不批准）').is_disabled()
            page.get_by_text('换源记录（1）',exact=True).click()
            assert page.get_by_text('old → new',exact=False).is_visible()
            assert writes==['candidate-source-preview','candidate-source'] and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
