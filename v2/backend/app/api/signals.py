from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from datetime import datetime, timezone
from app.stock_research.evaluation import evaluate_stock
from app.stock_research.profile import normalize_stock_code
from app.signals.trade_execution import (
    get_trade_signal_snapshot_quality,
    list_trade_signal_snapshots,
    persist_trade_signal_snapshot,
)
from app.signals.action_review import (
    list_trade_signal_review_cohorts,
    review_trade_signal_history,
    summarize_trade_signal_reviews,
)
from app.backtests.benchmark import DEFAULT_BENCHMARK_CODE


class SignalResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/signals", tags=["signals"])


@router.get("/review-summary", response_model=SignalResponse)
def trade_signal_review_summary(
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    action_label: str | None = Query(default=None, min_length=1, max_length=40),
    snapshot_date: str | None = Query(default=None, min_length=8, max_length=10),
    horizon_days: int | None = Query(default=None, ge=1, le=3650),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> SignalResponse:
    try:
        data = summarize_trade_signal_reviews(
            domain_id=domain_id,
            theme_id=theme_id,
            action_label=action_label,
            snapshot_date=snapshot_date,
            horizon_days=horizon_days,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SignalResponse(ok=False, data=None, error=str(exc))
    return SignalResponse(ok=True, data=data, error=None)


@router.get("/review-cohorts", response_model=SignalResponse)
def trade_signal_review_cohorts(
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    action_label: str | None = Query(default=None, min_length=1, max_length=40),
    snapshot_date: str | None = Query(default=None, min_length=8, max_length=10),
    horizon_days: int | None = Query(default=None, ge=1, le=3650),
    limit: int = Query(default=5000, ge=1, le=20000),
) -> SignalResponse:
    try:
        data = list_trade_signal_review_cohorts(
            domain_id=domain_id,
            theme_id=theme_id,
            action_label=action_label,
            snapshot_date=snapshot_date,
            horizon_days=horizon_days,
            limit=limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SignalResponse(ok=False, data=None, error=str(exc))
    return SignalResponse(ok=True, data=data, error=None)


def _build_trade_signal(symbol: str, *, domain_id: str | None, theme_id: str | None,
                        chain_node_id: str | None, lookback_days: int,
                        universe_snapshot_id: str | None, as_of: str | None = None) -> dict:
    if theme_id and chain_node_id and theme_id != chain_node_id:
        raise ValueError("theme_id must match the selected chain node")
    return evaluate_stock(symbol, as_of=as_of or datetime.now(timezone.utc).isoformat(),
        domain_id=domain_id, chain_node_id=chain_node_id or theme_id,
        lookback_days=lookback_days, universe_snapshot_id=universe_snapshot_id)


@router.get("/stocks/{symbol}/trade-score", response_model=SignalResponse)
def stock_trade_score(
    symbol: str,
    as_of: str | None = None,
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    chain_node_id: str | None = Query(default=None, min_length=1, max_length=100),
    lookback_days: int = Query(default=180, ge=30, le=1000),
    universe_snapshot_id: str | None = Query(default=None),
) -> SignalResponse:
    try:
        result = _build_trade_signal(
            symbol,
            as_of=as_of,
            domain_id=domain_id,
            theme_id=theme_id,
            chain_node_id=chain_node_id,
            lookback_days=lookback_days,
            universe_snapshot_id=universe_snapshot_id,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SignalResponse(ok=False, data=None, error=str(exc))
    return SignalResponse(**result)


@router.post("/stocks/{symbol}/trade-score/snapshot", response_model=SignalResponse)
def persist_stock_trade_score(
    symbol: str,
    as_of: str | None = None,
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    chain_node_id: str | None = Query(default=None, min_length=1, max_length=100),
    lookback_days: int = Query(default=180, ge=30, le=1000),
    universe_snapshot_id: str | None = Query(default=None),
) -> SignalResponse:
    try:
        result = _build_trade_signal(
            symbol,
            as_of=as_of,
            domain_id=domain_id,
            theme_id=theme_id,
            chain_node_id=chain_node_id,
            lookback_days=lookback_days,
            universe_snapshot_id=universe_snapshot_id,
        )
        if not result["ok"]:
            return SignalResponse(**result)
        data = result["data"] or {}
        if not data.get("signal") or (data.get("signal") or {}).get("input_status") == "individual_boundary":
            data["snapshot"] = None
            data["quality"] = get_trade_signal_snapshot_quality()
            return SignalResponse(ok=True, data=data, error=None)
        profile = data.get("profile") or {}
        identity = profile.get("identity") or {}
        saved = persist_trade_signal_snapshot(
            normalize_stock_code(symbol),
            data["signal"],
            stock_name=identity.get("stock_name"),
            domain_id=domain_id,
            theme_id=theme_id,
            chain_node_id=chain_node_id or (data.get("context") or {}).get("chain_node_id"),
            universe_snapshot_id=data["context"]["universe_snapshot_id"],
        )
        data["snapshot"] = saved
        data["quality"] = get_trade_signal_snapshot_quality()
        return SignalResponse(ok=True, data=data, error=None)
    except (FileNotFoundError, ValueError) as exc:
        return SignalResponse(ok=False, data=None, error=str(exc))


@router.get("/stocks/{symbol}/trade-score/history", response_model=SignalResponse)
def stock_trade_score_history(
    symbol: str,
    limit: int = Query(default=90, ge=1, le=3650),
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    universe_snapshot_id: str | None = Query(default=None),
) -> SignalResponse:
    return SignalResponse(
        ok=True,
        data=list_trade_signal_snapshots(
            normalize_stock_code(symbol),
            limit=limit,
            domain_id=domain_id,
            theme_id=theme_id,
            universe_snapshot_id=universe_snapshot_id,
        ),
        error=None,
    )


@router.get("/stocks/{symbol}/trade-score/review", response_model=SignalResponse)
def stock_trade_score_review(
    symbol: str,
    as_of: str | None = None,
    limit: int = Query(default=90, ge=1, le=3650),
    domain_id: str | None = Query(default=None, min_length=1, max_length=100),
    theme_id: str | None = Query(default=None, min_length=1, max_length=100),
    universe_snapshot_id: str | None = Query(default=None),
    benchmark_code: str = Query(default=DEFAULT_BENCHMARK_CODE, min_length=1, max_length=40),
) -> SignalResponse:
    try:
        data = review_trade_signal_history(
            normalize_stock_code(symbol),
            limit=limit,
            as_of=as_of,
            domain_id=domain_id,
            theme_id=theme_id,
            universe_snapshot_id=universe_snapshot_id,
            benchmark_code=benchmark_code,
        )
    except (FileNotFoundError, ValueError) as exc:
        return SignalResponse(ok=False, data=None, error=str(exc))
    return SignalResponse(ok=True, data=data, error=None)


