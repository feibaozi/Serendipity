"""A paid summary no-progress result resumes only on actual new paid submitted work."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
from threading import Event

import pytest

from app.api import research_role_transport as transport
from app.research_lab import specialist_rounds, team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab import team_owner_work as owner, team_summary_work as stage
from app.research_lab.planning import seal
from test_team_summary_owner_transport import env, lead_start, initial_owner, summary_owner
from test_team_lead_owner_transport import accept, prepare
from test_team_dispatch_summary import answer


def receive_raw(s,packet,raw,*,paid=True):
    ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    if paid:
        s['outputs'].append(raw)
        assert s['provider'].owner_work(packet,ticket)==raw
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        return owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=raw,producer=producer)


@pytest.fixture
def no_progress_summary(summary_owner,monkeypatch):
    def create(*,paid_np=True,paid_helper=True):
        s=summary_owner()
        continuation=dict(summary='已请同事核解释，继续保留缺项。',evidence_refs=['dataset'],unresolved='同事复查尚未交件。',
            next_action='continue',approach='独立检查已有交件的证据边界。',decision_use='决定逐项采纳和限制。',wait_for=None)
        ask=dict(role='observer',question='现有实际交件能否支持汇总判断，仍需保留什么缺口？',
            decision_use='本人将据真实复查意见决定汇总采纳、限制与下一步。',refs=['dataset'],continuation=continuation)
        accept(s,s['packet'],dict(ask_role=ask))
        with closing(sqlite3.connect(s['path'])) as db,db:
            helper,=[job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='assistance']
            request=dispatch.dispatch(db,s['version'],helper['task_id'])
        helper_reply=dict(status='supported',finding='目录意见只支持解释设计，不能证明实际覆盖或研究结果。',refs=['dataset'])
        entered,release=Event(),Event()
        prior_send=transport.model_channel.send_once
        def delayed(route,messages,output,*,before_send,build_messages):
            if build_messages.__self__.purpose!='precompute_team:observer':
                return prior_send(route,messages,output,before_send=before_send,build_messages=build_messages)
            before_send()
            s['calls'].append('observer')
            s['wires'].append(('observer',json.loads(messages[1]['content'])))
            entered.set()
            assert release.wait(60),'Original helper receipt was not released'
            return dict(content=json.dumps(helper_reply),finish_reason='stop',usage=dict(prompt_tokens=10,completion_tokens=20))
        monkeypatch.setattr(transport.model_channel,'send_once',delayed)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(s['provider'].role,'observer',request) if paid_helper else None
            try:
                if paid_helper:assert entered.wait(10)
                first=prepare(s)
                raw=dict(business_decision=answer(first['current_business_request']['evidence'],'wait_material'))
                rejected=receive_raw(s,first,raw)
                assert rejected['state']=='rejected'
                second=prepare(s)
                stopped=receive_raw(s,second,raw,paid=paid_np)
                assert stopped['state']=='no_progress'
                with closing(sqlite3.connect(s['path'])) as db:
                    np=owner.require_known_result(db,s['version'],s['wid'],second['binding'])
                    old_steps=deepcopy(owner.replay(db,s['version'],s['wid'])['steps'])
                release.set()
                returned=future.result(timeout=15) if future else helper_reply
                with closing(sqlite3.connect(s['path'])) as db,db:
                    dispatch.collect(db,s['version'],helper['task_id'],binding=request['binding'],reply=returned)
                    current=dispatch.status(db,s['version'])['tasks'][helper['task_id']]
                    helper_work=current['work_id']
                    assert owner.replay(db,s['version'],s['wid'])['steps']==old_steps
                with closing(sqlite3.connect(s['path'].as_uri()+'?mode=ro',uri=True)) as db:
                    db.execute('BEGIN')
                    before=list(db.iterdump())
                    pending=[candidate for candidate in owner.pending(db,s['version'],s['project']) if candidate['owner_work_id']==s['wid']]
                    assert len(pending)==1 and list(db.iterdump())==before
                resumed=prepare(s)
                assert resumed['owner_work_id']==second['owner_work_id'] and resumed['activation']==second['activation']
                assert resumed['parent_step_binding']==np['result_binding']
                assert resumed['work_resume_context']['from']==dict(step_binding=second['binding'],result_binding=np['result_binding'],
                    status='no_progress',safe_errors=np['safe_errors'])
                assert len(resumed['work_resume_context']['works'])==1
                fact,=resumed['work_resume_context']['works']
                assert fact['task_id']==helper['task_id'] and fact['work_id']==helper_work
                assert resumed['work_resume_context']['purpose']==dict(minimum_delivery=resumed['minimum_delivery'],work_uses=[dict(
                    kind='assistance',task_id=helper['task_id'],work_id=helper_work,request_id=helper['request_id'],
                    parent_origin=helper['parent_origin'],decision_use=ask['decision_use'])])
                s.update(resumed=resumed,np=np,np_packet=second,old_steps=old_steps,helper=helper,helper_work=helper_work)
                return s
            finally:release.set()
    return create


def test_actual_paid_np_and_new_helper_work_resume_same_summary_owner(no_progress_summary):
    s=no_progress_summary()
    packet=s['resumed']
    raw=dict(business_decision=answer(packet['current_business_request']['evidence'],'wait_material'))
    result=receive_raw(s,packet,raw)
    assert result['state']=='completed'
    with closing(sqlite3.connect(s['path'])) as db:
        assert owner.require_known_result(db,s['version'],s['wid'],s['np_packet']['binding'])==s['np']
        assert owner.replay(db,s['version'],s['wid'])['steps'][:len(s['old_steps'])]==s['old_steps']
        receipt=owner.require_result(db,s['version'],s['wid'],packet['binding'])
        saved=summary.require_owner_summary(db,s['version'],receipt['application']['binding'])
    transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],saved['binding'])
    print('SUMMARY_NP_PAID_RESUME',dict(np=s['np']['result_binding'],resume_ticket=transport.owner_work_ticket(s['project'],s['version'],packet),
        helper_work=s['helper_work'],completion=packet['work_resume_context']['works'][0]['completion_binding'],
        saved=saved['binding'],calls=s['calls'],actual_external_calls=0,formal_compute=0))


@pytest.mark.parametrize('unpaid',['np','helper'])
def test_unpaid_np_or_unpaid_new_helper_cannot_authorize_resume(no_progress_summary,unpaid):
    s=no_progress_summary(paid_np=unpaid!='np',paid_helper=unpaid!='helper')
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].owner_work(s['resumed'],transport.owner_work_ticket(s['project'],s['version'],s['resumed']))
    assert s['calls']==before
    with closing(sqlite3.connect(s['path'])) as db:
        assert summary._saved(db,s['version']) is None


def test_unknown_summary_resume_keeps_original_np_issued_and_ticket(no_progress_summary):
    s=no_progress_summary()
    packet=s['resumed']
    ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    with closing(sqlite3.connect(s['path'])) as db:
        before=deepcopy(specialist_rounds.history(db,['team_summary_evidence',s['version']]))
    s['unknown']=True
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(packet,ticket)
    with closing(sqlite3.connect(s['path'])) as db,db:
        assert owner.prepare(db,s['version'],s['wid'])==packet
        assert stage.select_episode(db,s['version'],s['project'])['owner_work_id']==s['wid']
        assert specialist_rounds.history(db,['team_summary_evidence',s['version']])==before
        assert owner.require_known_result(db,s['version'],s['wid'],s['np_packet']['binding'])==s['np']
        assert summary._saved(db,s['version']) is None
