"""Explicit official DeepSeek candidate route; no provider fallback or JEV substitution."""
import json
from app.shared.llm.observation import send

from app.llm.slot_health import record_runtime_slot_status
from app.news_policy.model_transport import account_pool, numbered_keys, settings, ModelTransportError
from app.news_policy.screening_executor import JevScreening
from app.news_policy.screening_wire import make_body
from app.news_policy.traversal import DEEPSEEK_CONTRACT


def validate_response(body, labels):
    if not isinstance(body, dict) or body.get('finish_reason') != 'stop' or not body.get('model'):
        raise ValueError('incomplete_screening_response')
    if body.get('reasoning_content'):
        raise ValueError('unexpected_screening_reasoning')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate_screening_label')
            result[key] = value
        return result

    answers = json.loads(body['raw'], object_pairs_hook=unique)
    if not isinstance(answers, dict) or set(answers) != set(labels):
        raise ValueError('screening_identity_changed')
    if any(value not in ('include', 'exclude') for value in answers.values()):
        raise ValueError('invalid_screening_choice')
    return {label: {'decision': value} for label, value in answers.items()}


class DeepSeekScreening(JevScreening):
    contract = DEEPSEEK_CONTRACT
    validate = staticmethod(validate_response)

    def _groups(self, items):
        # Only reorder this ready frontier; never combine across traversal rounds.
        order = {'entry': 0, 'horizontal': 1, 'vertical': 2, 'company': 3}
        items = sorted(items, key=lambda item: (
            order[item[1].get('edge', {}).get('kind', 'entry')],
            item[1]['target_id'], item[1]['event']['event_id'], item[0]))
        yield from super()._groups(items)

    @staticmethod
    def _body(items):
        body = make_body({f'q{i}': packet for i, (_, packet, _) in enumerate(items)},
                         {f'q{i}': evidence for i, (_, _, evidence) in enumerate(items)},
                         share_identical_views=True)
        state = json.loads(body['state'])
        if state['contract'] != DEEPSEEK_CONTRACT:
            raise ValueError('deepseek_screening_contract_required')
        # Preserve the established shared state and evidence; omit JEV-specific instructions.
        return {'model': 'deepseek-flash', 'state': body['state'],
                'questions': {label: None for label in state['tasks']},
                'prompt': state['prompt'] + '\n读取共享表及local_evidence/local_views。仅返回任务短ID到include或exclude的JSON，不加其他字段。'}


class DeepSeekScreeningClient:
    def __init__(self, keys=None):
        self.keys = numbered_keys(settings(), 'DEEPSEEK_API_KEY') if keys is None else keys
        if not self.keys:
            raise ValueError('deepseek_screening_keys_missing')
        self.pool = account_pool('deepseek', self.keys)
        self.disabled = set()
        import threading
        self.lock = threading.Lock()

    @property
    def unavailable(self):
        with self.lock:
            return len(self.disabled) == len(self.keys)

    def post(self, body):
        from openai import OpenAI
        attempts = []
        while True:
            with self.lock:
                excluded = set(self.disabled)
            if len(excluded) >= len(self.keys):
                raise ModelTransportError(
                    'deepseek_screening',
                    attempts or [{'error_type': 'all_keys_exhausted'}],
                )
            with self.pool.lease(timeout=600, excluded=excluded) as account:
                try:
                    with OpenAI(api_key=self.keys[int(account)], base_url='https://api.deepseek.com/v1',
                                max_retries=0, timeout=120) as client:
                        response = send(client.chat.completions.create, model='deepseek-flash', temperature=0,
                            max_tokens=max(256, 32 * len(body['questions'])),
                            extra_body={'thinking': {'type': 'disabled'}}, response_format={'type': 'json_object'},
                            messages=[{'role': 'system', 'content': body['prompt']},
                                      {'role': 'user', 'content': body['state']}])
                except Exception as error:
                    status = getattr(error, 'status_code', None)
                    attempt = {'key_slot': int(account) + 1, 'http_status': status, 'error_type': type(error).__name__}
                    attempts.append(attempt)
                    if status == 402:
                        record_runtime_slot_status('deepseek', int(account) + 1, 'quota_exhausted_402')
                        with self.lock:
                            self.disabled.add(account)
                            remaining = len(self.keys) - len(self.disabled)
                        if remaining > 0:
                            continue
                        raise ModelTransportError('deepseek_screening', attempts) from None
                    if status in {401, 403}:
                        record_runtime_slot_status('deepseek', int(account) + 1, 'auth_forbidden_403')
                        with self.lock:
                            self.disabled.add(account)
                    elif status == 429:
                        record_runtime_slot_status('deepseek', int(account) + 1, 'rate_limited_429')
                    raise ModelTransportError('deepseek_screening', attempts) from None
                record_runtime_slot_status('deepseek', int(account) + 1, 'healthy')
            choice = response.choices[0]
            execution = {'provider': 'deepseek_official_screening', 'account_id': account,
                         'usage': response.usage.model_dump() if response.usage else None}
            if attempts:
                execution['attempts'] = attempts
            return {'body': {'raw': choice.message.content, 'model': response.model,
                             'finish_reason': choice.finish_reason,
                             'reasoning_content': getattr(choice.message, 'reasoning_content', None)},
                    'execution': execution}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None
