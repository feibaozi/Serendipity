"""An actual recorded SDK context grants layout reuse, never different values."""
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import method_harness_transport as protocol, specialist_rounds
from test_method_harness_transport import build


@pytest.fixture
def issued(tmp_path):
    schema = dict(type='object', properties=dict(refs=dict(type='array', items=dict(enum=['a', 'b']))),
                  required=['refs'], additionalProperties=False)
    marker = '\n严格按 JSON Schema 只返回一个 JSON 对象：'
    original = [dict(role='system', content='Frozen instructions' + marker + json.dumps(schema) + '\nFrozen suffix'),
                dict(role='user', content='Exact task inputs')]
    request = build([], step=0, initial_messages=original)
    packet = dict(task_id='task', binding='binding')
    with sqlite3.connect(tmp_path / 'journal.sqlite') as db:
        specialist_rounds.initialize(db)
        protocol.record(db, 'project', 'version', 'chain', packet, dict(op='request', step=0, request=request))
        actual = protocol.require_request(db, 'project', 'version', 'chain', packet, 0)
    rebuilt = deepcopy(original)
    rebuilt[0]['content'] = 'Frozen instructions' + marker + json.dumps(schema, sort_keys=True) + '\nFrozen suffix'
    return actual, rebuilt, packet, schema


def apply(values, **changes):
    actual, rebuilt, packet, schema = values
    args = dict(project='project', version='version', chain='chain', packet=packet, step=0)
    args.update(changes)
    return protocol.issued_schema_layout(rebuilt, actual, **args)


def test_actual_layout_is_restored_without_mutating_original_request(issued):
    actual = deepcopy(issued[0])
    assert apply(issued) == actual['initial_messages']
    assert issued[0] == actual


def test_duplicate_schema_key_is_rejected_even_if_last_value_matches(issued):
    needle = '"enum": ["a", "b"]'
    assert issued[1][0]['content'].count(needle) == 1
    issued[1][0]['content'] = issued[1][0]['content'].replace(needle,
        '"enum": ["foreign"], "enum": ["a", "b"]')
    with pytest.raises(ValueError, match='duplicate'):
        apply(issued)


@pytest.mark.parametrize('change', ['enum', 'text', 'suffix', 'step', 'list_order'])
def test_different_values_text_or_context_cannot_borrow_layout(issued, change):
    if change == 'step':
        with pytest.raises(ValueError):
            apply(issued, step=1)
        return
    if change in ('enum', 'list_order'):
        schema = issued[3]
        schema['properties']['refs']['items']['enum'] = ['other'] if change == 'enum' else ['b', 'a']
        marker = '\n严格按 JSON Schema 只返回一个 JSON 对象：'
        issued[1][0]['content'] = 'Frozen instructions' + marker + json.dumps(schema) + '\nFrozen suffix'
    elif change == 'text':
        issued[1][0]['content'] = issued[1][0]['content'].replace('Frozen instructions', 'Different instructions')
    else:
        issued[1][0]['content'] += ' changed'
    with pytest.raises(ValueError):
        apply(issued)
