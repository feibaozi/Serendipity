"""LLM Gateway — 统一入口, 路由+降级+成本追踪, 18模型全预留"""

import os
from app.db.connection import get_project_root
from app.shared.llm.observation import send
import yaml
import time
from pathlib import Path
from typing import Optional

try:
    from dotenv import dotenv_values, load_dotenv
except ImportError:  # pragma: no cover - optional dependency guard
    dotenv_values = None
    load_dotenv = None

from app.shared.logger import logger
from app.shared.llm.cost_tracker import CostTracker
from app.shared.llm.compat_checker import check_compatibility


class LLMGateway:
    """LLM 统一网关 — 支持18个模型，按 api_key_env 读取凭证"""

    def __init__(self, config_path: str = "config/llm_routing.yaml"):
        cfg = Path(config_path)
        if not cfg.is_absolute() and not cfg.exists():
            candidate = get_project_root() / cfg
            if candidate.exists():
                cfg = candidate
        self.config_path = cfg
        self.routing = []
        self.models = {}
        self.monthly_budget = 10000
        self.over_budget_policy = "continue"
        self._cost_month = 0.0
        self.cost_tracker = CostTracker(monthly_budget_cny=self.monthly_budget)
        self.project_env_path = get_project_root() / ".env"
        self._load_project_env()
        self._reload()

    def _reload(self):
        if self.config_path.exists():
            raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
            self.routing = raw.get("routing", [])
            self.models = raw.get("available_models", {})
            self.monthly_budget = raw.get("monthly_budget_cny", 10000)
            self.over_budget_policy = raw.get("over_budget_policy", "continue")

    # ── 活跃模型筛选 ──

    @staticmethod
    def _provider_hint_for_env(env_key_name: str) -> Optional[str]:
        if 'DEEPSEEK' in env_key_name:
            return 'deepseek'
        if 'DASHSCOPE' in env_key_name:
            return 'qwen'
        if 'VOLCENGINE' in env_key_name or 'ARK' in env_key_name:
            return 'volcengine_ark'
        if 'ZHIPU' in env_key_name:
            return 'zhipu'
        return None

    def _get_active_models(self) -> dict:
        """返回 active=true 且有 API Key（.env 或 UI 凭证池）的模型"""
        from app.llm.profile_store import resolve_runtime_candidates

        active = {}
        for mid, m in self.models.items():
            if not m.get('active', True):
                continue
            key_env = str(m.get('api_key_env') or '')
            if key_env and not os.getenv(key_env):
                prov = self._provider_hint_for_env(key_env)
                if not prov or not resolve_runtime_candidates(provider_hint=prov):
                    continue  # 未配置Key且无UI激活凭证, 跳过
            active[mid] = m
        return active

    def get_active_model_ids(self) -> list:
        return sorted(self._get_active_models().keys())

    def get_inactive_model_ids(self) -> list:
        active = set(self.get_active_model_ids())
        return sorted(mid for mid in self.models if mid not in active)

    def is_model_active(self, model_id: str) -> bool:
        return model_id in self._get_active_models()

    def get_task_chain(self, task_id: str) -> list:
        rule = self._find_rule(task_id)
        if not rule:
            return []
        override = self._find_override(task_id, rule)
        llm_chain = override.get('llm_chain', rule.get('llm_chain', []))
        active = self._get_active_models()
        result = []
        for entry in sorted(llm_chain, key=lambda e: e.get('priority', 99)):
            model_id = entry.get('model')
            if model_id in active:
                result.append(model_id)
        return result

    def get_task_temperature(self, task_id: str, temperature: Optional[float] = None) -> float:
        rule = self._find_rule(task_id)
        if not rule:
            return 0.3 if temperature is None else temperature
        override = self._find_override(task_id, rule)
        return temperature if temperature is not None else override.get('temperature', rule.get('temperature', 0.3))

    def call_model(self, model_id: str, messages: list, temperature: Optional[float] = None, task_id: str = 'unknown', **kwargs) -> str:
        if not self.is_model_active(model_id):
            raise RuntimeError(f'Model {model_id} is inactive or missing credentials')
        compat_warnings = check_compatibility(task_id, model_id)
        if any(w.startswith('CRITICAL') for w in compat_warnings):
            raise RuntimeError(f'Model {model_id} is incompatible with {task_id}: {compat_warnings}')
        actual_temp = self.get_task_temperature(task_id, temperature)
        return self._call_model(model_id, messages, actual_temp, task_id=task_id, **kwargs)

    def call_model_response(self, model_id: str, messages: list, temperature: Optional[float] = None,
                            task_id: str = 'unknown', **kwargs) -> dict:
        """Return the SDK receipt; the caller owns completion and application admission."""
        if not self.is_model_active(model_id):
            raise RuntimeError(f'Model {model_id} is inactive or missing credentials')
        if any(w.startswith('CRITICAL') for w in check_compatibility(task_id, model_id)):
            raise RuntimeError(f'Model {model_id} is incompatible with {task_id}')
        return self._request_openai_response(model_id, messages,
            self.get_task_temperature(task_id, temperature), task_id=task_id, max_retries=0, **kwargs)

    # ── 调用 ──

    def chat(self, task_id: str, messages: list, temperature: Optional[float] = None, **kwargs) -> str:
        rule = self._find_rule(task_id)
        if not rule:
            return self._degrade(task_id, messages)

        # ── Budget check ──
        if self.cost_tracker.is_over_budget():
            logger.warning(f"[LLM] Monthly budget ¥{self.monthly_budget} exhausted. Policy: {self.over_budget_policy}")
            if self.over_budget_policy == "block":
                return self._degrade(task_id, messages)
            elif self.over_budget_policy == "degrade_to_free":
                free_model = self._find_free_model()
                if free_model:
                    try:
                        return self._call_model(free_model, messages, temperature or 0.3, task_id=task_id, **kwargs)
                    except Exception:
                        pass
                return self._degrade(task_id, messages)
            # "continue" — fall through to normal routing

        override = self._find_override(task_id, rule)
        llm_chain = override.get('llm_chain', rule.get('llm_chain', []))
        temp = temperature if temperature is not None else override.get('temperature', rule.get('temperature', 0.3))

        active = self._get_active_models()
        for entry in sorted(llm_chain, key=lambda e: e.get('priority', 99)):
            model_id = entry.get('model')
            if model_id not in active:
                continue
            # ── Compatibility check ──
            compat_warnings = check_compatibility(task_id, model_id)
            has_critical = any(w.startswith("CRITICAL") for w in compat_warnings)
            if has_critical:
                logger.debug(f"[LLM] Skipping {model_id} for {task_id} (incompatible: {compat_warnings})")
                continue
            try:
                result = self._call_model(model_id, messages, temp, task_id=task_id, **kwargs)
                logger.debug(f"[LLM] {task_id} -> {model_id} OK")
                return result
            except Exception as e:
                logger.warning(f"[LLM] {task_id} -> {model_id} FAILED: {e}")
                continue

        return self._degrade(task_id, messages)

    def _find_rule(self, task_id: str) -> Optional[dict]:
        for rule in self.routing:
            for t in rule.get('tasks', []):
                # Prefix match: "L0a_domain_wizard" matches "L0a"
                if task_id == t or task_id.startswith(t + '_'):
                    return rule
        return None

    def _find_override(self, task_id: str, rule: dict) -> dict:
        overrides = rule.get('overrides', {}) or {}
        if task_id in overrides:
            return overrides.get(task_id, {}) or {}
        for key, payload in overrides.items():
            key_text = str(key or '').strip()
            if key_text and task_id.startswith(key_text + '_'):
                return payload or {}
        return {}

    def _call_model(self, model_id: str, messages: list, temperature: float, task_id: str = "unknown", **kwargs) -> str:
        model = self.models.get(model_id, {})

        if model_id == 'ark-deepseek':
            from app.shared.llm.ark_messages import call_ark_messages
            reply = call_ark_messages(
                {key: self._env_value(key) for key in
                 ('ARK_READING_API_KEY', 'ARK_READING_MODEL', 'ARK_READING_MESSAGES_URL')},
                messages, max_tokens=min(kwargs.get('max_tokens', 2000), model['max_output']),
                response_format=kwargs.get('response_format'), temperature=temperature)
            usage = reply.get('usage') or {}
            tokens_in, tokens_out = usage.get('input_tokens', 0), usage.get('output_tokens', 0)
            cost = (tokens_in * model['cost_per_1m_input'] + tokens_out * model['cost_per_1m_output']) / 1_000_000
            self._cost_month += cost
            self.cost_tracker.record(task_id=task_id, model_id=model_id,
                                     tokens_in=tokens_in, tokens_out=tokens_out, cost=cost)
            return reply['raw']

        try:
            reply = self._request_openai_response(model_id, messages, temperature, task_id=task_id, **kwargs)
            if not reply['content'].strip():
                raise RuntimeError('Empty content returned')
            return reply['content']
        except ImportError:
            raise RuntimeError("openai package not installed. pip install openai")
        except Exception as e:
            raise RuntimeError(f"Model {model_id} call failed: {e}")

    def _resolve_deepseek_key_slots(self, model: dict) -> list[tuple[int, str]]:
        """Discover configured numbered DeepSeek API key slots without exposing key values."""
        self._load_project_env()
        slots: list[tuple[int, str]] = []
        primary = self._env_value('DEEPSEEK_API_KEY', '').strip()
        if primary:
            slots.append((1, primary))
        for idx in (2, 3, 4):
            val = self._env_value(f'DEEPSEEK_API_KEY_{idx}', '').strip()
            if val:
                slots.append((idx, val))
        return slots

    @staticmethod
    def _classify_http_slot_status(error: Exception) -> str | None:
        status_code = getattr(error, 'status_code', None)
        text = str(error or '').lower()
        if status_code == 402 or '402' in text or 'insufficient balance' in text or 'quota' in text:
            return 'quota_exhausted_402'
        if status_code in {401, 403} or '401' in text or '403' in text or 'unauthorized' in text or 'forbidden' in text:
            return 'auth_forbidden_403'
        if status_code == 429 or '429' in text or 'rate limit' in text or 'too many requests' in text:
            return 'rate_limited_429'
        return None

    def _request_openai_response(self, model_id, messages, temperature, *, task_id,
                                max_retries=None, **kwargs):
        from openai import OpenAI
        from app.llm.profile_store import build_extra_body_for_profile, resolve_runtime_candidates
        from app.llm.slot_health import record_runtime_slot_status

        model = self.models[model_id]
        env_key_name = str(model.get('api_key_env') or '')
        provider_hint = self._provider_hint_for_env(env_key_name)
        ui_candidates = resolve_runtime_candidates(task_id=task_id, provider_hint=provider_hint)

        # Build unified dispatch candidates:
        # (slot_index, api_key, base_url, model_name, max_tokens, extra_body, provider_label, is_ui_profile)
        dispatch_candidates: list[tuple[int, str, str, str, int, dict | None, str, bool]] = []
        if ui_candidates:
            for idx, cand in enumerate(ui_candidates, start=1):
                # Honor user-configured UI profile max_tokens directly; never clamp downward by legacy caller defaults.
                budget = max(1, int(cand.get('max_tokens') or 16384))
                extra = build_extra_body_for_profile(cand) or None
                dispatch_candidates.append((
                    idx,
                    cand['api_key'],
                    cand['base_url'],
                    cand['model_name'],
                    budget,
                    extra,
                    str(cand.get('provider') or 'custom'),
                    True,
                ))
        else:
            budget = min(kwargs.get('max_tokens', 2000), model.get('max_output', 4096))
            is_deepseek_official = (
                model.get('api_key_env') == 'DEEPSEEK_API_KEY'
                and 'deepseek.com' in str(model.get('api_endpoint') or '').lower()
            )
            key_candidates = (
                self._resolve_deepseek_key_slots(model)
                if is_deepseek_official
                else [(1, self._resolve_api_key(model))]
            )
            if not key_candidates:
                key_candidates = [(1, self._resolve_api_key(model))]
            effective_base_url = model.get('api_endpoint', 'https://api.deepseek.com/v1')
            effective_model_name = model.get('actual_model_name') or model_id
            effective_extra_params = model.get('extra_params')
            for slot_index, api_key in key_candidates:
                dispatch_candidates.append((
                    slot_index,
                    api_key,
                    effective_base_url,
                    effective_model_name,
                    budget,
                    effective_extra_params,
                    'deepseek' if is_deepseek_official else (provider_hint or 'custom'),
                    False,
                ))

        last_error: Exception | None = None
        for idx_pos, (slot_index, api_key, base_url, eff_model, budget, extra_params, prov_label, is_ui) in enumerate(dispatch_candidates):
            call_kwargs = {'model': eff_model, 'messages': messages,
                           'temperature': max(temperature, model.get('min_temperature', 0.0)),
                           'max_tokens': budget}
            if extra_params:
                call_kwargs['extra_body'] = extra_params
            if kwargs.get('response_format') and model.get('supports_json_mode', True):
                call_kwargs['response_format'] = kwargs['response_format']

            receipt = {'requested_model': model_id, 'sent_max_tokens': budget,
                       'finish_reason': None, 'usage': None, 'request_id': None}
            if prov_label == 'deepseek':
                receipt['deepseek_slot_index'] = slot_index
            client_options = {'base_url': base_url, 'api_key': api_key}
            if max_retries is not None:
                client_options['max_retries'] = max_retries
            started = time.monotonic()
            try:
                with OpenAI(**client_options) as client:
                    response = send(client.chat.completions.create, **call_kwargs)
                choice = response.choices[0] if response.choices else None
                usage = response.usage.model_dump(mode='json') if response.usage is not None else None
                receipt.update(model=response.model, http_status=200,
                    finish_reason=choice.finish_reason if choice else None,
                    content=(choice.message.content or '') if choice else '', usage=usage,
                    request_id=getattr(response, '_request_id', None), seconds=time.monotonic() - started)
                if prov_label == 'deepseek':
                    record_runtime_slot_status('deepseek', slot_index, 'healthy')
                # Empty/truncated answers can still incur usage; record before admission.
                if usage is not None:
                    tokens_in, tokens_out = usage['prompt_tokens'], usage['completion_tokens']
                    cost = (tokens_in * model.get('cost_per_1m_input', 1) +
                            tokens_out * model.get('cost_per_1m_output', 3)) / 1_000_000
                    self._cost_month += cost
                    self.cost_tracker.record(task_id=task_id, model_id=model_id,
                                             tokens_in=tokens_in, tokens_out=tokens_out, cost=cost)
                return receipt
            except Exception as error:
                receipt.update(http_status=getattr(error, 'status_code', None),
                               request_id=getattr(error, 'request_id', None),
                               error_type=type(error).__name__, seconds=time.monotonic() - started)
                error.model_response = receipt
                last_error = error
                slot_status = self._classify_http_slot_status(error)
                if prov_label == 'deepseek' and slot_status is not None:
                    record_runtime_slot_status('deepseek', slot_index, slot_status)
                if idx_pos + 1 < len(dispatch_candidates):
                    if is_ui and slot_status in {'quota_exhausted_402', 'rate_limited_429'}:
                        logger.warning(f"[LLM] UI profile #{slot_index} returned {slot_status}; failing over to backup profile")
                        continue
                    if (not is_ui) and prov_label == 'deepseek' and slot_status == 'quota_exhausted_402':
                        logger.warning(f"[LLM] DeepSeek slot #{slot_index} returned 402; rotating to slot #{dispatch_candidates[idx_pos + 1][0]}")
                        continue
                raise
        assert last_error is not None
        raise last_error

    def _load_project_env(self) -> None:
        if load_dotenv is not None and self.project_env_path.exists():
            load_dotenv(dotenv_path=self.project_env_path, override=True)

    def _env_value(self, key: str, default: str = '') -> str:
        if not key:
            return default
        if dotenv_values is not None and self.project_env_path.exists():
            value = (dotenv_values(self.project_env_path).get(key) or '').strip()
            if value:
                os.environ[key] = value
                return value
        return os.getenv(key, default)

    def _resolve_api_key(self, model: dict) -> str:
        self._load_project_env()
        key_env = model.get('api_key_env', '')
        if key_env:
            val = self._env_value(key_env, '')
            if val:
                return val
        provider = model.get('provider', '').lower()
        if 'deepseek' in provider:
            return self._env_value('DEEPSEEK_API_KEY', '')
        if 'agnes' in model.get('note', '').lower() or model.get('api_key_env') == 'AGNES_API_KEY':
            return self._env_value('AGNES_API_KEY', self._env_value('DEEPSEEK_API_KEY', ''))
        if 'zhipu' in provider or 'bigmodel' in provider or '智谱' in provider:
            return self._env_value('ZHIPU_API_KEY', '')
        if 'dashscope' in provider or 'qwen' in provider or '通义' in provider or '阿里' in provider:
            return self._env_value('DASHSCOPE_API_KEY', '')
        if 'xfyun' in provider or '讯飞' in provider:
            return self._env_value('XFYUN_API_KEY', '')
        if 'nvidia' in provider:
            return self._env_value('NVIDIA_API_KEY', '')
        if 'volc' in provider or 'volcengine' in provider or '火山' in provider or '豆包' in provider:
            return self._env_value('VOLCENGINE_API_KEY', '')
        if 'mistral' in provider:
            return self._env_value('MISTRAL_API_KEY', '')
        if 'upstage' in provider or 'solar' in provider:
            return self._env_value('UPSTAGE_API_KEY', '')
        if 'ollama' in provider or '本地' in provider or 'localhost' in model.get('api_endpoint', ''):
            return 'ollama'
        return ''

    def _find_free_model(self) -> Optional[str]:
        """Find a model with zero cost for degraded mode."""
        for mid, m in self.models.items():
            if m.get('active', True) and m.get('cost_per_1m_input', 1) == 0 and m.get('cost_per_1m_output', 1) == 0:
                key_env = m.get('api_key_env', '')
                if not key_env or self._env_value(key_env, ''):
                    return mid
        return None

    def _degrade(self, task_id: str, messages: list) -> str:
        last_msg = messages[-1]['content'] if messages else ''
        return f"[Degraded] LLM unavailable for {task_id}. Query: {last_msg[:100]}..."

    # ── 健康检查 ──

    def health_check_all(self) -> dict:
        results = {}
        for model_id, model in self.models.items():
            if not model.get('active', True):
                results[model_id] = {"status": "inactive", "latency_ms": None, "error": "marked inactive in config"}
                continue
            key_env = model.get('api_key_env', '')
            if key_env and not os.getenv(key_env):
                results[model_id] = {"status": "no_key", "latency_ms": None, "error": f"env var {key_env} not set"}
                continue
            try:
                start = time.time()
                self._call_model(model_id, [{"role": "user", "content": "reply OK"}], 0.0, max_tokens=10)
                latency_ms = int((time.time() - start) * 1000)
                results[model_id] = {"status": "connected", "latency_ms": latency_ms, "note": "reasoning model (content may be empty for simple prompts)" if model.get("supports_reasoning") else None}
            except Exception as e:
                results[model_id] = {"status": "disconnected", "error": str(e)[:100]}
        return results

    def get_monthly_cost(self) -> float:
        return round(self._cost_month, 2)

    def get_cost_summary(self) -> dict:
        """返回成本追踪摘要"""
        return self.cost_tracker.summary()

    def get_model_summary(self) -> dict:
        """返回模型总览"""
        active = self.get_active_model_ids()
        inactive = self.get_inactive_model_ids()
        return {
            "total": len(self.models),
            "active": len(active),
            "inactive": len(inactive),
            "active_list": active,
            "inactive_list": inactive,
            "routing_rules": len(self.routing),
            "monthly_budget": self.monthly_budget,
            "monthly_cost": self.get_monthly_cost(),
            "over_budget": self.cost_tracker.is_over_budget(),
        }


_gateway: Optional[LLMGateway] = None

def get_gateway() -> LLMGateway:
    global _gateway
    if _gateway is None:
        _gateway = LLMGateway()
    return _gateway
