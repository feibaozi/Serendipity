"""Ark Messages I/O shared by domain generation and news reading."""
import json
from app.shared.llm.observation import send

import requests


def call_ark_messages(config, messages, *, max_tokens, response_format=None, temperature=None):
    url = 'https://ark.cn-beijing.volces.com/api/compatible/v1/messages'
    if (not config.get('ARK_READING_API_KEY') or not config.get('ARK_READING_MODEL')
            or config.get('ARK_READING_MESSAGES_URL') != url):
        raise ValueError('ark_reading_configuration_required')
    if any(item.get('role') not in {'system', 'user', 'assistant'}
           or not isinstance(item.get('content'), str) for item in messages):
        raise ValueError('ark_text_messages_required')
    body = {'model': config['ARK_READING_MODEL'], 'max_tokens': max_tokens, 'stream': False,
            'system': '\n\n'.join(item['content'] for item in messages if item['role'] == 'system'),
            'messages': [item for item in messages if item['role'] != 'system']}
    if response_format:
        body['output_format'] = response_format
    if temperature is not None:
        body['temperature'] = temperature
    with requests.Session() as session:
        result = send(session.post,url,
            headers={'x-api-key': config['ARK_READING_API_KEY'], 'Content-Type': 'application/json',
                     'anthropic-version': '2023-06-01'},
            data=json.dumps(body, ensure_ascii=False, allow_nan=False).encode(),
            timeout=(10, 600), allow_redirects=False)
        result.raise_for_status()
        payload = result.json()
    if result.status_code != 200 or payload.get('stop_reason') != 'end_turn':
        reason = payload.get('stop_reason')
        if reason not in {'end_turn', 'max_tokens', 'stop_sequence', 'tool_use', 'pause_turn', 'refusal'}:
            reason = 'unknown'
        raise ValueError(f'ark_incomplete_response:status={result.status_code}:stop_reason={reason}')
    text = ''.join(item['text'] for item in payload.get('content', []) if item.get('type') == 'text')
    if not text.strip() or not payload.get('model'):
        raise ValueError('ark_text_or_model_missing')
    return {'raw': text, 'model': payload['model'], 'usage': payload.get('usage')}
