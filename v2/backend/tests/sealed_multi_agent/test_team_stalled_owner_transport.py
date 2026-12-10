"""Actual paid stalled owner bridges, with full-scope successor attribution."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner, team_dispatch as dispatch
from app.research_lab import team_action_repair as action, team_rejection as rejection
from app.research_lab import team_stalled_work as stage, team_consultation as peer, team_dispatch_summary as summary
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env, lead_start, initial_owner, accept, prepare
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def progress():
    return dict(task_progress=dict(summary='已核合成资料，实际覆盖仍未知。',evidence_refs=['dataset'],
        unresolved='不能用设计说明替代正式观测。',next_action='continue',
        approach='先核来源和可回答边界。',decision_use='决定具体职责和必要限制。',wait_for=None))


@pytest.fixture
def stalled(initial_owner,request):
    s=initial_owner
    unpaid_terminal=getattr(request,'param',None)=='unpaid_terminal'
    assistance=getattr(request,'param',None)=='assistance'
    refs=sorted(s['packet']['materials'])
    first=dict(initial_answer='合成目录仅支持材料身份解释。',minimum_delivery='出处及限制。',assignments=[
        dict(task_ref='basis',role='data',goal='核材料和未证边界。',completion_criteria='给出处和缺项。',refs=refs,depends_on=[]),
        dict(task_ref='method',role='method',goal='复核前置核验方法。',completion_criteria='区分可执行和未证内容。',refs=refs,depends_on=['basis']),
        dict(task_ref='independent',role='custodian',goal='保管独立材料限制。',completion_criteria='保留现有出处。',refs=refs,depends_on=[])])
    accept(s,s['packet'],dict(business_decision=first))
    with closing(sqlite3.connect(s['path'])) as db,db:
        tasks={job['role']:tid for tid,job in dispatch.status(db,s['version'])['tasks'].items()}
        request=dispatch.dispatch(db,s['version'],tasks['data'])
    target=tasks['data'];role='data'
    if assistance:
        ask=dict(ask_role=dict(role='observer',question='核资料说明边界。',decision_use='帮助父任务保留缺口。',refs=refs,continuation=None))
        s['outputs'].append(ask)
        assert s['provider'].role('data',request)==ask
        with closing(sqlite3.connect(s['path'])) as db,db:
            registered=peer.submit_task(db,s['version'],request['binding'],ask['ask_role'])
            target=registered['task_id'];role='observer'
            request=dispatch.dispatch(db,s['version'],target)
    raw=progress(); s['outputs'].append(raw)
    assert s['provider'].role(role,request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.checkpoint(db,s['version'],target,binding=request['binding'],progress=raw['task_progress'])
        request=dispatch.dispatch(db,s['version'],target)
    s['outputs'].append(raw)
    assert s['provider'].role(role,request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        with pytest.raises(ValueError) as caught:
            dispatch.checkpoint(db,s['version'],target,binding=request['binding'],progress=raw['task_progress'])
        dispatch.collect(db,s['version'],target,binding=request['binding'],error=str(caught.value),rejected_reply=raw)
        base=action.base(db,s['version'],target,project=s['project'])
        rejection.record(db,s['version'],'task_action',base['origin_ticket'],raw=raw,
            errors=rejection.safe_action_errors(base,raw,caught.value),producer=base['origin_producer'],origin=base)
        claim=rejection.prepare(db,s['version'],'task_action',base['origin_ticket'],base_request=base,project=s['project'])
    hold=dict(hold=True,reason='当前办法未增加具体可用结论，需重新判断职责。',reopen_when='本人有明确不同办法或同事可核意见时接回。')
    ticket=rejection.ticket(s['project'],claim)
    if unpaid_terminal:
        actual=hold
    else:
        s['outputs'].append(hold)
        actual=s['provider'].repair_role(role,claim,ticket)
    producer=dict(slot='repair_'+role,ticket=ticket,wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        action.receive(db,s['version'],target,packet=claim,raw=actual,producer=producer)
        family=rejection.replay(db,s['version'],'task_action',base['origin_ticket'])
        source=dict(stage='task_action',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],terminal_status='hold')
        legacy=s['provider'].legacy_stalled_handoff(source)
        assert legacy==dict(legacy_debt=[],pending=[],settled=False)
        selected=stage.select_episode(db,s['version'],s['project'],source,legacy_debt=legacy['legacy_debt'])
        s['wid']=owner.ensure(db,s['version'],s['project'],selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    s.update(tasks=tasks,target=target,source=source,packet=packet,origin_family=deepcopy(family),selected=selected)
    return s


def test_paid_stalled_owner_helper_narrow_refs_replacement_and_redirect_have_full_scope(stalled):
    s=stalled
    receipt=accept(s,s['packet'],progress())
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    packet=prepare(s)
    ask=dict(ask_role=dict(role='observer',question='复核资料可回答范围和仍未核内容。',decision_use='帮助本人决定具体改派与保留限制。',refs=sorted(packet['materials']),continuation=None))
    accept(s,packet,ask)
    with closing(sqlite3.connect(s['path'])) as db,db:
        request=next(job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='assistance')
        helper=dispatch.dispatch(db,s['version'],request['task_id'])
    opinion=dict(status='supported',finding='应明确资料只支持设计说明，不能作为实际覆盖观测。',refs=['dataset'])
    s['outputs'].append(opinion)
    assert s['provider'].role('observer',helper)==opinion
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],request['task_id'],binding=helper['binding'],reply=opinion)
    packet=prepare(s)
    choice=dict(action='replace_task',reason='结合同事解释改用具体核验职责，保留未证限制。',
        new_task=dict(role='data',goal='区分目录身份和未证覆盖。',completion_criteria='给出处、限制和可回答范围。',refs=['dataset'],depends_on=[],
                      approach='由新承办自主选择有用的核验方式。',decision_use='给方法职责提供可使用的材料边界。'),
        redirects=[dict(task_id=s['tasks']['method'],refs=['dataset'])])
    receipt=accept(s,packet,dict(business_decision=choice))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db,db:
        actual=stage.require_owner_review(db,s['version'],s['selected']['activation']['source_binding'],receipt['application']['binding'])
        state=dispatch.status(db,s['version']); successor=state['tasks'][s['tasks']['data']]['replaced_by']
        assert state['tasks'][successor]['refs']==['dataset']
        assert any(ref.startswith('peer:') for ref in actual['input_scope']['materials'])
        new_request=dispatch.dispatch(db,s['version'],successor)
        new_sent=dispatch._sent(dispatch._history(db,s['version']),successor)
        assert new_sent['task']['materials']==actual['input_scope']['materials']
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',new_request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],successor,binding=new_request['binding'],reply=raw)
        method_request=dispatch.dispatch(db,s['version'],s['tasks']['method'])
        method_sent=dispatch._sent(dispatch._history(db,s['version']),s['tasks']['method'])
        assert set(actual['input_scope']['materials'])<=set(method_sent['task']['materials'])
    raw=sample_reply('method','dataset');s['outputs'].append(raw)
    assert s['provider'].role('method',method_request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],s['tasks']['method'],binding=method_request['binding'],reply=raw)
        custodian_request=dispatch.dispatch(db,s['version'],s['tasks']['custodian'])
    raw=sample_reply('custodian','dataset');s['outputs'].append(raw)
    assert s['provider'].role('custodian',custodian_request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],s['tasks']['custodian'],binding=custodian_request['binding'],reply=raw)
        evidence=summary.preview(db,s['version'])
        assert len(evidence['stalled_reviews'])==1
        recorded=evidence['stalled_reviews'][0]
        assert recorded['effective_origin']=='owner_work' and recorded['input_scope']==actual['input_scope']
        assert 'claim_binding' not in recorded and 'repair_binding' not in recorded
        from app.research_lab import team_summary_work
        selected=team_summary_work.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,s['version'],s['wid'])
    saved=accept(s,packet,dict(business_decision=answer(evidence)))
    transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],saved['application']['binding'])
    with closing(sqlite3.connect(s['path'])) as db:
        assert rejection.replay(db,s['version'],'task_action',s['source']['request_binding'])==s['origin_family']
    assert s['calls'].count('repair_data')==1 and s['calls'].count('custodian')==1


@pytest.mark.parametrize('stalled',['unpaid_terminal'],indirect=True)
def test_local_terminal_without_actual_paid_origin_cannot_send_new_owner(stalled):
    s=stalled
    before=list(s['calls'])
    with pytest.raises(ValueError,match='paid'):
        s['provider'].owner_work(s['packet'],owner.ticket(s['packet']))
    assert s['calls']==before and 'repair_data' not in before


def test_unknown_new_owner_preserves_original_claim_and_does_not_resend(stalled):
    s=stalled
    s['unknown']=True
    before=list(s['calls']);ticket=owner.ticket(s['packet'])
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(s['packet'],ticket)
    assert s['calls']==before+['owner_work']
    with closing(sqlite3.connect(s['path'])) as db:
        state=owner.replay(db,s['version'],s['wid'])
        assert state['state']=='claimed' and len(state['steps'])==1 and state['claim']==s['packet']
        assert dispatch.status(db,s['version'])['tasks'][s['tasks']['data']]['state']=='failed'
        assert rejection.replay(db,s['version'],'task_action',s['source']['request_binding'])==s['origin_family']


def test_locally_applied_owner_replacement_cannot_authorize_new_target_send(stalled):
    s=stalled
    choice=dict(action='replace_task',reason='换明确职责以核原材料边界。',new_task=dict(role='data',goal='核原材料身份。',
        completion_criteria='列出处及缺项。',refs=['dataset'],depends_on=[],approach='由新承办选择核验方式。',decision_use='说明原材料可答范围。'),
        redirects=[dict(task_id=s['tasks']['method'],refs=['dataset'])])
    accept(s,s['packet'],dict(business_decision=choice),paid=False)
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.status(db,s['version'])
        successor=state['tasks'][s['tasks']['data']]['replaced_by']
        request=dispatch.dispatch(db,s['version'],successor)
    before=list(s['calls']);s['outputs'].append(sample_reply('data','dataset'))
    with pytest.raises(ValueError,match='paid'):
        s['provider'].role('data',request)
    assert s['calls']==before


@pytest.mark.parametrize('stalled',['assistance'],indirect=True)
def test_paid_task_parent_helper_stop_is_control_and_parent_reads_actual_owner_origin(stalled):
    s=stalled
    assert s['packet']['current_business_request']['task_kind']=='assistance'
    choice=dict(action='stop_affected',reason='保留已见缺口，由原父任务自行判断后续。',affected_task_ids=[s['target']])
    receipt=accept(s,s['packet'],dict(business_decision=choice))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db,db:
        db.execute('BEGIN')
        actual=stage.require_owner_review(db,s['version'],s['selected']['activation']['source_binding'],receipt['application']['binding'])
        state=dispatch.status(db,s['version']);job=state['tasks'][s['target']]
        request=peer.view(db,s['version'],job['request_id'])
        disposition=peer.require_disposition(db,s['version'],job['request_id'],request['messages'][-1]['message_id'])
        assert disposition['effective_origin']=='owner_work'
        assert disposition['source_binding']==s['selected']['activation']['source_binding']
        assert disposition['owner_result_binding']==receipt['application']['binding']
        assert 'claim_binding' not in disposition and 'repair_binding' not in disposition
        projected=state['tasks'][s['tasks']['data']]['peer_messages'][job['request_id']][-1]
        assert projected['op']=='peer_disposition' and projected['source_binding']==disposition['source_binding']
        assert projected['ref'] is projected['work_id'] is projected['reply'] is None
        assert 'peer:'+job['request_id'] not in dispatch.ws.view(db,state['notebook'])['sources']
        parent=dispatch.dispatch(db,s['version'],s['tasks']['data'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',parent)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],s['tasks']['data'],binding=parent['binding'],reply=raw)
        work_id=dispatch.status(db,s['version'])['tasks'][s['tasks']['data']]['work_id']
    with closing(sqlite3.connect(s['path'])) as db:
        db.execute('BEGIN')
        transport._peer_update_work_proof(db,s['root'],s['project'],s['version'],s['chain'],s['tasks']['data'],work_id)
        assert rejection.replay(db,s['version'],'task_action',s['source']['request_binding'])==s['origin_family']
    assert actual['application']['kind']=='assistance_stop'
    assert s['calls'].count('observer')==2 and s['calls'].count('repair_observer')==1
