from pathlib import Path
import subprocess
import time
import urllib.request
from playwright.sync_api import sync_playwright


def test_round_preview_only_reads():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1',
        '--port','5193','--strictPort'],cwd=frontend,stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated vite failed')
            try:urllib.request.urlopen('http://127.0.0.1:5193',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page();requests=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            state=dict(decision='stop_no_pending_actions',round_stop_preview=True,input_hash='a',decision_hash='b',
                budget=dict(state='expired',unknown=False,chain_id='chain',remaining=dict(model_calls=0,
                    tokens=0,cost_micros=0,compute_attempts=0,rounds=0)),
                actions=[dict(action_key='key',question='Check stored counts',processing_status='completed',
                    question_resolution='insufficient_evidence',remaining_question='覆盖仍未知',
                    recommendation='already_handled',blockers=[])],
                unresolved_questions=[dict(action_key='key',question_resolution='insufficient_evidence',remaining_question='覆盖仍未知')])
            def api(route):
                requests.append(route.request.method)
                assert route.request.method=='GET'
                route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__round_test',lambda r:r.fulfill(content_type='text/html',body='''
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
              window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:ReactDOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Panel}=await import('/src/pages/ResearchRoundPreview.tsx');
              ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{
                path:'projects/p/runs/ap/followup/proposals',revision:0}));
              </script>'''))
            page.goto('http://127.0.0.1:5193/__round_test')
            page.get_by_text('本轮无待处理动作，可停止',exact=True).wait_for()
            page.get_by_text('停止的是本轮动作；不表示研究问题已解决或假设被否定。').wait_for()
            page.get_by_text('证据不足：覆盖仍未知').wait_for()
            assert page.get_by_role('button').count()==0
            state.update(decision='read_existing_evidence',round_stop_preview=False)
            page.reload();page.get_by_text('可继续阅读已有证据',exact=True).wait_for()
            assert all(method=='GET' for method in requests) and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
