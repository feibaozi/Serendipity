"""First-round adapter for an explicitly confirmed follow-up, without an understanding Turn."""
from . import lead_evidence, lead_round
from .planning import seal
from .question_scope import ROLES


def first_round(receipt, record, evidence, *, context_hash, record_hash, reading_unit, selections):
    """Selections are trusted human-reviewed excerpts, not inferred question splits."""
    state = receipt['confirmation']
    q = state['review']
    unsigned = {k: v for k, v in q.items() if k not in ('context_hash', 'confirmed_by')}
    if (not state['valid'] or not q['confirmed_by'] or seal(unsigned) != context_hash
            or any(item['context_hash'] != context_hash for item in (receipt, q, record))
            or record['record_hash'] != record_hash or record['request_hash'] != receipt['request_hash']
            or any(q[k] != record[k] for k in ('project_id', 'approval_id', 'handoff_hash'))
            or state['handoff_hash'] != q['handoff_hash']
            or any(receipt['provenance'][k] != evidence['evidence_provenance'][k] for k in
                   ('project_id','plan_hash','attempt_id','fingerprint','source_hash','snapshot_sha256',
                    'execution_code_ref','artifacts'))):
        raise ValueError('confirmed question or evidence changed')
    if not reading_unit.strip() or not selections:
        raise ValueError('reviewed unit and scope required')
    catalog = lead_evidence.sources(record, evidence)
    source = dict(kind='confirmed_followup', context_hash=context_hash, request_hash=receipt['request_hash'])
    branches = {}
    for key, selection in selections.items():
        quote = selection['delivery_quote']
        if not key.strip() or not quote.strip() or quote not in q['question']:
            raise ValueError('delivery outside confirmed follow-up')
        scope = {role: [dict(value=None, origin='unresolved')] for role in ROLES}
        scope['observation_unit'] = [dict(value=reading_unit, origin='user_confirmed_review')]
        scope['minimum_delivery'] = [dict(value=quote, origin='user_explicit', source=source)]
        draft = dict(original_text=q['question'], source=source, scope=scope, clarification=None,
                     definitions={}, narrative=None)
        worksheet = dict(draft=draft)
        row = dict(finding=selection['finding'], open_question=selection['open_question'],
                   citations={ref:catalog['refs'][ref]['binding'] for ref in selection['refs']})
        branches[key] = dict(worksheet=worksheet, version=catalog['version'], row=row,
                             binding=lead_round.branch_binding(key, worksheet, catalog['version'], row))
    return dict(drafts={k:v['worksheet']['draft'] for k,v in branches.items()},
                decision=lead_round.decide(record, evidence, branches))
