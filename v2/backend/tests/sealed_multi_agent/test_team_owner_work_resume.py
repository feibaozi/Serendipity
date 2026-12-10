"""Actual related work resumes the same owner without rewriting a no-progress result."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_coordination as coordination,team_dispatch as dispatch,team_rejection as rejection
from app.research_lab import team_peer_update_review as work
from test_team_coordination import setup,open_case,decide
from test_team_coordination_repair import claim
from test_team_owner_work import owner,paid,progress


def paused(db,*,completion_before_result=False,third_related=False):
    ids,parent=setup(db,order=('a','b','c','d','e') if third_related else ('a','b','c','d'))
    first=dispatch.dispatch(db,'v',ids['b'])
    second=dispatch.dispatch(db,'v',ids['c'])
    case,original=open_case(db,ids,parent,related=('b','c','d') if third_related else ('b','c'))
    bad=decide(dependencies=[dict(task_id='PRIVATE_BAD_COORD_TARGET',depends_on=[])])
    coordination.receive(db,'v',case['case_id'],binding=original['binding'],raw=bad)
    repair,producer=claim(db,case['case_id'],original,bad)
    coordination.receive_repair(db,'v',case['case_id'],packet=repair,
        raw=dict(hold=True,reason='需相关任务的真实阶段依据。',reopen_when='相关任务交件。'),producer=producer)
    dispatch.collect(db,'v',ids['b'],binding=first['binding'],reply=dict(observed='第一份相关成果。',refs=['catalog'],limits=[]))
    family=deepcopy(rejection.replay(db,'v','coordination',original['binding']))
    origin=dict(stage='coordination',case_id=case['case_id'],request_binding=coordination.replay(db,'v',case['case_id'])['request_binding'])
    activation=dict(stage='coordination',request_binding=original['binding'],terminal_result_binding=family['result']['binding'],terminal_status='hold',
        works=[dict(task_id=ids['b'],work_id=dispatch.status(db,'v')['tasks'][ids['b']]['work_id'])])
    work_id=owner().ensure(db,'v','fixture',origin,activation)
    initial=owner().prepare(db,'v',work_id)
    owner().receive(db,'v',work_id,step_binding=initial['binding'],raw=progress(),producer=paid(initial))
    repeated=owner().prepare(db,'v',work_id)
    if completion_before_result:
        finish(db,ids,second)
    state=owner().receive(db,'v',work_id,step_binding=repeated['binding'],raw=progress(),producer=paid(repeated))
    assert state['state']=='no_progress'
    return ids,work_id,origin,activation,family,repeated,state,second


def finish(db,ids,packet):
    dispatch.collect(db,'v',ids['c'],binding=packet['binding'],reply=dict(observed='第二份实际相关成果，保留资料覆盖限制。',refs=['catalog'],limits=[]))
    return dispatch.status(db,'v')['tasks'][ids['c']]['work_id']


def test_second_actual_related_work_resumes_the_same_owner_and_preserves_all_old_results(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,origin,activation,family,old_packet,old_state,second=paused(db)
        assert owner().pending(db,'v','fixture')==[]
        new_work=finish(db,ids,second)
        descriptor,=owner().pending(db,'v','fixture')
        assert descriptor['owner_work_id']==work_id and descriptor['state']=='ready'
        packet=owner().prepare(db,'v',work_id)
        assert packet['activation']==activation and packet['stage_origin']==origin and packet['repair_context'] is None
        context=packet['work_resume_context']
        old=owner().require_known_result(db,'v',work_id,old_packet['binding'])
        assert context['from']==dict(step_binding=old_packet['binding'],result_binding=old['result_binding'],status='no_progress',safe_errors=old['safe_errors'])
        assert packet['parent_step_binding']==old['result_binding']
        fact,=context['works']
        assert fact['task_id']==ids['c'] and fact['work_id']==new_work
        assert fact['completion_binding']==work.work_record(db,'v',ids['c'],new_work)['completion']['binding']
        assert '第二份实际相关成果' in fact['work']['rendered_text'] and 'source_scope' not in fact['work']
        assert context['purpose']=={key:packet['current_business_request']['request'][key] for key in ('requirement','impact')}
        assert owner().replay(db,'v',work_id)['steps'][:2]==old_state['steps']
        assert rejection.replay(db,'v','coordination',activation['request_binding'])==family


def test_unrelated_work_and_old_activation_do_not_wake_no_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,_,_,_,_,old_state,_=paused(db)
        independent=dispatch.dispatch(db,'v',ids['d'])
        dispatch.collect(db,'v',ids['d'],binding=independent['binding'],reply=dict(observed='独立工作已完成。',refs=['catalog'],limits=[]))
        assert owner().pending(db,'v','fixture')==[]
        with pytest.raises(ValueError,match='runnable'):
            owner().prepare(db,'v',work_id)
        assert owner().replay(db,'v',work_id)==old_state


def test_actual_work_arriving_before_no_progress_intake_but_after_frozen_input_is_new(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,_,_,_,old_packet,_,_=paused(db,completion_before_result=True)
        new_work=dispatch.status(db,'v')['tasks'][ids['c']]['work_id']
        completion=work.work_record(db,'v',ids['c'],new_work)['completion']['binding']
        old=owner().require_known_result(db,'v',work_id,old_packet['binding'])
        completion_row=db.execute('SELECT rowid FROM specialist_rounds WHERE binding=?',(completion,)).fetchone()[0]
        result_row=db.execute('SELECT rowid FROM specialist_rounds WHERE binding=?',(old['result_binding'],)).fetchone()[0]
        assert completion_row<result_row
        packet=owner().prepare(db,'v',work_id)
        assert packet['work_resume_context']['works'][0]['work_id']==new_work


def test_already_read_second_work_is_not_new_again_relative_to_the_latest_no_progress(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,_,activation,_,_,_,second=paused(db)
        new_work=finish(db,ids,second)
        resumed=owner().prepare(db,'v',work_id)
        assert resumed['work_resume_context']['works'][0]['work_id']==new_work
        accepted=owner().receive(db,'v',work_id,step_binding=resumed['binding'],raw=progress(),producer=paid(resumed))
        assert accepted['state']=='ready'
        following=owner().prepare(db,'v',work_id)
        assert following['work_resume_context'] is None
        paused_again=owner().receive(db,'v',work_id,step_binding=following['binding'],raw=progress(),producer=paid(following))
        assert paused_again['state']=='no_progress' and paused_again['activation']==activation
        assert owner().pending(db,'v','fixture')==[]


def test_claimed_resume_keeps_its_exact_ticket_when_a_third_related_work_arrives(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,_,_,_,_,_,second=paused(db,third_related=True)
        finish(db,ids,second)
        packet=owner().prepare(db,'v',work_id)
        third=dispatch.dispatch(db,'v',ids['d'])
        dispatch.collect(db,'v',ids['d'],binding=third['binding'],reply=dict(observed='第三份实际相关成果。',refs=['catalog'],limits=[]))
        third_work=dispatch.status(db,'v')['tasks'][ids['d']]['work_id']
        descriptor,=owner().pending(db,'v','fixture')
        assert descriptor['state']=='claimed' and descriptor['packet']==packet and descriptor['ticket']==owner().ticket(packet)
        assert owner().prepare(db,'v',work_id)==packet and len(owner().replay(db,'v',work_id)['steps'])==3
        assert not any(fact['work_id']==third_work for fact in packet['work_resume_context']['works'])
        owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        following=owner().prepare(db,'v',work_id)
        assert following['work_resume_context'] is None
        assert dict(kind='related_work',task_id=ids['d'],work_id=third_work,
            completion_binding=work.work_record(db,'v',ids['d'],third_work)['completion']['binding']) in following['input_origins']


def test_resume_can_apply_business_and_all_saved_packets_remain_historically_valid(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,origin,activation,family,old_packet,old_state,second=paused(db)
        finish(db,ids,second)
        packet=owner().prepare(db,'v',work_id)
        related=owner().related_work_facts(db,'v',packet['current_business_request'])
        assert {fact['task_id'] for fact in related}=={ids['b'],ids['c']}
        for fact in related:
            scope=work.work_scope(db,'v',fact['work_id'])
            assert dict(kind='related_work',task_id=fact['task_id'],work_id=fact['work_id'],completion_binding=fact['completion_binding']) in packet['input_origins']
            assert all(packet['materials'][ref]==value and packet['source_versions'][ref]==scope['source_versions'][ref]
                       for ref,value in scope['materials'].items())
        assert dict(kind='owner_no_progress',owner_work_id=work_id,step_binding=old_packet['binding'],
            result_binding=old_state['steps'][-1]['result_binding']) in packet['input_origins']
        result=owner().receive(db,'v',work_id,step_binding=packet['binding'],
            raw=dict(business_decision=decide(dependencies=[dict(task_id=ids['a'],depends_on=[ids['c']])])),producer=paid(packet))
        assert result['state']=='completed' and result['steps'][:2]==old_state['steps']
        assert coordination.replay(db,'v',origin['case_id'])['effective_origin']=='owner_continuation'
        assert rejection.replay(db,'v','coordination',activation['request_binding'])==family
        for step in result['steps']:
            assert owner().require_step(db,'v',step['packet'],current=False)==step['packet']


@pytest.mark.parametrize('fault',['from_result','completion','work_projection','purpose'])
def test_resealed_resume_metadata_cannot_replace_actual_result_or_work(tmp_path,fault):
    from app.research_lab.planning import canonical,seal
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        ids,work_id,_,_,_,_,_,second=paused(db)
        finish(db,ids,second)
        packet=owner().prepare(db,'v',work_id)
        forged=deepcopy(packet)
        context=forged['work_resume_context']
        if fault=='from_result': context['from']['result_binding']='0'*64
        elif fault=='completion': context['works'][0]['completion_binding']=context['works'][0]['work_id']
        elif fault=='work_projection': context['works'][0]['work']['rendered_text']='forged current work opinion'
        else: context['purpose']['impact']='forged role purpose'
        forged['binding']=seal({key:value for key,value in forged.items() if key!='binding'})
        rows=owner().history(db,'v',work_id)
        body=dict(parent=rows[-2]['binding'],decision=dict(subject=['team-owner-work','v',work_id]),
            event=dict(op='claim',packet=forged,ticket=owner().ticket(forged)))
        db.execute('UPDATE specialist_rounds SET body=?,binding=? WHERE subject=? AND seq=?',
            (canonical(body),seal(body),seal(['team-owner-work','v',work_id]),len(rows)))
        with pytest.raises(ValueError):
            owner().require_step(db,'v',forged,current=False)
