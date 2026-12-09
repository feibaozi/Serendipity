from copy import deepcopy
import pytest
from app.research_lab import owner_review_opinion_projection as projection
from app.research_lab.planning import canonical, seal


def sample():
    proposal=dict(disposition='design',reason='Original rationale',decision_use='Original next decision',
                  method_id=None,pilot=None,delivery_change=dict(type='unchanged'),
                  research_design=dict(evidence_refs=['dataset'],steps=['Original method step'],
                                       output='Original candidate report',stop='Original stop condition',execution=None),
                  validation=None,method_blocked=dict(unresolved='Missing operator',decision_needed='Lead decision'))
    fact=dict(task_id='task',role='method',work_id='work',completion_binding='completion',
              work=dict(role='method',work_id='work',refs=['dataset'],proposal=proposal,
                        seen_messages={},rendered_text='Redundant rendering'))
    return dict(owner_work_id='owner',binding='frozenclaim',work_resume_context=dict(
        **{'from':dict(step_binding='prior')},purpose=dict(requirement='Review returned work'),works=[fact]))


def test_owner_review_preserves_design_and_decision_but_not_full_prior_reply():
    original=sample();packet=deepcopy(original);out=projection.project(packet)
    fact=original['work_resume_context']['works'][0];view=out['work_resume_context']['works'][0]
    assert out['outbound_projection_version']==projection.VERSION
    assert view['task_id']==fact['task_id'] and view['completion_binding']==fact['completion_binding']
    assert view['review_opinion']['candidate_design']==fact['work']['proposal']['research_design']
    assert view['review_opinion']['decision_use']=='Original next decision'
    assert view['review_opinion']['method_blocked']==fact['work']['proposal']['method_blocked']
    assert view['source_work_hash']==seal(fact['work'])
    assert 'Redundant rendering' not in canonical(out)
    assert canonical(fact['work']['proposal']) not in canonical(out)
    assert packet==original
    assert out['work_resume_context']['purpose']==packet['work_resume_context']['purpose']


def test_wrong_work_identity_is_not_projected():
    packet=sample();packet['work_resume_context']['works'][0]['work']['work_id']='other'
    with pytest.raises(ValueError):projection.project(packet)


def test_absent_resume_context_leaves_the_original_wire_shape():
    packet=dict(owner_work_id='owner',binding='original',work_resume_context=None)
    assert projection.project(packet)==packet


def test_registered_method_alternative_keeps_its_actual_pilot_without_inventing_delivery_contract():
    packet=sample();fact=packet['work_resume_context']['works'][0]
    fact['work']['proposal']=dict(disposition='design',reason='Original reason',decision_use='Original decision',
                                method_id='registered',pilot=dict(unit='stock',uncertainty='original',stop='original'))
    view=projection.project(packet)['work_resume_context']['works'][0]['review_opinion']
    assert view['controlled_method']==dict(method_id='registered',pilot=fact['work']['proposal']['pilot'])
    assert 'delivery_change' not in view


def test_returned_peer_work_uses_its_assistance_contract_even_for_method_assignee():
    packet=sample();fact=packet['work_resume_context']['works'][0]
    fact['work']['proposal']=dict(status='supported',finding='Original checked answer',refs=['dataset'])
    opinion=projection.project(packet)['work_resume_context']['works'][0]
    assert opinion['review_opinion']==dict(support_status='supported',finding='Original checked answer')
    assert canonical(fact['work']['proposal']) not in canonical(opinion)


@pytest.mark.parametrize('versioned',[False,True,'v1'])
def test_paid_wire_is_read_by_its_explicit_protocol_not_rewritten(monkeypatch,versioned):
    """Exact history adapter; ledger-version and claim authority are fixed leaves."""
    from contextlib import contextmanager
    from app.api import research_role_transport as transport
    from app.research_lab import owner_transport_recovery,team_owner_work
    packet=sample()
    packet.update(project='p',version='v',instruction='Original instruction',schema=dict(type='object'),
                  stage_origin=dict(stage='coordination'),
                  current_business_request=dict(binding='business',stage='coordination'))
    original_packet=deepcopy(packet)
    ticket=team_owner_work.ticket(packet)
    if versioned == 'v1':
        from app.research_lab.owner_wire_v1_history import messages_v1
        wire=messages_v1(packet)
    elif versioned:
        wire=transport._Provider._messages(packet)
    else:
        wire=[dict(role='system',content=packet['instruction']+'\nJSON Schema: '+canonical(packet['schema'])),
              dict(role='user',content=canonical({k:v for k,v in packet.items() if k not in ('instruction','schema')}))]
    frozen=deepcopy(wire)
    claim=dict(event=dict(op='claim',packet=packet,ticket=ticket))
    monkeypatch.setattr(transport.specialist_rounds,'history',lambda *args:[claim])
    @contextmanager
    def connection(*args):yield object()
    monkeypatch.setattr(transport.dialogue,'connection',connection)
    monkeypatch.setattr(transport.chain_budget,'require_model_grant_version',lambda *args,**kwargs:None)
    def attempt(*args,**kwargs):
        return dict(link=('chain','grant',1),result=dict(status='returned'),wire=deepcopy(wire),grant={})
    monkeypatch.setattr(owner_transport_recovery,'resolve',attempt)
    actual=transport._immutable_owner_messages(object(),'root','p','v','chain',packet,ticket)
    assert actual==frozen
    assert packet==original_packet
    if versioned:
        import json
        body=json.loads(wire[1]['content']);body['work_resume_context']['works'][0]['review_opinion']['basis']='tampered'
        wire[1]['content']=canonical(body)
        with pytest.raises(ValueError,match='opinion protocol'):
            transport._immutable_owner_messages(object(),'root','p','v','chain',packet,ticket)
