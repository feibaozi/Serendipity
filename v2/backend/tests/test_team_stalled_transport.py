"""A lead review proves the exact business terminal and uses its own paid ticket."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_primary_repair as primary, team_rejection as rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_dispatch import sample_reply


@pytest.fixture
def stalled(primary_scenario,monkeypatch):
    def create(*,terminal='no_progress',unpaid_terminal=False,wrong_terminal_raw=False):
        s=primary_scenario()
        raw,error=s['fail']()
        with closing(sqlite3.connect(s['path'])) as db,db:
            base=primary.base(db,s['version'],s['task_id'],project=s['project'])
            rejection.record(db,s['version'],'primary',base['origin_ticket'],raw=raw,
                errors=rejection.safe_primary_errors(base,raw,error),producer=base['origin_producer'],origin=base)
            repair=rejection.prepare(db,s['version'],'primary',base['origin_ticket'],base_request=base,project=s['project'])
        s.update(terminal=terminal,unknown=False,unmetered=False,bad_review=False,complete_sibling=False)
        initial_sender=transport.model_channel.send_once
        terminal_raw=(dict(hold=True,reason='当前角色需要负责人审视未决问题。',reopen_when='有具体不同办法时继续。')
                      if terminal=='hold' else deepcopy(raw))
        if terminal!='hold':
            terminal_raw['limits'][0]['text']='仍未纠正引用，只改变说明。'
        def send(route,messages,output,*,before_send,build_messages):
            slot=build_messages.__self__.purpose.split(':')[1]
            if slot=='review_stalled':
                before_send()
                s['calls'].append(slot)
                body=json.loads(messages[1]['content'])
                assert s['marker'] not in json.dumps(messages) and 'LOCAL_BAD_REF' not in json.dumps(messages)
                if s['unknown']:
                    raise OSError('Fixed interruption of the original stalled review ticket')
                decision=dict(action='stop_affected',reason='停止当前受阻分支，保留独立成果及缺口。',
                              affected_task_ids=[s['task_id']])
                if s['bad_review']:
                    decision['affected_task_ids']=['UNREGISTERED_STALLED_TARGET']
                return dict(content=json.dumps(decision),finish_reason='stop',
                            usage=None if s['unmetered'] else dict(prompt_tokens=10,completion_tokens=20))
            result=initial_sender(route,messages,output,before_send=before_send,build_messages=build_messages)
            if slot=='repair_data':
                result['content']=json.dumps(terminal_raw)
            elif slot=='data' and s['complete_sibling']:
                result['content']=json.dumps(sample_reply('data','dataset'))
            return result
        monkeypatch.setattr(transport.model_channel,'send_once',send)
        repair_ticket=transport.role_repair_ticket(s['project'],s['version'],repair)
        actual=terminal_raw if unpaid_terminal else s['provider'].repair_role('data',repair,repair_ticket)
        if wrong_terminal_raw:
            actual=deepcopy(actual)
            actual['limits'][0]['text']='Locally changed text absent from the paid terminal reply'
        producer=dict(slot='repair_data',ticket=repair_ticket,wire_hash=seal(s['provider']._messages(repair)))
        with closing(sqlite3.connect(s['path'])) as db,db:
            primary.receive(db,s['version'],s['task_id'],packet=repair,raw=actual,producer=producer)
            family=rejection.replay(db,s['version'],'primary',base['origin_ticket'])
            assert family['status']==terminal
            source=dict(stage='primary',request_binding=base['origin_ticket'],terminal_result_binding=family['result']['binding'],
                        terminal_status=terminal)
            from app.research_lab import team_stalled_review as domain
            assert source in domain.pending_sources(db,s['version'])
            packet=domain.prepare(db,s['version'],source,project=s['project'])
        s.update(source=source,packet=packet,domain=domain,ticket=domain.ticket(packet))
        return s
    return create


@pytest.mark.parametrize('terminal',['no_progress','hold'])
def test_stalled_review_uses_exact_paid_terminal_and_read_only_known(stalled,terminal):
    s=stalled(terminal=terminal)
    assert transport.stalled_review_ticket(s['project'],s['version'],s['packet'])==s['ticket']
    assert s['provider'].known_stalled_review(s['packet'],s['ticket']) is None
    raw=s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['provider'].known_stalled_review(s['packet'],s['ticket'])==raw
    assert s['provider'].review_stalled(s['packet'],s['ticket'])==raw
    assert s['calls'].count('review_stalled')==1


def test_stalled_review_refuses_terminal_without_real_paid_repair(stalled):
    s=stalled(unpaid_terminal=True)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['calls']==before


def test_stalled_review_refuses_changed_raw_despite_real_paid_repair(stalled):
    s=stalled(wrong_terminal_raw=True)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['calls']==before


def test_stalled_review_fresh_send_rechecks_affected_task_state(stalled):
    s=stalled()
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.recover_once(db,s['version'],s['task_id'],binding=s['request']['binding'],
                              expected_head=dispatch.status(db,s['version'])['head'])
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['calls']==before


def test_unknown_stalled_review_keeps_original_claim_ticket(stalled):
    s=stalled()
    s['unknown']=True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['provider'].known_stalled_review(s['packet'],s['ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].review_stalled(s['packet'],s['ticket'])
    assert s['calls'].count('review_stalled')==1


@pytest.mark.parametrize('fault',['terminal','family','project','ticket','unreleased'])
def test_stalled_review_refuses_changed_source_or_send_permission(stalled,fault):
    s=stalled()
    packet=deepcopy(s['packet'])
    ticket=s['ticket']
    if fault=='terminal':
        packet['source']['terminal_result_binding']='f'*64
    elif fault=='family':
        packet['source']['request_binding']='f'*64
    elif fault=='project':
        packet['project']='f'*32
    elif fault=='ticket':
        ticket='f'*64
    else:
        s['provider'].released=False
    if packet!=s['packet']:
        packet['binding']=seal({key:value for key,value in packet.items() if key!='binding'})
        ticket=transport.stalled_review_ticket(s['project'],s['version'],packet)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].review_stalled(packet,ticket)
    assert s['calls']==before


def test_accepted_stalled_review_remains_readable_after_independent_work(stalled):
    s=stalled()
    s['unmetered']=True
    raw=s['provider'].review_stalled(s['packet'],s['ticket'])
    producer=dict(slot='review_stalled',ticket=s['ticket'],wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        s['domain'].receive(db,s['version'],s['source'],binding=s['packet']['binding'],raw=raw,producer=producer)
        saved=s['domain'].replay(db,s['version'],s['source'])
        assert saved['status']=='accepted' and saved['application']['kind']=='stalled_stop'
        sibling=dispatch.dispatch(db,s['version'],s['sibling'])
    s['complete_sibling']=True
    sibling_raw=s['provider'].role('data',sibling)
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.collect(db,s['version'],s['sibling'],binding=sibling['binding'],reply=sibling_raw)
        assert state['tasks'][s['sibling']]['state']=='returned'
    s['provider'].released=False
    before=list(s['calls'])
    assert s['provider'].known_stalled_review(s['packet'],s['ticket'])==raw
    proof=dict(source=s['source'],claim_binding=s['packet']['binding'],decision=raw,producer=producer,application=saved['application'],repair_binding=None)
    transport.verify_stalled_review_completion(s['root'],s['project'],s['version'],s['chain'],proof)
    with pytest.raises(ValueError):
        transport.verify_stalled_review_completion(s['root'],s['project'],s['version'],s['chain'],dict(proof,decision=dict(raw,reason='Unpaid text')))
    assert s['calls']==before


def test_invalid_stalled_decision_keeps_paid_raw_without_becoming_accepted(stalled):
    s=stalled()
    s['bad_review']=True
    raw=s['provider'].review_stalled(s['packet'],s['ticket'])
    producer=dict(slot='review_stalled',ticket=s['ticket'],wire_hash=seal(s['provider']._messages(s['packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        s['domain'].receive(db,s['version'],s['source'],binding=s['packet']['binding'],raw=raw,producer=producer)
        saved=s['domain'].replay(db,s['version'],s['source'])
        assert saved['status']=='rejected' and saved['raw']==raw and saved['application'] is None
    before=list(s['calls'])
    assert s['provider'].known_stalled_review(s['packet'],s['ticket'])==raw
    assert s['calls']==before
