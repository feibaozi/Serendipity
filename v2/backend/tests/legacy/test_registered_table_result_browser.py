"""Fixed HTTP table-program plan and result presentation; no approvals or sends."""
from pathlib import Path
import subprocess,time,urllib.request
import re
from playwright.sync_api import sync_playwright,expect


def test_table_plan_and_real_table_shape_do_not_inherit_stock_or_return_semantics():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5194','--strictPort'],cwd=frontend,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:urllib.request.urlopen('http://127.0.0.1:5194',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page()
            h='a'*64
            budget=dict(seconds=120,memory_bytes=2147483648,output_bytes=268435456,threads=1,max_attempts=1,model_calls_allowed=0,external_payloads_allowed=False)
            source=dict(dataset_id='chosen-local',source_hash=h,snapshot_sha256=h,schema_hash=h)
            inputs=dict(a=dict(mapping=dict(order='local_key',value='local_value')))
            runtime=dict(operator_versions=dict(keyed_join='1'),code_fingerprint=h,dependency_versions=dict(polars='fixture'))
            spec=dict(schema_version='registered_table_execution_v1',method='registered_table_program_v1',source=source,inputs=inputs,
                tool=dict(version='task_tool:'+h),program=dict(output='joined'),output_schema=[dict(name='value',dtype='number')],runtime=runtime,budget={})
            plan=dict(plan_hash=h,program_hash=h,project_id='project',proposal_id='formal-plan',intent_proposal_id='intent',dataset_id='chosen-local',epoch=0,
                status='ready_for_confirmation',source_hash=h,analysis_source_hash=h,capability_ref=h,execution_code_ref=h,approved=False,execution_started=False,
                execution_spec=spec,execution_budget=budget,method_defaults={},questions=[],blockers=[],warnings=[])
            provenance=dict(project_id='project',approval_id='approval',plan_hash=h,attempt_id='attempt',fingerprint=h,source_hash=h,
                analysis_source_hash=h,capability_ref=h,snapshot_sha256=h,execution_code_ref=h,reporting_sha256=h,execution_budget=budget,
                inputs={'snapshot.parquet':h,'resolved.json':h},artifacts={'result_table.parquet':h,'result.json':h,'bundle.json':h,'report.html':h})
            detail=dict(dataset=dict(method=spec['method'],dataset_id='chosen-local',tool_version='task_tool:'+h,program_hash=h,source=source,inputs=inputs,runtime=runtime),
                result=dict(method=spec['method'],execution_status='succeeded'),
                bundle=dict(schema_version='registered_table_bundle_v1',method=spec['method'],execution_status='succeeded',tool_version='task_tool:'+h,
                    program_hash=h,source=source,output=dict(name='joined',columns=[dict(name='value',dtype='number')],rows=600,sha256=h),runtime=runtime,
                    budget={},steps=[],summary='600 rows in joined.',limitations=['Only the declared input snapshot was used.']),
                table_preview=dict(columns=[dict(name='value',type='double')],rows=[dict(value=42.5)],total_rows=600,shown_rows=1,truncated=True),provenance=provenance)
            methods=[];paths=[];starts=[];start_mode=False
            def api(route):
                req=route.request;methods.append(req.method);paths.append(req.url)
                if req.method=='POST':
                    assert start_mode and req.url.endswith('/start')
                    starts.append(req.post_data_json)
                    return route.fulfill(json=dict(status='dispatching'))
                assert req.method=='GET'
                if req.url.endswith('/plan'):return route.fulfill(json=dict(plan=plan,current=True,reasons=[],approval=
                    dict(approval_id='approval',plan_hash=h,confirmed_by='fixture',is_current=True,execution_started=False) if start_mode else None))
                if req.url.endswith('/runs'):return route.fulfill(json=dict(items=[],active_approval_id='approval' if start_mode else None,can_start=start_mode,reasons=[],candidate_start_binding=None,start_blocker=None))
                if req.url.endswith('/chain'):return route.fulfill(json=dict(chain=dict(chain_id='chain',effective_state='active',team_authorization='fixture',limits=dict(rounds=None),usage=dict(unknown=False))))
                if req.url.endswith('/result'):return route.fulfill(json=detail)
                if req.url.endswith('/team-result-review'):return route.fulfill(json=dict(project_id='project',approval_id='approval',attempt_id='attempt',plan_hash=h,
                    state='reviewed',reason=None,roles=[dict(role='data',status='ok',opinion='Output identity checked.'),dict(role='method',status='ok',opinion='Program scope checked.')],
                    summary=dict(answered=['The table has 600 rows.'],unresolved=['Research interpretation remains to be decided.'],limitations=['Only the declared snapshot was used.'])))
                return route.fulfill(content_type='text/html',body='<html>Fixed verified report</html>')
            page.route('**/api/v2/**',api)
            page.route('**/__table',lambda route:route.fulfill(content_type='text/html',body='''
            <meta charset=utf-8><div id=root></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);
            window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Plan}=await import('/src/pages/ResearchPlan.tsx');const {default:Result}=await import('/src/pages/ResearchRunResult.tsx');
            const root=D.createRoot(document.querySelector('#root'));window.plan=()=>root.render(R.createElement(Plan,{project:'project',epoch:0,proposal:'intent',currentProposal:true,
                revision:0,disabled:false,onChanged:()=>{},onBusy:()=>{}}));window.result=()=>root.render(R.createElement(Result,{project:'project',approval:'approval',onClose:()=>{}}));
            </script>'''))
            page.goto('http://127.0.0.1:5194/__table');page.wait_for_function('!!window.plan')
            page.evaluate('window.plan()')
            expect(page.get_by_text('待人工确认',exact=True)).to_be_visible()
            page.get_by_role('button',name='只读刷新团队计划',exact=True).click()
            expect(page.get_by_text('待人工确认',exact=True)).to_be_visible()
            expect(page.get_by_text('角色登记的受控表程序',exact=True)).to_be_visible()
            expect(page.get_by_text('实际输入映射',exact=True)).to_be_visible()
            expect(page.get_by_role('button',name='确认计划（不启动）')).to_be_disabled()
            expect(page.get_by_text('计划已失效，需重新预览',exact=True)).to_have_count(0)
            expect(page.get_by_text('信号定义',exact=True)).to_have_count(0)
            expect(page.get_by_text('方法默认参数',exact=True)).to_have_count(0)
            page.evaluate('window.result()')
            expect(page.get_by_text('受控表程序执行完成',exact=True)).to_be_visible()
            expect(page.get_by_text('600 行输出表',exact=True)).to_be_visible()
            page.get_by_role('tab',name='结构化结果',exact=True).click()
            expect(page.get_by_role('cell',name='42.5',exact=True)).to_be_visible()
            expect(page.get_by_text('共 600 行 · 展示 1 行（仅预览截取，实际计算结果未截断）',exact=True)).to_be_visible()
            expect(page.get_by_role('link',name='下载完整结果表（Parquet）')).to_have_attribute('href','/api/v2/research-lab/projects/project/runs/approval/artifacts/result_table.parquet')
            page.get_by_role('tab',name='来源链',exact=True).click()
            expect(page.get_by_text('登记来源 chosen-local',exact=True)).to_be_visible()
            expect(page.get_by_text('研究限制',exact=True)).to_be_visible()
            page.get_by_role('tab',name='团队复核',exact=True).click()
            expect(page.get_by_text('复核完整',exact=True)).to_be_visible()
            expect(page.get_by_text('The table has 600 rows.',exact=True)).to_be_visible()
            page.get_by_role('tab',name='本轮审阅',exact=True).click()
            expect(page.get_by_text('执行成功不代表原研究问题已解决或用户已结项。',exact=False)).to_be_visible()
            expect(page.get_by_text('复核完整',exact=True)).to_be_visible()
            assert all('/followup' not in path for path in paths)
            assert set(methods)=={'GET'}
            # Separate fixed start interaction: user must choose all projection
            # scope and the existing compute-start consent themselves.
            start_mode=True
            page.evaluate('window.plan()')
            page.get_by_label('本次显式轮次',exact=True).fill('1')
            review=page.get_by_role('checkbox',name=re.compile('可选：允许选中的派生结果列'))
            expect(review).not_to_be_checked()
            expect(page.get_by_label('允许外发的结果行上限',exact=True)).to_have_count(0)
            review.check()
            column=page.get_by_role('checkbox',name='允许复核列 value',exact=True)
            limit=page.get_by_label('允许外发的结果行上限',exact=True)
            expect(column).not_to_be_checked();expect(limit).to_have_value('')
            start=page.get_by_role('button',name='启动研究',exact=True)
            compute=page.get_by_role('checkbox',name='我确认现在启动本批准的研究计算（最多一次）',exact=True)
            compute.check();expect(start).to_be_disabled()
            review.uncheck();compute.check();expect(start).to_be_enabled()
            assert starts==[]
            review.check();expect(compute).not_to_be_checked();expect(start).to_be_disabled()
            column.check();limit.fill('-1');compute.check();expect(start).to_be_disabled()
            limit.fill('600');expect(compute).not_to_be_checked();expect(start).to_be_disabled()
            assert starts==[]
            compute.check();expect(start).to_be_enabled()
            start.evaluate('(button)=>{button.click();button.click();}')
            expect(start).to_be_disabled()
            assert len(starts)==1
            sent=starts[0]
            assert sent['approval_id']=='approval' and sent['confirm_start'] is True
            assert sent['chain_id']=='chain' and sent['round_number']==1
            assert sent['result_review']==dict(confirm_projection=True,confirm_table_projection=True,allow_ref_correction=False,
                plan_hash=h,program_hash=h,table_columns=['value'],table_row_limit=600,max_calls=None,max_tokens=None,max_cost_micros=None)
            assert '42.5' not in str(sent) and 'table_preview' not in str(sent)
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
