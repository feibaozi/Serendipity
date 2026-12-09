"""Prepare a lead's read-only worksheet from one trusted saved understanding response."""
from .planning import seal
from .question_scope import Ambiguity, draft, scope_binding
from .understanding_v2_channel import PROTOCOL


class LeadChoice(Ambiguity):
    alternative: str


def prepare(packet, result, attempt, *, edits=None):
    c = packet['context']
    receipt, compiled = result['receipt'], result['compiled']
    if (attempt['packet_hash'] != PROTOCOL.packet_hash(packet)
            or attempt['request_key'] != receipt['request_key']):
        raise ValueError('receipt does not belong to packet')
    if (receipt['status'] != 'returned' or result['compile_error'] or not compiled
            or packet['original_text'] != c['turns'][0]['text']):
        raise ValueError('a successful understanding and its original packet are required')
    u = receipt['understanding']
    binding = scope_binding(c, u)
    revision = seal([binding, receipt['request_key'], compiled['plan_hash']])
    if edits is not None and edits.get('revision') != revision:
        raise ValueError('review no longer belongs to current response')
    edits = edits or {}
    choices = [LeadChoice.model_validate(row) for row in edits.get('ambiguities', [])]
    if any(not all(s.strip() for s in (x.alternative, x.difference, x.question)) for x in choices):
        raise ValueError('an alternative reading and its consequence are required')
    scope = draft(c, dict(binding=binding, details=edits.get('details', {}),
                          ambiguities=[x.model_dump(exclude={'alternative'}) for x in choices]), u)
    # Evidence of purpose is a source to inspect, not confirmation of a deliverable.
    sources = [(k, v['evidence']) for k, v in scope['definitions'].items()]
    sources.extend(scope['narrative']['evidence'].items())
    quotes = [dict(source=k, **e) for k, values in sources for e in values]
    current = {(i['target'], i['question']) for i in compiled['questions']}
    data_checks = [i for i in compiled['issues'] if i['disposition']=='program_data_check']
    checks = {(i['target'],i['question']) for i in data_checks}
    candidates = [dict(target=k, question=q) for k,q in sorted(current - checks)
                  if not k.startswith('data.')]
    return dict(revision=revision, draft=scope, source_quotes=quotes, lead_candidates=candidates,
                program_checks=data_checks, reviewed_alternatives=[x.model_dump() for x in choices],
                unresolved_roles=[role for role, rows in scope['scope'].items()
                                  if all(r['origin']=='unresolved' for r in rows)])
