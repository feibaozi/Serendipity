from __future__ import annotations

import json
from collections import Counter
from datetime import date
from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.formal_text_input import (
    TEXT_FORMAL_INPUT_VERSION,
    build_text_formal_input,
)
from app.evidence.text_scores import normalize_evidence_target_id


TEXT_IMPACT_SUMMARY_VERSION = "text_impact_summary_v1"


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return default
    return parsed


def _as_of_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be YYYY-MM-DD") from exc
    if parsed > date.today():
        raise ValueError(
            f"as_of cannot be in the future; latest_allowed_date={date.today().isoformat()}"
        )
    return parsed


def _snapshot_map(snapshot_ids: list[str]) -> dict[str, dict[str, Any]]:
    normalized = sorted({str(value).strip() for value in snapshot_ids if str(value).strip()})
    if not normalized:
        return {}
    placeholders = ",".join("?" for _ in normalized)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM text_interpretation_snapshot_v2 WHERE snapshot_id IN ({placeholders})",
            normalized,
        ).fetchall()
    finally:
        conn.close()
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        item["feature_json"] = _load_json(item.get("feature_json"), {})
        item["source_evidence_ids"] = _load_json(item.get("source_evidence_ids_json"), [])
        if not isinstance(item["feature_json"], dict):
            item["feature_json"] = {}
        if not isinstance(item["source_evidence_ids"], list):
            item["source_evidence_ids"] = []
        result[str(item["snapshot_id"])] = item
    return result


def _mechanisms(feature: dict[str, Any]) -> list[dict[str, Any]]:
    effects = feature.get("effects")
    if not isinstance(effects, list):
        return []
    return [
        {
            "direction": str(item.get("direction") or "uncertain"),
            "mechanism": str(item.get("mechanism") or "未标注机制"),
            "statement": str(item.get("statement") or ""),
            "transmission_stage": str(item.get("transmission_stage") or "unknown"),
            "impact_scope": str(item.get("impact_scope") or "unknown"),
            "time_horizon": str(item.get("time_horizon") or "uncertain"),
            "confidence": item.get("confidence"),
            "uncertainty": item.get("uncertainty"),
            "evidence_ids": item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else [],
        }
        for item in effects
        if isinstance(item, dict)
    ][:12]


def _unknowns(feature: dict[str, Any]) -> list[dict[str, Any]]:
    values = feature.get("unknowns_and_risks")
    if not isinstance(values, list):
        return []
    return [
        {
            "statement": str(item.get("statement") or ""),
            "evidence_ids": item.get("evidence_ids") if isinstance(item.get("evidence_ids"), list) else [],
        }
        for item in values
        if isinstance(item, dict) and str(item.get("statement") or "").strip()
    ][:12]


def _component_summary(component: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    feature = snapshot.get("feature_json", {}) if snapshot else {}
    if not isinstance(feature, dict):
        feature = {}
    evidence_ids = component.get("source_evidence_ids") or [component.get("evidence_id")]
    evidence_ids = sorted({str(value) for value in evidence_ids if str(value).strip()})
    positive = float(component["positive_contribution"])
    negative = float(component["negative_contribution"])
    return {
        "relation_id": component.get("relation_id"),
        "snapshot_id": component.get("snapshot_id"),
        "evidence_id": component.get("evidence_id"),
        "evidence_ids": evidence_ids,
        "event_date": component.get("event_date"),
        "anchor_as_of": component.get("as_of"),
        "direction": component.get("direction") or "uncertain",
        "transmission_stage": component.get("transmission_stage") or "unknown",
        "time_horizon": component.get("time_horizon") or "uncertain",
        "impact_scope": (feature.get("features") or {}).get("impact_scope", "unknown")
        if isinstance(feature.get("features"), dict)
        else "unknown",
        "base_strength": component.get("base_strength"),
        "uncertainty_adjustment": component.get("uncertainty_adjustment"),
        "time_decay": component.get("time_decay"),
        "effective_weight": component.get("effective_weight"),
        "signed_intensity": component.get("signed_intensity"),
        "contribution": round(positive - negative, 6),
        "positive_contribution": positive,
        "negative_contribution": negative,
        "direction_resolved": component["direction_resolved"],
        "directional_effects": component["directional_effects"],
        "confidence": feature.get("confidence"),
        "uncertainty": feature.get("uncertainty"),
        "mechanisms": _mechanisms(feature),
        "unknowns_and_risks": _unknowns(feature),
    }


def _empty_headline(*, target_type: str, target_id: str, as_of: str) -> dict[str, Any]:
    return {
        "target_type": target_type,
        "target_id": target_id,
        "as_of": as_of,
        "score": None,
        "positive_pressure": 0.0,
        "negative_pressure": 0.0,
        "gross_pressure": 0.0,
        "net_pressure": 0.0,
        "conflict_ratio": 0.0,
        "directional_state": "no_evidence",
        "relation_count": 0,
        "snapshot_count": 0,
        "evidence_count": 0,
        "unresolved_direction_count": 0,
    }


def _input_metadata(contract: dict[str, Any]) -> dict[str, Any]:
    """Expose the shared text-input contract without copying its calculation."""
    return {
        "input_contract_version": contract.get("input_contract_version", TEXT_FORMAL_INPUT_VERSION),
        "input_status": contract.get("status", "empty"),
        "input_quality_status": contract.get("quality_status") or contract.get("status", "empty"),
        "input_propagation_mode": contract.get("propagation_mode", "deterministic_anchor_decay"),
        "input_llm_calls": int(contract.get("llm_calls") or 0),
        "input_writes_performed": bool(contract.get("writes_performed")),
        "input_formal_score_impact": bool(contract.get("formal_score_impact")),
        "input_missing_inputs": contract.get("missing_inputs") or [],
    }


def build_text_impact_summary(
    *,
    as_of: str,
    target_type: str,
    target_id: str,
    limit: int = 5000,
) -> dict[str, Any]:
    """Build a read-only, object-level explanation of text evidence.

    The score engine remains the only source of directional aggregation. This
    layer groups its components for review and attaches mechanisms from the
    interpretation snapshot; it never writes data, calls an LLM, or changes a
    formal score.
    """
    if not str(target_type or "").strip() or not str(target_id or "").strip():
        raise ValueError("target_type and target_id are required")
    if limit < 1 or limit > 5000:
        raise ValueError("limit is out of range")
    as_of_value = _as_of_date(as_of)
    normalized_target_id = normalize_evidence_target_id(target_type, target_id) or ""
    init_db()
    contract = build_text_formal_input(
        as_of=str(as_of_value),
        target_type=str(target_type),
        target_id=normalized_target_id,
        limit=limit,
    )
    item = contract if contract.get("status") in {"ready", "partial"} else None
    input_metadata = _input_metadata(contract)
    if item is None:
        return {
            "summary_version": TEXT_IMPACT_SUMMARY_VERSION,
            "read_only": True,
            "score_input_status": "preview_only",
            "formal_score_impact": False,
            "status": "empty",
            "target_type": str(target_type),
            "target_id": normalized_target_id,
            "as_of": str(as_of_value),
            "headline": _empty_headline(
                target_type=str(target_type), target_id=normalized_target_id, as_of=str(as_of_value)
            ),
            "supporting_evidence": [],
            "constraining_evidence": [],
            "unresolved_evidence": [],
            "unknowns_and_risks": [],
            "mechanism_distribution": {},
            "horizon_distribution": {},
            **input_metadata,
            "filters": {"target_type": target_type, "target_id": normalized_target_id, "as_of": str(as_of_value), "limit": limit},
        }

    snapshots = _snapshot_map([str(value) for value in item.get("source_snapshot_ids") or []])
    components = [
        _component_summary(component, snapshots.get(str(component.get("snapshot_id"))))
        for component in item.get("components") or []
    ]
    supporting = [component for component in components if component["direction"] == "positive" or component["positive_contribution"] > 0]
    constraining = [component for component in components if component["direction"] == "negative" or component["negative_contribution"] > 0]
    unresolved = [
        component
        for component in components
        if component["direction"] not in {"positive", "negative"}
        and not (component["direction"] == "mixed" and component["direction_resolved"])
    ]
    mechanisms = Counter(
        mechanism["transmission_stage"]
        for component in components
        for mechanism in component["mechanisms"]
        if mechanism["transmission_stage"]
    )
    horizons = Counter(
        mechanism["time_horizon"]
        for component in components
        for mechanism in component["mechanisms"]
        if mechanism["time_horizon"]
    )
    unknowns = [
        {
            "snapshot_id": component["snapshot_id"],
            "evidence_ids": component["evidence_ids"],
            "statement": risk["statement"],
        }
        for component in components
        for risk in component["unknowns_and_risks"]
    ][:30]
    headline = {
        key: item[key]
        for key in (
            "target_type",
            "target_id",
            "as_of",
            "score",
            "positive_pressure",
            "negative_pressure",
            "gross_pressure",
            "net_pressure",
            "conflict_ratio",
            "directional_state",
            "relation_count",
            "snapshot_count",
            "unresolved_direction_count",
        )
    }
    headline["evidence_count"] = len(item.get("evidence_ids") or [])
    return {
        "summary_version": TEXT_IMPACT_SUMMARY_VERSION,
        "read_only": True,
        "score_input_status": "preview_only",
        "formal_score_impact": False,
        "status": "partial" if item.get("quality_status") == "partial" else "ready",
        "target_type": str(target_type),
        "target_id": normalized_target_id,
        "as_of": str(as_of_value),
        "headline": headline,
        "supporting_evidence": supporting,
        "constraining_evidence": constraining,
        "unresolved_evidence": unresolved,
        "unknowns_and_risks": unknowns,
        "mechanism_distribution": dict(mechanisms),
        "horizon_distribution": dict(horizons),
        **input_metadata,
        "filters": {"target_type": target_type, "target_id": normalized_target_id, "as_of": str(as_of_value), "limit": limit},
    }


__all__ = ["TEXT_IMPACT_SUMMARY_VERSION", "build_text_impact_summary"]
