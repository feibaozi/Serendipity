"""Team compute counters are observations, not old total ceilings."""
from pathlib import Path
import subprocess,time,urllib.request
from playwright.sync_api import sync_playwright,expect


def test_team_plan_compute_counts_keep_initial_registration_without_implying_exhaustion():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5192','--strictPort'],cwd=frontend,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:urllib.request.urlopen('http://127.0.0.1:5192',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page();team=True;methods=[]
            def api(route):
                methods.append(route.request.method);assert route.request.method=='GET'
                chain=dict(state='active',effective_state='active',reason=None,state_hash='h',expires_at=2000000000,resume_blockers=[],history=[],
                    limits=dict(model_calls=None,tokens=None,cost_micros=None,compute_attempts=0,rounds=None),
                    usage=dict(model_calls=2,tokens=100,cost_micros=0,compute_attempts=1,rounds=1,unknown=False,compute_start_records=1))
                if team:chain['team_authorization']='authorized-team'
                else:chain['limits'].update(model_calls=3,tokens=1000,cost_micros=100,rounds=2)
                route.fulfill(json=dict(scope_hash='h',chain=chain))
            page.route('**/api/v2/**',api)
            page.route('**/__chain',lambda route:route.fulfill(content_type='text/html',body='''
            <meta charset=utf-8><div id=root></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Panel}=await import('/src/pages/ResearchChainPanel.tsx');const root=D.createRoot(document.querySelector('#root'));
            window.show=key=>root.render(R.createElement(Panel,{key,project:'project',epoch:0}));</script>'''))
            page.goto('http://127.0.0.1:5192/__chain');page.wait_for_function('!!window.show')
            page.evaluate('window.show("team")')
            row=page.get_by_role('row').filter(has=page.get_by_role('rowheader',name='计算预留 / 启动',exact=True))
            expect(row).to_contain_text('1 次预留 / 1 次启动')
            expect(row).to_contain_text('按具体计划批准并明确启动；初始预留 0（留档）')
            expect(page.get_by_role('columnheader',name='整轮上限',exact=True)).to_have_count(0)
            team=False;page.evaluate('window.show("legacy")')
            expect(page.get_by_role('columnheader',name='整轮上限',exact=True)).to_be_visible()
            legacy=page.get_by_role('row').filter(has=page.get_by_role('rowheader',name='计算预留',exact=True))
            expect(legacy.get_by_role('cell').nth(0)).to_have_text('1')
            expect(legacy.get_by_role('cell').nth(1)).to_have_text('0')
            assert set(methods)=={'GET'}
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
