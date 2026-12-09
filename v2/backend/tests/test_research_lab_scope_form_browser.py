from pathlib import Path
import subprocess
import time
from urllib.request import urlopen
from playwright.sync_api import sync_playwright


def test_scope_review_explicit_preview_confirmation_and_invalidation():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5195','--strictPort'],
        cwd=frontend,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(50):
            if server.poll() is not None:raise AssertionError('isolated vite failed')
            try:urlopen('http://127.0.0.1:5195',timeout=1).close();break
            except OSError:time.sleep(.2)
        with sync_playwright() as p:
            browser=p.chromium.launch();page=browser.new_page();writes=[];errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            state=dict(valid=False,review=None,original_dataset_id='old',budget=dict(chain_id='c',limits=dict(rounds=2),state='active'),
                targets=[dict(target_hash='a'*64,question='New bounded question',question_hash='b'*64,kind='new_experiment',method_id='daily_volume_association_v1')],
                sources=[dict(dataset_id='new',source_hash='c'*64,symbols=['X'],start='2025',end='2026')])
            reject=False
            def api(route):
                path=route.request.url.rsplit('/',1)[-1]
                if route.request.method=='GET':assert path=='form';route.fulfill(json=state);return
                body=route.request.post_data_json;writes.append((path,body))
                if path=='preview':
                    route.fulfill(json=dict(scope=body['scope'],round_number=body['round_number'],preview_hash='d'*64,
                        binding=dict(dataset_id=body['dataset_id'],source_hash=body['scope']['source_hash'])))
                else:
                    assert path=='confirm' and body['confirm_scope'] is True
                    if reject:route.fulfill(status=409,json=dict(detail='scope_changed'));return
                    state.update(valid=True,review=dict(record_hash='e'*64,preview=dict(scope=body['scope'],round_number=body['round_number'],
                        binding=dict(dataset_id=body['dataset_id'],source_hash=body['scope']['source_hash']))));route.fulfill(json=dict(record_hash='e'*64))
            page.route('**/api/v2/research-lab/**',api)
            page.route('**/__scope',lambda r:r.fulfill(content_type='text/html',body='''
              <meta charset="utf-8"><div id="root"></div><script type="module">
              import R from '/@react-refresh';R.injectIntoGlobalHook(window);
              window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
              const {default:React}=await import('/node_modules/.vite/deps/react.js');
              const {default:DOM}=await import('/node_modules/.vite/deps/react-dom_client.js');
              const {default:Form}=await import('/src/pages/ResearchScopeReview.tsx');window.changes=0;
              DOM.createRoot(document.getElementById('root')).render(React.createElement(Form,{
                base:'projects/p/runs/a/followup/scope',revision:0,onChanged:()=>window.changes++}));
              </script>'''))
            page.goto('http://127.0.0.1:5195/__scope')
            def fill():
                page.get_by_label('范围目标').select_option('a'*64)
                page.get_by_label('范围数据').select_option('new')
                page.get_by_role('checkbox',name='X',exact=True).check()
                for name,lo,hi in [('均量窗口','20','20'),('放量倍数','1','3'),('收益窗口','5','5')]:
                    page.get_by_label(name+'下限',exact=True).fill(lo)
                    page.get_by_label(name+'上限',exact=True).fill(hi)
            fill();assert not writes
            page.get_by_role('button',name='预览研究范围').click()
            button=page.get_by_role('button',name='确认研究范围',exact=True)
            button.wait_for();assert button.is_disabled() and len(writes)==1
            page.get_by_label('放量倍数上限',exact=True).fill('2')
            assert button.count()==0  # A changed form cannot reuse its prior preview.
            page.get_by_role('button',name='预览研究范围').click()
            page.get_by_role('checkbox',name='我已审阅研究范围',exact=False).check()
            page.get_by_role('button',name='确认研究范围',exact=True).evaluate('(e)=>{e.click();e.click()}')
            page.get_by_text('范围已确认，计划尚未批准，研究未启动。',exact=True).wait_for()
            assert [x[0] for x in writes]==['preview','preview','confirm'] and page.evaluate('window.changes')==1
            assert writes[-1][1]['dataset_id']=='new'
            assert writes[-1][1]['scope']['tools']==['prepare_plan']
            page.reload();page.get_by_text('当前范围已确认',exact=False).wait_for();assert len(writes)==3
            reject=True;fill()
            page.get_by_role('button',name='预览研究范围').click()
            page.get_by_role('checkbox',name='我已审阅研究范围',exact=False).check()
            page.get_by_role('button',name='确认研究范围',exact=True).click()
            page.get_by_role('alert').wait_for()
            assert page.get_by_role('button',name='确认研究范围',exact=True).count()==0
            assert len(writes)==5 and not errors
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
