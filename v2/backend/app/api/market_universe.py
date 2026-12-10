from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.market_universe.choice_industry_membership import list_choice_source_boundaries
from app.market_universe.choice_sector_import import find_choice_sector_catalog_record
from app.market_universe.full_sector_audit import run_full_market_sector_audit
from app.market_universe.scope import resolve_universe_scope
from app.market_universe.sector_crosswalk import (
    get_sector_taxonomy_crosswalk_overview,
    list_sector_taxonomy_crosswalk,
)
from app.market_universe.sector_sources import (
    audit_sector_membership_source,
    list_sector_source_audits,
    persist_sector_source_audit,
)
from app.market_universe.sectors import get_choice_full_market_sector_coverage


class UniverseResponse(BaseModel):
    ok: bool
    data: dict | list | None = None
    error: str | None = None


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


router = APIRouter(prefix="/universe", tags=["market-universe"])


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


@router.get("/sectors/quality/overview", response_model=UniverseResponse)
def universe_full_market_sector_coverage(
    as_of_date: str | None = Query(default=None, min_length=8, max_length=20),
) -> UniverseResponse:
    try:
        data = get_choice_full_market_sector_coverage(as_of_date=as_of_date)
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


@router.get("/scope", response_model=UniverseResponse)
def universe_scope(snapshot_id: str | None = None) -> UniverseResponse:
    return UniverseResponse(ok=True, data=resolve_universe_scope(snapshot_id), error=None)
