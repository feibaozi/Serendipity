from copy import deepcopy
import json

import pytest

from app.research_lab import team_work_assignment as assignment, team_workspace as ws, team_workspace_roles as roles
from app.research_lab.planning import canonical
from test_team_work_assignment_contract import contract


def small_contract():
    packet, decision, scope = contract()
    scope['materials'].update(_question='Original question', unrelated='PRIVATE_UNRELATED_MATERIAL')
    scope['source_versions'].update(_question='q1', unrelated='u1')
    packet.update(deepcopy(scope), assignment_scope_protocol=assignment.SCOPE_PROTOCOL,
                  task_material_protocol=assignment.TASK_MATERIAL_PROTOCOL)
    decision['tasks'][0]['refs']=['dataset']
    return packet, decision, scope


def test_new_task_scope_is_subset_and_omission_does_not_send_all_materials():
    packet, decision, scope=small_contract()
    tasks,_=assignment.plan('v',packet,decision,scope,dict(tasks={}))
    assert tasks[0]['refs']==['dataset']
    del decision['tasks'][0]['refs']
    tasks,_=assignment.plan('v',packet,decision,scope,dict(tasks={}))
    assert tasks[0]['refs']==['_question']
    assert 'refs' not in decision['tasks'][0]
    decision['tasks'][0]['refs']=['outside']
    with pytest.raises(ValueError):
        assignment.plan('v',packet,decision,scope,dict(tasks={}))


def test_scoped_workspace_method_contract_uses_task_instructions_not_full_public_text():
    packet,decision,scope=small_contract()
    compiled,_=assignment.plan('v',packet,decision,scope,dict(tasks={}))
    task_id=compiled[0]['task_id']
    event=dict(owner_work_id='owner',owner_step_binding='step',owner_result_binding='result',producer={},
               task_material_protocol=assignment.TASK_MATERIAL_PROTOCOL,input_scope=scope)
    item=assignment._item(event,compiled[0])['item']
    assigned=canonical(dict(task_id=task_id,goal=compiled[0]['goal'],completion_criteria=compiled[0]['completion_criteria'],
                            task_material_protocol=assignment.TASK_MATERIAL_PROTOCOL))
    state=dict(project='notebook',version='v',question='Original question',sources=scope['materials'],
        source_versions=scope['source_versions'],items={
            'task/'+task_id:item,
            'scope':dict(kind='confirmed',text='PRIVATE_UNRELATED_SCOPE',refs=['unrelated']),
            'delivery':dict(kind='open',text='PRIVATE_UNRELATED_DELIVERY',refs=['unrelated'])},
        work={},decisions={},progress={},peer_revisions={})
    with pytest.raises(ValueError,match='references outside'):
        ws._task(state,'method','task/'+task_id,['_question','dataset'],assigned,None,['scope','delivery'])
    task=ws._task(state,'method','task/'+task_id,['_question','dataset'],assigned,None,[])
    assert not task['context']
    delivery=roles._delivery_contract(task)
    assert compiled[0]['completion_criteria'] in delivery['text']
    assert 'PRIVATE_UNRELATED' not in canonical(task)
    assert delivery['source']=='lead_proposed'
    # Unrelated source changes do not stale this task; selected source changes do.
    assert ws._current_inputs(state,task)
    state['source_versions']['unrelated']='u2'
    assert ws._current_inputs(state,task)
    state['source_versions']['dataset']='d2'
    assert not ws._current_inputs(state,task)

from contextlib import closing
import sqlite3
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner, team_summary_work
from test_team_lead_owner_transport import initial_owner, accept, env, lead_start
from test_team_dispatch import sample_reply


@pytest.mark.parametrize('changed_source',[False,True])
def test_real_owner_task_feedback_preserves_scope_and_original_owner(initial_owner,changed_source):
    s=initial_owner
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Metadata only.',minimum_delivery='Scoped limits.',
        assignments=[dict(task_ref='initial',role='data',goal='Read metadata.',completion_criteria='Cite limits.',
                          refs=['dataset'],depends_on=[],method_delivery=None)])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        first,=dispatch.status(db,s['version'])['tasks'].values()
        sent=dispatch.dispatch(db,s['version'],first['task_id'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',sent)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],first['task_id'],binding=sent['binding'],reply=raw)
        episode=team_summary_work.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    assert packet['task_material_protocol']==assignment.TASK_MATERIAL_PROTOCOL
    accept(s,packet,dict(assign_work=dict(reason='Check another metadata limitation.',approach='Read selected metadata.',
        decision_use='Determine whether there is enough evidence.',tasks=[dict(task_ref='narrow',role='data',
        goal='Read only assigned metadata.',completion_criteria='Cite the selected source.',refs=['dataset'],depends_on=[],method_delivery=None)])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        current=dispatch.status(db,s['version'])
        added,=[job for job in current['tasks'].values() if job.get('owner_assignment')]
        original=deepcopy(added)
        request=dispatch.dispatch(db,s['version'],added['task_id'])
    invalid = sample_reply('data','dataset') if changed_source else dict(unrecognized='fixed invalid role reply')
    s['outputs'].append(invalid)
    assert s['provider'].role('data',request)==invalid
    with closing(sqlite3.connect(s['path'])) as db,db:
        if changed_source:
            result=dispatch.collect(db,s['version'],added['task_id'],binding=request['binding'],reply=invalid)
            notebook=ws.view(db,result['notebook'])
            changed=json.loads(notebook['sources']['dataset']);changed['engineering_revision']='new synthetic metadata'
            ws.correct_source(db,notebook['project'],parent=notebook['head'],ref='dataset',value=canonical(changed),
                              reason='Fixed engineering source revision.')
        else:
            result=dispatch.collect(db,s['version'],added['task_id'],binding=request['binding'],
                error='Fixed invalid role schema.',rejected_reply=invalid)
            assert result['tasks'][added['task_id']]['state']=='failed'
        result=dispatch.status(db,s['version'])
        feedback=dispatch.feedback(db,s['version'],added['task_id'],expected_head=result['head'],
            binding=request['binding'],issue='fixed-feedback',kind='progress' if changed_source else 'format',
            evidence_ref='dataset' if changed_source else None,note='Recheck the selected source or response schema.')
        assert feedback['action']==('continue' if changed_source else 'correct')
        revised=dispatch.status(db,s['version'])['tasks'][added['task_id']]
        for key in ('owner_assignment','owner_assignment_signature','task_material_protocol','scope_application','input_scope'):
            assert revised[key]==original[key]
        next_request=dispatch.dispatch(db,s['version'],added['task_id'])
        frozen=dispatch._sent(dispatch._history(db,s['version']),added['task_id'])['task']
        assert set(frozen['materials'])=={'_question','dataset'}
        assert json.loads(frozen['assignment'])['task_material_protocol']==assignment.TASK_MATERIAL_PROTOCOL
        old=assignment.selected_scope(db,s['version'],added['task_id'],request_binding=request['binding'])
        new=assignment.selected_scope(db,s['version'],added['task_id'],request_binding=next_request['binding'])
        assert old['scope']['materials']['dataset']==original['input_scope']['materials']['dataset']
        if changed_source:
            assert old['scope']['source_versions']['dataset']!=new['scope']['source_versions']['dataset']
            assert 'engineering_revision' in new['scope']['materials']['dataset']
        else:
            assert old['scope']==new['scope']

@pytest.fixture
def lead_start(env,monkeypatch):
    import getpass
    from app.api import research_role_transport as transport, research_team_round as rounds
    from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
    from test_research_lab_dialogue_u2 import ROUTE
    project=env.f.create('Synthetic metadata task scope acceptance.',env.d['dataset_id'])
    chain=ResearchChain(env.ws).create(project,TEAM_OBSERVATION_LIMITS,confirmed_by=getpass.getuser(),
        ttl_seconds=600,mode='live',team_authorization='a'*64,role_design=True)
    monkeypatch.setattr(transport.model_channel,'configured_route',lambda:ROUTE)
    question,materials,version,path=rounds.context(env.ws.root,project)
    return dict(root=env.ws.root,workspace=env.ws,project=project,chain=chain,question=question,
                materials=materials,version=version,path=path,calls=[])


