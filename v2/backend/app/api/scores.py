from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.evidence.repository import get_stock_score_evidence, persist_stock_score_evidence
from app.data_history.market_breadth import list_market_breadth_records
from app.data_history.market_environment import (
    get_latest_market_environment_snapshot,
    get_market_environment_quality,
    list_market_environment_snapshots,
    persist_market_environment_score,
)
from app.scoring.context import StockEvaluationContext
from app.scoring.snapshots import persist_stock_score_snapshot
from app.stock_research.evaluation import evaluate_stock
from app.scoring.market_environment import compute_market_environment_score
from datetime import datetime, timezone


class ScoreResponse(BaseModel):
    ok: bool
    data: dict | None = None
    error: str | None = None


router = APIRouter(prefix="/scores", tags=["scores"])


@router.get("/market-environment", response_model=ScoreResponse)
def market_environment(limit: int = Query(default=90, ge=1, le=3650)) -> ScoreResponse:
    snapshots = list_market_environment_snapshots(limit=limit)
    latest = snapshots[0] if snapshots else get_latest_market_environment_snapshot()
    quality = get_market_environment_quality()

    # Fallback / freshness check against read-only qdc_market.sqlite (0 LLM, 0 writes)
    try:
        from app.platform_data.queries.watermarks import get_qdc_watermarks_overview
        from app.scoring.market_environment import compute_market_environment_from_qdc

        wm = get_qdc_watermarks_overview()
        qdc_day = str(wm.get("latest_trade_day") or "").strip()[:10]
        if qdc_day and (latest is None or str(latest.get("trade_date") or "") < qdc_day):
            qdc_score = compute_market_environment_from_qdc(qdc_day)
            if qdc_score:
                live_latest = {
                    "snapshot_id": f"me-{qdc_day}-{qdc_score.get('score_version')}",
                    "trade_date": qdc_score.get("trade_date") or qdc_day,
                    "as_of": qdc_score.get("as_of"),
                    "score_version": qdc_score.get("score_version"),
                    "total_score": qdc_score.get("total_score"),
                    "regime_label": qdc_score.get("regime_label"),
                    "quality_status": qdc_score.get("quality_status"),
                    "confidence": qdc_score.get("confidence"),
                    "features": qdc_score.get("features") or {},
                    "weights": qdc_score.get("weights") or {},
                    "factor_breakdown": qdc_score.get("factors") or [],
                    "source_quality": qdc_score.get("source_quality") or {},
                    "evidence_refs": [],
                    "ephemeral_qdc_derived": True,
                }
                latest = live_latest
                snapshots = [live_latest, *[s for s in snapshots if s.get("trade_date") != qdc_day]][:limit]
                if not quality.get("row_count"):
                    quality = {
                        **quality,
                        "status": qdc_score.get("quality_status") or "passed",
                        "latest_trade_date": qdc_day,
                        "source_id": "qdc/qdc_market.sqlite",
                    }
    except Exception:
        pass

    return ScoreResponse(
        ok=True,
        data={
            "latest": latest,
            "history": snapshots,
            "quality": quality,
        },
        error=None,
    )


@router.post("/market-environment", response_model=ScoreResponse)
def create_market_environment_snapshot() -> ScoreResponse:
    rows = list_market_breadth_records(limit=200)
    if not rows:
        return ScoreResponse(ok=False, data=None, error="market breadth history is empty")
    try:
        score = compute_market_environment_score(rows)
        saved = persist_market_environment_score(score)
    except (TypeError, ValueError) as exc:
        return ScoreResponse(ok=False, data=None, error=str(exc))
    return ScoreResponse(
        ok=True,
        data={"snapshot": saved, "score": score, "quality": get_market_environment_quality()},
        error=None,
    )


class StockEvidenceRequest(BaseModel):
    context: StockEvaluationContext


def _evaluate(symbol: str, as_of: str | None, universe_snapshot_id: str | None,
              domain_id: str | None = None, chain_node_id: str | None = None,
              lookback_days: int = 180) -> dict:
    return evaluate_stock(symbol, as_of=as_of or datetime.now(timezone.utc).isoformat(),
                          universe_snapshot_id=universe_snapshot_id, domain_id=domain_id,
                          chain_node_id=chain_node_id, lookback_days=lookback_days)


@router.get("/stocks/{symbol}/context-score", response_model=ScoreResponse)
def stock_context_score(symbol: str, as_of: str | None = None, universe_snapshot_id: str | None = None,
                        domain_id: str | None = None, chain_node_id: str | None = None) -> ScoreResponse:
    try:
        result = _evaluate(symbol, as_of, universe_snapshot_id, domain_id, chain_node_id)
        if not result.get("ok"):
            return ScoreResponse(**result)
        data = result["data"]
        return ScoreResponse(ok=True, data={**data, "score": data["research_fit"]})
    except (ValueError, FileNotFoundError) as exc:
        return ScoreResponse(ok=False, error=str(exc))


@router.get("/stocks/{symbol}/fact-score", response_model=ScoreResponse)
def stock_fact_score(symbol: str, as_of: str | None = None,
                     universe_snapshot_id: str | None = None) -> ScoreResponse:
    try:
        result = _evaluate(symbol, as_of, universe_snapshot_id)
        if not result.get("ok"):
            return ScoreResponse(**result)
        data = result["data"]
        return ScoreResponse(ok=True, data={**data, "score": data["fact_score"]})
    except (ValueError, FileNotFoundError) as exc:
        return ScoreResponse(ok=False, error=str(exc))


@router.post("/stocks/{symbol}/evidence", response_model=ScoreResponse)
def persist_stock_score_evidence_endpoint(symbol: str, request: StockEvidenceRequest) -> ScoreResponse:
    context = request.context
    try:
        if symbol.upper().split(".")[0] != context.stock_code:
            raise ValueError("stock_code does not match evaluation context")
        result = _evaluate(symbol, context.analysis_cutoff, context.universe_snapshot_id,
                           context.domain_id or None, context.chain_node_id or None)
        if not result.get("ok"):
            return ScoreResponse(**result)
        data = result["data"]
        score = data["fact_score"] if context.score_kind == "fact" else data["research_fit"]
        if not score or score.get("evaluation_context") != context.to_dict():
            raise ValueError("evaluation context changed; reload before saving evidence")
        if score.get("total_score") is None:
            raise ValueError("individual boundary or unavailable score cannot be persisted")
        evidence = persist_stock_score_evidence(symbol, data["profile"], score, context=context)
        snapshot = persist_stock_score_snapshot(symbol, score, context=context,
            stock_name=(data["profile"].get("identity") or {}).get("stock_name"),
            evidence_record_key=evidence["score_record_key"])
        return ScoreResponse(ok=True, data={"profile": data["profile"], "score": score,
            "context": context.to_dict(), "evidence": evidence, "snapshot": snapshot,
            "evidence_detail": get_stock_score_evidence(context)})
    except (ValueError, FileNotFoundError) as exc:
        return ScoreResponse(ok=False, error=str(exc))


@router.get("/stocks/{symbol}/evidence", response_model=ScoreResponse)
def stock_score_evidence_endpoint(symbol: str, score_kind: str, score_version: str,
        analysis_cutoff: str, trade_date: str, universe_snapshot_id: str,
        domain_id: str = "", chain_node_id: str = "", config_hash: str = "") -> ScoreResponse:
    try:
        context = StockEvaluationContext(symbol, score_kind, score_version, analysis_cutoff,
            trade_date, universe_snapshot_id, domain_id, chain_node_id, config_hash)
        return ScoreResponse(ok=True, data=get_stock_score_evidence(context))
    except ValueError as exc:
        return ScoreResponse(ok=False, error=str(exc))
