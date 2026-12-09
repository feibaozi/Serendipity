"""Configuration identity shared by domain-derived quantitative snapshots."""

from typing import Any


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
