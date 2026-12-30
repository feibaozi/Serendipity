from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Query
from pydantic import BaseModel, Field

from app.backtests.basket_resolver import resolve_backtest_basket
from app.backtests.hypothesis_review import get_hypothesis_review
from app.backtests.readiness import get_backtest_readiness
from app.backtests.benchmark import (
    DEFAULT_BENCHMARK_CODE,
    get_benchmark_coverage,
    list_benchmark_daily_records,
    refresh_benchmark_daily,
    upsert_benchmark_daily_records,
)
from app.backtests.static_executor import (
    COST_MODEL,
    EXECUTION_CONSTRAINT_MODEL,
    MAX_COST_PARAMETER_BPS,
    STRATEGY_ID,
    VALUATION_POLICY,
    evaluate_persisted_order_facts,
    execute_static_backtest,
    get_static_backtest,
    get_static_backtest_analytics,
    list_static_backtests,
)
from app.backtests.industry_attribution import get_static_backtest_industry_attribution
from app.backtests.industry_curve import get_static_backtest_industry_curve
from app.backtests.daily_backfill import (
    create_bulk_daily_backfill_job,
    create_bulk_daily_backfill_retry_job,
    execute_bulk_daily_backfill_job,
    get_bulk_daily_backfill_job,
    list_bulk_daily_backfill_jobs,
)
from app.data_history.jobs import create_backtest_daily_backfill_job, execute_stock_daily_job
from app.data_history.stock_limit_events import (
    get_limit_fact_coverage,
    refresh_limit_events,
)
from app.backtests.order_facts import list_order_facts, persist_order_facts
from app.backtests.order_source_probe import run_order_source_probe


class BacktestResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


class BacktestDailyBackfillRequest(BaseModel):
    universe_snapshot_id: str = Field(min_length=1, max_length=200)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    member_limit: int = Field(default=50, ge=1, le=500)
    member_offset: int = Field(default=0, ge=0)
    per_stock_limit: int = Field(default=500, ge=1, le=5000)
    batch_size: int = Field(default=20, ge=1, le=500)
    max_retries: int = Field(default=1, ge=0, le=3)


class BacktestBulkDailyBackfillRequest(BaseModel):
    universe_snapshot_id: str = Field(min_length=1, max_length=200)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    max_retries: int = Field(default=2, ge=0, le=5)


class StaticBacktestRequest(BaseModel):
    universe_snapshot_id: str | None = Field(default=None, max_length=200)
    entry_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    strategy_id: str = Field(default=STRATEGY_ID, max_length=100)
    valuation_policy: str = Field(default=VALUATION_POLICY, max_length=80)
    cost_model: str = Field(default=COST_MODEL, max_length=50)
    buy_cost_bps: float = Field(default=0.0, ge=0.0, le=MAX_COST_PARAMETER_BPS)
    sell_cost_bps: float = Field(default=0.0, ge=0.0, le=MAX_COST_PARAMETER_BPS)
    slippage_bps: float = Field(default=0.0, ge=0.0, le=MAX_COST_PARAMETER_BPS)
    execution_constraint_model: str | None = Field(default=None, max_length=80)
    pricing_mode: str | None = Field(default=None, pattern="^(hfq|raw)$")
    benchmark_code: str | None = Field(default=None, max_length=40)
    symbols: list[str] | None = Field(default=None)
    rebalance_frequency: Literal["buy_and_hold", "weekly", "monthly"] = "buy_and_hold"
    weight_mode: Literal["equal", "custom", "market_cap"] = "equal"
    custom_weights: dict[str, float] | None = Field(default=None)


class ResolveBasketRequest(BaseModel):
    source_type: Literal["eastmoney_board", "domain_theme", "watchlist_group", "research_event"]
    entry_date: str | None = Field(default=None, max_length=20)
    board_code: str | None = Field(default=None, max_length=40)
    domain_id: str | None = Field(default=None, max_length=80)
    theme_id: str | None = Field(default=None, max_length=120)
    watchlist_group: str | None = Field(default=None, max_length=80)
    research_event_id: str | None = Field(default=None, max_length=120)
    exclude_st: bool = True
    pe_ttm_max: float | None = Field(default=None, gt=0)
    roe_min: float | None = None
    main_net_ratio_min: float | None = None
    min_exposure_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    max_symbols: int = Field(default=30, ge=1, le=200)


class BenchmarkDailyWriteRequest(BaseModel):
    benchmark_code: str = Field(default=DEFAULT_BENCHMARK_CODE, min_length=1, max_length=40)
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict] = Field(default_factory=list)
    fetched_at: str | None = None
    data_version: str = Field(default="v0", min_length=1, max_length=50)
    quality_status: str = Field(default="unknown", min_length=1, max_length=50)


class BenchmarkRefreshRequest(BaseModel):
    benchmark_code: str = Field(default=DEFAULT_BENCHMARK_CODE, min_length=1, max_length=40)
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)


class LimitFactRefreshRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)


class OrderFactWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict] = Field(default_factory=list)
    data_version: str = Field(default="order_fact_v1", min_length=1, max_length=50)
    quality_status: str = Field(default="observed", min_length=1, max_length=50)
    fetched_at: str | None = None


router = APIRouter(prefix="/backtests", tags=["backtests"])


@router.get("/readiness", response_model=BacktestResponse)
def backtest_readiness(
    universe_snapshot_id: str | None = Query(default=None, max_length=200),
    entry_date: str | None = Query(default=None, max_length=20),
    end_date: str | None = Query(default=None, max_length=20),
    valuation_policy: str = Query(default="strict_range", max_length=50),
    symbols: list[str] | None = Query(default=None),
) -> BacktestResponse:
    return BacktestResponse(
        **get_backtest_readiness(
            universe_snapshot_id,
            entry_date=entry_date,
            end_date=end_date,
            valuation_policy=valuation_policy,
            symbols=symbols,
        )
    )


@router.get("/benchmarks/coverage", response_model=BacktestResponse)
def benchmark_coverage(
    benchmark_code: str = Query(default=DEFAULT_BENCHMARK_CODE, max_length=40),
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    calendar_market: str = Query(default="CN_A_SHARE", max_length=50),
) -> BacktestResponse:
    try:
        data = get_benchmark_coverage(
            benchmark_code,
            start_date=start_date,
            end_date=end_date,
            calendar_market=calendar_market,
        )
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data=data, error=None)


@router.get("/benchmarks/daily", response_model=BacktestResponse)
def benchmark_daily(
    benchmark_code: str = Query(default=DEFAULT_BENCHMARK_CODE, max_length=40),
    start_date: str | None = Query(default=None, max_length=20),
    end_date: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=5000, ge=1, le=10000),
) -> BacktestResponse:
    try:
        records = list_benchmark_daily_records(
            benchmark_code,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data={"records": records, "count": len(records)}, error=None)


@router.post("/benchmarks/daily", response_model=BacktestResponse)
def benchmark_daily_write(request: BenchmarkDailyWriteRequest) -> BacktestResponse:
    try:
        result = upsert_benchmark_daily_records(**request.model_dump())
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data=result, error=None)


@router.post("/benchmarks/refresh", response_model=BacktestResponse)
def benchmark_refresh(request: BenchmarkRefreshRequest) -> BacktestResponse:
    result = refresh_benchmark_daily(
        request.benchmark_code,
        start_date=request.start_date,
        end_date=request.end_date,
    )
    return BacktestResponse(
        ok=bool(result.get("ok")),
        data=result,
        error=None if result.get("ok") else result.get("error"),
    )


@router.post("/execution-facts/limits/refresh", response_model=BacktestResponse)
def refresh_limit_fact_events(request: LimitFactRefreshRequest) -> BacktestResponse:
    """Fetch and persist observed limit events with per-day coverage."""

    try:
        result = refresh_limit_events(request.start_date, request.end_date)
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(
        ok=bool(result.get("write", {}).get("status") in {"passed", "partial"}),
        data={
            key: value
            for key, value in result.items()
            if key != "events"
        },
        error=None if result.get("status") in {"passed", "partial"} else "limit fact refresh failed",
    )


@router.get("/execution-facts/limits/coverage", response_model=BacktestResponse)
def limit_fact_coverage(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
) -> BacktestResponse:
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.market_store import connect_ro
        from app.platform_data.query_facade import get_open_trade_days

        try:
            open_days = get_open_trade_days(start_date[:10], end_date[:10])
            conn = connect_ro(get_market_db_path(configured_only=True))
            try:
                rows = conn.execute(
                    "SELECT trade_day, COUNT(*) AS cnt FROM stock_limit_status WHERE trade_day BETWEEN ? AND ? GROUP BY trade_day",
                    (start_date[:10], end_date[:10]),
                ).fetchall()
            finally:
                conn.close()
            day_counts = {str(r[0]): int(r[1]) for r in rows}
            missing = [d for d in open_days if d not in day_counts]
            event_count = sum(day_counts.values())
            cov_pct = round((len(open_days) - len(missing)) / len(open_days) * 100.0, 2) if open_days else 0.0
            return BacktestResponse(
                ok=True,
                data={
                    "status": "passed" if (open_days and not missing) else "partial",
                    "source_id": "qdc/qdc_market.sqlite:stock_limit_status",
                    "start_date": start_date[:10],
                    "end_date": end_date[:10],
                    "expected_date_count": len(open_days),
                    "observed_date_count": len(open_days) - len(missing),
                    "coverage_pct": cov_pct,
                    "event_count": event_count,
                    "missing_dates": missing,
                    "failed_dates": [],
                    "rows": [{"trade_date": d, "event_count": day_counts.get(d, 0)} for d in open_days],
                },
                error=None,
            )
        except Exception as exc:
            return BacktestResponse(ok=False, data=None, error=str(exc))
    try:
        result = get_limit_fact_coverage(start_date, end_date)
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data=result, error=None)


@router.post("/daily-backfill", response_model=BacktestResponse)
def backtest_daily_backfill(
    request: BacktestDailyBackfillRequest,
    background_tasks: BackgroundTasks,
) -> BacktestResponse:
    try:
        result = create_backtest_daily_backfill_job(**request.model_dump())
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    job = result.get("job") or {}
    background_tasks.add_task(execute_stock_daily_job, str(job.get("job_id") or ""))
    return BacktestResponse(ok=True, data=result, error=None)


@router.post("/daily-backfill/bulk", response_model=BacktestResponse)
def backtest_daily_bulk_backfill(
    request: BacktestBulkDailyBackfillRequest,
    background_tasks: BackgroundTasks,
) -> BacktestResponse:
    try:
        job = create_bulk_daily_backfill_job(**request.model_dump())
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_bulk_daily_backfill_job, str(job.get("job_id") or ""))
    return BacktestResponse(ok=True, data=job, error=None)


@router.get("/daily-backfill/bulk", response_model=BacktestResponse)
def backtest_daily_bulk_backfill_list(
    limit: int = Query(default=20, ge=1, le=100),
    universe_snapshot_id: str | None = Query(default=None, max_length=200),
) -> BacktestResponse:
    jobs = list_bulk_daily_backfill_jobs(limit=limit)
    if universe_snapshot_id:
        jobs = [job for job in jobs if job.get("universe_snapshot_id") == universe_snapshot_id]
    return BacktestResponse(ok=True, data={"jobs": jobs, "count": len(jobs)}, error=None)


@router.get("/daily-backfill/bulk/{job_id}", response_model=BacktestResponse)
def backtest_daily_bulk_backfill_detail(job_id: str) -> BacktestResponse:
    job = get_bulk_daily_backfill_job(job_id)
    if job is None:
        return BacktestResponse(ok=False, data=None, error="Bulk daily backfill job not found")
    return BacktestResponse(ok=True, data=job, error=None)


@router.post("/daily-backfill/bulk/{job_id}/retry", response_model=BacktestResponse)
def backtest_daily_bulk_backfill_retry(
    job_id: str,
    background_tasks: BackgroundTasks,
    max_retries: int = Query(default=3, ge=0, le=5),
) -> BacktestResponse:
    try:
        job = create_bulk_daily_backfill_retry_job(job_id, max_retries=max_retries)
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    background_tasks.add_task(execute_bulk_daily_backfill_job, str(job.get("job_id") or ""))
    return BacktestResponse(ok=True, data=job, error=None)


@router.get("/hypothesis-review", response_model=BacktestResponse)
def backtest_hypothesis_review(
    benchmark_code: str = Query(default=DEFAULT_BENCHMARK_CODE, max_length=40),
    limit: int = Query(default=100, ge=1, le=500),
    domain_id: str | None = Query(default=None, max_length=80),
) -> BacktestResponse:
    """Strictly read-only T+5 / T+20 / T+60 realization review for historical research hypotheses."""
    try:
        data = get_hypothesis_review(
            benchmark_code=benchmark_code,
            limit=limit,
            domain_id=domain_id,
        )
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data=data, error=None)


@router.post("/resolve-basket", response_model=BacktestResponse)
def backtest_resolve_basket(request: ResolveBasketRequest) -> BacktestResponse:
    """Read-only basket resolver from Eastmoney board, domain theme, watchlist group, or research event."""
    try:
        data = resolve_backtest_basket(**request.model_dump())
    except (FileNotFoundError, ValueError) as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=True, data=data, error=None)


@router.post("/static", response_model=BacktestResponse)
def backtest_static(request: StaticBacktestRequest) -> BacktestResponse:
    return BacktestResponse(**execute_static_backtest(**request.model_dump()))


@router.get("/execution-facts/orders/source-probe", response_model=BacktestResponse)
def backtest_order_source_probe() -> BacktestResponse:
    return BacktestResponse(ok=True, data=run_order_source_probe(), error=None)


@router.get("/static", response_model=BacktestResponse)
def backtest_static_list(
    limit: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default="succeeded", max_length=30),
    universe_snapshot_id: str | None = Query(default=None, max_length=200),
) -> BacktestResponse:
    return BacktestResponse(
        ok=True,
        data=list_static_backtests(
            limit=limit,
            status=status,
            universe_snapshot_id=universe_snapshot_id,
        ),
    )


@router.post("/static/{run_id}/execution-facts/orders", response_model=BacktestResponse)
def backtest_order_facts_write(run_id: str, request: OrderFactWriteRequest) -> BacktestResponse:
    try:
        result = persist_order_facts(run_id, **request.model_dump())
    except ValueError as exc:
        return BacktestResponse(ok=False, data=None, error=str(exc))
    return BacktestResponse(ok=result.get("fetch_status") in {"passed", "partial"}, data=result)


@router.get("/static/{run_id}/execution-facts/orders", response_model=BacktestResponse)
def backtest_order_facts_read(run_id: str) -> BacktestResponse:
    result = get_static_backtest(run_id)
    if result is None:
        return BacktestResponse(ok=False, data=None, error="Backtest run not found")
    return BacktestResponse(ok=True, data=list_order_facts(run_id))


@router.post("/static/{run_id}/execution-facts/orders/evaluate", response_model=BacktestResponse)
def backtest_order_facts_evaluate(run_id: str) -> BacktestResponse:
    result = evaluate_persisted_order_facts(run_id)
    if result is None:
        return BacktestResponse(ok=False, data=None, error="Backtest run not found")
    return BacktestResponse(ok=True, data=result)


@router.get("/static/{run_id}/industry-attribution", response_model=BacktestResponse)
def backtest_static_industry_attribution(
    run_id: str,
    level: str = Query(default="l3", pattern="^(l1|l2|l3)$"),
) -> BacktestResponse:
    try:
        result = get_static_backtest_industry_attribution(run_id, level=level)
    except ValueError as exc:
        return BacktestResponse(ok=False, error=str(exc))
    if result is None:
        return BacktestResponse(ok=False, error="Backtest run not found")
    return BacktestResponse(ok=True, data=result)


@router.get("/static/{run_id}/industry-curve", response_model=BacktestResponse)
def backtest_static_industry_curve(
    run_id: str,
    level: str = Query(default="l3", pattern="^(l1|l2|l3)$"),
    mode: str = Query(default="strict", pattern="^(strict|partial)$"),
) -> BacktestResponse:
    try:
        result = get_static_backtest_industry_curve(run_id, level=level, mode=mode)
    except ValueError as exc:
        return BacktestResponse(ok=False, error=str(exc))
    if result is None:
        return BacktestResponse(ok=False, error="Backtest run not found")
    return BacktestResponse(ok=True, data=result)


@router.get("/static/{run_id}", response_model=BacktestResponse)
def backtest_static_detail(run_id: str) -> BacktestResponse:
    result = get_static_backtest(run_id)
    if result is None:
        return BacktestResponse(ok=False, error="Backtest run not found")
    return BacktestResponse(ok=True, data=result)


@router.get("/static/{run_id}/analytics", response_model=BacktestResponse)
def backtest_static_analytics(run_id: str) -> BacktestResponse:
    result = get_static_backtest_analytics(run_id)
    if result is None:
        return BacktestResponse(ok=False, error="Backtest run not found")
    return BacktestResponse(ok=True, data=result)
