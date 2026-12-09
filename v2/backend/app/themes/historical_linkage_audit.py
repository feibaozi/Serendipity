from __future__ import annotations

import json
from collections import Counter
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope


HISTORICAL_SCORING_LINKAGE_AUDIT_VERSION = "historical_scoring_linkage_audit_v1"
_PASSED_QUALITY = {"passed", "ready", "strict_ready", "verified"}


def _load_json(value: Any, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _strict_scope(scope: dict[str, Any]) -> bool:
    snapshot = scope.get("snapshot") or {}
    return (
        str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
        and str(snapshot.get("quality_status") or "").lower() in _PASSED_QUALITY
        and str(snapshot.get("state_quality_status") or "").lower() in _PASSED_QUALITY
    )


def _row_quality(row: dict[str, Any]) -> str:
    source_quality = _load_json(row.get("source_quality_json"), {})
    return str(
        row.get("quality_status")
        or (source_quality.get("quality_status") if isinstance(source_quality, dict) else "")
        or "unknown"
    ).lower()


def _evidence_count(row: dict[str, Any]) -> int:
    refs = _load_json(row.get("evidence_refs_json"), [])
    if isinstance(refs, list) and refs:
        return len(refs)
    source_quality = _load_json(row.get("source_quality_json"), {})
    if isinstance(source_quality, dict) and isinstance(source_quality.get("evidence_refs"), list):
        return len(source_quality["evidence_refs"])
    score = _load_json(row.get("score_json"), {})
    return len(score.get("evidence_refs") or []) if isinstance(score, dict) and isinstance(score.get("evidence_refs"), list) else 0


def _load_inputs(*, domain_id: str, trade_date: str, universe_snapshot_id: str) -> dict[str, list[dict[str, Any]]]:
    init_db()
    conn = get_conn()
    try:
        def query(table: str) -> list[dict[str, Any]]:
            rows = conn.execute(
                f"""
                SELECT * FROM {table}
                WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
                ORDER BY updated_at DESC
                """,
                (domain_id, trade_date, universe_snapshot_id),
            ).fetchall()
            return [dict(row) for row in rows]

        return {
            "theme_scores": query("theme_score_snapshot_v2"),
            "theme_stages": query("theme_stage_snapshot_v2"),
            "chain_opportunities": query("chain_opportunity_snapshot_v2"),
        }
    finally:
        conn.close()


def _layer_summary(rows: list[dict[str, Any]], identity_key: str) -> dict[str, Any]:
    quality_counts = Counter(_row_quality(row) for row in rows)
    versions = sorted({str(row.get("score_version") or "") for row in rows if row.get("score_version")})
    stage_versions = sorted({str(row.get("stage_version") or "") for row in rows if row.get("stage_version")})
    evidence_rows = sum(_evidence_count(row) > 0 for row in rows)
    return {
        "row_count": len(rows),
        "entity_count": len({str(row.get(identity_key) or "") for row in rows if row.get(identity_key)}),
        "score_versions": versions,
        "stage_versions": stage_versions,
        "quality_status_counts": dict(sorted(quality_counts.items())),
        "evidence_row_count": evidence_rows,
        "evidence_coverage_pct": round(evidence_rows / len(rows) * 100, 2) if rows else 0.0,
    }


def audit_historical_scoring_linkage(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str | None,
) -> dict[str, Any]:
    normalized_date = str(trade_date or "").strip()[:10]
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not normalized_date:
        raise ValueError("historical scoring linkage audit requires trade_date")
    if not normalized_domain:
        raise ValueError("historical scoring linkage audit requires domain_id")
    if not scope_id:
        raise ValueError("historical scoring linkage audit requires universe_snapshot_id")

    scope = resolve_universe_scope(scope_id)
    inputs = _load_inputs(
        domain_id=normalized_domain,
        trade_date=normalized_date,
        universe_snapshot_id=scope_id,
    )
    theme_scores = inputs["theme_scores"]
    theme_stages = inputs["theme_stages"]
    chain_opportunities = inputs["chain_opportunities"]
    blocking_reasons: list[str] = []
    if not _strict_scope(scope):
        blocking_reasons.append("universe_snapshot_not_strict")
    if not theme_scores:
        blocking_reasons.append("theme_score_target_coverage_missing")
    if not theme_stages:
        blocking_reasons.append("theme_stage_target_coverage_missing")
    if not chain_opportunities:
        blocking_reasons.append("chain_opportunity_target_coverage_missing")

    score_refs = {
        (str(row.get("theme_id") or ""), str(row.get("score_version") or ""))
        for row in theme_scores
    }
    stage_reference_mismatches = [
        row
        for row in theme_stages
        if (str(row.get("theme_id") or ""), str(row.get("score_version") or "")) not in score_refs
    ]
    stage_versions = {str(row.get("stage_version") or "") for row in theme_stages if row.get("stage_version")}
    chain_versions = {str(row.get("score_version") or "") for row in chain_opportunities if row.get("score_version")}
    score_versions = {str(row.get("score_version") or "") for row in theme_scores if row.get("score_version")}
    stage_quality_counts = Counter(_row_quality(row) for row in theme_stages)
    chain_quality_counts = Counter(_row_quality(row) for row in chain_opportunities)
    evidence_incomplete_layers = [
        layer_name
        for layer_name, rows in (
            ("theme_score", theme_scores),
            ("theme_stage", theme_stages),
            ("chain_opportunity", chain_opportunities),
        )
        if rows and any(_evidence_count(row) == 0 for row in rows)
    ]
    non_passed_layers = [
        layer_name
        for layer_name, counts in (
            ("theme_stage", stage_quality_counts),
            ("chain_opportunity", chain_quality_counts),
        )
        if any(status not in _PASSED_QUALITY for status in counts)
    ]

    issues = list(blocking_reasons)
    if stage_reference_mismatches:
        issues.append("theme_stage_score_reference_mismatch")
    if len(score_versions) > 1:
        issues.append("theme_score_version_mixed")
    if len(stage_versions) > 1:
        issues.append("theme_stage_version_mixed")
    if len(chain_versions) > 1:
        issues.append("chain_opportunity_version_mixed")
    if evidence_incomplete_layers:
        issues.append("evidence_coverage_incomplete")
    if non_passed_layers:
        issues.append("layer_quality_partial")

    check_values = {
        "trade_date_aligned": True,
        "universe_scope_aligned": True,
        "theme_score_stage_reference_aligned": not stage_reference_mismatches,
        "score_versions_consistent": len(score_versions) <= 1,
        "stage_versions_consistent": len(stage_versions) <= 1,
        "chain_versions_consistent": len(chain_versions) <= 1,
        "evidence_coverage_complete": not evidence_incomplete_layers,
    }
    passed_checks = sum(bool(value) for value in check_values.values())
    gate_ready = not blocking_reasons and bool(theme_scores and theme_stages and chain_opportunities)
    status = "blocked" if not gate_ready else "succeeded" if not issues else "partial"
    return {
        "audit_version": HISTORICAL_SCORING_LINKAGE_AUDIT_VERSION,
        "mode": "read_only",
        "trade_date": normalized_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "status": status,
        "gate": {
            "strict_ready": gate_ready,
            "blocking_reasons": blocking_reasons,
            "universe_scope": scope,
            "theme_score_count": len(theme_scores),
            "theme_stage_count": len(theme_stages),
            "chain_opportunity_count": len(chain_opportunities),
        },
        "layers": {
            "theme_score": _layer_summary(theme_scores, "theme_id"),
            "theme_stage": _layer_summary(theme_stages, "theme_id"),
            "chain_opportunity": _layer_summary(chain_opportunities, "node_id"),
        },
        "alignment": {
            "check_count": len(check_values),
            "passed_check_count": passed_checks,
            "checks": check_values,
            "stage_reference_mismatch_count": len(stage_reference_mismatches),
            "evidence_incomplete_layers": evidence_incomplete_layers,
            "non_passed_layers": non_passed_layers,
            "issues": issues,
            "theme_node_relation_status": "not_available_in_snapshot",
        },
        "rules": {
            "source_policy": "persisted target-date snapshots only",
            "scope_policy": "explicit universe_snapshot_id is required and must be strict",
            "date_policy": "all queried layers must use the exact target trade_date",
            "theme_stage_reference": "theme_stage.score_version must match a target-date theme_score row for the same theme",
            "theme_node_relation": "current snapshots do not provide a direct theme_id-to-node_id relation; no inferred mapping is produced",
        },
        "writes_performed": False,
        "future_data_used": False,
    }


__all__ = [
    "HISTORICAL_SCORING_LINKAGE_AUDIT_VERSION",
    "audit_historical_scoring_linkage",
]
