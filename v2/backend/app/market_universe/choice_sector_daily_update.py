"""Daily Choice sector membership update for the V2 scheduler."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.market_universe.choice_sector_import import (
    load_choice_sector_catalog,
    load_stock_master,
    persist_choice_sector_facts,
)
from app.market_universe.choice_sector_traversal import run_choice_sector_traversal
from app.market_universe.sector_sources import _choice_login_options, _load_choice_client
from app.market_universe.sectors import get_choice_sector_coverage


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("Choice sector update requires as_of_date in YYYY-MM-DD format") from exc


def _result_status(traversal_status: str) -> str:
    if traversal_status == "blocked":
        return "blocked"
    if traversal_status == "degraded":
        return "partial"
    return "succeeded"


def _root_cause(status: str, summary: dict[str, Any]) -> dict[str, Any] | None:
    if status == "blocked":
        return {
            "code": "choice_sector.source_unavailable",
            "layer": "source_fact",
            "message": "Choice 板块成员来源在目标日没有任何合法响应。",
            "retryable": True,
            "blocking": True,
            "action_id": "retry_choice_sector_membership",
            "details": {
                "unresolved_failure_count": summary.get("unresolved_failure_count", 0),
                "unresolved_empty_count": summary.get("unresolved_empty_count", 0),
            },
        }
    if status == "partial":
        same_day_coverage = summary.get("same_day_coverage") or {}
        if same_day_coverage.get("status") == "verified":
            message = "Choice 板块成员接口本轮出现暂时超时，但目标日已有完整已核验观察，保留该事实继续运行。"
        else:
            message = "Choice 板块成员本轮仍有局部响应未完成复核。"
        return {
            "code": "choice_sector.observation_partial",
            "layer": "source_fact",
            "message": message,
            "retryable": True,
            "blocking": False,
            "action_id": "retry_choice_sector_membership",
            "details": {
                "unresolved_failure_count": summary.get("unresolved_failure_count", 0),
                "unresolved_empty_count": summary.get("unresolved_empty_count", 0),
                "timeout_count": summary.get("timeout_count", 0),
                "max_attempts_per_request": summary.get("max_attempts_per_request"),
                "same_day_coverage": same_day_coverage,
            },
        }
    return None


def _same_day_coverage(as_of_date: str) -> dict[str, Any] | None:
    try:
        coverage = get_choice_sector_coverage(as_of_date=as_of_date)
    except Exception:
        return None
    if (
        isinstance(coverage, dict)
        and coverage.get("status") == "verified"
        and int(coverage.get("missing_sector_count") or 0) == 0
    ):
        return coverage
    return coverage if isinstance(coverage, dict) else None


def _source_failure_result(
    *,
    target_date: str,
    catalog_count: int,
    error_code: str,
    error: str,
) -> dict[str, Any]:
    """Return a bounded source failure without invalidating same-day facts."""

    coverage = _same_day_coverage(target_date)
    summary = {
        "unresolved_failure_count": 1,
        "unresolved_empty_count": 0,
        "timeout_count": int("timeout" in error.casefold()),
        "max_attempts_per_request": 1,
        "same_day_coverage": coverage,
    }
    if coverage and coverage.get("status") == "verified":
        return {
            "status": "partial",
            "quality_status": "partial",
            "as_of_date": target_date,
            "error_code": error_code,
            "error": error,
            "source_id": "choice/sector",
            "catalog_count": catalog_count,
            "same_day_coverage": coverage,
            "same_day_observation_retained": True,
            "root_causes": [_root_cause("partial", summary)],
        }
    return {
        "status": "blocked",
        "quality_status": "blocked",
        "as_of_date": target_date,
        "error_code": error_code,
        "error": error,
        "catalog_count": catalog_count,
        "root_causes": [_root_cause("blocked", summary)],
    }


def run_choice_sector_daily_update(
    *,
    as_of_date: str,
    write: bool = True,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Fetch and optionally persist all fixed Choice boards for one open date."""

    target_date = _normalize_date(as_of_date)
    if max_retries < 0 or max_retries > 3:
        raise ValueError("max_retries must be between 0 and 3")
    if not get_open_trade_dates(target_date, target_date, market="CN_A_SHARE"):
        return {
            "status": "not_applicable",
            "quality_status": "not_applicable",
            "as_of_date": target_date,
            "error_code": "target_date_not_open",
            "error": f"目标日 {target_date} 不是 A 股开市日。",
        }

    records = load_choice_sector_catalog()
    stock_master = load_stock_master()
    try:
        client = _load_choice_client()
    except Exception as exc:
        return _source_failure_result(
            target_date=target_date,
            catalog_count=len(records),
            error_code="choice_sdk_unavailable",
            error=f"{exc.__class__.__name__}: {exc}"[:500],
        )
    try:
        login = client.start(_choice_login_options())
    except Exception as exc:
        try:
            client.stop()
        except Exception:
            pass
        return _source_failure_result(
            target_date=target_date,
            catalog_count=len(records),
            error_code="choice_login_exception",
            error=f"{exc.__class__.__name__}: {exc}"[:500],
        )
    login_code = int(getattr(login, "ErrorCode", 1) or 0)
    if login_code != 0:
        try:
            client.stop()
        except Exception:
            pass
        return _source_failure_result(
            target_date=target_date,
            catalog_count=len(records),
            error_code="choice_login_failed",
            error=str(getattr(login, "ErrorMsg", "Choice login failed")),
        )

    try:
        def fetch(record: dict[str, Any], trade_date: str):
            response = client.sector(str(record.get("board_code")), trade_date, "Ispandas=0")
            return (
                list(getattr(response, "Data", []) or []),
                int(getattr(response, "ErrorCode", 0) or 0),
                getattr(response, "ErrorMsg", None),
            )

        facts, verification_overrides, traversal = run_choice_sector_traversal(
            records,
            [target_date],
            fetch=fetch,
            stock_master=stock_master,
            max_retries=max_retries,
            retry_delay_seconds=0.15,
        )
    finally:
        try:
            client.stop()
        except Exception:
            pass

    status = _result_status(str(traversal.get("overall_status") or "blocked"))
    source_run_id = f"choice-sector-daily-{uuid.uuid4().hex}"
    write_result = persist_choice_sector_facts(
        facts,
        write=write,
        source_run_id=source_run_id,
        fetched_at=datetime.now(timezone.utc).isoformat(),
        verification_overrides=verification_overrides,
    )
    same_day_coverage = _same_day_coverage(target_date)
    if (
        status == "blocked"
        and isinstance(same_day_coverage, dict)
        and same_day_coverage.get("status") == "verified"
    ):
        # A source timeout must not erase or invalidate a complete observation
        # already stored for this exact date.  This is not a date fallback.
        status = "partial"
    traversal_result = dict(traversal)
    if same_day_coverage is not None:
        traversal_result["same_day_coverage"] = same_day_coverage
    if status == "partial" and same_day_coverage and same_day_coverage.get("status") == "verified":
        traversal_result["same_day_observation_retained"] = True
    root_cause = _root_cause(status, traversal_result)
    return {
        "status": status,
        "quality_status": "passed" if status == "succeeded" else status,
        "as_of_date": target_date,
        "source_id": "choice/sector",
        "catalog_count": len(records),
        "write_requested": bool(write),
        "source_run_id": source_run_id,
        "traversal": traversal,
        "same_day_coverage": same_day_coverage,
        "same_day_observation_retained": bool(
            status == "partial"
            and isinstance(same_day_coverage, dict)
            and same_day_coverage.get("status") == "verified"
        ),
        "write": write_result,
        "root_causes": [root_cause] if root_cause else [],
    }
