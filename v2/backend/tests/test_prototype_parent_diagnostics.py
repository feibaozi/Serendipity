"""Rejected tool requests cannot become an executed prototype's parent."""
import json
import pytest

from app.api import research_team_tools as tools
from app.research_lab import prototype, prototype_runner
from test_team_prototype_runner import sample


@pytest.mark.parametrize('status', ['rejected', 'failed'])
def test_unexecuted_diagnostic_does_not_require_a_parent(monkeypatch, tmp_path, status):
    ref = 'prototype:' + 'a' * 64
    diagnostic = dict(status=status, reason='Earlier request did not execute.')
    value = json.dumps(diagnostic)
    sent = dict(op='dispatch', task_id='task', request=dict(binding='binding'),
                task=dict(materials={ref: value}))
    monkeypatch.setattr(tools.team_dispatch, '_history', lambda *args: [dict(event=sent)])
    monkeypatch.setattr(tools, 'validate_source', lambda *args: dict(value=value, task_id='task'))
    monkeypatch.setattr(tools, 'consumed_sources', lambda *args: {})
    calls = []

    def run(directory, raw):
        calls.append(raw.model_dump())
        return dict(status='succeeded', result=prototype.evaluate(raw), usage={})

    monkeypatch.setattr(prototype_runner, 'run', run)
    result = tools._prototype_result(None, tmp_path, 'project', 'version', 'task', 'binding', 1, sample())
    assert result['status'] == 'matched'
    assert result['execution']['kind'] == 'executed'
    assert len(calls) == 1 and calls[0]['parent_prototype'] is None

    # A model explicitly selecting a diagnostic still receives a concrete refusal.
    revised = dict(sample(), parent_prototype=ref)
    result = tools._prototype_result(None, tmp_path, 'project', 'version', 'task', 'binding', 1, revised)
    assert result['status'] == 'rejected'
    assert result['reason'] == 'Prototype parent was not visible to this task step.'
    assert len(calls) == 1


def test_diagnostic_source_integrity_is_checked_before_exclusion(monkeypatch, tmp_path):
    ref = 'prototype:' + 'a' * 64
    sent = dict(op='dispatch', task_id='task', request=dict(binding='binding'),
                task=dict(materials={ref: json.dumps(dict(status='rejected'))}))
    monkeypatch.setattr(tools.team_dispatch, '_history', lambda *args: [dict(event=sent)])
    monkeypatch.setattr(tools, 'validate_source', lambda *args: dict(value='changed', task_id='task'))
    with pytest.raises(ValueError, match='visible parent source changed'):
        tools._prototype_result(None, tmp_path, 'project', 'version', 'task', 'binding', 0, sample())


@pytest.mark.parametrize('change', ['expectation', 'unseen_parent', 'bad_identity'])
def test_qualified_parent_preserves_identity_and_reuse_checks(monkeypatch, tmp_path, change):
    ref = 'prototype:' + 'b' * 64
    original = sample()
    prior = dict(prototype.evaluate(original), operation='prototype_run', prototype=original,
                 execution=dict(kind='executed', attempt_id='original'))
    if change == 'bad_identity':
        prior['kernel_fingerprint'] = '0' * 64
    value = json.dumps(prior)
    sent = dict(op='dispatch', task_id='task', request=dict(binding='binding'),
                task=dict(materials={ref: value}))
    monkeypatch.setattr(tools.team_dispatch, '_history', lambda *args: [dict(event=sent)])
    monkeypatch.setattr(tools, 'validate_source', lambda *args: dict(value=value, task_id='task'))
    checked = []
    monkeypatch.setattr(tools, 'require_current_result', lambda *args: checked.append(args))

    def forbidden(*args):
        raise AssertionError('Parent inspection and output reuse must not launch a worker')

    monkeypatch.setattr(prototype_runner, 'run', forbidden)
    revised = sample()
    revised['parent_prototype'] = 'prototype:' + 'c' * 64 if change == 'unseen_parent' else ref
    revised['expectation']['table']['rows'][0]['difference'] = 9.0
    if change == 'bad_identity':
        with pytest.raises(ValueError, match='original input identity mismatch'):
            tools._prototype_result(None, tmp_path, 'project', 'version', 'task', 'binding', 0, revised)
    else:
        result = tools._prototype_result(None, tmp_path, 'project', 'version', 'task', 'binding', 0, revised)
        if change == 'unseen_parent':
            assert result['status'] == 'rejected' and not checked
        else:
            assert result['status'] == 'mismatched'
            assert result['execution'] == dict(kind='reused_output', source_ref=ref, reuse_reason='expectation_only')
            assert len(checked) == 1
