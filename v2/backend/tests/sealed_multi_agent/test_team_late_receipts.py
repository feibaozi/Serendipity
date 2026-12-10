"""Scheduling cannot manufacture stale ordinary receipts by editing in-flight work."""
from copy import deepcopy

import pytest

from app.research_lab import team_coordination, team_dispatch


@pytest.mark.parametrize('action', ['stop_affected', 'revise_dependencies', 'set_order'])
def test_coordination_cannot_supersede_an_inflight_role_or_its_receipt(action):
    jobs = {
        'held': dict(kind='primary', role='data', state='dispatched', binding='original-request',
                     depends_on=[], refs=['dataset'], work_id=None),
        'independent': dict(kind='primary', role='observer', state='ready', binding=None,
                            depends_on=[], refs=['dataset'], work_id=None),
    }
    order = ['held', 'independent']
    before = deepcopy((jobs, order))
    decision = dict(action=action, reason='A request is still in flight.',
                    dependencies=[], task_order=[], stopped_task_ids=[])
    if action == 'stop_affected':
        decision['stopped_task_ids'] = ['held']
    elif action == 'revise_dependencies':
        decision['dependencies'] = [dict(task_id='held', depends_on=['independent'])]
    else:
        decision['task_order'] = ['held']
    request = dict(task_id='held', request=dict(related_task_ids=['independent']))
    with pytest.raises(ValueError, match='in-flight or submitted'):
        team_coordination.apply_decision(jobs, order, request, decision)
    assert (jobs, order) == before


@pytest.mark.parametrize('kind', ['primary', 'assistance'])
def test_stalled_replacement_cannot_target_a_live_dispatched_task(kind):
    jobs = {'held': dict(kind=kind, role='data', state='dispatched', binding='original-request',
                         depends_on=[], refs=['dataset'], work_id=None)}
    before = deepcopy(jobs)
    with pytest.raises(ValueError, match='exact failed primary task'):
        team_dispatch._stalled_targets(jobs, ['held'], 'held')
    assert jobs == before
