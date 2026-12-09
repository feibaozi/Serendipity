"""Read-only projection of the existing round and single-step guards."""
from ..dialogue import connection
from .evidence_review import review as assess_evidence
from . import action_history, proposal_context, read_handoff, round_preview, step_handoff


def read_evidence_card(root, project, approval, packet):
    """Internal read-only view; packet is a trusted, previously reviewed projection."""
    card = read_card(root, project, approval)
    question = card['question_version']
    expected = dict(project=project, approval=approval, attempt=card['attempt_id'],
                    version=question['version_key'], input_hash=card['input_hash'])
    if question['state'] == 'stale' or packet.get('binding') != expected:
        assessment = dict(action='review_inputs', reason='source_or_version_changed',
                          question_resolved=False, authorized_to_execute=False)
    elif 'confirmed_answer' in packet['references'] and question['state'] != 'confirmed':
        assessment = dict(action='review_inputs', reason='answer_version_unconfirmed',
                          question_resolved=False, authorized_to_execute=False)
    else:
        assessment = assess_evidence(project, question['version_key'], packet['references'],
                                     packet['records'], packet.get('required_units', ()))
    selection = None
    if assessment['action'] == 'ask_user':
        for item in card['actions']:
            if (item['can_handoff'] and item['kind'] == 'clarify'
                    and item['recommendation'] == 'wait_for_user'
                    and item['target_hash'] == packet.get('target_hash')
                    and item['question'] == assessment['reason']['question']):
                selection = dict(target_hash=item['target_hash'], decision_hash=card['handoff_decision_hash'])
                break
    return dict(card, evidence_assessment=assessment, evidence_handoff_option=selection)


def read_card(root, project, approval):
    args = root, project, approval
    # The existing readers own separate read-only connections. Detect commits
    # across those reads on one observer connection, without taking a write lock.
    with connection(root) as observer:
        version = observer.execute('PRAGMA data_version').fetchone()[0]
        handoff = read_handoff(*args)
        context = proposal_context.status(*args)
        history = action_history.panel(*args)
        suggestion = round_preview.read_preview(*args)
        panel = step_handoff.panel(*args)
        if observer.execute('PRAGMA data_version').fetchone()[0] != version:
            raise ValueError('decision card inputs changed; read again')

    bound = panel['preview']
    review = context['review']
    if (bound['input_hash'] != suggestion['input_hash']
            or context['handoff_hash'] != handoff['handoff_hash']
            or suggestion['handoff_hash'] != handoff['handoff_hash']
            or suggestion['context_hash'] != (review['context_hash'] if review else None)):
        raise ValueError('decision card inputs changed; read again')
    state = 'original' if not review else 'confirmed' if context['valid'] else 'stale'
    question_version = dict(
        state=state, version_key=review['context_hash'] if review else 'original:' + handoff['handoff_hash'],
        original_question=handoff['original_question'],
        question=review['question'] if review else handoff['original_question'],
        supports_followup=context['supported'])

    options = {t['target_hash'] for t in panel['options']}
    checks = {c['target_hash']: c['assessment'] for c in bound['scope_checks']}
    selected = {h['record']['target_hash'] for h in panel['handoffs'] if h['current']}
    # Currentness is part of target_hash and may change. The receipt and
    # action index still identify the historical evidence after that change.
    entries = {(e['receipt_hash'], e['action_index']): e for e in history['entries']}
    actions = []
    for target, item in zip(history['targets'], suggestion['actions'], strict=True):
        if target['action_key'] != item['action_key']:
            raise ValueError('decision card targets changed; read again')
        target_hash = target['target_hash']
        action = target['action']
        entry = entries.get((target['receipt_hash'], target['action_index']))
        blockers = [*item['blockers'], *checks.get(target_hash, {}).get('blockers', [])]
        if state == 'stale':
            blockers.append('question_context_stale')
        if selected and target_hash not in selected:
            blockers.append('different_target_already_selected')
        refs = entry['evidence_refs'] if entry else (
            target['evidence_refs'] if target['current'] and action['kind'] == 'review_evidence'
            and item['recommendation'] == 'read_existing_evidence' else [])
        actions.append(dict(
            action_key=item['action_key'], target_hash=target_hash, question=item['question'],
            kind=item['kind'], reason=action['reason'], decision_use=action['decision_use'],
            review_note=entry['note'] if entry else None,
            evidence_refs=refs, processing_status=entry['status'] if entry else 'unreviewed',
            question_resolution=entry['question_resolution'] if entry else 'unresolved',
            blockers=blockers, recommendation=item['recommendation'],
            can_handoff=target['current'] and not blockers and target_hash in options))

    return dict(project_id=project, approval_id=approval, attempt_id=handoff['provenance']['attempt_id'],
                input_hash=suggestion['input_hash'], suggestion_hash=suggestion['decision_hash'],
                handoff_decision_hash=bound['decision_hash'], scope_record_hash=bound['scope_record_hash'],
                question_version=question_version, actions=actions, decision=suggestion['decision'],
                round_stop_preview=suggestion['round_stop_preview'],
                research_problem_solved=suggestion['research_problem_solved'],
                unresolved_questions=suggestion['unresolved_questions'], budget=suggestion['budget'],
                authorized_to_execute=False, external_allowed=False, automatic_next_round=False)
