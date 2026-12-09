"""Choose one audited projection; neither scope nor advice establishes a finding."""
from . import team_workspace_lead as lead


def packet(db, project, work_id):
    """Trusted caller selects the branch before asking the lead for a choice."""
    return lead.packet(db, project, [work_id])


def apply(db, review, choice):
    """Apply a choice against the caller-held preview, never a lead-supplied edit."""
    required = {'binding', 'work_id', 'outcome', 'reason'}
    if not isinstance(choice, dict) or not required <= set(choice) <= required | {'delivery_decision'}:
        raise ValueError('invalid choice fields')
    if len(review['changes']) != 1 or choice['binding'] != review['binding']:
        raise ValueError('choice requires its original single-work preview')
    row = review['changes'][0]
    if choice['work_id'] != row['work_id']:
        raise ValueError('choice belongs to a different work record')
    outcome, reason = choice['outcome'], choice['reason']
    if outcome not in ('adopt', 'maintain', 'reject', 'defer') or not isinstance(reason, str) or not reason.strip():
        raise ValueError('invalid lead choice')
    decision = dict(outcome=outcome, reason=reason)
    if 'delivery_decision' in choice:
        decision['delivery_decision'] = choice['delivery_decision']
    if outcome == 'adopt':
        category = row['category']
        if category == 'manual' and row['fixed_fixture']:
            text, kind = row['proposal'], 'open'
        elif category == 'observation' and row['role'] == 'data' and row['evidence_refs']:
            text, kind = row['independent_text'], 'finding'
        elif category == 'advice':
            text, kind = row['independent_text'], 'open'
        else:
            raise ValueError('no independently adoptable projection; use explicit manual review')
        if not isinstance(text, str) or not text.strip():
            raise ValueError('missing independently adoptable text')
        decision.update(text=text, kind=kind)
    # lead.apply authenticates this entire preview against the journal before writing.
    return lead.apply(db, review, dict(binding=review['binding'], decisions={row['work_id']: decision}))
