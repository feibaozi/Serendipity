"""Isolated component browser check; no backend or model connection."""
import json
from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright


def test_proposal_live_controls_browser():
    frontend = Path(__file__).resolve().parents[2] / 'frontend'
    server = subprocess.Popen(['node', 'node_modules/vite/bin/vite.js', '--host', '127.0.0.1',
                               '--port', '5187', '--strictPort'], cwd=frontend,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:
                raise AssertionError('isolated vite failed')
            try:
                urllib.request.urlopen('http://127.0.0.1:5187', timeout=1).close()
                break
            except OSError:
                time.sleep(.2)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.on('pageerror', lambda error: print(str(error)))
            page.on('console', lambda message: print(message.text) if message.type == 'error' else None)
            state = dict(attempt_id='a',preview=dict(request_hash='a'*64,model='fixture',endpoint='isolated',
                mode=None,budget_ceiling_micros=50000,messages=[]),receipts=[],
                dispatch=dict(enabled=False,grant_id=None,status='unconfirmed'),
                live_dispatch=dict(enabled=True,permit_id=None,permission='missing',grant_id=None,status='unconfirmed'))
            writes = []
            def api(route):
                if route.request.url.endswith('/chain'):
                    route.fulfill(json=dict(chain=None,scope_hash='f'*64))
                    return
                method = route.request.method
                if method == 'POST':
                    operation = route.request.url.rsplit('/',1)[1]
                    writes.append(operation)
                    if operation == 'permit':
                        state['live_dispatch'].update(permit_id='permit',permission='active')
                    elif operation == 'revoke':
                        state['live_dispatch']['permission']='revoked'
                    else:
                        state['live_dispatch'].update(grant_id='grant',status='confirmed' if operation=='confirm' else 'unknown')
                route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**', api)
            page.route('**/__proposal_isolated', lambda r:r.fulfill(content_type='text/html',body="""
                <meta charset="utf-8"><div id="root"></div><script type="module">
                import RefreshRuntime from '/@react-refresh';
                RefreshRuntime.injectIntoGlobalHook(window);
                window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
                window.__vite_plugin_react_preamble_installed__=true;
                    const {default:React}=await import('/node_modules/.vite/deps/react.js');
                    const {default:ReactDOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
                const {default:Panel}=await import('/src/pages/ResearchProposalPanel.tsx');
                    ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{
                  path:'projects/fixture/runs/run/followup/proposals',attempt:'a',onEvidence:()=>{}}));
                </script>"""))
            page.goto('http://127.0.0.1:5187/__proposal_isolated')
            permit = page.get_by_role('button',name='仅允许外发这份预览')
            permit.wait_for()
            assert page.get_by_role('button',name='确认本包费用上限').is_disabled()
            assert page.get_by_role('button',name='发送已许可单包一次').is_disabled()
            permit.evaluate('(el)=>{el.click();el.click()}')
            page.wait_for_function("document.body.innerText.includes('本包许可有效')")
            assert writes == ['permit']
            page.reload()
            confirm = page.get_by_role('button',name='确认本包费用上限')
            confirm.wait_for()
            confirm.evaluate('(el)=>{el.click();el.click()}')
            page.wait_for_function("document.body.innerText.includes('confirmed')")
            assert writes == ['permit','confirm']
            page.reload()
            page.get_by_role('button',name='发送已许可单包一次').wait_for()
            assert page.get_by_role('button',name='确认本包费用上限').is_disabled()
            page.get_by_role('button',name='发送已许可单包一次').evaluate('(el)=>{el.click();el.click()}')
            page.get_by_text('发送结果未知，保留预留，不自动重发。').wait_for()
            page.reload()
            page.get_by_text('发送结果未知，保留预留，不自动重发。').wait_for()
            assert page.get_by_role('button',name='发送已许可单包一次').is_disabled()
            page.get_by_role('button',name='撤销本包外发许可').click()
            page.wait_for_function("document.body.innerText.includes('revoked')")
            assert writes == ['permit','confirm','send','revoke']
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
