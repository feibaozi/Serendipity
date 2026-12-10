from copy import deepcopy
import json

import pytest

from app.research_lab import prototype, task_experiment
from test_synthetic_table_query import query_spec


def example():
    raw = query_spec('SELECT sum("left") AS position FROM input_1')
    definition = dict(name='sum_left', inputs=list(raw['tables']), steps=raw.pop('steps'), output=raw.pop('output'))
    return definition, raw


def test_same_saved_version_runs_new_samples_after_journal_round_trip():
    definition, sample = example()
    artifact = task_experiment.define('work', 'method', definition)
    reloaded = json.loads(json.dumps(artifact))

    first_spec = task_experiment.prepare('work', 'method', reloaded, sample)
    assert prototype.evaluate(first_spec)['status'] == 'mismatched'

    sample['tables']['sample']['rows'] = [dict(left=8, right=0)]
    sample['expectation']['table']['rows'] = [dict(position=8)]
    second_spec = task_experiment.prepare('work', 'method', reloaded, sample)
    result = prototype.evaluate(second_spec)
    assert result['status'] == 'matched', result
    assert result['actual_output']['rows'] == [dict(position=8)]
    assert first_spec.steps == second_spec.steps
    assert artifact == reloaded == task_experiment.define('work', 'method', definition)


def test_revised_recipe_keeps_prior_version():
    definition, sample = example()
    first = task_experiment.define('work', 'method', definition)
    definition['steps'][0]['parameters']['query'] = 'SELECT count(*) AS position FROM input_1'
    definition['parent_version'] = first['version']
    second = task_experiment.define('work', 'method', definition, parent=first)
    assert first['version'] != second['version']
    assert second['definition']['parent_version'] == first['version']
    first_spec = task_experiment.prepare('work', 'method', first, sample)
    second_spec = task_experiment.prepare('work', 'method', second, sample)
    assert prototype.evaluate(first_spec)['actual_output']['rows'] == [dict(position=4)]
    assert prototype.evaluate(second_spec)['actual_output']['rows'] == [dict(position=2)]


def test_artifact_cannot_be_substituted_or_revised_across_owners():
    definition, sample = example()
    first = task_experiment.define('work', 'method', definition)
    for wrong_scope in [('other', 'method'), ('work', 'another_method')]:
        with pytest.raises(ValueError, match='different task or author'):
            task_experiment.prepare(*wrong_scope, first, sample)
        with pytest.raises(ValueError, match='different task or author'):
            task_experiment.define(*wrong_scope, dict(definition, parent_version=first['version']), parent=first)

    corrupted = deepcopy(first)
    corrupted['definition']['steps'][0]['parameters']['query'] = 'SELECT count(*) AS position FROM input_1'
    with pytest.raises(ValueError, match='saved definition'):
        task_experiment.prepare('work', 'method', corrupted, sample)

    with pytest.raises(ValueError, match='selected version and name'):
        renamed = dict(definition, name='another_tool', parent_version=first['version'])
        task_experiment.define('work', 'method', renamed, parent=first)
    with pytest.raises(ValueError, match='artifact is missing'):
        task_experiment.define('work', 'method', dict(definition, parent_version=first['version']))


def test_recipe_has_an_explicit_input_contract():
    definition, sample = example()
    with pytest.raises(ValueError, match='distinct'):
        task_experiment.define('work', 'method', dict(definition, inputs=['sample', 'sample']))
    with pytest.raises(ValueError, match='previously defined inputs'):
        task_experiment.define('work', 'method', dict(definition, inputs=['wrong']))
    artifact = task_experiment.define('work', 'method', definition)

    sample['tables']['neighbor'] = sample['tables'].pop('sample')
    with pytest.raises(ValueError, match='selected tool input names'):
        task_experiment.prepare('work', 'method', artifact, sample)
