"""Read-only next-plan handoff, never an execution plan or inherited approval."""
from ..admission import ASSOCIATION, DESCRIPTION
from ..planning import seal
from . import assess, read_handoff
from .proposals import Reply, read_receipts


def _compile(handoff, receipt, action_index, *, reviewed_by, seen_candidates=()):
    if not isinstance(reviewed_by, str) or not reviewed_by.strip():
        raise ValueError('explicit semantic review required')
    request = receipt['request']
    if (receipt['status'] != 'validated' or request['handoff_hash'] != handoff['handoff_hash']
            or request['attempt_id'] != handoff['provenance']['attempt_id']):
        raise ValueError('receipt failed or source changed')
    if receipt['origin'] not in ('fixed_fixture', 'live_channel'):
        raise ValueError('unknown receipt origin')
    parsed = Reply.model_validate_json(receipt['raw_response'])
    if not parsed.proposals:
        if action_index is not None:
            raise ValueError('stop has no selected action')
        return dict(status='stop_no_proposals', candidate=None, authorized_to_execute=False)
    if type(action_index) is not int or not 0 <= action_index < len(parsed.proposals):
        raise ValueError('select exactly one existing proposal')
    action = parsed.proposals[action_index]
    checked = assess(handoff, [action])['actions'][0]
    if 'evidence_view_unavailable' in checked['blockers']:
        raise ValueError('evidence view unavailable')
    if action.kind != 'new_experiment':
        return dict(status='clarification_required' if action.kind == 'clarify' else 'review_existing_evidence',
                    candidate=None, authorized_to_execute=False)
    if action.method_id not in (ASSOCIATION, DESCRIPTION):
        return dict(status='stop_unsupported_method', candidate=None, authorized_to_execute=False)
    provenance = handoff['provenance']
    # Dedupe the business intent independent of who reviews it or which channel
    # repeats it; a new reviewer is not new evidence.
    identity = seal(dict(handoff_hash=handoff['handoff_hash'], action=action.model_dump()))
    if identity in seen_candidates:
        return dict(status='stop_duplicate_candidate', candidate=None, authorized_to_execute=False)
    required = ['research_scope', 'registered_dataset_version', 'source_semantics_and_capability',
                'new_understanding_and_parameters', 'method_specific_admission',
                'current_execution_code_and_budget', 'new_plan_preview',
                'new_human_approval', 'explicit_start']
    candidate = dict(schema_version='research_next_plan_candidate_v1',
        candidate_key=identity, question=action.target_question,
        reason=action.reason, decision_use=action.decision_use, method_candidate=action.method_id,
        parent=dict(project_id=request['project_id'], run_locator=request['approval_id'],
            attempt_id=request['attempt_id'], handoff_hash=handoff['handoff_hash'],
            receipt_hash=seal(receipt), request_hash=request['request_hash'],
            source_hash=provenance['source_hash'], snapshot_sha256=provenance['snapshot_sha256']),
        semantic_review=dict(accepted_by=reviewed_by, scope='proposal_intent_only_not_plan_approval'),
        source_kind=receipt['origin'], required_confirmations=required,
        method_questions=['volume_window_and_baseline'] + (
            ['event_threshold', 'return_horizon_and_basis', 'observation_time'] if action.method_id == ASSOCIATION
            else ['descriptive_statistics']),
        budget=dict(model_calls_allowed=0, compute_attempts_allowed=0, spending_micros_allowed=0,
                    automatic_next_rounds_allowed=0),
        approval_id=None, execution_spec=None, external_allowed=False,
        authorized_to_execute=False, blockers=checked['blockers'])
    return dict(status='awaiting_new_understanding_and_authorization',
                candidate=dict(candidate, candidate_hash=seal(candidate)), authorized_to_execute=False)


def preview_candidate(root, project, approval_id, request_hash, action_index, *,
                      expected_handoff_hash, reviewed_by, seen_candidates=()):
    """Trusted local caller supplies explicit human semantic acceptance; GET is not acceptance."""
    handoff = read_handoff(root, project, approval_id)
    if handoff['handoff_hash'] != expected_handoff_hash:
        raise ValueError('handoff changed')
    receipts = [r for r in read_receipts(root, project, approval_id)
                if r['request']['request_hash'] == request_hash and r['origin'] == 'live_channel']
    if len(receipts) != 1:
        raise ValueError('one real receipt required')
    receipt = receipts[0]
    if receipt['request']['project_id'] != project or receipt['request']['approval_id'] != approval_id:
        raise ValueError('receipt owner mismatch')
    from .action_history import completed_keys, action_key
    parsed = Reply.model_validate_json(receipt['raw_response'])
    if type(action_index) is int and 0 <= action_index < len(parsed.proposals):
        if action_key(receipt['request'], parsed.proposals[action_index].model_dump()) in completed_keys(root,project,approval_id):
            raise ValueError('action already handled')
    return _compile(handoff, receipt, action_index, reviewed_by=reviewed_by,
                    seen_candidates=seen_candidates)
