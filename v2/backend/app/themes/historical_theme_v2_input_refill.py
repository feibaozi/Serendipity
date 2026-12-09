"""Create targeted, retryable historical input jobs for V2 theme scoring."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from app.data_history.jobs import create_stock_daily_job, list_stock_daily_jobs
from app.data_history.financial_coverage import get_financial_coverage
from app.data_history.gap_jobs import create_financial_coverage_gap_job, list_coverage_gap_jobs
from app.themes.historical_theme_v2_readiness import inspect_historical_theme_v2_readiness


V2_THEME_INPUT_REFILL_JOB_TYPE = "historical_theme_v2_input_refill"
V2_THEME_FINANCIAL_REFILL_JOB_TYPE = "historical_theme_v2_financial_refill"


def _idempotency_key(*, domain_id: str, trade_date: str, universe_snapshot_id: str, stock_codes: list[str], missing_dates: list[str]) -> str:
    payload = {
        "domain_id": domain_id,
        "trade_date": trade_date,
        "universe_snapshot_id": universe_snapshot_id,
        "stock_codes": sorted(set(stock_codes)),
        "missing_dates": sorted(set(missing_dates)),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _existing_job(idempotency_key: str) -> dict[str, Any] | None:
    for job in list_stock_daily_jobs(limit=100):
        context = job.get("job_context") or {}
        if context.get("idempotency_key") == idempotency_key:
            return job
    return None


def create_historical_theme_v2_daily_refill_job(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Create one queued daily-price job from the current V2 audit gap.

    Creation only writes the existing historical-data job row. The caller
    explicitly starts it through the existing job-run endpoint.
    """
    audit = inspect_historical_theme_v2_readiness(
        trade_date=trade_date,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
        lookback_sessions=lookback_sessions,
    )
    if "domain_config_not_effective_on_target" in (audit.get("blocking_reasons") or []):
        raise ValueError("目标日早于领域有效起点，不能创建 V2 历史行情补齐任务")

    daily_layer = next(
        (item for item in audit.get("layers") or [] if item.get("key") == "stock_daily_lookback"),
        None,
    )
    if not daily_layer:
        raise ValueError("V2 审计未返回个股日线回看层")
    gap = daily_layer.get("gap_summary") or {}
    stock_codes = sorted({str(code).strip() for code in gap.get("missing_stock_codes") or [] if str(code).strip()})
    missing_dates = sorted({str(value)[:10] for value in gap.get("missing_dates") or [] if str(value).strip()})
    if not stock_codes or not missing_dates:
        raise ValueError("当前 V2 审计没有可创建的个股日线缺口")

    key = _idempotency_key(
        domain_id=str(domain_id),
        trade_date=str(trade_date)[:10],
        universe_snapshot_id=str(universe_snapshot_id),
        stock_codes=stock_codes,
        missing_dates=missing_dates,
    )
    existing = _existing_job(key)
    if existing:
        return {
            "job": existing,
            "created": False,
            "idempotency_key": key,
            "audit": audit,
            "selection": {
                "stock_count": len(stock_codes),
                "missing_date_count": len(missing_dates),
                "start_date": missing_dates[0],
                "end_date": missing_dates[-1],
            },
        }

    context = {
        "purpose": V2_THEME_INPUT_REFILL_JOB_TYPE,
        "idempotency_key": key,
        "domain_id": str(domain_id),
        "target_trade_date": str(trade_date)[:10],
        "universe_snapshot_id": str(universe_snapshot_id),
        "lookback_sessions": int(lookback_sessions),
        "missing_dates": missing_dates,
        "missing_stock_codes": stock_codes,
        "audit_version": audit.get("readiness_version"),
    }
    job = create_stock_daily_job(
        symbols=stock_codes,
        start_date=missing_dates[0],
        end_date=missing_dates[-1],
        per_stock_limit=500,
        batch_size=20,
        max_retries=max(0, min(int(max_retries), 3)),
        universe_snapshot_id=str(universe_snapshot_id),
        job_context=context,
    )
    return {
        "job": job,
        "created": True,
        "idempotency_key": key,
        "audit": audit,
        "selection": {
            "stock_count": len(stock_codes),
            "missing_date_count": len(missing_dates),
            "start_date": missing_dates[0],
            "end_date": missing_dates[-1],
        },
    }


def create_historical_theme_v2_financial_refill_job(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    max_retries: int = 2,
) -> dict[str, Any]:
    """Create one queued financial job from the V2 target-date gap."""
    audit = inspect_historical_theme_v2_readiness(
        trade_date=trade_date,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
        lookback_sessions=20,
    )
    if "domain_config_not_effective_on_target" in (audit.get("blocking_reasons") or []):
        raise ValueError("目标日早于领域有效起点，不能创建 V2 历史财务补齐任务")

    financial_layer = next(
        (item for item in audit.get("layers") or [] if item.get("key") == "stock_financial_history"),
        None,
    )
    if not financial_layer:
        raise ValueError("V2 审计未返回历史财务披露层")
    gap = financial_layer.get("gap_summary") or {}
    stock_codes = sorted({str(code).strip() for code in gap.get("missing_stock_codes") or [] if str(code).strip()})
    if not stock_codes:
        raise ValueError("当前 V2 审计没有可创建的历史财务缺口")

    coverage = get_financial_coverage(as_of=str(trade_date)[:10], detail_limit=1)
    periods = sorted({str(row.get("report_period") or "") for row in coverage.get("report_periods") or [] if row.get("report_period")})
    if not periods:
        raise ValueError("目标日前没有可用的到期财务报告期")
    key = _idempotency_key(
        domain_id=str(domain_id),
        trade_date=str(trade_date)[:10],
        universe_snapshot_id=str(universe_snapshot_id),
        stock_codes=stock_codes,
        missing_dates=periods,
    )
    for job in list_coverage_gap_jobs(limit=100):
        summary = job.get("summary") or {}
        if summary.get("idempotency_key") == key:
            return {
                "job": job,
                "created": False,
                "idempotency_key": key,
                "audit": audit,
                "selection": {
                    "stock_count": len(stock_codes),
                    "report_period_count": len(periods),
                    "start_period": periods[0],
                    "end_period": periods[-1],
                },
            }

    context = {
        "purpose": V2_THEME_FINANCIAL_REFILL_JOB_TYPE,
        "idempotency_key": key,
        "domain_id": str(domain_id),
        "target_trade_date": str(trade_date)[:10],
        "universe_snapshot_id": str(universe_snapshot_id),
        "missing_stock_codes": stock_codes,
        "report_periods": periods,
        "audit_version": audit.get("readiness_version"),
    }
    job = create_financial_coverage_gap_job(
        as_of=str(trade_date)[:10],
        start_period=periods[0],
        end_period=periods[-1],
        stock_codes=stock_codes,
        max_symbols=len(stock_codes),
        max_retries=max(0, min(int(max_retries), 3)),
        job_context=context,
    )
    return {
        "job": job,
        "created": True,
        "idempotency_key": key,
        "audit": audit,
        "selection": {
            "stock_count": len(stock_codes),
            "report_period_count": len(periods),
            "start_period": periods[0],
            "end_period": periods[-1],
        },
    }


__all__ = [
    "V2_THEME_INPUT_REFILL_JOB_TYPE",
    "V2_THEME_FINANCIAL_REFILL_JOB_TYPE",
    "create_historical_theme_v2_daily_refill_job",
    "create_historical_theme_v2_financial_refill_job",
]
