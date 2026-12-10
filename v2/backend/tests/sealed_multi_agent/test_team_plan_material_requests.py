"""A finished data inventory can still require materials for the formal plan."""
from copy import deepcopy

import pytest

from app.research_lab import team_plan_material_requests as requests
from app.research_lab.planning import seal


def saved_summary():
    item = dict(task_id='task', work_id='work', role='data', state='returned',
        reply=dict(limits=[dict(refs=['dataset'], recheck='Confirm available fields.'),
            dict(refs=['dataset'], recheck='Confirm observation dates.')]))
    choice = dict(task_id='task', work_id='work', role='data', outcome='adopt',
        plan_readiness='blocked', delivery=dict(scope='required', status='satisfied', work_id='work'))
    return dict(receipt='summary', evidence=dict(project='review', version='task-snapshot',
        question='Original question', materials=dict(dataset='Approved description'), items=[item]),
        summary=dict(next_step='wait_material', items=[choice]))


def test_satisfied_inventory_produces_stable_plan_request_without_mutation():
    saved = saved_summary()
    original = deepcopy(saved)
    result = requests.preview('project', 'review', saved)
    assert len(result) == 1
    request, = result
    assert request == dict(project='project', review_version='review', previous_summary='summary',
        branch='task', prior_work='work', ref='dataset',
        recheck=['Confirm available fields.', 'Confirm observation dates.'],
        question='Original question', request_id=request['request_id'])
    assert request['request_id'] == seal({k: v for k, v in request.items() if k != 'request_id'})
    assert requests.preview('project', 'review', saved) == result
    result[0]['recheck'].append('Caller mutation')
    assert saved == original


@pytest.mark.parametrize('fault', ['ready', 'maintain', 'unresolved', 'failed', 'method',
    'no_recheck', 'blank_recheck', 'unknown_ref', 'question_ref', 'prepare_plan', 'stop_round'])
def test_ineligible_work_does_not_offer_material_request(fault):
    saved = saved_summary()
    item = saved['evidence']['items'][0]
    choice = saved['summary']['items'][0]
    if fault == 'ready':
        choice['plan_readiness'] = 'ready'
    elif fault in ('maintain', 'unresolved'):
        choice['outcome'] = fault
    elif fault == 'failed':
        item['state'] = 'failed'
    elif fault == 'method':
        item['role'] = choice['role'] = 'method'
    elif fault in ('no_recheck', 'blank_recheck'):
        for limit in item['reply']['limits']:
            limit['recheck'] = None if fault == 'no_recheck' else '  '
    elif fault in ('unknown_ref', 'question_ref'):
        for limit in item['reply']['limits']:
            limit['refs'] = ['unknown' if fault == 'unknown_ref' else '_question']
    else:
        saved['summary']['next_step'] = fault
    assert requests.preview('project', 'review', saved) == []


@pytest.mark.parametrize('fault', ['project', 'work', 'duplicate_choice'])
def test_wrong_scope_or_work_is_rejected(fault):
    saved = saved_summary()
    if fault == 'project':
        saved['evidence'][fault] = 'other'
    elif fault == 'work':
        saved['summary']['items'][0]['work_id'] = 'other'
    else:
        saved['summary']['items'].append(deepcopy(saved['summary']['items'][0]))
    with pytest.raises(ValueError):
        requests.preview('project', 'review', saved)


def test_request_identity_changes_with_original_summary_and_evidence():
    saved = saved_summary()
    baseline, = requests.preview('project', 'review', saved)
    for key in ('receipt', 'question', 'work_id'):
        changed = deepcopy(saved)
        if key == 'receipt':
            changed[key] = 'new-summary'
        elif key == 'question':
            changed['evidence'][key] = 'Different question'
        else:
            changed['evidence']['items'][0][key] = 'new-work'
            changed['summary']['items'][0][key] = 'new-work'
        request, = requests.preview('project', 'review', changed)
        assert request['request_id'] != baseline['request_id']
