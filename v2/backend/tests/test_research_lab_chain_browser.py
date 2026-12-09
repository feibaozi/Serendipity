import subprocess
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
import pytest


@pytest.mark.parametrize('observed',[False,True])
def test_chain_panel_explicit_actions_and_unknown_block(observed):
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5187','--strictPort'],
        cwd=frontend,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated Vite failed')
            try:urlopen('http://127.0.0.1:5187',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page(viewport=dict(width=1200,height=1000))
            state=dict(scope_hash='a'*64,chain=None);writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def api(route):
                if route.request.method=='POST':
                    op=route.request.url.rsplit('/',1)[1];body=route.request.post_data_json
                    writes.append(op)
                    if op=='chain':
                        assert body['limits']['model_calls']==(None if observed else 2)
                        assert body['limits']['compute_attempts']==1
                        state['chain']=dict(state='active',effective_state='active',reason=None,state_hash='b'*64,
                            limits=body['limits'],expires_at=2e9,resume_blockers=['not_stopped'],history=[],
                            usage=dict(model_calls=1,tokens=15,cost_micros=25,compute_attempts=0,rounds=1,
                                       unknown=False,compute_start_records=0))
                        if observed:state['chain']['team_authorization']='f'*64
                    elif op=='stop':
                        state['chain'].update(state='stopped',effective_state='stopped',reason='user_stop',
                                              state_hash='c'*64,resume_blockers=[])
                    elif op=='resume':
                        state['chain'].update(state='active',effective_state='active',reason=None,
                                              state_hash='d'*64,resume_blockers=['not_stopped'])
                    else:raise AssertionError('unexpected write')
                route.fulfill(json=state)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__chain',lambda r:r.fulfill(content_type='text/html',body="""
                <meta charset="utf-8"><div id="root"></div><script type="module">
                import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
                window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
                const {default:React}=await import('/node_modules/.vite/deps/react.js');
                const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
                const {default:Panel}=await import('/src/pages/ResearchChainPanel.tsx');
                DOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,{project:'fixed',epoch:0}));
                </script>"""))
            page.goto('http://127.0.0.1:5187/__chain')
            create=page.get_by_role('button',name='登记整轮额度（不启动）')
            create.wait_for();assert create.is_disabled()
            fields=[('计算预留名额','1'),('有效分钟','10')]
            if observed:
                page.get_by_role('checkbox',name='团队 DeepSeek 用量仅观测').check()
                assert not page.get_by_label('模型调用次数',exact=True).count()
            else:
                fields.extend([('模型调用次数','2'),('累计Token','20000'),('费用上限（元）','0.05'),('最多轮数','2')])
            for label,value in fields:
                page.get_by_label(label,exact=True).fill(value)
            page.get_by_role('checkbox',name='我确认团队用量观测' if observed else '我确认本课题整轮上限与期限',exact=False).check()
            create.evaluate('(e)=>{e.click();e.click()}')
            stop=page.get_by_role('button',name='停止研究链',exact=True)
            stop.wait_for();assert stop.is_disabled()
            if observed:assert page.get_by_role('cell',name='仅观测',exact=True).count()==4
            page.get_by_label('停止说明',exact=True).fill('Fixed pause')
            page.get_by_role('checkbox',name='我确认停止后不再接纳新动作',exact=False).check()
            stop.evaluate('(e)=>{e.click();e.click()}')
            resume=page.get_by_role('button',name='恢复研究链（不执行）')
            resume.wait_for();assert resume.is_disabled()
            page.get_by_label('恢复说明',exact=True).fill('Keep original remaining limits')
            page.get_by_role('checkbox',name='我确认按原剩余额度恢复',exact=False).check()
            resume.evaluate('(e)=>{e.click();e.click()}')
            stop.wait_for()
            assert state['chain']['usage']['cost_micros']==25
            page.reload();stop.wait_for()
            state['chain'].update(state='stopped',effective_state='stopped',reason='unknown_consumption',
                                  state_hash='e'*64,resume_blockers=['unknown_consumption'])
            state['chain']['usage']['unknown']=True
            page.get_by_role('button',name='只读刷新研究链').click()
            page.get_by_text('部分模型用量未知' if observed else '存在未知消耗，保留预留，不可恢复',exact=False).wait_for()
            assert page.get_by_role('button',name='恢复研究链（不执行）').is_disabled()
            assert writes==['chain','stop','resume'] and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
