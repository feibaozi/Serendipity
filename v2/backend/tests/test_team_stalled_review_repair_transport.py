"""A lead revises its rejected stalled decision under an exact new paid claim."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_round as rounds
from app.research_lab import team_rejection as rejection, team_dispatch as dispatch
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_stalled_transport import stalled as stalled_parent


@pytest.fixture
def revision(stalled_parent,monkeypatch):
    def create(*,unpaid_original=False,wrong_original_raw=False):
        s=stalled_parent()
        s.update(bad_review=True,repair_unknown=False,repair_partial=False,repair_unmetered=False)
        sender=transport.model_channel.send_once
        def send(route,messages,output,*,before_send,build_messages):
            slot=build_messages.__self__.purpose.split(':')[1]
            if slot=='repair_stalled_review':
                before_send()
                s['calls'].append(slot)
                wire=json.dumps(messages)
                assert 'LOCAL_BAD_REVIEW_RESPONSE_TEXT' not in wire and 'UNREGISTERED_STALLED_TARGET' not in wire
                if s['repair_unknown']:
                    raise OSError('Fixed interruption of original lead stalled revision')
                raw=dict(action='stop_affected',reason='停止当前受阻任务，保留独立成果和未决问题。',
                         affected_task_ids=[s['task_id']]+(['ANOTHER_INVALID_TARGET'] if s['repair_partial'] else []))
                return dict(content=json.dumps(raw),finish_reason='stop',
                            usage=None if s['repair_unmetered'] else dict(prompt_tokens=10,completion_tokens=20))
            result=sender(route,messages,output,before_send=before_send,build_messages=build_messages)
            if slot=='review_stalled':
                raw=json.loads(result['content'])
                raw['reason']='LOCAL_BAD_REVIEW_RESPONSE_TEXT'
                result['content']=json.dumps(raw)
            return result
        monkeypatch.setattr(transport.model_channel,'send_once',send)
        original=(dict(action='stop_affected',reason='LOCAL_BAD_REVIEW_RESPONSE_TEXT',affected_task_ids=['UNREGISTERED_STALLED_TARGET'])
                  if unpaid_original else s['provider'].review_stalled(s['packet'],s['ticket']))
        if wrong_original_raw:
            original=dict(original,reason='Local text not returned on the original lead ticket')
        producer=dict(slot='review_stalled',ticket=s['ticket'],wire_hash=seal(s['provider']._messages(s['packet'])))
        with closing(sqlite3.connect(s['path'])) as db,db:
            s['domain'].receive(db,s['version'],s['source'],binding=s['packet']['binding'],raw=original,producer=producer)
            saved=s['domain'].replay(db,s['version'],s['source'])
            assert saved['status']=='rejected' and saved['raw']==original
            base=s['domain'].repair_base(db,s['version'],s['source'])
            assert base['original_claim_binding']==s['packet']['binding']
            rejection.record(db,s['version'],'stalled_review',s['packet']['binding'],raw=original,
                errors=rejection.safe_stalled_review_errors(base,original,ValueError('affected target outside source')),
                producer=producer)
            claim=rejection.prepare(db,s['version'],'stalled_review',s['packet']['binding'],base_request=base,project=s['project'])
        s.update(original_raw=original,repair_base=base,repair_packet=claim,
                 repair_ticket=transport.stalled_review_repair_ticket(s['project'],s['version'],claim))
        return s
    return create


def test_stalled_lead_revision_proves_three_paid_layers_and_preserves_original_known(revision):
    s=revision()
    provider=s['provider']
    assert s['repair_ticket']==rejection.ticket(s['project'],s['repair_packet'])
    assert provider.known_stalled_review_repair(s['repair_packet'],s['repair_ticket']) is None
    s['repair_unmetered']=True
    raw=provider.repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    producer=dict(slot='repair_stalled_review',ticket=s['repair_ticket'],wire_hash=seal(provider._messages(s['repair_packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        s['domain'].receive_repair(db,s['version'],s['source'],packet=s['repair_packet'],raw=raw,producer=producer)
        saved=s['domain'].replay(db,s['version'],s['source'])
        assert saved['status']=='accepted' and saved['raw']==s['original_raw']
        assert saved['producer']['slot']=='review_stalled' and saved['effective_raw']==raw
        assert saved['effective_producer']==producer and saved['repair_binding']==s['repair_packet']['binding']
        proof=dict(source=s['source'],claim_binding=s['packet']['binding'],decision=raw,producer=producer,
                   application=saved['application'],repair_binding=saved['repair_binding'])
    provider.released=False
    before=list(s['calls'])
    assert provider.known_stalled_review(s['packet'],s['ticket'])==s['original_raw']
    assert provider.known_stalled_review_repair(s['repair_packet'],s['repair_ticket'])==raw
    transport.verify_stalled_review_completion(s['root'],s['project'],s['version'],s['chain'],proof)
    with pytest.raises(ValueError):
        transport.verify_stalled_review_completion(s['root'],s['project'],s['version'],s['chain'],dict(proof,repair_binding=None))
    assert s['calls']==before and s['calls'].count('repair_stalled_review')==1


@pytest.mark.parametrize('fault',['unpaid','changed_raw'])
def test_stalled_revision_requires_actual_original_paid_lead_reply(revision,fault):
    s=revision(unpaid_original=fault=='unpaid',wrong_original_raw=fault=='changed_raw')
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    assert s['calls']==before


def test_unknown_stalled_revision_never_changes_ticket_or_resends(revision):
    s=revision()
    s['repair_unknown']=True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    assert s['provider'].known_stalled_review_repair(s['repair_packet'],s['repair_ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    assert s['calls'].count('repair_stalled_review')==1


def test_stalled_revision_known_keeps_frozen_wire_after_independent_task_returns(revision):
    s=revision()
    raw=s['provider'].repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    producer=dict(slot='repair_stalled_review',ticket=s['repair_ticket'],wire_hash=seal(s['provider']._messages(s['repair_packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        s['domain'].receive_repair(db,s['version'],s['source'],packet=s['repair_packet'],raw=raw,producer=producer)
        sibling=dispatch.dispatch(db,s['version'],s['sibling'])
    s['complete_sibling']=True
    sibling_raw=s['provider'].role('data',sibling)
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.collect(db,s['version'],s['sibling'],binding=sibling['binding'],reply=sibling_raw)
        assert state['tasks'][s['sibling']]['state']=='returned'
    before=list(s['calls'])
    s['provider'].released=False
    assert s['provider'].known_stalled_review(s['packet'],s['ticket'])==s['original_raw']
    assert s['provider'].known_stalled_review_repair(s['repair_packet'],s['repair_ticket'])==raw
    assert s['calls']==before


@pytest.mark.parametrize('fault',['original','source','ticket','unreleased'])
def test_stalled_revision_refuses_wrong_claim_source_or_permission(revision,fault):
    s=revision()
    packet=deepcopy(s['repair_packet'])
    ticket=s['repair_ticket']
    if fault=='original':
        packet['evidence']['original_claim_binding']='f'*64
    elif fault=='source':
        packet['evidence']['source']['terminal_result_binding']='f'*64
    elif fault=='ticket':
        ticket='f'*64
    else:
        s['provider'].released=False
    if packet!=s['repair_packet']:
        packet['binding']=seal({key:value for key,value in packet.items() if key!='binding'})
        ticket=transport.stalled_review_repair_ticket(s['project'],s['version'],packet)
    before=list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_stalled_review(packet,ticket)
    assert s['calls']==before


@pytest.mark.parametrize('forged_parent',[False,True])
def test_second_stalled_revision_requires_actual_paid_parent_after_objective_correction(revision,forged_parent):
    s=revision()
    s['repair_partial']=True
    raw=s['provider'].repair_stalled_review(s['repair_packet'],s['repair_ticket'])
    if forged_parent:
        raw=dict(raw,reason='Local text absent from the paid repair ticket')
    producer=dict(slot='repair_stalled_review',ticket=s['repair_ticket'],wire_hash=seal(s['provider']._messages(s['repair_packet'])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        s['domain'].receive_repair(db,s['version'],s['source'],packet=s['repair_packet'],raw=raw,producer=producer)
        base=s['domain'].repair_base(db,s['version'],s['source'])
        second=rejection.prepare(db,s['version'],'stalled_review',s['packet']['binding'],base_request=base,project=s['project'])
    assert second is not None and second['parent_claim_binding']==s['repair_packet']['binding']
    ticket=transport.stalled_review_repair_ticket(s['project'],s['version'],second)
    s['repair_partial']=False
    before=list(s['calls'])
    if forged_parent:
        with pytest.raises(ValueError):
            s['provider'].repair_stalled_review(second,ticket)
        assert s['calls']==before
    else:
        assert s['provider'].repair_stalled_review(second,ticket)['affected_task_ids']==[s['task_id']]
        assert s['calls'].count('repair_stalled_review')==2
