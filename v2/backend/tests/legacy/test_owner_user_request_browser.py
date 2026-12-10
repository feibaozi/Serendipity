"""Normal team component over fixed HTTP: owner material/permission answers."""
from pathlib import Path
import subprocess,time,urllib.request
from playwright.sync_api import sync_playwright,expect


def test_owner_requests_share_original_page_and_require_explicit_safe_model_consent():
    frontend=Path(__file__).resolve().parents[2]/'frontend'
    server=subprocess.Popen(['node','node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5189','--strictPort'],cwd=frontend,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        for _ in range(100):
            assert server.poll() is None
            try:urllib.request.urlopen('http://127.0.0.1:5189',timeout=1).close();break
            except OSError:time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page()
            version='a'*64;summary='b'*64;task='c'*64;owner='d'*64;step='e'*64
            requests=[dict(request_id='1'*64,owner_work_id=owner,owner_step_binding=step,kind='material',
                question='能否补充已审材料的时间语义说明？',reason='当前声明不足以核对方法适用条件。',refs=['catalogue'],
                impact='决定继续核查还是保留材料缺口。',scope='仅已审合成时间语义说明，不含原始行。',state='pending',answer=None,answer_receipt=None),
                dict(request_id='2'*64,owner_work_id=owner,owner_step_binding=step,kind='permission',
                question='是否允许把已审安全摘要传给新增外部服务？',reason='新增目的地超出现有外发授权。',refs=['permission'],
                impact='决定是否可向该新增服务发送安全摘要。',scope='仅已审安全摘要；不含原始行情，不涉及正式计算。',state='pending',answer=None,answer_receipt=None)]
            job_state='waiting';posts=[];gets=0
            def record():return dict(project_id='project',review_version=version,state='summarized',phase='primary_assigned',can_start=False,
                primary_publication_binding='f'*64,coordinations=[],local_handoffs=[],initial_answer='Check safe metadata.',minimum_delivery='State the boundaries.',
                tasks=[dict(task_id=task,role='clarification',kind='primary',goal='核对原意',completion_criteria='保留原问句',assignment='Clarify scope.',depends_on=[],status='returned',reason=None,opinion='待用户对齐')],
                summary_version='6'*64,summary_receipt=summary,can_summarize=False,can_prepare_plan=False,
                summary=dict(items=[dict(task_id=task,work_id='5'*64,role='clarification',outcome='adopt',reason='Needs alignment.',basis='Original question.')],next_step='ask_user',reason='等待具体用户答复。'),
                clarification_questions=[dict(task_id=task,question='旧澄清问题：按日还是按组描述？')],owner_user_requests=requests)
            def schedule():return dict(project_id='project',review_version=version,research_round=None,
                project=dict(state='open',description='课题开放。',closure_state='open'),tasks=[],owner_works=[],
                jobs=[dict(job_id='3'*64,chain_id='chain',project_id='project',review_version=version,state=job_state,reason='summary_owner_input_wait',plan=None,
                    decision=dict(action='ask_user',project='project',version=version,summary_receipt=summary,reason='Ask the user.',binding='4'*64,gates={},closed=False,authorized_to_execute=False))],
                authorization=dict(state='active',team_authorization_present=True,description='发送前仍须核权。'),diagnostics=[],transport=[],attention=[],permission_checkpoints=[])
            def api(route):
                nonlocal job_state,gets
                request=route.request;path=request.url.split('/api/v2/research-lab/')[-1]
                if request.method=='GET':
                    gets+=1
                    if path.endswith('/scheduling-status'):return route.fulfill(json=schedule())
                    assert path=='projects/project/team-review',path
                    return route.fulfill(json=record())
                assert request.method=='POST'
                body=request.post_data_json;posts.append((path,body))
                if '/user-requests/' in path:
                    selected=next(item for item in requests if item['request_id']==path.split('/user-requests/')[1].split('/')[0])
                    assert set(body)=={'expected_version','expected_summary','answer','confirm_official_model'}
                    assert body['expected_version']==version and body['expected_summary']==summary and body['confirm_official_model'] is True
                    selected.update(state='answered',answer=body['answer'],answer_receipt='7'*64)
                    job_state='completed'
                    return route.fulfill(status=202,json=dict(binding='7'*64,authorized_to_execute=False))
                assert path=='projects/project/team-review/clarification'
                return route.fulfill(json=dict(binding='8'*64,authorized_to_execute=False))
            page.route('**/api/v2/**',api)
            page.route('**/__owner-requests',lambda route:route.fulfill(content_type='text/html',body='''
            <meta charset=utf-8><div id=root></div><script type=module>
            import RefreshRuntime from '/@react-refresh';RefreshRuntime.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>t=>t;window.__vite_plugin_react_preamble_installed__=true;
            const {default:R}=await import('/node_modules/.vite/deps/react.js');const {default:D}=await import('/node_modules/.vite/deps/react-dom_client.js');
            const {default:Panel}=await import('/src/pages/ResearchTeamReview.tsx');D.createRoot(document.querySelector('#root')).render(R.createElement(Panel,{project:'project',revision:0}));
            </script>'''))
            url='http://127.0.0.1:5189/__owner-requests';page.goto(url)
            material=page.get_by_role('article',name='负责人材料请求',exact=True)
            permission=page.get_by_role('article',name='负责人权限请求',exact=True)
            expect(material).to_contain_text(requests[0]['question']);expect(material).to_contain_text(requests[0]['scope']);expect(material).to_contain_text(requests[0]['impact'])
            expect(permission).to_contain_text(requests[1]['question']);expect(permission).to_contain_text(requests[1]['scope'])
            # A waiting job must not hide the real owner-user question.
            assert job_state=='waiting' and posts==[]
            first='仅能补充已审合成说明，不能提供原始行。'
            material.get_by_label('答复',exact=True).fill(first)
            button=material.get_by_role('button',name='提交答复供负责人判断',exact=True)
            expect(button).to_be_disabled();assert posts==[]
            material.get_by_role('checkbox',name='允许将本段安全答复用于本题 DeepSeek 官方模型审阅。',exact=True).check()
            button.evaluate('(button)=>{button.click();button.click();}')
            expect(material).to_contain_text('已保存的答复：'+first)
            assert len(posts)==1 and posts[0][0]==f'projects/project/team-review/user-requests/{"1"*64}/answer'
            assert posts[0][1]==dict(expected_version=version,expected_summary=summary,answer=first,confirm_official_model=True)
            second='暂不允许向新增外部服务发送，请先说明目的地和用途。'
            permission.get_by_label('答复',exact=True).fill(second)
            expect(permission.get_by_role('button',name='提交答复供负责人判断',exact=True)).to_be_disabled()
            permission.get_by_role('checkbox',name='允许将本段安全答复用于本题 DeepSeek 官方模型审阅。',exact=True).check()
            permission.get_by_role('button',name='提交答复供负责人判断',exact=True).click()
            expect(permission).to_contain_text('已保存的答复：'+second)
            assert len(posts)==2 and 'actor' not in posts[1][1]
            # The prior adopted clarification branch keeps its original endpoint.
            legacy=page.get_by_role('region',name='向团队确认研究意图',exact=True)
            expect(legacy).to_contain_text('旧澄清问题：按日还是按组描述？')
            legacy.get_by_label('答复',exact=True).fill('按日描述。')
            expect(legacy.get_by_role('button',name='提交答复并继续原任务',exact=True)).to_be_disabled()
            legacy.get_by_role('checkbox').check();legacy.get_by_role('button',name='提交答复并继续原任务',exact=True).click()
            expect(legacy.get_by_role('status')).to_contain_text('答复已收件')
            assert len(posts)==3 and posts[-1]==('projects/project/team-review/clarification',dict(expected_version=version,expected_summary=summary,branch=task,answer='按日描述。',confirm_official_model=True))
            page.reload()
            expect(page.get_by_role('article',name='负责人材料请求',exact=True)).to_contain_text('已保存的答复：'+first)
            expect(page.get_by_role('article',name='负责人权限请求',exact=True)).to_contain_text('已保存的答复：'+second)
            expect(page.get_by_role('article',name='负责人材料请求',exact=True).get_by_role('button')).to_have_count(0)
            expect(page.get_by_role('article',name='负责人权限请求',exact=True).get_by_role('button')).to_have_count(0)
            assert len(posts)==3 and gets>2
            browser.close()
    finally:server.terminate();server.wait(timeout=10)
