"""New initial owner lineage uses actual paid packets, never legacy lead receipts."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_consultation as peer, team_dispatch_summary as summary
from app.research_lab.planning import seal
from test_team_lead_start_transport import env, lead_start
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def initial_owner(lead_start,monkeypatch):
    s=lead_start
    s.update(outputs=[],wires=[],unknown=False)
    def send(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        s['calls'].append(slot)
        projected_messages = messages['messages'] if native_request else messages
        body=json.loads(projected_messages[1]['content'])
        s['wires'].append((slot,deepcopy(body)))
        if s['unknown']:raise OSError('Fixed initial owner transport unknown')
        raw=s['outputs'].pop(0)
        if native_request:
            # Fixed SDK model decisions are rendered as official provider data.
            calls = [dict(id=item['id'],type='function',function=dict(name=item['name'],arguments=json.dumps(item['args'])))
                for item in raw.get('tool_calls',[])]
            provider_message = dict(role='assistant',content=raw['content'],tool_calls=calls or None)
            return dict(content=provider_message['content'],tool_calls=provider_message['tool_calls'],
                provider_message=provider_message,finish_reason='tool_calls' if calls else 'stop',usage=None)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    s['provider']=transport.team_provider(s['root'],s['project'],confirm_external=True,review_version=s['version'])
    context=transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.bootstrap(db,s['version'],project=s['project'],question=context['question'],materials=context['materials'],
            lead_request_binding=context['lead_request_binding'],authorization_binding=context['authorization_binding'])
        prepared=dispatch._history(db,s['version'])[0]
        origin=dict(stage='lead',request_binding=context['lead_request_binding'])
        activation=dict(stage='lead',prepare_binding=prepared['binding'])
        s['wid']=owner.ensure(db,s['version'],s['project'],origin,activation)
        s['packet']=owner.prepare(db,s['version'],s['wid'])
    return s


def accept(s,packet,raw,*,paid=True):
    ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    s['outputs'].append(raw)
    actual=s['provider'].owner_work(packet,ticket) if paid else s['outputs'].pop(0)
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=actual,producer=producer)
        assert state['state'] not in ('rejected','no_progress'),state
        return owner.require_result(db,s['version'],s['wid'],packet['binding'])


def prepare(s):
    with closing(sqlite3.connect(s['path'])) as db,db:
        return owner.prepare(db,s['version'],s['wid'])


def decision(packet):
    return dict(business_decision=dict(initial_answer='原题及已审资料只支持身份解释，实际观测仍缺。',
        minimum_delivery='材料依据与未决项。',assignments=[dict(task_ref='basis',role='data',goal='核材料身份及限制。',
            completion_criteria='保留出处与观测缺口。',refs=sorted(packet['materials']),depends_on=[])]))


def test_paid_initial_progress_helper_publication_first_role_and_summary(initial_owner):
    s=initial_owner
    progress=dict(task_progress=dict(summary='已读原题与合成目录。',evidence_refs=['dataset'],unresolved='覆盖观测未核。',
        next_action='continue',approach='先请观察职责核解释边界。',decision_use='据此派发具体任务。',wait_for=None))
    first=accept(s,s['packet'],progress)
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],first)
    ask_packet=prepare(s)
    ask=dict(ask_role=dict(role='observer',question='目录能否证明实际覆盖？',decision_use='决定主任务保留何种缺项。',refs=['dataset'],continuation=None))
    accept(s,ask_packet,ask)
    with closing(sqlite3.connect(s['path'])) as db,db:
        helper,=dispatch.status(db,s['version'])['tasks'].values()
        request=dispatch.dispatch(db,s['version'],helper['task_id'])
    reply=dict(status='supported',finding='目录只支持设计说明，不能作为覆盖观测。',refs=['dataset'])
    s['outputs'].append(reply)
    assert s['provider'].role('observer',request)==reply
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],helper['task_id'],binding=request['binding'],reply=reply)
        assert dispatch.status(db,s['version'])['first_reply'] is None
    packet=prepare(s)
    assert packet['prior_requests']==[dict(step_binding=ask_packet['binding'],ask_role=ask['ask_role'])]
    assert len(packet['peer_messages'])==1 and any(ref.startswith('peer:') for ref in packet['materials'])
    final=accept(s,packet,decision(packet))
    transport.verify_owner_work_completion(s['root'],s['project'],s['version'],s['chain'],final)
    with closing(sqlite3.connect(s['path'])) as db,db:
        publication=dispatch.require_primary_publication(db,s['version'])
        assert publication['event']['input_scope_fingerprint']==seal({key:packet[key] for key in ('materials','source_versions','input_origins')})
        primary,=[job for job in dispatch.status(db,s['version'])['tasks'].values() if job['kind']=='primary']
        primary_request=dispatch.dispatch(db,s['version'],primary['task_id'])
    raw=sample_reply('data','dataset');s['outputs'].append(raw)
    assert s['provider'].role('data',primary_request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.collect(db,s['version'],primary['task_id'],binding=primary_request['binding'],reply=raw)
        evidence=summary.preview(db,s['version'])
    from app.research_lab import team_summary_work
    with closing(sqlite3.connect(s['path'])) as db,db:
        candidate=team_summary_work.select_episode(db,s['version'],s['project'])
        s['wid']=owner.ensure(db,s['version'],s['project'],candidate['stage_origin'],candidate['activation'])
        summary_packet=owner.prepare(db,s['version'],s['wid'])
    receipt=accept(s,summary_packet,dict(business_decision=answer(evidence)))
    transport.verify_summary_completion(s['root'],s['project'],s['version'],s['chain'],receipt['application']['binding'])
    assert s['calls']==['owner_work','owner_work','observer','owner_work','data','owner_work']
    assert s['provider'].known_owner_work(packet,transport.owner_work_ticket(s['project'],s['version'],packet))==decision(packet)
    print('LEAD_OWNER_PAID_EVIDENCE '+json.dumps(dict(calls=s['calls'],publication=publication['binding'],owner_result=final['result_binding'],primary=primary['task_id'],actual_external_calls=0,formal_compute=0)))


def test_locally_accepted_unpaid_publication_cannot_authorize_primary_send(initial_owner):
    s=initial_owner
    accept(s,s['packet'],decision(s['packet']),paid=False)
    with closing(sqlite3.connect(s['path'])) as db,db:
        task,=dispatch.status(db,s['version'])['tasks'].values()
        packet=dispatch.dispatch(db,s['version'],task['task_id'])
    with pytest.raises(ValueError,match='paid'):
        s['provider'].role('data',packet)
    assert s['calls']==[]


def test_unknown_initial_owner_cannot_create_a_second_attempt_or_publication(initial_owner):
    s=initial_owner
    s['unknown']=True
    ticket=transport.owner_work_ticket(s['project'],s['version'],s['packet'])
    for _ in range(2):
        with pytest.raises(transport.research_team_round.RoleReceiptPending):
            s['provider'].owner_work(s['packet'],ticket)
    assert s['calls']==['owner_work']
    with closing(sqlite3.connect(s['path'])) as db:
        state=owner.replay(db,s['version'],s['wid'])
        assert len(state['steps'])==1 and state['state']=='claimed'
        assert dispatch.status(db,s['version'])['primary_publication'] is None


def test_changed_prepare_or_authorization_binding_cannot_send(initial_owner,monkeypatch):
    s=initial_owner
    original=transport.lead_start_context
    for field in ('authorization_binding','lead_request_binding'):
        def changed(*args,**kwargs):
            result=original(*args,**kwargs)
            return dict(result,**{field:'f'*64})
        monkeypatch.setattr(transport,'lead_start_context',changed)
        with pytest.raises(ValueError):
            s['provider'].owner_work(s['packet'],transport.owner_work_ticket(s['project'],s['version'],s['packet']))
    assert s['calls']==[]


def test_initial_owner_rechecks_authorization_immediately_before_actual_send(initial_owner,monkeypatch):
    from app.research_lab.model_access import ModelAccess
    from app.research_lab.chain_budget import ResearchChain
    s=initial_owner
    original=ModelAccess._before_send
    entered=[]
    def withdraw(access,grant):
        if grant['purpose']=='precompute_team:owner_work':
            entered.append(grant['grant_id'])
            ResearchChain(s['workspace']).stop(s['chain'],'user_stop','Fixed last-mile authorization withdrawal.')
        return original(access,grant)
    monkeypatch.setattr(ModelAccess,'_before_send',withdraw)
    with pytest.raises((ValueError,transport.research_team_round.RoleReceiptPending)):
        s['provider'].owner_work(s['packet'],transport.owner_work_ticket(s['project'],s['version'],s['packet']))
    assert len(entered)==1 and s['calls']==[]


def test_legacy_outbound_controllers_are_removed(initial_owner):
    s=initial_owner
    for name in ('lead','repair_lead','known_lead_repair','adjudicate','known_cycle'):
        assert not hasattr(s['provider'],name)
    for slot in ('lead','repair_lead','cycle'):
        with pytest.raises(ValueError,match='legacy'):
            s['provider']._call(slot,s['base'])
    assert s['calls']==[]
