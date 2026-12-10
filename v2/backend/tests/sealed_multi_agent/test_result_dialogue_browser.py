"""Persistent ordinary explanation UI over a fixed original-run HTTP dialogue."""
from pathlib import Path
import re,subprocess,time,urllib.request
from playwright.sync_api import sync_playwright,expect


def test_result_dialogue_persists_two_turns_queries_unknown_and_does_not_plan_or_compute():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5191','--strictPort'],cwd=frontend,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:urllib.request.urlopen('http://127.0.0.1:5191',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page()
            histories={};posts=[];get_count=0;held=[];mode='normal'
            def identity(approval):return dict(project_id='project',approval_id=approval,attempt_id='attempt-'+approval,plan_hash=('1' if approval=='original' else '2')*64)
            def view(approval):
                code={'no-scope':'projection_permission_required','expired':'result_review_chain_expired','stopped':'result_review_chain_user_stop'}.get(approval)
                if mode=='artifact-blocked' and approval=='original':code='result_artifact_changed'
                return dict(**identity(approval),supported=True,available=code is None,
                    code=code,reason='Explicit scope required.' if approval=='no-scope' else '原产物不可核验；原问答保留。' if code=='result_artifact_changed' else code,
                    turns=histories.get(approval,[]),raw_model_response='SECRET_RAW')
            def api(route):
                nonlocal get_count
                request=route.request
                assert request.url.endswith('/dialogue')
                assert all(part not in request.url for part in ('/answers','/plan','/start'))
                approval=request.url.split('/runs/')[1].split('/')[0]
                if request.method=='GET':
                    get_count+=1
                    if approval=='held-new' and mode=='hold':held.append(route);return
                    return route.fulfill(json=view(approval))
                assert request.method=='POST'
                body=request.post_data_json;assert set(body)=={'request_id','question'}
                assert re.fullmatch('[a-f0-9]{32}',body['request_id'])
                assert body['request_id'] not in [item['request_id'] for item in posts]
                posts.append(body)
                question=body['question']
                status='unknown' if '延迟' in question or '断线' in question else 'returned'
                next_step='needs_new_plan' if '窗口' in question else 'needs_material' if '材料' in question else 'answer'
                reply=None if status=='unknown' else dict(answer='解释：'+question,refs=['program','output'],next_step=next_step,
                    reason='仅解释原结果；未执行新研究。',raw_model_response='SECRET_RAW')
                turn=dict(**body,status=status,reply=reply,raw_model_response='SECRET_RAW')
                histories.setdefault(approval,[]).append(turn)
                if '断线' in question:return route.abort()
                return route.fulfill(json=dict(**identity(approval),turn=turn))
            page.route('**/api/v2/**',api)
            page.route('**/__dialogue',lambda route:route.fulfill(content_type='text/html',body='''
            <meta charset=utf-8><div id=root></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Panel}=await import('/src/pages/ResearchResultDialogue.tsx');const root=D.createRoot(document.querySelector('#root'));window.authorizedClicks=0;
            window.show=provenance=>root.render(R.createElement(Panel,{detail:{provenance},onAuthorization:()=>{window.authorizedClicks++;}}));</script>'''))
            def show(approval):page.evaluate('value=>window.show(value)',identity(approval))
            def send(question):
                page.get_by_label('关于本次结果的问题',exact=True).fill(question)
                button=page.get_by_role('button',name='发送解释问题',exact=True)
                expect(button).to_be_enabled()
                button.evaluate('(button)=>{button.click();button.click();}')
            page.goto('http://127.0.0.1:5191/__dialogue');page.wait_for_function('!!window.show');show('original')
            expect(page.get_by_role('button',name='发送解释问题',exact=True)).to_be_disabled()
            assert posts==[]
            send('解释结果列的含义')
            expect(page.get_by_text('解释：解释结果列的含义',exact=True)).to_be_visible()
            assert len(posts)==1
            send('如果换观察窗口呢？')
            expect(page.get_by_text('需要新的研究计划（未创建或启动）',exact=True)).to_be_visible()
            assert len(posts)==2
            page.reload();page.wait_for_function('!!window.show');show('original')
            expect(page.get_by_role('article',name='解释问答记录',exact=True)).to_have_count(2)
            expect(page.get_by_text('解释：解释结果列的含义',exact=True)).to_be_visible()
            expect(page.get_by_text('解释：如果换观察窗口呢？',exact=True)).to_be_visible()
            assert len(posts)==2
            send('还缺哪些材料？')
            expect(page.get_by_text('仍需材料',exact=True)).to_be_visible()
            send('这个延迟的问题呢？')
            expect(page.get_by_text('原请求状态未知，仅查询',exact=True)).to_be_visible()
            expect(page.get_by_role('button',name='发送解释问题',exact=True)).to_have_count(0)
            before=get_count;page.get_by_role('button',name='只读查询这个原问题',exact=True).click()
            expect(page.get_by_role('button',name='只读查询这个原问题',exact=True)).to_be_enabled()
            assert get_count>before and len(posts)==4
            send('解释另一个边界')
            expect(page.get_by_text('解释：解释另一个边界',exact=True)).to_be_visible()
            assert len(posts)==5 and len({item['request_id'] for item in posts})==5
            send('如果答复断线呢？')
            expect(page.get_by_role('alert')).to_contain_text('保留原请求编号；只读查询，不自动重发')
            expect(page.get_by_role('button',name='只读查询这个原问题',exact=True)).to_be_visible()
            page.get_by_role('button',name='只读查询这个原问题',exact=True).click()
            expect(page.get_by_role('button',name='只读查询这个原问题',exact=True)).to_be_enabled()
            assert len(posts)==6
            expect(page.get_by_text('SECRET_RAW',exact=False)).to_have_count(0)
            # During an identity change, old history disappears before GET returns.
            mode='hold';show('held-new')
            expect(page.get_by_text('读取原运行对话记录…',exact=True)).to_be_visible()
            expect(page.get_by_text('解释：解释结果列的含义',exact=True)).to_have_count(0)
            assert held
            mode='normal';held.pop().fulfill(json=view('held-new'))
            expect(page.get_by_role('article',name='解释问答记录',exact=True)).to_have_count(0)
            show('no-scope')
            expect(page.get_by_role('button',name='前往原结果复核授权',exact=True)).to_be_visible()
            expect(page.get_by_role('button',name='发送解释问题',exact=True)).to_be_disabled()
            page.get_by_role('button',name='前往原结果复核授权',exact=True).click()
            assert page.evaluate('window.authorizedClicks')==1 and len(posts)==6
            for blocked,label in [('expired','研究链已到期'),('stopped','研究链已停止')]:
                show(blocked)
                expect(page.get_by_text(label,exact=False)).to_be_visible()
                expect(page.get_by_role('button',name='发送解释问题',exact=True)).to_be_disabled()
                expect(page.get_by_role('button',name='前往原结果复核授权',exact=True)).to_have_count(0)
                assert len(posts)==6
            mode='artifact-blocked';show('original')
            expect(page.get_by_text('原产物不可核验；原问答保留。',exact=True)).to_be_visible()
            expect(page.get_by_role('article',name='解释问答记录',exact=True)).to_have_count(6)
            expect(page.get_by_role('button',name='发送解释问题',exact=True)).to_be_disabled()
            assert len(posts)==6
            assert histories['original'][0]['question']=='解释结果列的含义' and len(histories['original'])==6
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
