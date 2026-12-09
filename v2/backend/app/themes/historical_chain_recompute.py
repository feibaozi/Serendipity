from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from app.db.connection import get_conn, init_db
from app.domains.catalog import load_domain_config
from app.market_universe.scope import resolve_universe_scope
from app.scoring.protocol import rating_from_score
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION, CHAIN_OPPORTUNITY_WEIGHTS
from app.themes.service import _resolve_score_weights


HISTORICAL_CHAIN_OPPORTUNITY_RECOMPUTE_VERSION = "historical_chain_opportunity_recompute_v1"


def _date_text(value: Any) -> str:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, float(value))), 4)


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed


def _strict_scope(scope: dict[str, Any]) -> bool:
    snapshot = scope.get("snapshot") or {}
    return (
        str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
        and str(snapshot.get("quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
        and str(snapshot.get("state_quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    )


def _visible_event(event: dict[str, Any], target_date: str) -> bool:
    event_date = _date_text(event.get("event_date"))
    published_date = _date_text(event.get("published_at"))
    as_of_date = _date_text(event.get("as_of"))
    return bool(
        event_date
        and event_date <= target_date
        and (not published_date or published_date <= target_date)
        and (not as_of_date or as_of_date <= target_date)
    )


def _node_catalysts(node_id: str, catalysts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [
        item
        for item in catalysts
        if str(item.get("chain_node_id") or "") == node_id
        or str(item.get("theme_id") or "") == node_id
    ]
    return sorted(rows, key=lambda item: str(item.get("event_date") or ""), reverse=True)


def _load_inputs(*, domain_id: str, target_date: str, universe_snapshot_id: str) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM chain_opportunity_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=? AND score_version=?
            ORDER BY updated_at DESC, snapshot_id ASC
            """,
            (domain_id, target_date, universe_snapshot_id, CHAIN_OPPORTUNITY_SCORE_VERSION),
        ).fetchall()
    finally:
        conn.close()

    snapshots: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["score"] = _load_json(item.pop("score_json", "{}"), {})
        item["source_quality"] = _load_json(item.pop("source_quality_json", "{}"), {})
        item["evidence_refs"] = _load_json(item.pop("evidence_refs_json", "[]"), [])
        snapshots.append(item)

    return {"snapshots": snapshots}


def _original_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    score = snapshot.get("score") if isinstance(snapshot.get("score"), dict) else {}
    source_quality = snapshot.get("source_quality") if isinstance(snapshot.get("source_quality"), dict) else {}
    return {
        "snapshot_id": snapshot.get("snapshot_id"),
        "score_version": snapshot.get("score_version"),
        "total_score": snapshot.get("total_score"),
        "rating": snapshot.get("rating") or score.get("rating"),
        "quality_status": snapshot.get("quality_status") or score.get("quality_status") or source_quality.get("quality_status"),
    }


def _recompute_one(
    snapshot: dict[str, Any],
    target_date: str,
    weights: dict[str, float],
    weight_metadata: dict[str, Any],
) -> dict[str, Any]:
    node_id = str(snapshot.get("node_id") or "").strip()
    score = snapshot.get("score") if isinstance(snapshot.get("score"), dict) else {}
    factors = score.get("factors") if isinstance(score.get("factors"), list) else []
    factor_by_id = {
        str(item.get("factor_id")): item
        for item in factors
        if isinstance(item, dict) and item.get("factor_id")
    }
    missing_factor_ids = [factor_id for factor_id in weights if factor_id not in factor_by_id]
    original = _original_payload(snapshot)
    if missing_factor_ids:
        return {
            "node_id": node_id,
            "node_name": snapshot.get("node_name") or node_id,
            "layer": snapshot.get("layer"),
            "status": "blocked",
            "missing_inputs": ["score_factors:" + ",".join(missing_factor_ids)],
            "original": original,
        }

    recomputed_factors: list[dict[str, Any]] = []
    for factor_id, weight in weights.items():
        factor = dict(factor_by_id[factor_id])
        factor["weight"] = round(weight, 4)
        factor["contribution"] = round(float(factor.get("score") or 0) * factor["weight"], 4)
        recomputed_factors.append(factor)

    total_score = round(sum(float(factor.get("score") or 0) * float(factor.get("weight") or 0) for factor in recomputed_factors), 4)
    original_total = _number(snapshot.get("total_score"))
    score_delta = round(total_score - original_total, 4) if original_total is not None else None
    original_quality = str(original.get("quality_status") or "partial")
    recomputed_quality = "partial" if original_quality != "passed" or any(f.get("missing") for f in recomputed_factors) else "passed"
    source_quality = dict(snapshot.get("source_quality") or {}) if isinstance(snapshot.get("source_quality"), dict) else {}
    source_quality.update({
        "quality_status": recomputed_quality,
        "weight_source": weight_metadata.get("source"),
        "weight_section": weight_metadata.get("section"),
        "configured_weight_keys": weight_metadata.get("configured_keys") or [],
        "ignored_weight_keys": weight_metadata.get("ignored_keys") or [],
        "invalid_weight_keys": weight_metadata.get("invalid_keys") or [],
        "recomputed_factor_ids": list(weights),
    })
    source_quality["missing_factor_ids"] = [str(f["factor_id"]) for f in recomputed_factors if f.get("missing")]
    label_changed = str(original.get("rating") or "") != rating_from_score(total_score)
    changed = label_changed or score_delta not in (None, 0)
    return {
        "node_id": node_id,
        "node_name": snapshot.get("node_name") or node_id,
        "layer": snapshot.get("layer"),
        "status": "partial" if recomputed_quality != "passed" else "changed" if changed else "unchanged",
        "missing_inputs": list(source_quality["missing_factor_ids"]),
        "original": original,
        "recomputed": {
            "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
            "total_score": total_score,
            "rating": rating_from_score(total_score),
            "quality_status": recomputed_quality,
            "factors": recomputed_factors,
            "source_quality": source_quality,
        },
        "score_delta": score_delta,
        "rating_changed": label_changed,
        "source_summary": {
            "recomputed_factor_ids": list(weights),
            "original_snapshot_id": snapshot.get("snapshot_id"),
        },
        "evidence": [
            {"source": "chain_opportunity_snapshot_v2", "snapshot_id": snapshot.get("snapshot_id")},
        ],
    }


def recompute_historical_chain_opportunity(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str | None,
) -> dict[str, Any]:
    target_date = _date_text(trade_date)
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not target_date:
        raise ValueError("historical chain opportunity recompute requires an ISO trade_date")
    if not normalized_domain:
        raise ValueError("historical chain opportunity recompute requires domain_id")
    if not scope_id:
        raise ValueError("historical chain opportunity recompute requires universe_snapshot_id")

    scope = resolve_universe_scope(scope_id)
    try:
        scoring_overrides = load_domain_config(normalized_domain).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    weights, weight_metadata = _resolve_score_weights(
        CHAIN_OPPORTUNITY_WEIGHTS,
        scoring_overrides,
        "chain_opportunity_v2",
    )
    inputs = _load_inputs(domain_id=normalized_domain, target_date=target_date, universe_snapshot_id=scope_id)
    snapshots = inputs["snapshots"]
    gate = {
        "strict_ready": bool(_strict_scope(scope) and snapshots),
        "universe_scope": scope,
        "target_chain_snapshot_count": len(snapshots),
        "blocking_reasons": [],
    }
    if not _strict_scope(scope):
        gate["blocking_reasons"].append("universe_snapshot_not_strict")
    if not snapshots:
        gate["blocking_reasons"].append("chain_opportunity_target_coverage_missing")

    base = {
        "recompute_version": HISTORICAL_CHAIN_OPPORTUNITY_RECOMPUTE_VERSION,
        "mode": "read_only",
        "trade_date": target_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "writes_performed": False,
        "future_data_used": False,
        "gate": gate,
        "rules": {
            "source_policy": "use persisted target-date current-version quantitative factors only",
            "future_data_policy": "only the exact target-date and universe snapshot is selected",
            "recomputed_component": "chain_opportunity_snapshot_v2.quantitative_factors",
            "weight_section": weight_metadata.get("section"),
            "weight_source": weight_metadata.get("source"),
        },
    }
    if not gate["strict_ready"]:
        return {
            **base,
            "status": "blocked",
            "result_count": 0,
            "changed_count": 0,
            "unchanged_count": 0,
            "partial_count": 0,
            "blocked_count": 0,
            "results": [],
        }

    results = [
        _recompute_one(
            snapshot,
            target_date,
            weights,
            weight_metadata,
        )
        for snapshot in snapshots
    ]
    return {
        **base,
        "status": "partial" if any(item["status"] in {"partial", "blocked"} for item in results) else "succeeded",
        "result_count": len(results),
        "changed_count": sum(item["status"] == "changed" for item in results),
        "unchanged_count": sum(item["status"] == "unchanged" for item in results),
        "partial_count": sum(item["status"] == "partial" for item in results),
        "blocked_count": sum(item["status"] == "blocked" for item in results),
        "results": results,
    }


__all__ = [
    "HISTORICAL_CHAIN_OPPORTUNITY_RECOMPUTE_VERSION",
    "recompute_historical_chain_opportunity",
]
