import pytest
import sqlite3

from app.research_lab.method_harness_transport import request
from app.research_lab import method_harness_transport as protocol, specialist_rounds


def build(transcript, **changes):
    values = dict(project='project', version='version', chain='chain',
                  packet=dict(task_id='task', binding='binding'), step=1, max_output=4096,
                  initial_messages=[dict(role='system', content='Reviewed task')],
                  tools=[dict(name='prototype_run', parameters=dict(type='object'))],
                  transcript=transcript, verify_model=lambda item: None,
                  verify_tool=lambda call, item: None)
    values.update(changes)
    return request(**values)


def transcript():
    return [dict(role='assistant', content='PRIVATE OLD RAW', tool_calls=[
        dict(id='call', name='prototype_run', args=dict(sample='synthetic'))]),
        dict(role='tool', name='prototype_run', tool_call_id='call', content=dict(status='matched'))]


def test_proves_origins_and_only_projects_typed_role_decisions():
    verified = []
    result = build(transcript(), verify_model=lambda item: verified.append('model'),
                   verify_tool=lambda call, item: verified.append('tool'))
    assert verified == ['model', 'tool']
    assert 'PRIVATE OLD RAW' not in str(result['messages'])
    assert 'matched' in str(result['messages'])
    assert build(transcript())['ticket'] == result['ticket']
    assert build(transcript(), step=2)['ticket'] != result['ticket']


def test_rejects_unproven_tool_output_and_pending_calls():
    with pytest.raises(ValueError, match='pending tool'):
        build(transcript()[:1])
    with pytest.raises(ValueError, match='exact pending'):
        build(transcript()[1:])
    def deny(*args):
        raise ValueError('unproven origin')
    with pytest.raises(ValueError, match='unproven origin'):
        build(transcript(), verify_tool=deny)


def test_blocks_extra_tools_and_local_paths():
    with pytest.raises(ValueError, match='outside'):
        build([], tools=[dict(name='execute')])
    items = transcript()
    items[0]['tool_calls'][0]['args']['path'] = 'C:/private/data.csv'
    with pytest.raises(ValueError, match='local path'):
        build(items)


def test_sdk_tool_documentation_is_cleaned_without_allowing_role_paths():
    result = build([], tools=[dict(name='read_file', description='Read C:/example/file',
        parameters=dict(type='object', properties=dict(path=dict(type='string', description='e.g. /tmp/x'))))])
    assert 'C:/' not in str(result['messages'])
    assert '/tmp/x' not in str(result['messages'])
    assert result['context']['tools'][0]['parameters']['properties']['path']['type'] == 'string'


def test_protocol_facts_are_idempotent_and_require_prior_response():
    packet = dict(task_id='task', binding='binding')
    with sqlite3.connect(':memory:') as db:
        specialist_rounds.initialize(db)
        issued = build([])
        first = dict(op='request', step=0, request=issued)
        args = (db, 'project', 'version', 'chain', packet)
        assert protocol.record(*args, first) == protocol.record(*args, first)
        with pytest.raises(ValueError, match='unresolved'):
            protocol.record(*args, dict(op='request', step=1, request=issued))
        protocol.record(*args, dict(op='response', step=0, raw=dict(content='{}', tool_calls=[])))
        protocol.record(*args, dict(op='request', step=1, request=issued))
        assert protocol.require_request(*args, 1) == issued


def test_sdk_projection_has_one_response_contract_and_preserves_historical_wire():
    from app.api.research_team_tools import instructions
    original = [dict(role='system', content='Reviewed method delivery schema.\n' + instructions('method')),
                dict(role='user', content='Reviewed task and synthetic materials.')]
    old = protocol.task_messages(original, projection_version=1)
    current = protocol.task_messages(original)
    assert 'return your normal role JSON, OR exactly' in old[0]['content']
    assert 'tool_request' not in current[0]['content']
    assert 'Use the API tools provided' in current[0]['content']
    assert 'Reviewed method delivery schema.' in current[0]['content']
    assert original[1] == current[1]
    issued = build([], initial_messages=current)
    assert issued['context']['task_projection'] == protocol.TASK_PROJECTION
    assert protocol.task_messages(original, projection_version=1) == old


def test_native_payload_freezes_tools_options_and_verified_chat_messages():
    issued = build(transcript())
    payload = protocol.wire_packet(issued)
    assert set(payload) == {'messages', 'tools', 'tool_choice', 'extra_body', 'max_tokens'}
    assert payload['max_tokens'] == 4096
    assert payload['extra_body'] == {'thinking': {'type': 'disabled'}}
    assert payload['tool_choice'] == 'auto'
    assert payload['tools'][0]['type'] == 'function'
    assistant = next(message for message in payload['messages'] if message['role'] == 'assistant')
    assert assistant['content'] is None
    assert assistant['tool_calls'][0]['function']['name'] == 'prototype_run'
    result = payload['messages'][-1]
    assert result['role'] == 'tool' and result['tool_call_id'] == 'call'
    assert 'PRIVATE OLD RAW' not in str(payload)
    assert 'reasoning_content' not in str(payload)
    from app.research_lab.planning import seal
    assert issued['wire_hash'] == seal(payload)
