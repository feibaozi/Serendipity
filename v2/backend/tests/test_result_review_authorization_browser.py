"""Fixed HTTP UI: authorize an existing result only, no compute/approval APIs."""
from pathlib import Path
import subprocess,time,urllib.request
from playwright.sync_api import sync_playwright,expect


def test_delivered_result_review_authorization_uses_original_run_and_never_retries():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5193','--strictPort'],cwd=frontend,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:urllib.request.urlopen('http://127.0.0.1:5193',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page()
            original='1'*64;program='2'*64
            mode='success';released=False;posts=[];paths=[]
            def authorization():return dict(released=released,can_authorize=not released and mode not in ('expired','stopped-released'),
                handoff_state='pending' if released else 'unavailable',release_hash='3'*64 if released else None,
                blocked_reason='result_review_chain_expired' if mode=='expired' else 'result_review_chain_user_stop' if mode=='stopped-released' else None)
            def api(route):
                nonlocal released
                request=route.request;paths.append(request.url)
                assert '/plan' not in request.url and '/start' not in request.url and '/plan-confirmations' not in request.url
                assert request.url.endswith('/team-result-review')
                if request.method=='POST':
                    posts.append(request.post_data_json)
                    if mode=='conflict':return route.fulfill(status=409,json=dict(detail='result_review_scope_conflict'))
                    if mode=='network':released=True;return route.abort()
                    released=True
                    return route.fulfill(status=201,json=dict(project_id='project',approval_id=mode,attempt_id='attempt',plan_hash=original,created=True,authorization=authorization()))
                assert request.method=='GET'
                return route.fulfill(json=dict(project_id='project',approval_id=mode,attempt_id='attempt',plan_hash=original,
                    state='pending' if released else 'unavailable',reason='Waiting.' if released else 'Not authorized.',roles=[],summary=None,authorization=authorization()))
            page.route('**/api/v2/**',api)
            page.route('**/__review',lambda route:route.fulfill(content_type='text/html',body='''
            <meta charset=utf-8><div id=root></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
            window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Review}=await import('/src/pages/ResearchTeamResultReview.tsx');const root=D.createRoot(document.querySelector('#root'));
            window.show=detail=>root.render(R.createElement(Review,{key:detail.provenance.approval_id,project:'project',approval:detail.provenance.approval_id,
                attempt:'attempt',plan:detail.provenance.plan_hash,detail}));</script>'''))
            page.goto('http://127.0.0.1:5193/__review');page.wait_for_function('!!window.show')
            def show():
                detail=dict(dataset=dict(method='registered_table_program_v1'),result=dict(program_hash=program,
                    output=dict(columns=[dict(name='derived_value',dtype='number',meaning='Declared output')],rows=10)),
                    provenance=dict(project_id='project',approval_id=mode,attempt_id='attempt',plan_hash=original))
                if mode=='missing':detail['result']={}
                page.evaluate('detail=>window.show(detail)',detail)
            for selected in ('success','conflict','network','already','missing','expired','stopped-released'):
                mode=selected;released=mode in ('already','stopped-released');posts.clear();show()
                if mode in ('expired','stopped-released'):
                    expect(page.get_by_text('研究链已到期' if mode=='expired' else '研究链已停止',exact=False)).to_be_visible()
                    expect(page.get_by_role('button',name='授权结果复核',exact=True)).to_have_count(0)
                    if released:expect(page.get_by_text('原授权范围仍保留，不续期、不重授。',exact=False)).to_be_visible()
                    else:expect(page.get_by_text('未新增授权，不自动恢复或调用模型。',exact=False)).to_be_visible()
                    assert posts==[];continue
                if mode=='already':
                    expect(page.get_by_text('本次原运行已有复核授权，仅跟踪原复核进度，不再次派发。',exact=False)).to_be_visible()
                    expect(page.get_by_role('button',name='授权结果复核',exact=True)).to_have_count(0)
                    assert posts==[];continue
                if mode=='missing':
                    expect(page.get_by_text('原运行结果缺少匹配的计划、程序指纹或输出列信息',exact=False)).to_be_visible()
                    expect(page.get_by_role('button',name='授权结果复核',exact=True)).to_have_count(0)
                    assert posts==[];continue
                button=page.get_by_role('button',name='授权结果复核',exact=True)
                expect(button).to_be_disabled();assert posts==[]
                column=page.get_by_role('checkbox',name='允许复核列 derived_value',exact=True)
                limit=page.get_by_label('允许外发的结果行上限',exact=True)
                consent=page.get_by_role('checkbox',name='我明确允许选中的派生结果在所填行上限内用于模型复核，不授权重新计算',exact=True)
                expect(column).not_to_be_checked();expect(limit).to_have_value('');expect(consent).not_to_be_checked()
                column.check();limit.fill('-1');expect(consent).to_be_disabled()
                limit.fill('9');expect(consent).to_be_disabled()
                limit.fill('10');consent.check();expect(button).to_be_enabled()
                button.evaluate('(button)=>{button.click();button.click();}')
                if mode=='conflict':
                    expect(page.get_by_role('alert')).to_contain_text('不会自动重发授权')
                    expect(limit).to_have_value('10');expect(column).to_be_checked()
                    expect(button).to_be_disabled()
                else:
                    expect(page.get_by_text('本次原运行已有复核授权，仅跟踪原复核进度，不再次派发。',exact=False)).to_be_visible()
                assert len(posts)==1
                assert posts[0]==dict(confirm_projection=True,confirm_table_projection=True,allow_ref_correction=False,
                    plan_hash=original,program_hash=program,table_columns=['derived_value'],table_row_limit=10,max_calls=None,max_tokens=None,max_cost_micros=None)
                page.get_by_role('button',name='只读刷新复核状态',exact=True).click()
                if mode=='conflict':
                    expect(page.get_by_role('button',name='授权结果复核',exact=True)).to_be_disabled()
                    expect(consent).not_to_be_checked()
                    expect(column).to_be_enabled()
                else:expect(page.get_by_text('本次原运行已有复核授权',exact=False)).to_be_visible()
                assert len(posts)==1
            assert all('/team-result-review' in path for path in paths)
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
