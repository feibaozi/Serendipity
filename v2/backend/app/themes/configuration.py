"""Configuration identity shared by domain-derived quantitative snapshots."""

from typing import Any

from app.db.connection import get_conn
from app.market_universe.scope import resolve_universe_scope

QDC_NATIVE_UNIVERSE_SNAPSHOT_ID = "qdc_native_all_a"
QDC_NATIVE_SCOPE_STATUS = "qdc_native"


def _legacy_universe_table_is_empty() -> bool:
    conn = get_conn()
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_universe_snapshot_v2'"
        ).fetchone()
        if exists is None:
            return True
        row = conn.execute("SELECT 1 FROM market_universe_snapshot_v2 LIMIT 1").fetchone()
        return row is None
    finally:
        conn.close()


def resolve_domain_universe_scope(universe_snapshot_id: str | None = None) -> dict[str, Any]:
    """Plan A domain/theme scope resolver: default to ``qdc_native_all_a`` without legacy universe."""
    requested = str(universe_snapshot_id or "").strip()
    if not requested or requested == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID:
        return {
            "status": QDC_NATIVE_SCOPE_STATUS,
            "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
            "snapshot": None,
            "is_strict": True,
            "resolution_mode": "qdc_native",
        }
    legacy = resolve_universe_scope(requested)
    if legacy.get("status") == "scope_not_found" and _legacy_universe_table_is_empty():
        return {
            "status": QDC_NATIVE_SCOPE_STATUS,
            "universe_snapshot_id": QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
            "snapshot": None,
            "is_strict": True,
            "resolution_mode": "qdc_native_fallback_empty_legacy",
        }
    return legacy


def score_configuration_hash(domain_id: str, node_id: str) -> str:
    from app.object_graph.service import domain_context

    nodes, fingerprint = domain_context(domain_id)
    if not any(node["node_id"] == node_id for node in nodes):
        raise ValueError("research_node_not_found")
    return fingerprint


def stamp_score_configuration(score: dict[str, Any], config_hash: str) -> dict[str, Any]:
    if not config_hash:
        raise ValueError("score_configuration_missing")
    quality = score.setdefault("source_quality", {})
    if quality.get("config_hash") not in (None, config_hash):
        raise ValueError("configuration_changed")
    quality["config_hash"] = config_hash
    return score


def validate_score_configuration(
    domain_id: str, node_id: str, score: dict[str, Any], *, version: str,
) -> None:
    if score.get("score_version") != version:
        raise ValueError("score_version_mismatch")
    fingerprint = (score.get("source_quality") or {}).get("config_hash")
    if not fingerprint:
        raise ValueError("score_configuration_missing")
    current_hash = score_configuration_hash(domain_id, node_id)
    if fingerprint != current_hash:
        raise ValueError("configuration_changed")
