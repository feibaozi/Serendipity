from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from typing import Any

from app.db.connection import get_conn, init_db
from app.llm.runtime import friendly_error, load_shared_router
from app.llm.slot_health import record_task_result_slot_status
from app.research.service import build_research_event_explanation, get_research_event


RESEARCH_EVENT_REPORT_VERSION = "research_event_ai_report_v3"


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _clip(value: Any, limit: int = 240) -> str:
    text = str(value or "").strip()
    return text if len(text) <= limit else f"{text[:limit - 1]}…"


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _loads(value: Any, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _parse_sections(content: str) -> dict[str, str]:
    sections = {
        "复盘结论": "",
        "主要驱动": "",
        "贡献个股": "",
        "风险与数据缺口": "",
        "后续观察": "",
    }
    aliases = {
        "复盘结论": "复盘结论",
        "结论": "复盘结论",
        "主要驱动": "主要驱动",
        "贡献个股": "贡献个股",
        "个股贡献": "贡献个股",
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
        sections["复盘结论"] = content.strip()
    return sections


def _validate_report(content: str) -> dict[str, str]:
    sections = _parse_sections(content)
    if not all(value.strip() for value in sections.values()) or len(content) < 80:
        raise ValueError('required_report_sections_missing')
    return sections


def _metadata_caption(result: dict[str, Any], error_label) -> str:
    slot = str(result.get("key_slot") or "unknown")
    caption = f"LLM 来源：{slot}"
    if result.get("model"):
        caption += f" | 模型：{result['model']}"
    if result.get("selection_reason"):
        caption += f" | 命中策略：{result['selection_reason']}"
    if result.get("fallback_used"):
        caption += " | 状态：备用网关"
    return caption


def _stock_fact(item: dict[str, Any]) -> dict[str, Any]:
    reason = item.get("selection_reason") if isinstance(item.get("selection_reason"), dict) else {}
    return {
        "stock_code": item.get("stock_code"),
        "stock_name": item.get("stock_name"),
        "weight": _number(item.get("weight")),
        "entry_trade_date": item.get("entry_trade_date"),
        "entry_price": _number(item.get("entry_price")),
        "selection_method": _clip(reason.get("method"), 80),
    }


def _attribution_fact(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "stock_code": item.get("stock_code"),
        "stock_name": item.get("stock_name"),
        "weight": _number(item.get("weight")),
        "return_pct": _number(item.get("return_pct")),
        "contribution_pct": _number(item.get("contribution_pct")),
        "max_drawdown_pct": _number(item.get("max_drawdown_pct")),
    }


def _return_fact(item: dict[str, Any]) -> dict[str, Any]:
    detail = item.get("detail") if isinstance(item.get("detail"), dict) else {}
    review = detail.get("review") if isinstance(detail.get("review"), dict) else {}
    attribution = detail.get("attribution") if isinstance(detail.get("attribution"), dict) else {}
    return {
        "horizon_days": item.get("horizon_days"),
        "calc_date": item.get("calc_date"),
        "status": item.get("status"),
        "basket_return_pct": _number(item.get("basket_return_pct")),
        "benchmark_return_pct": _number(item.get("benchmark_return_pct")),
        "excess_return_pct": _number(item.get("excess_return_pct")),
        "max_drawdown_pct": _number(item.get("max_drawdown_pct")),
        "review": {
            "verdict": _clip(review.get("verdict"), 100),
            "summary": _clip(review.get("summary"), 280),
            "coverage_pct": _number(review.get("coverage_pct")),
        },
        "top_contributors": [
            _attribution_fact(row)
            for row in (attribution.get("top_contributors") or [])[:5]
            if isinstance(row, dict)
        ],
        "top_drags": [
            _attribution_fact(row)
            for row in (attribution.get("top_drags") or [])[:5]
            if isinstance(row, dict)
        ],
    }


def _facts_from_event(research_event_id: str) -> dict[str, Any] | None:
    explanation_result = build_research_event_explanation(research_event_id)
    if not explanation_result.get("ok") or not explanation_result.get("data"):
        return None
    event_result = get_research_event(research_event_id)
    if not event_result.get("ok") or not event_result.get("data"):
        return None
    explanation = explanation_result["data"]
    event_data = event_result["data"]
    event = event_data.get("event") or {}
    basket = event_data.get("basket") or []
    returns = event_data.get("returns") or []
    validation = explanation.get("return_validation") or {}
    source_dates = sorted({
        str(value)[:10]
        for value in [
            event.get("event_time"),
            *(item.get("entry_trade_date") for item in basket if isinstance(item, dict)),
            *(item.get("calc_date") for item in returns if isinstance(item, dict)),
        ]
        if value
    })
    return {
        "facts_version": "research_event_report_facts_v1",
        "research_event_id": research_event_id,
        "event": {
            "event_type": event.get("event_type"),
            "event_date": str(event.get("event_time") or "")[:10],
            "domain_id": event.get("domain_id"),
            "theme_id": event.get("theme_id"),
            "status": event.get("status"),
            "scope_status": event.get("scope_status"),
            "universe_snapshot_id": event.get("universe_snapshot_id"),
            "theme_name": (event.get("metadata") or {}).get("theme_name") if isinstance(event.get("metadata"), dict) else None,
        },
        "conclusion": explanation.get("conclusion") or {},
        "thesis": explanation.get("thesis") or {},
        "decision_chain": explanation.get("decision_chain") or {},
        "evidence_chain": explanation.get("evidence_chain") or [],
        "score_timeline": (explanation.get("score_timeline") or [])[-20:],
        "return_validation": {
            "settlement_status": validation.get("settlement_status"),
            "settled_horizons": validation.get("settled_horizons") or [],
            "horizon_count": validation.get("horizon_count") or 0,
            "horizons": [_return_fact(item) for item in returns[:8] if isinstance(item, dict)],
        },
        "basket": [_stock_fact(item) for item in basket[:30] if isinstance(item, dict)],
        "risk_flags": explanation.get("risk_flags") or [],
        "sources": explanation.get("sources") or [],
        "future_data_used": explanation.get("future_data_used"),
        "source_dates": source_dates,
    }


def _facts_signature(facts: dict[str, Any]) -> str:
    payload = json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_research_event_report_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    payload = json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    system = """你是 Serendipity V2 的研究事件复盘助手。

只允许依据用户消息中的已保存研究事实进行复盘，不得补造价格、新闻、资金、公司事实、行情日期或数据来源。输入质量为 partial、insufficient_data 或存在未来数据标记时，必须明确降低结论可信度。必须参考 decision_chain，区分产业逻辑、市场验证、题材阶段和动作信号；某一节点不可用时明确写出数据缺口。不得改变系统评分、收益结算、事件状态，不得给出买入、卖出、仓位或交易指令。

请严格使用以下五个 Markdown 二级标题，五节均须有正文，每节只写一条，全文不超过450个汉字，结论先行。优先完整覆盖五节，不逐项复述所有指标：
## 复盘结论
## 主要驱动
## 贡献个股
## 风险与数据缺口
## 后续观察

“贡献个股”只能引用已有归因中的股票；没有归因时明确写暂无可用归因。“后续观察”只写用户可以回到系统核查的周期、数据字段或事件状态。calc_date是计算日期，不是收益区间的结束日期；没有给定区间日期时不推断起止日。"""
    user = f"以下是研究事件 {facts.get('research_event_id')} 的结构化事实输入：\n{payload}"
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _row_to_data(row: Any) -> dict[str, Any]:
    data = {
        "report_id": row["report_id"],
        "report_version": row["report_version"],
        "research_event_id": row["research_event_id"],
        "input_signature": row["input_signature"],
        "status": row["status"],
        "content": row["content"],
        "sections": _loads(row["sections_json"], {}),
        "input_quality_status": row["input_quality_status"],
        "settlement_status": row["settlement_status"],
        "source_tables": _loads(row["source_tables_json"], []),
        "source_dates": _loads(row["source_dates_json"], []),
        "facts": _loads(row["facts_json"], {}),
        "caption": row["caption"],
        "model": row["model"],
        "key_slot": row["key_slot"],
        "selection_reason": row["selection_reason"],
        "fallback_used": bool(row["fallback_used"]),
        "persisted_at": row["updated_at"],
        "cache_source": "database",
    }
    data["feedback"] = load_research_event_report_feedback(str(row["report_id"]))
    return data


def _feedback_row_to_data(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "feedback_id": row["feedback_id"],
        "report_id": row["report_id"],
        "research_event_id": row["research_event_id"],
        "report_version": row["report_version"],
        "input_signature": row["input_signature"],
        "rating": row["rating"],
        "comment": row["comment"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def load_research_event_report_feedback(report_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT feedback_id, report_id, research_event_id, report_version,
                   input_signature, rating, comment, created_at, updated_at
            FROM research_event_ai_report_feedback_v2
            WHERE report_id=?
            LIMIT 1
            """,
            (report_id,),
        ).fetchone()
    finally:
        conn.close()
    return _feedback_row_to_data(row)


def save_research_event_report_feedback(
    *,
    research_event_id: str,
    report_id: str,
    rating: str,
    comment: str = "",
) -> dict[str, Any]:
    normalized_rating = str(rating or "").strip()
    if normalized_rating not in {"helpful", "needs_revision"}:
        return {"ok": False, "data": None, "error": "反馈类型必须是 helpful 或 needs_revision"}
    normalized_comment = str(comment or "").strip()[:500]
    init_db()
    conn = get_conn()
    try:
        report = conn.execute(
            """
            SELECT report_id, research_event_id, report_version, input_signature
            FROM research_event_ai_report_v2
            WHERE report_id=? AND research_event_id=? AND status='success'
            LIMIT 1
            """,
            (report_id, research_event_id),
        ).fetchone()
        if report is None:
            return {"ok": False, "data": None, "error": "报告不存在或尚未生成成功，无法提交反馈"}
        now = _now()
        feedback_id = f"ref-{hashlib.sha256(report_id.encode('utf-8')).hexdigest()[:24]}"
        conn.execute(
            """
            INSERT INTO research_event_ai_report_feedback_v2
            (feedback_id, report_id, research_event_id, report_version, input_signature,
             rating, comment, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
                rating=excluded.rating,
                comment=excluded.comment,
                updated_at=excluded.updated_at
            """,
            (
                feedback_id,
                report["report_id"],
                report["research_event_id"],
                report["report_version"],
                report["input_signature"],
                normalized_rating,
                normalized_comment,
                now,
                now,
            ),
        )
        conn.commit()
        saved = conn.execute(
            """
            SELECT feedback_id, report_id, research_event_id, report_version,
                   input_signature, rating, comment, created_at, updated_at
            FROM research_event_ai_report_feedback_v2
            WHERE report_id=?
            LIMIT 1
            """,
            (report_id,),
        ).fetchone()
    finally:
        conn.close()
    return {"ok": True, "data": _feedback_row_to_data(saved), "error": None}


def load_stored_research_event_report(
    research_event_id: str,
    input_signature: str,
) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM research_event_ai_report_v2
            WHERE research_event_id=? AND report_version=? AND input_signature=? AND status='success'
            LIMIT 1
            """,
            (research_event_id, RESEARCH_EVENT_REPORT_VERSION, input_signature),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_data(row) if row else None


def load_latest_research_event_report(research_event_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM research_event_ai_report_v2
            WHERE research_event_id=? AND report_version=? AND status='success'
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (research_event_id, RESEARCH_EVENT_REPORT_VERSION),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_data(row) if row else None


def _persist_report(data: dict[str, Any]) -> dict[str, Any]:
    init_db()
    now = _now()
    identity = hashlib.sha256(f"{data['report_version']}:{data['input_signature']}".encode()).hexdigest()[:16]
    report_id = f"rer-{data['research_event_id']}-{identity}"
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO research_event_ai_report_v2
            (report_id, research_event_id, report_version, input_signature, status, content,
             sections_json, input_quality_status, settlement_status, source_tables_json,
             source_dates_json, facts_json, caption, model, key_slot, selection_reason,
             fallback_used, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report_id,
                data["research_event_id"],
                data["report_version"],
                data["input_signature"],
                data["status"],
                data["content"],
                json.dumps(data.get("sections") or {}, ensure_ascii=False),
                data.get("input_quality_status") or "unknown",
                data.get("settlement_status") or "pending",
                json.dumps(data.get("source_tables") or [], ensure_ascii=False),
                json.dumps(data.get("source_dates") or [], ensure_ascii=False),
                json.dumps(data.get("facts") or {}, ensure_ascii=False),
                data.get("caption") or "",
                data.get("model") or "",
                data.get("key_slot") or "",
                data.get("selection_reason") or "",
                int(bool(data.get("fallback_used"))),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM research_event_ai_report_v2 WHERE report_id=?",
            (report_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise RuntimeError("research event AI report was not persisted")
    return _row_to_data(row)


def run_research_event_report(research_event_id: str) -> dict[str, Any]:
    facts = _facts_from_event(research_event_id)
    if facts is None:
        return {"ok": False, "data": None, "error": f"Research event not found or has no explanation facts: {research_event_id}"}
    input_signature = _facts_signature(facts)
    stored = load_stored_research_event_report(research_event_id, input_signature)
    if stored:
        return {"ok": True, "data": stored, "error": None}

    try:
        LLMTask, build_router, llm_error_label = load_shared_router()
    except Exception:
        category = "provider_error"
        message = friendly_error(category)
        return {"ok": False, "data": {"status": "error", "error_category": category, "message": message}, "error": message}

    result = build_router().run_report_task(
        LLMTask(
            task_type="L5_research_event_report",
            domain_id=str((facts.get("event") or {}).get("domain_id") or "__market__"),
            messages=build_research_event_report_messages(facts),
            temperature=0.1,
            metadata={
                "surface": "v2_research_event_detail",
                "research_event_id": research_event_id,
                "report_version": RESEARCH_EVENT_REPORT_VERSION,
                "input_quality_status": (facts.get("conclusion") or {}).get("quality_status"),
            },
        ),
        _validate_report,
    )
    record_task_result_slot_status(result, default_provider="deepseek")
    if result.get("status") != "success":
        category = str(result.get("error_category") or "provider_error")
        message = friendly_error(category)
        return {
            "ok": False,
            "data": {"status": "error", "error_category": category, "message": message,
                     "execution": result.get("execution"), "caption": f"LLM 状态：{llm_error_label(category)}"},
            "error": message,
        }

    content = str(result.get("content") or "").strip()
    if not content:
        message = friendly_error("empty_response")
        return {"ok": False, "data": {"status": "error", "message": message}, "error": message}
    sections = result["validated"]
    generated = {
        "report_version": RESEARCH_EVENT_REPORT_VERSION,
        "research_event_id": research_event_id,
        "input_signature": input_signature,
        "status": "success",
        "content": content,
        "sections": sections,
        "input_quality_status": (facts.get("conclusion") or {}).get("quality_status") or "unknown",
        "settlement_status": (facts.get("return_validation") or {}).get("settlement_status") or "pending",
        "source_tables": ["research_event_v2", "research_basket_v2", "research_basket_return_v2", "research_event_v2.metadata_json"],
        "source_dates": facts.get("source_dates") or [],
        "facts": facts,
        "caption": _metadata_caption(result, llm_error_label),
        "model": str(result.get("model") or ""),
        "key_slot": str(result.get("key_slot") or ""),
        "selection_reason": str(result.get("selection_reason") or ""),
        "fallback_used": bool(result.get("fallback_used")),
    }
    return {"ok": True, "data": _persist_report(generated), "error": None}


__all__ = [
    "RESEARCH_EVENT_REPORT_VERSION",
    "build_research_event_report_messages",
    "load_latest_research_event_report",
    "load_research_event_report_feedback",
    "run_research_event_report",
    "save_research_event_report_feedback",
]
