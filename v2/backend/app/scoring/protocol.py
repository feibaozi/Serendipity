from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class ScoreFactor:
    factor_id: str
    label: str
    raw_value: Any
    score: float
    weight: float
    rule: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    source_field: str | None = None
    direction: str = "positive"
    missing: bool = False
    source_refs: list[str] = field(default_factory=list)

    def to_dict(self, total_score: float | None = None) -> dict[str, Any]:
        contribution = round(float(self.score) * float(self.weight), 4)
        contribution_pct = round(contribution / total_score * 100, 4) if total_score else None
        return {
            "factor_id": self.factor_id,
            "label": self.label,
            "raw_value": self.raw_value,
            "score": round(float(self.score), 4),
            "normalized_score": round(float(self.score), 4),
            "weight": round(float(self.weight), 4),
            "contribution": contribution,
            "contribution_pct": contribution_pct,
            "rule": self.rule,
            "direction": self.direction,
            "source_field": self.source_field,
            "source_refs": self.source_refs,
            "missing": self.missing,
            "evidence": self.evidence,
        }


def normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    active = {str(key): float(value) for key, value in weights.items() if float(value) >= 0}
    weight_sum = sum(active.values()) or 1.0
    return {key: value / weight_sum for key, value in active.items()}


def rating_from_score(score: float) -> str:
    if score >= 80:
        return "strong"
    if score >= 65:
        return "watch"
    if score >= 50:
        return "neutral"
    return "weak"


def _source_quality_from_factors(factors: list[dict[str, Any]]) -> dict[str, Any]:
    evidence_rows = []
    missing_factor_ids = []
    source_ids = []
    fallback_count = 0
    failed_count = 0
    for factor in factors:
        if factor.get("missing"):
            missing_factor_ids.append(factor.get("factor_id"))
        for evidence in factor.get("evidence") or []:
            evidence_rows.append(evidence)
            source_id = evidence.get("source_id")
            if source_id and source_id not in source_ids:
                source_ids.append(source_id)
            detail = evidence.get("detail") or {}
            if evidence.get("is_fallback") or detail.get("is_fallback"):
                fallback_count += 1
            if evidence.get("ok") is False or detail.get("ok") is False:
                failed_count += 1
    total = len(evidence_rows)
    usable = max(0, total - failed_count)
    coverage_pct = round(usable / total * 100, 2) if total else 0
    return {
        "evidence_count": total,
        "source_count": len(source_ids),
        "source_ids": source_ids,
        "coverage_pct": coverage_pct,
        "fallback_count": fallback_count,
        "failed_count": failed_count,
        "missing_factor_ids": [item for item in missing_factor_ids if item],
    }


def build_score_result(
    *,
    score_type: str,
    score_name: str,
    score_version: str,
    factors: list[ScoreFactor],
    weights: dict[str, float],
    formula: str,
    methodology: str,
    disclaimer: str,
    as_of: str | None = None,
) -> dict[str, Any]:
    total = round(sum(round(float(factor.score) * float(factor.weight), 4) for factor in factors), 4)
    factor_rows = [factor.to_dict(total_score=total) for factor in factors]
    source_quality = _source_quality_from_factors(factor_rows)
    missing_items = [factor["factor_id"] for factor in factor_rows if factor.get("missing")]
    return {
        "score_type": score_type,
        "score_name": score_name,
        "score_version": score_version,
        "score_schema_version": "score_v2_protocol_v1",
        "as_of": as_of or datetime.now(timezone.utc).isoformat(),
        "total_score": total,
        "rating": rating_from_score(total),
        "formula": formula,
        "methodology": methodology,
        "weights": {key: round(value, 4) for key, value in weights.items()},
        "factors": factor_rows,
        "source_quality": source_quality,
        "missing_items": missing_items,
        "disclaimer": disclaimer,
    }
