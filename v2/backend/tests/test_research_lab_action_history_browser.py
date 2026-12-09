from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright, expect


def test_action_history_browser():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1',
        '--port','5192','--strictPort'],cwd=frontend,stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated vite failed')
            try:urllib.request.urlopen('http://127.0.0.1:5192',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page();errors=[];writes=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            target=dict(request_hash='a'*64,action_index=0,target_hash='b'*64,action_key='c'*64,current=True,
                action=dict(kind='review_evidence',target_question='复核已有样本数'),evidence_refs=['result.json#/groups'])
            state=dict(history_hash='d'*64,targets=[target],entries=[])
            def api(route):
                if route.request.method=='POST':
                    body=route.request.post_data_json;writes.append(body)
                    state['entries'].append(dict(record_hash='e'*64,action_key=target['action_key'],
                        action=target['action'],status=body['status'],question_resolution=body['question_resolution'],
                        note=body['note'],remaining_question=body['remaining_question'],at='2026-11-19',operator='fixture'))
                    state['history_hash']='f'*64
                route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__history_test',lambda r:r.fulfill(content_type='text/html',body='''
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
              window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:ReactDOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Panel}=await import('/src/pages/ResearchActionHistory.tsx');
              ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{
                path:'projects/p/runs/ap/followup/proposals',onRecorded:()=>{}}));
              </script>'''))
            page.goto('http://127.0.0.1:5192/__history_test')
            page.get_by_label('选择提案动作').select_option('b'*64)
            page.get_by_label('处理状态').select_option('completed')
            assert page.get_by_label('问题结论').input_value()=='unresolved'
            page.get_by_label('处理依据').fill('仅核对已有计数，不证明稳定规律。')
            page.get_by_label('剩余问题').fill('覆盖充分性仍未知。')
            page.get_by_label('result.json#/groups',exact=True).check()
            button=page.get_by_role('button',name='保存动作记录')
            assert button.is_disabled()
            page.get_by_label('确认仅记录人工处理结果，不批准或启动研究').check()
            button.evaluate('(el)=>{el.click();el.click()}')
            page.get_by_text('此动作已有终态记录，不重复处理。').wait_for()
            assert len(writes)==1 and writes[0]['question_resolution']=='unresolved'
            page.get_by_text('问题结论：仍未解决').wait_for()
            page.reload();page.get_by_label('选择提案动作').wait_for()
            page.get_by_text('问题结论：仍未解决').wait_for()
            assert len(writes)==1
            target['current']=False
            page.reload();page.get_by_label('选择提案动作').wait_for()
            expect(page.locator('option[value="'+'b'*64+'"]')).to_have_attribute('disabled','')
            assert not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
