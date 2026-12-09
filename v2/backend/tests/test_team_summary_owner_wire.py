"""A legal current summary reply exposes the initial summary wire's missing actions."""
import asyncio
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.main import create_app
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_actual_initial_summary_wire_offers_progress_assistance_and_typed_summary(env,monkeypatch):
    root=env.ws.root
    project=env.f.create('银行与科技同窗比较：先核合成目录解释，再由负责人汇总实际依据及缺项。',env.d['dataset_id'])
    ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    monkeypatch.setattr(worker,'configured_route',lambda:ROUTE)
    calls,wires,raws=[],[],[]
    def send(route,messages,output,*,before_send,build_messages):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        body=json.loads(messages[1]['content'])
        calls.append(slot)
        wires.append((slot,deepcopy(messages)))
        if slot=='owner_work' and body['stage_origin']['stage']=='lead':
            assert len(calls)==1
            raw=dict(business_decision=dict(initial_answer='目录只提供身份解释，真实覆盖尚缺。',minimum_delivery='实际依据与未决项。',
                assignments=[dict(task_ref='basis',role='data',goal='核合成目录的身份解释与限制。',
                    completion_criteria='保留出处及尚未验证的覆盖。',refs=sorted(body['materials']),depends_on=[])]))
        elif slot=='data':
            raw=sample_reply('data','dataset')
        elif slot=='owner_work' and body['stage_origin']['stage']=='summary':
            evidence=body['current_business_request']['evidence']
            assert len(evidence['items'])==1 and not evidence['peer_assistance']
            decision=answer(evidence,'wait_material')
            summary.Summary.model_validate(decision)
            raw=dict(business_decision=decision)
        else:
            raise AssertionError('Unexpected minimal summary wire slot '+slot)
        raws.append(deepcopy(raw))
        return dict(content=json.dumps(raw),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    app=create_app()
    app.dependency_overrides[api.require_local_operator]=lambda:None
    base=f'/api/v2/research-lab/projects/{project}/team-review'
    async def request(method,suffix='',**kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.request(method,base+suffix,**kwargs)
    async def run():
        async with app.router.lifespan_context(app):
            version=(await request('GET')).json()['review_version']
            assert (await request('POST','/jobs',json=dict(review_version=version,allow_role_projection=True))).status_code==202
            deadline,previous=monotonic()+30,None
            while monotonic()<deadline:
                job,=worker.jobs(root,project)
                marker=(job.state,job.stage,len(calls))
                if marker!=previous:previous,deadline=marker,monotonic()+30
                if job.state in ('completed','blocked','needs_reconciliation'):break
                await asyncio.sleep(.1)
            assert job.state=='completed',(job.state,job.reason,calls)
            assert calls==['owner_work','data','owner_work']
            with closing(sqlite3.connect(worker.review.context(root,project)[3])) as db:
                state=dispatch.status(db,version)
                saved=summary.status(db,version)
                assert state['primary_publication'] is not None and saved['state']=='summarized'
                assert saved['summary']['next_step']==raws[-1]['business_decision']['next_step']=='wait_material'
                assert saved['summary']['reason']==raws[-1]['business_decision']['reason']
                records=owner.records(db,version)
                lead,=[record for record in records if record['stage_origin']['stage']=='lead']
                summarizer,=[record for record in records if record['stage_origin']['stage']=='summary']
                assert len(records)==2 and summarizer['state']=='completed'
                assert summarizer['steps'][0]['receipt']['application']['binding']==saved['receipt']
                assert lead['state']=='completed' and len(lead['steps'])==1
                assert lead['steps'][0]['receipt']['value']==raws[0]['business_decision']
                assert summary._saved(db,version)['event']['evidence']==saved['evidence']
            with env.ws.connection(readonly=True) as ledger:
                receipts=[dict(ticket=ticket,status=json.loads(result)['status'],raw=json.loads(result)['understanding'],
                    purpose=json.loads(grant)['purpose'],wire=json.loads(wire))
                    for ticket,result,grant,wire in ledger.execute('SELECT r.request_key,r.result,g.document,r.input_document FROM model_receipts r JOIN model_grants g USING(grant_id) ORDER BY r.rowid')]
            assert len(receipts)==len({item['ticket'] for item in receipts})==3
            assert all(item['status']=='returned' for item in receipts)
            assert [item['raw'] for item in receipts]==raws
            assert receipts[-1]['wire']==wires[-1][1]
            schema=json.loads(wires[-1][1][0]['content'].rsplit('\nJSON Schema: ',1)[1])
            def resolve(value):
                while '$ref' in value:value=schema['$defs'][value['$ref'].split('/')[-1]]
                return value
            variants=[resolve(item) for item in schema.get('oneOf',schema.get('anyOf',[schema]))]
            declared={name for variant in variants for name in variant.get('properties',{})}
            print('SUMMARY_INITIAL_WIRE_EVIDENCE '+json.dumps(dict(project=project,version=version,job=job.state,
                calls=calls,summary_receipt=saved['receipt'],summary_evidence=saved['binding'],declared=sorted(declared),
                receipts=[{key:item[key] for key in ('ticket','status','purpose','raw')} for item in receipts],
                actual_external_calls=0,formal_compute=0),ensure_ascii=True))
            assert {'task_progress','ask_role','business_decision'}<=declared, 'Actual initial summary wire lacks declared owner work actions'
            business,=[resolve(item)['properties']['business_decision'] for item in variants if 'business_decision' in resolve(item).get('properties',{})]
            assert {'items','next_step','reason'}<=set(resolve(business)['properties'])
    asyncio.run(run())
