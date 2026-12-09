"""Shared controlled semantics with explicit resources, independent of sample limits."""
import pytest
from pydantic import ValidationError
from app.research_lab import table_program as core


def budget(**changes):
    return core.Budget.model_validate(dict(max_rows=1000,max_columns=32,max_tables=8,max_steps=32,
        max_input_bytes=2_000_000,max_output_bytes=2_000_000,sql_vm_steps=1_000_000)|changes)


def table(n=600):
    return dict(columns=[dict(name='order',dtype='number',meaning='stable order'),
        dict(name='value',dtype='number',meaning='input value')],
        rows=[dict(order=i,value=float(i)) for i in range(n)])


def program(operation,parameters):
    return dict(inputs=['source'],steps=[dict(id='out',operation=operation,operator_version='1',
        inputs=['source'],parameters=parameters)],output='out')


def test_shared_window_exceeds_sample_limits_without_truncating_or_resetting():
    definition=program('group_trailing_window',dict(by=[],order_by='order',column='value',stat='mean',
        window=300,min_periods=300,include_current=False,missing='error',output_column='baseline'))
    result=core.execute(definition,{'source':table()},budget=budget())
    assert len(result['table']['rows'])==600
    assert result['table']['rows'][299]['baseline'] is None
    assert result['table']['rows'][300]['baseline']==149.5
    assert result['table']['rows'][599]['baseline']==448.5
    assert result['steps']==[dict(id='out',operation='group_trailing_window',operator_version='1',rows=600,columns=3)]


def test_budget_is_required_and_excess_rows_are_rejected_without_partial_success():
    definition=program('column_arithmetic',dict(left='value',right='value',math='subtract',
        output_column='delta',missing='error',zero_division=None))
    with pytest.raises(TypeError):core.execute(definition,{'source':table()})
    with pytest.raises(core.ProgramError,match='resource_table_shape'):
        core.execute(definition,{'source':table()},budget=budget(max_rows=256))
    with pytest.raises(ValidationError):budget(sql_vm_steps=0)


def test_query_over_full_table_uses_explicit_limits_and_checks_output_columns():
    definition=program('table_query',dict(query='SELECT count(*) AS total FROM input_1',
        columns=[dict(name='total',dtype='number',meaning='actual row count')]))
    assert core.execute(definition,{'source':table()},budget=budget())['table']['rows']==[dict(total=600)]
    definition['steps'][0]['parameters']['query']='SELECT value AS total FROM input_1 ORDER BY "order"'
    assert len(core.execute(definition,{'source':table()},budget=budget())['table']['rows'])==600
    with pytest.raises(core.ProgramError,match='resource_output_bytes'):
        core.execute(definition,{'source':table()},budget=budget(max_output_bytes=100))


@pytest.mark.parametrize('query',["ATTACH DATABASE ':memory:' AS other",'DELETE FROM input_1',
    "SELECT load_extension('bad') AS value",'SELECT * FROM sqlite_master'])
def test_query_authorizer_never_grants_write_or_filesystem_operations(query):
    definition=program('table_query',dict(query=query,columns=[dict(name='value',dtype='number',meaning='result')]))
    with pytest.raises(core.ProgramError):core.execute(definition,{'source':table(2)},budget=budget())


def test_program_requires_registered_versions_and_previously_defined_inputs():
    definition=program('column_arithmetic',dict(left='value',right='value',math='subtract',
        output_column='delta',missing='error',zero_division=None))
    assert core.validate_program(definition).model_dump()==definition
    assert core.runtime_identity(definition)['operator_versions']=={'column_arithmetic':'1'}
    definition['steps'][0]['operator_version']='not-registered'
    with pytest.raises(core.ProgramError,match='unsupported_operation'):core.validate_program(definition)
    definition['steps'][0]['operator_version']='1';definition['steps'][0]['inputs']=['missing']
    with pytest.raises(ValidationError):core.validate_program(definition)


def test_real_labels_are_not_limited_by_the_synthetic_label_profile():
    definition=program('table_query',dict(query='SELECT label FROM input_1',
        columns=[dict(name='label',dtype='label',meaning='original label')]))
    values=['2026-12-01 09:30:00+08:00','','arbitrary / unicode 标签 : value']
    source=dict(columns=[dict(name='label',dtype='label',meaning='source label')],rows=[dict(label=x) for x in values])
    assert core.execute(definition,{'source':source},budget=budget())['table']['rows']==source['rows']
    from app.research_lab import prototype
    with pytest.raises(ValidationError):prototype.Table.model_validate(source)


def test_arithmetic_aggregate_and_join_share_the_existing_typed_semantics():
    definition=dict(inputs=['source','other'],steps=[
        dict(id='delta',operation='column_arithmetic',operator_version='1',inputs=['source'],parameters=dict(
            left='value',right='value',math='subtract',output_column='difference',missing='error',zero_division=None)),
        dict(id='joined',operation='keyed_join',operator_version='1',inputs=['delta','other'],parameters=dict(
            keys=['order'],mode='left',cardinality='one_to_one',right_columns=[dict(source='value',output='other_value')])),
        dict(id='total',operation='group_aggregate',operator_version='1',inputs=['joined'],parameters=dict(
            by=[],aggregations=[dict(stat='count_rows',column=None,output_column='rows'),
                                dict(stat='sum',column='other_value',output_column='sum')],missing='drop',null_keys='error'))],output='total')
    result=core.execute(definition,{'source':table(3),'other':table(2)},budget=budget())
    assert result['table']['rows']==[dict(rows=3,sum=1.0)]
    assert len(result['steps'])==3


def test_shared_code_changes_invalidate_new_identity_but_archived_runtime_stays_readable(monkeypatch):
    from pathlib import Path
    from app.research_lab import prototype
    from test_team_prototype_runner import sample
    raw=sample()
    original=prototype.identity(raw)
    actual=Path.read_bytes
    def changed(path):
        data=actual(path)
        return data+b'\n# fixed identity change\n' if path.resolve()==Path(core.__file__).resolve() else data
    monkeypatch.setattr(Path,'read_bytes',changed)
    assert prototype.identity(raw)['code_fingerprint']!=original['code_fingerprint']
    spec,archived=prototype.require_original_identity(raw,original)
    assert archived==original and spec.model_dump()==raw


def test_synthetic_row_window_and_output_limits_remain_enforced():
    from app.research_lab import prototype
    from app.research_lab.prototype_window import GroupTrailingWindow
    from test_team_prototype_runner import sample
    raw=sample()
    raw['tables']['sample']['rows']*=257
    assert prototype.evaluate(raw)['status']=='resource_exceeded'
    with pytest.raises(ValidationError):GroupTrailingWindow.model_validate(dict(by=[],order_by='order',column='value',
        stat='mean',window=300,min_periods=1,include_current=False,missing='error',output_column='baseline'))
