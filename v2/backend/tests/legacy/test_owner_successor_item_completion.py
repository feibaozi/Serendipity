"""Complete an accepted replacement's item without replaying its business choice."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_dispatch as team, team_owner_work as owner, team_workspace as ws
from app.research_lab import team_primary_repair as primary, team_rejection as rejection, team_stalled_work as stalled
from app.research_lab.planning import canonical, seal
from team_primary_fixture import current_primary
from test_team_dispatch import sample_reply


@pytest.fixture
def replacement(monkeypatch):
    opened=[]
    def create(role='data',*,legacy=False,refs=None):
        db=sqlite3.connect(':memory:');opened.append(db)
        materials=dict(dataset=canonical(dict(dispatch_policy='research_continuation_v1')),
            selected='Authorized selected synthetic metadata.',unselected='PRIVATE_UNSELECTED_SYNTHETIC_METADATA')
        published=current_primary(db,'v',question='Synthetic successor visibility.',materials=materials,
            decision=dict(initial_answer='Read metadata.',minimum_delivery='Evidence and limits.',assignments=[dict(
                task_ref='old',role='data',goal='Read selected metadata.',completion_criteria='Cite limits.',
                refs=['selected'],depends_on=[],method_delivery=None)]))
        old=published['task_ids']['old'];request=team.dispatch(db,'v',old)
        bad=sample_reply('data','selected');bad['limits'][0]['refs']=['INVALID_SYNTHETIC_REF']
        team.collect(db,'v',old,binding=request['binding'],error='Fixed invalid reference',rejected_reply=bad)
        base=primary.base(db,'v',old,project='local-domain-fixture')
        rejection.record(db,'v','primary',base['origin_ticket'],raw=bad,errors=rejection.safe_primary_errors(base,bad,ValueError()),
            producer=base['origin_producer'],origin=base)
        repair=rejection.prepare(db,'v','primary',base['origin_ticket'],base_request=base,project='local-domain-fixture')
        family=rejection.receive(db,'v','primary',base['origin_ticket'],binding=repair['binding'],
            raw=dict(hold=True,reason='Need a different concrete task.',reopen_when='A different author approach.'),
            producer=dict(slot='repair_data',ticket=rejection.ticket('local-domain-fixture',repair),wire_hash='a'*64),status='hold',errors=None)
        source=dict(stage='primary',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
        episode=stalled.select_episode(db,'v','local-domain-fixture',source,legacy_debt=[])
        wid=owner.ensure(db,'v','local-domain-fixture',episode['stage_origin'],episode['activation'])
        packet=owner.prepare(db,'v',wid)
        raw=dict(business_decision=dict(action='replace_task',reason='Fixed author scope decision.',
            new_task=dict(role=role,goal='Review selected metadata independently.',completion_criteria='Cite evidence and limits.',
                refs=['selected'] if refs is None else refs,depends_on=[],approach='Author chooses how to review.',
                decision_use='Determine the supported limits.',method_delivery='candidate' if role=='method' else None),redirects=[]))
        producer=dict(slot='owner_work',ticket=owner.ticket(packet),wire_hash=seal(packet))
        writer=ws.add_owner_successor_item;writer_protocols=[]
        def checked_writer(*args,**kwargs):
            writer_protocols.append(kwargs['task_material_protocol'])
            return writer(*args,**kwargs)
        def original_writer(conn,project,task_id,predecessor_task_id,creator,text,refs,input_scope,*,task_material_protocol):
            return ws._append(conn,ws.view(conn,project),dict(op='add_item',target='task/'+task_id,task_id=task_id,
                predecessor_task_id=predecessor_task_id,creator=creator,input_scope=deepcopy(input_scope),
                item=dict(kind='open',text=text,refs=list(refs),scope_refs=sorted(input_scope['materials']))))
        with monkeypatch.context() as scoped:
            scoped.setattr(ws,'add_owner_successor_item',original_writer if legacy else checked_writer)
            result=owner.receive(db,'v',wid,step_binding=packet['binding'],raw=raw,producer=producer)
        s=dict(db=db,wid=wid,packet=packet,raw=raw,producer=producer,result=result,writer_protocols=writer_protocols)
        if result['state']=='completed':
            state=team.status(db,'v');new=state['tasks'][old]['replaced_by']
            event=next(row for row in team._history(db,'v') if row['binding']==state['tasks'][new]['creator_application'])
            s.update(new=new,event=event,notebook=state['notebook'],original=deepcopy(ws.view(db,state['notebook'])['items']['task/'+new]))
        return s
    yield create
    for db in opened:db.close()


def complete(s,*,state=None):
    rows=team._history(s['db'],'v')
    return team._complete_owner_successor_item(s['db'],'v',s['new'],rows,state or team._state(rows))


@pytest.mark.parametrize('role',list(team.TARGET))
def test_new_owner_replacement_keeps_selected_scope_for_every_role(replacement,role):
    s=replacement(role);request=team.dispatch(s['db'],'v',s['new'])
    sent=team._sent(team._history(s['db'],'v'),s['new'])
    assert s['original']['task_material_protocol']=='owner_task_materials_v1'
    assert set(sent['task']['materials'])=={'_question','selected'}
    assert sent['task']['context']=={}
    assert 'PRIVATE_UNSELECTED_SYNTHETIC_METADATA' not in canonical(request)


@pytest.mark.parametrize('role',list(team.TARGET))
def test_existing_application_completion_is_idempotent_and_retains_original(replacement,role):
    s=replacement(role,legacy=True);db=s['db'];old_binding=s['event']['event']['item_binding']
    history=deepcopy(owner.history(db,'v',s['wid']))
    first=complete(s);head=ws.view(db,s['notebook'])['head']
    assert first==head and complete(s)==first and ws.view(db,s['notebook'])['head']==head
    assert ws.view_at(db,s['notebook'],old_binding)['items']['task/'+s['new']]==s['original']
    assert ws.view(db,s['notebook'])['items']['task/'+s['new']]['scope_refs']==['_question','selected']
    request=team.dispatch(db,'v',s['new']);assert team.dispatch(db,'v',s['new'])==request
    assert len([row for row in __import__('app.research_lab.specialist_rounds',fromlist=['history']).history(db,ws._subject(s['notebook']))
                if row['event']['op']=='owner_successor_item_completed'])==1
    assert owner.receive(db,'v',s['wid'],step_binding=s['packet']['binding'],raw=s['raw'],producer=s['producer'])['state']=='completed'
    assert owner.history(db,'v',s['wid'])==history
    assert 'PRIVATE_UNSELECTED_SYNTHETIC_METADATA' not in canonical(request)


def test_unauthorized_owner_references_still_rejected(replacement):
    s=replacement(refs=['outside-authorized-scope'])
    assert s['result']['state']=='rejected'


def test_empty_owner_attachments_bind_the_original_question(replacement):
    s=replacement(refs=[])
    assert s['result']['state']=='completed'
    assert team.status(s['db'],'v')['tasks'][s['new']]['refs']==['_question']


def test_future_writer_uses_the_verified_owner_protocol_explicitly(replacement):
    s=replacement()
    assert s['writer_protocols']==[s['packet']['task_material_protocol']]==['owner_task_materials_v1']
    with pytest.raises(ValueError,match='unknown owner successor item material protocol'):
        ws.owner_successor_item('Original goal.',['selected'],{},task_material_protocol='unknown')


@pytest.mark.parametrize('fault',['refs','text','protocol','application','non_owner'])
def test_completion_refuses_changed_task_or_application_identity(replacement,fault):
    s=replacement(legacy=True);state=team.status(s['db'],'v');job=state['tasks'][s['new']]
    before=ws.view(s['db'],s['notebook'])['head']
    if fault=='refs':job['refs']=['unselected']
    elif fault=='text':job['goal']='Changed goal'
    elif fault=='protocol':job['task_material_protocol']='unknown'
    elif fault=='application':job['creator_application']='f'*64
    else:job['creator']['effective_origin']='not_owner'
    if fault=='non_owner':assert complete(s,state=state) is None
    else:
        with pytest.raises(ValueError):complete(s,state=state)
    assert ws.view(s['db'],s['notebook'])['head']==before


@pytest.mark.parametrize('fault',['edit','work','selected_source','conflicting_completion'])
def test_completion_refuses_changed_current_item_work_source_or_completion(replacement,fault):
    s=replacement(legacy=True);db=s['db'];target='task/'+s['new'];view=ws.view(db,s['notebook'])
    if fault=='edit':
        ws._append(db,view,dict(op='add_item',target=target,item=dict(s['original'],text='Other actual edit.')))
    elif fault=='work':
        task=ws.task(db,s['notebook'],'data',target,list(view['sources']),'Fixed full-scope historical work.')
        ws.submit(db,task,{},refs=['selected'],proposal='Existing authored work.')
    elif fault=='selected_source':
        ws._append(db,view,dict(op='source',ref='selected',value='Changed selected material.'))
    else:
        complete(s)
        row=ws.view(db,s['notebook'])['owner_successor_items'][target]
        # Different application anchors cannot be claimed by the same target.
        changed=deepcopy(s['event']);changed['binding']='e'*64
        state=team.status(db,'v');state['tasks'][s['new']]['creator_application']=changed['binding']
        with pytest.raises(ValueError):
            team._complete_owner_successor_item(db,'v',s['new'],team._history(db,'v')+[changed],state)
        return
    before=ws.view(db,s['notebook'])['head']
    with pytest.raises(ValueError):team.dispatch(db,'v',s['new'])
    assert ws.view(db,s['notebook'])['head']==before


@pytest.mark.parametrize('fault',['original_item_binding','previous_item_hash','text','refs','protocol','replacement_binding'])
def test_completion_rejects_forged_representation_anchors_or_content(replacement,fault):
    s=replacement(legacy=True);db=s['db'];binding=complete(s)
    from app.research_lab import specialist_rounds
    rows=deepcopy(specialist_rounds.history(db,ws._subject(s['notebook'])))
    row=next(row for row in rows if row['binding']==binding);event=row['event']
    if fault in ('original_item_binding','previous_item_hash'):event[fault]='e'*64
    elif fault=='text':event['item']['text']='Changed author text.'
    elif fault=='refs':event['item']['refs']=['unselected']
    elif fault=='protocol':event['item']['task_material_protocol']='unknown'
    else:
        original_view=ws.view
        def conflicting_view(conn,project):
            view=original_view(conn,project)
            view['owner_successor_items']['task/'+s['new']]['event']['replacement_binding']='e'*64
            return view
        from unittest.mock import patch
        with patch.object(ws,'view',conflicting_view),pytest.raises(ValueError,match='conflicting owner successor'):
            complete(s)
        return
    with pytest.raises(ValueError,match='owner successor item completion'):
        ws._view_rows(rows,s['notebook'])
