"""One read-only lead decision over explicitly scoped branches; no scheduling."""
from . import lead_evidence, scope_route
from .planning import seal


def branch_binding(key, worksheet, version, row):
    return seal([key, worksheet['draft'], version, row])


def decide(record, evidence, branches, *, previous=None):
    """Trusted caller pairs each branch-specific worksheet with one reviewed claim."""
    subject = [record['project_id'], record['approval_id'], record['action_key']]
    if previous is not None and previous['subject'] != subject:
        raise ValueError('previous round belongs to another action')
    if previous and previous['branches'].keys() - branches.keys():
        raise ValueError('previous branch omitted')
    catalog = lead_evidence.sources(record, evidence)
    result = dict(provenance=evidence['evidence_provenance'], result=evidence['existing_result'])
    items = {}
    for key, branch in branches.items():
        draft = branch['worksheet']['draft']
        row = branch['row']
        if branch['binding'] != branch_binding(key, branch['worksheet'], branch['version'], row):
            raise ValueError('review belongs to another scope')
        checked = lead_evidence.review(record, evidence, version=branch['version'], rows=[row])
        claim = checked['items'][0]
        # Compare meaning and cited values, not changing packet IDs or turn offsets.
        scope = {role: [(v['origin'], v['value']) for v in values]
                 for role, values in draft['scope'].items()}
        definitions = {k:(v.get('origin'), v.get('value')) for k,v in draft['definitions'].items()}
        question = draft['clarification']
        narrative = {k:v for k,v in (draft.get('narrative') or {}).items() if k != 'evidence'}
        fingerprint = seal([draft['original_text'], scope, definitions, narrative, question, claim,
                            [(ref, catalog['refs'][ref]['value']) for ref in claim['refs']],
                            result['provenance']['attempt_id']])
        old = (previous or {}).get('branches', {}).get(key)
        changed = old is None or old['judgment_hash'] != fingerprint
        ask_key = seal(question) if question else None
        offered = list(old['offered_questions']) if old else []
        action = None
        if changed:
            coverage = dict(status={'supported':'full','partial':'partial','unresolved':'none'}[claim['coverage']],
                            covered=claim['finding'], remaining=claim['open_question'], refs=claim['refs'])
            route = scope_route.preview(key, draft, dict(binding=scope_route.route_binding(key,draft,result),
                                       coverage=coverage), result=result)
            if route['action'] != 'ask_user' or ask_key not in offered:
                action = route
                if route['action'] == 'ask_user':
                    offered.append(ask_key)
        items[key] = dict(judgment_hash=fingerprint, reviewed_again=changed, claim=claim,
                          offered_questions=offered, suggestion=action)
    return dict(subject=subject, evidence_version=catalog['version'], branches=items,
                remaining_question=record['remaining_question'], question_resolution=record['question_resolution'],
                can_stop_this_round=not any(item['suggestion'] for item in items.values()),
                authorized_to_execute=False)
