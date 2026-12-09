"""Typed synthetic table operations. No data readers, generated code or execution grant."""
from contextlib import closing
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import Annotated, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue, ValidationError, model_validator

from . import prototype_window, table_program


EXECUTOR_VERSION = 'synthetic_table_v1'
INPUT_LIMITS = dict(max_input_bytes=131072, max_tables=4, max_rows_per_table=256,
                    max_columns_per_table=16, max_steps=16, max_output_bytes=65536)
MAX_RECEIPT_BYTES = INPUT_LIMITS['max_input_bytes'] + INPUT_LIMITS['max_output_bytes'] + 32768
MAX_DIFFERENCES = 32
_NAME = r'^[A-Za-z_][A-Za-z0-9_]{0,47}$'
Name = Annotated[str, Field(pattern=_NAME)]
Text = Annotated[str, Field(min_length=1, max_length=1200, pattern=r'\S')]
Cell = int | FiniteFloat | str | bool | None


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Column(Contract):
    name: Name
    dtype: Literal['number', 'label', 'boolean']
    meaning: Annotated[str, Field(min_length=1, max_length=600, pattern=r'\S')]


class Table(Contract):
    columns: list[Column] = Field(min_length=1, max_length=INPUT_LIMITS['max_columns_per_table'])
    rows: list[dict[str, Cell]] = Field(max_length=INPUT_LIMITS['max_rows_per_table'])

    @model_validator(mode='after')
    def typed_rows(self):
        names = {column.name for column in self.columns}
        if len(names) != len(self.columns):
            raise ValueError('table column names must be distinct')
        for row in self.rows:
            if set(row) != names:
                raise ValueError('each row must match its declared columns')
            for column in self.columns:
                value = row[column.name]
                if value is None:
                    continue
                if column.dtype == 'number':
                    try:
                        valid = type(value) in (int, float) and math.isfinite(value)
                        if valid and type(value) is int:
                            valid = int(float(value)) == value
                    except OverflowError:
                        valid = False
                elif column.dtype == 'boolean':
                    valid = type(value) is bool
                else:
                    valid = isinstance(value, str) and bool(value.strip()) and re.fullmatch(r'[\w .:+-]{1,128}', value) is not None
                if not valid:
                    raise ValueError('cell does not match its declared synthetic type')
        return self


class Step(Contract):
    id: Name
    operation: Name
    operator_version: Annotated[str, Field(pattern=r'^[A-Za-z0-9_.-]{1,40}$')]
    inputs: list[Name] = Field(min_length=1, max_length=4)
    parameters: dict[str, JsonValue]


class Comparison(Contract):
    mode: Literal['exact', 'numeric']
    rtol: Annotated[FiniteFloat, Field(ge=0)]
    atol: Annotated[FiniteFloat, Field(ge=0)]

    @model_validator(mode='after')
    def exact_tolerance(self):
        if self.mode == 'exact' and (self.rtol != 0 or self.atol != 0):
            raise ValueError('exact comparison cannot use numeric tolerances')
        return self


class Expectation(Contract):
    table: Table
    keys: list[Name]
    order: Literal['row', 'keys']
    comparison: Comparison

    @model_validator(mode='after')
    def comparison_keys(self):
        if len(self.keys) != len(set(self.keys)) or set(self.keys) - {column.name for column in self.table.columns}:
            raise ValueError('comparison keys must be distinct declared columns')
        if self.order == 'keys' and not self.keys:
            raise ValueError('key alignment needs explicit keys')
        return self


class PrototypeSpec(Contract):
    purpose: Text
    decision_use: Text
    parent_prototype: Annotated[str, Field(pattern=r'^prototype:[a-f0-9]{64}$')] | None
    revision_reason: Text
    tables: dict[Name, Table] = Field(min_length=1, max_length=INPUT_LIMITS['max_tables'])
    steps: list[Step] = Field(min_length=1, max_length=INPUT_LIMITS['max_steps'])
    output: Name
    expectation: Expectation

    @model_validator(mode='after')
    def ordered_references(self):
        known = set(self.tables)
        for step in self.steps:
            if step.id in known or set(step.inputs) - known:
                raise ValueError('steps require unique names and previously defined inputs')
            known.add(step.id)
        if self.output not in known:
            raise ValueError('output must identify a declared table or step')
        return self


Arithmetic = table_program.Arithmetic
Aggregation = table_program.Aggregation
JoinColumn = table_program.JoinColumn
PrototypeError = table_program.ProgramError


class GroupAggregate(table_program.GroupAggregate):
    aggregations: list[Aggregation] = Field(min_length=1, max_length=INPUT_LIMITS['max_columns_per_table'])


class KeyedJoin(table_program.KeyedJoin):
    keys: list[Name] = Field(min_length=1, max_length=INPUT_LIMITS['max_columns_per_table'],
        description='Matching column names in the left and right inputs, with identical declared types.')
    right_columns: list[JoinColumn] = Field(min_length=1, max_length=INPUT_LIMITS['max_columns_per_table'])


class TableQuery(table_program.TableQuery):
    columns: list[Column] = Field(min_length=1, max_length=INPUT_LIMITS['max_columns_per_table'])


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _seal(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def synthetic_budget():
    return table_program.Budget(max_rows=INPUT_LIMITS['max_rows_per_table'],
        max_columns=INPUT_LIMITS['max_columns_per_table'], max_tables=INPUT_LIMITS['max_tables'],
        max_steps=INPUT_LIMITS['max_steps'], max_input_bytes=INPUT_LIMITS['max_input_bytes'],
        max_output_bytes=INPUT_LIMITS['max_output_bytes'], sql_vm_steps=200000)


_OPERATORS = {
    'column_arithmetic': (Arithmetic, table_program._arithmetic, 1),
    'group_aggregate': (GroupAggregate, table_program._aggregate, 1),
    'group_trailing_window': (prototype_window.GroupTrailingWindow, table_program.grouped_trailing_window, 1),
    'keyed_join': (KeyedJoin, table_program._join, 2),
    'table_query': (TableQuery, table_program._table_query, None),
}
_QUERY_FUNCTIONS = table_program._QUERY_FUNCTIONS
_FORBIDDEN_PARAMETERS = {'path', 'paths', 'file', 'filename', 'snapshot', 'source_ref', 'result_ref', 'url', 'uri',
                         'code', 'script', 'python', 'expression', 'module', 'callable', 'command', 'shell', 'function'}


def _check_parameter_values(value, path):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in _FORBIDDEN_PARAMETERS or key.startswith('__'):
                raise PrototypeError('external_or_code_parameter', path)
            _check_parameter_values(child, path)
    elif isinstance(value, list):
        for child in value:
            _check_parameter_values(child, path)
    elif isinstance(value, str) and re.search(r'(?i)(?:^[a-z]:[\\/]|^[/\\]|[a-z][a-z0-9+.-]*://)', value):
        raise PrototypeError('external_or_code_parameter', path)


def _input_resources(raw):
    try:
        size = len(_canonical(raw).encode())
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise PrototypeError('invalid_json') from None
    if size > INPUT_LIMITS['max_input_bytes']:
        raise PrototypeError('resource_input_bytes', resource=True)
    if not isinstance(raw, dict):
        return
    tables = raw.get('tables')
    checked_tables = []
    if isinstance(tables, dict):
        if len(tables) > INPUT_LIMITS['max_tables']:
            raise PrototypeError('resource_tables', ['tables'], resource=True)
        checked_tables.extend((['tables'], table) for table in tables.values())
    expectation = raw.get('expectation')
    if isinstance(expectation, dict):
        checked_tables.append((['expectation', 'table'], expectation.get('table')))
    for location, table in checked_tables:
        if isinstance(table, dict):
            for key, limit in (('columns', 'max_columns_per_table'), ('rows', 'max_rows_per_table')):
                if isinstance(table.get(key), list) and len(table[key]) > INPUT_LIMITS[limit]:
                    raise PrototypeError('resource_table_shape', [*location, key], resource=True)
    if isinstance(raw.get('steps'), list) and len(raw['steps']) > INPUT_LIMITS['max_steps']:
        raise PrototypeError('resource_steps', ['steps'], resource=True)


def _inline_spec(raw):
    raw = raw.model_dump(mode='json') if isinstance(raw, PrototypeSpec) else raw
    _input_resources(raw)
    spec = PrototypeSpec.model_validate(raw)
    for index, step in enumerate(spec.steps):
        _check_parameter_values(step.parameters, ['steps', index, 'parameters'])
    return spec


def validate(raw):
    """Validate caller-owned inline inputs, without executing any table operation."""
    spec = _inline_spec(raw)
    for index, step in enumerate(spec.steps):
        if step.operation in _OPERATORS and step.operator_version == '1':
            model, _, input_count = _OPERATORS[step.operation]
            if input_count is not None and len(step.inputs) != input_count:
                code = 'single_table_input_required' if input_count == 1 else 'two_table_inputs_required'
                raise PrototypeError(code, ['steps', index, 'inputs'])
            try:
                model.model_validate(step.parameters)
            except ValidationError as error:
                raise PrototypeError('invalid_operator_parameters', ['steps', index, 'parameters']) from error
    return spec


def _identity_table(table):
    value = table.model_dump()
    for row in value['rows']:
        for column in table.columns:
            if column.dtype == 'number' and row[column.name] is not None:
                row[column.name] = float(row[column.name])
    return value


def _fingerprints(spec, runtime):
    kernel = dict(tables={name: _identity_table(table) for name, table in spec.tables.items()},
                  steps=[step.model_dump() for step in spec.steps], output=spec.output,
                  **runtime)
    expectation = spec.expectation.model_dump()
    expectation['table'] = _identity_table(spec.expectation.table)
    kernel_fingerprint, expectation_hash = _seal(kernel), _seal(expectation)
    return dict(kernel_fingerprint=kernel_fingerprint, expectation_hash=expectation_hash,
                prototype_hash=_seal([kernel_fingerprint, expectation_hash, spec.parent_prototype]),
                **runtime)


def identity(raw):
    spec = validate(raw)
    operators = {step.operation: '1' for step in spec.steps if step.operation in _OPERATORS and step.operator_version == '1'}
    files = [Path(__file__), Path(table_program.__file__)]
    if 'group_trailing_window' in operators:
        files.append(Path(prototype_window.__file__))
    code = _seal({path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in files})
    dependencies = {name: version(name) for name in ('pydantic', 'pandas', 'numpy')}
    if 'table_query' in operators:
        dependencies['sqlite'] = sqlite3.sqlite_version
    return _fingerprints(spec, dict(executor_version=EXECUTOR_VERSION, code_fingerprint=code,
        operator_versions=operators, dependency_versions=dependencies))


def require_original_identity(raw, stored):
    """Rebuild the archived identity from its original runtime and exact input."""
    spec = _inline_spec(raw)
    fields = ('executor_version', 'code_fingerprint', 'operator_versions', 'dependency_versions')
    if not isinstance(stored, dict) or any(key not in stored for key in fields):
        raise ValueError('prototype original runtime identity missing')
    runtime = {key: stored[key] for key in fields}
    operators = runtime['operator_versions']
    dependencies = runtime['dependency_versions']
    releases = {(step.operation, step.operator_version) for step in spec.steps}
    dependency_names = {'pydantic', 'pandas', 'numpy'}
    if isinstance(operators, dict) and 'table_query' in operators:
        dependency_names.add('sqlite')
    if (runtime['executor_version'] != EXECUTOR_VERSION
            or not isinstance(runtime['code_fingerprint'], str)
            or not re.fullmatch(r'[a-f0-9]{64}', runtime['code_fingerprint'])
            or not isinstance(operators, dict)
            or any(not isinstance(release, str) or (name, release) not in releases for name, release in operators.items())
            or not isinstance(dependencies, dict) or set(dependencies) != dependency_names
            or any(not isinstance(release, str) or not release for release in dependencies.values())):
        raise ValueError('prototype original runtime identity mismatch')
    expected = _fingerprints(spec, runtime)
    if any(stored.get(key) != value for key, value in expected.items()):
        raise ValueError('prototype original input identity mismatch')
    return spec, expected


def _outcome(status, *, spec=None, actual=None, differences=None, errors=None, difference_count=0, retained=None,
             proven_identity=None):
    fingerprints = proven_identity
    if fingerprints is None:
        fingerprints = identity(spec) if spec is not None else dict(
            kernel_fingerprint=None, expectation_hash=None, prototype_hash=None, executor_version=EXECUTOR_VERSION,
            code_fingerprint=None, operator_versions={}, dependency_versions={})
    result = dict(status=status, **fingerprints,
                actual_output=actual, differences=differences or [], difference_count=difference_count,
                differences_truncated=difference_count > MAX_DIFFERENCES, safe_errors=errors or [], retained_design=retained,
                sample_scope='synthetic_only', formal_execution_authorized=False)
    if len(_canonical(result).encode()) > MAX_RECEIPT_BYTES:
        result.update(status='resource_exceeded', actual_output=None, differences=[], difference_count=0,
                      differences_truncated=False, retained_design=None, safe_errors=[dict(path=[], code='resource_receipt_bytes')])
    return result


def _safe_errors(error):
    if isinstance(error, PrototypeError):
        return [dict(path=error.path, code=error.code)]
    fields = set()
    def visit(value):
        if isinstance(value, dict):
            fields.update(value.get('properties', {}))
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(PrototypeSpec.model_json_schema())
    if isinstance(error, ValidationError):
        return [dict(path=[item if type(item) is int or item in fields else 'unknown_field' for item in issue['loc']],
                     code='schema_validation') for issue in error.errors(include_input=False, include_url=False)[:MAX_DIFFERENCES]]
    return [dict(path=[], code='operation_failed')]


def _failure(error, spec=None):
    status = 'resource_exceeded' if isinstance(error, PrototypeError) and error.resource else ('invalid_spec' if spec is None else 'failed')
    return _outcome(status, spec=spec, errors=_safe_errors(error))


def _aligned(table, keys, order):
    rows = table.rows
    types = {column.name: column.dtype for column in table.columns}
    def normalized(row):
        return [float(row[key]) if row[key] is not None and types[key] == 'number' else row[key] for key in keys]
    if keys:
        values = [_canonical(normalized(row)) for row in rows]
        if len(values) != len(set(values)):
            raise PrototypeError('duplicate_comparison_keys')
    if order == 'keys':
        return sorted(rows, key=lambda row: tuple((value is not None, value) for value in normalized(row)))
    return rows


def compare_output(raw, actual_output, *, original_identity=None):
    """Compare a validated output; the caller must prove any cached kernel identity."""
    try:
        spec, proven = (require_original_identity(raw, original_identity) if original_identity is not None
                        else (validate(raw), None))
        actual = Table.model_validate(actual_output)
        expected = spec.expectation.table
        expectation = spec.expectation
        differences, count = [], 0
        def difference(value):
            nonlocal count
            count += 1
            if len(differences) < MAX_DIFFERENCES:
                differences.append(value)
        types = {column.name: column.dtype for column in actual.columns}
        expected_types = {column.name: column.dtype for column in expected.columns}
        if types != expected_types:
            difference(dict(kind='columns', expected=expected_types, actual=types))
        else:
            expected_rows = _aligned(expected, expectation.keys, expectation.order)
            actual_rows = _aligned(actual, expectation.keys, expectation.order)
            if len(expected_rows) != len(actual_rows):
                difference(dict(kind='row_count', expected=len(expected_rows), actual=len(actual_rows)))
            for index, (before, after) in enumerate(zip(expected_rows, actual_rows)):
                for name, dtype in types.items():
                    left, right = before[name], after[name]
                    if left is None or right is None:
                        equal = left is right
                    elif dtype == 'number' and expectation.comparison.mode == 'numeric':
                        equal = bool(np.isclose(right, left, rtol=expectation.comparison.rtol, atol=expectation.comparison.atol))
                    else:
                        equal = left == right
                    if not equal:
                        difference(dict(kind='cell', row=index, column=name, expected=left, actual=right))
        payload = dict(actual_output=actual.model_dump(), differences=differences)
        if len(_canonical(payload).encode()) > INPUT_LIMITS['max_output_bytes']:
            raise PrototypeError('resource_output_bytes', resource=True)
        return _outcome('mismatched' if count else 'matched', spec=spec, actual=payload['actual_output'],
                        differences=differences, difference_count=count, proven_identity=proven)
    except (ValidationError, PrototypeError) as error:
        return _failure(error)


def evaluate(raw):
    """Run only current registered handlers on the caller's inline synthetic tables."""
    try:
        spec = validate(raw)
    except (ValidationError, PrototypeError) as error:
        return _failure(error)
    unsupported = [dict(path=['steps', index, 'operation'], code='unsupported_operation') for index, step in enumerate(spec.steps)
                   if step.operation not in _OPERATORS or step.operator_version != '1']
    if unsupported:
        return _outcome('unsupported_operation', spec=spec, errors=unsupported, retained=spec.model_dump())
    try:
        program = dict(inputs=list(spec.tables), steps=[step.model_dump() for step in spec.steps], output=spec.output)
        result = table_program.execute(program, {name: table.model_dump() for name, table in spec.tables.items()},
                                       budget=synthetic_budget())
        return compare_output(spec, result['table'])
    except (ValidationError, PrototypeError, TypeError, ValueError, OverflowError) as error:
        return _failure(error, spec)


def supported_operations():
    return {(name, '1') for name in _OPERATORS}


def capabilities():
    return dict(version=EXECUTOR_VERSION, input_schema=PrototypeSpec.model_json_schema(),
                operators=[dict(operation=name, version='1', input_schema=model.model_json_schema(), output_kind='synthetic_table',
                                input_count=count) for name, (model, _, count) in _OPERATORS.items()], limits=dict(INPUT_LIMITS),
                task_tool_versions=True, max_receipt_bytes=MAX_RECEIPT_BYTES, llm_call_limit=None, sample_scope='synthetic_only',
                formal_execution_authorized=False,
                semantics=dict(aggregate_missing_drop='Metric nulls are excluded independently; count_rows includes all group rows.',
                    numbers='Finite binary64 values; integer inputs must be exactly representable as binary64.',
                    aggregate_order='First-seen groups; null grouping keys require include.', empty_sum_mean='null',
                    join='Inputs are left then right. Preserve left order. Join keys cannot be null. An unmatched left row has null right fields.',
                    table_query='One read-only SQLite query over inputs named input_1 through input_4 in step order. '
                        'Declare result columns in SELECT order. Use ORDER BY when row order matters. '
                        'Allowed functions: ' + ', '.join(sorted(_QUERY_FUNCTIONS)) + '.',
                    comparison='Column names/types and cell values; meaning prose is not a numeric oracle.',
                    resources='Per synthetic sample structure/output only; worker time and memory limits are separate.'))
