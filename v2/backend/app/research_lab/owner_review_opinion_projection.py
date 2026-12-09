"""Necessary returned-work opinions for a lead's real review, never raw replies.

Only the outbound view changes. The source work and frozen owner claim retain
their complete originals for local finalization and provenance checks.
"""
from copy import deepcopy
import json

from .planning import seal
from .role_opinion_projection import OPINION_FIELDS

VERSION = 'owner_role_review_opinions_v2'
SUMMARY_VERSION = 'owner_summary_opinions_v1'


def review_opinion(role, proposal):
    if 'status' in proposal and 'finding' in proposal:
        from .team_consultation import PeerAnswer
        answer = PeerAnswer.model_validate(proposal).model_dump()
        opinion = dict(support_status=answer['status'],finding=answer['finding'])
    elif role == 'method':
        # Candidate design and actual validation are essential to lead review.
        # Null parser alternatives and the redundant full rendered reply are not.
        opinion = dict(position=proposal['disposition'], basis=proposal['reason'],
                       decision_use=proposal['decision_use'],
                       candidate_design=deepcopy(proposal.get('research_design')),
                       method_blocked=deepcopy(proposal.get('method_blocked')),
                       validation=deepcopy(proposal.get('validation')))
        if 'delivery_change' in proposal:
            opinion['delivery_change'] = deepcopy(proposal['delivery_change'])
        if proposal.get('method_id') is not None or proposal.get('pilot') is not None:
            opinion['controlled_method'] = dict(method_id=proposal.get('method_id'),pilot=deepcopy(proposal.get('pilot')))
    elif role == 'data':
        opinion = dict(finding=deepcopy(proposal['observed']),limitations=deepcopy(proposal['limits']))
    else:
        fields = OPINION_FIELDS[role]
        opinion = {key:deepcopy(proposal[key]) for key in fields if key in proposal}
    return opinion


def _review(fact):
    work = fact['work']
    if (work['work_id'] != fact['work_id'] or work['role'] != fact['role']
            or not fact['completion_binding']):
        raise ValueError('owner review opinion differs from its exact completed work')
    proposal = work['proposal']
    opinion = review_opinion(fact['role'], proposal)
    return dict(**{key:deepcopy(fact[key]) for key in ('task_id','role','work_id','completion_binding')},
                source_work_hash=seal(work),source_proposal_hash=seal(proposal),
                evidence_refs=deepcopy(work['refs']),seen_messages=deepcopy(work['seen_messages']),
                opinion_scope='returned_work_for_lead_review',full_submission_included=False,
                review_opinion=opinion)


def project(packet):
    """Encode the known returned-work resume container with explicit protocol."""
    result = deepcopy(packet)
    context = packet.get('work_resume_context')
    if not context or not context.get('works'):
        return result
    result['work_resume_context']['works'] = [_review(fact) for fact in context['works']]
    result['outbound_projection_version'] = VERSION
    result['source_owner_packet_binding'] = packet['binding']
    return result


def _atoms(value):
    """Selected prose/identities only; nested objects need an explicit projector."""
    if isinstance(value,str):
        from .team_alignment import IntentOpinion
        return IntentOpinion.intent_value(value) if value else value
    if value is None or isinstance(value,(bool,int,float)):
        return value
    if isinstance(value,list):
        return [_atoms(item) for item in value]
    raise ValueError('summary opinion field requires an explicit nested projection')


def _fields(value,names):
    return {key:_atoms(value[key]) for key in names if key in value}


def _typed_text(value):
    if isinstance(value,dict):return {key:_typed_text(item) for key,item in value.items()}
    if isinstance(value,list):return [_typed_text(item) for item in value]
    return _atoms(value)


def _summary_opinion(role,reply):
    """Read allowed opinions from the actual structured reply, not its rendering."""
    from . import specialist_pilot as pilot, specialist_advice as advice
    if 'status' in reply and 'finding' in reply:
        from .team_consultation import PeerAnswer
        parsed=PeerAnswer.model_validate(reply).model_dump()
        return dict(support_status=_atoms(parsed['status']),finding=_atoms(parsed['finding']))
    if role=='method':
        result=_fields(reply,('decision_use','method_id'))
        result.update(position=_atoms(reply['disposition']),rationale=_atoms(reply['reason']))
        for key,model in (('research_design',pilot.ResearchDesign),('method_blocked',pilot.MethodBlocked),
                          ('validation',pilot.MethodValidation),('delivery_change',pilot.DeliveryChange),('pilot',pilot.Pilot)):
            if reply.get(key) is not None:
                result[key]=_typed_text(model.model_validate(reply[key]).model_dump())
        return result
    if role=='data':
        parsed=pilot.DataReply.model_validate(reply).model_dump()
        return dict(finding=_atoms(parsed['observed']),limitations=[
            _fields(item,('kind','text','refs','recheck')) for item in parsed['limits']])
    parsed=advice.ROLES[role][0].model_validate(reply).model_dump()
    names=OPINION_FIELDS[role]
    if role=='display':names=('form',*names)
    result=_fields(parsed,tuple(key for key in names if key not in ('basis','ambiguity')))
    if 'basis' in names:
        result['basis']=_fields(parsed['basis'],('ref','quote')) if parsed.get('basis') else None
    if 'ambiguity' in names:
        result['ambiguity']=_fields(parsed['ambiguity'],('readings','boundary_example','question')) if parsed.get('ambiguity') else None
    return result


def _summary_item(item):
    result=_fields(item,('task_id','role','kind','state','work_id','goal','completion_criteria','depends_on','refs','evidence_refs','error'))
    if 'data_batch_facts' in item:
        from .team_task_data_facts import review_batches
        if item['role'] != 'data' or item['state'] != 'returned' or not item.get('work_id'):
            raise ValueError('batch facts require a returned data submission')
        result['data_batch_facts'] = review_batches(item['data_batch_facts'])
        from .team_task_data_facts import FACT_BASIS
        result['data_fact_basis'] = FACT_BASIS
        if any(value['task_id'] != item['task_id'] for value in result['data_batch_facts']):
            raise ValueError('batch facts belong to another task')
    if 'data_tool_counts' in item:
        from .team_task_data_facts import review_counts
        if item['role'] != 'data' or item['state'] != 'returned' or not item.get('work_id'):
            raise ValueError('tool counts require a returned data submission')
        result['data_tool_counts'] = review_counts(item['data_tool_counts'])
    if item.get('reply') is not None:
        if item.get('state')!='returned' or not item.get('work_id'):
            raise ValueError('summary review opinion requires an actual returned work')
        result.update(opinion=_summary_opinion(item['role'],item['reply']),evidence_refs=_atoms(item['reply'].get('refs',[])),source_reply_hash=seal(item['reply']))
    return result


def _summary_message(message):
    result=_fields(message,('request_id','message_id','task_id','work_id','op','kind','failure_code','error','repair_of_failure'))
    if message.get('reply') is not None:
        result.update(opinion=_summary_opinion('peer',message['reply']),evidence_refs=_atoms(message['reply']['refs']),source_reply_hash=seal(message['reply']))
    # Mechanical linkage is useful, but its source scopes/producers/raw stay local.
    return result


def _capabilities(value):
    result=_fields(value,('protocol','owner_user_request','operation_domain','authorized_to_execute'))
    if 'role_operations' in value:
        result['role_operations']={role:_atoms(ops) for role,ops in value['role_operations'].items()}
    if 'registered_role_operations' in value:
        result['registered_role_operations']={role:_atoms(ops) for role,ops in value['registered_role_operations'].items()}
    if 'conditional_operations' in value:
        result['conditional_operations']={role:{op:_fields(condition,('missing','execution_requires'))
            for op,condition in choices.items()} for role,choices in value['conditional_operations'].items()}
    if 'material_scope' in value:
        result['material_scope']=_fields(value['material_scope'],('refs','fingerprint'))
    if 'metadata_search' in value:
        result['metadata_search']=_fields(value['metadata_search'],('scope','entity_value_search','zero_hits_establish_entity_absence'))
    if 'library_research' in value:
        result['library_research']=_fields(value['library_research'],('protocol','purpose_status','metadata_scope',
            'registered_catalogue_scope','local_qualification_permission','formal_execution_authorized','external_transfer_authorized'))
    return result


def _material(ref,value):
    result=dict(source_value_hash=seal(value))
    if ref=='_question':
        return dict(result,kind='original_question')
    try:
        parsed=json.loads(value)
    except (TypeError,ValueError):
        # Reviewed generic prose is never retransmitted by guessing its kind.
        return dict(result,kind='reviewed_material_reference')
    if not isinstance(parsed,dict):
        return dict(result,kind='reviewed_material_reference')
    if ref.startswith('peer:'):
        return dict(result,kind='peer_opinion',opinion=_summary_opinion('peer',parsed),evidence_refs=_atoms(parsed['refs']))
    if ref=='intent_confirmation':
        return dict(result,kind='confirmed_intent',**_fields(parsed,('binding','epoch','minimum_delivery')))
    if ref=='research_intent':
        # Its normalized slots are already compiled by intent_alignment. Do not
        # copy the confirmation envelope, original answers, evidence or context.
        definitions={}
        for name,slot in parsed.get('definitions',{}).items():
            if name not in ('population','metric','signal','outcome','decision_time'):
                raise ValueError('unsupported confirmed research intent slot')
            definitions[name]=dict(origin=_atoms(slot['origin']),value=_intent_value(slot.get('value')))
        return dict(result,kind='confirmed_research_intent',**_fields(parsed,('origin','epoch','minimum_delivery',
            'research_observations','execution_authorized')),definitions=definitions,
            narrative=_fields(parsed.get('narrative',{}),('purpose','requested_mode')),
            issues=[_fields(issue,('target','question')) for issue in parsed.get('issues',[])])
    if ref=='team_capabilities':
        return dict(result,kind='platform_capabilities',**_fields(parsed,('dispatch_policy','role_design','authorized_to_execute')))
    if ref.startswith(('tool:','prototype:')):
        summary=dict(result,kind='tool_diagnostic',**_fields(parsed,('operation','status','code','reason','dataset_id',
            'candidate_id','metadata_only','rows_read','scan_complete','bounded_reason','matching_rows',
            'invalid_key_rows','duplicate_key_rows','observed_coverage_checked','coverage_basis',
            'trading_calendar_coverage_verified','formal_execution_authorized','external_allowed','verification_scope')))
        if parsed.get('operation')=='catalogue_discover':
            summary['declared_sources']=[_fields(item,('dataset_id','fields','symbols','start','end','calendar_count',
                'research_allowed','external_allowed','observed_coverage_checked')) for item in parsed.get('items',[])]
        if parsed.get('operation') in ('library_batch','library_batch_control'):
            from .team_task_data_facts import review_batch_result
            summary.update(review_batch_result(parsed))
        if parsed.get('operation')=='library_key_diagnostics':
            summary.update(_fields(parsed, ('physical_rows','sampled_rows','manifest_partitions',
                'symbol_type','date_type','format_confirmed','timestamp_unit',
                'sample_scope','rows_filtered_by_requested_window')))
            summary['symbol_shapes'] = [dict(shape=_atoms(shape), count=_atoms(count))
                                        for shape, count in parsed.get('symbol_shapes', {}).items()]
            summary['integer_digit_widths'] = [dict(width=int(width), count=_atoms(count))
                                              for width, count in parsed.get('integer_digit_widths', {}).items()]
            partition = parsed.get('partition_sample')
            summary['partition_sample'] = (_fields(partition, ('ordinal','declared_start','declared_end',
                'physical_rows','sampled_rows')) if partition is not None else None)
        return summary
    return dict(result,kind='reviewed_material_reference')


def _intent_value(value):
    if not isinstance(value,dict):
        return _atoms(value)
    # Typed normalized intent definitions contain method parameters, not rows.
    allowed=('kind','symbols','population','lookback_sessions','baseline_stat','exclude_current','comparison',
             'threshold','price_basis','anchor','horizon_sessions','benchmark','field','unit','value','mode','time','description')
    unknown=set(value)-set(allowed)
    if unknown:
        raise ValueError('unsupported normalized intent definition')
    return _fields(value,allowed)


def _safe_errors(value):
    if value is None:return None
    result=_fields(value,('code','message','reason','rule','fields','missing_fields','allowed_fields','type','path','requirement'))
    if 'issues' in value:
        result['issues']=[_fields(item,('code','message','reason','rule','field','fields','path','type','requirement')) for item in value['issues']]
    return result


def project_summary(packet):
    """New summary wires expose decisions/opinions, never local proof envelopes."""
    if packet.get('owner_summary_wire_protocol')!=SUMMARY_VERSION or packet.get('stage_origin',{}).get('stage')!='summary':
        raise ValueError('explicit current owner summary wire protocol required')
    business=packet['current_business_request']
    if business.get('stage')!='summary':raise ValueError('summary business stage required')
    result=_fields(packet,('project','version','owner_work_id','binding','question','minimum_delivery',
        'peer_request_protocol','progress_protocol','summary_binding_protocol','assignment_scope_protocol',
        'task_material_protocol','assignment_action_protocol','owner_summary_wire_protocol','allow_note_changes'))
    result.update(instruction=packet['instruction']+'\nmaterial_directory 是本步当前可引用材料目录；键仍是 Schema 中可选的原材料引用。'
        '目录条目只提供获准的必要事实或意见，来源哈希不是研究观测。仅有引用而无内容的条目不能据此推断材料内容；'
        '需要更多依据时向职责角色索取获准的必要意见，不要求原始行或完整旧回件。平台在本地保留并核对完整来源链。',schema=deepcopy(packet['schema']),
        stage_origin=dict(stage='summary'),
        source_owner_packet_binding=packet['binding'],outbound_projection_version=SUMMARY_VERSION)
    materials=packet.get('materials',{})
    result['material_directory']={ref:_material(ref,value) for ref,value in materials.items()}
    view=_fields(business,('stage','binding','question','minimum_delivery','stage_minimum_delivery','user_request_protocol'))
    if business.get('question_minimum_delivery'):
        view['question_minimum_delivery']=_fields(business['question_minimum_delivery'],('binding','text'))
    evidence=business['evidence']
    ev=_fields(evidence,('authorized_to_execute',))
    ev['items']=[_summary_item(item) for item in evidence.get('items',[])]
    if evidence.get('review_scope'):
        ev['review_scope']=_fields(evidence['review_scope'],('protocol','round_id','publication_binding','task_ids'))
        ev['history_items']=[]
        for item in evidence['history_items']:
            reference=_summary_item(item)
            review=item.get('review')
            reference['prior_review']=None
            if review is not None:
                choice=_fields(review['choice'],('task_id','role','work_id','outcome','reason','basis','plan_readiness'))
                if 'delivery' in review['choice']:
                    delivery=review['choice']['delivery']
                    choice['delivery']=(_fields(delivery,('scope','status','work_id')) if delivery is not None else None)
                reference['prior_review']=dict(_fields(review,('owner_work_id','step_binding','result_binding')),choice=choice)
            ev['history_items'].append(reference)
    ev['peer_assistance']=[dict(_summary_item(item),messages=[_summary_message(m) for m in item.get('messages',[])])
        for item in evidence.get('peer_assistance',[])]
    ev['initial_lead_opinion']=_fields(evidence.get('first_reply',{}),('initial_answer','minimum_delivery'))
    if evidence.get('primary_publication'):
        ev['primary_publication']=_fields(evidence['primary_publication'],('binding',))
    if evidence.get('platform_capability_reassessments'):
        ev['platform_capability_reassessments']=[dict(_fields(item,('binding','authorized_to_execute')),
            capabilities=_capabilities(item['capabilities'])) for item in evidence['platform_capability_reassessments']]
    families=('user_clarifications','context_reassessments','method_capability_reassessments','user_delivery_intents',
        'technical_repairs','internal_reviews','owner_assignments','contract_continuations','supplement_reviews',
        'pending_supplement_reviews','peer_update_reviews','pending_peer_updates','action_repairs','stalled_reviews',
        'coordination_decisions','coordination_superseded','owner_helper_terminals')
    for key in families:
        if evidence.get(key):ev[key]=[_summary_fact(key,item) for item in evidence[key]]
    supported={'items','history_items','review_scope','peer_assistance','first_reply','primary_publication','platform_capability_reassessments',
        'authorized_to_execute','binding','version','project','question','materials','material_version',
        'round_head','notebook_head','lead_owner_receipt','lead_input_scope'}
    for key,value in evidence.items():
        if key not in supported and key not in families and value:
            raise ValueError('unsupported nonempty summary evidence container: '+key)
    view['evidence']=ev
    result['current_business_request']=view
    if packet.get('platform_capabilities'):result['platform_capabilities']=_capabilities(packet['platform_capabilities'])
    if packet.get('contract_update'):
        result['contract_update']=_fields(packet['contract_update'],('protocol','schema_hash','previous_schema_hash','previous_step_binding'))
    if packet.get('assignment_context'):
        result['assignment_context']=dict(visible_tasks={key:_fields(item,('role','kind','state','work_id','refs'))
            for key,item in packet['assignment_context'].get('visible_tasks',{}).items()})
    result['peer_messages']=[_summary_message(m) for m in packet.get('peer_messages',[])]
    result['prior_progress']=[_progress(item) for item in packet.get('prior_progress',[])]
    result['prior_requests']=[dict(_fields(item,('step_binding',)),ask_role=_request(item['ask_role'])) for item in packet.get('prior_requests',[])]
    for key in ('repair_context','terminal_context'):
        context=packet.get(key)
        if context:
            compact=_fields(context,('step_binding','result_binding','status','kind','reason'))
            if 'safe_errors' in context:compact['safe_errors']=_safe_errors(context['safe_errors'])
            if context.get('hold_opinion'):compact['hold_opinion']=_fields(context['hold_opinion'],('reason','reopen_when'))
            result[key]=compact
    if packet.get('work_resume_context'):
        context=packet['work_resume_context']
        result['work_resume_context']=dict(works=[_summary_review(fact) for fact in context.get('works',[])],
            purpose=_fields(context.get('purpose',{}),('requirement','impact')))
        # This declaration was not deployed before the scope correction. Keep
        # older paid summary projections byte-for-byte unchanged.
        if packet.get('platform_capabilities',{}).get('protocol')=='research_role_capabilities_v2':
            source=context.get('purpose',{})
            purpose=result['work_resume_context']['purpose']
            purpose.update(_fields(source,('review_question',)))
            changes=[]
            for item in source.get('decision_uses',[]):
                if item.get('kind') not in ('owner_contract_capability','role_tool_capability'):
                    continue
                if item.get('authorized_to_execute') or item.get('decision',{}).get('authorized_to_execute'):
                    raise ValueError('capability change is not an execution authorization')
                change=_fields(item,('kind','authorized_to_execute'))
                change['reference']=_fields(item.get('reference',{}),('protocol','previous_wire_protocol',
                    'previous_schema_hash','schema_hash','previous_manifest_hash','manifest_hash'))
                if item.get('decision'):
                    change['decision']=_fields(item['decision'],('capability','authorized_to_execute'))
                if item.get('declaration'):
                    change['declaration']=_capabilities(item['declaration'])
                changes.append(change)
            if changes:purpose['decision_uses']=changes
    if packet.get('stall_context'):
        context=packet['stall_context']
        result['stall_context']=dict(_fields(context,('case_id',)),
            wait_requests=[_fields(item,('request_id','role','question')) for item in context.get('wait_requests',[])],
            known_steps=[_fields(item,('step_binding','status','output_kind')) for item in context.get('known_steps',[])])
        if context.get('previous_disposition'):
            result['stall_context']['prior_disposition_opinion']=_decision(context['previous_disposition']['value'])
    if packet.get('prior_reviews'):
        result['prior_reviews']=[dict(_fields(item,('binding',)),review=_review_decision(item['review'])) for item in packet['prior_reviews']]
    if packet.get('design_reference_scope'):
        result['design_reference_scope']=_fields(packet['design_reference_scope'],('protocol','refs'))
    if business.get('previous_design'):
        from .specialist_pilot import ResearchDesign
        view['previous_design']=_typed_text(ResearchDesign.model_validate(business['previous_design']).model_dump())
    if business.get('previous_stage_summary'):
        view['previous_stage_opinion']=_decision(business['previous_stage_summary'])
    return result


def _progress(value):
    result=_fields(value,('unresolved','evidence_refs','next_action'))
    if 'summary' in value:result['progress_opinion']=_atoms(value['summary'])
    if value.get('wait_for'):result['wait_for']=_fields(value['wait_for'],('kind','request_id','task_id','reason','at','condition','purpose',
        'catalogue_ref','operation','version'))
    return result


def _request(value):
    result=_fields(value,('question','decision_use'))
    if 'role' in value:result['assignee']=_atoms(value['role'])
    if 'refs' in value:result['evidence_refs']=_atoms(value['refs'])
    if value.get('continuation'):result['continuation']=_progress(value['continuation'])
    return result


def _summary_review(fact):
    work=fact['work']
    if work['work_id']!=fact['work_id'] or work['role']!=fact['role'] or not fact['completion_binding']:
        raise ValueError('summary resumed work identity mismatch')
    return dict(_fields(fact,('task_id','role','work_id','completion_binding')),source_work_hash=seal(work),
        evidence_refs=_atoms(work['refs']),opinion=_summary_opinion(fact['role'],work['proposal']))


def _review_decision(value):
    result=dict(review_rationale=_atoms(value['reason'])) if 'reason' in value else {}
    result['work_assessments']=[]
    for item in value.get('items',[]):
        choice=_fields(item,('task_id','role','work_id','outcome','reason','basis','plan_readiness'))
        if item.get('delivery'):choice['delivery']=_fields(item['delivery'],('scope','status','work_id'))
        result['work_assessments'].append(choice)
    return result


def _decision(value):
    result=_fields(value,('action','next_step','reason','unresolved','requirement','impact','decision_use',
        'gaps','attempted_steps','reopen_when'))
    if value.get('known'):result['known_evidence']=[_fields(item,('text','refs')) for item in value['known']]
    if value.get('user_need'):result['pending_user_need']=_fields(value['user_need'],('kind','question','decision_use'))
    if value.get('items'):result['reviewed_items']=_review_decision(value)['work_assessments']
    if value.get('user_request'):
        result['user_need']=_fields(value['user_request'],('kind','question','reason','refs','impact','scope'))
    if value.get('design_revision'):
        from .specialist_pilot import ResearchDesign
        result['revised_design']=_typed_text(ResearchDesign.model_validate(value['design_revision']['design']).model_dump())
    return result


def _summary_fact(kind,item):
    """Known recovery facts expose their safe business meaning, not saved receipts."""
    common=_fields(item,('binding','task_id','work_id','source_task_id','source_work_id','new_work_id','request_id','state','status'))
    fields={
        'user_clarifications':('kind','question','answer','request_kind','request_scope','answer_source','authorized_to_execute'),
        'context_reassessments':('reason','clarification_bindings'),
        'user_delivery_intents':('minimum_delivery','question','stage_minimum_delivery','source_kind'),
        'technical_repairs':('repair_code','repair_version'),
        'internal_reviews':('data_task_id','data_work_id','limit_index','checked_operations','result_status','reason','unresolved'),
        'owner_assignments':('task_ids',),
        'contract_continuations':('ref',),
        'supplement_reviews':('prior_work','task_id','new_work_id'),
        'pending_supplement_reviews':('source_binding',),
        'method_capability_reassessments':('method_task_id','method_work_id','previous_catalogue_ref','protocol'),
        'peer_update_reviews':('task_id','old_work_id','new_work_id','outcome','reason'),
        'pending_peer_updates':('task_id','old_work_id','new_work_id','role','reason'),
        'action_repairs':('action','status','reason'),
        'stalled_reviews':('task_kind','effective_origin','reason'),
        'coordination_decisions':('case_id','reason','action'),
        'coordination_superseded':('case_id','reason'),
        'owner_helper_terminals':('request_id','role','state','reason'),
    }
    common.update(_fields(item,fields[kind]))
    if kind=='method_capability_reassessments' and item.get('release'):
        common['release']=_fields(item['release'],('operation','operator_version','executor_version','description','purpose','supported'))
    if item.get('decision'):common['decision_opinion']=_decision(item['decision'])
    if kind=='owner_assignments' and item.get('receipt',{}).get('value'):
        assignment=item['receipt']['value']
        common['assignment_opinion']=dict(_fields(assignment,('reason',)),tasks=[_fields(task,('task_ref','role','goal',
            'completion_criteria','depends_on','refs','priority')) for task in assignment.get('tasks',[])])
    return common
