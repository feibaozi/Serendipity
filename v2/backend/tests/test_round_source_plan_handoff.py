"""Fixed-provider source receipt boundaries; no research computation or real model."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.api import research_team_tools as tools
from app.research_lab import team_dispatch
from test_library_metadata import metadata
from test_round_catalogue_adoption import dispatch
from test_round_catalogue_discovery import env, initial_owner, lead_start, register_alternatives


def selected(scene, env, datasets=('local_second',)):
    task, request = dispatch(scene)
    register_alternatives(env)
    prior = None
    refs = []
    adoption_refs = []
    for dataset_id in datasets:
        for intent in [dict(op='catalogue_inspect', dataset_id=dataset_id),
                       dict(op='catalogue_adopt', inspect_refs=[], reason='Select this source for the design.')]:
            turn=len(refs)
            if intent['op']=='catalogue_adopt':
                intent['inspect_refs'] = [refs[-1]]
            raw = dict(tool_request=intent)
            scene['outputs'].append(raw)
            returned = scene['provider'].role('data', request) if not turn else scene['provider'].tool_turn('data', request, turn-1, prior)
            prior = tools.accept(scene['root'],scene['project'],scene['version'],task['task_id'],request['binding'],scene['chain'],1,returned,turn=turn)
            with closing(sqlite3.connect(scene['path'])) as db:
                refs.append(tools.consumed_history(db,scene['version'],task['task_id'],request['binding'],turn)[-1]['ref'])
            if intent['op']=='catalogue_adopt':
                adoption_refs.append(refs[-1])
    with closing(sqlite3.connect(scene['path'])) as db:
        sources = tools.consumed_sources(db,scene['version'],task['task_id'],request['binding'])
    scope = dict(materials={r:x['value'] for r,x in sources.items()},source_versions={r:x['version'] for r,x in sources.items()})
    data=dict(task_id=task['task_id'],state='returned',refs=list(scope['materials']),work_id='d'*64,request_binding=request['binding'],role='data',reply=dict(refs=adoption_refs),material_scope=deepcopy(scope))
    method=dict(task_id='a'*64,state='returned',refs=list(scope['materials']),work_id='e'*64,request_binding='f'*64,role='method',reply={},material_scope=deepcopy(scope))
    packet=dict(items=[data,method],pending_peer_updates=[])
    reviews=dict(plan_selection=dict(data_task_id=data['task_id'],data_work_id=data['work_id'],method_task_id=method['task_id'],method_work_id=method['work_id']))
    return packet,reviews,dict(evidence_refs=adoption_refs),adoption_refs[-1]


def test_selected_actual_adoption_resolves_without_changing_user_source(initial_owner,env):
    from app.research_lab import role_source_selection as selection
    scene=initial_owner
    packet,reviews,design,ref=selected(scene,env)
    original=env.f.read(scene['project'])
    result=selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)
    assert result['dataset_id']=='local_second'
    assert result['source_selection']['adopt_refs']==[ref]
    assert env.f.read(scene['project'])==original


def test_actual_adoption_requires_selected_data_author_and_visible_method(initial_owner,env):
    from app.research_lab import role_source_selection as selection
    scene=initial_owner
    packet,reviews,design,ref=selected(scene,env)
    packet['items'][0]['request_binding']='0'*64
    with pytest.raises(selection.SourceSelectionError,match='source_selection_task_mismatch'):
        selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)


def test_method_must_reference_the_actual_choice(initial_owner,env):
    from app.research_lab import role_source_selection as selection
    scene=initial_owner
    packet,reviews,design,ref=selected(scene,env)
    design['evidence_refs']=[]
    with pytest.raises(selection.SourceSelectionError,match='source_selection_method_reference_required'):
        selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)


@pytest.mark.parametrize('different',[False,True],ids=['same-source-deduplicated','different-sources-blocked'])
def test_multiple_actual_adoptions_are_not_arbitrarily_selected(initial_owner,env,different):
    from app.research_lab import role_source_selection as selection
    scene=initial_owner
    ids=('local_second',env.d['dataset_id']) if different else ('local_second',)
    packet,reviews,design,ref=selected(scene,env,ids)
    if different:
        with pytest.raises(selection.SourceSelectionError,match='source_selection_ambiguous_inputs'):
            selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)
    else:
        packet['items'][0]['reply']['refs'].append(ref)
        design['evidence_refs'].append(ref)
        result=selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)
        assert result['dataset_id']=='local_second' and len(result['source_selection']['adopt_refs'])==1


def test_revoked_actual_source_is_not_accepted_from_old_receipt(initial_owner,env):
    from app.research_lab import role_source_selection as selection
    from app.research_lab.planning import DatasetCapability
    scene=initial_owner
    packet,reviews,design,ref=selected(scene,env)
    source=env.f._source('local_second').model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source,research_allowed=False)))
    env.f.register_data_facts(dict(env.d,dataset_id='local_second',research_allowed=False))
    with pytest.raises(ValueError,match='local research permission required'):
        selection.resolve(scene['root'],scene['project'],scene['version'],packet,reviews,design)


def test_unbound_role_choice_compiles_exact_registered_input_without_approval(initial_owner,env):
    """Candidate compiler integration; selected formal pair is a trusted unit fixture."""
    from types import SimpleNamespace
    from app.research_lab import team_design_handoff as handoff
    from app.research_lab.admission import DESCRIPTION
    from app.research_lab.planning import canonical,seal
    from app.research_lab.understanding_v2 import method_contract
    from test_research_lab_data_registration import snapshot,commit
    scene=initial_owner
    if env.f.read(scene['project'])['dataset_id'] is not None:
        pytest.skip('Unbound source handoff is exercised by the unbound fixture.')
    registration=commit(SimpleNamespace(f=env.f,path=snapshot(env.ws.root.parent/'source-for-plan.parquet')))
    packet,reviews,design,ref=selected(scene,env,(registration['dataset_id'],))
    question=env.f.read(scene['project'])['original_text']
    from app.research_lab.chain_budget import RESEARCH_CONTINUATION_POLICY
    policy=canonical(dict(role_design=True,dispatch_policy=RESEARCH_CONTINUATION_POLICY,authorized_to_execute=False))
    packet['materials']=dict(team_capabilities=policy)
    method=packet['items'][1]
    method['material_scope']['materials']['team_capabilities']=policy
    method['assignment']=canonical(dict(method_delivery='validated_method'))
    method['reply']=dict(disposition='design',validation=dict(engineering_fixture=True),research_design=None)
    design.update(steps=['Use the selected registered input.'],output='Describe the selected registered objects.',
        stop='Stop when the bounded description is reported.',execution=dict(method_id=DESCRIPTION,
        symbols='registered_source',metric=method_contract(DESCRIPTION)['supported_metric']))
    method['reply']['research_design']=design
    reviews.update(next_step='prepare_plan',items=[dict(task_id=i['task_id'],role=i['role'],work_id=i['work_id'],outcome='adopt',plan_readiness='ready') for i in packet['items']])
    assert handoff.adopted(packet,reviews)==design
    before=env.f.read(scene['project'])
    doc,context,blockers,checks=handoff._candidate(scene['root'],scene['project'],scene['version'],'fixed-summary',
        (question,packet,reviews,design))
    assert blockers==[] and doc is not None
    assert doc['binding']['dataset_id']==registration['dataset_id']
    assert doc['binding']['source_hash']==seal(registration['source'])
    assert doc['binding']['facts_hash']==seal(registration['facts'])
    assert doc['binding']['source_selection']['adopt_refs']==[ref]
    assert env.f.read(scene['project'])==before
    with env.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM flow_v2_approvals').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM flow_v2_starts').fetchone()[0]==0


@pytest.mark.parametrize('source_kind',['registered','qdc'])
def test_normal_unbound_source_to_reviewed_plan_service(env,monkeypatch,metadata,source_kind):
    """Scripted decisions; real SDK trial, paid receipts and normal service/API handoff."""
    import asyncio,getpass,json,sys
    from pathlib import Path
    from time import monotonic
    from types import SimpleNamespace
    import httpx
    sys.path.append(str(Path(__file__).resolve().parents[3]/'_deepagents_acceptance_deps'))
    pytest.importorskip('deepagents')
    from app.api import research_role_transport as transport,research_team_worker as worker,research_team_round as review
    from app.main import create_app
    from app.research_lab import team_dispatch as dispatch,team_dispatch_summary as summary,intent_alignment,dialogue
    from app.research_lab.chain_budget import ResearchChain,TEAM_OBSERVATION_LIMITS
    from app.research_lab.admission import DESCRIPTION
    from app.research_lab.understanding_v2 import method_contract
    from test_research_lab_dialogue_u2 import ROUTE,quote,grant,invoke
    from test_research_lab_data_registration import snapshot,commit
    from test_team_dispatch import sample_reply
    from test_team_dispatch_summary import answer
    from test_team_prototype_runner import sample
    e=env
    registration=commit(SimpleNamespace(f=e.f,path=snapshot(e.ws.root.parent/'registered-plan-input.parquet')))
    chosen_id=registration['dataset_id'] if source_kind=='registered' else None
    if source_kind=='qdc':
        import hashlib
        from app.research_lab import library_qualification
        data=metadata/'alpha'/'full'/'part.parquet'
        data.write_bytes((e.ws.root/registration['source']['snapshot']).read_bytes())
        sku_path=metadata/'alpha'/'.sku.json'
        sku=json.loads(sku_path.read_text(encoding='utf-8'))
        sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(data.read_bytes()).hexdigest(),
            bytes=data.stat().st_size,date_min=registration['facts']['calendar'][0],date_max=registration['facts']['calendar'][-1])
        sku_path.write_text(json.dumps(sku),encoding='utf-8')
        dictionary_path=metadata/'数据字典.json'
        dictionary=json.loads(dictionary_path.read_text(encoding='utf-8'))
        dictionary['数据集'][0]['表'][0]['字段']=[dict(字段=name,类型=kind,说明='Synthetic field') for name,kind in
            [('stock_code','VARCHAR'),('trade_date','DATE'),('volume','DOUBLE'),('close','DOUBLE'),('adj_factor','DOUBLE')]]
        dictionary_path.write_text(json.dumps(dictionary),encoding='utf-8')
        library_qualification.admit(e.ws.root,metadata,authority_ref='engineering-fixture:read-only')
    project=e.client.post('/projects',json=dict(original_text=e.p['original_text'])).json()['project_id']
    assert invoke(e,project,grant(e,project,quote(e,project))).status_code==200
    alignment=e.client.get('/projects/'+project+'/intent-alignment').json()
    response=e.client.post('/projects/'+project+'/intent-confirmations',json=dict(expected_epoch=0,
        **alignment['proposal'],minimum_delivery='A reviewed bounded description plan.',confirm_intent=True))
    assert response.status_code==200,response.text
    confirmation=intent_alignment.read(e.ws.root,project)
    ResearchChain(e.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),ttl_seconds=1200,
        mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:deepcopy(ROUTE))
    monkeypatch.setattr(worker,'configured_route',lambda:deepcopy(ROUTE))
    calls=[]
    trials=[]
    def data_history():
        _,_,version,path=review.context(e.ws.root,project)
        with closing(sqlite3.connect(path)) as db:
            task=next(t for t in dispatch.status(db,version)['tasks'].values() if t['role']=='data')
            sent=dispatch._sent(dispatch._history(db,version),task['task_id'])['request']
            from app.research_lab import specialist_rounds
            rows=specialist_rounds.history(db,['role_local_tools',version,'data',sent['binding']])
            return tools.consumed_history(db,version,task['task_id'],sent['binding'],len(rows)//2-1)
    def tool(name,request):
        return dict(content=None,tool_calls=[dict(id=name,name='research_method_tool',args=dict(request=request))])
    design=dict(evidence_refs=[],steps=['Describe the explicitly selected registered objects using the admitted fixed operator.'],
        output='A bounded description of registered source objects.',stop='Await explicit formal calculation authorization.',
        execution=dict(method_id=DESCRIPTION,symbols='registered_source',metric=method_contract(DESCRIPTION)['supported_metric']))
    def sender(route,wire,output,*,before_send,build_messages,native_request=False):
        nonlocal chosen_id, registration
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        messages=wire['messages'] if native_request else wire
        body=json.loads(messages[1]['content'])
        if not native_request:
            if slot=='owner_work':
                if body['stage_origin']['stage']=='lead':
                    raw=dict(business_decision=dict(initial_answer='Inspect and choose the registered source; test a bounded method.',
                        minimum_delivery=body['current_business_request']['minimum_delivery'],assignments=[
                            dict(task_ref='data',role='data',goal='Inspect and explicitly adopt the registered candidate.',
                                completion_criteria='Cite the actual adoption receipt and coverage limitations.',refs=sorted(body['current_business_request']['material_directory']),depends_on=[],method_delivery=None),
                            dict(task_ref='method',role='method',goal='Design and trial a method using the data selection.',
                                completion_criteria='Return a trial-backed compilable design.',refs=sorted(body['current_business_request']['material_directory']),depends_on=['data'],method_delivery='validated_method')]))
                else:
                    evidence=body['current_business_request']['evidence']
                    decision=answer(dict(evidence,materials={}),'prepare_plan')
                    for item in decision['items']:
                        item.update(plan_readiness='ready')
                    raw=dict(business_decision=decision)
            elif slot=='data':
                raw=dict(tool_request=dict(op='library_metadata',query='甲目录')) if source_kind=='qdc' else dict(tool_request=dict(op='catalogue_inspect',dataset_id=chosen_id))
            elif slot=='tool_data':
                history=data_history()
                operation=history[-1]['result']['operation']
                if operation=='library_metadata':
                    candidate=next(x for x in history[-1]['result']['items'] if x['logical_key']=='alpha')
                    raw=dict(tool_request=dict(op='library_qualify',candidate_id=candidate['candidate_id'],symbol_field='stock_code',
                        date_field='trade_date',fields=['volume','close','adj_factor'],symbols=registration['facts']['symbols'],
                        start=registration['facts']['calendar'][0],end=registration['facts']['calendar'][-1]))
                elif operation=='library_qualify':
                    raw=dict(tool_request=dict(op='library_register',qualification_ref=history[-1]['ref'],reason='Select bounded synthetic QDC input.'))
                elif operation=='library_register':
                    chosen_id=history[-1]['result']['dataset_id']
                    with e.ws.connection(readonly=True) as db:
                        facts=json.loads(db.execute('SELECT document FROM flow_v2_facts WHERE dataset_id=?',(chosen_id,)).fetchone()[0])
                    registration=dict(dataset_id=chosen_id,facts=facts,source=e.f._source(chosen_id).model_dump())
                    raw=dict(tool_request=dict(op='catalogue_inspect',dataset_id=chosen_id))
                elif operation=='catalogue_inspect':
                    raw=dict(tool_request=dict(op='catalogue_profile',dataset_id=chosen_id,symbol_field='stock_code',date_field='trade_date',
                        fields=['volume','close','adj_factor'],symbols=registration['facts']['symbols'],
                        start=registration['facts']['calendar'][0],end=registration['facts']['calendar'][-1]))
                elif history[-1]['result']['operation']=='catalogue_profile':
                    assert history[-1]['result']['scan_complete'] and history[-1]['result']['matching_rows']==30
                    raw=dict(tool_request=dict(op='catalogue_adopt',inspect_refs=[next(x['ref'] for x in history if x['result']['operation']=='catalogue_inspect')],reason='Select the actual registered input after bounded qualification.'))
                else:
                    raw=dict(observed='Bounded qualification scanned selected field values completely; time semantics remain declared metadata.',refs=[history[-2]['ref'],history[-1]['ref']],limits=[])
            else:
                raise AssertionError((slot,body))
            return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
        history=[json.loads(m['content']) for m in messages if m['role']=='tool']
        if not history:
            raw=tool('unexposed-inspection',dict(op='material_lookup',ref=data_history()[0]['ref']))
        else:
            receipt=history[-1]
            result=receipt['local_tool_receipt']
            if result['operation']=='material_lookup':
                if result['status']=='rejected':
                    assert result['code']=='material_not_authorized',result
                    raw=tool('source',dict(op='material_lookup',ref=data_history()[-1]['ref']))
                else:
                    assert result['dependency_dispatch_binding']
                    design['evidence_refs']=[receipt['source_ref']]
                    raw=tool('capabilities',dict(op='prototype_capabilities'))
            elif result['operation']=='prototype_capabilities':
                spec=sample()
                raw=tool('define',dict(op='prototype_define',definition=dict(name='difference',inputs=['sample'],steps=spec['steps'],output=spec['output'])))
            elif result['operation']=='prototype_define':
                if source_kind=='qdc':
                    design['execution']=dict(method_id='registered_table_program_v1',tool_version=result['tool']['version'],
                        inputs=dict(sample=dict(source_ref=design['evidence_refs'][0],mapping=dict(left='volume',right='close'))),
                        budget=dict(max_rows=1000,max_columns=8,max_tables=2,max_steps=4,max_input_bytes=1000000,
                            max_output_bytes=1000000,sql_vm_steps=100000))
                spec=sample();spec.pop('steps');spec.pop('output')
                raw=tool('trial',dict(op='prototype_run',tool_version=result['tool']['version'],sample=spec,method_design=design))
            else:
                assert result['status']=='matched' and result['execution']['kind']=='executed',result
                trials.append(deepcopy(result))
                choice=next(c for c in receipt['tested_method_choices'] if c['trial_ref']==receipt['source_ref'])
                final=sample_reply('method','_question')
                final.update(disposition='design',method_id=None,pilot=None,research_design=choice['method_design'],validation=dict(
                    method_version=choice['method_version'],trial_ref=choice['trial_ref'],finding='Synthetic execution matched; formal execution remains unapproved.'))
                raw=dict(content=json.dumps(final),tool_calls=[])
        cs=[dict(id=c['id'],type='function',function=dict(name=c['name'],arguments=json.dumps(c['args']))) for c in raw['tool_calls']]
        msg=dict(role='assistant',content=raw['content'],tool_calls=cs or None)
        return dict(content=msg['content'],tool_calls=msg['tool_calls'],provider_message=msg,finish_reason='tool_calls' if cs else 'stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',sender)
    async def run():
        app=create_app()
        base='/api/v2/research-lab/projects/'+project
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                panel=await client.get(base+'/team-review')
                version=panel.json()['review_version']
                queued=await client.post(base+'/team-review/jobs',json=dict(review_version=version,allow_role_projection=True))
                assert queued.status_code==202,queued.text
            deadline=monotonic()+50
            while monotonic()<deadline:
                job,=worker.jobs(e.ws.root,project)
                if job.state in ('completed','blocked','needs_reconciliation') or job.reason=='platform_execution_blocked' or 'rejected' in job.reason:break
                await asyncio.sleep(.025)
            proof=dict(calls=calls,job=job.model_dump(),real_model_calls=0)
            (e.ws.root.parent/'source-plan-service-proof.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
            assert job.state=='completed',proof
            with closing(sqlite3.connect(e.ws.root/('team-review-'+version+'.sqlite'))) as db:
                state=summary.status(db,version)
                assert state['state']=='summarized',state
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                response=await client.post(base+'/team-review/plan',json=dict(review_version=version,summary_receipt=state['receipt']))
                assert response.status_code==200,response.text
                result=response.json()
                assert result.get('kind')!='role_design_preview',result
                formal=(await client.get(base+'/plan')).json()
                assert formal['current'],formal
                assert (await client.get(base)).status_code==200
                assert (await client.get(base+'/intent-alignment')).json()['confirmed']
            assert len(trials)==1
            assert intent_alignment.read(e.ws.root,project)==confirmation
            assert e.f.read(project)['dataset_id'] is None
            assert review.context(e.ws.root,project)[2]==version
            compiled=e.f._current_plan(project)[1]
            assert compiled['dataset_id']==chosen_id
            assert not compiled['approved'] and not compiled['execution_started']
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals','flow_v2_starts','chain_compute_links'):
                    assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
            # Reuse the actual paid lookup; revocation must invalidate it and the plan.
            with closing(sqlite3.connect(e.ws.root/('team-review-'+version+'.sqlite'))) as db:
                method=next(t for t in dispatch.status(db,version)['tasks'].values() if t['role']=='method')
                sent=dispatch._sent(dispatch._history(db,version),method['task_id'])['request']
                from app.research_lab import specialist_rounds
                rows=specialist_rounds.history(db,['role_local_tools',version,'method',sent['binding']])
                history=tools.consumed_history(db,version,method['task_id'],sent['binding'],len(rows)//2-1)
                rejected=next(x['result'] for x in history if x['result'].get('operation')=='material_lookup' and x['result']['status']=='rejected')
                assert rejected['code']=='material_not_authorized'
                lookup=next(x['result'] for x in history if x['result'].get('operation')=='material_lookup' and x['result']['status']=='available')
            e.f.register_dataset(e.f._source(chosen_id).model_copy(update=dict(research_allowed=False)))
            e.f.register_data_facts(dict(registration['facts'],research_allowed=False))
            with pytest.raises(ValueError,match='permission|registration record mismatch'):
                tools.require_current_result(e.ws.root,dict(project=project,review_version=version),lookup)
            invalid=dialogue.read_plan(e.ws.root,project)
            assert not invalid['current'] and 'research_permission_denied' in invalid['reasons']
            e.f.register_dataset(e.f._source(chosen_id).model_copy(update=dict(research_allowed=True)))
            e.f.register_data_facts(registration['facts'])
            source=e.f._source(chosen_id)
            with (e.ws.root/source.snapshot).open('ab') as stream:
                stream.write(b'changed-snapshot')
            with pytest.raises(ValueError,match='snapshot|registration record mismatch'):
                tools.require_current_result(e.ws.root,dict(project=project,review_version=version),lookup)
            invalid=dialogue.read_plan(e.ws.root,project)
            assert not invalid['current'] and 'snapshot_changed' in invalid['reasons']
            with closing(sqlite3.connect(e.ws.root/('team-review-'+version+'.sqlite'))) as db:
                original=tools.validate_source(db,version,lookup['original_ref'])
                assert original['value']==lookup['value']
            if source_kind=='qdc':
                old_job=worker.jobs(e.ws.root,project)[0].model_dump()
                new_input=dict(expected_version=version,source_message_id='c'*64,
                    text='The QDC main library is now available. Continue the same original question.',
                    source_kind='manual_developer_transcription',confirm_official_model=True)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
                    accepted=await client.post(base+'/team-review/research-inputs',json=new_input)
                    assert accepted.status_code==201,accepted.text
                    duplicate=await client.post(base+'/team-review/research-inputs',json=new_input)
                    assert duplicate.json()==accepted.json()
                new_version=review.context(e.ws.root,project)[2]
                assert new_version!=version
                next_packet=transport.lead_start_context(e.ws.root,project,new_version,old_job['chain_id'])
                assert 'research_input' in next_packet['materials']
                assert worker.jobs(e.ws.root,project)[0].model_dump()==old_job
                assert e.f.read(project)['dataset_id'] is None
    asyncio.run(run())
