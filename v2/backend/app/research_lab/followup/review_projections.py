"""Internal review of fixed receipts. No event detection or report publication."""


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def episode_boundary(rule, receipt):
    if (not isinstance(rule, dict) or not _text(rule.get('scope')) or not _text(rule.get('unit'))
            or type(rule.get('confirm_at')) is not int or rule['confirm_at'] < 1):
        return 'review_inputs', 'invalid_episode_rule'
    view = dict(scope=rule['scope'], unit=rule['unit'], confirm_at=rule['confirm_at'],
                carry_policy='retain_same_episode', boundary='unverified', new_event=None)
    if receipt is None:
        return 'review_episode', view
    if not isinstance(receipt, dict) or receipt.get('scope') != rule['scope']:
        return 'review_inputs', 'boundary_scope_mismatch'
    # Adjacent observations of the same qualifying episode, not total days in each window.
    prior, current = receipt.get('prior_length'), receipt.get('length_at_open')
    if prior is None or not _text(receipt.get('boundary_ref')):
        return 'review_episode', view
    if type(prior) is not int or prior < 0 or type(current) is not int or current != prior + 1:
        return 'review_inputs', 'not_an_adjacent_episode_receipt'
    threshold = rule['confirm_at']
    status = ('already_confirmed' if prior >= threshold else
              'first_confirmed_here' if current == threshold else 'not_yet_confirmed')
    return 'review_episode', dict(view, boundary=status, new_event=current == threshold,
                                  boundary_ref=receipt['boundary_ref'])


def branch_delivery(scope, evidence):
    if (not isinstance(scope, dict) or not _text(scope.get('card')) or
            not isinstance(scope.get('branches'), dict) or not scope['branches']
            or not isinstance(evidence, dict)):
        return 'review_inputs', 'invalid_delivery_scope'
    branches = {}
    for branch, ref in scope['branches'].items():
        if not _text(branch):
            return 'review_inputs', 'missing_branch'
        row = evidence.get(ref) if _text(ref) else None
        if (not isinstance(row, dict) or row.get('card') != scope['card']
                or row.get('branch') != branch or not _text(row.get('deliverable'))
                or not _text(row.get('limit'))):
            branches[branch] = dict(status='unverified')
            continue
        branches[branch] = dict(status='readable', ref=ref, deliverable=row['deliverable'],
                                limit=row['limit'])
    return 'read_delivery_scope', dict(card=scope['card'], branches=branches)
