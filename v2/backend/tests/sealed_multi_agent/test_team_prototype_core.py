"""Pure synthetic prototypes: caller chooses samples, operations and expectations."""
from copy import deepcopy
import json

import pytest

from app.research_lab import prototype


def column(name, dtype='number'):
    return dict(name=name, dtype=dtype, meaning='Caller supplied synthetic meaning.')


def spec():
    return dict(purpose='Check the declared arithmetic on a synthetic example.',
        decision_use='Choose whether this design needs revision.', parent_prototype=None, revision_reason='First example.',
        tables=dict(sample=dict(columns=[column('left'), column('right')], rows=[dict(left=3.0, right=1.0)])),
        steps=[dict(id='delta', operation='column_arithmetic', operator_version='1', inputs=['sample'],
                    parameters=dict(left='left', right='right', math='subtract', output_column='difference',
                                    missing='error', zero_division=None))], output='delta',
        expectation=dict(table=dict(columns=[column('left'), column('right'), column('difference')],
                                    rows=[dict(left=3.0, right=1.0, difference=2.0)]),
                         keys=[], order='row', comparison=dict(mode='numeric', rtol=0.0, atol=0.0)))


def join_sample():
    key, value = column('session', 'label'), column('volume')
    left = dict(columns=[key, value], rows=[dict(session='day-02', volume=12),
        dict(session='day-01', volume=7), dict(session='day-02', volume=15)])
    right = dict(columns=[key, value], rows=[dict(session='day-02', volume=8)])
    return dict(purpose='Check the match boundary of an inline sample.', decision_use='Preserve missing matches.',
        parent_prototype=None, revision_reason='First sample.', tables=dict(left=left, right=right), output='aligned',
        steps=[dict(id='aligned', operation='keyed_join', operator_version='1', inputs=['left', 'right'],
            parameters=dict(keys=['session'], mode='left', cardinality='many_to_one',
                            right_columns=[dict(source='volume', output='reference_volume')]))],
        expectation=dict(table=dict(columns=[key, value, column('reference_volume')], rows=[
            dict(session='day-02', volume=12, reference_volume=8),
            dict(session='day-01', volume=7, reference_volume=None),
            dict(session='day-02', volume=15, reference_volume=8)]),
            keys=[], order='row', comparison=dict(mode='exact', rtol=0.0, atol=0.0)))


@pytest.mark.parametrize('mode', ['inner', 'left'])
def test_keyed_join_preserves_left_order_and_the_declared_missing_match_policy(mode):
    raw = join_sample()
    raw['steps'][0]['parameters']['mode'] = mode
    if mode == 'inner':
        raw['expectation']['table']['rows'].pop(1)
    result = prototype.evaluate(raw)
    assert result['status'] == 'matched', result
    assert result['actual_output']['rows'] == raw['expectation']['table']['rows']
    assert result['formal_execution_authorized'] is False


@pytest.mark.parametrize('side, failure', [('left', 'duplicate_left_join_key'), ('right', 'duplicate_right_join_key')])
def test_keyed_join_checks_declared_cardinality(side, failure):
    raw = join_sample()
    if side == 'left':
        raw['steps'][0]['parameters']['cardinality'] = 'one_to_one'
    else:
        raw['tables']['right']['rows'].append(dict(session='day-02', volume=4))
    result = prototype.evaluate(raw)
    assert result['status'] == 'failed' and result['actual_output'] is None
    assert result['safe_errors'] == [dict(path=['steps', 0, 'parameters', 'cardinality'], code=failure)]


def test_keyed_join_never_matches_null_keys_and_requires_two_inputs():
    raw = join_sample()
    raw['tables']['right']['rows'][0]['session'] = None
    assert prototype.evaluate(raw)['safe_errors'][0]['code'] == 'null_join_key'
    raw['steps'][0]['inputs'] = ['left']
    assert prototype.evaluate(raw)['safe_errors'][0]['code'] == 'two_table_inputs_required'


def test_typed_multi_step_preserves_caller_denominator_and_null_decisions():
    value = spec()
    value['tables']['sample'] = dict(columns=[column('group', 'label'), column('left'), column('right')],
        rows=[dict(group='A', left=4.0, right=2.0), dict(group='A', left=6.0, right=3.0), dict(group='A', left=None, right=1.0)])
    value['steps'][0]['parameters'].update(math='divide', output_column='ratio', missing='propagate', zero_division='error')
    value['steps'].append(dict(id='summary', operation='group_aggregate', operator_version='1', inputs=['delta'],
        parameters=dict(by=['group'], aggregations=[dict(stat='count_rows', column=None, output_column='rows'),
            dict(stat='count_valid', column='ratio', output_column='valid'), dict(stat='mean', column='ratio', output_column='average')],
            missing='drop', null_keys='error')))
    value['output'] = 'summary'
    value['expectation']['table'] = dict(columns=[column('group', 'label'), column('rows'), column('valid'), column('average')],
                                        rows=[dict(group='A', rows=3, valid=2, average=2.0)])
    before = deepcopy(value)
    result = prototype.evaluate(value)
    assert result['status'] == 'matched', result
    assert result['actual_output']['rows'] == [dict(group='A', rows=3, valid=2, average=2.0)]
    assert result['sample_scope'] == 'synthetic_only' and result['formal_execution_authorized'] is False
    assert value == before


def test_mismatch_is_a_valid_result_and_keeps_expected_and_actual_distinct():
    value = spec()
    value['expectation']['table']['rows'][0]['difference'] = 9.0
    result = prototype.evaluate(value)
    assert result['status'] == 'mismatched'
    assert result['actual_output']['rows'][0]['difference'] == 2.0
    assert result['differences'][0]['column'] == 'difference'
    assert result['differences'][0]['expected'] == 9.0 and result['differences'][0]['actual'] == 2.0


def test_key_alignment_and_explicit_numeric_tolerance():
    value = spec()
    value['tables']['sample']['rows'].append(dict(left=5.0, right=1.0))
    value['expectation']['table']['rows'] = [dict(left=5.0, right=1.0, difference=4.05), dict(left=3.0, right=1.0, difference=2.0)]
    value['expectation'].update(keys=['left'], order='keys')
    value['expectation']['comparison']['atol'] = 0.06
    assert prototype.evaluate(value)['status'] == 'matched'
    value['expectation']['comparison']['atol'] = 0.01
    assert prototype.evaluate(value)['status'] == 'mismatched'
    value['expectation'].update(keys=[], order='row')
    assert prototype.evaluate(value)['status'] == 'mismatched'


@pytest.mark.parametrize('policy,expected', [('error', 'failed'), ('null', 'matched')])
def test_division_by_zero_obeys_declared_policy(policy, expected):
    value = spec()
    value['tables']['sample']['rows'][0]['right'] = 0.0
    value['steps'][0]['parameters'].update(math='divide', zero_division=policy)
    value['expectation']['table']['rows'] = [dict(left=3.0, right=0.0, difference=None)]
    result = prototype.evaluate(value)
    assert result['status'] == expected
    if expected == 'matched':
        assert result['actual_output']['rows'][0]['difference'] is None


@pytest.mark.parametrize('policy,expected', [('error', 'failed'), ('propagate', 'matched')])
def test_missing_input_obeys_declared_policy(policy, expected):
    value = spec()
    value['tables']['sample']['rows'][0]['left'] = None
    value['steps'][0]['parameters']['missing'] = policy
    value['expectation']['table']['rows'] = [dict(left=None, right=1.0, difference=None)]
    assert prototype.evaluate(value)['status'] == expected


def test_expected_only_revision_reuses_output_without_changing_kernel_identity():
    first = spec()
    actual = prototype.evaluate(first)
    revised = deepcopy(first)
    revised['expectation']['table']['rows'][0]['difference'] = 7.0
    revised['revision_reason'] = 'Change only the declared expectation.'
    identities = prototype.identity(first), prototype.identity(revised)
    assert identities[0]['kernel_fingerprint'] == identities[1]['kernel_fingerprint']
    assert identities[0]['prototype_hash'] != identities[1]['prototype_hash']
    reused = prototype.compare_output(revised, actual['actual_output'])
    assert reused['status'] == 'mismatched' and reused['actual_output'] == actual['actual_output']
    assert prototype.identity(dict(first, purpose='Wording only.'))['kernel_fingerprint'] == identities[0]['kernel_fingerprint']


def test_unsupported_operator_preserves_typed_design_without_executing_a_substitute():
    value = spec()
    value['steps'][0]['operation'] = 'outside_registry'
    before = deepcopy(value)
    result = prototype.evaluate(value)
    assert result['status'] == 'unsupported_operation' and result['actual_output'] is None
    assert result['retained_design'] == value == before
    assert result['safe_errors'][0]['path'] == ['steps', 0, 'operation']


@pytest.mark.parametrize('fault', ['snapshot', 'parameter_path', 'code', 'nonfinite', 'wrong_type', 'extra_column'])
def test_rejects_untyped_or_external_inputs_without_echoing_bad_values(fault):
    value = spec()
    marker = 'LOCAL_PRIVATE_VALUE_8371'
    if fault == 'snapshot':
        value['snapshot'] = 'C:/private/' + marker
    elif fault == 'parameter_path':
        value['steps'][0]['parameters']['path'] = 'C:/private/' + marker
    elif fault == 'code':
        value['steps'][0]['operation'] = 'outside_registry'
        value['steps'][0]['parameters']['code'] = "__import__('os').system('" + marker + "')"
    elif fault == 'nonfinite':
        value['tables']['sample']['rows'][0]['left'] = float('nan')
    elif fault == 'wrong_type':
        value['tables']['sample']['rows'][0]['left'] = True
    else:
        value['tables']['sample']['rows'][0][marker] = 3.0
    result = prototype.evaluate(value)
    assert result['status'] == 'invalid_spec' and result['actual_output'] is None
    assert marker not in json.dumps(result)


def test_nonfinite_computation_is_not_published_as_a_number():
    value = spec()
    value['tables']['sample']['rows'] = [dict(left=1e308, right=1e-308)]
    value['steps'][0]['parameters'].update(math='divide', zero_division='error')
    result = prototype.evaluate(value)
    assert result['status'] == 'failed' and result['actual_output'] is None
    assert result['safe_errors'][0]['code'] == 'non_finite_result'


def test_resource_rows_accepts_boundary_and_rejects_the_next_row():
    value = spec()
    rows = prototype.INPUT_LIMITS['max_rows_per_table']
    value['tables']['sample']['rows'] *= rows
    value['expectation']['table']['rows'] *= rows
    assert prototype.evaluate(value)['status'] == 'matched'
    value['tables']['sample']['rows'].append(dict(left=3.0, right=1.0))
    assert prototype.evaluate(value)['status'] == 'resource_exceeded'


@pytest.mark.parametrize('fault', ['bytes', 'columns', 'tables', 'steps'])
def test_resource_structure_boundaries_are_explicit(fault):
    value = spec()
    limits = prototype.INPUT_LIMITS
    if fault == 'bytes':
        value['purpose'] = 'x' * (limits['max_input_bytes'] + 1)
    elif fault == 'columns':
        value['tables']['sample']['columns'] = [column('c' + str(i)) for i in range(limits['max_columns_per_table'] + 1)]
    elif fault == 'tables':
        value['tables'] = {'t' + str(i): deepcopy(value['tables']['sample']) for i in range(limits['max_tables'] + 1)}
    else:
        value['steps'] *= limits['max_steps'] + 1
    result = prototype.evaluate(value)
    assert result['status'] == 'resource_exceeded' and result['actual_output'] is None


def test_duplicate_alignment_keys_and_forward_step_references_are_rejected():
    value = spec()
    value['tables']['sample']['rows'] *= 2
    value['expectation']['table']['rows'] *= 2
    value['expectation'].update(keys=['left'], order='keys')
    assert prototype.evaluate(value)['status'] == 'invalid_spec'
    value = spec()
    value['steps'][0]['inputs'] = ['not_yet_defined']
    assert prototype.evaluate(value)['status'] == 'invalid_spec'


def test_capability_schemas_describe_only_real_operations_and_no_model_quota():
    catalogue = prototype.capabilities()
    assert {item['operation'] for item in catalogue['operators']} == {
        'column_arithmetic', 'group_aggregate', 'group_trailing_window', 'keyed_join', 'table_query'}
    assert all(item['version'] == '1' and item['input_schema'] for item in catalogue['operators'])
    assert catalogue['limits'] == prototype.INPUT_LIMITS
    assert catalogue['llm_call_limit'] is None and catalogue['formal_execution_authorized'] is False
    assert 'process_memory_bytes' not in catalogue['limits'] and 'wall_time_seconds' not in catalogue['limits']


def test_numeric_key_alignment_does_not_change_when_json_uses_int_or_float():
    value = spec()
    value['tables']['sample']['rows'] = [dict(left=1.0, right=1.0), dict(left=2.0, right=1.0)]
    value['expectation']['table']['rows'] = [dict(left=2.0, right=1, difference=1), dict(left=1, right=1, difference=0)]
    value['expectation'].update(keys=['left'], order='keys')
    assert prototype.evaluate(value)['status'] == 'matched'


def test_float64_input_cannot_silently_round_a_large_exact_integer():
    value = spec()
    value['tables']['sample']['rows'][0]['left'] = 2**53 + 1
    assert prototype.evaluate(value)['status'] == 'invalid_spec'


@pytest.mark.parametrize('boundary', ['columns', 'tables', 'steps'])
def test_supported_structure_limits_are_exercised_at_their_boundary(boundary):
    value = spec()
    if boundary == 'tables':
        value['tables'].update({'extra' + str(i): deepcopy(value['tables']['sample'])
                                for i in range(prototype.INPUT_LIMITS['max_tables'] - 1)})
    else:
        if boundary == 'columns':
            names = ['c' + str(i) for i in range(prototype.INPUT_LIMITS['max_columns_per_table'])]
            value['tables']['sample'] = dict(columns=[column(name) for name in names], rows=[{name: 1.0 for name in names}])
        number = prototype.INPUT_LIMITS['max_steps'] if boundary == 'steps' else 1
        value['steps'] = [dict(id='step' + str(i), operation='group_aggregate', operator_version='1',
            inputs=['sample' if i == 0 else 'step' + str(i - 1)], parameters=dict(by=[],
                aggregations=[dict(stat='count_rows', column=None, output_column='n')], missing='error', null_keys='error'))
                         for i in range(number)]
        value['output'] = 'step' + str(number - 1)
        value['expectation']['table'] = dict(columns=[column('n')], rows=[dict(n=1)])
    assert prototype.evaluate(value)['status'] == 'matched'


def test_large_valid_output_is_rejected_before_publishing_an_unbounded_receipt():
    value = spec()
    table = value['tables']['sample']
    for name in ('label_a', 'label_b', 'label_c'):
        table['columns'].append(column(name, 'label'))
        table['rows'][0][name] = 'X' * 80
    table['rows'] *= prototype.INPUT_LIMITS['max_rows_per_table']
    value['expectation']['table']['columns'] = [*deepcopy(table['columns']), column('difference')]
    value['expectation']['table']['rows'] = []
    result = prototype.evaluate(value)
    assert result['status'] == 'resource_exceeded' and result['actual_output'] is None
    assert result['safe_errors'][0]['code'] == 'resource_output_bytes'


def test_expectation_is_subject_to_the_same_table_resource_boundary():
    value = spec()
    value['expectation']['table']['rows'] *= prototype.INPUT_LIMITS['max_rows_per_table'] + 1
    assert prototype.evaluate(value)['status'] == 'resource_exceeded'
