"""One-round read-only coordination. Never a scheduler or authorization."""
from ..planning import seal


def coordinate(snapshot):
    latest = {entry['action_key']: entry for entry in snapshot['history']}
    budget = snapshot['budget']
    items = []
    for target in snapshot['targets']:
        entry = latest.get(target['action_key'])
        item = dict(action_key=target['action_key'], question=target['action']['target_question'],
                    kind=target['action']['kind'], processing_status=entry['status'] if entry else 'unreviewed',
                    question_resolution=entry['question_resolution'] if entry else 'unresolved',
                    remaining_question=entry['remaining_question'] if entry else '',
                    blockers=[], recommendation='blocked', authorized_to_execute=False)
        blockers = item['blockers']
        if not target['current']:
            blockers.append('source_or_context_changed')
        elif entry and entry['status'] in ('completed', 'not_adopted'):
            item['recommendation'] = 'already_handled'
        elif entry and entry['status'] == 'deferred':
            item['recommendation'] = 'deferred'
        elif item['kind'] == 'review_evidence':
            if target['action']['evidence_view'] == snapshot['existing_view']:
                item['recommendation'] = 'read_existing_evidence'
            else:
                blockers.append('evidence_view_unavailable')
        elif item['kind'] == 'clarify':
            item['recommendation'] = 'wait_for_user'
        elif item['kind'] == 'new_experiment':
            admission = snapshot['method_admissions'].get(target['action']['method_id'])
            if admission is None:
                blockers.append('method_not_supported')
            elif not admission['ready']:
                blockers.extend(['method_not_ready'] + admission['blockers'])
            if budget['state'] != 'active':
                blockers.append('chain_' + budget['state'])
            if budget['unknown']:
                blockers.append('unknown_consumption')
            if budget['remaining'].get('compute_attempts', 0) <= 0:
                blockers.append('no_compute_capacity')
            item['recommendation'] = 'blocked' if blockers else 'wait_for_new_plan'
            item['required_confirmations'] = ['source_and_parameters', 'new_plan', 'human_approval',
                                              'explicit_round', 'explicit_start']
        items.append(item)
    order = [('read_existing_evidence', 'read_existing_evidence'), ('wait_for_user', 'wait_for_user'),
             ('wait_for_new_plan', 'wait_for_new_plan'), ('blocked', 'blocked'), ('deferred', 'wait_for_user')]
    selected = next(((i, decision) for recommendation, decision in order
                     for i, item in enumerate(items) if item['recommendation'] == recommendation), None)
    decision = selected[1] if selected else 'stop_no_pending_actions'
    result = dict(schema_version='research_round_preview_v1', input_hash=seal(snapshot),
                  handoff_hash=snapshot['handoff_hash'], context_hash=snapshot['context_hash'],
                  decision=decision, selected_index=selected[0] if selected else None, actions=items,
                  unresolved_questions=[dict(action_key=e['action_key'],question_resolution=e['question_resolution'],
                                             remaining_question=e['remaining_question'])
                                        for e in latest.values() if e['question_resolution']!='answered_within_scope'
                                        or e['remaining_question'].strip()],
                  round_stop_preview=selected is None, research_problem_solved=False,
                  budget=budget, authorized_to_execute=False, automatic_next_round=False,
                  chain_state_changed=False, external_allowed=False)
    return dict(result, decision_hash=seal(result))


def read_preview(root, project, approval):
    from . import read_handoff
    from .action_history import panel
    from .proposal_context import status
    from ..chain_budget import project_status
    from ..dialogue import read_dialogue
    from ..data_catalogue import read_capability
    handoff = read_handoff(root, project, approval)
    actions = panel(root, project, approval)
    context = status(root, project, approval)
    chain_state = project_status(root, project)
    chain = chain_state['chain']
    if chain is None:
        budget = dict(state='membership_required' if chain_state.get('membership_required') else 'unbound',
                      unknown=False, remaining={}, limits=None, usage=None, chain_id=None)
    else:
        budget = dict(state=chain['effective_state'], unknown=chain['usage']['unknown'],
                      remaining={k:max(0,v-chain['usage'][k]) for k,v in chain['limits'].items()},
                      limits=chain['limits'],usage=chain['usage'],chain_id=chain['chain_id'],
                      state_hash=chain['state_hash'],expires_at=chain['expires_at'])
        if chain_state['scope_hash'] != _member_scope(root, project):
            budget['state'] = 'scope_changed'
    session = read_dialogue(root, project)
    capability = read_capability(root, session['dataset_id'])
    admissions = {m['method_id']: dict(m, blockers=list(m['blockers']))
                  for m in capability['method_admissions']}
    if capability.get('facts_state') != 'current':
        for admission in admissions.values():
            admission['ready'] = False
            admission['blockers'].append('capability_not_current')
    snapshot = dict(handoff_hash=handoff['handoff_hash'],
                    context_hash=context['review']['context_hash'] if context['review'] else None,
                    existing_view=handoff['evidence']['existing_view'],
                    targets=actions['targets'],history=actions['entries'],budget=budget,
                    capability_hash=seal(capability),
                    method_admissions=admissions)
    return coordinate(snapshot)


def _member_scope(root, project):
    from ..dialogue import connection
    with connection(root) as conn:
        row=conn.execute('SELECT binding FROM chain_members WHERE project_id=?',(project,)).fetchone()
    return row['binding'] if row else None
