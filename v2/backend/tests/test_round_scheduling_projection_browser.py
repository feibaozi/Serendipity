"""Fixed HTTP browser rendering of round progress; no business execution."""
from copy import deepcopy
from pathlib import Path
import subprocess
import time
import urllib.request

from playwright.sync_api import sync_playwright, expect


def test_round_progress_browser_keeps_receipts_review_application_and_late_archive_distinct():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5196','--strictPort'],
        cwd=frontend,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:
                urllib.request.urlopen('http://127.0.0.1:5196',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page()
            task=lambda id,role:dict(task_id=id,role=role,goal='核对元数据',kind='primary',state='returned',description='原交件已保存',responsible='lead',resume_when='等待实审',wait_for=[])
            base=dict(project_id='project',review_version='version',project=dict(state='open',description='课题开放',closure_state='open'),
                tasks=[task('d','data'),task('m','method')],owner_works=[],jobs=[],diagnostics=[],transport=[],attention=[],permission_checkpoints=[],
                authorization=dict(state='active',team_authorization_present=True,description='新发送仍须核权'),research_round=None)
            round=dict(round_id='round',number=1,task_ids=['d','m'],replies=[dict(task_id='d',work_id='dw')],
                published_task_ids=['d','m'],stopped_task_ids=[],resolution_ready=False,resolution_review=None,unreceived_task_ids=['m'],ready_binding=None,review=None,interruption=None,late_replies=[],late_owner_reply_count=0)
            current=deepcopy(base)
            methods=[]
            def api(route):
                methods.append(route.request.method)
                assert route.request.method=='GET'
                route.fulfill(json=current)
            page.route('**/api/v2/**',api)
            page.route('**/__schedule',lambda route:route.fulfill(content_type='text/html',body='''
                <meta charset=utf-8><div id=root></div><script type=module>
                import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
                window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
                const {default:R}=await import('/node_modules/.vite/deps/react.js');
                const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
                const {default:Panel,checkSchedulingStatus}=await import('/src/pages/ResearchTeamScheduling.tsx');
                const root=D.createRoot(document.querySelector('#root'));
                window.show=async()=>{const value=await (await fetch('/api/v2/research-lab/projects/project/team-review/scheduling-status')).json();
                try{checkSchedulingStatus(value,'project','version');root.render(R.createElement(Panel,{value,stageNames:{summary:'统一实审'}}));}
                catch(error){root.render(R.createElement('p',{role:'alert'},String(error)));}};
                </script>'''))
            page.goto('http://127.0.0.1:5196/__schedule')
            page.wait_for_function('!!window.show')
            show=lambda:page.evaluate('window.show()')
            show();expect(page.get_by_text('当前版本尚无已发布研究轮。')).to_be_visible()
            current['research_round']=deepcopy(round)
            show();expect(page.get_by_text('当前应收 2 件 · 已收 1 件 · 缺件 1 件')).to_be_visible()
            expect(page.get_by_text('等待本轮主单交件。尚无统一实审回件。')).to_be_visible()
            current['research_round'].update(replies=[dict(task_id='d',work_id='dw'),dict(task_id='m',work_id='mw')],unreceived_task_ids=[],ready_binding='ready')
            for phase,label in [('returned','实审回件已到，尚未接受'),('accepted','实审已接受，尚未应用'),('applied','实审决定已应用')]:
                current['research_round']['review']=dict(phase=phase,owner_work_id='owner',step_binding='step',result_binding='result',binding='binding')
                show();expect(page.get_by_text('齐件事实已登记。'+label)).to_be_visible()
            current['research_round']=deepcopy(round)
            current['research_round'].update(stopped_task_ids=['m'],resolution_ready=True,resolution_review=dict(phase='applied'))
            show();expect(page.get_by_text('负责人已停止，缺件保留',exact=False)).to_be_visible()
            expect(page.get_by_text('阶段说明：已应用，不代表齐件实审或完整交付。')).to_be_visible()
            expect(page.get_by_text('齐件事实已登记。',exact=False)).to_have_count(0)
            current['research_round']=deepcopy(round)
            current['research_round'].update(interruption=dict(reason='user_stop'),late_replies=[dict(task_id='m',work_id='mw')],late_owner_reply_count=1)
            show();expect(page.get_by_text('晚件已归档，仍不计齐件',exact=False)).to_be_visible()
            expect(page.get_by_text('当前应收 2 件 · 已收 1 件 · 缺件 1 件')).to_be_visible()
            expect(page.get_by_text('已归档晚到主单 1 件 · 晚到负责人回件 1 件')).to_be_visible()
            expect(page.get_by_text('实审决定已应用',exact=False)).to_have_count(0)
            output=Path(__file__).resolve().parents[3]/'_tmp'/'round-collaboration'/'scheduling-browser.png'
            page.screenshot(path=str(output),full_page=True)
            current['review_version']='old'
            show();expect(page.get_by_role('alert')).to_contain_text('当前课题版本不匹配')
            assert methods and set(methods)=={'GET'}
            browser.close()
    finally:
        server.terminate();server.wait(timeout=10)
