"""Explicit persistence of strictly recomputed historical action signals."""

from __future__ import annotations

from typing import Any

from app.signals.historical_linkage_recompute import recompute_historical_scoring_linkage
from app.signals.trade_execution import persist_trade_signal_snapshot


HISTORICAL_SIGNAL_MATERIALIZATION_VERSION = "historical_signal_materialization_v1"


def materialize_historical_scoring_linkage(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
) -> dict[str, Any]:
    """Persist one day's recomputed signals after the strict input gate passes.

    The recompute remains the source of truth. Blocked gates cause an immediate
    read-only response; valid signals use the existing idempotent snapshot
    writer and blocked per-stock results are reported rather than persisted.
    """
    recompute = recompute_historical_scoring_linkage(
        trade_date=trade_date,
        domain_id=domain_id,
        universe_snapshot_id=universe_snapshot_id,
    )
    base = {
        **recompute,
        "materialization_version": HISTORICAL_SIGNAL_MATERIALIZATION_VERSION,
        "mode": "materialize",
        "writes_performed": False,
        "materialized_count": 0,
        "skipped_count": 0,
        "results": [],
        "skipped": [],
        "idempotent": True,
    }
    blocking_reasons = list(recompute.get("gate", {}).get("blocking_reasons") or [])
    if blocking_reasons or not recompute.get("gate", {}).get("strict_ready"):
        return {
            **base,
            "status": "blocked",
            "blocking_reasons": blocking_reasons or ["historical_input_not_strict_ready"],
        }

    results: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for theme in recompute.get("themes") or []:
        theme_id = str(theme.get("theme_id") or "").strip()
        for signal in theme.get("signals") or []:
            stock_code = str(signal.get("stock_code") or "").strip()
            total_score = signal.get("total_score")
            if not stock_code or total_score is None or str(signal.get("status") or "") == "blocked":
                skipped.append({
                    "theme_id": theme_id,
                    "stock_code": stock_code or None,
                    "reason": list(signal.get("missing_components") or []) or ["trade_signal_score_missing"],
                })
                continue

            score = dict(signal)
            score["context"] = {
                "domain_id": domain_id,
                "theme_id": theme_id,
                "chain_node_id": signal.get("chain_node_id") or theme_id,
                "historical_linkage_materialized": True,
            }
            score["as_of"] = score.get("as_of") or f"{str(trade_date)[:10]}T16:00:00+08:00"
            saved = persist_trade_signal_snapshot(
                stock_code,
                score,
                stock_name=signal.get("stock_name"),
                domain_id=domain_id,
                theme_id=theme_id,
                chain_node_id=signal.get("chain_node_id") or theme_id,
                universe_snapshot_id=universe_snapshot_id,
            )
            results.append({
                "stock_code": stock_code,
                "stock_name": signal.get("stock_name"),
                "theme_id": theme_id,
                "snapshot_id": saved.get("snapshot_id"),
                "snapshot_date": saved.get("snapshot_date"),
                "action_label": saved.get("action_label"),
                "total_score": saved.get("total_score"),
                "quality_status": signal.get("quality_status"),
            })

    materialized_count = len(results)
    skipped_count = len(skipped)
    status = "succeeded" if materialized_count > 0 and skipped_count == 0 else "partial" if materialized_count > 0 else "blocked"
    return {
        **base,
        "status": status,
        "blocking_reasons": ["historical_signal_missing"] if materialized_count == 0 else [],
        "writes_performed": materialized_count > 0,
        "materialized_count": materialized_count,
        "skipped_count": skipped_count,
        "results": results,
        "skipped": skipped,
    }


__all__ = [
    "HISTORICAL_SIGNAL_MATERIALIZATION_VERSION",
    "materialize_historical_scoring_linkage",
]
