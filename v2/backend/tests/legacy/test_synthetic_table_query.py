import pytest

from app.research_lab import prototype
from test_team_prototype_core import column, spec


def query_spec(query):
    raw = spec()
    columns = [column('position')]
    raw['steps'] = [dict(id='positions', operation='table_query', operator_version='1',
                         inputs=['sample'], parameters=dict(query=query, columns=columns))]
    raw['tables']['sample']['rows'].append(dict(left=1.0, right=0.0))
    raw['output'] = 'positions'
    raw['expectation']['table'] = dict(columns=columns, rows=[dict(position=1), dict(position=2)])
    return raw


def test_authored_window_query_produces_typed_output_and_binds_runtime():
    raw = query_spec('SELECT dense_rank() OVER (ORDER BY "left" DESC) AS position FROM input_1 ORDER BY position')
    result = prototype.evaluate(raw)
    assert result['status'] == 'matched', result
    assert result['actual_output']['rows'] == [dict(position=1), dict(position=2)]
    assert result['formal_execution_authorized'] is False
    assert 'sqlite' in result['dependency_versions']
    prototype.require_original_identity(raw, prototype.identity(raw))


@pytest.mark.parametrize('query', [
    'SELECT name AS position FROM sqlite_master',
    'SELECT load_extension(\'missing\') AS position',
    'SELECT random() AS position',
    'PRAGMA query_only=OFF',
    'DELETE FROM input_1 RETURNING 1 AS position',
    "ATTACH DATABASE 'relative.db' AS external",
    'SELECT 1 AS position; SELECT 2 AS position',
    'WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM t) SELECT x AS position FROM t',
])
def test_query_cannot_escape_synthetic_read_only_input(query):
    result = prototype.evaluate(query_spec(query))
    assert result['status'] == 'failed', result
    assert result['actual_output'] is None


def test_query_bounds_output_even_if_input_is_small():
    raw = query_spec('SELECT 1 AS position FROM input_1 a, input_1 b, input_1 c')
    raw['tables']['sample']['rows'] *= 4
    result = prototype.evaluate(raw)
    assert result['status'] == 'resource_exceeded', result
    assert result['actual_output'] is None


def test_fixed_worker_saves_feedback_and_reuses_query_with_new_inline_rows(tmp_path):
    from app.research_lab import prototype_runner

    raw = query_spec('SELECT sum("left") AS position FROM input_1')
    first_dir = tmp_path / 'first'
    first = prototype_runner.run(first_dir, raw)
    assert first['result']['status'] == 'mismatched', first
    assert first['result']['actual_output']['rows'] == [dict(position=4)]
    assert prototype_runner.read(first_dir, raw) == first

    raw['tables']['sample']['rows'] = [dict(left=8.0, right=0.0)]
    raw['expectation']['table']['rows'] = [dict(position=8)]
    second = prototype_runner.run(tmp_path / 'second', raw)
    assert second['result']['status'] == 'matched', second
    assert second['result']['actual_output']['rows'] == [dict(position=8)]
