from __future__ import annotations

import os
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Dict, Iterable, List, Optional

import yaml

from app.db.connection import get_project_root
from app.shared.llm.llm_gateway import LLMGateway, get_gateway
from app.shared.llm.observation import CapacityObserver


@dataclass
class KeySlot:
    slot_id: str
    model_id: str
    api_key_env: str = ""
    enabled: bool = True
    max_concurrency: int = 1
    requests_per_minute: int = 30
    task_types: List[str] = field(default_factory=list)
    domain_allowlist: List[str] = field(default_factory=list)
    failure_threshold: int = 3
    cooldown_sec: int = 120
    priority: int = 100
    _semaphore: BoundedSemaphore = field(init=False, repr=False)
    _lock: Lock = field(init=False, repr=False)
    _request_times: deque = field(init=False, repr=False)
    _active: int = field(default=0, init=False, repr=False)
    _consecutive_failures: int = field(default=0, init=False, repr=False)
    _circuit_opened_until: float = field(default=0.0, init=False, repr=False)
    _last_error: str = field(default="", init=False, repr=False)

    def __post_init__(self) -> None:
        self.max_concurrency = max(1, int(self.max_concurrency or 1))
        self.requests_per_minute = max(1, int(self.requests_per_minute or 1))
        self.failure_threshold = max(1, int(self.failure_threshold or 1))
        self.cooldown_sec = max(1, int(self.cooldown_sec or 1))
        self.priority = int(self.priority or 100)
        self._semaphore = BoundedSemaphore(self.max_concurrency)
        self._lock = Lock()
        self._request_times = deque()
        self._observation = CapacityObserver(self.slot_id,self.max_concurrency,provider=self.model_id,
            configured_enabled=self.enabled,requests_per_minute=self.requests_per_minute)

    def matches(self, task_type: str, domain_id: Optional[str], model_candidates: Optional[Iterable[str]]) -> bool:
        if not self.enabled:
            return False
        if self.circuit_state == "open":
            return False
        if model_candidates and self.model_id not in set(model_candidates):
            return False
        if self.task_types and task_type not in self.task_types:
            return False
        if self.domain_allowlist and domain_id and domain_id not in self.domain_allowlist:
            return False
        if self.api_key_env and not os.getenv(self.api_key_env):
            return False
        return True

    def acquire(self, timeout: float) -> bool:
        self._observation.waiting()
        ok = self._semaphore.acquire(timeout=timeout)
        self._observation.acquired(ok)
        if not ok:
            return False
        with self._lock:
            self._active += 1
        return True

    def release(self) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
        self._semaphore.release()
        self._observation.released()

    def wait_for_rate_window(self) -> None:
        self._observation.state('waiting_rate')
        while True:
            now = time.time()
            with self._lock:
                while self._request_times and now - self._request_times[0] >= 60:
                    self._request_times.popleft()
                if len(self._request_times) < self.requests_per_minute:
                    self._request_times.append(now)
                    self._observation.state('running')
                    return
                wait_seconds = max(0.05, 60 - (now - self._request_times[0]))
            time.sleep(min(wait_seconds, 1.0))

    def record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0
            self._circuit_opened_until = 0.0
            self._last_error = ""

    def record_failure(self, error_text: str) -> None:
        now = time.time()
        with self._lock:
            self._consecutive_failures += 1
            self._last_error = str(error_text or "")[:200]
            if self._consecutive_failures >= self.failure_threshold:
                self._circuit_opened_until = now + self.cooldown_sec

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    @property
    def consecutive_failures(self) -> int:
        with self._lock:
            return self._consecutive_failures

    @property
    def cooldown_remaining_sec(self) -> int:
        with self._lock:
            remaining = max(0, int(self._circuit_opened_until - time.time()))
            if remaining <= 0 and self._circuit_opened_until:
                self._circuit_opened_until = 0.0
            return remaining

    @property
    def circuit_state(self) -> str:
        return "open" if self.cooldown_remaining_sec > 0 else "closed"

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error


class KeyPool:
    def __init__(self, gateway: Optional[LLMGateway] = None, config_path: str = "config/llm_routing.yaml") -> None:
        self.gateway = gateway or get_gateway()
        cfg = Path(config_path)
        if not cfg.is_absolute() and not cfg.exists():
            candidate = get_project_root() / cfg
            if candidate.exists():
                cfg = candidate
        self.config_path = cfg
        self.runtime = self._load_runtime_config()
        self.task_preferences = self._load_task_preferences()
        self.slots = self._build_slots()
        for slot in self.slots:
            slot._observation.register()

    def _load_runtime_config(self) -> Dict:
        if not self.config_path.exists():
            return {}
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        return raw.get("llm_runtime", {}) or {}

    def _load_task_preferences(self) -> Dict[str, Dict[str, object]]:
        raw = self.runtime.get("task_preferences") or {}
        normalized: Dict[str, Dict[str, object]] = {}
        for task_type, payload in raw.items():
            task_key = str(task_type or "").strip()
            if not task_key or not isinstance(payload, dict):
                continue
            domain_slot_overrides = {}
            for domain_id, slot_ids in (payload.get("domain_slot_overrides") or {}).items():
                clean_ids = [str(item) for item in (slot_ids or []) if str(item).strip()]
                if clean_ids:
                    domain_slot_overrides[str(domain_id)] = clean_ids
            normalized[task_key] = {
                "preferred_slots": [str(item) for item in (payload.get("preferred_slots") or []) if str(item).strip()],
                "preferred_models": [str(item) for item in (payload.get("preferred_models") or []) if str(item).strip()],
                "domain_slot_overrides": domain_slot_overrides,
            }
        return normalized

    def _build_slots(self) -> List[KeySlot]:
        configured_slots = self.runtime.get("key_slots") or []
        slots: List[KeySlot] = []
        default_failure_threshold = int(self.runtime.get("default_failure_threshold", 3) or 3)
        default_cooldown_sec = int(self.runtime.get("default_cooldown_sec", 120) or 120)
        if configured_slots:
            for item in configured_slots:
                model_id = str(item.get("model") or item.get("model_id") or "").strip()
                if not model_id or not self.gateway.models.get(model_id):
                    continue
                api_key_env = str(item.get("api_key_env") or self.gateway.models.get(model_id, {}).get("api_key_env") or "").strip()
                slots.append(
                    KeySlot(
                        slot_id=str(item.get("slot_id") or f"{model_id}_slot"),
                        model_id=model_id,
                        api_key_env=api_key_env,
                        enabled=bool(item.get("enabled", True)),
                        max_concurrency=int(item.get("max_concurrency", 1) or 1),
                        requests_per_minute=int(item.get("requests_per_minute", 30) or 30),
                        task_types=[str(v) for v in (item.get("task_types") or []) if str(v).strip()],
                        domain_allowlist=[str(v) for v in (item.get("domain_allowlist") or []) if str(v).strip()],
                        failure_threshold=int(item.get("failure_threshold", default_failure_threshold) or default_failure_threshold),
                        cooldown_sec=int(item.get("cooldown_sec", default_cooldown_sec) or default_cooldown_sec),
                        priority=int(item.get("priority", 100) or 100),
                    )
                )
        if slots:
            return slots

        default_rpm = int(self.runtime.get("default_requests_per_minute", 30) or 30)
        default_concurrency = int(self.runtime.get("default_max_concurrency", 1) or 1)
        for index, model_id in enumerate(self.gateway.get_active_model_ids(), start=1):
            model_cfg = self.gateway.models.get(model_id, {})
            slots.append(
                KeySlot(
                    slot_id=f"{model_id}_default",
                    model_id=model_id,
                    api_key_env=str(model_cfg.get("api_key_env") or ""),
                    enabled=True,
                    max_concurrency=default_concurrency,
                    requests_per_minute=default_rpm,
                    failure_threshold=default_failure_threshold,
                    cooldown_sec=default_cooldown_sec,
                    priority=index,
                )
            )
        return slots

    def get_runtime_settings(self) -> Dict:
        return {
            "default_timeout_sec": int(self.runtime.get("default_timeout_sec", 90) or 90),
            "retry_count": int(self.runtime.get("retry_count", 1) or 1),
            "retry_backoff_sec": float(self.runtime.get("retry_backoff_sec", 1.5) or 1.5),
            "max_workers": int(self.runtime.get("max_workers", 4) or 4),
            "governance_domain_workers": int(self.runtime.get("governance_domain_workers", 2) or 2),
            "governance_component_workers": int(self.runtime.get("governance_component_workers", 3) or 3),
            "default_failure_threshold": int(self.runtime.get("default_failure_threshold", 3) or 3),
            "default_cooldown_sec": int(self.runtime.get("default_cooldown_sec", 120) or 120),
            "cache_enabled": bool(self.runtime.get("cache_enabled", True)),
            "cache_ttl_sec": int(self.runtime.get("cache_ttl_sec", 900) or 0),
            "task_preferences_count": len(self.task_preferences),
        }

    def _get_task_preference(self, task_type: str) -> Dict[str, object]:
        return dict(self.task_preferences.get(str(task_type or ""), {}))

    def _slot_preference_rank(self, slot: KeySlot, task_type: str, domain_id: Optional[str], model_candidates: list[str]) -> tuple[int, int, int]:
        preference = self._get_task_preference(task_type)
        domain_slot_overrides = preference.get("domain_slot_overrides") or {}
        if domain_id and domain_id in domain_slot_overrides:
            domain_slots = list(domain_slot_overrides.get(domain_id) or [])
            if slot.slot_id in domain_slots:
                return (0, domain_slots.index(slot.slot_id), 0)
            return (1, 9999, 0)

        preferred_slots = list(preference.get("preferred_slots") or [])
        if slot.slot_id in preferred_slots:
            return (2, preferred_slots.index(slot.slot_id), 0)

        preferred_models = list(preference.get("preferred_models") or [])
        if slot.model_id in preferred_models:
            return (3, preferred_models.index(slot.model_id), 0)

        if model_candidates and slot.model_id in model_candidates:
            return (4, model_candidates.index(slot.model_id), 0)

        return (5, slot.priority, slot.priority)

    def get_selection_reason(self, slot: KeySlot, task_type: str, domain_id: Optional[str], model_candidates: Optional[Iterable[str]] = None) -> str:
        candidates = list(model_candidates or [])
        preference = self._get_task_preference(task_type)
        domain_slot_overrides = preference.get("domain_slot_overrides") or {}
        if domain_id and domain_id in domain_slot_overrides:
            domain_slots = list(domain_slot_overrides.get(domain_id) or [])
            if slot.slot_id in domain_slots:
                return "domain_override"

        preferred_slots = list(preference.get("preferred_slots") or [])
        if slot.slot_id in preferred_slots:
            return "preferred_slot"

        preferred_models = list(preference.get("preferred_models") or [])
        if slot.model_id in preferred_models:
            return "preferred_model"

        if candidates and slot.model_id in candidates:
            return "model_chain"

        return "slot_priority"

    def eligible_slots(self, task_type: str, domain_id: Optional[str], model_candidates: Optional[Iterable[str]] = None) -> List[KeySlot]:
        candidates = list(model_candidates or [])
        result = [slot for slot in self.slots if slot.matches(task_type, domain_id, candidates)]
        return sorted(
            result,
            key=lambda slot: (
                *self._slot_preference_rank(slot, task_type, domain_id, candidates),
                slot.active_count,
                slot.consecutive_failures,
                slot.priority,
                slot.slot_id,
            ),
        )

    def choose_slot(self, task_type: str, domain_id: Optional[str], model_candidates: Optional[Iterable[str]] = None) -> Optional[KeySlot]:
        slots = self.eligible_slots(task_type, domain_id, model_candidates)
        return slots[0] if slots else None

    def summarize_slots(self) -> List[Dict[str, object]]:
        rows = []
        for slot in self.slots:
            rows.append(
                {
                    "slot_id": slot.slot_id,
                    "model": slot.model_id,
                    "enabled": slot.enabled,
                    "api_key_env": slot.api_key_env or "-",
                    "priority": slot.priority,
                    "max_concurrency": slot.max_concurrency,
                    "requests_per_minute": slot.requests_per_minute,
                    "task_types": ", ".join(slot.task_types) if slot.task_types else "全部任务",
                    "domain_allowlist": ", ".join(slot.domain_allowlist) if slot.domain_allowlist else "全部领域",
                    "failure_threshold": slot.failure_threshold,
                    "cooldown_sec": slot.cooldown_sec,
                    "circuit_state": slot.circuit_state,
                    "cooldown_remaining_sec": slot.cooldown_remaining_sec,
                    "consecutive_failures": slot.consecutive_failures,
                    "active_count": slot.active_count,
                    "last_error": slot.last_error or "-",
                }
            )
        return rows
