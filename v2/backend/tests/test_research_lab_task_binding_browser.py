import subprocess
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import expect,sync_playwright


def test_task_binding_explicit_round_locked_permit_and_start():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5187','--strictPort'],
        cwd=frontend,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated Vite failed')
            try:urlopen('http://127.0.0.1:5187',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page(viewport=dict(width=1280,height=1000))
            chain=dict(chain_id='a'*32,effective_state='active',limits=dict(rounds=2),usage=dict(unknown=False))
            panel=dict(attempt_id='attempt',preview=dict(request_hash='c'*64,handoff_hash='d'*64,
                model='fixed',endpoint='isolated',mode=None,budget_ceiling_micros=50000,messages=[]),
                dispatch=dict(enabled=False,grant_id=None,status='unconfirmed'),
                live_dispatch=dict(enabled=True,permit_id=None,permission='missing',grant_id=None,
                    status='unconfirmed',permit_binding=None,grant_binding=None),receipts=[])
            runs=dict(items=[],active_approval_id='b'*32,can_start=True,reasons=[])
            writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def api(route):
                name=route.request.url.rsplit('/',1)[1]
                if route.request.method=='POST':
                    body=route.request.post_data_json;writes.append((name,body))
                    assert body['chain_id']=='a'*32
                    if name in ('permit','confirm','send'):
                        assert body['round_number']==2
                        binding=dict(chain_id=body['chain_id'],round_number=body['round_number'])
                        if name=='permit':panel['live_dispatch'].update(permit_id='permit',permission='active',permit_binding=binding)
                        elif name=='confirm':panel['live_dispatch'].update(grant_id='grant',status='confirmed',grant_binding=binding)
                        else:panel['live_dispatch']['status']='returned'
                        response=panel
                    elif name=='start':
                        assert body['round_number']==1
                        record=dict(approval_id='b'*32,status='cancelled',plan_hash='e'*64,receipt=None,
                            chain_binding=dict(chain_id='a'*32,round_number=1))
                        runs.update(items=[record],can_start=False);response=record
                    else:raise AssertionError('unexpected write')
                elif name=='chain':response=dict(chain=chain,scope_hash='f'*64)
                elif name=='runs':response=runs
                elif name=='proposals':response=panel
                else:raise AssertionError('unexpected GET '+name)
                route.fulfill(json=response)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__task*',lambda r:r.fulfill(content_type='text/html',body="""
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const run=location.search.includes('run');
              const {default:Component}=await import(run?'/src/pages/ResearchRun.tsx':'/src/pages/ResearchProposalPanel.tsx');
              DOM.createRoot(document.getElementById('root')).render(React.createElement(Component,run?
                {project:'project',revision:0,disabled:false,onBusy:()=>{},onState:()=>{}}:
                {path:'projects/project/runs/run/followup/proposals',attempt:'attempt',onEvidence:()=>{}}));
              </script>"""))
            page.goto('http://127.0.0.1:5187/__task')
            permit=page.get_by_role('button',name='仅允许外发这份预览')
            permit.wait_for();assert permit.is_disabled()
            assert page.get_by_label('本次显式轮次',exact=True).input_value()==''
            page.get_by_label('本次显式轮次',exact=True).fill('2')
            permit.evaluate('(e)=>{e.click();e.click()}')
            confirm=page.get_by_role('button',name='确认本包费用上限');confirm.wait_for()
            confirm.evaluate('(e)=>{e.click();e.click()}')
            send=page.get_by_role('button',name='发送已许可单包一次');send.wait_for()
            send.evaluate('(e)=>{e.click();e.click()}')
            page.wait_for_function("document.body.innerText.includes('returned')")
            page.reload()
            page.get_by_text('已保存绑定：',exact=False).wait_for()
            assert not page.get_by_label('本次显式轮次',exact=True).count()
            page.goto('http://127.0.0.1:5187/__task?run')
            start=page.get_by_role('button',name='启动研究',exact=True)
            start.wait_for();assert start.is_disabled()
            page.get_by_label('本次显式轮次',exact=True).fill('1')
            page.get_by_role('checkbox',name='我确认现在启动本批准的研究计算',exact=False).check()
            start.evaluate('(e)=>{e.click();e.click()}')
            page.get_by_text('本次执行已取消，未形成研究结论。',exact=True).wait_for()
            assert [x[0] for x in writes]==['permit','confirm','send','start']
            chain.update(effective_state='stopped');chain['usage']['unknown']=True
            page.reload()
            page.get_by_text('消耗待核清',exact=False).wait_for()
            assert page.get_by_role('button',name='启动研究',exact=True).is_disabled()
            assert not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)


def test_candidate_start_blockers_and_confirmed_round():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    base='http://127.0.0.1:5196'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5196','--strictPort'],
        cwd=frontend,creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated Vite failed')
            try:urlopen(base,timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch()
            page=browser.new_page()
            binding=dict(chain_id='a'*32,round_number=2)
            chain=dict(chain_id=binding['chain_id'],effective_state='active',limits=dict(rounds=3),usage=dict(unknown=False))
            runs=dict(items=[],active_approval_id='b'*32,can_start=False,reasons=[],
                      candidate_start_binding=binding,start_blocker='handoff_missing')
            writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def api(route):
                if route.request.method!='GET':
                    writes.append(route.request.method);route.abort();return
                endpoint=route.request.url.rsplit('/',1)[1]
                route.fulfill(json={'chain':chain} if endpoint=='chain' else runs)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__start-hints',lambda r:r.fulfill(content_type='text/html',body="""
                <meta charset="utf-8"><div id="root"></div><script type="module">
                import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
                window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
                const {default:React}=await import('/node_modules/.vite/deps/react.js');
                const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
                const {default:Run}=await import('/src/pages/ResearchRun.tsx');
                DOM.createRoot(document.getElementById('root')).render(React.createElement(Run,
                    {project:'candidate',revision:0,disabled:false,onBusy:()=>{},onState:()=>{}}));
                </script>"""))
            page.goto(base+'/__start-hints')
            start=page.get_by_role('button',name='启动研究',exact=True)
            confirm=page.get_by_role('checkbox',name='我确认现在启动本批准的研究计算',exact=False)
            refresh=page.get_by_role('button',name='刷新运行状态')
            for code,message in [('handoff_missing','缺少与当前范围和候选匹配'),
                                 ('already_attempted','同一候选已有尝试'),
                                 ('reservation_unknown','但启动状态未知')]:
                runs['start_blocker']=code
                refresh.click()
                expect(page.get_by_text(message,exact=False)).to_be_visible()
                expect(page.get_by_text('范围确认轮次：2',exact=True)).to_be_visible()
                expect(page.get_by_label('本次显式轮次',exact=True)).to_have_count(0)
                expect(confirm).to_be_disabled()
                expect(start).to_be_disabled()
                start.evaluate('(button)=>button.click()')
                expect(page.get_by_text('当前批准已失效',exact=False)).to_have_count(0)
            runs.update(start_blocker=None,can_start=True)
            refresh.click()
            expect(confirm).to_be_enabled()
            expect(start).to_be_disabled()
            confirm.check()
            expect(start).to_be_enabled()
            refresh.click()
            expect(start).to_be_disabled()
            expect(confirm).not_to_be_checked()
            assert not writes and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
