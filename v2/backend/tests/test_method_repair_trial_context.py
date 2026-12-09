from copy import deepcopy

import pytest

from app.api import research_team_tools as tools
from app.research_lab import method_repair_trial_context as context
from app.research_lab.planning import seal


def fixture(monkeypatch):
    design = dict(evidence_refs=['dataset'], steps=['A role-selected method.'],
                  output='A role-selected output.', stop='A role-selected stop.', execution=None)
    ref = 'prototype:' + 'a' * 64
    original = dict(role='method', kind='primary', schema=dict(oneOf=[dict(properties={'task_progress': {}})]),
                    origin_producer=dict(slot='tool_method', tool_turn=2),
                    task_id='task', request_binding='request',
                    materials={'dataset': 'metadata', ref: 'receipt'}, source_scope={ref: {}})
    trial = dict(ref=ref, request=dict(intent=dict(op='prototype_run', method_design=design)),
                 result=dict(operation='prototype_run', status='matched', actual_output={'rows': []},
                             execution=dict(kind='executed')))

    def read(db, version, task, binding, turn):
        assert (version, task, binding, turn) == ('v', 'task', 'request', 2)
        return [trial]

    monkeypatch.setattr(tools, 'consumed_history', read)
    return original, trial, design, ref


def test_repair_exposes_exact_tested_design_from_original_producer(monkeypatch):
    original, trial, design, ref = fixture(monkeypatch)
    before = deepcopy(original)
    result = context.build(None, 'v', original)
    assert result == dict(protocol=context.PROTOCOL, task_id='task', request_binding='request', source_tool_turn=2,
                         tested_trials=[dict(trial_ref=ref, method_version=seal(design), method_design=design)])
    body = dict(evidence=original, instruction='Original instructions.')
    projected = context.apply(body, result)
    assert projected['evidence'] == before
    assert body == dict(evidence=before, instruction='Original instructions.')
    assert projected['method_trial_context'] == result
    assert 'task_progress' in projected['instruction']


def test_failed_or_unseen_trial_is_never_a_recommendation_source(monkeypatch):
    original, trial, _, ref = fixture(monkeypatch)
    trial['result']['status'] = 'mismatched'
    assert context.build(None, 'v', original) is None
    trial['result']['status'] = 'matched'
    original['source_scope'].pop(ref)
    with pytest.raises(ValueError, match='frozen source scope'):
        context.build(None, 'v', original)


def test_ordinary_or_unbound_origins_keep_the_old_projection(monkeypatch):
    original, _, _, _ = fixture(monkeypatch)
    original.pop('schema')
    assert context.build(None, 'v', original) is None
    body = dict(instruction='Historical instruction.')
    assert context.apply(body, None) is body
