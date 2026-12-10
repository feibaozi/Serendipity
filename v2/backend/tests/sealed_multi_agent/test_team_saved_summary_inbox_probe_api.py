"""Observe existing local supplement intake after a real completed summary.

Supplier and local reviewer outputs are fixed engineering fixtures. This probe
does not prescribe a future summary DTO or authorize any supplement for export.
"""
import asyncio
from collections import Counter
from contextlib import closing
from copy import deepcopy
import getpass
import json
import shutil
import sqlite3
from time import monotonic

import httpx

from app.api import research_lab as api, research_role_transport as transport, research_team_worker as worker
from app.api import research_team_followup as follow
from app.main import create_app
from app.research_lab import data_catalogue, project_closure, team_dispatch as dispatch
from app.research_lab import team_dispatch_summary as summary, team_owner_work as owner
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical, digest, seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def test_existing_wait_material_inbox_reaches_only_its_actual_authorized_local_result(env, monkeypatch, tmp_path):
    root = env.ws.root
    # Preserve the exact existing E-file bytes, while obtaining the real canonical
    # registration identity before constructing this new isolated project.
    original_path = root/'input.parquet'
    original_hash = digest(original_path)
    material = dict(label='原E合成文件，真实登记前置',sha256=original_hash,bytes=original_path.stat().st_size,
        symbols=list(env.d['symbols']),calendar=list(env.d['calendar']),
        calendar_basis='原E夹具提供的合成日历，不声明为核实的交易所日历。')
    material_id = 'material_'+seal(material)
    folder = root/'materials'/material_id
    folder.mkdir(parents=True)
    shutil.copyfile(original_path,folder/'data.parquet')
    (folder/'material.json').write_text(canonical(dict(material,material_id=material_id)),encoding='utf-8')
    semantics = dict(source_label='既有E工程合成数据',source_basis='原测试夹具生成的固定数据，仅用于隔离工程验收。',
        confirmed=True,research_allowed=True,volume_unit='lot',adjustment='close_times_factor',
        available_time='unknown',availability_basis='')
    preview_response = env.client.post('/registration-preview',json=dict(material_id=material_id,semantics=semantics))
    assert preview_response.status_code==200,preview_response.text
    preview = preview_response.json()
    assert preview['can_confirm'] and preview['detail']['source']['sha256']==original_hash
    confirmed_response = env.client.post('/registration-confirm',json=dict(material_id=material_id,
        preview_hash=preview['preview_hash'],request_hash=preview['request_hash'],confirm_registration=True))
    assert confirmed_response.status_code==200,confirmed_response.text
    registered = confirmed_response.json()
    registered_id = registered['dataset_id']
    assert registered_id!=env.d['dataset_id'] and registered_id.startswith('dataset_')
    assert registered['preview'] is not None and registered['current_file_checked'] is True
    assert registered['facts_state']=='current' and registered['source']['sha256']==original_hash
    assert registered['source']['external_allowed'] is False
    assert digest(original_path)==digest(folder/'data.parquet')==original_hash
    catalogue_response = env.client.get('/data-catalogue/datasets/'+registered_id)
    assert catalogue_response.status_code==200,catalogue_response.text
    assert catalogue_response.json()['current_file_checked'] is True
    project = env.f.create('银行与科技同窗比较：先核目录可支持范围，待获准补充后复查。', registered_id)
    ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='9'*64)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    calls, local_calls, scope = [], [], {}

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        if slot == 'data':
            raw = sample_reply('data', 'dataset')
        elif slot == 'owner_work' and body['stage_origin']['stage'] == 'lead':
            raw = dict(business_decision=dict(initial_answer='核目录及当前缺口。', minimum_delivery='有据的范围与未验证部分。',
                assignments=[dict(task_ref='scope', role='data', goal='核目录能支持哪些判断。',
                    completion_criteria='保留资料出处及缺项。', refs=sorted(body['materials']), depends_on=[])]))
        else:
            assert slot == 'owner_work' and body['stage_origin']['stage'] == 'summary'
            raw = dict(business_decision=answer(body['current_business_request']['evidence'], 'wait_material'))
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    def local(role, ticket, packet):
        assert packet['external_allowed'] is False and packet['authorized_to_execute'] is False
        assert packet['version'] == scope['expected_version'] and packet['summary'] == scope['expected_summary']
        local_calls.append(dict(role=role, ticket=ticket, packet=deepcopy(packet)))
        if role == 'data':
            assert packet['ref'] == 'dataset' and packet['branch'] == scope['branch']
            return dict(outcome='revise', reason='本地复查已收到登记语义；应保留它与原目录声明的区别。', ref='dataset')
        assert role == 'lead' and packet['affected_branch'] == scope['branch']
        assert packet['specialist_receipt']
        return dict(specialist_receipt=packet['specialist_receipt'], outcome='unresolved', next_step='wait_material',
            reason='本地负责人已审阅这份补充，保留尚未计算和覆盖未证的缺口。')

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    app = create_app()
    app.dependency_overrides[api.require_local_operator] = lambda: None
    app.state.local_team_reviewer = local
    base = f'/api/v2/research-lab/projects/{project}/team-review'

    async def request(method, suffix='', **kwargs):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://127.0.0.1') as client:
            return await client.request(method, base+suffix, **kwargs)

    def main_snapshot(version):
        with closing(sqlite3.connect(worker.review.context(root,project)[3].as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('BEGIN')
            return dispatch.status(db,version), summary._saved(db,version), owner.records(db,version)

    def record(observation):
        (tmp_path/'observation.json').write_text(json.dumps(observation,ensure_ascii=False,indent=2),encoding='utf-8')
        print('SAVED_SUMMARY_INBOX_OBSERVATION '+json.dumps(observation,ensure_ascii=False))

    async def run():
        async with app.router.lifespan_context(app):
            version = (await request('GET')).json()['review_version']
            payload = dict(review_version=version,allow_role_projection=True)
            assert (await request('POST','/jobs',json=payload)).status_code == 202
            deadline = monotonic()+50
            while monotonic() < deadline:
                job, = worker.jobs(root,project)
                if job.state in ('completed','blocked','needs_reconciliation'):
                    break
                await asyncio.sleep(.1)
            assert job.state == 'completed', (job.state,job.reason,calls)
            state,saved,records = main_snapshot(version)
            assert saved is not None and saved['event']['summary']['next_step']=='wait_material'
            owners = [item for item in records if item['stage_origin']['stage']=='summary']
            assert len(owners)==1 and owners[0]['state']=='completed'
            receipt = saved['binding']
            decision = job.decision
            assert decision['action']=='wait_material' and decision['summary_receipt']==receipt
            branch, = decision['gates']
            assert 'dataset' in decision['gates'][branch]
            scope.update(expected_version=version,expected_summary=receipt,expected_decision=decision['binding'],branch=branch)
            before = dict(project=project,review_version=version,summary_receipt=receipt,job_id=job.job_id,
                job_state=job.state,summary_owner=owners[0]['owner_work_id'],supplier_calls=list(calls))
            query = {key:scope[key] for key in ('branch',)} | dict(version=version,summary=receipt,decision=decision['binding'])
            response = await request('GET','/inbox/dataset-option',params=query)
            assert response.status_code==200,response.text
            option = response.json()
            cap = data_catalogue.read_capability(root,registered_id)
            before.update(dataset_option=option,registration_preview=cap['preview'],facts_state=cap['facts_state'],
                current_file_checked=cap['current_file_checked'],local_callbacks=len(local_calls),
                original_dataset_id=env.d['dataset_id'],registered_dataset_id=registered_id,
                original_file_sha256=original_hash,registered_source_sha256=registered['source']['sha256'],
                registered_external_allowed=registered['source']['external_allowed'],
                formal_compute=worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts'])
            record(dict(stage='dataset_option',**before))
            assert option is not None, 'The real registered source has no usable dataset-option; stop without substituting material or fabricating a preview.'
            assert option['dataset_id']==registered_id
            posted = await request('POST','/inbox',json=dict(**scope,
                material=dict(ref='dataset',preview_hash=option['preview_hash']),allow_local_review=True,allow_local_lead=True))
            assert posted.status_code==202,posted.text
            submitted = posted.json()
            assert submitted['local_only'] is True and submitted['external_allowed'] is False
            assert submitted['allow_local_lead'] is True
            assert submitted['wake'] is not None
            deadline = monotonic()+30
            while monotonic() < deadline:
                response = await request('GET','/inbox')
                assert response.status_code==200,response.text
                rows = response.json()
                matching = next((row for row in rows if row['wake']==submitted['wake']),None)
                if matching is not None and matching['local_lead']['state'] in ('returned','blocked'):
                    break
                await asyncio.sleep(.1)
            assert matching is not None and matching['state']=='returned',rows
            assert matching['local_lead']['state']=='returned',matching
            work, = follow.next_work(root,project,**{key:scope[key] for key in ('expected_version','expected_summary','expected_decision')})
            assert work['receipt']==matching['receipt'] and work['lead']['receipt']==matching['local_lead']['receipt']
            assert [item['role'] for item in local_calls]==['data','lead']
            assert all(item['packet']['external_allowed'] is False for item in local_calls)
            current_state,current_saved,current_records = main_snapshot(version)
            current_job, = worker.jobs(root,project)
            record(dict(stage='local_lead_returned',**before,inbox=submitted,local_result=matching,
                local_receipt=work['receipt'],local_lead_receipt=work['lead']['receipt'],
                main_summary_now=current_saved['binding'],main_job_now=current_job.model_dump(),
                summary_owners_now=[dict(owner_work_id=item['owner_work_id'],state=item['state'])
                    for item in current_records if item['stage_origin']['stage']=='summary'],
                main_round_head=current_state['head'],main_round_head_before=state['head'],
                local_callback_roles=[item['role'] for item in local_calls],supplier_calls_now=list(calls)))
            assert worker.review.context(root,project)[2]==version
            assert not project_closure.status(root,project)['closed']
            assert Counter(calls)==Counter(owner_work=2,data=1)
            with env.ws.connection(readonly=True) as db:
                assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
                assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0
            assert worker.chain_budget.project_status(root,project)['chain']['usage']['compute_attempts']==0

    asyncio.run(run())
