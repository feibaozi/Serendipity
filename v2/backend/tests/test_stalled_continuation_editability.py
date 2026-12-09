"""Stalled editing delegates every affected step to existing continuation proofs.

Continuation provenance validators are leaf stubs here. The real A journal
comparison and normal pre-send probe exercise their complete implementations.
"""
from copy import deepcopy

import pytest

from app.research_lab import team_stalled_review as stalled, team_dispatch_summary as summary
from app.research_lab import team_work_assignment as assignment, team_supplement_dispatch as supplement


@pytest.fixture
def scene(monkeypatch):
    latest = dict(binding='saved-predecessor')
    tasks = {key: dict(task_id=key, state='failed', binding=key + '-step', depends_on=[], refs=['dataset'])
             for key in ('new', 'second', 'settled')}
    packet = dict(task_kind='primary', source={}, affected_task_ids=['new'], tasks=[dict(
        task_id=key, state=job['state'], request_binding=job['binding'], depends_on=[], refs=['dataset'])
        for key, job in tasks.items()])
    family = dict(origin=dict(task_id='new', request_binding='new-step'))
    calls = []
    monkeypatch.setattr(summary, '_saved', lambda *args: latest)
    monkeypatch.setattr(stalled.team, 'status', lambda *args: dict(tasks=tasks))
    monkeypatch.setattr(stalled, '_affected', lambda *args: ['new', 'second', 'settled'])
    def owner(db, version, task_id, binding):
        calls.append(('owner', task_id, binding))
        return latest['binding'] == 'saved-predecessor' and (task_id, binding) in {('new', 'new-step'), ('second', 'second-step')}
    monkeypatch.setattr(assignment, 'continues_current_summary', owner)
    monkeypatch.setattr(supplement, 'continues_current_summary', lambda *args: False)
    return packet, family, tasks, latest, calls


def test_each_current_owner_continuation_is_proved_before_edit(scene):
    packet, family, _, _, calls = scene
    packet['affected_task_ids'] = ['new', 'second']
    stalled._require_editable(None, 'v', packet, family)
    assert calls == [('owner', 'new', 'new-step'), ('owner', 'second', 'second-step')]


def test_current_supplement_continuation_reuses_its_existing_proof(scene, monkeypatch):
    packet, family, _, _, _ = scene
    monkeypatch.setattr(assignment, 'continues_current_summary', lambda *args: False)
    calls = []
    def checked(db, version, task_id, binding):
        calls.append((task_id, binding))
        return (task_id, binding) == ('new', 'new-step')
    monkeypatch.setattr(supplement, 'continues_current_summary', checked)
    stalled._require_editable(None, 'v', packet, family)
    assert calls == [('new', 'new-step')]


@pytest.mark.parametrize('change', ['settled_task', 'wrong_step', 'new_summary', 'missing_affected_projection', 'source_advanced'])
def test_settled_foreign_or_stale_affected_step_is_rejected(scene, change):
    packet, family, tasks, latest, _ = scene
    packet = deepcopy(packet)
    if change == 'settled_task':
        packet['affected_task_ids'] = ['new', 'settled']
    elif change == 'wrong_step':
        packet['tasks'][0]['request_binding'] = 'unrelated-step'
    elif change == 'new_summary':
        latest['binding'] = 'later-final-summary'
    elif change == 'missing_affected_projection':
        packet['tasks'] = packet['tasks'][1:]
    else:
        tasks['new']['binding'] = 'newer-step'
    with pytest.raises(ValueError):
        stalled._require_editable(None, 'v', packet, family)
