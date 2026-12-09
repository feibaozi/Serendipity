"""Persist date-bounded historical scoring layers after strict recomputation."""

from __future__ import annotations

from typing import Any

from app.signals.historical_linkage_recompute import recompute_historical_scoring_linkage
from app.signals.trade_execution import persist_trade_signal_snapshot
from app.themes.opportunities import persist_chain_opportunity_snapshot
from app.themes.snapshots import persist_theme_score_snapshot
from app.themes.stages import persist_theme_stage_snapshot


HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION = "historical_analysis_materialization_v1"


def _as_of(trade_date: str) -> str:
    from app.scoring.context import analysis_cutoff_for_date
    return analysis_cutoff_for_date(str(trade_date)[:10])


def _materialized_source_quality(
    value: Any,
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
) -> dict[str, Any]:
    quality = dict(value) if isinstance(value, dict) else {}
    quality["historical_materialization"] = {
        "version": HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
        "mode": "historical_analysis",
        "trade_date": str(trade_date)[:10],
        "domain_id": domain_id,
        "universe_snapshot_id": universe_snapshot_id,
    }
    return quality


def materialize_historical_analysis_day(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
) -> dict[str, Any]:
    """Write one validated historical scoring day using deterministic writers."""

    recompute = recompute_historical_scoring_linkage(
        trade_date=trade_date,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
        lookback_sessions=lookback_sessions,
    )
    gate = recompute.get("gate") or {}
    base: dict[str, Any] = {
        "materialization_version": HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION,
        "mode": "materialize",
        "trade_date": str(trade_date)[:10],
        "domain_id": domain_id,
        "universe_snapshot_id": universe_snapshot_id,
        "future_data_used": False,
        "idempotent": True,
        "writes_performed": False,
        "recompute_status": recompute.get("status"),
        "gate": gate,
        "layer_counts": {
            "theme_score": 0,
            "theme_stage": 0,
            "chain_opportunity": 0,
            "trade_signal": 0,
        },
        "skipped_signals": [],
        "excluded_signals": [],
        "errors": [],
    }
    if not gate.get("strict_ready"):
        return {**base, "status": "blocked", "blocking_reasons": list(gate.get("blocking_reasons") or [])}

    as_of = _as_of(trade_date)
    for theme in recompute.get("themes") or []:
        theme_id = str(theme.get("theme_id") or "").strip()
        theme_name = str(theme.get("theme_name") or theme_id)
        if not theme_id:
            base["errors"].append({"layer": "theme", "reason": "theme_id_missing"})
            continue
        try:
            theme_score_item = theme.get("theme_score") or {}
            theme_score = dict(theme_score_item.get("recomputed") or {})
            if theme_score.get("total_score") is None:
                raise ValueError("theme_score_total_missing")
            theme_score.setdefault("as_of", as_of)
            theme_score["source_quality"] = _materialized_source_quality(
                theme_score.get("source_quality"),
                trade_date=trade_date,
                domain_id=domain_id,
                universe_snapshot_id=universe_snapshot_id,
            )
            persist_theme_score_snapshot(
                domain_id,
                {"theme_id": theme_id, "theme_name": theme_name},
                theme_score,
                universe_snapshot_id=universe_snapshot_id,
            )
            base["layer_counts"]["theme_score"] += 1

            stage = dict(theme.get("theme_stage") or {})
            if stage.get("stage_score") is None:
                raise ValueError("theme_stage_score_missing")
            stage["snapshot_date"] = str(trade_date)[:10]
            stage.setdefault("as_of", as_of)
            stage["source_quality"] = _materialized_source_quality(
                stage.get("source_quality"),
                trade_date=trade_date,
                domain_id=domain_id,
                universe_snapshot_id=universe_snapshot_id,
            )
            persist_theme_stage_snapshot(
                domain_id,
                theme_id,
                theme_name,
                stage,
                score_version=str(theme_score.get("score_version") or "unknown_score"),
                universe_snapshot_id=universe_snapshot_id,
            )
            base["layer_counts"]["theme_stage"] += 1

            chain = dict(theme.get("chain_opportunity") or {})
            if chain.get("total_score") is None:
                raise ValueError("chain_opportunity_score_missing")
            chain["node_id"] = str(chain.get("node_id") or theme_id)
            chain["node_name"] = str(chain.get("node_name") or theme_name)
            chain["as_of"] = chain.get("as_of") or as_of
            chain["source_quality"] = _materialized_source_quality(
                chain.get("source_quality"),
                trade_date=trade_date,
                domain_id=domain_id,
                universe_snapshot_id=universe_snapshot_id,
            )
            persist_chain_opportunity_snapshot(
                domain_id,
                chain,
                universe_snapshot_id=universe_snapshot_id,
            )
            base["layer_counts"]["chain_opportunity"] += 1

            for signal in theme.get("signals") or []:
                stock_code = str(signal.get("stock_code") or "").strip()
                if signal.get("status") == "excluded":
                    base["excluded_signals"].append({
                        "theme_id": theme_id,
                        "stock_code": stock_code or None,
                        "reason": signal.get("exclusion_reason") or "individual_financial_boundary",
                        "boundary_cells": signal.get("boundary_cells") or [],
                    })
                    continue
                if not stock_code or signal.get("total_score") is None or signal.get("status") == "blocked":
                    base["skipped_signals"].append({
                        "theme_id": theme_id,
                        "stock_code": stock_code or None,
                        "reason": list(signal.get("missing_components") or []) or ["trade_signal_score_missing"],
                    })
                    continue
                score = dict(signal)
                score["as_of"] = score.get("as_of") or as_of
                score["context"] = {
                    **(score.get("context") or {}),
                    "domain_id": domain_id,
                    "theme_id": theme_id,
                    "chain_node_id": signal.get("chain_node_id") or theme_id,
                    "historical_analysis_materialized": True,
                }
                score["source_quality"] = _materialized_source_quality(
                    score.get("source_quality"),
                    trade_date=trade_date,
                    domain_id=domain_id,
                    universe_snapshot_id=universe_snapshot_id,
                )
                persist_trade_signal_snapshot(
                    stock_code,
                    score,
                    stock_name=signal.get("stock_name"),
                    domain_id=domain_id,
                    theme_id=theme_id,
                    chain_node_id=signal.get("chain_node_id") or theme_id,
                    universe_snapshot_id=universe_snapshot_id,
                )
                base["layer_counts"]["trade_signal"] += 1
        except Exception as exc:
            base["errors"].append({
                "theme_id": theme_id,
                "reason": f"{exc.__class__.__name__}: {exc}"[:300],
            })

    counts = base["layer_counts"]
    base["writes_performed"] = any(int(value or 0) > 0 for value in counts.values())
    base["blocking_reasons"] = []
    if base["errors"]:
        base["status"] = "partial" if base["writes_performed"] else "failed"
    elif base["skipped_signals"]:
        base["status"] = "partial"
    else:
        base["status"] = "succeeded"
    return base


__all__ = [
    "HISTORICAL_ANALYSIS_MATERIALIZATION_VERSION",
    "materialize_historical_analysis_day",
]
