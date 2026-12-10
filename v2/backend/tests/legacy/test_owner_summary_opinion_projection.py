"""New summary wires contain bounded business opinions, never archived envelopes."""
from copy import deepcopy
import pytest

from app.research_lab import specialist_rounds  # Normal research-core initialization order.
from app.research_lab import owner_review_opinion_projection as p
from app.research_lab.planning import canonical,seal

OLD='ARCHIVED_COMPLETE_REPLY_MUST_STAY_LOCAL'


def peer():
    return dict(status='supported',finding='Allowed colleague finding.',refs=['_question'])


def packet():
    reply=dict(form='text',unit=None,denominator=None,caveat='Allowed limitation.',refs=['_question'])
    evidence=dict(items=[dict(task_id='t',role='display',kind='primary',state='returned',work_id='w',
        goal='Review presentation.',completion_criteria='State the limits.',reply=reply,proposal=OLD,
        independent_text=OLD,material_scope=dict(materials=dict(secret=OLD)),raw=OLD)],
        peer_assistance=[dict(task_id='a',role='data',state='returned',work_id='aw',reply=peer(),
            material_scope=dict(secret=OLD),messages=[dict(op='failure',message_id='failed',failure_code='format',
            error='Safe format diagnostic.',raw=OLD),dict(op='repair_answer',message_id='fixed',repair_of_failure='failed',
            reply=peer(),source_scope=dict(secret=OLD),raw=OLD)])],
        first_reply=dict(initial_answer='Allowed initial position.',minimum_delivery='Concrete delivery.',assignments=[dict(raw=OLD)]),
        primary_publication=dict(binding='pub',event=dict(input_scope=dict(secret=OLD),raw=OLD)),
        lead_owner_receipt=dict(raw=OLD),lead_input_scope=dict(secret=OLD),materials=dict(secret=OLD),
        platform_capability_reassessments=[dict(binding='cap',authorized_to_execute=False,
            capabilities=dict(protocol='caps',role_operations=dict(data=['library_metadata']),raw=OLD),raw=OLD)],
        pending_peer_updates=[])
    business=dict(stage='summary',binding='business',question='Original question?',minimum_delivery='Concrete delivery.',
        evidence=evidence,materials=dict(secret=OLD),source_versions=dict(secret=OLD),raw=OLD,schema=dict(raw=OLD))
    return dict(owner_summary_wire_protocol=p.SUMMARY_VERSION,stage_origin=dict(stage='summary',raw=OLD),
        project='project',version='v',owner_work_id='owner',binding='bound',question='Original question?',
        minimum_delivery='Concrete delivery.',instruction='Authoritative owner instruction.',schema=dict(type='object'),
        current_business_request=business,materials={'_question':'Original question?','peer:x':canonical(peer()),
            'unknown_reviewed_material':OLD,'intent_confirmation':canonical(dict(binding='intent',minimum_delivery='Concrete delivery.',
                epoch=1,confirmed_by=OLD,original_text=OLD)),
            'tool:x':canonical(dict(operation='catalogue_discover',status='available',rows_read=0,raw=OLD,
                items=[dict(dataset_id='source',symbols=['X'],fields=['d','value'],raw=OLD)]))},
        source_versions=dict(secret=OLD),input_origins=[dict(raw=OLD)],activation=dict(raw=OLD),raw=OLD,
        assignment_context=dict(raw=OLD,visible_tasks=dict(t=dict(role='display',kind='primary',state='returned',work_id='w',refs=['_question'],raw=OLD))),
        platform_capabilities=dict(protocol='caps',role_operations=dict(data=['library_metadata']),raw=OLD),
        contract_update=dict(protocol='contract',schema_hash='hash',raw=OLD),
        peer_messages=[dict(message_id='m',reply=peer(),source_scope=dict(raw=OLD),raw=OLD)],
        prior_progress=[dict(summary='Allowed owner progress.',unresolved=['Still open.'],evidence_refs=['_question'],
            next_action='continue',raw=OLD)],
        prior_requests=[dict(step_binding='s',raw=OLD,ask_role=dict(role='data',question='Check availability.',
            decision_use='Decide whether to continue.',refs=['_question'],raw=OLD))],
        repair_context=dict(step_binding='s',raw=OLD,safe_errors=dict(code='missing',raw=OLD,
            issues=[dict(type='required',path=['field'],rule='required_field',message='Supply the required field.',raw=OLD)])),
        terminal_context=dict(status='hold',raw=OLD,hold_opinion=dict(reason='Allowed hold.',reopen_when=['New evidence.'],raw=OLD)),
        stall_context=dict(case_id='case',raw=OLD,basis=dict(raw=OLD),known_steps=[dict(step_binding='s',status='no_progress',raw=OLD)],
            wait_requests=[dict(request_id='request',role='data',question='Is a source available?',raw=OLD)]),
        work_resume_context=None)


def test_every_summary_container_uses_allowlisted_opinions_and_keeps_original_local():
    original=packet();before=deepcopy(original)
    view=p.project_summary(original)
    assert original==before
    text=canonical(view)
    assert OLD not in text
    assert view['source_owner_packet_binding']=='bound'
    assert view['owner_summary_wire_protocol']==p.SUMMARY_VERSION
    assert view['schema']==original['schema'] and view['instruction'].startswith(original['instruction'])
    assert view['stage_origin']==dict(stage='summary') and 'material_directory' in view['instruction']
    item=view['current_business_request']['evidence']['items'][0]
    assert item['opinion']['caveat']=='Allowed limitation.' and item['opinion']['form']=='text'
    assert item['source_reply_hash']==seal(original['current_business_request']['evidence']['items'][0]['reply'])
    assert view['peer_messages'][0]['opinion']==dict(support_status='supported',finding='Allowed colleague finding.')
    assert view['peer_messages'][0]['evidence_refs']==['_question']
    assert view['prior_progress'][0]['unresolved']==['Still open.']
    assert view['assignment_context']['visible_tasks']['t']['work_id']=='w'
    assert view['repair_context']['safe_errors']['issues'][0]['message']=='Supply the required field.'
    assert view['repair_context']['safe_errors']['issues'][0]['rule']=='required_field'
    assert canonical(peer()) not in text
    assert 'material_scope' not in text and 'source_scope' not in text and 'input_scope' not in text


def test_summary_resumed_method_keeps_design_validation_and_blocked_judgment_only():
    value=packet()
    proposal=dict(disposition='partial',reason='Allowed method reason.',decision_use='Choose a feasible next step.',
        research_design=dict(evidence_refs=['_question'],steps=['Design step.'],output='Expected report.',stop='Missing input.',execution=None),
        method_blocked=dict(approaches=['Tried controlled tools.'],evidence_refs=['_question'],
            unresolved='A required operator is unavailable.',decision_needed='Narrow or build the operator.'),
        validation=None,raw=OLD)
    fact=dict(task_id='m',role='method',work_id='mw',completion_binding='completion',
        work=dict(role='method',work_id='mw',refs=['_question'],proposal=proposal,rendered_text=OLD,raw=OLD))
    value['work_resume_context']=dict(works=[fact],purpose=dict(requirement='Review returned method.',impact='Choose next work.',raw=OLD),raw=OLD)
    view=p.project_summary(value)
    opinion=view['work_resume_context']['works'][0]['opinion']
    assert opinion['research_design']==proposal['research_design']
    assert opinion['method_blocked']==proposal['method_blocked']
    assert OLD not in canonical(view)
    fact['work']['work_id']='wrong'
    with pytest.raises(ValueError,match='identity'):p.project_summary(value)


@pytest.mark.parametrize('key',['raw','context','source_scope'])
def test_nested_extra_in_method_design_is_rejected_instead_of_transmitted(key):
    value=packet()
    reply=dict(disposition='design',reason='Reason.',decision_use='Use design.',research_design=dict(
        evidence_refs=['_question'],steps=['Step.'],output='Report.',stop='Stop.',execution=None,**{key:OLD}))
    value['current_business_request']['evidence']['items']=[dict(task_id='m',role='method',state='returned',work_id='mw',reply=reply)]
    with pytest.raises(ValueError):p.project_summary(value)


def test_unknown_nonempty_business_evidence_is_explicitly_blocked():
    value=packet();value['current_business_request']['evidence']['unknown_future_review']=[dict(raw=OLD)]
    with pytest.raises(ValueError,match='unsupported nonempty summary evidence container: unknown_future_review'):
        p.project_summary(value)


def test_confirmed_user_continuation_and_prior_review_keep_required_business_meaning():
    value=packet()
    value['prior_reviews']=[dict(binding='review',raw=OLD,review=dict(reason='Actual lead judgment.',raw=OLD,
        items=[dict(task_id='t',role='display',work_id='w',outcome='maintain',reason='Keep limited view.',basis='Missing data.',raw=OLD)]))]
    evidence=value['current_business_request']['evidence']
    evidence['user_clarifications']=[dict(binding='answer',kind='user_research_clarification',question='Which scope?',
        answer='Separate stock and market.',request_kind='intent',authorized_to_execute=False,raw=OLD)]
    evidence['user_delivery_intents']=[dict(binding='delivery',minimum_delivery='Updated delivery.',question='Original question?',raw=OLD)]
    value['design_reference_scope']=dict(protocol='refs',refs=['_question'],raw=OLD)
    view=p.project_summary(value)
    assert view['prior_reviews'][0]['review']['work_assessments'][0]['outcome']=='maintain'
    assert view['current_business_request']['evidence']['user_clarifications'][0]['answer']=='Separate stock and market.'
    assert view['current_business_request']['evidence']['user_delivery_intents'][0]['minimum_delivery']=='Updated delivery.'
    assert view['design_reference_scope']['refs']==['_question']
    assert OLD not in canonical(view)


def test_protocol_and_current_stage_are_mandatory_and_old_projection_unchanged():
    value=packet();del value['owner_summary_wire_protocol']
    with pytest.raises(ValueError,match='protocol'):p.project_summary(value)
    assert p.project(value)==value
    value['owner_summary_wire_protocol']=p.SUMMARY_VERSION;value['stage_origin']['stage']='lead'
    with pytest.raises(ValueError,match='protocol'):p.project_summary(value)


@pytest.mark.parametrize('bad',['C:/private/series.parquet','[1,2,3,4,5,6]'])
def test_path_or_raw_array_in_selected_opinion_is_not_sent(bad):
    value=packet();value['peer_messages'][0]['reply']['finding']=bad
    with pytest.raises(ValueError):p.project_summary(value)


def test_primary_data_and_minimal_method_are_opinions_not_full_reply_objects():
    value=packet()
    data=dict(observed=None,refs=[],limits=[dict(kind='missing',text='Required data absent.',refs=['_question'],recheck=None)])
    method=dict(disposition='wait',reason='Need data.',decision_use='Choose scope.',method_id=None,pilot=None)
    value['current_business_request']['evidence']['items']=[
        dict(task_id='data',role='data',state='returned',work_id='dw',reply=data),
        dict(task_id='method',role='method',state='returned',work_id='mw',reply=method)]
    view=p.project_summary(value)
    choices=view['current_business_request']['evidence']['items']
    assert choices[0]['opinion']['limitations']==data['limits'] and choices[0]['evidence_refs']==[]
    assert choices[1]['opinion']['position']=='wait' and choices[1]['opinion']['rationale']=='Need data.'
    assert canonical(data) not in canonical(view) and canonical(method) not in canonical(view)


def history_packet(delivery):
    value=packet()
    evidence=value['current_business_request']['evidence']
    historical=deepcopy(evidence['items'][0])
    historical['review']=dict(owner_work_id='prior-owner',step_binding='prior-step',result_binding='prior-result',
        raw=OLD,choice=dict(task_id='t',role='display',work_id='w',outcome='adopt',reason='Stage report accepted.',
            basis='Exact returned report.',plan_readiness='blocked',delivery=delivery,raw=OLD))
    evidence.update(review_scope=dict(protocol='published_round_review_v1',round_id='round',
        publication_binding='publication',task_ids=['current']),history_items=[historical])
    value['binding']=seal({k:v for k,v in value.items() if k!='binding'})
    return value


@pytest.mark.parametrize('delivery',[None,dict(scope='required',status='satisfied',work_id='w')])
def test_history_delivery_projection_preserves_original_claim_and_nullable_shape(delivery):
    from app.research_lab import team_owner_work
    value=history_packet(delivery);before=deepcopy(value)
    ticket=team_owner_work.ticket(value)
    view=p.project_summary(value)
    choice=view['current_business_request']['evidence']['history_items'][0]['prior_review']['choice']
    assert choice['delivery']==delivery and choice['plan_readiness']=='blocked'
    assert value==before and team_owner_work.ticket(value)==ticket
    assert view['source_owner_packet_binding']==value['binding']
    assert OLD not in canonical(view)


def test_history_delivery_projects_only_allowlisted_fields_and_blocks_nested_selected_values():
    value=history_packet(dict(scope='required',status='satisfied',work_id='w',
        raw={'path':'C:/private/series.parquet','complete_reply':OLD}))
    before=deepcopy(value)
    view=p.project_summary(value)
    choice=view['current_business_request']['evidence']['history_items'][0]['prior_review']['choice']
    assert choice['delivery']==dict(scope='required',status='satisfied',work_id='w')
    assert OLD not in canonical(view) and 'C:/private/' not in canonical(view)
    assert value==before
    value['current_business_request']['evidence']['history_items'][0]['review']['choice']['delivery']['scope']={'raw':OLD}
    with pytest.raises(ValueError,match='explicit nested projection'):
        p.project_summary(value)
