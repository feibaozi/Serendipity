import json
from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright


def test_context_review_browser():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1',
        '--port','5191','--strictPort'],cwd=frontend,stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated vite failed')
            try:urllib.request.urlopen('http://127.0.0.1:5191',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page();errors=[];writes=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            state=dict(supported=True,valid=False,review=None,external_allowed=False)
            def api(route):
                req=route.request
                if req.method=='GET':route.fulfill(json=state);return
                body=req.post_data_json;operation=req.url.rsplit('/',1)[1];writes.append(operation)
                if operation=='preview':
                    route.fulfill(json=dict(document=dict(question=body['question'],context_hash='a'*64,
                        original_question='原研究问题',projection=dict(sample_count=6),
                        limitations=['探索性'],subject_mapping={'000001':'S1'}),previous_context_hash=None))
                else:
                    state.update(valid=True,review=dict(question=body['question'],context_hash='a'*64,
                        original_question='原研究问题',projection={},limitations=[],subject_mapping={},confirmed_by='tester'))
                    route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__context_test',lambda r:r.fulfill(content_type='text/html',body='''
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';
              RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
              window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:ReactDOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Panel}=await import('/src/pages/ResearchProposalContext.tsx');
              ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{
                path:'projects/p/runs/ap/followup/proposals',onConfirmed:()=>{}}));
              </script>'''))
            page.goto('http://127.0.0.1:5191/__context_test')
            field=page.get_by_role('textbox',name='新增研究问题');field.fill('先复核已有覆盖')
            preview=page.get_by_role('button',name='审阅问题与已有证据')
            preview.evaluate('(el)=>{el.click();el.click()}')
            confirm=page.get_by_role('button',name='确认后续问题');confirm.wait_for()
            assert confirm.is_disabled() and writes==['preview']
            field.fill('换一个问题')
            assert confirm.count()==0
            preview.click();confirm.wait_for();page.get_by_role('checkbox').check()
            confirm.evaluate('(el)=>{el.click();el.click()}')
            page.get_by_text('当前问题已确认',exact=False).wait_for()
            assert writes==['preview','preview','confirm']
            page.reload();page.get_by_text('当前问题已确认',exact=False).wait_for()
            assert writes==['preview','preview','confirm']
            state['valid']=False
            page.reload();page.get_by_text('旧确认已失效',exact=False).wait_for()
            assert not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
