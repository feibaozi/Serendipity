"""Frozen v1 ledger-wire decoder. Used only to verify original paid messages.

New sends use the current transport encoder. This module preserves the exact
historical body and opinion shape for producer/hash verification.
"""
from copy import deepcopy
from .planning import canonical, seal
VERSION = 'owner_role_review_opinions_v1'
OPINION_FIELDS = {
 'custodian': ('disposition','unresolved_checks'),
 'observer': ('category','impact','disposition','recognition'),
 'clarification': ('reason','ambiguity'), 'challenge': ('verdict','basis','reason'),
 'display': ('unit','denominator','caveat'),
 'method': ('disposition','reason','decision_use','method_blocked')}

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

def outbound_clarification_business(business):
    """Keep current opinions and the prior design, without retransmitting old role replies."""
    evidence = business['evidence']
    base_items = [{key: item[key] for key in ('role', 'task_id', 'work_id', 'state')} for item in evidence['items']]
    fresh = [dict(role=item['role'], task_id=item['task_id'], work_id=item['work_id'], reply=item['reply'])
             for item in evidence['peer_assistance'] if item['state'] == 'returned'
             and item['parent_origin']['kind'] == 'owner_stage'
             and item['parent_origin']['stage_origin']['request_binding'] == business['episode_binding']]
    essentials = {key: deepcopy(business[key]) for key in
                  ('stage', 'project', 'review_version', 'episode_binding', 'issued_binding', 'previous_summary_receipt',
                   'question', 'minimum_delivery', 'materials', 'source_versions', 'schema', 'instruction', 'binding',
                   'previous_design')}
    for key in ('question_minimum_delivery', 'stage_minimum_delivery'):
        if key in business:
            essentials[key] = deepcopy(business[key])
    current = _confirmed_summary_facts(evidence)
    if 'internal_reviews' in evidence:
        current['internal_reviews'] = deepcopy(evidence['internal_reviews'])
    if 'internal_reviews' in current:
        current['internal_reviews'] = [item for item in current['internal_reviews']
                                       if item['summary_receipt'] == business['previous_summary_receipt']]
    return dict(essentials, evidence=dict(items=base_items, peer_assistance=fresh, **current))

def outbound_supplement_business(business):
    """Send current work and necessary prior opinions, never the old raw replies."""
    evidence = business['evidence']
    fresh = {item['new_work_id'] for item in evidence['supplement_reviews'] if item['new_work_id'] is not None}
    items = []
    for item in evidence['items']:
        projected = {key: deepcopy(item[key]) for key in ('task_id', 'role', 'state', 'work_id')}
        projected['proposal'] = item.get('proposal')
        if item['work_id'] in fresh:
            projected['reply'] = deepcopy(item['reply'])
        items.append(projected)
    essentials = {key: deepcopy(value) for key, value in business.items() if key != 'evidence'}
    return dict(essentials, evidence=dict(items=items, supplement_reviews=deepcopy(evidence['supplement_reviews']),
        **_confirmed_summary_facts(evidence)))

def _confirmed_summary_facts(evidence):
    """Keep already proved research intent across every reduced summary packet."""
    return {key: deepcopy(evidence[key]) for key in
            ('user_clarifications', 'context_reassessments', 'method_capability_reassessments',
             'user_delivery_intents','technical_repairs') if evidence.get(key)}

def outbound_assignment_business(business):
    """Current assigned work plus necessary earlier opinions; no archived raw replies."""
    evidence = business['evidence']
    fresh = {task for record in evidence['owner_assignments'] for task in record['task_ids']}
    items = []
    for item in evidence['items']:
        projected = {key: deepcopy(item[key]) for key in ('task_id','role','state','work_id')}
        projected['proposal'] = item.get('proposal')
        if item['task_id'] in fresh:
            projected['reply'] = deepcopy(item['reply'])
        items.append(projected)
    return dict({key:deepcopy(value) for key,value in business.items() if key != 'evidence'},
                evidence=dict(items=items,owner_assignments=deepcopy(evidence['owner_assignments']),
                    **_confirmed_summary_facts(evidence)))

def outbound_contract_business(business):
    """Reassess old stage opinions; only newly assigned work carries a current reply."""
    evidence = business['evidence']
    assignments = evidence.get('owner_assignments', [])
    fresh = {task for record in assignments for task in record['task_ids']}
    items = []
    for item in evidence['items']:
        projected = {key:deepcopy(item[key]) for key in ('task_id','role','state','work_id','goal','completion_criteria')}
        projected['proposal'] = deepcopy(item.get('proposal'))
        projected['error'] = item.get('error')
        if item['task_id'] in fresh:
            projected['reply'] = deepcopy(item['reply'])
        items.append(projected)
    facts = dict(items=items, contract_continuations=deepcopy(evidence['contract_continuations']),
        **_confirmed_summary_facts(evidence))
    if assignments:
        facts['owner_assignments'] = deepcopy(assignments)
    return dict({key:deepcopy(value) for key,value in business.items() if key != 'evidence'}, evidence=facts)

def messages_v1(projected):
    if 'native_payload' in projected:
        return projected['native_payload']
    evidence = projected.get('evidence', {})
    if evidence.get('outbound_protocol') == 'method_dependency_opinions_v1':
        from app.research_lab.role_opinion_projection import repair_messages
        return repair_messages(projected)
    business = projected.get('current_business_request', {})
    if (projected.get('stage_origin', {}).get('stage') == 'lead'
            and projected.get('task_material_protocol') is not None
            and projected.get('wire_action_schema_only')):
        # The owner action schema is authoritative. Keep the original
        # bootstrap instructions/schema local instead of sending two
        # contradictory task material contracts.
        projected = dict(projected, current_business_request={
            key:value for key,value in business.items() if key not in ('instruction','schema')})
        business = projected['current_business_request']
    if business.get('stage') == 'summary' and business.get('evidence', {}).get('contract_continuations'):
        reviewed_business = outbound_contract_business(business)
        if projected.get('wire_action_schema_only'):
            del reviewed_business['schema']
        projected = dict(projected, current_business_request=reviewed_business)
    elif business.get('stage') == 'summary' and business.get('evidence', {}).get('owner_assignments'):
        reviewed_business = outbound_assignment_business(business)
        if projected.get('wire_action_schema_only'):
            del reviewed_business['schema']
        projected = dict(projected, current_business_request=reviewed_business)
    elif business.get('stage') == 'summary' and business.get('evidence', {}).get('supplement_reviews'):
        reviewed_business = outbound_supplement_business(business)
        if projected.get('wire_action_schema_only'):
            del reviewed_business['schema']
        projected = dict(projected, current_business_request=reviewed_business)
    elif business.get('stage') == 'summary' and any(business.get('evidence', {}).get(key)
            for key in ('user_clarifications', 'internal_reviews')):

        reviewed_business = outbound_clarification_business(business)
        if projected.get('wire_action_schema_only'):
            del reviewed_business['schema']
        projected = dict(projected, current_business_request=reviewed_business)
    if 'owner_work_id' in projected and 'messages' not in projected:
        projected = project(projected)
    return projected["messages"] if "messages" in projected else [
        dict(role="system", content=projected["instruction"] + "\nJSON Schema: " + canonical(projected["schema"])),
        dict(role="user", content=canonical({k: v for k, v in projected.items()
                                            if k not in ("instruction", "schema", "wire_action_schema_only")}))]
