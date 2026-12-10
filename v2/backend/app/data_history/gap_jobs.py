from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from app.data_history.coverage import get_table_coverage, supported_coverage_tables
from app.data_history.capital_flow import (
    MARKET_MONEYFLOW_SOURCE_ID,
    fetch_capital_flow,
    persist_capital_flow,
)
from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.financial_baostock import fetch_baostock_financial_records
from app.data_history.exceptions import materialize_financial_boundary_cases
from app.data_history.financial_vip import (
    fetch_tushare_financial_statement_derived_records,
    fetch_tushare_financial_vip_records,
)
from app.data_history.jobs import (
    create_stock_daily_job,
    execute_stock_daily_job,
    get_stock_daily_job,
)
from app.data_history.stock_basic import list_stock_basic_records
from app.data_history.stock_financial import upsert_stock_financial_records
from app.data_history.sector_daily_canonical import materialize_sector_daily_canonical
from app.db.connection import get_conn, init_db
from app.market_universe.sector_source_contract import CHOICE_SECTOR_SOURCE_ID


JOB_TYPE = "coverage_gap_refill"
AUTO_REFILLABLE_TABLES = {
    "stock_daily_v2",
    "stock_financial_v2",
    "sector_daily_v2",
    "market_moneyflow_daily_v2",
}
TERMINAL_STATUSES = {"succeeded", "partial", "failed", "needs_review"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_PROCESS_STARTED_AT = datetime.now(timezone.utc)
_STALE_JOB_HEARTBEAT = timedelta(minutes=15)
_STALE_JOB_MESSAGE = "服务重启时发现未接管的数据补齐任务，已标记为失败；已写入的数据保留，可按剩余缺口重试。"


def _parse_timestamp(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def recover_stale_coverage_gap_jobs() -> int:
    """Close financial refill jobs that were interrupted by a service restart.

    Gap jobs write rows incrementally, so an interrupted job is safe to mark as
    failed and retry. Only jobs started before this backend process are
    recovered; a job created by the current process must remain untouched.
    """
    init_db()
    recovered = 0
    now = _utc_now()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='coverage_gap_job_v2'"
        ).fetchone():
            return 0
        rows = conn.execute(
            """
            SELECT job_id, requested_at, started_at, summary_json
            FROM coverage_gap_job_v2
            WHERE status IN ('queued', 'running')
            """
        ).fetchall()
        for row in rows:
            activity_at = _parse_timestamp(row["started_at"] or row["requested_at"])
            if activity_at is None or activity_at >= _PROCESS_STARTED_AT:
                continue
            summary = _json_load(row["summary_json"], {})
            if not isinstance(summary, dict):
                summary = {}
            heartbeat_at = _parse_timestamp(summary.get("progress_updated_at"))
            if heartbeat_at is not None and datetime.now(timezone.utc) - heartbeat_at < _STALE_JOB_HEARTBEAT:
                continue
            summary.update(
                {
                    "recovered_after_restart": True,
                    "recovered_at": now,
                    "recovery_reason": "backend_restart",
                    "progress_updated_at": now,
                }
            )
            cursor = conn.execute(
                """
                UPDATE coverage_gap_job_v2
                SET status='failed', finished_at=?, summary_json=?, error_message=?
                WHERE job_id=? AND status IN ('queued', 'running')
                """,
                (
                    now,
                    json.dumps(summary, ensure_ascii=False),
                    _STALE_JOB_MESSAGE,
                    row["job_id"],
                ),
            )
            recovered += int(cursor.rowcount or 0)
        if recovered:
            conn.commit()
    finally:
        conn.close()
    return recovered


def _bounded_int(value: Any, minimum: int, maximum: int, default: int) -> int:
    try:
        return max(minimum, min(int(value), maximum))
    except (TypeError, ValueError):
        return default


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    for field, fallback in (
        ("scope_json", {}),
        ("missing_dates_json", []),
        ("summary_json", {}),
    ):
        raw = payload.pop(field, None)
        payload[field.removesuffix("_json")] = _json_load(raw, fallback)
    return payload


def _update_job(
    job_id: str,
    *,
    status: str,
    started_at: str | None = None,
    finished_at: str | None = None,
    total_count: int | None = None,
    processed_count: int | None = None,
    success_count: int | None = None,
    failed_count: int | None = None,
    rows_written: int | None = None,
    summary: dict[str, Any] | None = None,
    error_message: str | None = None,
) -> None:
    assignments = ["status=?"]
    values: list[Any] = [status]
    optional = {
        "started_at": started_at,
        "finished_at": finished_at,
        "total_count": total_count,
        "processed_count": processed_count,
        "success_count": success_count,
        "failed_count": failed_count,
        "rows_written": rows_written,
    }
    for column, value in optional.items():
        if value is not None:
            assignments.append(f"{column}=?")
            values.append(value)
    if summary is not None:
        assignments.append("summary_json=?")
        values.append(json.dumps(summary, ensure_ascii=False))
    assignments.append("error_message=?")
    values.append((error_message or "")[:2000] or None)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE coverage_gap_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def _scope_payload(
    *,
    table_key: str,
    market: str,
    start_date: str,
    end_date: str,
    source_id: str | None,
    stock_code: str | None,
    sector_code: str | None,
    domain_id: str | None,
    theme_id: str | None,
    snapshot_type: str | None,
    score_version: str | None,
    max_symbols: int,
    max_retries: int,
) -> dict[str, Any]:
    return {
        "table_key": table_key,
        "market": market,
        "start_date": start_date,
        "end_date": end_date,
        "source_id": source_id,
        "stock_code": stock_code,
        "sector_code": sector_code,
        "domain_id": domain_id,
        "theme_id": theme_id,
        "snapshot_type": snapshot_type,
        "score_version": score_version,
        "max_symbols": max_symbols,
        "max_retries": max_retries,
    }


def _load_symbols(scope: dict[str, Any]) -> list[str]:
    stock_code = str(scope.get("stock_code") or "").strip()
    if stock_code:
        return [stock_code]
    limit = _bounded_int(scope.get("max_symbols"), 1, 5000, 5000)
    rows = list_stock_basic_records(limit=limit)
    return list(
        dict.fromkeys(
            str(row.get("stock_code") or "").strip()
            for row in rows
            if str(row.get("stock_code") or "").strip()
        )
    )


def _estimate(scope: dict[str, Any], missing_dates: list[str]) -> dict[str, Any]:
    if scope["table_key"] in {"stock_daily_v2", "stock_financial_v2"}:
        symbols = _load_symbols(scope)
        return {
            "execution_capability": "auto" if symbols else "blocked_no_stock_universe",
            "estimated_symbol_count": len(symbols),
            "estimated_cell_count": len(symbols) * len(missing_dates),
            "estimated_request_count": (
                len(missing_dates)
                if scope["table_key"] == "stock_financial_v2"
                else len(symbols)
            ),
        }
    if scope["table_key"] in {"sector_daily_v2", "market_moneyflow_daily_v2"}:
        return {
            "execution_capability": "auto",
            "estimated_symbol_count": None,
            "estimated_cell_count": len(missing_dates),
            "estimated_request_count": len(missing_dates),
        }
    return {
        "execution_capability": "manual_review",
        "estimated_symbol_count": None,
        "estimated_cell_count": None,
        "estimated_request_count": None,
    }


def create_financial_coverage_gap_job(
    *,
    as_of: str | None = None,
    start_period: str | None = None,
    end_period: str | None = None,
    stock_code: str | None = None,
    stock_codes: list[str] | None = None,
    max_symbols: int = 5000,
    max_retries: int = 1,
    job_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    requested_symbols = sorted({str(symbol).strip() for symbol in (stock_codes or []) if str(symbol).strip()})
    coverage = get_financial_coverage(
        as_of=as_of,
        start_period=start_period,
        end_period=end_period,
        stock_code=stock_code,
        detail_limit=500,
    )
    if coverage.get("coverage_status") == "stock_universe_missing":
        raise ValueError("stock universe is empty; cannot create financial refill job")
    periods = list(coverage.get("report_periods") or [])
    if not periods:
        raise ValueError("No due financial report periods in the requested scope")
    overdue_symbols = [
        str(symbol).strip()
        for symbol in (coverage.get("missing_overdue_stock_codes") or [])
        if str(symbol).strip()
    ]
    gap_symbols = sorted(
        {
            str(symbol).strip()
            for symbol in (coverage.get("gap_stock_codes") or overdue_symbols)
            if str(symbol).strip()
        }
    )
    coverage_target_cells = [
        item
        for item in (coverage.get("details") or [])
        if isinstance(item, dict)
        and str(item.get("stock_code") or "").strip()
        and str(item.get("report_period") or "").strip()
        and str(item.get("status") or "") != "reported_usable"
    ]
    target_symbols = {
        str(item.get("stock_code") or "").strip()
        for item in coverage_target_cells
    }
    if not requested_symbols and not gap_symbols:
        raise ValueError(
            "No repairable financial gap in the requested scope"
        )

    safe_max_symbols = _bounded_int(max_symbols, 1, 5000, 5000)
    safe_retries = _bounded_int(max_retries, 0, 3, 1)
    missing_symbols = gap_symbols
    if requested_symbols:
        if target_symbols:
            symbols = [symbol for symbol in requested_symbols if symbol in target_symbols][:safe_max_symbols]
        else:
            symbols = [symbol for symbol in requested_symbols if symbol in missing_symbols][:safe_max_symbols]
    else:
        symbols = missing_symbols[:safe_max_symbols]
    if not symbols:
        raise ValueError("No repairable financial stock gap in the requested scope")
    selected_symbols = set(symbols)
    report_periods = sorted(
        {str(row["report_period"]) for row in periods if row.get("report_period")}
    )
    scope = {
        "table_key": "stock_financial_v2",
        "market": "CN_A_SHARE",
        "as_of": coverage.get("as_of"),
        "start_period": report_periods[0],
        "end_period": report_periods[-1],
        "stock_code": stock_code,
        "stock_codes": symbols,
        "report_periods": report_periods,
        "target_cells": [
            {
                "stock_code": str(item.get("stock_code") or "").strip(),
                "report_period": str(item.get("report_period") or "").strip(),
            }
            for item in coverage_target_cells
            if isinstance(item, dict)
            and str(item.get("stock_code") or "").strip()
            and str(item.get("stock_code") or "").strip() in selected_symbols
            and str(item.get("report_period") or "").strip()
        ],
        "financial_fetch_mode": "tushare_vip_then_baostock_field_supplement",
        "max_symbols": safe_max_symbols,
        "max_retries": safe_retries,
        "job_context": job_context or {},
    }
    estimate = _estimate(scope, report_periods)
    job_id = str(uuid.uuid4())
    summary = {
        "coverage_before": coverage,
        "missing_period_count": len(report_periods),
        "gap_stock_count": len(missing_symbols),
        "selected_gap_stock_count": len(symbols),
        "reported_incomplete_count": int(coverage.get("reported_incomplete_count") or 0),
        "missing_overdue_count": coverage.get("missing_overdue_count", 0),
        "confirmed_exception_cell_count": int(coverage.get("confirmed_exception_cell_count") or 0),
        "reported_incomplete_count": coverage.get("reported_incomplete_count", 0),
        "targeted_stock_codes": bool(requested_symbols),
        "financial_fetch_mode": "tushare_vip_then_baostock_field_supplement",
        "idempotency_key": (job_context or {}).get("idempotency_key"),
        "job_context": job_context or {},
        **estimate,
        "created_without_external_request": True,
    }
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO coverage_gap_job_v2
                (job_id, job_type, table_key, market, status, requested_at,
                 scope_json, missing_dates_json, total_count, summary_json)
            VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                "stock_financial_v2",
                "CN_A_SHARE",
                _utc_now(),
                json.dumps(scope, ensure_ascii=False),
                json.dumps(report_periods, ensure_ascii=False),
                len(symbols),
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise RuntimeError("Created financial coverage gap job cannot be loaded")
    return job


def create_coverage_gap_job(
    *,
    table_key: str,
    start_date: str,
    end_date: str,
    market: str = "CN_A_SHARE",
    source_id: str | None = None,
    stock_code: str | None = None,
    sector_code: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    snapshot_type: str | None = None,
    score_version: str | None = None,
    max_symbols: int = 5000,
    max_retries: int = 1,
) -> dict[str, Any]:
    if table_key not in supported_coverage_tables():
        raise ValueError(f"Unsupported coverage table: {table_key}")
    if not start_date or not end_date:
        raise ValueError("start_date and end_date are required to create a gap job")
    safe_max_symbols = _bounded_int(max_symbols, 1, 5000, 5000)
    safe_retries = _bounded_int(max_retries, 0, 3, 1)
    coverage = get_table_coverage(
        table_key,
        start_date=start_date,
        end_date=end_date,
        market=market,
        source_id=source_id,
        stock_code=stock_code,
        sector_code=sector_code,
        domain_id=domain_id,
        theme_id=theme_id,
        snapshot_type=snapshot_type,
        score_version=score_version,
    )
    missing_dates = list(coverage.get("missing_dates") or [])
    if not missing_dates:
        raise ValueError("No missing business dates in the requested scope")
    if coverage.get("coverage_status") in {"calendar_missing", "calendar_out_of_range"}:
        raise ValueError(f"Cannot create gap job while coverage status is {coverage.get('coverage_status')}")
    scope = _scope_payload(
        table_key=table_key,
        market=market,
        start_date=str(coverage.get("start_date") or start_date),
        end_date=str(coverage.get("end_date") or end_date),
        source_id=source_id,
        stock_code=stock_code,
        sector_code=sector_code,
        domain_id=domain_id,
        theme_id=theme_id,
        snapshot_type=snapshot_type,
        score_version=score_version,
        max_symbols=safe_max_symbols,
        max_retries=safe_retries,
    )
    estimate = _estimate(scope, missing_dates)
    job_id = str(uuid.uuid4())
    summary = {
        "coverage_before": coverage,
        "missing_date_count": len(missing_dates),
        **estimate,
        "created_without_external_request": True,
    }
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO coverage_gap_job_v2
                (job_id, job_type, table_key, market, status, requested_at,
                 scope_json, missing_dates_json, total_count, summary_json)
            VALUES (?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                JOB_TYPE,
                table_key,
                market,
                _utc_now(),
                json.dumps(scope, ensure_ascii=False),
                json.dumps(missing_dates, ensure_ascii=False),
                int(estimate.get("estimated_symbol_count") or len(missing_dates)),
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise RuntimeError("Created coverage gap job cannot be loaded")
    return job


def get_coverage_gap_job(job_id: str) -> dict[str, Any] | None:
    recover_stale_coverage_gap_jobs()
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT job_id, job_type, table_key, market, status, requested_at,
                   started_at, finished_at, scope_json, missing_dates_json,
                   total_count, processed_count, success_count, failed_count,
                   rows_written, summary_json, error_message
            FROM coverage_gap_job_v2
            WHERE job_id=?
            """,
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_coverage_gap_jobs(limit: int = 20) -> list[dict[str, Any]]:
    recover_stale_coverage_gap_jobs()
    init_db()
    safe_limit = _bounded_int(limit, 1, 100, 20)
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='coverage_gap_job_v2'"
        ).fetchone():
            return []
        rows = conn.execute(
            """
            SELECT job_id, job_type, table_key, market, status, requested_at,
                   started_at, finished_at, scope_json, missing_dates_json,
                   total_count, processed_count, success_count, failed_count,
                   rows_written, summary_json, error_message
            FROM coverage_gap_job_v2
            ORDER BY requested_at DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]


def _finish_without_executor(job_id: str, reason: str) -> None:
    job = get_coverage_gap_job(job_id)
    summary = (job or {}).get("summary") or {}
    _update_job(
        job_id,
        status="needs_review",
        finished_at=_utc_now(),
        summary={**summary, "execution_capability": "manual_review"},
        error_message=reason,
    )


def _execute_financial_coverage_gap_job(
    job_id: str,
    job: dict[str, Any],
    scope: dict[str, Any],
) -> None:
    symbols = list(scope.get("stock_codes") or _load_symbols(scope))
    if not symbols:
        _finish_without_executor(job_id, "stock universe is empty; cannot start financial refill")
        return

    start_period = scope.get("start_period")
    end_period = scope.get("end_period")
    target_periods = [
        str(item.get("report_period") if isinstance(item, dict) else item).strip()
        for item in (scope.get("report_periods") or [])
        if str(item.get("report_period") if isinstance(item, dict) else item).strip()
    ]
    max_retries = _bounded_int(scope.get("max_retries"), 0, 3, 1)
    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        total_count=len(target_periods),
        processed_count=0,
        success_count=0,
        failed_count=0,
        rows_written=0,
        summary={
            **(job.get("summary") or {}),
            "progress_updated_at": _utc_now(),
            "current_period": None,
            "financial_fetch_mode": "tushare_vip_then_baostock_field_supplement",
        },
        error_message=None,
    )
    fetched = fetch_tushare_financial_vip_records(
        report_periods=target_periods,
        stock_codes=symbols,
        target_cells=list(scope.get("target_cells") or []),
        max_retries=max_retries,
    )
    source_results = [fetched]
    source_missing_cells = list(fetched.get("missing_target_cells") or [])
    source_warnings: list[dict[str, Any]] = []
    initial_incomplete = int((job.get("summary") or {}).get("reported_incomplete_count") or 0)
    if fetched.get("errors") or source_missing_cells or initial_incomplete:
        try:
            supplemental = fetch_baostock_financial_records(
                report_periods=target_periods,
                stock_codes=symbols,
                target_cells=list(scope.get("target_cells") or []),
            )
        except Exception as exc:
            supplemental = {
                "source_id": "baostock/financial",
                "data_version": "baostock-financial-v1",
                "records": [],
                "missing_target_cells": source_missing_cells,
                "source_no_observation_periods": [],
                "observed_periods": [],
                "errors": [{"error": f"{exc.__class__.__name__}: {exc}"[:500]}],
                "warnings": [],
            }
        source_results.append(supplemental)

        # Statement facts are an auditable third step after the exact VIP
        # fields and Baostock supplement. Keep the target-cell scope exact.
        try:
            derived = fetch_tushare_financial_statement_derived_records(
                report_periods=target_periods,
                stock_codes=symbols,
                target_cells=list(scope.get("target_cells") or []),
                as_of=scope.get("as_of"),
            )
        except Exception as exc:
            derived = {
                "source_id": "tushare/income_balancesheet_derived",
                "data_version": "derived-v2",
                "records": [],
                "missing_target_cells": list(scope.get("target_cells") or []),
                "source_no_observation_periods": [],
                "observed_periods": [],
                "errors": [{"error": f"{exc.__class__.__name__}: {exc}"[:500]}],
                "warnings": [],
            }
        source_results.append(derived)

    expected_cells = {
        (str(item.get("stock_code") or "").strip(), str(item.get("report_period") or "").strip())
        for item in (scope.get("target_cells") or [])
        if isinstance(item, dict) and item.get("stock_code") and item.get("report_period")
    }
    if not expected_cells:
        expected_cells = {(str(code).strip(), period) for code in symbols for period in target_periods}
    observed_cells = {
        (str(record.get("stock_code") or "").strip(), str(record.get("report_period") or "").strip())
        for result in source_results
        for record in (result.get("records") or [])
        if record.get("stock_code") and record.get("report_period")
    }
    source_missing_cells = [
        {"stock_code": code, "report_period": period}
        for code, period in sorted(expected_cells - observed_cells)
    ]
    source_no_observation = [
        {
            "period": period,
            "message": "已核验 Tushare 与 Baostock，源端未返回目标报告期的目标股票记录",
        }
        for period in target_periods
        if not any(
            str(record.get("report_period")) == period
            for result in source_results
            for record in (result.get("records") or [])
        )
    ]
    writes: list[dict[str, Any]] = []
    for result in source_results:
        records = list(result.get("records") or [])
        if not records:
            continue
        writes.append(
            upsert_stock_financial_records(
                records,
                source_id=str(result.get("source_id") or "unknown/financial"),
                fetched_at=_utc_now(),
                data_version=str(result.get("data_version") or "v0"),
                quality_status="passed",
            )
        )
        source_warnings.extend(list(result.get("warnings") or []))
        source_warnings.extend(list(result.get("errors") or []))
    rows_written = sum(int(write.get("written_count") or 0) for write in writes)
    source_counts = {
        str(result.get("source_id")): len(result.get("records") or [])
        for result in source_results
        if result.get("records")
    }
    failed_periods = list(fetched.get("errors") or [])
    observed_periods = {
        str(period)
        for result in source_results
        for period in (result.get("observed_periods") or [])
    }
    success_count = len(observed_periods)
    failed_count = len(failed_periods)
    _update_job(
        job_id,
        status="running",
        processed_count=len(target_periods),
        success_count=success_count,
        failed_count=failed_count,
        rows_written=rows_written,
        summary={
            **(job.get("summary") or {}),
            "source_counts": source_counts,
            "failed_periods": failed_periods,
            "source_no_observation": source_no_observation,
            "source_missing_cells": source_missing_cells[:500],
            "source_warnings": source_warnings[:500],
            "max_retries": max_retries,
            "progress_updated_at": _utc_now(),
            "current_period": target_periods[-1] if target_periods else None,
            "financial_fetch_mode": "tushare_vip_then_baostock_field_supplement",
        },
    )

    try:
        after = get_financial_coverage(
            as_of=scope.get("as_of"),
            start_period=start_period,
            end_period=end_period,
            stock_code=scope.get("stock_code"),
            detail_limit=500,
        )
        remaining_count = int(after.get("missing_overdue_count") or 0)
        reported_incomplete_after = int(after.get("reported_incomplete_count") or 0)
    except Exception as exc:
        after = {"coverage_error": f"{exc.__class__.__name__}: {exc}"}
        remaining_count = None
        reported_incomplete_after = None

    attempted_source_ids = sorted(
        {
            str(result.get("source_id") or "").strip()
            for result in source_results
            if str(result.get("source_id") or "").strip()
        }
    )
    source_errors = [
        error
        for result in source_results
        for error in (result.get("errors") or [])
    ]
    boundary_sync: dict[str, Any] = {
        "created_or_updated_count": 0,
        "cell_count": 0,
        "cases": [],
        "skipped_reason": None,
    }
    if remaining_count is not None and reported_incomplete_after is not None:
        if source_errors:
            boundary_sync["skipped_reason"] = "financial_source_error"
        elif len(attempted_source_ids) < 2:
            boundary_sync["skipped_reason"] = "fallback_chain_not_complete"
        else:
            try:
                boundary_sync = materialize_financial_boundary_cases(
                    after,
                    source_ids=attempted_source_ids,
                    source_run_id=job_id,
                    evidence={
                        "job_id": job_id,
                        "fallback_order": [
                            "tushare/fina_indicator_vip",
                            "baostock/financial",
                            "tushare/income_balancesheet_derived",
                        ],
                        "source_counts": source_counts,
                        "source_warnings": source_warnings[:100],
                    },
                )
                if boundary_sync.get("created_or_updated_count"):
                    after = get_financial_coverage(
                        as_of=scope.get("as_of"),
                        start_period=start_period,
                        end_period=end_period,
                        stock_code=scope.get("stock_code"),
                        detail_limit=500,
                    )
                    remaining_count = int(after.get("missing_overdue_count") or 0)
                    reported_incomplete_after = int(after.get("reported_incomplete_count") or 0)
            except ValueError as exc:
                boundary_sync["skipped_reason"] = str(exc)

    if failed_count and success_count:
        final_status = "partial"
    elif failed_count:
        final_status = "failed"
    elif remaining_count or reported_incomplete_after:
        final_status = "partial"
    else:
        final_status = "succeeded"
    summary = {
        **(job.get("summary") or {}),
        "source_counts": source_counts,
        "failed_periods": failed_periods[:200],
        "source_no_observation": source_no_observation[:200],
        "source_missing_cells": source_missing_cells[:500],
        "source_warnings": source_warnings[:500],
        "coverage_after": after,
        "remaining_gap_count": remaining_count,
        "reported_incomplete_after": reported_incomplete_after,
        "boundary_cases_created": int(boundary_sync.get("created_or_updated_count") or 0),
        "boundary_cells_recorded": int(boundary_sync.get("cell_count") or 0),
        "boundary_materialization_skipped_reason": boundary_sync.get("skipped_reason"),
        "request_count": len(target_periods),
        "max_retries": max_retries,
        "progress_updated_at": _utc_now(),
        "current_period": target_periods[-1] if target_periods else None,
        "financial_fetch_mode": "tushare_vip_then_baostock_field_supplement",
    }
    _update_job(
        job_id,
        status=final_status,
        finished_at=_utc_now(),
        total_count=len(target_periods),
        processed_count=len(target_periods),
        success_count=success_count,
        failed_count=failed_count,
        rows_written=rows_written,
        summary=summary,
        error_message=failed_periods[0]["error"] if failed_periods else None,
    )


def _execute_sector_daily_coverage_gap_job(
    job_id: str,
    job: dict[str, Any],
    scope: dict[str, Any],
) -> None:
    missing_dates = list(job.get("missing_dates") or [])
    total_count = len(missing_dates)
    if not missing_dates:
        _update_job(
            job_id,
            status="succeeded",
            finished_at=_utc_now(),
            total_count=0,
            processed_count=0,
            success_count=0,
            failed_count=0,
            rows_written=0,
            summary={**(job.get("summary") or {}), "remaining_missing_date_count": 0},
            error_message=None,
        )
        return

    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        total_count=total_count,
        processed_count=0,
        success_count=0,
        failed_count=0,
        rows_written=0,
        summary={**(job.get("summary") or {}), "progress_updated_at": _utc_now()},
        error_message=None,
    )
    success_count = 0
    failed_count = 0
    rows_written = 0
    failed_dates: list[dict[str, str]] = []
    source_no_observation: list[dict[str, Any]] = []
    canonical_statuses: list[str] = []
    canonical_written = 0
    canonical_skipped_existing = 0
    canonical_unresolved = 0
    canonical_failed_dates: list[dict[str, str]] = []
    for index, trade_date in enumerate(missing_dates, start=1):
        try:
            canonical = materialize_sector_daily_canonical(
                start_date=str(trade_date),
                end_date=str(trade_date),
                only_missing_raw=True,
                sector_source_id=CHOICE_SECTOR_SOURCE_ID,
            )
            canonical_status = str(canonical.get("status") or "unknown")
            canonical_statuses.append(canonical_status)
            written = int(canonical.get("written_count") or 0)
            canonical_written += written
            canonical_skipped_existing += int(canonical.get("skipped_existing_count") or 0)
            canonical_unresolved += int(canonical.get("unresolved_raw_missing_sector_count") or 0)
            if canonical_status == "failed":
                canonical_failed_dates.append(
                    {
                        "trade_date": str(trade_date),
                        "error": str(canonical.get("error") or "canonical materialization failed")[:500],
                    }
                )
            if written <= 0 and int(canonical.get("skipped_existing_count") or 0) <= 0 and canonical_status != "passed":
                raise RuntimeError(
                    f"Choice canonical sector daily could not be materialized for {trade_date}"
                )
            success_count += 1
            rows_written += written
        except Exception as exc:
            failed_count += 1
            failed_dates.append(
                {
                    "trade_date": str(trade_date),
                    "error": f"{exc.__class__.__name__}: {exc}"[:500],
                }
            )
        _update_job(
            job_id,
            status="running",
            processed_count=index,
            success_count=success_count,
            failed_count=failed_count,
            rows_written=rows_written,
            summary={
                **(job.get("summary") or {}),
                "failed_dates": failed_dates[:200],
                "source_no_observation": source_no_observation[:200],
                "canonical_materialization": {
                    "status": (
                        "failed"
                        if canonical_failed_dates
                        else "partial"
                        if canonical_unresolved or any(item in {"partial", "blocked", "unknown"} for item in canonical_statuses)
                        else "passed"
                        if canonical_statuses
                        else "not_run"
                    ),
                    "written_count": canonical_written,
                    "skipped_existing_count": canonical_skipped_existing,
                    "unresolved_raw_missing_sector_count": canonical_unresolved,
                    "failed_dates": canonical_failed_dates[:200],
                },
                "progress_updated_at": _utc_now(),
                "current_date": str(trade_date),
            },
        )

    try:
        after = get_table_coverage(
            "sector_daily_v2",
            start_date=scope.get("start_date"),
            end_date=scope.get("end_date"),
            market=scope.get("market") or "CN_A_SHARE",
            source_id=scope.get("source_id"),
            sector_code=scope.get("sector_code"),
        )
        remaining_count = len(after.get("missing_dates") or [])
    except Exception as exc:
        after = {"coverage_error": f"{exc.__class__.__name__}: {exc}"}
        remaining_count = None

    if failed_count and success_count:
        final_status = "partial"
    elif failed_count:
        final_status = "failed"
    elif (
        remaining_count
        or source_no_observation
        or canonical_unresolved
        or any(status in {"partial", "blocked", "unknown"} for status in canonical_statuses)
    ):
        final_status = "partial"
    else:
        final_status = "succeeded"
    _update_job(
        job_id,
        status=final_status,
        finished_at=_utc_now(),
        total_count=total_count,
        processed_count=total_count,
        success_count=success_count,
        failed_count=failed_count,
        rows_written=rows_written,
        summary={
            **(job.get("summary") or {}),
            "failed_dates": failed_dates[:200],
            "source_no_observation": source_no_observation[:200],
            "canonical_materialization": {
                "status": (
                    "failed"
                    if canonical_failed_dates
                    else "partial"
                    if canonical_unresolved or any(item in {"partial", "blocked", "unknown"} for item in canonical_statuses)
                    else "passed"
                    if canonical_statuses
                    else "not_run"
                ),
                "written_count": canonical_written,
                "skipped_existing_count": canonical_skipped_existing,
                "unresolved_raw_missing_sector_count": canonical_unresolved,
                "failed_dates": canonical_failed_dates[:200],
            },
            "coverage_after": after,
            "remaining_missing_date_count": remaining_count,
            "progress_updated_at": _utc_now(),
        },
        error_message=failed_dates[0]["error"] if failed_dates else None,
    )


def _execute_market_moneyflow_coverage_gap_job(
    job_id: str,
    job: dict[str, Any],
    scope: dict[str, Any],
) -> None:
    missing_dates = list(job.get("missing_dates") or [])
    total_count = len(missing_dates)
    if not missing_dates:
        _update_job(
            job_id,
            status="succeeded",
            finished_at=_utc_now(),
            total_count=0,
            processed_count=0,
            success_count=0,
            failed_count=0,
            rows_written=0,
            summary={**(job.get("summary") or {}), "remaining_missing_date_count": 0},
            error_message=None,
        )
        return

    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        total_count=total_count,
        processed_count=0,
        success_count=0,
        failed_count=0,
        rows_written=0,
        summary={**(job.get("summary") or {}), "progress_updated_at": _utc_now()},
        error_message=None,
    )
    success_count = 0
    failed_count = 0
    rows_written = 0
    failed_dates: list[dict[str, str]] = []
    for offset in range(0, total_count, 100):
        chunk = missing_dates[offset:offset + 100]
        try:
            fetched = fetch_capital_flow(
                str(chunk[0]),
                str(chunk[-1]),
                max_trade_dates=100,
            )
            persisted = persist_capital_flow(fetched)
            rows_by_date = {
                str(row.get("trade_date")): row
                for row in (fetched.get("date_results") or [])
            }
            for trade_date in chunk:
                date_result = rows_by_date.get(str(trade_date)) or {}
                market_result = (date_result.get("source_results") or {}).get(
                    MARKET_MONEYFLOW_SOURCE_ID
                ) or {}
                market_status = str(market_result.get("status") or "failed")
                if market_status in {"passed", "not_applicable"}:
                    success_count += 1
                else:
                    failed_count += 1
                    failed_dates.append(
                        {
                            "trade_date": str(trade_date),
                            "error": str(
                                market_result.get("error_message")
                                or "market moneyflow returned no usable row"
                            )[:500],
                        }
                    )
            rows_written += int(persisted.get("market_rows") or 0)
        except Exception as exc:
            failed_count += len(chunk)
            failed_dates.extend(
                {
                    "trade_date": str(trade_date),
                    "error": f"{exc.__class__.__name__}: {exc}"[:500],
                }
                for trade_date in chunk
            )
        processed_count = min(offset + len(chunk), total_count)
        _update_job(
            job_id,
            status="running",
            processed_count=processed_count,
            success_count=success_count,
            failed_count=failed_count,
            rows_written=rows_written,
            summary={
                **(job.get("summary") or {}),
                "failed_dates": failed_dates[:200],
                "progress_updated_at": _utc_now(),
                "current_date": str(chunk[-1]),
            },
        )

    try:
        after = get_table_coverage(
            "market_moneyflow_daily_v2",
            start_date=scope.get("start_date"),
            end_date=scope.get("end_date"),
            market=scope.get("market") or "CN_A_SHARE",
            source_id=scope.get("source_id"),
        )
        remaining_count = len(after.get("missing_dates") or [])
    except Exception as exc:
        after = {"coverage_error": f"{exc.__class__.__name__}: {exc}"}
        remaining_count = None

    if failed_count and success_count:
        final_status = "partial"
    elif failed_count:
        final_status = "failed"
    elif remaining_count:
        final_status = "partial"
    else:
        final_status = "succeeded"
    _update_job(
        job_id,
        status=final_status,
        finished_at=_utc_now(),
        total_count=total_count,
        processed_count=total_count,
        success_count=success_count,
        failed_count=failed_count,
        rows_written=rows_written,
        summary={
            **(job.get("summary") or {}),
            "failed_dates": failed_dates[:200],
            "coverage_after": after,
            "remaining_missing_date_count": remaining_count,
            "progress_updated_at": _utc_now(),
        },
        error_message=failed_dates[0]["error"] if failed_dates else None,
    )


def execute_coverage_gap_job(job_id: str) -> None:
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise ValueError(f"Coverage gap job not found: {job_id}")
    if job["status"] not in {"queued", "failed", "partial"}:
        return
    scope = job.get("scope") or {}
    if job["table_key"] == "sector_daily_v2":
        _execute_sector_daily_coverage_gap_job(job_id, job, scope)
        return
    if job["table_key"] == "market_moneyflow_daily_v2":
        _execute_market_moneyflow_coverage_gap_job(job_id, job, scope)
        return
    if job["table_key"] == "stock_financial_v2":
        _execute_financial_coverage_gap_job(job_id, job, scope)
        return
    if job["table_key"] not in AUTO_REFILLABLE_TABLES:
        _finish_without_executor(job_id, f"No automatic refill executor for {job['table_key']}")
        return
    symbols = _load_symbols(scope)
    if not symbols:
        _finish_without_executor(job_id, "stock universe is empty; cannot start stock daily refill")
        return
    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        total_count=len(symbols),
        processed_count=0,
        success_count=0,
        failed_count=0,
        rows_written=0,
        error_message=None,
    )
    try:
        child_job = create_stock_daily_job(
            symbols=symbols,
            start_date=scope.get("start_date"),
            end_date=scope.get("end_date"),
            per_stock_limit=500,
            batch_size=20,
            max_retries=_bounded_int(scope.get("max_retries"), 0, 3, 1),
        )
        execute_stock_daily_job(child_job["job_id"])
        final_child = get_stock_daily_job(child_job["job_id"]) or child_job
        after = get_table_coverage(
            "stock_daily_v2",
            start_date=scope.get("start_date"),
            end_date=scope.get("end_date"),
            market=scope.get("market") or "CN_A_SHARE",
            source_id=scope.get("source_id"),
            stock_code=scope.get("stock_code"),
        )
        child_summary = final_child.get("summary") or {}
        status = final_child.get("status") or "failed"
        final_status = "succeeded" if status == "succeeded" and not after.get("missing_dates") else (
            "partial" if status in {"succeeded", "partial"} else "failed"
        )
        summary = {
            **(job.get("summary") or {}),
            "child_job_id": final_child.get("job_id"),
            "child_status": status,
            "child_summary": child_summary,
            "coverage_after": after,
            "remaining_missing_date_count": len(after.get("missing_dates") or []),
        }
        _update_job(
            job_id,
            status=final_status,
            finished_at=_utc_now(),
            total_count=final_child.get("total_count"),
            processed_count=final_child.get("processed_count"),
            success_count=final_child.get("success_count"),
            failed_count=final_child.get("failed_count"),
            rows_written=final_child.get("rows_written"),
            summary=summary,
            error_message=final_child.get("error_message"),
        )
    except Exception as exc:
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            summary={**(job.get("summary") or {}), "exception": f"{exc.__class__.__name__}: {exc}"},
            error_message=f"{exc.__class__.__name__}: {exc}",
        )
        raise
