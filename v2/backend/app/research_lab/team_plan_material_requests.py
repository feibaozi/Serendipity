"""Read-only material requests from an adopted, plan-blocked data deliverable.

This is a source preview, not a permission or a rewritten disposition. Callers
must prove the saved owner summary before using it to authorize intake.
"""
from .planning import seal


def preview(project, version, saved):
    """Return stable branch/ref requests without changing the saved summary."""
    packet, summary = saved['evidence'], saved['summary']
    # The dispatch notebook is keyed by review_version: its historical field
    # named ``project`` is that key, while ``version`` is the task snapshot.
    # The HTTP project identity is proved by the caller's saved-summary lookup.
    if packet['project'] != version:
        raise ValueError('plan material request requires its original review')
    if summary['next_step'] != 'wait_material':
        return []
    choices = {choice['task_id']: choice for choice in summary['items']}
    if len(choices) != len(summary['items']):
        raise ValueError('plan material request has duplicate owner choices')
    requests = []
    for item in packet['items']:
        choice = choices[item['task_id']]
        if (item['role'] != 'data' or item['state'] != 'returned'
                or choice['outcome'] != 'adopt' or choice.get('plan_readiness') != 'blocked'):
            continue
        if not item['work_id'] or choice['work_id'] != item['work_id']:
            raise ValueError('plan material request differs from the adopted work')
        checks = {}
        for limit in item['reply']['limits']:
            recheck = limit.get('recheck')
            if not recheck or not recheck.strip():
                continue
            for ref in limit['refs']:
                if ref != '_question' and ref in packet['materials']:
                    values = checks.setdefault(ref, [])
                    if recheck not in values:
                        values.append(recheck)
        for ref, recheck in sorted(checks.items()):
            source = dict(project=project, review_version=version,
                previous_summary=saved['receipt'], branch=item['task_id'],
                prior_work=item['work_id'], ref=ref, recheck=list(recheck),
                question=packet['question'])
            requests.append(dict(**source, request_id=seal(source)))
    return requests
