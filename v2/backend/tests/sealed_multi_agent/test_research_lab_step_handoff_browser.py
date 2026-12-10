from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright


def test_single_step_navigation_and_candidate_preview():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1',
        '--port','5194','--strictPort'],cwd=frontend,stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated vite failed')
            try:urllib.request.urlopen('http://127.0.0.1:5194',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page();errors=[];writes=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            state={};mode='existing_result'
            def api(route):
                if route.request.url.endswith('/scope/form'):
                    route.fulfill(json=dict(targets=[],sources=[],original_dataset_id='d',valid=False,review=None,
                        budget=dict(chain_id=None,limits=dict(rounds=0),state='unbound')))
                    return
                if route.request.url.endswith('/candidate-sources'):
                    route.fulfill(json=dict(items=[dict(dataset_id='dataset',source_hash='s',symbols=['000001'],start='start',end='end')]))
                    return
                if route.request.method=='POST':
                    writes.append(route.request.url)
                    assert route.request.url.endswith('/step-handoffs')
                    target=state['options'][0]
                    candidate=dict(candidate_hash='f'*64,question='New bounded question',method_candidate='daily_volume_association_v1') if mode=='candidate_review' else None
                    state['handoffs']=[dict(current=True,record=dict(record_hash='r',decision_hash='d'*64,
                        target=target,candidate_preview=candidate,operator='fixture',at='2026-11-19',
                        destination=dict(kind=mode,project_id='p',question='Which scope?')))]
                route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__step_test',lambda r:r.fulfill(content_type='text/html',body='''
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;
              window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:ReactDOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Panel}=await import('/src/pages/ResearchStepHandoff.tsx');
              window.evidenceOpens=0;
              ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{
                path:'projects/p/runs/a/followup/proposals',revision:0,onEvidence:()=>{window.evidenceOpens++}}));
              </script>'''))
            for mode,kind in [('existing_result','review_evidence'),('manual_dialogue','clarify'),('candidate_review','new_experiment')]:
                state.clear();state.update(preview=dict(decision_hash='d'*64),scope_status=dict(valid=True),handoffs=[],options=[dict(target_hash='b'*64,
                    action_index=0,request_hash='a'*64,handoff_hash='h'*64,action=dict(kind=kind,target_question='Selected question'))])
                before=len(writes)
                page.goto('http://127.0.0.1:5194/__step_test')
                page.get_by_label('选择本次动作').select_option('b'*64)
                button=page.get_by_role('button',name='确认单步交接');assert button.is_disabled()
                page.get_by_role('checkbox').check()
                button.evaluate('(el)=>{el.click();el.click()}')
                page.get_by_text('当前交接',exact=False).wait_for()
                assert len(writes)==before+1
                if mode=='existing_result':
                    assert page.evaluate('window.evidenceOpens')==0
                    page.get_by_role('button',name='打开已有结构化结果').click()
                    assert page.evaluate('window.evidenceOpens')==1
                elif mode=='manual_dialogue':
                    assert page.get_by_role('link',name='进入原课题人工澄清').get_attribute('href')=='/?tool=research-lab&project=p'
                    assert page.get_by_role('textbox').count()==0
                else:
                    page.get_by_label('候选登记数据').wait_for()
                    assert page.get_by_role('button',name='登记独立候选课题').is_disabled()
                    assert page.get_by_role('button',name='预览新研究候选').count()==0
                page.reload();page.get_by_text('当前交接',exact=False).wait_for()
                assert len(writes)==before+1
            state['handoffs'][0]['current']=False
            page.reload();page.get_by_text('历史交接，须重新审阅',exact=False).wait_for()
            assert page.get_by_role('button',name='登记独立候选课题').count()==0
            before=len(writes)
            state.update(options=[],handoffs=[],scope_status=dict(valid=False))
            page.reload()
            page.get_by_text('研究范围尚未确认或已变化；确认范围不等于批准研究。',exact=True).wait_for()
            assert page.get_by_role('button',name='确认单步交接').count()==0
            assert len(writes)==before
            assert not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
