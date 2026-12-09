from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.evidence.repository import latest_market_snapshot_evidence, persist_market_snapshot_evidence
from app.market_data.snapshot import build_market_snapshot
from app.market_universe.sector_source_contract import default_business_sector_source


class MarketSnapshotResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/market", tags=["market"])


@router.get("/snapshot", response_model=MarketSnapshotResponse)
def market_snapshot(
    symbols: list[str] = Query(default=["000001", "600519", "300750"]),
    sector_limit: int = Query(default=20, ge=1, le=200),
    quote_limit: int = Query(default=50, ge=1, le=200),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketSnapshotResponse:
    kwargs = {"symbols": symbols, "sector_limit": sector_limit, "quote_limit": quote_limit}
    kwargs["sector_source_id"] = sector_source_id or default_business_sector_source()
    result = build_market_snapshot(**kwargs)
    return MarketSnapshotResponse(**result)



@router.post("/snapshot/evidence", response_model=MarketSnapshotResponse)
def persist_market_snapshot_evidence_endpoint(
    symbols: list[str] = Query(default=["000001", "600519", "300750"]),
    sector_limit: int = Query(default=20, ge=1, le=200),
    quote_limit: int = Query(default=50, ge=1, le=200),
    sector_source_id: str | None = Query(default=None, pattern="^(eastmoney|choice/sector)$"),
) -> MarketSnapshotResponse:
    kwargs = {"symbols": symbols, "sector_limit": sector_limit, "quote_limit": quote_limit}
    kwargs["sector_source_id"] = sector_source_id or default_business_sector_source()
    result = build_market_snapshot(**kwargs)
    if not result.get("ok"):
        return MarketSnapshotResponse(**result)
    snapshot = result.get("data") or {}
    evidence = persist_market_snapshot_evidence(snapshot)
    return MarketSnapshotResponse(ok=True, data={"snapshot": snapshot, "evidence": evidence}, error=None)


@router.get("/snapshot/evidence", response_model=MarketSnapshotResponse)
def latest_market_snapshot_evidence_endpoint() -> MarketSnapshotResponse:
    evidence = latest_market_snapshot_evidence()
    return MarketSnapshotResponse(ok=True, data=evidence, error=None)
