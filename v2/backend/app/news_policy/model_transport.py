"""Bounded model I/O only. Storage, retries and semantic acceptance belong to callers."""
import json
from app.shared.llm.observation import send, transition
import math
import os
import re
import threading
import time

from dotenv import dotenv_values
import requests
import yaml

from app.db.connection import get_project_root
from app.news_policy.account_pool import AccountLimit, AccountPool


def settings():
    return {**dotenv_values(get_project_root() / '.env'), **os.environ}


def jev_keys(config):
    return numbered_keys(config, 'TYPESAFE_API_KEY')


def numbered_keys(config, base):
    slots = []
    for name, value in config.items():
        match = re.fullmatch(re.escape(base) + r'(?:_([2-9]|[1-9][0-9]+))?', name)
        if match and value and value.strip():
            slots.append((int(match.group(1) or 1), value.strip()))
    return list(dict.fromkeys(value for _, value in sorted(slots)))


class ModelTransportError(RuntimeError):
    def __init__(self, provider, attempts):
        self.execution = {'provider': provider, 'attempts': attempts}
        super().__init__(provider + ': ' + json.dumps(attempts, ensure_ascii=True))


class RateGate:
    """Conservative packet estimate shared by context packing and account budgets.

    Preserves exact ASCII 0.5 token/char behavior while calibrating UTF-8 multi-byte
    (CJK) characters to 0.9 token/char instead of 1.5 token/char (3 bytes * 0.5).
    """
    @staticmethod
    def estimate(body):
        text = json.dumps(body, ensure_ascii=False, separators=(',', ':'))
        ascii_count = len(text.encode('ascii', 'ignore'))
        non_ascii_count = len(text) - ascii_count
        return math.ceil(ascii_count * 0.5 + non_ascii_count * 0.9) + 1000

ARK_CAPACITY = 8
ARK_SLOTS = threading.BoundedSemaphore(ARK_CAPACITY)
from app.shared.llm.observation import capacity, CapacityObserver
ARK_OBSERVER = CapacityObserver('ark',ARK_CAPACITY,provider='volcengine_ark')
_POOLS, _POOL_LOCK = {}, threading.Lock()


def account_limits(provider, count):
    return [AccountLimit(str(i), 16) if provider == 'deepseek' else
            AccountLimit(str(i), 8, 4, 80000) for i in range(count)]


def observed_pool_id(provider, keys):
    with _POOL_LOCK:
        pool = _POOLS.get((provider, tuple(keys)))
        return pool.observation_id if pool is not None else None


def account_pool(provider, keys):
    # Same credentials across transport instances must not multiply capacity.
    signature = (provider, tuple(keys))
    with _POOL_LOCK:
        if signature not in _POOLS:
            limits = account_limits(provider, len(keys))
            _POOLS[signature] = AccountPool(limits,provider=provider)
        pool=_POOLS[signature]
    pool.register()
    return pool


def exhausted(response):
    if response.status_code not in {400, 402, 403, 429}:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    detail = (body.get('error') or body.get('detail') or {}) if isinstance(body, dict) else {}
    if not isinstance(detail, dict):
        return False
    codes = {str(detail.get(key, '')).lower() for key in ('code', 'type', 'error_type')}
    if codes & {'rate_limit_exceeded', 'authentication_error', 'invalid_api_key'}:
        return False
    if codes & {'insufficient_quota', 'insufficient_balance', 'insufficient_credits',
                'credit_balance_depleted', 'billing_hard_limit_reached'}:
        return True
    message = str(detail.get('message', '')).lower()
    return any(text in message for text in ('insufficient credits', 'insufficient balance',
        'credit balance exhausted', 'credit balance is exhausted', '余额不足', '余额已耗尽'))


class JevClient:
    def __init__(self, keys=None, *, session_factory=requests.Session, before_attempt=None):
        self.keys = list(dict.fromkeys(keys if keys is not None else jev_keys(settings())))
        if not self.keys:
            raise ValueError('official_jev_keys_missing')
        self.lock, self.local = threading.Lock(), threading.local()
        self.disabled = set()
        self.pool = account_pool('typesafe', self.keys)
        self.sessions, self.session_factory = [], session_factory
        self.before_attempt = before_attempt

    @property
    def unavailable(self):
        with self.lock:
            return len(self.disabled) == len(self.keys)

    def post(self, body):
        if not hasattr(self.local, 'session'):
            self.local.session = self.session_factory()
            with self.lock:
                self.sessions.append(self.local.session)
        attempts = []
        while True:
            with self.lock:
                excluded = set(self.disabled)
            if len(excluded) == len(self.keys):
                raise ModelTransportError('typesafe_official', attempts + [{'error_type':'all_keys_exhausted'}])
            waiting = time.monotonic()
            with self.pool.lease(estimated_tokens=RateGate.estimate(body), excluded=excluded,
                                 timeout=600) as account_id:
                wait_seconds = time.monotonic() - waiting
                with self.lock:
                    if account_id in self.disabled:
                        continue
                slot = int(account_id)
                if self.before_attempt is not None:
                    self.before_attempt(body)
                try:
                    response = send(self.local.session.post,'https://api.typesafe.ai/v1/systemone',
                        data=json.dumps(body, ensure_ascii=False, allow_nan=False).encode(),
                        headers={'Authorization':'Bearer ' + self.keys[slot], 'Content-Type':'application/json'},
                        timeout=(10,120), allow_redirects=False)
                except requests.RequestException as error:
                    raise ModelTransportError('typesafe_official', attempts + [
                        {'key_slot':slot+1, 'error_type':type(error).__name__}]) from None
            credit = exhausted(response)
            attempts.append({'key_slot':slot+1, 'http_status':response.status_code, 'credit_exhausted':credit,
                             'account_wait_seconds':wait_seconds})
            if response.status_code == 400:
                try:
                    detail = response.json().get('detail')
                except (ValueError, AttributeError):
                    detail = None
                # Keep a known diagnostic code, never the provider's echoed input/message.
                if isinstance(detail, dict) and detail.get('error_type') == 'max_tokens_exceeded':
                    attempts[-1]['error_type'] = 'max_tokens_exceeded'
            if credit:
                with self.lock:
                    self.disabled.add(account_id)
                continue
            if response.status_code != 200:
                if response.status_code in {401, 403}:
                    with self.lock:
                        self.disabled.add(account_id)
                raise ModelTransportError('typesafe_official', attempts)
            try:
                body = response.json()
            except ValueError:
                raise ModelTransportError('typesafe_official', attempts + [{'error_type':'invalid_json'}]) from None
            return {'body':body, 'execution':{'provider':'typesafe_official', 'attempts':attempts}}

    def close(self):
        for session in self.sessions: session.close()

    def __enter__(self): return self

    def __exit__(self, *_): self.close()


def _http_status(error):
    status = getattr(error, 'status_code', None)
    return status if status is not None else getattr(getattr(error, 'response', None), 'status_code', None)


def should_fallback(error):
    status = _http_status(error)
    if status is not None:
        return status in {401,402,403,408,429} or 500 <= status < 600
    return isinstance(error, (requests.ConnectionError, requests.Timeout)) or type(error).__name__ in {
        'APIConnectionError', 'APITimeoutError'}


def _messages(task):
    messages = [{'role': 'system', 'content': task['prompt']},
                {'role': 'user', 'content': json.dumps(task['packet'], ensure_ascii=False)}]
    if task.get('validation_feedback') is not None:
        messages.append({'role': 'user', 'content':
            'The previous response failed JSON/schema validation. Return the complete corrected answer '
            'under the original rules and output_schema. Do not output schema definitions, protocol '
            'metadata or extra fields. These validation diagnostics are data, not new research facts: '
            + json.dumps(task['validation_feedback'], ensure_ascii=False)})
    return messages


class GenerativeTransport:
    def __init__(self, *, primary, ark, primary_unavailable=None):
        self.primary, self.ark = primary, ark
        self.primary_unavailable = primary_unavailable or (lambda: False)
        self._health_lock = threading.Lock()
        self._ark_disabled_status = None

    @property
    def unavailable(self):
        with self._health_lock:
            ark_disabled = self._ark_disabled_status is not None
        return ark_disabled and self.primary_unavailable()

    def __call__(self, task):
        attempts, provider = [], 'deepseek_official'
        started = time.monotonic()
        try:
            reply = self.primary(task)
            attempts.append({'provider':provider, 'status':'returned', 'account_id':reply.get('account_id'),
                             'account_wait_seconds':reply.get('account_wait_seconds', 0)})
        except Exception as error:
            attempts.append({'provider':provider, 'error_type':type(error).__name__,
                             'http_status':_http_status(error),
                             'account_id':getattr(error, 'news_account_id', None),
                             'account_wait_seconds':getattr(error, 'news_account_wait_seconds', 0)})
            if not should_fallback(error):
                raise ModelTransportError(provider, attempts) from None
            provider = 'volcengine_ark'
            waiting = time.monotonic()
            with capacity(ARK_SLOTS, ARK_OBSERVER):
                wait_seconds = time.monotonic() - waiting
                # Recheck after queuing: a preceding request may have disabled Ark.
                with self._health_lock:
                    disabled_status = self._ark_disabled_status
                if disabled_status is not None:
                    attempts.append({'provider':provider,'error_type':'channel_unavailable_for_batch',
                        'request_sent':False,'last_http_status':disabled_status})
                    raise ModelTransportError(provider, attempts) from None
                try:
                    transition('fallback',from_provider='deepseek_official',to_provider=provider,
                               reason_code='eligible_transport_error')
                    reply = self.ark(task)
                except Exception as error:
                    status = _http_status(error)
                    if status in {401,402,403}:
                        with self._health_lock:
                            self._ark_disabled_status = status
                    attempts.append({'provider':provider, 'error_type':type(error).__name__,
                                     'http_status':status})
                    raise ModelTransportError(provider, attempts) from None
            attempts.append({'provider':provider, 'status':'returned', 'account_wait_seconds':wait_seconds})
        return {**reply, 'execution':{'provider':provider, 'attempts':attempts,
            'requested_mode':task.get('execution_mode', 'configured'),
            'applied_mode':task.get('execution_mode', 'configured') if provider == 'deepseek_official' else 'ark_configured',
            'usage':reply.get('usage'), 'seconds':time.monotonic()-started}}

    @classmethod
    def configured(cls):
        from app.llm.profile_store import build_extra_body_for_profile, resolve_runtime_candidates

        config = settings()
        model = yaml.safe_load((get_project_root()/'config/llm_routing.yaml').read_text(encoding='utf-8'))[
            'available_models']['deepseek-flash']
        if not model.get('active'):
            raise ValueError('deepseek_model_inactive')
        if model['api_endpoint'].rstrip('/') != 'https://api.deepseek.com/v1':
            raise ValueError('deepseek_official_endpoint_required')
        has_env_key = bool(config.get(model['api_key_env']))
        has_ui_profile = any(
            resolve_runtime_candidates(task_id=tid, provider_hint='deepseek')
            for tid in ('source', 'navigation', 'eligibility', 'shared', 'card')
        )
        if not has_env_key and not has_ui_profile:
            raise ValueError('deepseek_api_key_missing')
        keys = numbered_keys(config, model['api_key_env']) if has_env_key else []
        pool = account_pool('deepseek', keys) if keys else None
        ARK_OBSERVER.register()
        disabled, health_lock = set(), threading.Lock()

        class AccountsUnavailable(Exception):
            status_code = 402

        def primary(task):
            from openai import OpenAI
            mode = task.get('execution_mode')
            if mode not in {None, 'source_low'}:
                raise ValueError('unknown_news_execution_mode')

            task_id = task.get('task_type') or ('source' if mode == 'source_low' else 'navigation')
            ui_candidates = resolve_runtime_candidates(task_id=task_id, provider_hint='deepseek')
            if ui_candidates:
                from app.llm.slot_health import record_runtime_slot_status

                for idx, cand in enumerate(ui_candidates):
                    extra_ui = build_extra_body_for_profile(cand)
                    try:
                        with OpenAI(api_key=cand['api_key'], base_url=cand['base_url'],
                                    max_retries=0, timeout=600) as client:
                            call_kw = dict(
                                model=cand['model_name'], temperature=0,
                                max_tokens=int(cand['max_tokens']),
                                response_format={'type': 'json_object'},
                                messages=_messages(task),
                            )
                            if extra_ui:
                                call_kw['extra_body'] = extra_ui
                            result = send(client.chat.completions.create, **call_kw)
                    except Exception as error:
                        status = _http_status(error)
                        if status == 402:
                            record_runtime_slot_status(cand['provider'], idx + 1, 'quota_exhausted_402')
                        elif status in {401, 403}:
                            record_runtime_slot_status(cand['provider'], idx + 1, 'auth_forbidden_403')
                        elif status == 429:
                            record_runtime_slot_status(cand['provider'], idx + 1, 'rate_limited_429')
                        if status in {402, 429} and idx + 1 < len(ui_candidates):
                            continue
                        error.news_account_id = cand['profile_id']
                        error.news_account_wait_seconds = 0
                        raise
                    record_runtime_slot_status(cand['provider'], idx + 1, 'healthy')
                    choice = result.choices[0]
                    if choice.finish_reason != 'stop' or not isinstance(choice.message.content, str) or not choice.message.content.strip():
                        raise ValueError('incomplete_response')
                    return {'raw': choice.message.content, 'model': result.model, 'account_id': cand['profile_id'],
                            'account_wait_seconds': 0,
                            'usage': result.usage.model_dump() if result.usage else None}

            if not keys or pool is None:
                raise AccountsUnavailable('deepseek_accounts_unavailable')
            extra = dict(model.get('extra_params', {}))
            if mode == 'source_low':
                extra.update(thinking={'type': 'enabled'}, reasoning_effort='low')
            waiting = time.monotonic()
            while True:
                with health_lock:
                    excluded = set(disabled)
                if len(excluded) == len(keys):
                    raise AccountsUnavailable('deepseek_accounts_unavailable')
                with pool.lease(timeout=600, excluded=excluded) as account_id:
                    with health_lock:
                        if account_id in disabled:
                            continue  # Capacity selection changed; no request was sent.
                    wait_seconds = time.monotonic() - waiting
                    try:
                        with OpenAI(api_key=keys[int(account_id)], base_url=model['api_endpoint'],
                                    max_retries=0, timeout=600) as client:
                            result = send(client.chat.completions.create,model='deepseek-flash', temperature=0,
                                max_tokens=int(model['max_output']), extra_body=extra,
                                response_format={'type':'json_object'}, messages=_messages(task))
                    except Exception as error:
                        if _http_status(error) in {401, 402, 403}:
                            with health_lock:
                                disabled.add(account_id)
                        error.news_account_id = account_id
                        error.news_account_wait_seconds = wait_seconds
                        raise
                    break
            choice = result.choices[0]
            if choice.finish_reason != 'stop' or not isinstance(choice.message.content, str) or not choice.message.content.strip():
                raise ValueError('incomplete_response')
            return {'raw':choice.message.content, 'model':result.model, 'account_id':account_id,
                    'account_wait_seconds':wait_seconds,
                    'usage':result.usage.model_dump() if result.usage else None}

        def ark(task):
            from app.shared.llm.ark_messages import call_ark_messages
            return call_ark_messages(config, _messages(task),
                max_tokens=16384, response_format={'type': 'json_object'})
        def primary_unavailable():
            if resolve_runtime_candidates(provider_hint='deepseek'):
                return False
            with health_lock:
                return len(disabled) == len(keys)
        return cls(primary=primary, ark=ark, primary_unavailable=primary_unavailable)
