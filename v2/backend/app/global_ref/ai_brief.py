"""Optional manual on-demand LLM thematic brief for 06 External Reference (Package E5).

Strict guardrails:
- NEVER called automatically; API endpoint enforces `confirm_paid_llm=true` (HTTP 403 otherwise).
- Routes exclusively through the unified DPAPI credential pool (`load_shared_router()`)
  and writes back outcomes to `app.llm.slot_health.record_task_result_slot_status`.
- Prompts strictly instruct the LLM to preserve Glass-Box discipline (no buy/sell signals,
  cite only provided factual metrics, rules, and local news).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.global_ref.impact_rules import evaluate_rule_reading, search_related_local_news
from app.global_ref.queries import CATEGORY_LABELS, get_item_detail
from app.llm.runtime import friendly_error, load_shared_router
from app.llm.slot_health import record_task_result_slot_status


def run_global_ref_ai_brief(
    category: str,
    key: str,
    *,
    user_question: str | None = None,
    qdc_root: str | Path | None = None,
    cockpit_db_path: str | Path | None = None,
) -> dict[str, Any]:
    detail = get_item_detail(category, key, qdc_root=qdc_root, cockpit_db_path=cockpit_db_path, series_limit=60)
    if detail.get("status") != "available":
        return {
            "ok": False,
            "data": None,
            "error": f"当前外部参考标的暂不可用：{detail.get('reason') or detail.get('status')}",
        }

    rule_reading = evaluate_rule_reading(detail)
    related_news = search_related_local_news(
        category, key, str(detail.get("label") or key), limit=5, qdc_root=qdc_root
    )

    fact_bundle = {
        "category": CATEGORY_LABELS.get(category, category),
        "key": key,
        "label": detail.get("label"),
        "as_of": detail.get("as_of"),
        "metrics": detail.get("metrics"),
        "glassbox_substitution": (detail.get("glassbox") or {}).get("substitution"),
        "rule_reading": rule_reading,
        "related_news": [
            {"date": n["available_date"], "source": n["source"], "title": n["title"]}
            for n in related_news
        ],
    }

    system_prompt = (
        "你是 Serendipity 玻璃箱投研助手。请仅基于提供的 QDC 客观观测数据、规则拆解与本地新闻，"
        "用中文撰写一段结构精炼的专题研判，包含：1) 核心事实与分位定位；2) 对 A 股相关板块/产业链的传导机制与约束边界；"
        "3) 后续需要持续跟踪的客观指标。严禁输出买卖建议、目标价或黑箱评分；如存在披露滞后（如 13F 45 天滞后、季报滞后）必须明确提醒。"
    )
    user_prompt = f"外部参考事实包（JSON）：\n{json.dumps(fact_bundle, ensure_ascii=False)}"
    if user_question and user_question.strip():
        user_prompt += f"\n\n用户补充关注问题：{user_question.strip()[:400]}"

    try:
        LLMTask, build_router, llm_error_label = load_shared_router()
    except Exception:
        category_err = "provider_error"
        return {
            "ok": False,
            "data": {"status": "error", "error_category": category_err, "message": friendly_error(category_err)},
            "error": friendly_error(category_err),
        }

    result = build_router().run_task(
        LLMTask(
            task_type="L5_daily_brief_comment",
            domain_id="__global_ref__",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.15,
            max_tokens=1200,
            metadata={
                "surface": "v2_global_ref_ai_brief",
                "category": category,
                "key": key,
                "as_of": detail.get("as_of"),
            },
        )
    )
    record_task_result_slot_status(result, default_provider="deepseek")
    if result.get("status") != "success":
        err_cat = str(result.get("error_category") or "provider_error")
        msg = friendly_error(err_cat)
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": err_cat,
                "message": msg,
                "caption": f"LLM 状态：{llm_error_label(err_cat)}",
            },
            "error": msg,
        }

    return {
        "ok": True,
        "data": {
            "status": "success",
            "category": category,
            "key": key,
            "label": detail.get("label"),
            "as_of": detail.get("as_of"),
            "content": str(result.get("content") or "").strip(),
            "model": str(result.get("model") or ""),
            "key_slot": str(result.get("key_slot") or ""),
            "llm_calls": 1,
        },
        "error": None,
    }
