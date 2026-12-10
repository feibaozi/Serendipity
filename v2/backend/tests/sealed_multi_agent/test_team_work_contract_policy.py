"""Contract declarations select schemas; transport must separately prove their source."""
from copy import deepcopy
import json

import pytest

from app.api import research_metadata_jobs as jobs
from app.research_lab import team_work_assignment
from app.research_lab.planning import canonical


def descriptor():
    return dict(protocol='team_work_contract_v1', dispatch_policy='research_continuation_v1',
        permission_binding='a'*64, purpose='same_question_contract_reassessment',
        authorized_to_execute=False)


def test_work_contract_selects_new_policy_without_changing_original_dataset():
    materials = dict(dataset=canonical(dict(dispatch_policy='synthetic_trials_v4')),
        work_contract=canonical(descriptor()))
    original = deepcopy(materials)
    assert jobs.effective_dispatch_policy(materials) == jobs.RESEARCH_CONTINUATION_POLICY
    assert jobs.has_method_validation_policy(materials)
    assert jobs.has_trial_dispatch_policy(materials)
    assert jobs.decision_contract(materials) is jobs.MethodMetadataDecision
    assert team_work_assignment.enabled(materials)
    assert materials == original


@pytest.mark.parametrize('policy,method_validation,assignment', [
    ('synthetic_trials_v4', False, False),
    ('method_validation_v1', True, False),
    ('research_continuation_v1', True, True),
])
def test_without_work_contract_preserves_frozen_policy(policy, method_validation, assignment):
    materials = dict(dataset=canonical(dict(dispatch_policy=policy)))
    assert jobs.effective_dispatch_policy(materials) == policy
    assert jobs.has_method_validation_policy(materials) is method_validation
    assert jobs.has_trial_dispatch_policy(materials)
    assert team_work_assignment.enabled(materials) is assignment
    assert jobs.decision_contract(materials) is (jobs.MethodMetadataDecision if method_validation else jobs.MetadataDecision)


@pytest.mark.parametrize('fault', ['missing', 'extra', 'protocol', 'policy', 'permission',
    'purpose', 'execution', 'numeric_false', 'not_string', 'not_json', 'not_object'])
def test_invalid_work_contract_never_falls_back_to_dataset_policy(fault):
    value = descriptor()
    if fault == 'missing':
        del value['permission_binding']
    elif fault == 'extra':
        value['extra'] = 'unreviewed'
    elif fault == 'protocol':
        value['protocol'] = 'unknown'
    elif fault == 'policy':
        value['dispatch_policy'] = 'method_validation_v1'
    elif fault == 'permission':
        value['permission_binding'] = 'z'*64
    elif fault == 'purpose':
        value['purpose'] = 'formal_execution'
    elif fault == 'execution':
        value['authorized_to_execute'] = True
    elif fault == 'numeric_false':
        value['authorized_to_execute'] = 0
    raw = value if fault == 'not_string' else ('not json' if fault == 'not_json'
        else json.dumps([]) if fault == 'not_object' else canonical(value))
    materials = dict(dataset=canonical(dict(dispatch_policy='research_continuation_v1')), work_contract=raw)
    for check in (jobs.effective_dispatch_policy, jobs.has_method_validation_policy,
                  jobs.has_trial_dispatch_policy, team_work_assignment.enabled):
        with pytest.raises(ValueError):
            check(materials)
