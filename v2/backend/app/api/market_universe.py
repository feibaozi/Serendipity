from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.market_universe.backfill import (
    create_universe_backfill_job,
    execute_universe_backfill_job,
    get_universe_backfill_job,
    list_universe_backfill_jobs,
)

from app.market_universe.service import (
    build_universe_snapshot,
    get_stock_master_quality,
    get_universe_coverage,
    get_universe_snapshot,
    list_stock_master_records,
    list_universe_members,
    list_universe_rules,
    list_universe_snapshots,
    refresh_stock_master,
)
from app.market_universe.state import (
    get_stock_master_history_quality,
    list_stock_master_history,
    upsert_stock_master_history_records,
    verify_stock_master_history_records,
)
from app.market_universe.state_source import (
    audit_history_state_sources,
    build_history_state_sample_report,
    get_history_state_source_capabilities,
)
from app.market_universe.state_backfill_jobs import (
    create_state_backfill_job,
    execute_state_backfill_job,
    get_state_backfill_job,
    list_state_backfill_jobs,
)
from app.market_universe.daily_update import (
    create_daily_update_job,
    execute_daily_update_job,
    get_daily_update_quality,
    get_daily_update_job,
    list_daily_update_jobs,
)
from app.market_universe.daily_quality_scan import (
    create_daily_quality_scan_job,
    create_retry_jobs_from_daily_quality_scan,
    execute_daily_quality_scan_job,
    execute_retry_jobs_and_refresh_scan,
    get_daily_quality_scan_job,
    list_daily_quality_scan_jobs,
)
from app.market_universe.scope import resolve_universe_scope
from app.market_universe.derived_market import DEFAULT_METRIC_VERSION, build_universe_market_metric, get_universe_market_metric

from app.market_universe.sector_import import (
    import_sector_membership_records,
    validate_sector_membership_import,
)
from app.market_universe.choice_sector_import import find_choice_sector_catalog_record
from app.market_universe.choice_industry_membership import (
    audit_choice_historical_industry,
    get_choice_industry_membership_evidence,
    list_choice_source_boundaries,
    list_choice_industry_membership_intervals,
    materialize_choice_historical_industry,
)
from app.market_universe.reviewed_industry_intervals import (
    import_reviewed_industry_intervals,
    validate_reviewed_industry_intervals,
)
from app.market_universe.sector_membership_jobs import (
    get_sector_membership_import_job,
    list_sector_membership_import_jobs,
)
from app.market_universe.sector_crosswalk import (
    get_sector_taxonomy_crosswalk_overview,
    import_sector_taxonomy_crosswalk,
    list_sector_taxonomy_crosswalk,
    validate_sector_taxonomy_crosswalk,
)

from app.market_universe.sector_sources import (
    audit_sector_membership_source,
    list_sector_membership_sources,
    list_sector_source_audits,
    persist_sector_source_audit,
)
from app.market_universe.full_sector_audit import run_full_market_sector_audit
from app.market_universe.sector_membership_bulk import (
    get_sector_membership_bulk_job,
    list_sector_membership_bulk_items,
    list_sector_membership_bulk_jobs,
)
from app.market_universe.sectors import (
    get_choice_sector_coverage,
    get_choice_full_market_sector_coverage,
    get_full_market_sector_coverage,
    get_sector_mapping_coverage,
    get_sector_mapping_quality,
    list_sector_memberships,
    list_sector_registry,
    upsert_sector_membership_records,
    upsert_sector_registry_records,
)


class UniverseResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


class MasterRefreshRequest(BaseModel):
    source_run_id: str | None = Field(default=None, max_length=200)


class MasterHistoryUpsertRequest(BaseModel):
    as_of_date: str = Field(min_length=8, max_length=20)
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    source_run_id: str | None = Field(default=None, max_length=200)
    fetched_at: str | None = Field(default=None, max_length=100)
    data_version: str = Field(default="v0", max_length=100)
    quality_status: str = Field(default="unknown", max_length=50)


class HistoryStateSourceAuditRequest(BaseModel):
    stock_code: str = Field(default="000001.SZ", min_length=1, max_length=20)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)


class HistoryStateSampleReportRequest(BaseModel):
    stock_code: str = Field(default="000001.SZ", min_length=1, max_length=20)
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    target_dates: list[str] = Field(default_factory=list, max_length=5000)


class HistoryStateVerificationRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    source_run_id: str | None = Field(default=None, max_length=200)
    as_of_dates: list[str] = Field(default_factory=list, max_length=5000)
    write: bool = False


class HistoryStateBackfillRequest(BaseModel):
    as_of_dates: list[str] = Field(min_length=1, max_length=5000)
    rule_ids: list[str] = Field(default_factory=lambda: ["BACKTEST_A"], max_length=20)
    rule_version: str | None = Field(default=None, max_length=50)
    market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    max_dates: int = Field(default=10, ge=1, le=20)
    dry_run: bool = True
    rebuild_snapshots: bool = True
    history_window_start: str | None = Field(default=None, max_length=20)
    history_window_end: str | None = Field(default=None, max_length=20)
    source_run_id: str | None = Field(default=None, max_length=200)


class DailyUniverseUpdateRequest(BaseModel):
    as_of_date: str | None = Field(default=None, max_length=20)
    rule_ids: list[str] = Field(default_factory=lambda: ["BACKTEST_A"], max_length=20)
    rule_version: str | None = Field(default=None, max_length=50)
    market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    dry_run: bool = True
    refresh_trade_calendar: bool = True
    refresh_stock_basic: bool = True
    materialize_prices: bool = True
    rebuild_snapshots: bool = True


class DailyUniverseQualityScanRequest(BaseModel):
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    max_dates: int = Field(default=31, ge=1, le=500)


class DailyUniverseQualityRetryRequest(BaseModel):
    dry_run: bool = True
    max_dates: int = Field(default=50, ge=1, le=100)


class UniverseBuildRequest(BaseModel):
    rule_id: str = Field(min_length=1, max_length=100)
    rule_version: str | None = Field(default=None, max_length=50)
    market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    as_of_date: str = Field(min_length=8, max_length=20)
    source_run_id: str | None = Field(default=None, max_length=200)


class UniverseBackfillRequest(BaseModel):
    start_date: str | None = Field(default=None, max_length=20)
    end_date: str | None = Field(default=None, max_length=20)
    rule_ids: list[str] = Field(default_factory=list, max_length=20)
    rule_version: str | None = Field(default=None, max_length=50)
    market: str = Field(default="A_SHARE", min_length=1, max_length=50)
    max_dates: int = Field(default=20, ge=1, le=100)
    source_run_id: str | None = Field(default=None, max_length=200)


class UniverseMarketMetricBuildRequest(BaseModel):
    universe_snapshot_id: str = Field(min_length=1, max_length=200)
    metric_version: str = Field(default=DEFAULT_METRIC_VERSION, min_length=1, max_length=100)

class SectorRegistryWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    fetched_at: str | None = Field(default=None, max_length=100)
    data_version: str = Field(default="v0", max_length=100)
    quality_status: str = Field(default="unknown", max_length=50)


class SectorMembershipWriteRequest(BaseModel):
    source_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=50000)
    source_run_id: str | None = Field(default=None, max_length=200)
    fetched_at: str | None = Field(default=None, max_length=100)
    data_version: str = Field(default="v0", max_length=100)
    quality_status: str = Field(default="unknown", max_length=50)




class SectorMembershipImportRequest(BaseModel):
    audit_id: str = Field(min_length=1, max_length=200)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=50000)
    as_of_date: str | None = Field(default=None, max_length=20)
    min_match_rate: float = Field(default=0.98, ge=0, le=1)
    dry_run: bool = True

class SectorSourceAuditRequest(BaseModel):
    source_id: str = Field(default="akshare_eastmoney", max_length=200)
    sector_type: str = Field(default="concept", pattern="^(concept|industry)$")
    sector_name: str | None = Field(default=None, max_length=200)
    sector_code: str | None = Field(default=None, max_length=20)
    as_of_date: str | None = Field(default=None, max_length=20)
    sample_limit: int = Field(default=100, ge=1, le=500)


class FullMarketSectorAuditRequest(BaseModel):
    trade_dates: list[str] = Field(min_length=1, max_length=31)
    sample_sector_limit: int = Field(default=5, ge=1, le=20)
    sample_member_limit: int = Field(default=10, ge=1, le=100)
    page_size: int = Field(default=1000, ge=1, le=3000)
    max_pages: int = Field(default=20, ge=1, le=100)


class SectorCatalogBackfillRequest(BaseModel):
    confirm_write: bool = False
    page_size: int = Field(default=1000, ge=1, le=3000)
    max_pages: int = Field(default=20, ge=1, le=100)


class SectorMembershipBulkRequest(BaseModel):
    as_of_date: str = Field(min_length=8, max_length=10)
    sector_types: list[str] = Field(default_factory=lambda: ["concept"], max_length=2)
    sector_limit: int | None = Field(default=None, ge=1, le=2500)
    sector_offset: int = Field(default=0, ge=0, le=2500)
    batch_size: int = Field(default=20, ge=1, le=100)
    confirm_write: bool = False


class SectorMembershipBackfillJobRequest(BaseModel):
    audit_id: str = Field(min_length=1, max_length=200)
    sector_type: str = Field(default="concept", pattern="^(concept|industry)$")
    sector_name: str = Field(min_length=1, max_length=200)
    as_of_date: str = Field(min_length=8, max_length=20)
    source_id: str = Field(default="tushare/ths_member", max_length=200)
    page_size: int = Field(default=7000, ge=1, le=10000)
    max_pages: int = Field(default=100, ge=1, le=1000)
    min_match_rate: float = Field(default=0.98, ge=0, le=1)
    dry_run: bool = True


class ChoiceIndustryIntervalRefreshRequest(BaseModel):
    start_date: str = Field(min_length=8, max_length=20)
    end_date: str = Field(min_length=8, max_length=20)
    stock_codes: list[str] = Field(default_factory=list, max_length=10000)
    sample_limit: int = Field(default=100, ge=1, le=1000)
    dry_run: bool = True


class ReviewedIndustryIntervalImportRequest(BaseModel):
    evidence_ref: str = Field(min_length=1, max_length=500)
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=10000)
    min_match_rate: float = Field(default=0.98, ge=0, le=1)
    dry_run: bool = True


class SectorTaxonomyCrosswalkRequest(BaseModel):
    records: list[dict[str, Any]] = Field(default_factory=list, max_length=5000)
    quality_status: str = Field(default="reviewed", pattern="^(reviewed|verified)$")
    dry_run: bool = True

router = APIRouter(prefix="/universe", tags=["market-universe"])


@router.get("/sectors", response_model=UniverseResponse)
def universe_sectors(
    sector_type: str | None = None,
    source_id: str | None = None,
    query: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> UniverseResponse:
    try:
        rows = list_sector_registry(
            sector_type=sector_type,
            source_id=source_id,
            query=query,
            limit=limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"sectors": rows, "count": len(rows)})


@router.post("/sectors", response_model=UniverseResponse)
def write_universe_sectors(request: SectorRegistryWriteRequest) -> UniverseResponse:
    try:
        result = upsert_sector_registry_records(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.get("/sectors/memberships", response_model=UniverseResponse)
def universe_sector_memberships(
    sector_id: str | None = None,
    sector_type: str | None = None,
    sector_code: str | None = None,
    stock_code: str | None = None,
    as_of_date: str | None = None,
    source_id: str | None = None,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> UniverseResponse:
    try:
        rows = list_sector_memberships(
            sector_id=sector_id,
            sector_type=sector_type,
            sector_code=sector_code,
            stock_code=stock_code,
            as_of_date=as_of_date,
            source_id=source_id,
            limit=limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"memberships": rows, "count": len(rows)})


@router.post("/sectors/memberships", response_model=UniverseResponse)
def write_universe_sector_memberships(request: SectorMembershipWriteRequest) -> UniverseResponse:
    try:
        result = upsert_sector_membership_records(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)



@router.get("/sectors/sources", response_model=UniverseResponse)
def list_universe_sector_sources() -> UniverseResponse:
    return UniverseResponse(ok=True, data={"sources": list_sector_membership_sources()})


@router.post("/sectors/source-audit", response_model=UniverseResponse)
def universe_sector_source_audit(request: SectorSourceAuditRequest) -> UniverseResponse:
    requested_at = datetime.now(timezone.utc).isoformat()
    result = audit_sector_membership_source(**request.model_dump())
    result["requested_at"] = requested_at
    result["completed_at"] = datetime.now(timezone.utc).isoformat()
    result["audit_id"] = persist_sector_source_audit(result)
    return UniverseResponse(ok=True, data=result)


@router.get("/sectors/source-audit", response_model=UniverseResponse)
def list_universe_sector_source_audits(
    adapter_id: str | None = None,
    source_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    return UniverseResponse(
        ok=True,
        data={"audits": list_sector_source_audits(adapter_id=adapter_id, source_id=source_id, status=status, limit=limit)},
    )


@router.post("/sectors/memberships/validate-import", response_model=UniverseResponse)
def validate_universe_sector_membership_import(request: SectorMembershipImportRequest) -> UniverseResponse:
    try:
        payload = request.model_dump()
        payload.pop("dry_run", None)
        report = validate_sector_membership_import(**payload)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=report)


@router.post("/sectors/memberships/import", response_model=UniverseResponse)
def import_universe_sector_memberships(request: SectorMembershipImportRequest) -> UniverseResponse:
    try:
        report = import_sector_membership_records(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=report)


@router.post("/sectors/membership-backfill/jobs", response_model=UniverseResponse)
def create_universe_sector_membership_backfill_job(
    request: SectorMembershipBackfillJobRequest,
) -> UniverseResponse:
    return UniverseResponse(
        ok=False,
        error="旧 THS 成员回填入口已停用。请使用 Choice 板块更新任务。",
        data={"code": "legacy_ths_membership_writer_disabled", "replacement": "choice_sector_membership_update"},
    )


@router.post("/sectors/membership-backfill/jobs/{job_id}/run", response_model=UniverseResponse)
def run_universe_sector_membership_backfill_job(job_id: str) -> UniverseResponse:
    return UniverseResponse(
        ok=False,
        error="旧 THS 成员回填入口已停用。请使用 Choice 板块更新任务。",
        data={"code": "legacy_ths_membership_writer_disabled", "replacement": "choice_sector_membership_update"},
    )


@router.get("/sectors/membership-backfill/jobs", response_model=UniverseResponse)
def list_universe_sector_membership_backfill_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    return UniverseResponse(
        ok=True,
        data={"jobs": list_sector_membership_import_jobs(limit=limit)},
    )


@router.post("/sectors/full-audit", response_model=UniverseResponse)
def full_market_sector_source_audit(request: FullMarketSectorAuditRequest) -> UniverseResponse:
    try:
        report = run_full_market_sector_audit(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(
        ok=report["status"] != "failed",
        data=report,
        error=None if report["status"] != "failed" else "full market sector source audit failed",
    )


@router.post("/sectors/catalog/backfill", response_model=UniverseResponse)
def backfill_full_market_sector_catalog(request: SectorCatalogBackfillRequest) -> UniverseResponse:
    return UniverseResponse(
        ok=False,
        data={"code": "legacy_ths_catalog_writer_disabled", "replacement": "choice_fixed_catalog"},
        error="旧 THS 目录回填入口已停用。系统目录固定使用 Choice 项目目录。",
    )


@router.post("/sectors/membership-bulk/jobs", response_model=UniverseResponse)
def create_full_market_sector_membership_job(request: SectorMembershipBulkRequest) -> UniverseResponse:
    return UniverseResponse(
        ok=False,
        error="旧 THS 成员批任务入口已停用。请使用 Choice 板块更新任务。",
        data={"code": "legacy_ths_membership_writer_disabled", "replacement": "choice_sector_membership_update"},
    )


@router.post("/sectors/membership-bulk/jobs/{job_id}/run", response_model=UniverseResponse)
def run_full_market_sector_membership_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    return UniverseResponse(
        ok=False,
        error="旧 THS 成员批任务入口已停用。请使用 Choice 板块更新任务。",
        data={"code": "legacy_ths_membership_writer_disabled", "replacement": "choice_sector_membership_update"},
    )


@router.get("/sectors/membership-bulk/jobs", response_model=UniverseResponse)
def list_full_market_sector_membership_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    return UniverseResponse(ok=True, data={"jobs": list_sector_membership_bulk_jobs(limit=limit)})


@router.get("/sectors/membership-bulk/jobs/{job_id}", response_model=UniverseResponse)
def get_full_market_sector_membership_job(job_id: str) -> UniverseResponse:
    job = get_sector_membership_bulk_job(job_id)
    if not job:
        return UniverseResponse(ok=False, error="sector membership bulk job not found")
    return UniverseResponse(ok=True, data={"job": job})


@router.get("/sectors/membership-bulk/jobs/{job_id}/items", response_model=UniverseResponse)
def list_full_market_sector_membership_items(
    job_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    status: str | None = Query(default=None, max_length=20),
) -> UniverseResponse:
    job = get_sector_membership_bulk_job(job_id)
    if not job:
        return UniverseResponse(ok=False, error="sector membership bulk job not found")
    return UniverseResponse(
        ok=True,
        data={"items": list_sector_membership_bulk_items(job_id, limit=limit, status=status)},
    )


@router.get("/sectors/membership-backfill/jobs/{job_id}", response_model=UniverseResponse)
def get_universe_sector_membership_backfill_job(job_id: str) -> UniverseResponse:
    job = get_sector_membership_import_job(job_id)
    if not job:
        return UniverseResponse(ok=False, error="membership import job not found")
    return UniverseResponse(ok=True, data={"job": job})

@router.get("/sectors/quality", response_model=UniverseResponse)
def universe_sector_mapping_quality(as_of_date: str | None = None) -> UniverseResponse:
    try:
        data = get_sector_mapping_quality(as_of_date=as_of_date)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.get("/sectors/quality/overview", response_model=UniverseResponse)
def universe_full_market_sector_coverage(
    as_of_date: str | None = Query(default=None, min_length=8, max_length=20),
) -> UniverseResponse:
    try:
        data = get_choice_full_market_sector_coverage(as_of_date=as_of_date)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.get("/sectors/quality/choice", response_model=UniverseResponse)
def universe_choice_sector_coverage(
    as_of_date: str | None = Query(default=None, min_length=8, max_length=20),
) -> UniverseResponse:
    try:
        data = get_choice_sector_coverage(as_of_date=as_of_date)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.get("/sectors/quality/coverage", response_model=UniverseResponse)
def universe_sector_mapping_coverage(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    stock_codes: str = Query(..., description="Comma-separated stock codes"),
    sector_type: str = Query(default="industry", pattern="^(industry|concept|board)$"),
    calendar_market: str = Query(default="CN_A_SHARE", max_length=50),
) -> UniverseResponse:
    try:
        data = get_sector_mapping_coverage(
            start_date=start_date,
            end_date=end_date,
            stock_codes=[item.strip() for item in stock_codes.split(",") if item.strip()],
            sector_type=sector_type,
            calendar_market=calendar_market,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.get("/sectors/crosswalk", response_model=UniverseResponse)
def universe_sector_taxonomy_crosswalk(
    from_sector_code: str | None = None,
    relation_type: str | None = None,
    quality_status: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
) -> UniverseResponse:
    try:
        if from_sector_code or relation_type or quality_status:
            rows = list_sector_taxonomy_crosswalk(
                from_sector_code=from_sector_code,
                relation_type=relation_type,
                quality_status=quality_status,
                limit=limit,
            )
            data = {"crosswalks": rows, "count": len(rows), "display_only": True}
        else:
            data = get_sector_taxonomy_crosswalk_overview(limit=limit)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.post("/sectors/crosswalk/validate", response_model=UniverseResponse)
def validate_universe_sector_taxonomy_crosswalk(
    request: SectorTaxonomyCrosswalkRequest,
) -> UniverseResponse:
    try:
        report = validate_sector_taxonomy_crosswalk(
            request.records,
            quality_status=request.quality_status,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=report["status"] == "passed", data=report)


@router.post("/sectors/crosswalk/import", response_model=UniverseResponse)
def import_universe_sector_taxonomy_crosswalk(
    request: SectorTaxonomyCrosswalkRequest,
) -> UniverseResponse:
    try:
        report = import_sector_taxonomy_crosswalk(
            request.records,
            quality_status=request.quality_status,
            dry_run=request.dry_run,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=report["status"] == "passed", data=report)


@router.post("/sectors/industry-intervals/refresh", response_model=UniverseResponse)
def refresh_universe_industry_intervals(
    request: ChoiceIndustryIntervalRefreshRequest,
) -> UniverseResponse:
    return refresh_choice_universe_industry_intervals(request)


@router.post("/sectors/choice-industry-intervals/refresh", response_model=UniverseResponse)
def refresh_choice_universe_industry_intervals(
    request: ChoiceIndustryIntervalRefreshRequest,
) -> UniverseResponse:
    try:
        if request.dry_run:
            result = audit_choice_historical_industry(
                start_date=request.start_date,
                end_date=request.end_date,
                stock_codes=request.stock_codes or None,
                sample_limit=request.sample_limit,
            )
        else:
            result = materialize_choice_historical_industry(
                start_date=request.start_date,
                end_date=request.end_date,
                stock_codes=request.stock_codes or None,
                write=True,
            )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(
        ok=bool(result.get("strict_ready")) or result.get("status") == "succeeded",
        data=result,
        error=None if bool(result.get("strict_ready")) or result.get("status") == "succeeded" else result.get("reason"),
    )


@router.get("/sectors/industry-intervals", response_model=UniverseResponse)
def universe_industry_intervals(
    stock_code: str | None = None,
    sector_code: str | None = None,
    as_of_date: str | None = None,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> UniverseResponse:
    try:
        rows = list_choice_industry_membership_intervals(
            stock_code=stock_code,
            sector_code=sector_code,
            as_of_date=as_of_date,
            limit=limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"intervals": rows, "count": len(rows)})


@router.get("/sectors/industry-intervals/quality", response_model=UniverseResponse)
def universe_industry_interval_quality(
    start_date: str | None = Query(default=None, min_length=8, max_length=20),
    end_date: str | None = Query(default=None, min_length=8, max_length=20),
    market: str = Query(default="CN_A_SHARE", max_length=50),
) -> UniverseResponse:
    try:
        from app.data_history.trade_calendar import get_official_history_scope

        scope = get_official_history_scope(market=market)
        resolved_start = start_date or str(scope.get("start_date") or "")
        resolved_end = end_date or str(scope.get("end_date") or "")
        if not resolved_start or not resolved_end:
            return UniverseResponse(
                ok=False,
                data={
                    "status": "blocked",
                    "strict_ready": False,
                    "reason": "official_history_scope_unavailable",
                    "taxonomy": "choice",
                    "source_id": "choice/sector",
                },
                error="official_history_scope_unavailable",
            )
        data = audit_choice_historical_industry(
            start_date=resolved_start,
            end_date=resolved_end,
            sample_limit=100,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=bool(data.get("strict_ready")), data=data)


@router.get("/sectors/choice-industry-boundaries", response_model=UniverseResponse)
def universe_choice_industry_boundaries() -> UniverseResponse:
    return UniverseResponse(
        ok=True,
        data={
            "source_id": "choice/sector",
            "taxonomy": "choice",
            "boundaries": list_choice_source_boundaries(),
        },
    )


@router.post("/sectors/industry-intervals/reviewed/validate", response_model=UniverseResponse)
def validate_reviewed_universe_industry_intervals(
    request: ReviewedIndustryIntervalImportRequest,
) -> UniverseResponse:
    try:
        data = validate_reviewed_industry_intervals(
            evidence_ref=request.evidence_ref,
            records=request.records,
            min_match_rate=request.min_match_rate,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.post("/sectors/industry-intervals/reviewed/import", response_model=UniverseResponse)
def import_reviewed_universe_industry_intervals(
    request: ReviewedIndustryIntervalImportRequest,
) -> UniverseResponse:
    try:
        data = import_reviewed_industry_intervals(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=bool(data.get("ok")), data=data)


@router.get("/sectors/industry-intervals/evidence", response_model=UniverseResponse)
def universe_industry_interval_evidence(
    start_date: str = Query(..., min_length=8, max_length=20),
    end_date: str = Query(..., min_length=8, max_length=20),
    stock_codes: str = Query(..., description="Comma-separated stock codes"),
    calendar_market: str = Query(default="CN_A_SHARE", max_length=50),
    sample_limit: int = Query(default=200, ge=1, le=1000),
) -> UniverseResponse:
    try:
        data = get_choice_industry_membership_evidence(
            start_date=start_date,
            end_date=end_date,
            stock_codes=[item.strip() for item in stock_codes.split(",") if item.strip()],
            calendar_market=calendar_market,
            sample_limit=sample_limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.get("/master", response_model=UniverseResponse)
def universe_master(
    stock_code: str | None = None,
    name: str | None = None,
    market: str | None = "A_SHARE",
    list_status: str | None = None,
    include_st: bool = True,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> UniverseResponse:
    rows = list_stock_master_records(
        stock_code=stock_code,
        name=name,
        market=market,
        list_status=list_status,
        include_st=include_st,
        limit=limit,
    )
    return UniverseResponse(ok=True, data={"records": rows, "count": len(rows)})


@router.post("/master/history", response_model=UniverseResponse)
def universe_master_history_upsert(request: MasterHistoryUpsertRequest) -> UniverseResponse:
    try:
        result = upsert_stock_master_history_records(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.get("/master/history", response_model=UniverseResponse)
def universe_master_history(
    stock_code: str | None = None,
    as_of_date: str | None = None,
    source_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> UniverseResponse:
    try:
        rows = list_stock_master_history(
            stock_code=stock_code,
            as_of_date=as_of_date,
            source_id=source_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"records": rows, "count": len(rows)})


@router.get("/master/history/quality", response_model=UniverseResponse)
def universe_master_history_quality() -> UniverseResponse:
    return UniverseResponse(ok=True, data=get_stock_master_history_quality())


@router.post("/master/history/backfill", response_model=UniverseResponse)
def universe_master_history_backfill(
    request: HistoryStateBackfillRequest,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    try:
        job = create_state_backfill_job(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_state_backfill_job, job["job_id"])
    return UniverseResponse(ok=True, data=job)


@router.get("/master/history/backfill", response_model=UniverseResponse)
def universe_master_history_backfill_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    rows = list_state_backfill_jobs(limit=limit)
    return UniverseResponse(ok=True, data={"jobs": rows, "count": len(rows)})


@router.get("/master/history/backfill/{job_id}", response_model=UniverseResponse)
def universe_master_history_backfill_job(job_id: str) -> UniverseResponse:
    job = get_state_backfill_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History state backfill job not found")
    return UniverseResponse(ok=True, data=job)


@router.post("/master/history/backfill/{job_id}/resume", response_model=UniverseResponse)
def universe_master_history_backfill_resume(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    job = get_state_backfill_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="History state backfill job not found")
    if job["status"] == "running":
        return UniverseResponse(ok=False, error="History state backfill job is already running")
    if job["status"] == "succeeded":
        return UniverseResponse(ok=True, data=job)
    background_tasks.add_task(execute_state_backfill_job, job_id)
    return UniverseResponse(ok=True, data=job)


@router.get("/master/history/source-capabilities", response_model=UniverseResponse)
def universe_master_history_source_capabilities() -> UniverseResponse:
    return UniverseResponse(ok=True, data=get_history_state_source_capabilities())


@router.post("/daily-update/jobs", response_model=UniverseResponse)
def create_universe_daily_update_job(
    request: DailyUniverseUpdateRequest,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    try:
        payload = request.model_dump()
        payload["refresh_calendar"] = payload.pop("refresh_trade_calendar")
        payload["refresh_basic"] = payload.pop("refresh_stock_basic")
        job = create_daily_update_job(**payload)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_daily_update_job, job["job_id"])
    return UniverseResponse(ok=True, data=job)


@router.get("/daily-update/jobs", response_model=UniverseResponse)
def list_universe_daily_update_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    rows = list_daily_update_jobs(limit=limit)
    return UniverseResponse(ok=True, data={"jobs": rows, "count": len(rows)})


@router.get("/daily-update/quality", response_model=UniverseResponse)
def universe_daily_update_quality(
    as_of_date: str | None = None,
    market: str = "A_SHARE",
) -> UniverseResponse:
    try:
        data = get_daily_update_quality(as_of_date=as_of_date, market=market)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)


@router.post("/daily-update/quality-scans", response_model=UniverseResponse)
def create_universe_daily_quality_scan(
    request: DailyUniverseQualityScanRequest,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    try:
        job = create_daily_quality_scan_job(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_daily_quality_scan_job, job["job_id"])
    return UniverseResponse(ok=True, data=job)


@router.get("/daily-update/quality-scans", response_model=UniverseResponse)
def list_universe_daily_quality_scans(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    rows = list_daily_quality_scan_jobs(limit=limit)
    return UniverseResponse(ok=True, data={"jobs": rows, "count": len(rows)})


@router.get("/daily-update/quality-scans/{job_id}", response_model=UniverseResponse)
def get_universe_daily_quality_scan(job_id: str) -> UniverseResponse:
    job = get_daily_quality_scan_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Daily universe quality scan not found")
    return UniverseResponse(ok=True, data=job)


@router.post("/daily-update/quality-scans/{job_id}/retry", response_model=UniverseResponse)
def retry_universe_daily_quality_scan(
    job_id: str,
    request: DailyUniverseQualityRetryRequest,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    try:
        result = create_retry_jobs_from_daily_quality_scan(
            job_id,
            dry_run=request.dry_run,
            max_dates=request.max_dates,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    background_tasks.add_task(
        execute_retry_jobs_and_refresh_scan,
        job_id,
        result.get("retry_jobs_created", []),
    )
    return UniverseResponse(ok=True, data=result)


@router.get("/sectors/choice-catalog", response_model=UniverseResponse)
def lookup_choice_sector_catalog(
    sector_code: str = Query(..., min_length=4, max_length=12),
    sector_type: str = Query(default="industry", pattern="^(concept|industry)$"),
) -> UniverseResponse:
    try:
        record = find_choice_sector_catalog_record(sector_code, sector_type=sector_type)
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"sector": record})


@router.get("/daily-update/jobs/{job_id}", response_model=UniverseResponse)
def get_universe_daily_update_job(job_id: str) -> UniverseResponse:
    job = get_daily_update_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Daily universe update job not found")
    return UniverseResponse(ok=True, data=job)


@router.post("/daily-update/jobs/{job_id}/resume", response_model=UniverseResponse)
def resume_universe_daily_update_job(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    job = get_daily_update_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Daily universe update job not found")
    if job["status"] == "running":
        return UniverseResponse(ok=False, error="Daily universe update job is already running")
    if job["status"] == "succeeded":
        return UniverseResponse(ok=True, data=job)
    background_tasks.add_task(execute_daily_update_job, job_id)
    return UniverseResponse(ok=True, data=job)


@router.get("/scope", response_model=UniverseResponse)
def universe_scope(snapshot_id: str | None = None) -> UniverseResponse:
    return UniverseResponse(ok=True, data=resolve_universe_scope(snapshot_id), error=None)


@router.post("/market-metrics/build", response_model=UniverseResponse)
def universe_market_metric_build(request: UniverseMarketMetricBuildRequest) -> UniverseResponse:
    result = build_universe_market_metric(**request.model_dump())
    return UniverseResponse(**result)


@router.get("/market-metrics", response_model=UniverseResponse)
def universe_market_metric(
    universe_snapshot_id: str | None = None,
    as_of_date: str | None = None,
    metric_version: str = DEFAULT_METRIC_VERSION,
) -> UniverseResponse:
    result = get_universe_market_metric(
        universe_snapshot_id,
        as_of_date=as_of_date,
        metric_version=metric_version,
    )
    return UniverseResponse(**result)


@router.post("/master/history/source-audit", response_model=UniverseResponse)
def universe_master_history_source_audit(
    request: HistoryStateSourceAuditRequest | None = None,
) -> UniverseResponse:
    try:
        result = audit_history_state_sources(**(request.model_dump() if request else {}))
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.post("/master/history/source-sample-report", response_model=UniverseResponse)
def universe_master_history_source_sample_report(
    request: HistoryStateSampleReportRequest | None = None,
) -> UniverseResponse:
    try:
        result = build_history_state_sample_report(
            **(request.model_dump() if request else {})
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.post("/master/history/verify", response_model=UniverseResponse)
def universe_master_history_verify(
    request: HistoryStateVerificationRequest,
) -> UniverseResponse:
    try:
        result = verify_stock_master_history_records(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.get("/master/quality", response_model=UniverseResponse)
def universe_master_quality(market: str = "A_SHARE") -> UniverseResponse:
    return UniverseResponse(ok=True, data=get_stock_master_quality(market=market))


@router.post("/master/refresh", response_model=UniverseResponse)
def universe_master_refresh(request: MasterRefreshRequest | None = None) -> UniverseResponse:
    return UniverseResponse(
        ok=True,
        data=refresh_stock_master(source_run_id=request.source_run_id if request else None),
    )


@router.get("/rules", response_model=UniverseResponse)
def universe_rules(include_inactive: bool = False) -> UniverseResponse:
    return UniverseResponse(ok=True, data={"rules": list_universe_rules(include_inactive=include_inactive)})


@router.get("/snapshots", response_model=UniverseResponse)
def universe_snapshots(
    rule_id: str | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = Query(default=100, ge=1, le=5000),
) -> UniverseResponse:
    try:
        rows = list_universe_snapshots(
            rule_id=rule_id,
            rule_version=rule_version,
            market=market,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data={"snapshots": rows, "count": len(rows)})


@router.post("/snapshots/backfill", response_model=UniverseResponse)
def universe_snapshot_backfill(
    request: UniverseBackfillRequest,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    try:
        job = create_universe_backfill_job(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    background_tasks.add_task(execute_universe_backfill_job, job["job_id"])
    return UniverseResponse(ok=True, data=job)


@router.get("/snapshots/backfill", response_model=UniverseResponse)
def universe_snapshot_backfill_jobs(
    limit: int = Query(default=20, ge=1, le=100),
) -> UniverseResponse:
    rows = list_universe_backfill_jobs(limit=limit)
    return UniverseResponse(ok=True, data={"jobs": rows, "count": len(rows)})


@router.get("/snapshots/backfill/{job_id}", response_model=UniverseResponse)
def universe_snapshot_backfill_job(job_id: str) -> UniverseResponse:
    job = get_universe_backfill_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Universe backfill job not found")
    return UniverseResponse(ok=True, data=job)


@router.post("/snapshots/backfill/{job_id}/resume", response_model=UniverseResponse)
def universe_snapshot_backfill_resume(
    job_id: str,
    background_tasks: BackgroundTasks,
) -> UniverseResponse:
    job = get_universe_backfill_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Universe backfill job not found")
    if job["status"] == "running":
        return UniverseResponse(ok=False, error="Universe backfill job is already running")
    if job["status"] == "succeeded":
        return UniverseResponse(ok=True, data=job)
    background_tasks.add_task(execute_universe_backfill_job, job_id)
    return UniverseResponse(ok=True, data=job)


@router.get("/snapshots/{snapshot_id}", response_model=UniverseResponse)
def universe_snapshot(snapshot_id: str) -> UniverseResponse:
    snapshot = get_universe_snapshot(snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Universe snapshot not found")
    return UniverseResponse(ok=True, data=snapshot)


@router.get("/snapshots/{snapshot_id}/members", response_model=UniverseResponse)
def universe_snapshot_members(
    snapshot_id: str,
    included_only: bool | None = None,
    stock_code: str | None = None,
    limit: int = Query(default=5000, ge=1, le=10000),
) -> UniverseResponse:
    if get_universe_snapshot(snapshot_id) is None:
        raise HTTPException(status_code=404, detail="Universe snapshot not found")
    rows = list_universe_members(
        snapshot_id,
        included_only=included_only,
        stock_code=stock_code,
        limit=limit,
    )
    return UniverseResponse(ok=True, data={"members": rows, "count": len(rows)})


@router.post("/snapshots/build", response_model=UniverseResponse)
def universe_snapshot_build(request: UniverseBuildRequest) -> UniverseResponse:
    try:
        result = build_universe_snapshot(**request.model_dump())
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=result)


@router.get("/coverage", response_model=UniverseResponse)
def universe_coverage(
    rule_id: str | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    start_date: str | None = None,
    end_date: str | None = None,
) -> UniverseResponse:
    try:
        data = get_universe_coverage(
            rule_id=rule_id,
            rule_version=rule_version,
            market=market,
            start_date=start_date,
            end_date=end_date,
        )
    except ValueError as exc:
        return UniverseResponse(ok=False, error=str(exc))
    return UniverseResponse(ok=True, data=data)
