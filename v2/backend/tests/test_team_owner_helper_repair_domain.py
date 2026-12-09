"""Concrete owner-parent helpers retain their actor and immutable rejection source."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import team_owner_work as owner,team_dispatch as dispatch,team_consultation as peer
from app.research_lab import team_action_repair as action,team_rejection as rejection
from app.research_lab.planning import seal
from test_team_lead_owner_work import prepared,paid,progress


def failed_progress(db):
    wid,_,_,_=prepared(db)
    packet=owner.prepare(db,'v',wid)
    ask=dict(ask_role=dict(role='observer',question='核已审材料的可答边界。',decision_use='据同事说明决定首批职责。',
        refs=sorted(packet['materials']),continuation=None))
    owner.receive(db,'v',wid,step_binding=packet['binding'],raw=ask,producer=paid(packet))
    tid=next(iter(dispatch.status(db,'v')['tasks']))
    first=dispatch.dispatch(db,'v',tid)
    value=progress()['task_progress']
    dispatch.checkpoint(db,'v',tid,binding=first['binding'],progress=value)
    sent=dispatch.dispatch(db,'v',tid)
    with pytest.raises(ValueError) as error:
        dispatch.checkpoint(db,'v',tid,binding=sent['binding'],progress=value)
    raw=dict(task_progress=value)
    dispatch.collect(db,'v',tid,binding=sent['binding'],error=str(error.value),rejected_reply=raw)
    return wid,tid,sent,raw,error.value


def record_action(db,tid,raw,error):
    base=action.base(db,'v',tid,project='fixture')
    rejection.record(db,'v','task_action',base['origin_ticket'],raw=raw,
        errors=rejection.safe_action_errors(base,raw,error),producer=base['origin_producer'],origin=base)
    claim=rejection.prepare(db,'v','task_action',base['origin_ticket'],base_request=base,project='fixture')
    producer=dict(slot='repair_observer',ticket=rejection.ticket('fixture',claim),wire_hash=seal(claim))
    return base,claim,producer


def test_owner_helper_legal_progress_repairs_then_returns_its_own_final_to_same_owner(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,tid,sent,raw,error=failed_progress(db)
        base=action.base(db,'v',tid,project='fixture')
        assert base['protocol']=='team_role_origin_v2'
        assert base['parent_origin']['kind']=='owner_stage' and base['parent_origin']['owner_work_id']==wid
        assert base['parent_task_id'] is None
        base,claim,producer=record_action(db,tid,raw,error)
        assert rejection.replay(db,'v','task_action',base['origin_ticket'])['origin_protocol']=='team_role_origin_v2'
        revised=deepcopy(raw);revised['task_progress']['approach']='比较目录实际含义与尚未核实的覆盖，逐项保留缺口。'
        action.receive(db,'v',tid,packet=claim,raw=revised,producer=producer)
        family=rejection.replay(db,'v','task_action',base['origin_ticket'])
        assert family['status']=='accepted' and family['application'] is not None
        next_request=dispatch.dispatch(db,'v',tid)
        answer=dict(status='supported',finding='已审材料仅支持目录口径说明。',refs=['catalog'])
        dispatch.collect(db,'v',tid,binding=next_request['binding'],reply=answer)
        job=dispatch.status(db,'v')['tasks'][tid]
        request=peer.view(db,'v',job['request_id'])
        assert request['answer']['task_id']==tid and request['answer']['reply']==answer
        assert request['answer']['repair_stage']=='task_action'
        assert request['answer']['binding']==next_request['binding']!=sent['binding']
        following=owner.prepare(db,'v',wid)
        assert any(message['message'].get('reply')==answer for message in following['peer_messages'])
        assert dispatch.status(db,'v')['first_reply'] is None


@pytest.mark.parametrize('status',['hold','no_progress'])
def test_owner_helper_real_terminal_returns_to_owner_without_work_or_fake_task_parent(tmp_path,status):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,tid,_,raw,error=failed_progress(db)
        base,claim,producer=record_action(db,tid,raw,error)
        result=(dict(hold=True,reason='本人需要不同依据或具体办法。',reopen_when='原负责人确认可继续的办法。') if status=='hold' else raw)
        action.receive(db,'v',tid,packet=claim,raw=result,producer=producer)
        family=rejection.replay(db,'v','task_action',base['origin_ticket'])
        assert family['status']==status
        request=peer.view(db,'v',base['request_id'])
        terminals=[m for m in request['messages'] if m['op']=='repair_terminal']
        assert len(terminals)==1
        actual=peer.require_repair_terminal(db,'v',base['request_id'],terminals[0]['message_id'])
        assert actual['message']['result_binding']==family['result']['binding']
        assert actual['message']['parent_origin']==base['parent_origin'] and base['parent_task_id'] is None
        assert actual['source_scope']=={key:base[key] for key in ('materials','source_versions')}
        assert request['answer'] is None and dispatch.status(db,'v')['tasks'][tid]['state']=='failed'
        from app.research_lab import team_stalled_review as stalled
        assert stalled.pending_sources(db,'v')==[]
        following=owner.prepare(db,'v',wid)
        assert any(m['message']['op']=='repair_terminal' for m in following['peer_messages'])
        state=dispatch.status(db,'v')
        assert 'peer:'+base['request_id'] not in dispatch.ws.view(db,state['notebook'])['sources']
        before=deepcopy(request['messages'])
        action.receive(db,'v',tid,packet=claim,raw=result,producer=producer)
        assert peer.view(db,'v',base['request_id'])['messages']==before


def test_existing_v1_rejected_family_without_claim_continues_with_its_exact_origin(tmp_path):
    from stalled_owner_fixture import unpack
    root=tmp_path/'source';manifest=unpack(root);version=manifest['version']
    path=root/('team-review-'+version+'.sqlite')
    with closing(sqlite3.connect(path)) as db,db:
        source=manifest['source'];stage=source['stage'];ticket=source['request_binding']
        rows=rejection.history(db,version,stage,ticket)
        initial=rows[0]
        cutoff=db.execute('SELECT rowid FROM specialist_rounds WHERE binding=?',(initial['binding'],)).fetchone()[0]
        db.execute('DELETE FROM specialist_rounds WHERE rowid>?',(cutoff,))
        original=rejection.replay(db,version,stage,ticket)
        assert original['origin_protocol']=='team_role_origin_v1' and original['status']=='rejected' and not original['claims']
        frozen=deepcopy(original['origin'])
        assert 'protocol' not in frozen
        assert action.require_base(db,version,frozen,current=True)==frozen
        assert action.require_base(db,version,frozen,current=False)==frozen
        claim=rejection.prepare(db,version,stage,ticket,base_request=frozen,project=manifest['project'])
        assert claim['evidence']==frozen
        producer=dict(slot='repair_'+frozen['role'],ticket=rejection.ticket(manifest['project'],claim),wire_hash=seal(claim))
        action.receive(db,version,frozen['task_id'],packet=claim,raw=dict(hold=True,reason='保留原出处待本人明确办法。',reopen_when='有具体可用新办法。'),producer=producer)
        assert rejection.replay(db,version,stage,ticket)['origin']==frozen
        assert rejection.history(db,version,stage,ticket)[0]==initial


def test_new_helper_family_cannot_guess_or_forge_its_persisted_parent(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,tid,_,raw,error=failed_progress(db)
        base=action.base(db,'v',tid,project='fixture')
        safe=rejection.safe_action_errors(base,raw,error)
        for bad in (dict(base,parent_origin=dict(kind='task',task_id='invented',parent_binding='fake'),parent_task_id='invented'),
                    {key:value for key,value in base.items() if key not in ('protocol','parent_origin')}):
            with pytest.raises(ValueError):
                rejection.record(db,'v','task_action',base['origin_ticket'],raw=raw,errors=safe,producer=base['origin_producer'],origin=bad)
        assert rejection.replay(db,'v','task_action',base['origin_ticket']) is None


def test_terminal_is_readonly_pending_after_owner_publishes_and_independent_work_returns(tmp_path):
    from app.research_lab import team_dispatch_summary as summary
    from test_team_lead_owner_work import decision
    from test_team_dispatch import sample_reply
    path=tmp_path/'journal.sqlite'
    with closing(sqlite3.connect(path)) as db,db:
        wid,tid,_,raw,error=failed_progress(db)
        base,claim,producer=record_action(db,tid,raw,error)
        action.receive(db,'v',tid,packet=claim,raw=dict(hold=True,reason='原helper仍缺明确办法。',reopen_when='原负责人实际裁决。'),producer=producer)
        following=owner.prepare(db,'v',wid)
        owner.receive(db,'v',wid,step_binding=following['binding'],raw=dict(business_decision=decision()),producer=paid(following))
        independent=next(key for key,job in dispatch.status(db,'v')['tasks'].items() if job['kind']=='primary')
        sent=dispatch.dispatch(db,'v',independent)
        dispatch.collect(db,'v',independent,binding=sent['binding'],reply=sample_reply('data'))
        facts=summary.facts(db,'v')
        assert not facts['eligible']
        assert len(facts['evidence']['owner_helper_terminals'])==1
        terminal=facts['evidence']['owner_helper_terminals'][0]
        assert dispatch.status(db,'v')['tasks'][independent]['state']=='returned'
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        before=list(db.iterdump())
        actual=peer.require_repair_terminal(db,'v',terminal['request_id'],terminal['message_id'])
        assert not db.in_transaction and actual['message']==terminal
        assert peer.pending_owner_terminals(db,'v')==[terminal] and not db.in_transaction
        assert peer.require_owner_message(db,'v',wid,terminal['request_id'],terminal['message_id'])['source_scope']==actual['source_scope']
        assert list(db.iterdump())==before


def test_terminal_notification_failure_rolls_back_family_result_and_does_not_leave_half_application(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,tid,_,raw,error=failed_progress(db)
        base,claim,producer=record_action(db,tid,raw,error)
        before=list(db.iterdump())
        notify=peer._notify_owner
        def fail(*args,**kwargs):raise RuntimeError('fixed delivery interruption')
        monkeypatch.setattr(peer,'_notify_owner',fail)
        with pytest.raises(RuntimeError,match='fixed delivery'):
            action.receive(db,'v',tid,packet=claim,raw=dict(hold=True,reason='固定合法暂留。',reopen_when='有具体办法。'),producer=producer)
        assert list(db.iterdump())==before
        assert rejection.replay(db,'v','task_action',base['origin_ticket'])['status']=='claimed'
        assert not any(m['op']=='repair_terminal' for m in peer.view(db,'v',base['request_id'])['messages'])
        monkeypatch.setattr(peer,'_notify_owner',notify)


def test_direct_assistance_final_repair_publishes_its_actual_new_producer_to_owner(tmp_path):
    from app.research_lab import team_assistance_repair as assistance
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        wid,_,_,_=prepared(db)
        packet=owner.prepare(db,'v',wid)
        ask=dict(ask_role=dict(role='observer',question='核可回答的边界。',decision_use='决定首派工保留的限制。',refs=sorted(packet['materials']),continuation=None))
        owner.receive(db,'v',wid,step_binding=packet['binding'],raw=ask,producer=paid(packet))
        tid=next(iter(dispatch.status(db,'v')['tasks']))
        request=dispatch.dispatch(db,'v',tid)
        raw=dict(status='supported',refs=['catalog'])
        with pytest.raises(ValueError) as error:peer.PeerAnswer.model_validate(raw)
        dispatch.collect(db,'v',tid,binding=request['binding'],error='缺必要终态字段。',rejected_reply=raw)
        base=assistance.base(db,'v',tid,project='fixture')
        assert base['protocol']==rejection.ROLE_ORIGIN_V2 and base['parent_task_id'] is None
        rejection.record(db,'v','assistance',base['origin_ticket'],raw=raw,errors=rejection.safe_assistance_errors(base,raw,error.value),
            producer=base['origin_producer'],origin=base)
        claim=rejection.prepare(db,'v','assistance',base['origin_ticket'],base_request=base,project='fixture')
        producer=dict(slot='repair_observer',ticket=rejection.ticket('fixture',claim),wire_hash=seal(claim))
        answer=dict(status='supported',finding='目录能够说明材料身份，未证明真实覆盖。',refs=['catalog'])
        assistance.receive(db,'v',tid,packet=claim,raw=answer,producer=producer)
        family=rejection.replay(db,'v','assistance',base['origin_ticket'])
        assert family['status']=='accepted'
        consultation=peer.view(db,'v',base['request_id'])
        assert consultation['answer']['repair_stage']=='assistance'
        assert consultation['answer']['producer']==producer and consultation['answer']['binding']==request['binding']
        work=dispatch.ws.view(db,dispatch.status(db,'v')['notebook'])['work'][consultation['answer']['work_id']]
        assert work['raw']['producer']==producer
        following=owner.prepare(db,'v',wid)
        assert any(m['message'].get('producer')==producer for m in following['peer_messages'])
