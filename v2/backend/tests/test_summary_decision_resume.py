"""Decision identity deltas use issued research evidence, never transport notices."""
from copy import deepcopy
from app.research_lab import team_summary_work as adapter


def decision(binding='application'):
    return dict(source=dict(stage='task_action',request_binding='original',terminal_result_binding='result',terminal_status='no_progress'),source_binding='source',owner_result_binding='paid-owner-result',application=dict(kind='stalled_stop',binding=binding),decision=dict(action='stop_affected',affected_task_ids=['task'],reason='fixed adopted decision'))


def test_new_accepted_application_has_real_reference_and_no_fake_work():
    item=decision()
    fact,=adapter.fresh_decision_facts(dict(stalled_reviews=[]),dict(stalled_reviews=[item]))
    assert fact==dict(kind='stalled_review',reference={key:item[key] for key in ('source','source_binding','owner_result_binding','application')},decision=item['decision'])
    assert 'work_id' not in fact and 'task_id' not in fact
    assert adapter.fresh_decision_facts(dict(stalled_reviews=[item]),dict(stalled_reviews=[item]))==[]


def test_old_decision_and_transport_refresh_never_become_new_research_facts():
    old=dict(stalled_reviews=[decision()])
    current=deepcopy(old)
    current.update(round_head='new-head',transport_recovery='new-source',job_retry='new-request',wake='new-token')
    current['stalled_reviews'][0]['producer']=dict(ticket='transport-only')
    assert adapter.fresh_decision_facts(old,current)==[]
    # Rewording the same application also cannot manufacture a second identity.
    current['stalled_reviews'][0]['decision']['reason']='different text'
    assert adapter.fresh_decision_facts(old,current)==[]


def test_coordination_uses_actual_claim_and_applied_owner_receipt():
    actual=dict(case_id='case',request_binding='request',claim_binding='claim',repair_binding=None,continuation_binding='paid-result',owner_work_id='owner',owner_step_binding='step',owner_receipt=dict(application=dict(kind='business_decision',binding='application')),decision=dict(action='fixed'))
    fact,=adapter.fresh_decision_facts({},dict(coordination_decisions=[actual]))
    assert fact['reference']['application']==actual['owner_receipt']['application']
    assert fact['reference']['continuation_binding']=='paid-result'
    assert adapter.fresh_decision_facts(dict(coordination_decisions=[actual]),dict(coordination_decisions=[actual]))==[]


def test_remaining_dependencies_prevent_candidate_even_with_new_decision(monkeypatch):
    state=dict(stage_origin=dict(stage='summary'),state='no_progress',steps=[dict(packet=dict(owner_work_id='owner',stage_origin=dict(stage='summary')))],owner_work_id='owner')
    monkeypatch.setattr(adapter.summary,'facts',lambda *_:dict(eligible=False,evidence=dict(stalled_reviews=[decision()])))
    monkeypatch.setattr(adapter,'_resume_facts',lambda *_:(_ for _ in ()).throw(AssertionError('must keep waiting')))
    assert adapter.resume_candidate(None,'v',state) is None


def test_existing_nonempty_work_context_stays_byte_for_byte_when_decision_also_arrives(monkeypatch):
    # Contract fixture only: paid ancestry is exercised by the current27 normal chain.
    import json
    old=dict(binding='old-issued-evidence',stalled_reviews=[])
    evidence=dict(binding='new-issued-evidence',first_reply=dict(minimum_delivery='original minimum'),stalled_reviews=[decision()])
    packet=dict(owner_work_id='owner',binding='old-step',current_business_request=dict(issued_binding='old-issued',evidence=old))
    previous=dict(status='no_progress',packet=packet,result_binding='np-result')
    known=dict(previous)
    monkeypatch.setattr(adapter.summary,'require_issued',lambda *_args,**_kwargs:dict(event=dict(evidence=old)))
    from app.research_lab import team_owner_work as owner
    monkeypatch.setattr(owner,'require_known_result',lambda *_:known)
    fact=dict(task_id='task',role='data',work_id='new-work',completion_binding='completion',work=dict(proposal='fixed'))
    monkeypatch.setattr(adapter,'returned_work_facts',lambda _db,_v,source:[] if source==old else [fact])
    monkeypatch.setattr(adapter,'_evidence_state',lambda *_:([],dict(tasks=dict(task=dict(kind='primary',goal='original goal',completion_criteria='original criterion')))))
    monkeypatch.setattr(adapter,'fresh_decision_facts',lambda *_:(_ for _ in ()).throw(AssertionError('legacy works must retain the original purpose')))
    result=adapter._resume_facts(None,'v',previous,evidence)
    expected=dict(works=[fact],purpose=dict(minimum_delivery='original minimum',work_uses=[dict(kind='primary',task_id='task',work_id='new-work',goal='original goal',completion_criteria='original criterion')]))
    assert result==expected
    assert json.dumps(result,sort_keys=True)==json.dumps(expected,sort_keys=True)
