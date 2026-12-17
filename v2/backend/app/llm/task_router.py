from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.shared.llm.key_pool import KeyPool
from app.shared.llm.llm_gateway import LLMGateway, get_gateway
from app.shared.llm.task_router import (
    LLMTask,
    LLMTaskRouter,
    classify_llm_error,
)

from app.llm import task_store
from app.llm.prompts import bind_task_contract


class V2LLMTaskRouter(LLMTaskRouter):
    """V2 LLM router with V2-owned task audit and cache persistence.

    Provider selection, rate limiting, retries and model compatibility continue
    to use the maintained shared implementation. Persistence is deliberately
    overridden so new V2 tasks never write to the legacy database.
    """

    def __init__(
        self,
        gateway: Optional[LLMGateway] = None,
        config_path: str = "config/llm_routing.yaml",
    ) -> None:
        self.gateway = gateway or get_gateway()
        self.config_path = str(config_path)
        self.pool = KeyPool(gateway=self.gateway, config_path=self.config_path)
        self.runtime = self.pool.get_runtime_settings()
        task_store.ensure_schema()
        self.cache_reconcile = {
            "scope": "v2_llm_task_run",
            "changed": False,
            "invalidated": 0,
        }
        self.cache_hygiene = {"empty_invalidated": 0}

    def _insert_run(
        self,
        task: LLMTask,
        model: str,
        key_slot: str,
        status: str,
        selection_reason: str = "",
    ) -> int:
        return task_store.insert_run(
            task,
            model=model,
            key_slot=key_slot,
            status=status,
            selection_reason=selection_reason,
        )

    def _update_run(
        self,
        run_id: int,
        status: str,
        latency_ms: int = 0,
        error_text: str = "",
    ) -> None:
        text = str(error_text or "")
        output_text = None
        stored_error = text
        if status == "success" and text.startswith("cache_store:"):
            output_text = text[len("cache_store:"):]
            stored_error = ""
        task_store.update_run(
            run_id,
            status=status,
            latency_ms=latency_ms,
            error_text=stored_error,
            output_text=output_text,
            error_category="" if status == "success" else classify_llm_error(stored_error),
        )

    def _lookup_cached_result(self, task: LLMTask) -> Optional[Dict[str, object]]:
        if not self._cache_enabled():
            return None
        return task_store.lookup_cached_result(task, self._cache_ttl_sec())

    def _record_cache_hit(self, task: LLMTask, cached: Dict[str, object]) -> Dict[str, object]:
        run_id = self._insert_run(
            task,
            str(cached.get("model") or ""),
            "router_cache",
            "running",
            selection_reason="router_cache",
        )
        content = str(cached.get("error_text") or "")
        task_store.update_run(
            run_id,
            status="success",
            latency_ms=0,
            error_text="",
            output_text=content,
            cache_hit=True,
        )
        return self._build_result(
            task,
            status="success",
            content=content,
            model=str(cached.get("model") or ""),
            key_slot="router_cache",
            latency_ms=0,
            error_text=f"cache_hit_from:{cached.get('key_slot') or '-'}#{cached.get('run_id') or 0}",
            cache_hit=True,
            cache_age_sec=int(cached.get("cache_age_sec") or 0),
            selection_reason="router_cache",
            run_id=run_id,
        )

    def _allow_gateway_fallback(self, task: LLMTask) -> bool:
        # Creation callers, domain wizard, and edge role classification run single-slot DeepSeek without fallback.
        return task.task_type not in {
            'L0a_domain_wizard',
            'object_identity_resolve_v1', 'object_profile_extract_v1', 'object_relation_proposal_v1',
            'object_edge_role_classify_v1',
        }

    def run_task(self, task: LLMTask) -> Dict[str, object]:
        """Validate and bind the V2 prompt/schema contract before routing."""
        if task.task_type == 'L5_research_event_report':
            raise ValueError('research_report_requires_validated_report_runner')
        return super().run_task(bind_task_contract(task))

    def run_report_task(self, task: LLMTask, validate) -> Dict[str, object]:
        from app.llm.report_runner import run_report_task
        return run_report_task(self, task, validate)


__all__ = ["LLMTask", "V2LLMTaskRouter"]
