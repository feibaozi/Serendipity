"""A fully applied owner assignment can supplement its unfinished current round."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.api.research_team_round import lead_request,_record_round_owner
from app.research_lab import team_dispatch as dispatch,team_owner_work as owner,team_research_rounds as research
from app.research_lab import team_stalled_work as stalled,team_action_repair as action,team_rejection as rejection
from app.research_lab.planning import canonical,seal
from test_team_lead_owner_work import decision,paid,progress
from test_team_dispatch import sample_reply


def assigned(db):
    question='Check the synthetic material boundary.'
    materials=dict(catalog='Reviewed synthetic evidence.',team_capabilities=canonical(dict(
        dispatch_policy='research_continuation_v1',role_design=True,authorized_to_execute=False)))
    bare=lead_request(question,materials,'v')
    dispatch.bootstrap(db,'v',project='fixture',question=question,materials=materials,
        lead_request_binding=seal(bare),authorization_binding=seal(['fixture-authorization']))
    first=dispatch._history(db,'v')[0]
    work=owner.ensure(db,'v','fixture',dict(stage='lead',request_binding=seal(bare)),
        dict(stage='lead',prepare_binding=first['binding']))
    packet=owner.prepare(db,'v',work);initial=decision();initial['assignments'][0]['method_delivery']=None
    owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(business_decision=initial),producer=paid(packet))
    publication=dispatch.require_primary_publication(db,'v')
    current=research.publish(db,'v','fixture',publication['binding'])
    task=current['task_ids'][0];sent=dispatch.dispatch(db,'v',task)
    dispatch.checkpoint(db,'v',task,binding=sent['binding'],progress=progress()['task_progress'])
    sent=dispatch.dispatch(db,'v',task)
    with pytest.raises(ValueError) as caught:
        dispatch.checkpoint(db,'v',task,binding=sent['binding'],progress=progress()['task_progress'])
    raw=dict(task_progress=progress()['task_progress'])
    dispatch.collect(db,'v',task,binding=sent['binding'],error=str(caught.value),rejected_reply=raw)
    base=action.base(db,'v',task,project='fixture')
    rejection.record(db,'v','task_action',base['origin_ticket'],raw=raw,
        errors=rejection.safe_action_errors(base,raw,caught.value),producer=base['origin_producer'],origin=base)
    repair=rejection.prepare(db,'v','task_action',base['origin_ticket'],base_request=base,project='fixture')
    action.receive(db,'v',task,packet=repair,raw=dict(hold=True,reason='Need an independent evidence check.',
        reopen_when='New evidence is available.'),producer=dict(slot='repair_data',ticket=rejection.ticket('fixture',repair),wire_hash='a'*64))
    family=rejection.replay(db,'v','task_action',base['origin_ticket'])
    source=dict(stage='task_action',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
    selected=stalled.select_episode(db,'v','fixture',source,legacy_debt=[])
    work=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
    packet=owner.prepare(db,'v',work)
    response=dict(assign_work=dict(reason='Get independent evidence before deciding the failed task.',continuation=None,
        tasks=[dict(task_ref='extra-evidence',role='data',goal='Check a different synthetic evidence boundary.',
            completion_criteria='Cite exact scope and limitations.',refs=['catalog'],depends_on=[],method_delivery=None)]))
    owner.receive(db,'v',work,step_binding=packet['binding'],raw=response,producer=paid(packet))
    receipt=owner.require_result(db,'v',work,packet['binding'])
    assert receipt['output_kind']=='assign_work' and receipt['application']['kind']=='assign_work'
    return current,receipt['application']['binding']


def test_attach_real_stalled_owner_assignment_keeps_round_open_and_original_publication(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,publication=assigned(db)
        prefix={row['binding'] for row in dispatch._history(db,'v') if row['binding']!=publication}
        attached=research.attach_assignment(db,'v','fixture',current['round_id'],publication)
        assert attached['publication_binding']==current['publication_binding']
        assert attached['published_task_ids']==current['task_ids']
        assert len(attached['task_ids'])==len(current['task_ids'])+1
        new=next(task for task in attached['task_ids'] if task not in current['task_ids'])
        assert attached['ready_binding'] is None and not attached['replies']
        assert not attached['resolution_ready'] and not attached['stopped_slots']
        assert research.attach_assignment(db,'v','fixture',current['round_id'],publication)==attached
        actual=research._publication(db,'v','fixture',publication)[0]['event']
        packet=owner.require_known_result(db,'v',actual['owner_work_id'],actual['owner_step_binding'])['packet']
        _record_round_owner(db,'v','fixture',packet)
        _record_round_owner(db,'v','fixture',packet)
        assert len(research.rounds(db,'v','fixture'))==1
        assert research.rounds(db,'v','fixture')[current['round_id']]==attached
        frozen=research.rounds(db,'v','fixture',dispatch_prefix=prefix)[current['round_id']]
        assert frozen['task_ids']==current['task_ids'] and not frozen['assignment_attachments']
        sent=dispatch.dispatch(db,'v',new)
        dispatch.collect(db,'v',new,binding=sent['binding'],reply=sample_reply('data','catalog'))
        observed=research.collect(db,'v','fixture',current['round_id'],new,dispatch._history(db,'v')[-1]['binding'])
        assert set(observed['replies'])=={new} and observed['ready_binding'] is None
        assert research.attach_assignment(db,'v','fixture',current['round_id'],publication)==observed


def test_attach_rejects_wrong_project_and_unapplied_or_duplicate_members(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        current,publication=assigned(db)
        for project,binding in [('other',publication),('fixture','a'*64),('fixture',current['publication_binding'])]:
            with pytest.raises(ValueError):research.attach_assignment(db,'v',project,current['round_id'],binding)
        attached=research.attach_assignment(db,'v','fixture',current['round_id'],publication)
        event={key:value for key,value in attached['assignment_attachments'][0].items() if key!='binding'}
        event['task_ids']=deepcopy(current['task_ids'])
        with pytest.raises(ValueError):research._require_attached_assignment(db,'v','fixture',event)
