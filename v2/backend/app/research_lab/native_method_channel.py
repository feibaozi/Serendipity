"""Native official function calls under the method task's frozen model grant."""
from copy import deepcopy
import json

from .planning import seal


def validate_request(packet):
    if (not isinstance(packet,dict) or set(packet) not in (
            {'messages','tools','tool_choice','extra_body','max_tokens'},
            {'messages','tools','tool_choice','extra_body','max_tokens','reasoning_effort'})
            or packet['tool_choice'] != 'auto' or packet['extra_body'] not in (
                {'thinking':{'type':'disabled'}}, {'thinking':{'type':'enabled'}})
            or not isinstance(packet['messages'],list) or not packet['messages']
            or not isinstance(packet['tools'],list) or not packet['tools']
            or type(packet['max_tokens']) is not int or not 1 <= packet['max_tokens'] <= 393216):
        raise ValueError('native method request must freeze its messages, tools and model options')
    thinking = packet['extra_body'] == {'thinking': {'type': 'enabled'}}
    if thinking != (packet.get('reasoning_effort') == 'high'):
        raise ValueError('thinking requests require high reasoning effort')
    names = []
    for item in packet['tools']:
        if (not isinstance(item,dict) or set(item) != {'type','function'} or item['type'] != 'function'
                or not isinstance(item['function'],dict) or not isinstance(item['function'].get('name'),str)
                or not item['function']['name'] or not isinstance(item['function'].get('parameters'),dict)):
            raise ValueError('invalid native method function schema')
        names.append(item['function']['name'])
    if len(names) != len(set(names)):
        raise ValueError('duplicate native method function name')
    for message in packet['messages']:
        if (not isinstance(message,dict) or message.get('role') not in ('system','user','assistant','tool')
                or ('reasoning_content' in message and (
                    message['role'] != 'assistant' or not thinking or
                    not isinstance(message['reasoning_content'], str)))):
            raise ValueError('native method messages exceed the reviewed conversation surface')
        if thinking and message['role'] == 'assistant' and not isinstance(
                message.get('reasoning_content'), str):
            raise ValueError('thinking assistant message requires its original reasoning_content')


def normalize_response(raw, tools):
    """Decode native argument strings for LangChain without changing paid evidence."""
    if not isinstance(raw,dict) or set(raw) != {'content','tool_calls'} or not isinstance(raw['tool_calls'],list):
        raise ValueError('native method reply must contain content and tool_calls')
    names = {item['function']['name'] for item in tools}
    calls = []
    identities = set()
    for item in raw['tool_calls']:
        if (not isinstance(item,dict) or item.get('type') != 'function'
                or not isinstance(item.get('id'),str) or not item['id'] or item['id'] in identities
                or not isinstance(item.get('function'),dict)
                or item['function'].get('name') not in names
                or not isinstance(item['function'].get('arguments'),str)):
            raise ValueError('native method returned an undeclared or malformed tool call')
        arguments = json.loads(item['function']['arguments'])
        if not isinstance(arguments,dict):
            raise ValueError('native method tool arguments must be an object')
        identities.add(item['id'])
        calls.append(dict(id=item['id'],name=item['function']['name'],args=arguments))
    content = raw['content']
    if content is None and calls:
        content = ''
    if not isinstance(content,str) or not calls and not content.strip():
        raise ValueError('native method final answer must be nonempty text')
    return dict(content=content,tool_calls=calls)


class NativeMethodProtocol:
    protocol_id = purpose = 'precompute_team:method_harness'

    def __init__(self, packet):
        validate_request(packet)
        self.bound = seal(packet)
        self.prompt = packet['messages'][0]['content']

    def packet_hash(self, packet):
        validate_request(packet)
        if seal(packet) != self.bound:
            raise ValueError('native method frozen request changed')
        return self.bound

    def messages(self, packet):
        self.packet_hash(packet)
        return packet

    def parse_response(self, reply, packet):
        self.packet_hash(packet)
        message = reply.get('provider_message')
        if (not isinstance(message,dict) or message.get('role') != 'assistant'
                or message.get('content') != reply.get('content')
                or message.get('tool_calls') != reply.get('tool_calls')):
            raise ValueError('native method response differs from its original provider message')
        raw = dict(content=message.get('content'),tool_calls=deepcopy(message.get('tool_calls') or []))
        normalized = normalize_response(raw,packet['tools'])
        expected = 'tool_calls' if normalized['tool_calls'] else 'stop'
        if reply.get('finish_reason') != expected:
            raise ValueError('native method response has no complete provider outcome')
        return raw

    def send(self, route, packet, output, *, before_send):
        from . import model_channel
        self.packet_hash(packet)
        if packet['max_tokens'] != route['max_output']:
            raise ValueError('native method provider output boundary changed')
        return model_channel.send_once(route,packet,output,before_send=before_send,
            build_messages=self.messages,native_request=True)
