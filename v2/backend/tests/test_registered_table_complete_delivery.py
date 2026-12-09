"""Single fresh engineering project: actual SDK, approved compute, review and ordinary chat.
All model decisions are fixed; this is not autonomous scientific/D-case acceptance.
"""
import asyncio,json
from copy import deepcopy
from time import monotonic
import httpx
from app.api import research_role_transport as transport
from app.research_lab import intent_alignment
from test_research_lab_dialogue_u2 import env
from test_registered_table_method_handoff import registered_project_service


def test_fresh_project_normal_compute_review_and_persistent_dialogue(env,monkeypatch):
    async def delivered(e,app,project,plan):
        base='/api/v2/research-lab/projects/'+project
        calls=[];wires=[]
        def sender(route,packet,output,*,before_send,build_messages):
            before_send()
            purpose=build_messages.__self__.purpose
            wires.append((purpose,deepcopy(packet)))
            if purpose=='published_result_review_v1:dialogue':
                with e.f._write():
                    pass
                payload=json.loads(build_messages(packet)[1]['content'])
                assert payload['evidence']['output']['projected_columns']==['difference']
                assert len(payload['evidence']['output']['values'])==30
                assert all(set(row)=={'difference'} for row in payload['evidence']['output']['values'])
                if payload['question']=='这份产物能否回答原问题，还缺什么？':
                    raw=dict(answer='该产物仅提供执行与授权链路的支持证据，不能回答原量比与收益问题。',refs=['result:metadata','result:output'],
                        next_step='needs_new_plan',reason='本产物未提供原题所需的量比与收益检验结果；新的研究方案仍须单独审阅批准。')
                else:
                    assert payload['question']=='请解释这份产物实际包含哪些内容'
                    raw=dict(answer='产物是按已冻结表程序形成的逐行相减输出；本次对话仅获准查看 difference 列的30行结果。',refs=['result:metadata','result:output'],
                        next_step='answer',reason='仅解释已交付产物与已批准的派生范围，不重算也不扩大材料。')
            elif purpose.startswith('published_result_review_v1:'):
                slot=purpose.split(':')[1]
                calls.append(slot)
                if slot=='summary':
                    assert packet['question']==e.p['original_text']
                    raw={key:list(value) for key,value in packet['choices'].items()}
                else:
                    assert packet['output']['projected_columns']==['difference'] and len(packet['output']['values'])==30
                    raw=(dict(status='ok',opinion='The original approved input and published output identities agree; this is execution evidence.',refs=['source','output'],unresolved=[])
                        if slot=='data' else dict(status='partial',
                            opinion='This volume-close table is execution and authorization support only; it cannot answer the original volume-ratio and return question.',
                            refs=['program','output','limitations'],
                            unresolved=['The delivered table has no volume-ratio versus return study results for the original question.']))
            else:raise AssertionError(('unexpected new model call',purpose))
            return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
        monkeypatch.setattr(transport.model_channel,'send_once',sender)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1',timeout=180) as client:
            confirmation=intent_alignment.read(e.ws.root,project)
            chain=(await client.get(base+'/chain')).json()['chain']['chain_id']
            missing=await client.post(base+'/start',json=dict(approval_id='f'*32,chain_id=chain,round_number=1,confirm_start=True))
            assert missing.status_code==409,missing.text
            approved=await client.post(base+'/plan-confirmations',json=dict(expected_epoch=0,plan_hash=plan['plan_hash'],confirm=True))
            assert approved.status_code==200,approved.text
            approval=approved.json()['approval_id']
            assert not list((e.ws.root/'runs').glob('*/attempt.json'))
            start_body=dict(approval_id=approval,chain_id=chain,round_number=1,confirm_start=True)
            started=await client.post(base+'/start',json=start_body)
            assert started.status_code==200 and started.json()['status']=='succeeded',started.text
            repeat=await client.post(base+'/start',json=start_body)
            assert repeat.status_code==200 and repeat.json()==started.json(),repeat.text
            detail=await client.get(base+'/runs/'+approval+'/result')
            assert detail.status_code==200,detail.text
            assert detail.json()['table_preview']['total_rows']==30
            chat=base+'/runs/'+approval+'/dialogue'
            before=await client.get(chat)
            assert before.status_code==200 and not before.json()['available'] and before.json()['turns']==[],before.text
            denied=await client.post(chat,json=dict(request_id='0'*32,question='Explain the delivered scope.'))
            assert denied.status_code==409 and not wires,denied.text
            consent=dict(confirm_projection=True,confirm_table_projection=True,max_calls=None,max_tokens=None,max_cost_micros=None,
                plan_hash=plan['plan_hash'],program_hash=plan['program_hash'],table_columns=['difference'],table_row_limit=30)
            review=base+'/runs/'+approval+'/team-result-review'
            release=await client.post(review,json=consent)
            assert release.status_code==201,release.text
            duplicate=await client.post(review,json=consent)
            assert duplicate.status_code==200 and not duplicate.json()['created'],duplicate.text
            for index,question in enumerate(['这份产物能否回答原问题，还缺什么？','请解释这份产物实际包含哪些内容']):
                response=await client.post(chat,json=dict(request_id=f'{index+1:032x}',question=question))
                assert response.status_code==200 and response.json()['turn']['status']=='returned',response.text
                same=await client.post(chat,json=dict(request_id=f'{index+1:032x}',question=question))
                assert same.json()==response.json()
            deadline=monotonic()+60
            while True:
                checked=await client.get(review)
                assert checked.status_code==200,checked.text
                view=checked.json()
                if view['authorization']['handoff_state']=='returned':break
                if view['authorization']['handoff_state']=='failed':raise AssertionError(view)
                if monotonic()>deadline:raise AssertionError(view)
                await asyncio.sleep(.025)
            assert view['state']=='partial' and view['summary']
            assert any('original question' in text for text in view['summary']['unresolved'])
            assert not any('method' in text for text in view['summary']['answered'])
            assert calls==['data','method','summary']
            panel=(await client.get(chat)).json()
            assert len(panel['turns'])==2 and all(t['status']=='returned' for t in panel['turns'])
            assert intent_alignment.read(e.ws.root,project)==confirmation
            assert e.f.read(project)['epoch']==0 and e.f.read(project)['dataset_id'] is None
            with e.ws.connection(readonly=True) as db:
                counts={t:db.execute('select count(*) from '+t).fetchone()[0] for t in ('flow_v2_approvals','flow_v2_starts','chain_compute_links')}
                assert set(counts.values())=={1}
            assert len(list((e.ws.root/'runs').glob('*/attempt.json')))==1
            proof=dict(classification='Single fresh fixed engineering workflow; real SDK and formal worker; no real models or D-case authority.',
                project_id=project,approval_id=approval,plan_hash=plan['plan_hash'],counts=counts,
                review=view,dialogue=panel,model_slots=[slot for slot,_ in wires],real_model_calls=0)
            (e.ws.root.parent/'fresh-review-dialogue-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
    registered_project_service(env,monkeypatch,on_plan=delivered)
