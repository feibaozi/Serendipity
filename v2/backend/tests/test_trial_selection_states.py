"""Actual task tools distinguish selection, exploration and validation evidence."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.api.research_metadata_jobs import has_method_validation_policy
from app.research_lab import team_dispatch as team, method_validation, specialist_pilot as pilot
from app.research_lab.planning import seal
from test_assistance_tool_format_repair import lead_start
from test_team_lead_owner_transport import initial_owner, env, accept
from test_trial_request_binding import design
from test_team_prototype_runner import sample


@pytest.fixture
def trial_task(initial_owner):
    s = initial_owner
    accept(s, s['packet'], dict(business_decision=dict(initial_answer='Explore a synthetic method.',
        minimum_delivery='State the method and actual limits.', assignments=[dict(role='method',
            goal='Select and assess a method.', completion_criteria='Use actual trial evidence.',
            refs=['dataset'], method_delivery='candidate')])))
    with closing(sqlite3.connect(s['path'])) as db, db:
        task, = team.status(db, s['version'])['tasks'].values()
        packet = team.dispatch(db, s['version'], task['task_id'])
        sent = team._sent(team._history(db, s['version']), task['task_id'])
    assert method_validation.task_contract(sent['task'])
    s.update(trial_packet=packet, trial_sent=sent, trial_turn=0)
    return s


def run_trial(s, prototype=None, **choice):
    return run_intent(s, dict(op='prototype_run', prototype=sample() if prototype is None else prototype, **choice))


def run_intent(s, intent):
    s['last_intent'] = deepcopy(intent)
    turn = s['trial_turn']
    result = tools.accept(s['root'], s['project'], s['version'], s['trial_packet']['task_id'],
        s['trial_packet']['binding'], s['chain'], 1, dict(tool_request=intent), turn=turn)
    s['trial_turn'] += 1
    with closing(sqlite3.connect(s['path'])) as db:
        history = tools.consumed_history(db, s['version'], s['trial_packet']['task_id'], s['trial_packet']['binding'], turn)
        reply = tools.completion_packet(db, s['version'], s['trial_sent'], turn)
    wire = tools.messages('method', s['trial_packet'], history, reply_packet=reply)
    return result, history[-1], json.loads(wire[-1]['content'])


def test_normal_contract_obeys_three_selection_states(trial_task):
    s = trial_task
    result, first, receipt = run_trial(s)
    assert result['status'] == 'matched' and result['validation_guidance'] == 'exploratory_trial_v1'
    assert first['request']['intent']['method_design'] is None
    result, selected, receipt = run_trial(s, method_design=design('A'))
    assert result['status'] == 'matched' and result['method_version'] == seal(design('A'))
    assert receipt['current_method_design'] == design('A')
    with closing(sqlite3.connect(s['path'])) as db:
        method_validation.require_recommendation(db, s['version'], s['trial_packet']['task_id'], dict(
            disposition='design', research_design=design('A'), validation=dict(
                method_version=seal(design('A')), trial_ref=selected['ref'], finding='Matched synthetic sample.')))


def test_named_trials_clear_selection_and_completed_turn_is_not_rebound(trial_task, monkeypatch):
    s = trial_task
    run_intent(s, dict(op='prototype_capabilities'))
    spec = sample()
    result, _, _ = run_intent(s, dict(op='prototype_define', definition=dict(name='difference',
        inputs=['sample'], steps=spec['steps'], output=spec['output'])))
    version = result['tool']['version']
    named = deepcopy(spec)
    named.pop('steps')
    named.pop('output')
    run_intent(s, dict(op='prototype_run', tool_version=version, sample=named, method_design=design('A')))
    result, item, receipt = run_intent(s, dict(op='prototype_run', tool_version=version, sample=named, method_design=None))
    assert result['status'] == 'matched' and item['request']['intent']['method_design'] is None
    assert receipt['current_method_design'] is None
    result, item, receipt = run_intent(s, dict(op='prototype_run', tool_version=version, sample=named))
    assert item['request']['intent']['method_design'] is None and 'method_version' not in result
    with closing(sqlite3.connect(s['path'])) as db:
        before = tools.specialist_rounds.history(db, ['role_local_tools', s['version'], 'method', s['trial_packet']['binding']])
    def forbidden(*args, **kwargs):
        raise AssertionError('A completed effective intent must not be rebound')
    monkeypatch.setattr(tools, '_bind_trial_request', forbidden)
    assert tools.accept(s['root'], s['project'], s['version'], s['trial_packet']['task_id'], s['trial_packet']['binding'],
        s['chain'], 1, dict(tool_request=s['last_intent']), turn=s['trial_turn']-1) == result
    with closing(sqlite3.connect(s['path'])) as db:
        assert tools.specialist_rounds.history(db, ['role_local_tools', s['version'], 'method', s['trial_packet']['binding']]) == before


def test_valid_mismatch_remains_selected_but_permission_denial_does_not(trial_task, monkeypatch):
    s = trial_task
    spec = sample()
    spec['expectation']['table']['rows'][0]['difference'] = 9.0
    result, _, receipt = run_trial(s, prototype=spec, method_design=design('A'))
    assert result['status'] == 'mismatched' and receipt['current_method_design'] == design('A')
    def deny(*args):
        raise ValueError('Fixed synthetic authorization denied')
    with monkeypatch.context() as patch:
        patch.setattr(tools, '_require_synthetic_scope', deny)
        result, _, _ = run_trial(s, method_design=design('B'))
        assert result['status'] == 'rejected'
    result, item, receipt = run_trial(s)
    assert result['status'] == 'matched' and item['request']['intent']['method_design'] == design('A')
    result, inherited, receipt = run_trial(s)
    assert inherited['request']['intent']['method_design'] == design('A')
    result, cleared, receipt = run_trial(s, method_design=None)
    assert result['validation_guidance'] == 'exploratory_trial_v1'
    assert cleared['request']['intent']['method_design'] is None
    assert receipt['current_method_design'] is None and receipt['current_method_version'] is None
    result, exploration, receipt = run_trial(s)
    assert exploration['request']['intent']['method_design'] is None
    assert 'method_version' not in result and 'tested_method_design' not in result
    with closing(sqlite3.connect(s['path'])) as db:
        with pytest.raises(method_validation.MethodEvidenceError):
            method_validation.require_recommendation(db, s['version'], s['trial_packet']['task_id'],
                dict(disposition='design', research_design=design('A'), validation=dict(
                    method_version=seal(design('A')), trial_ref=exploration['ref'], finding='Exploration is not validation.')))


@pytest.mark.parametrize('invalid_ref', ['private-unshared', '_question'])
def test_failed_foreign_design_does_not_replace_last_valid_author_choice(trial_task, invalid_ref):
    s = trial_task
    run_trial(s, method_design=design('A'))
    invalid = dict(design('B'), evidence_refs=[invalid_ref])
    rejected, _, _ = run_trial(s, method_design=invalid)
    assert rejected['status'] == 'rejected'
    result, inherited, receipt = run_trial(s)
    assert result['status'] == 'matched'
    assert inherited['request']['intent']['method_design'] == design('A')
    assert receipt['current_method_design'] == design('A')
