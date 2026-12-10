"""New peer owner steps keep their own paid wire and explicit business application."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_consultation as peer, team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_dispatch_summary as summary
from app.research_lab.planning import seal
from test_team_lead_owner_transport import env, lead_start, initial_owner, accept, prepare, decision
from test_team_dispatch import sample_reply


def _progress():
    return dict(summary='已读当前资料与原稿，继续核新回信。',evidence_refs=['dataset'],
        unresolved='新意见是否改变原结论仍待复核。',next_action='continue',
        approach='先继续原职责内核查，再对照同事回件。',decision_use='决定保留哪些结论和限制。',wait_for=None)


def _paid_role(s,role,packet,raw):
    s['outputs'].append(raw)
    assert s['provider'].role(role,packet)==raw
    return raw


@pytest.fixture
def peer_owner(initial_owner):
    def create(*,unpaid_old=False,unpaid_message=False):
        from app.research_lab import team_peer_update_review as review, team_peer_update_work as stage
        s=initial_owner
        accept(s,s['packet'],decision(s['packet']))
        with closing(sqlite3.connect(s['path'])) as db,db:
            task,=dispatch.status(db,s['version'])['tasks'].values()
            parent=dispatch.dispatch(db,s['version'],task['task_id'])
        ask=dict(ask_role=dict(role='observer',question='目录能否证明实际覆盖？',
            decision_use='比较原稿限制与目录解释。',refs=['dataset'],continuation=_progress()))
        _paid_role(s,'data',parent,ask)
        with closing(sqlite3.connect(s['path'])) as db,db:
            registered=peer.submit_task(db,s['version'],parent['binding'],ask['ask_role'])
            next_parent=dispatch.dispatch(db,s['version'],task['task_id'])
        raw=sample_reply('data','dataset')
        if not unpaid_old:_paid_role(s,'data',next_parent,raw)
        with closing(sqlite3.connect(s['path'])) as db,db:
            state=dispatch.collect(db,s['version'],task['task_id'],binding=next_parent['binding'],reply=raw)
            old_work_id=state['tasks'][task['task_id']]['work_id']
            helper=dispatch.dispatch(db,s['version'],registered['task_id'])
        answer=dict(status='supported',finding='目录不证明实际覆盖，需保留限制。',refs=['dataset'])
        if not unpaid_message:_paid_role(s,'observer',helper,answer)
        with closing(sqlite3.connect(s['path'])) as db,db:
            dispatch.collect(db,s['version'],registered['task_id'],binding=helper['binding'],reply=answer)
            source,=review.pending_sources(db,s['version'])
            selected=stage.select_episode(db,s['version'],s['project'],source)
            s['wid']=owner.ensure(db,s['version'],s['project'],selected['stage_origin'],selected['activation'])
            s['packet']=owner.prepare(db,s['version'],s['wid'])
        s.update(stage=stage,review=review,source=source,parent=task['task_id'],old_work_id=old_work_id)
        return s
    return create


def _business(s,phase,*,action=None):
    if action=='hold':return dict(business_decision=dict(action='hold',reason='需等待具体新增可核意见。',reopen_when='新的同事意见到达。'))
    if phase=='initial':return dict(business_decision=dict(action='request_revision',reason='同事意见晚于旧稿。',
        focus='核当前限制与新意见的相互影响。',decision_use='决定如何修订有据结论。',refs=sorted(s['packet']['materials'])))
    return dict(business_decision=dict(action='accept_revision',reason='已独立核实际新稿与原要求，接受。'))


def test_peer_owner_progress_helper_revision_and_targeted_actual_paid_proof(peer_owner):
    s=peer_owner()
    initial=deepcopy(s['packet'])
    first=accept(s,initial,dict(task_progress=_progress()))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],first)
    request=prepare(s)
    accept(s,request,dict(ask_role=dict(role='observer',question='请独立复核旧稿限制与新意见有何冲突。',
        decision_use='用于本人形成局部复核要求。',refs=sorted(request['materials']),continuation=None)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=[job for job in dispatch.status(db,s['version'])['tasks'].values()
            if job['kind']=='assistance' and job['state']=='ready']
        helper_request=dispatch.dispatch(db,s['version'],helper['task_id'])
    raw=dict(status='supported',finding='现阶段只能复核解释边界，不能补出未有的观测。',refs=['dataset'])
    _paid_role(s,'observer',helper_request,raw)
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=helper_request['binding'],reply=raw)
    s['packet']=prepare(s)
    final=accept(s,s['packet'],_business(s,'initial'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
    source_binding=s['packet']['current_business_request']['source_binding']
    with closing(sqlite3.connect(s['path'])) as db,db:
        applied=s['stage'].require_owner_review(db,s['version'],source_binding,final['application']['binding'])
        assert applied['producer']['slot']=='owner_work' and applied['receipt']==final
        assert applied['input_scope']=={key:s['packet'][key] for key in ('materials','source_versions','input_origins')}
        next_parent=dispatch.dispatch(db,s['version'],s['parent'])
    _paid_role(s,'data',next_parent,sample_reply('data','dataset'))
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.collect(db,s['version'],s['parent'],binding=next_parent['binding'],reply=sample_reply('data','dataset'))
        new_work_id=state['tasks'][s['parent']]['work_id']
        selected=s['stage'].select_episode(db,s['version'],s['project'],s['source'])
        s['wid']=owner.ensure(db,s['version'],s['project'],selected['stage_origin'],selected['activation'])
        targeted=owner.prepare(db,s['version'],s['wid'])
    assert targeted['owner_work_id']!=initial['owner_work_id']
    assert targeted['current_business_request']['phase']=='targeted'
    assert targeted['current_business_request']['new_work_id']==new_work_id!=s['old_work_id']
    receipt=accept(s,targeted,_business(s,'targeted'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        evidence=summary.facts(db,s['version'])['evidence']
    assert len(evidence['peer_update_reviews'])==2
    for applied in evidence['peer_update_reviews']:
        transport.verify_peer_update_completion(s['root'],s['project'],s['version'],s['chain'],applied)
    before=list(s['calls'])
    assert s['provider'].known_owner_work(initial,owner.ticket(initial))==dict(task_progress=_progress())
    assert s['provider'].known_owner_work(targeted,owner.ticket(targeted))==_business(s,'targeted')
    assert s['calls']==before and 'review_peer_update' not in before and 'repair_peer_update_review' not in before


@pytest.mark.parametrize('fault',['old','message'])
def test_peer_owner_source_rejects_unpaid_origin_before_send(peer_owner,fault):
    s=peer_owner(unpaid_old=fault=='old',unpaid_message=fault=='message')
    before=list(s['calls'])
    s['outputs'].append(dict(task_progress=_progress()))
    with pytest.raises(ValueError):
        s['provider'].owner_work(s['packet'],owner.ticket(s['packet']))
    assert s['calls']==before


def test_peer_owner_unknown_keeps_one_source_episode_and_original_ticket(peer_owner):
    s=peer_owner()
    packet=deepcopy(s['packet'])
    s['unknown']=True
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(packet,owner.ticket(packet))
    with closing(sqlite3.connect(s['path'])) as db,db:
        selected=s['stage'].select_episode(db,s['version'],s['project'],s['source'])
        assert selected['owner_work_id']==s['wid']
        assert owner.prepare(db,s['version'],s['wid'])==packet
    assert s['calls'].count('owner_work')==2  # original lead plus one unknown peer step


def test_peer_owner_hold_is_paid_business_application_without_dispatch_ack(peer_owner):
    s=peer_owner()
    receipt=accept(s,s['packet'],_business(s,'initial',action='hold'))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],receipt)
    with closing(sqlite3.connect(s['path'])) as db:
        actual=s['stage'].require_owner_review(db,s['version'],s['packet']['current_business_request']['source_binding'],receipt['application']['binding'])
        assert actual['application'] is None and actual['decision']['action']=='hold'
        assert not any(row['event']['op'] in ('peer_updates_maintained','peer_revision_requested','peer_revision_accepted')
            for row in dispatch._history(db,s['version']))


def test_unpaid_owner_business_cannot_authorize_original_role_revision(peer_owner):
    s=peer_owner()
    accept(s,s['packet'],_business(s,'initial'),paid=False)
    with closing(sqlite3.connect(s['path'])) as db,db:
        next_parent=dispatch.dispatch(db,s['version'],s['parent'])
    s['outputs'].append(sample_reply('data','dataset'))
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].role('data',next_parent)
    assert s['calls']==before
