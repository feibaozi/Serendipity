"""Daily canonical sector metrics derived from Choice memberships."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.sector_daily_canonical import (
    audit_sector_daily_recovery,
    materialize_sector_daily_canonical,
)
from app.data_history.trade_calendar import get_open_trade_dates
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_universe.sectors import get_choice_sector_coverage
from app.market_universe.choice_industry_membership import materialize_choice_historical_industry
from app.market_universe.choice_sector_import import reconcile_choice_sector_memberships


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("Choice sector canonical update requires as_of_date in YYYY-MM-DD format") from exc


def _member_board_count(coverage: dict[str, Any]) -> int:
    return sum(
        int((item or {}).get("usable_member_observed_count") or 0)
        for item in (coverage.get("observation_by_type") or {}).values()
        if isinstance(item, dict)
    )


def _empty_summary(coverage: dict[str, Any]) -> dict[str, Any]:
    return {
        "expected_sector_count": int(coverage.get("expected_sector_count") or 0),
        "accounted_sector_count": int(coverage.get("covered_sector_count") or 0),
        "member_board_count": _member_board_count(coverage),
        "confirmed_empty_count": sum(
            int((item or {}).get("confirmed_empty_count") or 0)
            for item in (coverage.get("observation_by_type") or {}).values()
            if isinstance(item, dict)
        ),
        "unresolved_sector_count": int(coverage.get("missing_sector_count") or 0),
    }


def _result_status(summary: dict[str, Any], materialization: dict[str, Any] | None) -> str:
    if summary["unresolved_sector_count"]:
        return "blocked"
    if summary["member_board_count"] == 0:
        return "succeeded"
    days = (materialization or {}).get("days") or []
    ready_count = sum(int(day.get("stock_complete_sector_count") or 0) for day in days)
    if ready_count >= summary["member_board_count"]:
        return "succeeded"
    return "partial" if ready_count else "blocked"


def run_choice_sector_canonical_daily_update(
    *,
    as_of_date: str,
    write: bool = True,
) -> dict[str, Any]:
    """Materialize one Choice-based sector metric slice without date fallback."""

    target_date = _normalize_date(as_of_date)
    if not get_open_trade_dates(target_date, target_date, market="CN_A_SHARE"):
        return {
            "status": "not_applicable",
            "quality_status": "not_applicable",
            "as_of_date": target_date,
            "error_code": "target_date_not_open",
            "error": f"目标日 {target_date} 不是 A 股开市日。",
        }

    coverage = get_choice_sector_coverage(as_of_date=target_date)
    summary = _empty_summary(coverage)
    if summary["expected_sector_count"] == 0:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "as_of_date": target_date,
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "summary": summary,
            "error_code": "choice_catalog_missing",
            "error": "Choice 固定板块目录尚未登记，不能生成板块指标。",
            "root_causes": [{
                "code": "choice_sector.catalog_missing",
                "layer": "catalog",
                "message": "Choice 固定板块目录为空，无法建立板块指标分母。",
                "retryable": False,
                "blocking": True,
                "action_id": None,
                "details": summary,
            }],
        }
    if summary["unresolved_sector_count"]:
        return {
            "status": "blocked",
            "quality_status": "blocked",
            "as_of_date": target_date,
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "summary": summary,
            "error_code": "choice_membership_coverage_incomplete",
            "error": "Choice 板块成员观察未完成，不能生成完整板块指标。",
            "root_causes": [{
                "code": "choice_sector.membership_coverage_incomplete",
                "layer": "source_fact",
                "message": "部分 Choice 板块-日期观察仍未核验。",
                "retryable": True,
                "blocking": True,
                "action_id": "retry_choice_sector_membership",
                "details": summary,
            }],
        }

    reconciliation = reconcile_choice_sector_memberships(as_of_date=target_date, write=write)
    audit = audit_sector_daily_recovery(
        start_date=target_date,
        end_date=target_date,
        sector_source_id=CHOICE_SECTOR_SOURCE_ID,
    )
    # Captured usability predates late identity resolution. Newly mapped boards
    # must still require complete daily prices, including on subsequent runs.
    summary['member_board_count'] = max(summary['member_board_count'], sum(
        int(day.get('member_evidence_sector_count') or 0) for day in audit.get('days') or []
    ))
    materialization = (
        materialize_sector_daily_canonical(
            start_date=target_date,
            end_date=target_date,
            sector_source_id=CHOICE_SECTOR_SOURCE_ID,
        )
        if write
        else {"status": "dry_run", "days": audit.get("days") or []}
    )
    status = _result_status(summary, materialization)
    days = (materialization or {}).get("days") or []
    ready_count = sum(int(day.get("stock_complete_sector_count") or 0) for day in days)
    summary.update({
        "stock_complete_sector_count": ready_count,
        "missing_stock_sector_count": max(summary["member_board_count"] - ready_count, 0),
    })
    root_causes: list[dict[str, Any]] = []
    if status in {"blocked", "partial"} and summary["missing_stock_sector_count"]:
        root_causes.append({
            "code": "choice_sector.canonical_stock_daily_incomplete",
            "layer": "derived_fact",
            "message": "部分有成员 Choice 板块缺少同日完整个股日线，未生成完整 canonical 指标。",
            "retryable": True,
            "blocking": status == "blocked",
            "action_id": "retry_choice_sector_canonical",
            "details": summary,
        })
    industry = materialize_choice_historical_industry(start_date=target_date, end_date=target_date, write=write)
    if not industry.get("strict_ready"):
        if status == "succeeded":
            status = "partial"
        root_causes.append({
            "code": "choice_sector.industry_history_incomplete",
            "layer": "derived_fact",
            "message": "Choice 行业区间未通过同日来源/层级核验，严格行业归因暂不可用；不影响可用板块指标的普通研究。",
            "retryable": True,
            "blocking": False,
            "action_id": "retry_choice_sector_canonical",
            "details": {"reason": industry.get("reason"), "as_of_date": target_date},
        })
    return {
        "status": status,
        "quality_status": "not_applicable" if status == "succeeded" and summary["member_board_count"] == 0 else status,
        "as_of_date": target_date,
        "source_id": CHOICE_SECTOR_SOURCE_ID,
        "write_requested": bool(write),
        "summary": summary,
        "audit": audit,
        "materialization": materialization,
        "membership_reconciliation": reconciliation,
        "industry_membership": industry,
        "root_causes": root_causes,
    }


__all__ = ["run_choice_sector_canonical_daily_update"]
