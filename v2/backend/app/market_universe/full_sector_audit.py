"""Read-only audit for the project's fixed Choice sector universe.

This audit is deliberately local. It reads the fixed Choice catalog and the
persisted Choice observation, membership, canonical daily, and historical
interval facts. It never probes or writes THS/SW data, so the UI audit cannot
silently report a different taxonomy from the business path.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from app.data_history.sector_daily_canonical import get_choice_sector_daily_quality
from app.db.connection import get_conn, init_db
from app.market_universe.choice_industry_membership import (
    get_choice_industry_membership_quality,
)
from app.market_universe.choice_sector_import import (
    EXPECTED_CHOICE_SECTOR_COUNT,
    choice_sector_name,
    load_choice_sector_catalog,
    sector_type_for_choice_kind,
)
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID
from app.market_universe.sectors import get_choice_sector_coverage


AUDIT_VERSION = "full_market_sector_audit_choice_v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_dates(trade_dates: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in trade_dates:
        value = str(raw or "").strip()
        if len(value) == 8 and value.isdigit():
            value = f"{value[:4]}-{value[4:6]}-{value[6:]}"
        try:
            value = date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ValueError(f"Invalid trade date: {raw!r}") from exc
        if value not in normalized:
            normalized.append(value)
    if not normalized:
        raise ValueError("At least one trade date is required")
    if len(normalized) > 31:
        raise ValueError("At most 31 trade dates can be audited in one read-only run")
    return normalized


def _status(value: str | None) -> str:
    normalized = str(value or "").lower()
    if normalized in {"passed", "verified", "ready", "succeeded"}:
        return "passed"
    if normalized in {"partial", "degraded", "pending", "empty", "calendar_missing"}:
        return "degraded"
    return "failed"


def _overall_status(reports: list[dict[str, Any]]) -> str:
    statuses = {str(item.get("status") or "failed") for item in reports}
    if "failed" in statuses:
        return "failed"
    if "degraded" in statuses:
        return "degraded"
    return "passed"


def _catalog_report() -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    records = load_choice_sector_catalog()
    by_type: dict[str, int] = {}
    for record in records:
        sector_type = sector_type_for_choice_kind(record.get("kind"))
        by_type[sector_type] = by_type.get(sector_type, 0) + 1

    init_db()
    conn = get_conn()
    try:
        persisted = int(
            conn.execute(
                "SELECT COUNT(*) AS value FROM choice_sector_registry_v2 WHERE source_id=?",
                (CHOICE_SECTOR_SOURCE_ID,),
            ).fetchone()["value"]
            or 0
        )
    finally:
        conn.close()

    status = "passed" if len(records) == EXPECTED_CHOICE_SECTOR_COUNT else "failed"
    if status == "passed" and persisted != len(records):
        status = "degraded"
    return {
        "source_id": "choice/sector/catalog",
        "endpoint": "choice_sector_catalog_file",
        "scope": "fixed_project_catalog",
        "status": status,
        "row_count": len(records),
        "expected_row_count": EXPECTED_CHOICE_SECTOR_COUNT,
        "persisted_registry_row_count": persisted,
        "unique_code_count": len({str(row.get("board_code")) for row in records}),
        "type_counts": dict(sorted(by_type.items())),
        "required_fields": ["board_code", "board_name", "kind", "parent_code"],
        "sample": [
            {
                "board_code": str(row.get("board_code") or ""),
                "board_name": choice_sector_name(row),
                "kind": str(row.get("kind") or ""),
                "parent_code": row.get("parent_code"),
            }
            for row in records[:5]
        ],
        "latency_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
        "writes_performed": False,
        "source_policy": "fixed_choice_catalog_only",
        "error_message": None if persisted == len(records) else "固定目录与本地 Choice 目录事实条数不一致",
    }


def _daily_report(*, trade_dates: list[str]) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    date_results: list[dict[str, Any]] = []
    for trade_date in trade_dates:
        quality = get_choice_sector_daily_quality(trade_date=trade_date)
        system = quality.get("system") if isinstance(quality.get("system"), dict) else {}
        date_results.append(
            {
                "trade_date": trade_date,
                "status": _status(str(system.get("status") or quality.get("status"))),
                "row_count": int(quality.get("row_count") or 0),
                "unique_code_count": int(system.get("metric_sector_count") or quality.get("sector_count") or 0),
                "expected_sector_count": int(system.get("expected_sector_count") or 0),
                "resolved_sector_count": int(system.get("resolved_sector_count") or 0),
                "coverage_pct": float(system.get("coverage_pct") or 0.0),
                "missing_sector_count": int(system.get("missing_sector_count") or 0),
                "confirmed_empty_count": int(system.get("confirmed_empty_count") or 0),
                "missing_amount_count": int(quality.get("missing_amount_count") or 0),
                "observed_fields": ["trade_date", "sector_code", "pct_change", "volume", "amount"],
                "required_fields": ["trade_date", "sector_code", "pct_change", "volume", "amount"],
                "error_message": None,
            }
        )
    return {
        "source_id": "choice/sector/daily",
        "endpoint": "sector_daily_canonical_v2",
        "scope": "requested_trade_dates",
        "status": _overall_status(date_results),
        "trade_dates": date_results,
        "row_count": sum(int(item["row_count"]) for item in date_results),
        "date_count": len(date_results),
        "successful_date_count": sum(item["status"] == "passed" for item in date_results),
        "latency_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
        "writes_performed": False,
        "source_policy": "choice_membership_to_canonical_only",
    }


def _membership_sample(*, sample_sector_limit: int, sample_member_limit: int) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT m.sector_type, m.sector_code, r.canonical_name AS sector_name,
                   m.stock_code, m.as_of_date, m.quality_status
            FROM choice_sector_membership_v2 m
            LEFT JOIN choice_sector_registry_v2 r
              ON r.source_id=? AND r.sector_type=m.sector_type AND r.sector_code=m.sector_code
            WHERE m.source_id=? AND m.is_member=1
            ORDER BY m.as_of_date DESC, m.sector_type, m.sector_code, m.stock_code
            LIMIT ?
            """,
            (CHOICE_SECTOR_SOURCE_ID, CHOICE_SECTOR_SOURCE_ID, max(1, sample_sector_limit * sample_member_limit)),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _membership_report(*, trade_date: str, sample_sector_limit: int, sample_member_limit: int) -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    coverage = get_choice_sector_coverage(as_of_date=trade_date)
    registry_by_type = coverage.get("registry_by_type") or {}
    row_count = sum(int((item or {}).get("membership_row_count") or 0) for item in registry_by_type.values())
    status = _status(str(coverage.get("status") or "blocked"))
    return {
        "source_id": "choice/sector/membership",
        "endpoint": "choice_sector_observation_v2+choice_sector_membership_v2",
        "scope": "point_in_time_membership",
        "status": status,
        "trade_date": trade_date,
        "row_count": row_count,
        "expected_sector_count": int(coverage.get("expected_sector_count") or 0),
        "covered_sector_count": int(coverage.get("covered_sector_count") or 0),
        "coverage_pct": float(coverage.get("coverage_pct") or 0.0),
        "missing_sector_count": int(coverage.get("missing_sector_count") or 0),
        "missing_sectors": list(coverage.get("missing_sectors") or [])[:sample_sector_limit * 10],
        "capabilities": {
            "current_snapshot_ready": status == "passed",
            "date_scoped_membership_ready": True,
            "historical_interval_ready": False,
        },
        "sample": _membership_sample(
            sample_sector_limit=sample_sector_limit,
            sample_member_limit=sample_member_limit,
        ),
        "latency_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
        "writes_performed": False,
        "source_policy": "choice_point_in_time_only",
    }


def _history_report() -> dict[str, Any]:
    started = datetime.now(timezone.utc)
    quality = get_choice_industry_membership_quality()
    status = _status(str(quality.get("coverage_status") or "empty"))
    return {
        "source_id": "choice/sector/history",
        "endpoint": "sector_membership_interval_v2",
        "scope": "choice_industry_historical_intervals",
        "status": status,
        "row_count": int(quality.get("row_count") or 0),
        "stock_count": int(quality.get("stock_count") or 0),
        "sector_count": int(quality.get("sector_count") or 0),
        "min_in_date": quality.get("min_in_date"),
        "max_out_date": quality.get("max_out_date"),
        "coverage_status": quality.get("coverage_status"),
        "capabilities": {
            "dated_membership_ready": status == "passed",
            "strict_historical_source": bool(quality.get("strict_historical_source")),
        },
        "quality_note": quality.get("quality_note"),
        "latency_ms": round((datetime.now(timezone.utc) - started).total_seconds() * 1000, 2),
        "writes_performed": False,
        "source_policy": "choice_only_no_ths_sw_fallback",
    }


def run_full_market_sector_audit(
    *,
    trade_dates: list[str],
    sample_sector_limit: int = 5,
    sample_member_limit: int = 10,
    page_size: int = 1000,
    max_pages: int = 20,
) -> dict[str, Any]:
    """Run a read-only audit over the formal Choice sector facts.

    ``page_size`` and ``max_pages`` remain accepted by the API contract for the
    page, but are intentionally ignored because this route no longer performs
    remote pagination.
    """

    normalized_dates = _normalize_dates(trade_dates)
    sample_sector_limit = max(1, min(int(sample_sector_limit), 20))
    sample_member_limit = max(1, min(int(sample_member_limit), 100))
    _ = page_size, max_pages
    requested_at = _now()

    catalog = _catalog_report()
    daily = _daily_report(trade_dates=normalized_dates)
    membership = _membership_report(
        trade_date=normalized_dates[-1],
        sample_sector_limit=sample_sector_limit,
        sample_member_limit=sample_member_limit,
    )
    history = _history_report()
    source_reports = [catalog, daily, membership, history]
    return {
        "audit_version": AUDIT_VERSION,
        "status": _overall_status(source_reports),
        "read_only": True,
        "writes_performed": False,
        "requested_at": requested_at,
        "completed_at": _now(),
        "scope": {
            "taxonomy": "choice",
            "source_id": CHOICE_SECTOR_SOURCE_ID,
            "trade_dates": normalized_dates,
            "membership_audit_date": normalized_dates[-1],
            "sample_sector_limit_per_type": sample_sector_limit,
            "sample_member_limit": sample_member_limit,
            "remote_pagination": False,
        },
        "sources": source_reports,
        "next_step": "仅在 Choice 本地事实审计通过后执行 Choice 更新或补数；本审计不会写入记录，也不会使用 THS/SW 补造。",
    }
