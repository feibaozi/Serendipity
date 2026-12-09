"""Registered method compiler: fixed model decisions and actual SDK/tools, no formal execution."""
from copy import deepcopy
from contextlib import closing
import sqlite3
import pytest
from app.api import research_team_tools as tools
from test_research_lab_dialogue_u2 import env


def test_role_registered_execution_contract_is_explicit_and_strict():
    from app.research_lab.specialist_pilot import ResearchDesign
    raw=dict(evidence_refs=['tool:'+'a'*64],steps=['Apply the chosen program.'],output='Mapped output table.',stop='Await calculation approval.',
        execution=dict(method_id='registered_table_program_v1',tool_version='task_tool:'+'b'*64,
            inputs=dict(sample=dict(source_ref='tool:'+'a'*64,mapping=dict(left='volume',right='close'))),
            budget=dict(max_rows=1000,max_columns=8,max_tables=2,max_steps=4,max_input_bytes=1000000,max_output_bytes=1000000,sql_vm_steps=100000)))
    assert ResearchDesign.model_validate(raw).model_dump()==raw
    for key in raw['execution']['budget']:
        bad=deepcopy(raw);bad['execution']['budget'].pop(key)
        with pytest.raises(ValueError):ResearchDesign.model_validate(bad)
    bad=deepcopy(raw);bad['execution']['program']={}
    with pytest.raises(ValueError):ResearchDesign.model_validate(bad)


@pytest.mark.parametrize('change',['tool_version','budget','mapping','program'])
def test_changed_choice_cannot_use_an_unrelated_tested_design(change):
    from app.research_lab.registered_table_method import freeze
    design=dict(evidence_refs=['tool:'+'a'*64],steps=['Use this input.'],output='A table.',stop='Await review.',
        execution=dict(method_id='registered_table_program_v1',tool_version='task_tool:'+'b'*64,
            inputs=dict(sample=dict(source_ref='tool:'+'a'*64,mapping=dict(left='volume',right='close'))),
            budget=dict(max_rows=1000,max_columns=8,max_tables=2,max_steps=4,max_input_bytes=1000000,max_output_bytes=1000000,sql_vm_steps=100000)))
    from app.research_lab.planning import seal
    item=dict(reply=dict(validation=dict(method_version=seal(design),trial_ref='prototype:'+'d'*64)))
    if change=='tool_version':design['execution']['tool_version']='task_tool:'+'c'*64
    elif change=='budget':design['execution']['budget']['max_rows']=2000
    elif change=='mapping':design['execution']['inputs']['sample']['mapping']['left']='adj_factor'
    else:design['steps']=['Another program design.']
    with pytest.raises(ValueError,match='registered_method_requires_exact_trial'):
        freeze(None,'p','v',item,design,None)


def test_compile_registered_spec_binds_program_hash_and_has_no_legacy_defaults(tmp_path):
    from app.research_lab.registered_table_method import compile_plan
    from app.research_lab.planning import seal
    from test_registered_table_execution import scene
    _,spec=scene(tmp_path)
    binding=dict(registered_spec=spec,registered_spec_hash=seal(spec),design=dict(output='Mapped output.'))
    plan=compile_plan(binding)
    assert plan['program_hash']==seal(spec['program'])
    assert plan['method_defaults']=={} and 'method_admission' not in plan
    assert plan['method_validation_status']=='synthetic_trial_matched' and plan['validation_status']=='exploratory'
    assert plan['execution_spec']==spec and not plan['approved'] and not plan['execution_started']
    changed=deepcopy(binding);changed['registered_spec']['budget']['max_rows']+=1
    with pytest.raises(ValueError,match='registered_spec_binding_changed'):compile_plan(changed)


@pytest.mark.parametrize('kind,arrow_type,expected',[
    ('number','int64',True),('number','string',False),('boolean','bool',True),('boolean','int64',False),
    ('label','date32',True),('label','binary',False)])
def test_declared_input_types_require_actual_arrow_compatibility(kind,arrow_type,expected):
    import pyarrow as pa
    from app.research_lab.registered_table_method import _compatible
    types=dict(int64=pa.int64(),string=pa.string(),bool=pa.bool_(),date32=pa.date32(),binary=pa.binary())
    assert _compatible(kind,types[arrow_type]) is expected

def test_registered_program_actual_trial_to_same_question_plan_service(env,monkeypatch):
    registered_project_service(env,monkeypatch)


def registered_project_service(env,monkeypatch,*,on_plan=None):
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
    from app.research_lab.registered_table_execution import METHOD
    from app.research_lab.understanding_v2 import method_contract
    from test_research_lab_dialogue_u2 import ROUTE,quote,grant,invoke
    from test_research_lab_data_registration import snapshot,commit
    from test_team_dispatch import sample_reply
    from test_team_dispatch_summary import answer
    from test_team_prototype_runner import sample
    e=env
    registration=commit(SimpleNamespace(f=e.f,path=snapshot(e.ws.root.parent/'registered-plan-input.parquet')))
    chosen_id=registration['dataset_id']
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
        execution=dict(method_id=METHOD,tool_version='task_tool:'+'0'*64,
            inputs=dict(sample=dict(source_ref='tool:'+'0'*64,mapping=dict(left='volume',right='close'))),
            budget=dict(max_rows=1000,max_columns=8,max_tables=2,max_steps=4,max_input_bytes=1000000,max_output_bytes=1000000,sql_vm_steps=100000)))
    def sender(route,wire,output,*,before_send,build_messages,native_request=False):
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
                                completion_criteria='Cite the actual adoption receipt and coverage limitations.',refs=sorted(body['materials']),depends_on=[],method_delivery=None),
                            dict(task_ref='method',role='method',goal='Design and trial a method using the data selection.',
                                completion_criteria='Return a trial-backed compilable design.',refs=sorted(body['materials']),depends_on=['data'],method_delivery='validated_method')]))
                else:
                    evidence=body['current_business_request']['evidence']
                    decision=answer(evidence,'prepare_plan')
                    for item in decision['items']:
                        item.update(plan_readiness='ready')
                    raw=dict(business_decision=decision)
            elif slot=='data':
                raw=dict(tool_request=dict(op='catalogue_inspect',dataset_id=chosen_id))
            elif slot=='tool_data':
                history=data_history()
                if history[-1]['result']['operation']=='catalogue_inspect':
                    raw=dict(tool_request=dict(op='catalogue_profile',dataset_id=chosen_id,symbol_field='stock_code',date_field='trade_date',
                        fields=['volume','close','adj_factor'],symbols=registration['facts']['symbols'],
                        start=registration['facts']['calendar'][0],end=registration['facts']['calendar'][-1]))
                elif history[-1]['result']['operation']=='catalogue_profile':
                    assert history[-1]['result']['scan_complete'] and history[-1]['result']['matching_rows']==30
                    raw=dict(tool_request=dict(op='catalogue_adopt',inspect_refs=[history[0]['ref']],reason='Select the actual registered input after bounded qualification.'))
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
                    design['execution']['inputs']['sample']['source_ref']=receipt['source_ref']
                    raw=tool('capabilities',dict(op='prototype_capabilities'))
            elif result['operation']=='prototype_capabilities':
                spec=sample()
                raw=tool('define',dict(op='prototype_define',definition=dict(name='difference',inputs=['sample'],steps=spec['steps'],output=spec['output'])))
            elif result['operation']=='prototype_define':
                design['execution']['tool_version']=result['tool']['version']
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
            deadline=monotonic()+120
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
            assert compiled['method_binding']==METHOD and compiled['method_defaults']=={}
            from app.research_lab.planning import seal
            assert compiled['program_hash']==seal(compiled['execution_spec']['program'])
            spec=compiled['execution_spec']
            assert spec['method']==METHOD and spec['tool']['version']==design['execution']['tool_version']
            assert spec['inputs']['sample']['mapping']==dict(left='volume',right='close')
            assert spec['source']['dataset_id']==chosen_id
            assert spec['budget']==design['execution']['budget']
            assert 'expectation' not in spec and len(spec['output_schema'])==3
            assert not compiled['approved'] and not compiled['execution_started']
            with e.ws.connection(readonly=True) as db:
                for table in ('flow_v2_approvals','flow_v2_starts','chain_compute_links'):
                    assert db.execute('SELECT count(*) FROM '+table).fetchone()[0]==0
            if on_plan is not None:
                await on_plan(e,app,project,compiled)
                return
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
    asyncio.run(run())
