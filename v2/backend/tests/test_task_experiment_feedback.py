"""Tool feedback exposes contract constraints without repairing research inputs."""
from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from app.research_lab import prototype, task_experiment
from test_task_experiment import example


def setup():
    definition, sample = example()
    artifact = task_experiment.define('task', 'method', definition)
    request = dict(op='prototype_run', tool_version=artifact['version'], sample=sample)
    return artifact, request


def test_row_limit_feedback_includes_path_and_bound_without_changing_sample():
    artifact, request = setup()
    request['sample']['tables']['sample']['rows'] = [dict(left=1, right=0)] * 257
    before = deepcopy(request)
    with pytest.raises(ValidationError) as rejected:
        task_experiment.prepare_intent('task', 'method', {artifact['version']: artifact}, request)
    feedback = task_experiment.invocation_feedback(rejected.value)
    assert 'too_long' in feedback and 'rows' in feedback
    assert '256' in feedback and '257' in feedback
    assert '"left":1' not in feedback
    assert request == before


def test_mixed_saved_and_inline_forms_explain_allowed_fields():
    artifact, request = setup()
    request['prototype'] = {'secret': 'private rejected content'}
    with pytest.raises(prototype.PrototypeError) as rejected:
        task_experiment.prepare_intent('task', 'method', {artifact['version']: artifact}, request)
    feedback = task_experiment.invocation_feedback(rejected.value)
    assert 'task_tool_call_fields' in feedback and 'sample' in feedback and 'tool_version' in feedback
    assert 'private' not in feedback


def test_unknown_version_feedback_does_not_echo_rejected_value():
    artifact, request = setup()
    request['tool_version'] = 'C:/private/secret'
    with pytest.raises(prototype.PrototypeError) as rejected:
        task_experiment.prepare_intent('task', 'method', {artifact['version']: artifact}, request)
    feedback = task_experiment.invocation_feedback(rejected.value)
    assert 'task_tool_version' in feedback and 'task_tool:' in feedback
    assert 'private' not in feedback


def test_valid_named_invocation_preserves_original_contract():
    artifact, request = setup()
    before = deepcopy((artifact, request))
    actual = task_experiment.prepare_intent('task', 'method', {artifact['version']: artifact}, request)
    assert actual == task_experiment.prepare('task', 'method', artifact, request['sample'])
    assert (artifact, request) == before
