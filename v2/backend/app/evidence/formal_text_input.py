from __future__ import annotations

from datetime import date
from typing import Any

from app.evidence.eligibility import evidence_cutoffs as _score_cutoffs
from app.evidence.text_scores import (
    calculate_text_evidence_scores,
    normalize_evidence_target_id,
)
from app.evidence.text_factors import TEXT_INTERPRETATION_SCHEMA_VERSION


TEXT_FORMAL_INPUT_VERSION = "text_formal_input_v2"
_TARGET_TYPES = {"domain", "theme", "chain_node", "stock", "market"}


def _validate_target(*, as_of: str, target_type: str, target_id: str, limit: int) -> tuple[str, str, str]:
    try:
        parsed = date.fromisoformat(str(as_of))
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be YYYY-MM-DD") from exc
    if parsed > date.today():
        raise ValueError(
            f"as_of cannot be in the future; latest_allowed_date={date.today().isoformat()}"
        )
    normalized_type = str(target_type or "").strip()
    if normalized_type not in _TARGET_TYPES:
        raise ValueError("target_type must be domain, theme, chain_node, stock, or market")
    normalized_id = normalize_evidence_target_id(normalized_type, target_id)
    if not normalized_id:
        raise ValueError("target_id is required")
    if limit < 1 or limit > 5000:
        raise ValueError("limit is out of range")
    return parsed.isoformat(), normalized_type, normalized_id


def _empty_contract(*, as_of: str, target_type: str, target_id: str) -> dict[str, Any]:
    return {
        "input_contract_version": TEXT_FORMAL_INPUT_VERSION,
        "status": "empty",
        "as_of": as_of,
        "target_type": target_type,
        "target_id": target_id,
        "score_input_status": "preview_only",
        "formal_score_impact": False,
        "read_only": True,
        "writes_performed": False,
        "written_count": 0,
        "reused_count": 0,
        "llm_calls": 0,
        "propagation_mode": "deterministic_anchor_decay",
        "relation_count": 0,
        "snapshot_count": 0,
        "source_snapshot_ids": [],
        "evidence_ids": [],
        "components": [],
        "consumer_policy": "knowledge_read_only",
    }


def build_text_formal_input(
    *,
    as_of: str,
    target_type: str,
    target_id: str,
    limit: int = 5000,
    cutoff_at: str | None = None,
    source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    """Build the protected knowledge-only contract without numeric writes.

    LLM output is represented by the already generated interpretation anchor. The
    current observation date only applies the deterministic decay rule from that
    anchor; it never requests a new interpretation.
    """

    normalized_as_of, normalized_type, normalized_id = _validate_target(
        as_of=as_of,
        target_type=target_type,
        target_id=target_id,
        limit=limit,
    )
    processing, source = _score_cutoffs(date.fromisoformat(normalized_as_of), cutoff_at, source_cutoff_at)
    report = calculate_text_evidence_scores(
        as_of=normalized_as_of,
        target_type=normalized_type,
        target_id=normalized_id,
        limit=limit,
        cutoff_at=processing.isoformat(),
        source_cutoff_at=source.isoformat(),
    )
    item = next(
        (
            candidate
            for candidate in report.get("items") or []
            if candidate.get("target_type") == normalized_type
            and candidate.get("target_id") == normalized_id
        ),
        None,
    )
    if item is None:
        return _empty_contract(
            as_of=normalized_as_of,
            target_type=normalized_type,
            target_id=normalized_id,
        )

    return {
        "input_contract_version": TEXT_FORMAL_INPUT_VERSION,
        "status": "ready" if item.get("quality_status") == "complete" else "partial",
        "as_of": normalized_as_of,
        "target_type": normalized_type,
        "target_id": normalized_id,
        "score": item.get("score"),
        "signed_intensity": item.get("signed_intensity"),
        "positive_pressure": item.get("positive_pressure"),
        "negative_pressure": item.get("negative_pressure"),
        "gross_pressure": item.get("gross_pressure"),
        "net_pressure": item.get("net_pressure"),
        "conflict_ratio": item.get("conflict_ratio"),
        "directional_state": item.get("directional_state"),
        "unresolved_direction_count": item.get("unresolved_direction_count"),
        "quality_status": item.get("quality_status"),
        "missing_inputs": item.get("missing_inputs") or [],
        "factor_averages": item.get("factor_averages") or {},
        "direction_distribution": item.get("direction_distribution") or {},
        "transmission_stage_distribution": item.get("transmission_stage_distribution") or {},
        "relation_count": item.get("relation_count", 0),
        "snapshot_count": item.get("snapshot_count", 0),
        "source_snapshot_ids": item.get("source_snapshot_ids") or [],
        "evidence_ids": item.get("evidence_ids") or [],
        "components": item.get("components") or [],
        "calculation_rule": report.get("rule") or {},
        "score_version": report.get("score_version"),
        "interpretation_schema_version": TEXT_INTERPRETATION_SCHEMA_VERSION,
        "score_input_status": "preview_only",
        "formal_score_impact": False,
        "read_only": True,
        "writes_performed": False,
        "written_count": 0,
        "reused_count": 0,
        "llm_calls": 0,
        "propagation_mode": "deterministic_anchor_decay",
        "consumer_policy": "knowledge_read_only",
    }


__all__ = ["TEXT_FORMAL_INPUT_VERSION", "build_text_formal_input"]
