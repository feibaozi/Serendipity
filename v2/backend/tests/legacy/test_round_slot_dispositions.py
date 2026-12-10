"""Actual owner decisions dispose round slots without manufacturing formal replies."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.research_lab import team_dispatch as dispatch,team_owner_work as owner,team_research_rounds as research
from app.research_lab import team_stalled_work as stalled
from test_team_stalled_owner_domain import terminal,replacement
from test_team_lead_owner_work import paid
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer
from app.research_lab import team_summary_work


def scene(db):
    tasks,source=terminal(db)
    publication=dispatch.require_primary_publication(db,'v')
    current=research.publish(db,'v','fixture',publication['binding'])
    selected=stalled.select_episode(db,'v','fixture',source,legacy_debt=[])
    work=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
    return tasks,current,work,owner.prepare(db,'v',work)


def decide(db,work,packet,choice):
    state=owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(business_decision=choice),producer=paid(packet))
    assert state['state']=='completed'
    return owner.require_result(db,'v',work,packet['binding'])


def collect(db,round_id,task,role):
    sent=dispatch.dispatch(db,'v',task)
    dispatch.collect(db,'v',task,binding=sent['binding'],reply=sample_reply(role,'catalog'))
    return research.collect(db,'v','fixture',round_id,task,dispatch._history(db,'v')[-1]['binding'])


def test_replacement_inherits_slot_but_requires_new_formal_reply(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,current,work,packet=scene(db)
        original=deepcopy(current['task_ids']);prefix={row['binding'] for row in dispatch._history(db,'v')}
        receipt=decide(db,work,packet,replacement(packet,tasks))
        changed=research.record_stalled_disposition(db,'v','fixture',receipt)
        new=dispatch.status(db,'v')['tasks'][tasks['data']]['replaced_by']
        assert changed['published_task_ids']==original
        assert new in changed['task_ids'] and tasks['data'] not in changed['task_ids']
        assert not changed['replies'] and changed['ready_binding'] is None and not changed['resolution_ready']
        assert research.record_stalled_disposition(db,'v','fixture',receipt)==changed
        assert research.publish(db,'v','fixture',current['publication_binding'])==changed
        frozen=research.rounds(db,'v','fixture',dispatch_prefix=prefix)[current['round_id']]
        assert frozen['task_ids']==original and frozen['slot_dispositions']==[]
        changed=collect(db,current['round_id'],new,'data')
        assert changed['ready_binding'] is None
        changed=collect(db,current['round_id'],tasks['method'],'method')
        assert changed['ready_binding'] and set(changed['replies'])==set(changed['task_ids'])
        assert changed['published_task_ids']==original and changed['review'] is None
        episode=team_summary_work.select_episode(db,'v','fixture')
        final_work=owner.ensure(db,'v','fixture',episode['stage_origin'],episode['activation'])
        final_packet=owner.prepare(db,'v',final_work)
        evidence=final_packet['current_business_request']['evidence']
        assert set(item['task_id'] for item in evidence['items'])==set(changed['task_ids'])
        result=owner.receive(db,'v',final_work,step_binding=final_packet['binding'],
            raw=dict(business_decision=answer(evidence)),producer=paid(final_packet))
        assert result['state']=='completed'
        reviewed=research.record_review(db,'v','fixture',current['round_id'],final_work,final_packet['binding'])
        assert reviewed['review']['phase']=='applied' and reviewed['resolution_review'] is None



def test_stopped_slots_keep_missing_work_and_only_enable_resolution(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,current,work,packet=scene(db)
        choice=dict(action='stop_affected',reason='Stop unresolved tasks; no scientific conclusion.',affected_task_ids=[tasks['data'],tasks['method']])
        receipt=decide(db,work,packet,choice)
        resolved=research.record_stalled_disposition(db,'v','fixture',receipt)
        assert set(resolved['stopped_slots'])==set(current['task_ids'])
        assert resolved['task_ids']==current['task_ids'] and resolved['replies']=={}
        assert resolved['resolution_ready'] and resolved['ready_binding'] is None and resolved['review'] is None
        assert set(resolved['unreceived_task_ids'])==set(current['task_ids'])
        assert research.record_stalled_disposition(db,'v','fixture',receipt)==resolved
        with pytest.raises(ValueError):research.record_review(db,'v','fixture',current['round_id'],work,packet['binding'])
        episode=team_summary_work.select_episode(db,'v','fixture')
        assert episode is not None
        final_work=owner.ensure(db,'v','fixture',episode['stage_origin'],episode['activation'])
        final_packet=owner.prepare(db,'v',final_work)
        evidence=final_packet['current_business_request']['evidence']
        assert evidence['review_scope']['mode']=='incomplete_resolution'
        outcome=owner.receive(db,'v',final_work,step_binding=final_packet['binding'],
            raw=dict(business_decision=answer(evidence,'stop_round')),producer=paid(final_packet))
        assert outcome['state']=='completed'
        resolved=research.record_review(db,'v','fixture',current['round_id'],final_work,final_packet['binding'])
        assert resolved['resolution_review']['phase']=='applied'
        assert resolved['ready_binding'] is None and resolved['review'] is None
        assert research.record_review(db,'v','fixture',current['round_id'],final_work,final_packet['binding'])==resolved



def test_disposition_requires_exact_completed_owner_and_sealed_application(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        tasks,current,work,packet=scene(db)
        receipt=decide(db,work,packet,replacement(packet,tasks))
        tampered=deepcopy(receipt);tampered['application']['binding']='a'*64
        with pytest.raises(ValueError):research.record_stalled_disposition(db,'v','fixture',tampered)
        changed=research.record_stalled_disposition(db,'v','fixture',receipt)
        event={key:value for key,value in changed['slot_dispositions'][0].items() if key!='binding'}
        event['replacement_task_id']='invented-successor'
        with pytest.raises(ValueError):research._require_slot_event(db,'v','fixture',event)
