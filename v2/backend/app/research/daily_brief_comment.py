from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from app.db.connection import get_conn, init_db
from app.llm.runtime import friendly_error, load_shared_router
from app.llm.slot_health import record_task_result_slot_status
from app.research.daily_brief import build_daily_research_brief


DAILY_BRIEF_COMMENT_VERSION = "daily_brief_comment_v1"
_MAX_FACT_CHARS = 12000


def _clip(value: Any, limit: int = 240) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else f"{text[:limit - 1]}…"


def _score(value: Any) -> float | None:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _json_loads(value: Any, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _domain_key(domain_id: str | None) -> str:
    return str(domain_id or "__market__").strip() or "__market__"


def _stored_row_to_data(row: Any) -> dict[str, Any]:
    domain_id = str(row["domain_id"])
    return {
        "comment_version": row["comment_version"],
        "status": row["status"],
        "trade_date": row["trade_date"],
        "domain_id": None if domain_id == "__market__" else domain_id,
        "content": row["content"],
        "sections": _json_loads(row["sections_json"], {}),
        "caption": row["caption"],
        "model": row["model"],
        "key_slot": row["key_slot"],
        "selection_reason": row["selection_reason"],
        "fallback_used": bool(row["fallback_used"]),
        "input_quality_status": row["input_quality_status"],
        "source_tables": _json_loads(row["source_tables_json"], []),
        "source_dates": _json_loads(row["source_dates_json"], {}),
        "persisted_at": row["updated_at"],
        "cache_source": "database",
    }


def load_stored_daily_brief_comment(
    *,
    trade_date: str,
    domain_id: str | None,
) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM daily_brief_comment_v2
            WHERE trade_date=? AND domain_id=? AND comment_version=? AND status='success'
            LIMIT 1
            """,
            (trade_date, _domain_key(domain_id), DAILY_BRIEF_COMMENT_VERSION),
        ).fetchone()
    finally:
        conn.close()
    return _stored_row_to_data(row) if row else None


def _persist_daily_brief_comment(data: dict[str, Any]) -> dict[str, Any]:
    init_db()
    now = _now()
    domain_key = _domain_key(data.get("domain_id"))
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO daily_brief_comment_v2
            (comment_id, trade_date, domain_id, comment_version, status, content,
             sections_json, caption, model, key_slot, selection_reason, fallback_used,
             input_quality_status, source_tables_json, source_dates_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"dbc-{data['trade_date']}-{domain_key}-{DAILY_BRIEF_COMMENT_VERSION}",
                data["trade_date"],
                domain_key,
                DAILY_BRIEF_COMMENT_VERSION,
                data["status"],
                data["content"],
                json.dumps(data.get("sections") or {}, ensure_ascii=False),
                data.get("caption") or "",
                data.get("model") or "",
                data.get("key_slot") or "",
                data.get("selection_reason") or "",
                int(bool(data.get("fallback_used"))),
                data.get("input_quality_status") or "unknown",
                json.dumps(data.get("source_tables") or [], ensure_ascii=False),
                json.dumps(data.get("source_dates") or {}, ensure_ascii=False),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT *
            FROM daily_brief_comment_v2
            WHERE trade_date=? AND domain_id=? AND comment_version=?
            LIMIT 1
            """,
            (data["trade_date"], domain_key, DAILY_BRIEF_COMMENT_VERSION),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise RuntimeError("daily brief comment was not persisted")
    return _stored_row_to_data(row)


def _fact_payload(data: dict[str, Any]) -> dict[str, Any]:
    market = data.get("market") or {}
    environment = market.get("environment") or {}
    breadth = market.get("breadth") or {}
    domain = data.get("domain") or {}
    explanation = data.get("explanation") or {}
    comparison = data.get("comparison") or {}
    review_hint = data.get("review_hint") or {}

    return {
        "trade_date": data.get("trade_date"),
        "domain_id": data.get("domain_id"),
        "input_quality_status": data.get("status"),
        "market": {
            "quality_status": market.get("quality_status"),
            "environment_date": environment.get("trade_date"),
            "environment_regime": environment.get("regime_label"),
            "environment_score": _score(environment.get("total_score")),
            "breadth_date": breadth.get("trade_date"),
            "up_count": breadth.get("up_count"),
            "down_count": breadth.get("down_count"),
            "limit_up_count": breadth.get("limit_up_count"),
            "limit_down_count": breadth.get("limit_down_count"),
        },
        "rule_judgment": {
            "verdict": (explanation.get("verdict") or {}).get("label"),
            "summary": _clip(explanation.get("summary"), 360),
            "drivers": [
                {
                    "label": item.get("label"),
                    "direction": item.get("direction"),
                    "value": _score(item.get("value")),
                    "rationale": _clip(item.get("rationale"), 180),
                    "source_date": item.get("source_date"),
                }
                for item in (explanation.get("drivers") or [])[:6]
            ],
        },
        "domain_summary": {
            "theme_count": domain.get("theme_count", 0),
            "opportunity_count": domain.get("opportunity_count", 0),
            "signal_count": domain.get("signal_count", 0),
            "action_counts": domain.get("action_counts") or {},
        },
        "top_themes": [
            {
                "name": item.get("theme_name"),
                "score": _score(item.get("total_score")),
                "stage": item.get("stage_label"),
                "snapshot_date": item.get("snapshot_date"),
            }
            for item in (domain.get("top_themes") or [])[:6]
        ],
        "top_chain_opportunities": [
            {
                "name": item.get("node_name"),
                "score": _score(item.get("total_score")),
                "layer": item.get("layer_name"),
                "snapshot_date": item.get("snapshot_date"),
            }
            for item in (domain.get("top_opportunities") or [])[:5]
        ],
        "priority_signals": [
            {
                "stock": item.get("stock_name") or item.get("stock_code"),
                "action": item.get("action_label"),
                "score": _score(item.get("total_score")),
                "snapshot_date": item.get("snapshot_date"),
                "reason": _clip(item.get("action_reason"), 160),
            }
            for item in (data.get("priority_signals") or [])[:6]
        ],
        "changes": {
            "previous_trade_date": comparison.get("previous_trade_date"),
            "theme_score_up": [
                _clip(item.get("theme_name"), 80)
                for item in (comparison.get("theme_changes") or {}).get("score_up", [])[:4]
            ],
            "theme_score_down": [
                _clip(item.get("theme_name"), 80)
                for item in (comparison.get("theme_changes") or {}).get("score_down", [])[:4]
            ],
            "stage_changed": [
                _clip(item.get("theme_name"), 80)
                for item in (comparison.get("theme_changes") or {}).get("stage_changed", [])[:4]
            ],
            "catalysts": [
                _clip(item.get("title"), 120)
                for item in (comparison.get("catalysts") or [])[:4]
            ],
        },
        "risk_flags": [
            {"label": item.get("label"), "severity": item.get("severity")}
            for item in (data.get("risk_flags") or [])[:8]
        ],
        "history_review": {
            "status": review_hint.get("status"),
            "review_count": review_hint.get("review_row_count", 0),
            "settled_count": review_hint.get("settled_count", 0),
            "max_snapshot_date": (review_hint.get("source_date_range") or {}).get("max_snapshot_date"),
        },
    }


def build_daily_brief_comment_messages(data: dict[str, Any]) -> list[dict[str, str]]:
    facts = json.dumps(_fact_payload(data), ensure_ascii=False, separators=(",", ":"))
    facts = facts[:_MAX_FACT_CHARS]
    system = """你是 Serendipity V2 的每日投研简报事实解读助手。

只允许依据用户消息中的系统事实，解释当日市场、领域、题材、产业链和动作信号。不得补造新闻、价格、资金、公司事实或数据来源；输入质量为 partial 或 blocked 时，必须先说明数据限制。不要给买入、卖出、仓位或交易指令。

请严格用以下四个 Markdown 二级标题输出，内容简洁、结论先行：
## 结论
## 主要驱动
## 风险与数据缺口
## 后续观察

每个部分最多 3 条；“后续观察”只写用户可以回到系统核查的事实或字段。"""
    user = f"以下是系统在 {data.get('trade_date') or '当前简报日'} 生成的事实输入：\n{facts}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _parse_sections(content: str) -> dict[str, str]:
    sections = {"结论": "", "主要驱动": "", "风险与数据缺口": "", "后续观察": ""}
    aliases = {
        "结论": "结论",
        "主要驱动": "主要驱动",
        "风险与数据缺口": "风险与数据缺口",
        "风险": "风险与数据缺口",
        "后续观察": "后续观察",
        "观察": "后续观察",
    }
    current = None
    for raw_line in str(content or "").splitlines():
        line = raw_line.strip()
        normalized = re.sub(r"^[#\s\d.、-]+", "", line).rstrip(":： ")
        if normalized in aliases:
            current = aliases[normalized]
            continue
        if current and line:
            sections[current] = f"{sections[current]}\n{line}".strip()
    if not any(sections.values()) and content.strip():
        sections["结论"] = content.strip()
    return sections


def _metadata_caption(result: dict[str, Any], llm_error_label) -> str:
    slot = str(result.get("key_slot") or "unknown")
    caption = f"LLM 来源：{slot}"
    if result.get("model"):
        caption += f" | 模型：{result.get('model')}"
    if result.get("selection_reason"):
        caption += f" | 命中策略：{result.get('selection_reason')}"
    if result.get("fallback_used"):
        caption += " | 状态：备用网关"
    return caption


def run_daily_brief_comment(
    *,
    trade_date: str | None = None,
    domain_id: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    brief_result = build_daily_research_brief(trade_date=trade_date, domain_id=domain_id, limit=limit)
    if not brief_result.get("ok") or not brief_result.get("data"):
        error = brief_result.get("error") or "当前没有可用的每日简报事实。"
        return {"ok": False, "data": None, "error": error}

    data = brief_result["data"]
    stored = load_stored_daily_brief_comment(
        trade_date=data["trade_date"],
        domain_id=data.get("domain_id"),
    )
    if stored:
        return {"ok": True, "data": stored, "error": None}

    messages = build_daily_brief_comment_messages(data)
    try:
        LLMTask, build_router, llm_error_label = load_shared_router()
    except Exception:
        category = "provider_error"
        return {
            "ok": False,
            "data": {"status": "error", "error_category": category, "message": friendly_error(category)},
            "error": friendly_error(category),
        }

    result = build_router().run_task(
        LLMTask(
            task_type="L5_daily_brief_comment",
            domain_id=domain_id or "__market__",
            messages=messages,
            temperature=0.1,
            max_tokens=900,
            metadata={
                "surface": "v2_daily_research_brief",
                "trade_date": data.get("trade_date"),
                "input_quality_status": data.get("status"),
            },
        )
    )
    record_task_result_slot_status(result, default_provider="deepseek")
    if result.get("status") != "success":
        category = str(result.get("error_category") or "provider_error")
        message = friendly_error(category)
        return {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": category,
                "message": message,
                "caption": f"LLM 状态：{llm_error_label(category)}",
            },
            "error": message,
        }

    content = str(result.get("content") or "").strip()
    generated = {
        "comment_version": DAILY_BRIEF_COMMENT_VERSION,
        "status": "success",
        "trade_date": data.get("trade_date"),
        "domain_id": data.get("domain_id"),
        "content": content,
        "sections": _parse_sections(content),
        "caption": _metadata_caption(result, llm_error_label),
        "model": str(result.get("model") or ""),
        "key_slot": str(result.get("key_slot") or ""),
        "selection_reason": str(result.get("selection_reason") or ""),
        "fallback_used": bool(result.get("fallback_used")),
        "input_quality_status": data.get("status"),
        "source_tables": list(data.get("source_tables") or []),
        "source_dates": {
            "brief": data.get("trade_date"),
            "environment": (data.get("market") or {}).get("environment", {}).get("trade_date") if (data.get("market") or {}).get("environment") else None,
            "breadth": (data.get("market") or {}).get("breadth", {}).get("trade_date") if (data.get("market") or {}).get("breadth") else None,
            "top_theme": ((data.get("domain") or {}).get("top_themes") or [{}])[0].get("snapshot_date"),
            "top_signal": (data.get("priority_signals") or [{}])[0].get("snapshot_date"),
        },
    }
    return {
        "ok": True,
        "data": _persist_daily_brief_comment(generated),
        "error": None,
    }


__all__ = [
    "DAILY_BRIEF_COMMENT_VERSION",
    "build_daily_brief_comment_messages",
    "run_daily_brief_comment",
]
