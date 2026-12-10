from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.data_history.gap_jobs import (
    create_financial_coverage_gap_job,
    execute_coverage_gap_job,
    get_coverage_gap_job,
    list_coverage_gap_jobs,
)
from app.data_history.jobs import (
    create_stock_daily_job,
    execute_stock_daily_job,
    get_stock_daily_job,
)
from app.data_history.sector_daily_canonical import get_system_sector_daily_quality
from app.market_universe.sector_source_contract import DEFAULT_SECTOR_SOURCE_ID


class HistoryResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


class StockDailyJobRequest(BaseModel):
    symbols: list[str] = Field(default_factory=list, max_length=5000)
    full_market: bool = False
    start_date: str | None = None
    end_date: str | None = None
    per_stock_limit: int = Field(default=500, ge=1, le=5000)
    batch_size: int = Field(default=20, ge=1, le=500)
    max_retries: int = Field(default=1, ge=0, le=3)


class FinancialCoverageGapJobRequest(BaseModel):
    as_of: str | None = None
    start_period: str | None = None
    end_period: str | None = None
    stock_code: str | None = Field(default=None, max_length=50)
    stock_codes: list[str] = Field(default_factory=list, max_length=5000)
    max_symbols: int = Field(default=5000, ge=1, le=5000)
    max_retries: int = Field(default=1, ge=0, le=3)


router = APIRouter(prefix="/history", tags=["data-history"])


@router.get("/quality/gap-jobs", response_model=HistoryResponse)
def list_history_quality_gap_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> HistoryResponse:
    return HistoryResponse(ok=True, data={"jobs": list_coverage_gap_jobs(limit=limit)}, error=None)


@router.post("/quality/financial-gap-jobs", response_model=HistoryResponse)
def create_financial_history_quality_gap_job(
    request: FinancialCoverageGapJobRequest,
) -> HistoryResponse:
    try:
        job = create_financial_coverage_gap_job(**request.model_dump())
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=job, error=None)


@router.post("/quality/gap-jobs/{job_id}/run", response_model=HistoryResponse)
def run_history_quality_gap_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    job = get_coverage_gap_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Coverage gap job not found")
    if job["status"] not in {"queued", "failed", "partial"}:
        return HistoryResponse(ok=False, data=job, error=f"Job cannot run from status: {job['status']}")
    background_tasks.add_task(execute_coverage_gap_job, job_id)
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/quality/sector-daily/system", response_model=HistoryResponse)
def system_sector_daily_quality(
    trade_date: str | None = None,
    sector_source_id: str = Query(default=DEFAULT_SECTOR_SOURCE_ID, pattern="^choice/sector$"),
) -> HistoryResponse:
    try:
        data = get_system_sector_daily_quality(
            trade_date=trade_date,
            sector_source_id=sector_source_id,
        )
    except ValueError as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)


@router.post("/jobs/stock-daily", response_model=HistoryResponse)
def create_stock_daily_update_job(
    request: StockDailyJobRequest,
    background_tasks: BackgroundTasks,
) -> HistoryResponse:
    if not request.symbols and not request.full_market:
        return HistoryResponse(
            ok=False,
            data=None,
            error="symbols is required unless full_market=true is explicitly set",
        )
    job = create_stock_daily_job(
        symbols=request.symbols,
        start_date=request.start_date,
        end_date=request.end_date,
        per_stock_limit=request.per_stock_limit,
        batch_size=request.batch_size,
        max_retries=request.max_retries,
    )
    background_tasks.add_task(execute_stock_daily_job, job["job_id"])
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/jobs/stock-daily/{job_id}", response_model=HistoryResponse)
def get_stock_daily_update_job(job_id: str) -> HistoryResponse:
    job = get_stock_daily_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Historical data job not found")
    return HistoryResponse(ok=True, data=job, error=None)


@router.get("/qdc-watermarks", response_model=HistoryResponse)
def history_qdc_watermarks() -> HistoryResponse:
    """Read-only QDC 9-domain watermark overview (zero DB writes, zero full-table scans)."""
    from app.platform_data.query_facade import get_qdc_watermarks_overview

    try:
        data = get_qdc_watermarks_overview()
    except (OSError, ValueError) as exc:
        return HistoryResponse(ok=False, data=None, error=str(exc))
    return HistoryResponse(ok=True, data=data, error=None)
