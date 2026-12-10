from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import requests

from app.data_history.exceptions import (
    get_exception_case,
    update_exception_case,
)
from app.evidence.repository import upsert_raw_evidence


CNINFO_SEARCH_URL = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
CNINFO_SOURCE_ID = "cninfo/announcement_search"
MAX_PUBLIC_RECORDS = 20
SUPPORTED_EXCEPTION_TYPES = {"source_no_observation"}
REPORT_TERMS = ("定期报告", "年度报告", "半年度报告", "季度报告", "业绩报告")


def _normalize_stock_code(value: Any) -> str:
    raw = str(value or "").strip()
    digits = "".join(char for char in raw if char.isdigit())
    return digits[-6:] if len(digits) >= 6 else raw


def _market_for_stock(stock_code: str) -> str:
    if stock_code.startswith(("6", "68")):
        return "sse"
    if stock_code.startswith(("8", "4", "92")):
        return "bjse"
    return "szse"


def _as_of_from_case(case: dict[str, Any]) -> str:
    scope = case.get("scope") if isinstance(case.get("scope"), dict) else {}
    as_of = str(scope.get("as_of") or "").strip()
    if len(as_of) >= 10:
        return as_of[:10]
    return date.today().isoformat()


def _search_window(case: dict[str, Any]) -> tuple[str, str]:
    as_of = date.fromisoformat(_as_of_from_case(case))
    return (as_of - timedelta(days=1095)).isoformat(), as_of.isoformat()


def _cninfo_row_to_evidence(row: dict[str, Any], stock_code: str) -> dict[str, Any]:
    title = str(row.get("announcementTitle") or row.get("announcementTitleCn") or "").strip()
    published_at = str(row.get("announcementTime") or row.get("announcementTimeStr") or "").strip()
    if len(published_at) == 8 and published_at.isdigit():
        published_at = f"{published_at[:4]}-{published_at[4:6]}-{published_at[6:]}"
    adjunct_url = str(row.get("adjunctUrl") or "").strip()
    url = "https://static.cninfo.com.cn/" + adjunct_url.lstrip("/") if adjunct_url else CNINFO_SEARCH_URL
    return {
        "title": title,
        "published_at": published_at[:19] or None,
        "url": url,
        "stock_code": stock_code,
        "announcement_id": row.get("announcementId"),
        "announcement_type": row.get("announcementType"),
        "company_name": row.get("secName"),
    }


def _fetch_cninfo_evidence(case: dict[str, Any]) -> dict[str, Any]:
    stock_code = _normalize_stock_code(case.get("object_key"))
    if not stock_code:
        return {"status": "manual_review", "reason": "stock_code_invalid", "records": [], "error": "例外对象不是有效的股票代码。"}
    start_date, end_date = _search_window(case)
    payload = {
        "pageNum": "1",
        "pageSize": str(MAX_PUBLIC_RECORDS),
        "column": _market_for_stock(stock_code),
        "tabName": "fulltext",
        "plate": "",
        "stock": f"{stock_code},",
        "searchkey": "定期报告",
        "seDate": f"{start_date}~{end_date}",
        "isHLtitle": "true",
    }
    try:
        response = requests.post(
            CNINFO_SEARCH_URL,
            data=payload,
            headers={
                "User-Agent": "Mozilla/5.0 Serendipity/2.0",
                "Referer": "https://www.cninfo.com.cn/",
            },
            timeout=12,
        )
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        return {
            "status": "manual_review",
            "reason": "public_source_unavailable",
            "records": [],
            "error": f"{exc.__class__.__name__}: {exc}",
            "source_id": CNINFO_SOURCE_ID,
        }
    rows = body.get("announcements") if isinstance(body, dict) else []
    records = [_cninfo_row_to_evidence(row, stock_code) for row in rows if isinstance(row, dict)]
    records = [row for row in records if any(term in str(row.get("title") or "") for term in REPORT_TERMS)]
    return {
        "status": "found" if records else "no_observation",
        "reason": "official_announcement_found" if records else "no_matching_report_announcement",
        "records": records[:MAX_PUBLIC_RECORDS],
        "source_id": CNINFO_SOURCE_ID,
        "query": {"stock_code": stock_code, "start_date": start_date, "end_date": end_date},
    }


def _parse_llm_json(content: str) -> dict[str, Any] | None:
    text = str(content or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]).strip() if len(lines) >= 3 else ""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _review_with_llm(case: dict[str, Any], source_result: dict[str, Any]) -> dict[str, Any]:
    records = source_result.get("records") or []
    evidence_text = json.dumps(records[:12], ensure_ascii=False, sort_keys=True)
    scope = case.get("scope") if isinstance(case.get("scope"), dict) else {}
    messages = [
        {
            "role": "system",
            "content": (
                "你是数据质量审计助手。你只能基于给出的官方公开公告元数据判断数据源缺口原因，不能补造财务事实，不能给出买卖建议。"
                "只输出一个合法 JSON 对象，不要 Markdown，不要代码，不要额外文字。"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "case": {
                        "case_id": case.get("case_id"),
                        "object_type": case.get("object_type"),
                        "object_key": case.get("object_key"),
                        "affected_periods": scope.get("affected_periods") or [],
                    },
                    "public_evidence": records[:12],
                    "task": (
                        "判断是 source_absence_explained（公开资料能解释源端无观测）、source_failure（更像数据源/抓取失败）"
                        "还是 unresolved（证据不足）。返回字段 classification、confidence（0到1）、rationale、next_action；"
                        "next_action 只能是 confirmed、retry_source、manual_review。"
                    ),
                },
                ensure_ascii=False,
            ),
        },
    ]
    try:
        import sys
        from pathlib import Path

        project_root = Path(__file__).resolve().parents[4]
        if str(project_root) not in sys.path:
            sys.path.insert(0, str(project_root))
        from app.shared.llm.task_router import LLMTask, get_task_router

        result = get_task_router().run_task(
            LLMTask(
                task_type="L1_exception_evidence_review",
                domain_id="__system__",
                messages=messages,
                temperature=0.1,
                max_tokens=1200,
                metadata={
                    "surface": "v2_data_exception_investigation",
                    "case_id": case.get("case_id"),
                    "response_format": {"type": "json_object"},
                },
            )
        )
    except Exception as exc:
        return {"status": "manual_review", "reason": "llm_unavailable", "error": f"{exc.__class__.__name__}: {exc}"}
    if result.get("status") != "success":
        return {
            "status": "manual_review",
            "reason": "llm_failed",
            "error": str(result.get("error_text") or "LLM 未返回有效结果"),
            "error_category": result.get("error_category"),
        }
    parsed = _parse_llm_json(str(result.get("content") or ""))
    if not parsed:
        return {"status": "manual_review", "reason": "llm_invalid_json", "error": "LLM 返回内容不是合法 JSON。"}
    classification = str(parsed.get("classification") or "unresolved").strip()
    next_action = str(parsed.get("next_action") or "manual_review").strip()
    if classification not in {"source_absence_explained", "source_failure", "unresolved"}:
        classification = "unresolved"
    if next_action not in {"confirmed", "retry_source", "manual_review"}:
        next_action = "manual_review"
    try:
        confidence = max(0.0, min(1.0, float(parsed.get("confidence") or 0)))
    except (TypeError, ValueError):
        confidence = 0.0
    return {
        "status": "reviewed",
        "classification": classification,
        "next_action": next_action,
        "confidence": round(confidence, 4),
        "rationale": str(parsed.get("rationale") or "").strip()[:2000],
        "model": result.get("model"),
        "key_slot": result.get("key_slot"),
        "run_id": result.get("run_id"),
        "payload_hash": result.get("payload_hash"),
    }


def investigate_exception_case(case_id: str) -> dict[str, Any]:
    case = get_exception_case(case_id)
    if case is None:
        raise ValueError(f"exception case not found: {case_id}")
    if case.get("exception_type") not in SUPPORTED_EXCEPTION_TYPES:
        return update_exception_case(
            case_id,
            resolution_state="manual_review",
            resolution_note="当前例外类型没有配置自动公开资料核验适配器。",
        )
    searching = update_exception_case(
        case_id,
        resolution_state="searching",
        resolution_note="正在查询官方公开资料；不会改写源事实。",
    )
    source_result = _fetch_cninfo_evidence(searching)
    evidence_ids: list[str] = []
    for record in source_result.get("records") or []:
        evidence_ids.append(
            upsert_raw_evidence(
                evidence_type="public_exception_evidence",
                source_id=CNINFO_SOURCE_ID,
                source_name="巨潮资讯官方公告检索",
                title=record.get("title"),
                summary="官方公告元数据，用于解释财务报告源端无观测；不作为财务事实写入。",
                published_at=record.get("published_at"),
                url=record.get("url"),
                related_stocks=[str(searching.get("object_key") or "")],
                llm_extract={"investigation_case_id": case_id, "announcement": record},
                reliability_score=0.9,
                raw_payload=record,
            )
        )
    if source_result.get("status") not in {"found"}:
        note = (
            "官方公开资料未返回匹配公告，已转人工复核。"
            if source_result.get("status") == "no_observation"
            else f"官方公开资料查询失败，已转人工复核：{source_result.get('error') or source_result.get('reason')}"
        )
        updated = update_exception_case(
            case_id,
            resolution_state="manual_review",
            evidence_ids=evidence_ids,
            resolution_note=note,
        )
        return {"case": updated, "source": source_result, "review": {"status": "manual_review", "reason": source_result.get("reason")}}
    review = _review_with_llm(searching, source_result)
    state = (
        "confirmed"
        if review.get("status") == "reviewed" and review.get("next_action") == "confirmed"
        else "detected"
        if review.get("status") == "reviewed" and review.get("next_action") == "retry_source"
        else "manual_review"
    )
    retryable = state == "detected"
    note = str(review.get("rationale") or "公开资料已抓取，等待人工确认。")[:2000]
    updated = update_exception_case(
        case_id,
        resolution_state=state,
        retryable=retryable,
        evidence_ids=evidence_ids,
        llm_run_id=str(review.get("run_id") or "") or None,
        resolution_note=note,
    )
    return {"case": updated, "source": source_result, "review": review}


__all__ = ["investigate_exception_case"]
