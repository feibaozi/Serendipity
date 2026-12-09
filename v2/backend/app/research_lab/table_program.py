"""Shared declared table operations; callers supply data and explicit resource budgets."""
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
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue, model_validator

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
    columns: list[Column] = Field(min_length=1)
    rows: list[dict[str, Cell]] = Field()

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
                    valid = isinstance(value, str)
                if not valid:
                    raise ValueError('cell does not match its declared type')
        return self


class Step(Contract):
    id: Name
    operation: Name
    operator_version: Annotated[str, Field(pattern=r'^[A-Za-z0-9_.-]{1,40}$')]
    inputs: list[Name] = Field(min_length=1)
    parameters: dict[str, JsonValue]


class Arithmetic(Contract):
    left: Name
    right: Name
    math: Literal['subtract', 'divide']
    output_column: Name
    missing: Literal['error', 'propagate']
    zero_division: Literal['error', 'null'] | None

    @model_validator(mode='after')
    def division_policy(self):
        if (self.math == 'divide') != (self.zero_division is not None):
            raise ValueError('only division requires an explicit zero policy')
        return self


class Aggregation(Contract):
    stat: Literal['count_rows', 'count_valid', 'sum', 'mean']
    column: Name | None
    output_column: Name

    @model_validator(mode='after')
    def selected_column(self):
        if (self.stat == 'count_rows') != (self.column is None):
            raise ValueError('row count has no value column; other statistics require one')
        return self


class GroupAggregate(Contract):
    by: list[Name]
    aggregations: list[Aggregation] = Field(min_length=1)
    missing: Literal['error', 'drop']
    null_keys: Literal['error', 'include']

    @model_validator(mode='after')
    def distinct_outputs(self):
        outputs = [item.output_column for item in self.aggregations]
        if len(self.by) != len(set(self.by)) or len(self.by + outputs) != len(set(self.by + outputs)):
            raise ValueError('group keys and output columns must be distinct')
        return self


class JoinColumn(Contract):
    source: Name
    output: Name


class KeyedJoin(Contract):
    keys: list[Name] = Field(min_length=1,
        description='Matching column names in the left and right inputs, with identical declared types.')
    mode: Literal['inner', 'left']
    cardinality: Literal['one_to_one', 'many_to_one']
    right_columns: list[JoinColumn] = Field(min_length=1)

    @model_validator(mode='after')
    def distinct_names(self):
        if len(set(self.keys)) != len(self.keys):
            raise ValueError('join keys must be distinct')
        if len({column.output for column in self.right_columns}) != len(self.right_columns):
            raise ValueError('join output names must be distinct')
        return self


class ProgramError(ValueError):
    def __init__(self, code, path=(), *, resource=False):
        super().__init__(code)
        self.code, self.path, self.resource = code, list(path), resource


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _seal(value):
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _native(value):
    if pd.isna(value):
        return None
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    return value


def _frame(table):
    frame = pd.DataFrame(table.rows, columns=[column.name for column in table.columns])
    for column in table.columns:
        frame[column.name] = pd.array(frame[column.name], dtype={'number': 'Float64', 'label': 'string', 'boolean': 'boolean'}[column.dtype])
    return frame


def _table(frame, columns, *, budget):
    if len(columns) > budget.max_columns or len(frame) > budget.max_rows:
        raise ProgramError('resource_table_shape', resource=True)
    rows = [{column.name: _native(value) for column, value in zip(columns, values)}
            for values in frame.itertuples(index=False, name=None)]
    if any(column.dtype == 'number' and row[column.name] is not None and not math.isfinite(row[column.name])
           for row in rows for column in columns):
        raise ProgramError('non_finite_result')
    return Table.model_validate(dict(columns=[column.model_dump() for column in columns], rows=rows))


def _arithmetic(table, params, *, budget):
    columns = {column.name: column for column in table.columns}
    if params.left not in columns or params.right not in columns:
        raise ProgramError('unknown_column')
    if columns[params.left].dtype != 'number' or columns[params.right].dtype != 'number':
        raise ProgramError('numeric_columns_required')
    if params.output_column in columns:
        raise ProgramError('output_column_already_exists')
    frame = _frame(table)
    left, right = frame[params.left], frame[params.right]
    if params.missing == 'error' and (left.isna().any() or right.isna().any()):
        raise ProgramError('missing_value')
    if params.math == 'divide' and right.eq(0).any():
        if params.zero_division == 'error':
            raise ProgramError('division_by_zero')
        right = right.mask(right.eq(0))
    with np.errstate(divide='ignore', invalid='ignore', over='ignore'):
        frame[params.output_column] = left - right if params.math == 'subtract' else left / right
    output = Column(name=params.output_column, dtype='number', meaning=f'{params.math}({params.left},{params.right})')
    return _table(frame, [*table.columns, output], budget=budget)


def _aggregate(table, params, *, budget):
    columns = {column.name: column for column in table.columns}
    needed = set(params.by) | {item.column for item in params.aggregations if item.column is not None}
    if needed - set(columns):
        raise ProgramError('unknown_column')
    if any(item.stat in ('sum', 'mean') and columns[item.column].dtype != 'number' for item in params.aggregations):
        raise ProgramError('numeric_columns_required')
    frame = _frame(table)
    if params.null_keys == 'error' and params.by and frame[params.by].isna().any().any():
        raise ProgramError('null_group_key')
    targets = [item.column for item in params.aggregations if item.column is not None]
    if params.missing == 'error' and targets and frame[targets].isna().any().any():
        raise ProgramError('missing_value')
    groups = frame.groupby(params.by, sort=False, dropna=False, observed=True) if params.by else [((), frame)]
    rows = []
    for keys, group in groups:
        keys = keys if isinstance(keys, tuple) else (keys,)
        row = {key: _native(value) for key, value in zip(params.by, keys)}
        for item in params.aggregations:
            if item.stat == 'count_rows':
                value = len(group)
            else:
                series = group[item.column]
                if item.stat == 'count_valid':
                    value = series.count()
                elif item.stat == 'sum':
                    value = series.sum(min_count=1)
                else:
                    value = series.mean()
            row[item.output_column] = _native(value)
        rows.append(row)
    outputs = [columns[name] for name in params.by] + [Column(name=item.output_column, dtype='number',
               meaning=f'{item.stat}({item.column or "rows"})') for item in params.aggregations]
    return _table(pd.DataFrame(rows, columns=[column.name for column in outputs]), outputs, budget=budget)


def _join(left, right, params, *, budget):
    left_columns = {column.name: column for column in left.columns}
    right_columns = {column.name: column for column in right.columns}
    for key in params.keys:
        if key not in left_columns or key not in right_columns:
            raise ProgramError('unknown_column', ['keys'])
        if left_columns[key].dtype != right_columns[key].dtype:
            raise ProgramError('incompatible_join_key_type', ['keys'])

    output_columns = list(left.columns)
    for column in params.right_columns:
        if column.source not in right_columns:
            raise ProgramError('unknown_column', ['right_columns'])
        if column.output in left_columns:
            raise ProgramError('join_output_conflict', ['right_columns'])
        output_columns.append(right_columns[column.source].model_copy(update={'name': column.output}))
    if len(output_columns) > budget.max_columns:
        raise ProgramError('resource_table_shape', resource=True)

    right_index = {}
    for row in right.rows:
        key = tuple(row[name] for name in params.keys)
        if None in key:
            raise ProgramError('null_join_key', ['keys'])
        if key in right_index:
            raise ProgramError('duplicate_right_join_key', ['cardinality'])
        right_index[key] = row
    seen_left = set()
    rows = []
    for row in left.rows:
        key = tuple(row[name] for name in params.keys)
        if None in key:
            raise ProgramError('null_join_key', ['keys'])
        if params.cardinality == 'one_to_one':
            if key in seen_left:
                raise ProgramError('duplicate_left_join_key', ['cardinality'])
            seen_left.add(key)
        match = right_index.get(key)
        if match is not None or params.mode == 'left':
            right_values = {column.output: match[column.source] if match is not None else None
                            for column in params.right_columns}
            rows.append(row | right_values)
    return Table(columns=output_columns, rows=rows)


class TableQuery(Contract):
    query: Annotated[str, Field(min_length=1, max_length=8192)]
    columns: list[Column] = Field(min_length=1)


_QUERY_FUNCTIONS = frozenset({
    'abs', 'avg', 'coalesce', 'count', 'cume_dist', 'dense_rank', 'first_value',
    'lag', 'last_value', 'lead', 'length', 'lower', 'max', 'min', 'nth_value',
    'ntile', 'nullif', 'percent_rank', 'rank', 'round', 'row_number', 'sum', 'upper',
})


def _table_query(*args, budget):
    """Evaluate a single query over fresh, in-memory synthetic tables."""
    *tables, params = args
    names = {f'input_{index}': table for index, table in enumerate(tables, 1)}

    def authorize(action, subject, member, schema, source):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and subject in names and schema in ('main', None) and source is None:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and member in _QUERY_FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    with closing(sqlite3.connect(':memory:', cached_statements=0)) as db:
        try:
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA trusted_schema=OFF')
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, budget.max_input_bytes)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 8192)
            for name, table in names.items():
                columns = [column.name for column in table.columns]
                identifiers = ', '.join(f'"{column}"' for column in columns)
                db.execute(f'CREATE TABLE {name} ({identifiers})')
                placeholders = ', '.join('?' for _ in columns)
                numeric = {column.name for column in table.columns if column.dtype == 'number'}
                rows = ([float(row[name]) if name in numeric and row[name] is not None else row[name]
                         for name in columns] for row in table.rows)
                db.executemany(f'INSERT INTO {name} VALUES ({placeholders})', rows)
            db.execute('PRAGMA query_only=ON')
            db.set_authorizer(authorize)
            remaining = budget.sql_vm_steps
            interval = min(1000, remaining)

            def progress():
                nonlocal remaining
                remaining -= interval
                return int(remaining <= 0)

            db.set_progress_handler(progress, interval)
            cursor = db.execute(params.query)
            columns = [column.name for column in params.columns]
            if [item[0] for item in cursor.description or ()] != columns:
                raise ProgramError('query_output_columns', ['columns'])
            limit = budget.max_rows
            rows = cursor.fetchmany(limit + 1)
            if len(rows) > limit:
                raise ProgramError('resource_table_shape', ['query'], resource=True)
            output = []
            for row in rows:
                output.append({column.name: bool(value) if column.dtype == 'boolean' and type(value) is int
                               and value in (0, 1) else value
                               for column, value in zip(params.columns, row)})
            return Table(columns=params.columns, rows=output)
        except sqlite3.DatabaseError as error:
            code = getattr(error, 'sqlite_errorcode', None)
            if code in (sqlite3.SQLITE_INTERRUPT, sqlite3.SQLITE_TOOBIG):
                raise ProgramError('resource_query', ['query'], resource=True) from None
            message = str(error)
            if code == sqlite3.SQLITE_AUTH or 'not authorized' in message or 'prohibited' in message:
                raise ProgramError('query_operation_not_allowed', ['query']) from None
            raise ProgramError('invalid_table_query', ['query']) from None


class GroupTrailingWindow(Contract):
    by: list[Name] = Field( description="Group keys; an empty list uses one group.")
    order_by: Name = Field(description="Unique ascending order within each group; numeric or label.")
    column: Name = Field(description="Numeric values to reduce.")
    stat: Literal["mean", "sum", "min", "max", "quantile"]
    window: int = Field(ge=1, description="Number of rows in the trailing window.")
    min_periods: int = Field(ge=1, description="Minimum non-null values for a result.")
    include_current: bool
    missing: Literal["error", "drop"] = Field(
        description="Drop omits null values within the fixed row window, without extending it.")
    output_column: Name
    probability: FiniteFloat | None = Field(default=None, ge=0, le=1)
    interpolation: Literal["linear", "lower", "higher", "midpoint", "nearest"] | None = None

    @model_validator(mode="after")
    def validate_window(self):
        if len(self.by) != len(set(self.by)) or self.order_by in self.by:
            raise ValueError("group keys and order column must be distinct")
        if self.min_periods > self.window:
            raise ValueError("minimum periods cannot exceed window rows")
        if self.stat == "quantile":
            if self.probability is None or self.interpolation is None:
                raise ValueError("quantile needs explicit probability and interpolation")
        elif self.probability is not None or self.interpolation is not None:
            raise ValueError("probability and interpolation only apply to quantile")
        return self


def grouped_trailing_window(table, params, *, budget):

    columns = {column.name: column for column in table.columns}
    keys = [*params.by, params.order_by]
    if set(keys + [params.column]) - columns.keys():
        raise ProgramError("unknown_column")
    if columns[params.column].dtype != "number":
        raise ProgramError("numeric_columns_required")
    if columns[params.order_by].dtype not in ("number", "label"):
        raise ProgramError("order_column_type")
    if params.output_column in columns:
        raise ProgramError("output_column_already_exists")

    frame = _frame(table)
    if params.by and frame[params.by].isna().any().any():
        raise ProgramError("null_group_key")
    if frame[params.order_by].isna().any():
        raise ProgramError("null_order_key")
    if frame.duplicated(subset=keys).any():
        raise ProgramError("duplicate_window_order")
    if params.missing == "error" and frame[params.column].isna().any():
        raise ProgramError("missing_value")

    ordered = frame.sort_values(params.order_by, kind="stable")
    groups = ordered.groupby(params.by, sort=False, observed=True) if params.by else [(None, ordered)]
    result = pd.Series(index=frame.index, dtype="float64")
    for _, group in groups:
        values = group[params.column].astype("float64")
        if not params.include_current:
            values = values.shift()
        rolling = values.rolling(params.window, min_periods=params.min_periods)
        if params.stat == "quantile":
            reduced = rolling.quantile(params.probability, interpolation=params.interpolation)
        else:
            reduced = rolling.agg(params.stat)
        sufficient = values.rolling(params.window, min_periods=1).count().ge(params.min_periods)
        if (sufficient & reduced.isna()).any():
            raise ProgramError("non_finite_result")
        result.loc[reduced.index] = reduced

    frame[params.output_column] = result
    output = Column(name=params.output_column, dtype="number", meaning=f"trailing {params.stat}({params.column})")
    return _table(frame, [*table.columns, output], budget=budget)


_OPERATORS = {
    'column_arithmetic': (Arithmetic, _arithmetic, 1),
    'group_aggregate': (GroupAggregate, _aggregate, 1),
    'group_trailing_window': (GroupTrailingWindow, grouped_trailing_window, 1),
    'keyed_join': (KeyedJoin, _join, 2),
    'table_query': (TableQuery, _table_query, None),
}
_FORBIDDEN_PARAMETERS = {'path', 'paths', 'file', 'filename', 'snapshot', 'source_ref', 'result_ref', 'url', 'uri',
                         'code', 'script', 'python', 'expression', 'module', 'callable', 'command', 'shell', 'function'}


def _check_parameter_values(value, path):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in _FORBIDDEN_PARAMETERS or key.startswith('__'):
                raise ProgramError('external_or_code_parameter', path)
            _check_parameter_values(child, path)
    elif isinstance(value, list):
        for child in value:
            _check_parameter_values(child, path)
    elif isinstance(value, str) and re.search(r'(?i)(?:^[a-z]:[\\/]|^[/\\]|[a-z][a-z0-9+.-]*://)', value):
        raise ProgramError('external_or_code_parameter', path)



class Budget(Contract):
    max_rows: int = Field(ge=1)
    max_columns: int = Field(ge=1)
    max_tables: int = Field(ge=1)
    max_steps: int = Field(ge=1)
    max_input_bytes: int = Field(ge=1)
    max_output_bytes: int = Field(ge=1)
    sql_vm_steps: int = Field(ge=1)


class Program(Contract):
    inputs: list[Name] = Field(min_length=1)
    steps: list[Step] = Field(min_length=1)
    output: Name

    @model_validator(mode='after')
    def graph(self):
        known=set(self.inputs)
        if len(known)!=len(self.inputs):
            raise ValueError('input names must be distinct')
        for step in self.steps:
            if step.id in known or set(step.inputs)-known:
                raise ValueError('steps require unique names and previously defined inputs')
            known.add(step.id)
        if self.output not in known:
            raise ValueError('output must identify a declared table or step')
        return self


def validate_program(raw):
    value=Program.model_validate(raw)
    for index,step in enumerate(value.steps):
        if step.operation not in _OPERATORS or step.operator_version!='1':
            raise ProgramError('unsupported_operation',['steps',index,'operation'])
        model,_,count=_OPERATORS[step.operation]
        if count is not None and len(step.inputs)!=count:
            raise ProgramError('invalid_input_count',['steps',index,'inputs'])
        _check_parameter_values(step.parameters,['steps',index,'parameters'])
        model.model_validate(step.parameters)
    return value


def _check_table(table,budget):
    if len(table.rows)>budget.max_rows or len(table.columns)>budget.max_columns:
        raise ProgramError('resource_table_shape',resource=True)


def execute(program,tables,*,budget):
    budget=Budget.model_validate(budget)
    program=validate_program(program)
    if set(tables)!=set(program.inputs):
        raise ProgramError('input_mapping')
    if len(tables)>budget.max_tables or len(program.steps)>budget.max_steps:
        raise ProgramError('resource_program_shape',resource=True)
    if len(_canonical({key:value.model_dump() if isinstance(value,Table) else value for key,value in tables.items()}).encode())>budget.max_input_bytes:
        raise ProgramError('resource_input_bytes',resource=True)
    values={key:Table.model_validate(value) for key,value in tables.items()}
    for value in values.values():_check_table(value,budget)
    manifest=[]
    for index,step in enumerate(program.steps):
        model,handler,_=_OPERATORS[step.operation]
        try:
            value=handler(*(values[name] for name in step.inputs),model.model_validate(step.parameters),budget=budget)
            _check_table(value,budget)
        except ProgramError as error:
            error.path=['steps',index,'parameters',*error.path]
            raise
        if len(_canonical(value.model_dump()).encode())>budget.max_output_bytes:
            raise ProgramError('resource_output_bytes',['steps',index],resource=True)
        values[step.id]=value
        manifest.append(dict(id=step.id,operation=step.operation,operator_version=step.operator_version,
                             rows=len(value.rows),columns=len(value.columns)))
    return dict(output=program.output,table=values[program.output].model_dump(),steps=manifest)


def supported_operations():
    return {(name,'1') for name in _OPERATORS}


def runtime_identity(program):
    value=validate_program(program)
    dependencies={name:version(name) for name in ('pydantic','pandas','numpy')}
    if any(step.operation=='table_query' for step in value.steps):dependencies['sqlite']=sqlite3.sqlite_version
    return dict(operator_versions={step.operation:step.operator_version for step in value.steps},
                code_fingerprint=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),dependency_versions=dependencies)
