"""An issued trial grammar grows capability facts without changing its meaning."""
from copy import deepcopy
import json

import pytest
from jsonschema import Draft202012Validator, ValidationError

from app.api import research_team_tools
from app.research_lab import specialist_pilot as pilot, team_dispatch as team
from app.research_lab.planning import canonical
from test_method_task_contract import inputs, task
from test_trial_request_binding import design


def packet():
    value = inputs('candidate')
    value['task']['materials']['dataset'] = '{}'
    value['role_design_refs'] = ['dataset']
    return pilot.packet('method', value, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL,
                        progress_protocol=team.TASK_PROGRESS_PROTOCOL)


def operations(value):
    return next(branch['properties']['tool_request']['oneOf'] for branch in value['schema']['oneOf']
                if 'tool_request' in branch.get('properties', {}))


def test_real_inline_trial_and_sdk_design_use_the_recommendation_evidence_domain():
    initial = packet()['inputs']
    initial['task']['materials']['context-only'] = 'Task context, not design evidence.'
    base = pilot.packet('method', initial, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL,
                        progress_protocol=team.TASK_PROGRESS_PROTOCOL)
    alias = 'tool:' + 'a' * 64
    value = deepcopy(base['inputs'])
    value['task']['materials'][alias] = canonical(dict(operation='prototype_capabilities', task_tool_versions=True))
    value['role_design_refs'].append(alias)
    fresh = pilot.packet('method', value, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL,
                         progress_protocol=team.TASK_PROGRESS_PROTOCOL)
    bound = pilot.bind_issued_actions(base, fresh)
    for current in (base, fresh, bound):
        allowed = set(current['inputs']['role_design_refs'])
        menu = pilot.sdk_method_tool_contract(dict(task('candidate'), materials=current['inputs']['task']['materials']), current)
        for schema, ops in ((current['schema'], operations(current)), (menu, menu['schema']['oneOf'])):
            for operation in ops:
                if operation['properties']['op'].get('const') != 'prototype_run':
                    continue
                validator = Draft202012Validator(dict(operation['properties']['method_design'],
                    **{'$defs': schema.get('$defs', menu.get('definitions', {}))}))
                for ref in ('dataset', alias, '_question', 'context-only', 'private-unshared'):
                    assert validator.is_valid(dict(design('A'), evidence_refs=[ref])) is (ref in allowed)


def test_static_prototype_contract_preserves_constraints_and_grows_only_its_design_domain():
    base = packet()
    run = next(op for op in operations(base) if op['properties']['op'].get('const') == 'prototype_run')
    run['properties']['method_design'] = {'$ref': '#/$defs/ResearchDesign'}
    run['required'].append('method_design')
    base['schema']['$defs']['ResearchDesign']['properties']['evidence_refs']['minItems'] = 2
    original = deepcopy(base)
    alias = 'tool:' + 'a' * 64
    value = deepcopy(base['inputs'])
    value['task']['materials'][alias] = canonical(dict(operation='prototype_capabilities', task_tool_versions=True))
    value['role_design_refs'].append(alias)
    fresh = pilot.packet('method', value, trial_binding_protocol=pilot.TRIAL_BINDING_PROTOCOL,
                         progress_protocol=team.TASK_PROGRESS_PROTOCOL)
    bound = pilot.bind_issued_actions(base, fresh)
    assert base == original
    runs = [op for op in operations(bound) if op['properties']['op'].get('const') == 'prototype_run']
    assert len(runs) == 2
    assert all(op['properties']['method_design'] == {'$ref': '#/$defs/ResearchDesign'} for op in runs)
    assert all('method_design' in op['required'] for op in runs)
    field = bound['schema']['$defs']['ResearchDesign']['properties']['evidence_refs']
    assert field['minItems'] == 2 and field['items']['enum'] == ['dataset', alias]
    assert '_question' not in field['items']['enum']
    assert bound['schema']['$defs']['TaskPrototypeWait']['properties']['catalogue_ref']['enum'] == [alias]
    validator = Draft202012Validator({'$ref': '#/$defs/ResearchDesign', '$defs': bound['schema']['$defs']})
    validator.validate(dict(design('A'), evidence_refs=['dataset', alias]))
    with pytest.raises(ValidationError):
        validator.validate(dict(design('A'), evidence_refs=['dataset', '_question']))


def test_sdk_uses_declared_task_capability_and_issued_design_syntax():
    base = packet()
    method = dict(task('candidate'), materials={'_question': 'Question'})
    assert pilot.method_trial_selection_allowed(method)
    fresh = pilot.sdk_method_tool_contract(method, base)
    run = next(op for op in fresh['schema']['oneOf'] if op['properties']['op'].get('const') == 'prototype_run')
    assert {'type': 'null'} in run['properties']['method_design']['anyOf']
    old = deepcopy(base)
    old_run = next(op for op in operations(old) if op['properties']['op'].get('const') == 'prototype_run')
    old_run['properties']['method_design'] = old_run['properties']['method_design']['anyOf'][0]
    old_schema = pilot.sdk_method_tool_contract(method, old)
    old_sdk_run = next(op for op in old_schema['schema']['oneOf'] if op['properties']['op'].get('const') == 'prototype_run')
    assert old_sdk_run == old_run and '显式 null' not in old_schema['description']
    helper = dict(role='method', materials={'_question': 'Question'}, assignment=canonical({}))
    assert not pilot.method_trial_selection_allowed(helper)
    helper_schema = pilot.sdk_method_tool_contract(helper, base)
    helper_runs = [op for op in helper_schema['schema']['oneOf'] if op['properties']['op'].get('const') == 'prototype_run']
    assert helper_runs and all('method_design' not in op['properties'] for op in helper_runs)
