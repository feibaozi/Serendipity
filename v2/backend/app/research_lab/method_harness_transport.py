"""Typed outbound projection for the method SDK's local conversation.

The caller proves every model and tool entry against the task's durable records.
Assistant prose stays in the local checkpoint. Only necessary tool decisions and
verified results are projected into the next official model request.
"""
from copy import deepcopy
import json
import re

from .planning import canonical, seal
from . import specialist_rounds


PROTOCOL = 'method_harness_v1'
LOCAL_TOOLS = frozenset({
    'ls', 'read_file', 'write_file', 'edit_file', 'glob', 'grep', 'delete', 'write_todos',
})
RESEARCH_TOOLS = frozenset({'prototype_capabilities', 'prototype_define', 'prototype_run', 'research_method_tool'})
_LOCAL_PATH = re.compile(r'(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|file:/|/Users/|/tmp/)')


REPLY_PROTOCOL = 'sdk_tool_content_v2'
TASK_PROJECTION = 4
NATIVE_REPLY_PROTOCOL = 'official_tools_v1'


def wire_packet(issued):
    """Read the exact immutable transport packet for its recorded protocol."""
    return issued['native_payload'] if 'native_payload' in issued else issued['messages']


def response_value(issued, raw):
    if issued['context'].get('reply_protocol') == NATIVE_REPLY_PROTOCOL:
        from .native_method_channel import normalize_response
        return normalize_response(raw, issued['native_payload']['tools'])
    return normalize_reply(raw, issued['context']['tools'], reply_protocol=issued['context'].get('reply_protocol'))


def repair_context(project, claim):
    """Project only the safe, exact rejection feedback for a method task repair."""
    from . import team_rejection

    evidence = claim['evidence']
    if (claim.get('stage') != 'primary' or evidence.get('role') != 'method'
            or not isinstance(claim.get('safe_errors'), dict)):
        raise ValueError('Deep Agents repair requires one rejected primary method claim')
    return dict(protocol='deepagents_method_repair_v1', claim_binding=claim['binding'],
        claim_ticket=team_rejection.ticket(project, claim), attempt=claim['attempt'],
        safe_errors=deepcopy(claim['safe_errors']), instruction=evidence['instruction'])


def normalize_reply(raw, tools, *, reply_protocol=None):
    """Adapt optional tool-message text without changing the paid model decision."""
    if reply_protocol not in (None, REPLY_PROTOCOL):
        raise ValueError('unknown SDK reply protocol')
    if not isinstance(raw, dict) or not isinstance(raw.get('tool_calls'), list):
        raise ValueError('SDK reply requires tool_calls')
    calls = raw['tool_calls']
    content = raw.get('content')
    if reply_protocol == REPLY_PROTOCOL and calls:
        if set(raw) - {'content', 'tool_calls'} or content is not None and not isinstance(content, str):
            raise ValueError('invalid SDK tool message content')
        content = content or ''
    elif set(raw) != {'content', 'tool_calls'} or not isinstance(content, str):
        raise ValueError('SDK final reply requires text content')
    if not calls and not content.strip():
        raise ValueError('SDK final reply requires nonempty text content')
    names = {item['name'] for item in tools}
    ids = set()
    for call in calls:
        if (not isinstance(call, dict) or set(call) != {'id', 'name', 'args'}
                or not isinstance(call['id'], str) or not call['id'] or call['id'] in ids
                or not isinstance(call['name'], str) or call['name'] not in names or not isinstance(call['args'], dict)):
            raise ValueError('invalid SDK tool call')
        ids.add(call['id'])
    return dict(content=content, tool_calls=deepcopy(calls))


def task_messages(messages, *, projection_version=TASK_PROJECTION):
    """Project frozen task instructions into the explicit SDK execution protocol."""
    result = deepcopy(messages)
    previous = (
        '首次试跑提交完整 method_design。后续省略表示沿用本工单当前受试设计，'
        '改变方法时提交新的完整设计。平台返回当前设计及其版本。'
        '样例需说明验证该方法的哪项行为，版本相符仍需审阅实际适用范围。',
        '方法试跑须同时提交 method_design 和 prototype。'
        'method_design 为本次受试的完整研究设计，结果携带其版本指纹。'
        '样例需说明验证该方法的哪项行为，版本相符仍需审阅实际适用范围。',
    )
    current = ('合成探索试跑可省略 method_design。已有当前受试设计时，省略会沿用该设计。'
        '设计和工具可由你根据实际输出修订。探索产物用于判断方法，不能直接作为方法验证；'
        '推荐 validated_method 前由你选定完整 method_design，并提交该设计的匹配试跑。'
        '用当前 SDK research_method_tool 契约定义或调用具名工具。')
    for message in result:
        if message['role'] == 'system':
            for instruction in previous:
                message['content'] = message['content'].replace(instruction, current)
            if projection_version in (2, 3, 4):
                for marker in ('\nFor your assigned and cited intraday catalogue, return your normal role JSON, OR exactly ',
                               '\nThis task has no assigned intraday catalogue. Report the gap using the approved materials. '):
                    message['content'] = message['content'].split(marker, 1)[0]
                message['content'] += (
                    '\nUse the SDK response envelope for every response: exactly content (string) and tool_calls (array). '
                    'Invoke tools only through tool_calls with id, name and args using the current SDK schemas. '
                    'For a final task delivery, encode the role JSON inside content and set tool_calls to []. '
                    'Discover controlled synthetic capabilities before choosing tools. Design your own sample and expectation. '
                    'Use synthetic output to assess method behavior only. Keep unsupported methods as designs with explicit gaps. '
                    'Do not import formal data, run generated host code, or request raw rows or local paths.')
                if projection_version == 3:
                    message['content'] = message['content'].replace(
                        'exactly content (string) and tool_calls (array).',
                        'tool_calls (array), with optional string or null content for nonempty tool calls.')
                if projection_version == 4:
                    message['content'] = message['content'].replace(
                        'Use the SDK response envelope for every response: exactly content (string) and tool_calls (array). '
                        'Invoke tools only through tool_calls with id, name and args using the current SDK schemas. '
                        'For a final task delivery, encode the role JSON inside content and set tool_calls to []. ',
                        'Use the API tools provided with this request. For a final task delivery, return the role JSON as assistant text. ')
    return result


def request(*, project, version, chain, packet, step, initial_messages, tools, max_output,
            transcript, verify_model, verify_tool, tool_turn=None, failures=(), repair_context=None):
    """Build a new immutable request from already authorized task evidence.

    ``verify_model`` proves an exact assistant message against its paid receipt.
    ``verify_tool`` proves a tool message against its platform execution or
    sandboxed SDK workspace record. Neither callback may reserve or send.
    """
    if type(step) is not int or step < 0 or not packet.get('task_id') or not packet.get('binding'):
        raise ValueError('method SDK request has no exact task and step')
    if not initial_messages or any(set(m) != {'role', 'content'} for m in initial_messages):
        raise ValueError('method SDK initial messages differ from reviewed projection')
    names = [item.get('name') for item in tools]
    if len(set(names)) != len(names) or any(name not in LOCAL_TOOLS | RESEARCH_TOOLS for name in names):
        raise ValueError('method SDK tool is outside the task harness')
    tools = deepcopy(tools)
    for item in tools:
        if item['name'] in LOCAL_TOOLS:
            item['description'] = 'Operate on this task virtual workspace only.'
            def clean_docs(value):
                if isinstance(value, dict):
                    for key in list(value):
                        if key in ('description', 'examples', 'default') and _LOCAL_PATH.search(canonical(value[key])):
                            del value[key]
                        else:
                            clean_docs(value[key])
                elif isinstance(value, list):
                    for child in value:
                        clean_docs(child)
            clean_docs(item)
    pending = {}
    history = []
    for entry in transcript:
        if entry.get('role') == 'assistant':
            if pending:
                raise ValueError('method SDK model advanced before tool completion')
            verify_model(entry)
            decisions = entry.get('tool_calls', [])
            for call in decisions:
                if (set(call) != {'id', 'name', 'args'} or not call['id'] or call['id'] in pending
                        or call['name'] not in names or not isinstance(call['args'], dict)):
                    raise ValueError('method SDK has an invalid tool decision')
                pending[call['id']] = call
            if decisions:
                history.append(dict(kind='role_tool_decisions', calls=deepcopy(decisions)))
        elif entry.get('role') == 'tool':
            call = pending.pop(entry.get('tool_call_id'), None)
            if call is None or entry.get('name') != call['name']:
                raise ValueError('method SDK result has no exact pending call')
            verify_tool(call, entry)
            history.append(dict(kind='verified_tool_result', tool_call_id=call['id'],
                                name=call['name'], value=deepcopy(entry['content'])))
        else:
            raise ValueError('method SDK transcript contains an unreviewed message')
    if pending:
        raise ValueError('method SDK request still has pending tool execution')
    body = dict(protocol=PROTOCOL, project=project, review_version=version, chain=chain,
                task_projection=TASK_PROJECTION, reply_protocol=NATIVE_REPLY_PROTOCOL,
                task_id=packet['task_id'], task_binding=packet['binding'], step=step,
                tool_turn=tool_turn,
                tools=deepcopy(tools), history=history,
                response_instruction='Return JSON with tool_calls (array). For nonempty tool_calls, content may be omitted, null, or a string. '
                    'For a final reply with empty tool_calls, content must be a nonempty string. '
                    'Each tool call has exactly id, name and args. Use a listed tool or return the task reply '
                    'as JSON text in content with an empty tool_calls array. Local files and todos are '
                    'task-scoped working notes. Use them to maintain and inspect research progress. '
                    'The current SDK research_method_tool input contract governs this step. Exploratory '
                    'synthetic runs may omit method_design. Recommending a validated method still requires your chosen '
                    'method_design and a matching execution bound to that exact design. Task tools '
                    'may be defined and revised after discovering their capability contract.')
    if repair_context is not None:
        if (not isinstance(repair_context, dict)
                or set(repair_context) != {'protocol', 'claim_binding', 'claim_ticket', 'attempt', 'safe_errors', 'instruction'}
                or repair_context['protocol'] != 'deepagents_method_repair_v1'
                or not isinstance(repair_context['claim_binding'], str)
                or not re.fullmatch('[a-f0-9]{64}', repair_context['claim_binding'])
                or not isinstance(repair_context['claim_ticket'], str)
                or not re.fullmatch('[a-f0-9]{64}', repair_context['claim_ticket'])
                or type(repair_context['attempt']) is not int or repair_context['attempt'] < 1
                or not isinstance(repair_context['safe_errors'], dict)
                or not isinstance(repair_context['instruction'], str) or not repair_context['instruction'].strip()):
            raise ValueError('method repair input is not bound to one safe current claim')
        body['repair'] = deepcopy(repair_context)
    if failures:
        if any(item not in ('invalid_json','invalid_envelope') for item in failures):
            raise ValueError('unrecognized SDK model format failure')
        body['format_feedback'] = dict(failures=list(failures),
            instruction='Use the supplied API tools with valid JSON arguments, or return final role JSON as assistant text.')
    body['response_instruction'] = 'Use native API tools. Return final role JSON as assistant text after interpreting the actual evidence.'
    state = {key: deepcopy(value) for key, value in body.items() if key not in ('tools', 'history')}
    messages = deepcopy(initial_messages) + [dict(role='user', content=canonical(state))]
    for entry in history:
        if entry['kind'] == 'role_tool_decisions':
            messages.append(dict(role='assistant', content=None, tool_calls=[dict(id=call['id'], type='function',
                function=dict(name=call['name'], arguments=canonical(call['args']))) for call in entry['calls']]))
        else:
            value = entry['value']
            messages.append(dict(role='tool', tool_call_id=entry['tool_call_id'],
                content=value if isinstance(value, str) else canonical(value)))
    payload = dict(messages=messages, tools=[dict(type='function', function=deepcopy(item)) for item in tools],
        tool_choice='auto', extra_body=dict(thinking=dict(type='disabled')), max_tokens=max_output)
    if type(max_output) is not int or max_output <= 0:
        raise ValueError('native method request requires a positive provider output limit')
    if _LOCAL_PATH.search(canonical(payload)):
        raise ValueError('method SDK outbound projection contains a local path')
    ticket = seal([PROTOCOL, project, version, packet['task_id'], packet['binding'], step])
    return dict(ticket=ticket, messages=messages, initial_messages=deepcopy(initial_messages),
        native_payload=payload, wire_hash=seal(payload), context=body)


def subject(project, version, chain, packet):
    return [PROTOCOL, project, version, chain, packet['task_id'], packet['binding']]


def history(db, project, version, chain, packet):
    return specialist_rounds.history(db, subject(project, version, chain, packet))


def record(db, project, version, chain, packet, event):
    """Append one idempotent protocol fact in the caller's write transaction."""
    key = subject(project, version, chain, packet)
    rows = specialist_rounds.history(db, key)
    matches = [r for r in rows if r['event']['op'] == event['op'] and r['event']['step'] == event['step']]
    if matches:
        if len(matches) != 1 or matches[0]['event'] != event:
            raise ValueError('conflicting method SDK protocol fact')
        return matches[0]
    if event['op'] == 'request':
        requests = [r for r in rows if r['event']['op'] == 'request']
        if event['step'] != len(requests):
            raise ValueError('method SDK model step is not contiguous')
        if event['step'] and not any(r['event']['op'] in ('response','failure') and r['event']['step'] == event['step'] - 1 for r in rows):
            raise ValueError('previous method SDK response is unresolved')
    elif event['op'] in ('response','failure'):
        if not any(r['event']['op'] == 'request' and r['event']['step'] == event['step'] for r in rows):
            raise ValueError('method SDK response has no request')
        other = 'failure' if event['op'] == 'response' else 'response'
        if any(r['event']['op'] == other and r['event']['step'] == event['step'] for r in rows):
            raise ValueError('method SDK model step already has a terminal outcome')
        if event['op'] == 'failure':
            issued = require_request(db,project,version,chain,packet,event['step'])
            if (set(event) != {'op','step','code','ticket','receipt_hash'}
                    or event['code'] not in ('invalid_json','invalid_envelope')
                    or event['ticket'] != issued['ticket']
                    or not isinstance(event['receipt_hash'],str)
                    or not re.fullmatch('[a-f0-9]{64}',event['receipt_hash'])):
                raise ValueError('invalid typed SDK format failure')
    else:
        raise ValueError('unknown method SDK protocol event')
    body = dict(decision=dict(subject=key), parent=rows[-1]['binding'] if rows else None, event=event)
    binding = seal(body)
    db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES(?,?,?,?)',
               (seal(key), len(rows) + 1, binding, canonical(body)))
    return dict(binding=binding, **body)


def require_request(db, project, version, chain, packet, step):
    matches = [r['event']['request'] for r in history(db, project, version, chain, packet)
               if r['event']['op'] == 'request' and r['event']['step'] == step]
    if len(matches) != 1:
        raise ValueError('method SDK has no exact frozen request')
    return matches[0]


def issued_schema_layout(messages, issued, *, project, version, chain, packet, step):
    """Retain an already located request's JSON layout after checking all values."""
    expected = dict(protocol=PROTOCOL, project=project, review_version=version, chain=chain,
                    task_id=packet['task_id'], task_binding=packet['binding'], step=step)
    if (any(issued['context'].get(key) != value for key, value in expected.items())
            or issued['ticket'] != seal([PROTOCOL, project, version, packet['task_id'], packet['binding'], step])
            or issued['wire_hash'] != seal(wire_packet(issued))):
        raise ValueError('schema layout has no exact issued task and step')
    actual = issued.get('initial_messages', issued['messages'][:-1])
    if len(messages) != len(actual):
        raise ValueError('issued initial message count changed')
    result = deepcopy(messages)
    marker = '\n严格按 JSON Schema 只返回一个 JSON 对象：'
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('duplicate object key in issued schema layout')
            value[key] = item
        return value
    decoder = json.JSONDecoder(object_pairs_hook=unique_object)
    for rebuilt, original in zip(result, actual):
        if {k: v for k, v in rebuilt.items() if k != 'content'} != {k: v for k, v in original.items() if k != 'content'}:
            raise ValueError('issued initial message fields changed')
        if rebuilt.get('role') != 'system' or marker not in rebuilt['content']:
            if rebuilt != original:
                raise ValueError('issued initial message text changed')
            continue
        if marker not in original['content']:
            raise ValueError('issued system schema missing')
        prefix, encoded = rebuilt['content'].split(marker, 1)
        old_prefix, old_encoded = original['content'].split(marker, 1)
        schema, end = decoder.raw_decode(encoded)
        old_schema, old_end = decoder.raw_decode(old_encoded)
        if prefix != old_prefix or encoded[end:] != old_encoded[old_end:] or canonical(schema) != canonical(old_schema):
            raise ValueError('issued system schema or instructions changed')
        rebuilt['content'] = prefix + marker + old_encoded[:old_end] + encoded[end:]
        if rebuilt != original:
            raise ValueError('issued schema layout cannot reproduce its exact wire')
    return result


def require_producer(producer, *, project=None, version=None, task_id=None, binding=None):
    if (not isinstance(producer, dict)
            or set(producer) != {'slot', 'ticket', 'wire_hash', 'sdk_step', 'source_scope'}
            or producer['slot'] != 'method_harness' or type(producer['sdk_step']) is not int
            or producer['sdk_step'] < 0 or not isinstance(producer['source_scope'], dict)
            or any(not isinstance(producer[key], str) or not re.fullmatch('[a-f0-9]{64}', producer[key])
                   for key in ('ticket', 'wire_hash'))):
        raise ValueError('invalid method SDK producer')
    if project is not None and producer['ticket'] != seal([
            PROTOCOL, project, version, task_id, binding, producer['sdk_step']]):
        raise ValueError('method SDK producer differs from its task and step')
    return producer


def reply_packet(db, version, sent):
    from ..api import research_team_tools as tools
    rows = specialist_rounds.history(db, ['role_local_tools', version, 'method', sent['request']['binding']])
    if rows:
        if len(rows) % 2:
            raise ValueError('method SDK final reply has an unresolved tool execution')
        return tools.completion_packet(db, version, sent, len(rows) // 2 - 1)
    return sent.get('peer_packet') if sent['request']['kind'] == 'assistance' else sent['method_packet']
