import subprocess
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright,expect


def test_membership_review_confirm_and_refresh():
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
            limits=dict(model_calls=2,tokens=20000,cost_micros=100000,compute_attempts=1,rounds=2)
            usage=dict(model_calls=1,tokens=15,cost_micros=25,compute_attempts=0,rounds=1,compute_start_records=0,unknown=False)
            preview=dict(chain_id='a'*32,candidate_hash='b'*64,preview_hash='c'*64,question='Fixed candidate only.',
                parent_project_id='parent',dataset_id='synthetic',source_hash='d'*64,expires_at=2e9,limits=limits,usage=usage)
            status=dict(chain=None,scope_hash='e'*64,membership_required=True,parent_chain_id='a'*32)
            writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            def api(route):
                name=route.request.url.rsplit('/',1)[1]
                if route.request.method=='POST':
                    writes.append(name)
                    if name=='membership-preview':response=preview
                    elif name=='membership':
                        body=route.request.post_data_json
                        assert body==dict(chain_id='a'*32,candidate_hash='b'*64,preview_hash='c'*64,confirm_join=True)
                        status.clear();status.update(scope_hash='e'*64,
                            chain=dict(chain_id='a'*32,state='active',effective_state='active',reason=None,
                                state_hash='f'*64,expires_at=2e9,limits=limits,usage=usage,resume_blockers=['not_stopped'],history=[]),
                            membership_review=dict(confirmed_by='fixture',confirmed_at=1.7e9))
                        response=status
                    else:raise AssertionError('unexpected write')
                else:response=status
                route.fulfill(json=response)
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__membership',lambda r:r.fulfill(content_type='text/html',body="""
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Panel}=await import('/src/pages/ResearchChainPanel.tsx');
              DOM.createRoot(document.getElementById('root')).render(React.createElement(Panel,
                {project:'child',epoch:1,onChanged:()=>{window.joinNotifications=(window.joinNotifications||0)+1;}}));
              </script>"""))
            page.goto('http://127.0.0.1:5187/__membership')
            review=page.get_by_role('button',name='审阅加入父链',exact=True)
            review.wait_for()
            assert not page.get_by_role('button',name='登记整轮额度（不启动）',exact=True).count()
            review.evaluate('(e)=>{e.click();e.click()}')
            confirm=page.get_by_role('button',name='确认加入父链（不批准）',exact=True)
            confirm.wait_for();assert confirm.is_disabled()
            assert page.get_by_text('加入不清零额度',exact=False).is_visible()
            page.get_by_role('checkbox',name='我已审阅候选、来源及父链剩余额度，确认加入',exact=True).check()
            expect(confirm).to_be_enabled()
            confirm.evaluate('(e)=>{e.click();e.click()}')
            page.get_by_text('成员已确认：',exact=False).wait_for()
            assert page.evaluate('window.joinNotifications')==1
            assert writes==['membership-preview','membership']
            page.reload()
            page.get_by_text('成员已确认：',exact=False).wait_for()
            assert not page.get_by_role('button',name='审阅加入父链',exact=True).count()
            assert page.get_by_role('row').filter(has_text='费用估价/预留').inner_text().find('0.000025')>=0
            assert status['chain']['expires_at']==2e9 and status['chain']['usage']['model_calls']==1
            assert writes==['membership-preview','membership'] and not errors
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
