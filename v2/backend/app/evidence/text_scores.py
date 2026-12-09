from __future__ import annotations

import json
import math
from collections import Counter
from datetime import date, datetime
from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.eligibility import (
    NEWS_MATCH_JOIN, impact_eligibility_sql,
    evidence_timestamp as _timestamp, evidence_cutoffs as _score_cutoffs,
)
from app.evidence.text_factors import (
    TEXT_INTERPRETATION_SCHEMA_VERSION,
    _load_json,
    _feature_vector,
)


TEXT_EVIDENCE_SCORE_VERSION = "text_evidence_score_v6"
_DIRECTION_SIGN = {
    "positive": 1.0,
    "negative": -1.0,
    "neutral": 0.0,
    "mixed": 0.0,
    "uncertain": 0.0,
}
_FACTOR_WEIGHTS = {
    "relevance": 0.25,
    "novelty": 0.15,
    "credibility": 0.15,
    "persistence": 0.10,
    "evidence_quality_value": 0.10,
    "confidence": 0.15,
    "relation_confidence": 0.10,
}
_DECAY_HALF_LIFE_DAYS = {
    "short": 7,
    "medium": 30,
    "long": 60,
    "uncertain": 30,
}
_DIRECTION_CONFLICT_THRESHOLD = 0.40
_DIRECTION_DOMINANCE_THRESHOLD = 0.15


def _mixed_effect_pressures(payload: dict[str, Any], *, evidence_id: str,
                           strength: float, anchor: str | None, as_of: date) -> list[dict[str, Any]]:
    """Split a single frozen interpretation's budget, not its event count."""
    effects = payload.get("effects") if isinstance(payload, dict) else None
    if not isinstance(effects, list):
        return []
    components = []
    seen = set()
    for effect in effects:
        if not isinstance(effect, dict) or effect.get("direction") not in {"positive", "negative"}:
            continue
        if (effect.get("evidence_ids") != [evidence_id] or effect.get("hypothesis") is not True
                or not isinstance(effect.get("statement"), str) or not effect["statement"].strip()
                or not isinstance(effect.get("mechanism"), str) or not effect["mechanism"].strip()
                or not isinstance(effect.get("quote"), str) or not effect["quote"].strip()
                or effect.get("time_horizon") not in _DECAY_HALF_LIFE_DAYS):
            return []
        confidence, uncertainty = effect.get("confidence"), effect.get("uncertainty")
        impact_strength = effect.get("impact_strength")
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) or not 0 <= value <= 1 for value in (confidence, uncertainty, impact_strength)):
            return []
        if impact_strength not in {0.0, 0.25, 0.5, 0.75, 1.0}:
            return []
        key = (effect["direction"], effect["mechanism"], effect["statement"], effect["time_horizon"])
        if key in seen:
            continue
        seen.add(key)
        half_life = _DECAY_HALF_LIFE_DAYS[effect["time_horizon"]]
        decay, _ = _time_decay(anchor, as_of, half_life)
        components.append({**effect, "time_decay": decay, "decay_half_life_days": half_life,
                           "confidence_adjustment": confidence * (1 - 0.5 * uncertainty)})
    if {item["direction"] for item in components} != {"positive", "negative"}:
        return []
    budget = max(1.0, sum(item["impact_strength"] for item in components))
    for item in components:
        item["allocation_weight"] = item["impact_strength"] / budget
        item["intensity"] = strength * item["allocation_weight"] * item["confidence_adjustment"]
        item["effective_intensity"] = item["intensity"] * item["time_decay"]
    return components


def normalize_evidence_target_id(target_type: str | None, target_id: str | None) -> str | None:
    """Return the canonical evidence object ID used by the relation tables."""
    value = str(target_id or "").strip()
    if not value:
        return None
    if str(target_type or "").strip() == "stock":
        return value.split(".", 1)[0]
    return value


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


def _time_decay(anchor_date: str | None, as_of: date, half_life_days: int) -> tuple[float, int | None]:
    if not anchor_date:
        return 1.0, None
    try:
        anchor = date.fromisoformat(str(anchor_date)[:10])
    except (TypeError, ValueError):
        return 1.0, None
    days = max(0, (as_of - anchor).days)
    return 0.5 ** (days / float(half_life_days)), days


def _score_row(row: Any, as_of: date) -> dict[str, Any] | None:
    vector = _feature_vector(row)
    values: dict[str, float] = {}
    missing: list[str] = []
    for key in _FACTOR_WEIGHTS:
        value = vector.get(key)
        if key == "relation_confidence":
            value = row["relation_confidence"]
        try:
            if value is None:
                raise ValueError
            values[key] = max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            missing.append(key)

    available_weight = sum(_FACTOR_WEIGHTS[key] for key in values)
    if available_weight <= 0:
        return None
    base_strength = sum(values[key] * _FACTOR_WEIGHTS[key] for key in values) / available_weight
    uncertainty = vector.get("uncertainty")
    if uncertainty is None:
        missing.append("uncertainty")
        uncertainty_adjustment = 1.0
    else:
        uncertainty_adjustment = 1.0 - 0.5 * max(0.0, min(1.0, float(uncertainty)))
    time_horizon = str(vector.get("time_horizon") or "uncertain").strip().lower()
    half_life_days = _DECAY_HALF_LIFE_DAYS.get(time_horizon, _DECAY_HALF_LIFE_DAYS["uncertain"])
    decay_anchor = row["published_at"] or row["first_seen_at"] or row["evidence_fetched_at"]
    decay_anchor_source = (
        "published_at" if row["published_at"] else
        "first_seen_at" if row["first_seen_at"] else
        "evidence_fetched_at"
    )
    decay, days_since_anchor = _time_decay(decay_anchor, as_of, half_life_days)
    if days_since_anchor is None:
        missing.append("decay_anchor")
    direction = str(vector.get("direction") or "uncertain")
    direction_sign = _DIRECTION_SIGN.get(direction, 0.0)
    signed_intensity = direction_sign * base_strength * uncertainty_adjustment
    effects = _mixed_effect_pressures(_load_json(row["feature_json"], {}), evidence_id=row["evidence_id"],
        strength=base_strength * uncertainty_adjustment, anchor=decay_anchor, as_of=as_of) if direction == "mixed" else []
    if direction == "mixed" and not effects:
        missing.append("mixed_directional_effects")
    positive_intensity = sum(item["intensity"] for item in effects if item["direction"] == "positive") if effects else max(signed_intensity, 0)
    negative_intensity = sum(item["intensity"] for item in effects if item["direction"] == "negative") if effects else max(-signed_intensity, 0)
    positive_contribution = sum(item["effective_intensity"] for item in effects if item["direction"] == "positive") if effects else positive_intensity * decay
    negative_contribution = sum(item["effective_intensity"] for item in effects if item["direction"] == "negative") if effects else negative_intensity * decay
    signed_intensity = positive_intensity - negative_intensity
    return {
        "relation_id": row["relation_id"],
        "snapshot_id": row["snapshot_id"],
        "evidence_id": row["evidence_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "event_date": row["event_date"],
        "as_of": row["as_of"],
        "direction": direction,
        "direction_sign": direction_sign,
        "transmission_stage": vector.get("transmission_stage", "unknown"),
        "factor_values": values,
        "factor_weights": _FACTOR_WEIGHTS,
        "base_strength": round(base_strength, 6),
        "uncertainty_adjustment": round(uncertainty_adjustment, 6),
        "time_decay": round(decay, 6),
        "decay_anchor_date": str(decay_anchor)[:10] if decay_anchor else None,
        "decay_anchor_source": decay_anchor_source,
        "days_since_anchor": days_since_anchor,
        "time_horizon": time_horizon,
        "decay_half_life_days": half_life_days,
        "signed_intensity": round(signed_intensity, 6),
        "positive_contribution": positive_contribution,
        "negative_contribution": negative_contribution,
        "direction_resolved": direction not in {"mixed", "uncertain"} or bool(effects),
        "directional_effects": effects,
        "effective_weight": round(decay, 6),
        "missing_inputs": sorted(set(missing)),
        "source_evidence_ids": _load_json(row["source_evidence_ids_json"], []),
        "interpretation_created_at": row["created_at"],
        "event_identity": _load_json(row["feature_json"], {}).get("event_identity"),
    }


def _directional_state(
    *,
    positive_pressure: float,
    negative_pressure: float,
    net_pressure: float,
    conflict_ratio: float,
    mixed_direction_count: int,
    uncertain_direction_count: int,
) -> str:
    if positive_pressure > 0 and negative_pressure > 0 and conflict_ratio >= _DIRECTION_CONFLICT_THRESHOLD:
        return "balanced_conflict"
    if net_pressure >= _DIRECTION_DOMINANCE_THRESHOLD:
        return "positive_dominant"
    if net_pressure <= -_DIRECTION_DOMINANCE_THRESHOLD:
        return "negative_dominant"
    if (mixed_direction_count or uncertain_direction_count) and positive_pressure == 0 and negative_pressure == 0:
        return "mixed_unresolved" if mixed_direction_count else "uncertain"
    return "weak_signal"


def _eligible_rows(
    *,
    as_of: str,
    target_type: str | None,
    target_id: str | None,
    processing_cutoff: datetime,
    source_cutoff: datetime,
) -> list[Any]:
    as_of_date = _as_of_date(as_of)
    target_id = normalize_evidence_target_id(target_type, target_id)
    clauses = [
        "i.status='generated'",
        "i.schema_version=?",
        "i.as_of IS NOT NULL",
        "substr(i.as_of, 1, 10) <= ?",
        "((e.evidence_type='news_policy_article' AND s.news_id IS NOT NULL "
        "AND COALESCE(substr(COALESCE(n.published_at, e.published_at), 1, 10), "
        "substr(s.first_seen_at, 1, 10)) <= ? "
        "AND substr(s.first_seen_at, 1, 10) <= ? "
        "AND (s.lifecycle_status='active' OR s.expired_at IS NOT NULL)) "
        "OR (COALESCE(e.evidence_type, '') <> 'news_policy_article' "
        "AND COALESCE(substr(e.published_at, 1, 10), substr(e.fetched_at, 1, 10), "
        "substr(i.as_of, 1, 10)) <= ?))",
        impact_eligibility_sql('i.as_of'),
        "i.review_status <> 'rejected'",
    ]
    params: list[Any] = [
        TEXT_INTERPRETATION_SCHEMA_VERSION,
        str(as_of_date),
        str(as_of_date),
        str(as_of_date),
        str(as_of_date),
    ]
    for field, value in (("i.target_type", target_type), ("i.target_id", target_id)):
        if value:
            clauses.append(f"{field}=?")
            params.append(str(value))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            WITH ranked AS (
                SELECT i.*, r.confidence AS relation_confidence,
                       r.created_at AS relation_created_at, m.decided_at AS match_decided_at,
                       COALESCE(n.published_at, e.published_at) AS published_at,
                       s.first_seen_at AS first_seen_at,
                       s.expired_at AS news_expired_at,
                       e.fetched_at AS evidence_fetched_at,
                       ROW_NUMBER() OVER (
                           PARTITION BY i.relation_id
                           ORDER BY substr(i.as_of, 1, 10) ASC, i.created_at ASC, i.snapshot_id ASC
                       ) AS row_number
                FROM text_interpretation_snapshot_v2 i
                JOIN evidence_relation_v2 r ON r.relation_id=i.relation_id
                LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=i.relation_id
                {NEWS_MATCH_JOIN}
                LEFT JOIN raw_evidence_v2 e ON e.evidence_id=i.evidence_id
                LEFT JOIN news_policy_raw_v2 n
                  ON n.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
                LEFT JOIN news_intake_state_v2 s
                  ON s.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
                WHERE {' AND '.join(clauses)}
            )
            SELECT * FROM ranked
            WHERE row_number=1
            ORDER BY target_type ASC, target_id ASC, relation_id ASC
            """,
            params,
        ).fetchall()
        reviews: dict[str, dict[str, Any]] = {}
        identities = json.dumps(sorted({row["relation_id"] for row in rows}))
        for event in conn.execute(
            "SELECT * FROM evidence_relation_review_event_v2 "
            "WHERE relation_id IN (SELECT value FROM json_each(?))",
            (identities,),
        ):
            item = dict(event)
            effective = _timestamp(item["effective_at"])
            created = _timestamp(item["created_at"])
            if effective > processing_cutoff or created > processing_cutoff:
                continue
            previous = reviews.get(item["relation_id"])
            key = (effective, created, item["review_event_id"])
            if previous is None or key > previous["order"]:
                reviews[item["relation_id"]] = {"order": key, "status": item["review_status"]}
        eligible = []
        for row in rows:
            if reviews.get(row["relation_id"], {}).get("status") != "confirmed":
                continue
            visible = (row["created_at"], row["relation_created_at"], row["match_decided_at"],
                       row["first_seen_at"], row["evidence_fetched_at"])
            if any(value and _timestamp(value) > processing_cutoff for value in visible):
                continue
            if row["published_at"] and _timestamp(row["published_at"], source_time=True) > source_cutoff:
                continue
            if row["news_expired_at"] and _timestamp(row["news_expired_at"]) <= processing_cutoff:
                continue
            eligible.append(row)
        return eligible
    finally:
        conn.close()


def _target_score(rows: list[dict[str, Any]], *, as_of: str) -> dict[str, Any]:
    from app.evidence.event_identity import grounded_event_identity

    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        identity = row.get("event_identity")
        verified = grounded_event_identity(
            identity, str(identity.get("quote") or "") if isinstance(identity, dict) else ""
        )
        key = verified["event_key"] if verified else f"relation:{row['relation_id']}"
        row["event_group_id"] = key
        groups.setdefault(key, []).append(row)
    counted = []
    for group in groups.values():
        representatives: dict[str, dict[str, Any]] = {}
        for row in sorted(group, key=lambda item: (
            str(item.get("decay_anchor_date") or "9999"),
            str(item.get("as_of") or ""), str(item.get("interpretation_created_at") or ""),
            str(item["relation_id"]),
        )):
            representative = representatives.setdefault(row["direction"], row)
            row["counted_in_score"] = representative is row
            row["duplicate_of_relation_id"] = None if representative is row else representative["relation_id"]
            if representative is row:
                counted.append(row)
    weighted = counted
    evidence_count = len(groups)
    positive_pressure = (
        sum(row["positive_contribution"] for row in weighted) / evidence_count
        if evidence_count
        else 0.0
    )
    negative_pressure = (
        sum(row["negative_contribution"] for row in weighted) / evidence_count
        if evidence_count
        else 0.0
    )
    net_pressure = positive_pressure - negative_pressure
    gross_pressure = positive_pressure + negative_pressure
    conflict_ratio = (
        2.0 * min(positive_pressure, negative_pressure) / gross_pressure
        if gross_pressure > 0
        else 0.0
    )
    unresolved_direction_count = sum(
        1 for row in rows if not row["direction_resolved"]
    )
    mixed_direction_count = sum(1 for row in rows if row["direction"] == "mixed" and not row["direction_resolved"])
    uncertain_direction_count = sum(1 for row in rows if row["direction"] == "uncertain")
    directional_state = _directional_state(
        positive_pressure=positive_pressure,
        negative_pressure=negative_pressure,
        net_pressure=net_pressure,
        conflict_ratio=conflict_ratio,
        mixed_direction_count=mixed_direction_count,
        uncertain_direction_count=uncertain_direction_count,
    )
    score = max(0.0, min(100.0, 50.0 + 50.0 * net_pressure))
    factor_averages: dict[str, float | None] = {}
    for key in _FACTOR_WEIGHTS:
        values = [row["factor_values"][key] for row in counted if key in row["factor_values"]]
        factor_averages[key] = round(sum(values) / len(values), 6) if values else None
    missing = sorted({item for row in rows for item in row["missing_inputs"]})
    return {
        "target_type": rows[0]["target_type"],
        "target_id": rows[0]["target_id"],
        "as_of": as_of,
        "score": round(score, 4),
        "signed_intensity": round(net_pressure, 6),
        "positive_pressure": round(positive_pressure, 6),
        "negative_pressure": round(negative_pressure, 6),
        "gross_pressure": round(gross_pressure, 6),
        "net_pressure": round(net_pressure, 6),
        "conflict_ratio": round(conflict_ratio, 6),
        "directional_state": directional_state,
        "unresolved_direction_count": unresolved_direction_count,
        "relation_count": len({row["relation_id"] for row in rows}),
        "snapshot_count": len(rows),
        "event_count": evidence_count,
        "counted_component_count": len(counted),
        "duplicate_component_count": len(rows) - len(counted),
        "quality_status": "partial" if missing else "complete",
        "missing_inputs": missing,
        "factor_averages": factor_averages,
        "direction_distribution": dict(Counter(row["direction"] for row in rows)),
        "transmission_stage_distribution": dict(Counter(row["transmission_stage"] for row in rows)),
        "source_snapshot_ids": sorted({row["snapshot_id"] for row in rows}),
        "evidence_ids": sorted({evidence_id for row in rows for evidence_id in row["source_evidence_ids"]}),
        "components": rows,
    }


def calculate_text_evidence_scores(
    *,
    as_of: str,
    target_type: str | None = None,
    target_id: str | None = None,
    limit: int = 5000,
    cutoff_at: str | None = None,
    source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    """Calculate explainable text scores without writing or changing formal scores."""
    if limit < 1 or limit > 5000:
        raise ValueError("limit is out of range")
    as_of_date = _as_of_date(as_of)
    processing_cutoff, source_cutoff = _score_cutoffs(as_of_date, cutoff_at, source_cutoff_at)
    normalized_target_id = normalize_evidence_target_id(target_type, target_id)
    init_db()
    rows = _eligible_rows(
        as_of=str(as_of_date),
        target_type=target_type,
        target_id=normalized_target_id,
        processing_cutoff=processing_cutoff,
        source_cutoff=source_cutoff,
    )
    scored_rows = [_score_row(row, as_of_date) for row in rows]
    scored_rows = [row for row in scored_rows if row is not None]
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in scored_rows:
        groups.setdefault((str(row["target_type"]), str(row["target_id"])), []).append(row)
    items = [_target_score(group, as_of=str(as_of_date)) for group in groups.values()]
    items.sort(key=lambda item: (item["target_type"], item["target_id"]))
    return {
        "score_version": TEXT_EVIDENCE_SCORE_VERSION,
        "score_input_status": "preview_only",
        "formal_score_impact": False,
        "read_only": True,
        "as_of": str(as_of_date),
        "cutoff_at": processing_cutoff.isoformat(),
        "source_cutoff_at": source_cutoff.isoformat(),
        "items": items[:limit],
        "total": len(items),
        "eligible_snapshot_count": len(scored_rows),
        "rule": {
            "factor_weights": _FACTOR_WEIGHTS,
            "result_limit_policy": "limit caps returned targets, never evidence used to score a target",
            "event_deduplication": "literal grounded subject/date/material fact; earliest source per direction; all sources retained",
            "direction_sign": _DIRECTION_SIGN,
            "uncertainty_adjustment": "1 - 0.5 * uncertainty",
            "time_decay": "0.5 ** (days_since_anchor / decay_half_life_days)",
            "decay_anchor": "published_at; fallback to news first_seen_at, then evidence fetched_at",
            "decay_half_life_days": _DECAY_HALF_LIFE_DAYS,
            "directional_aggregation": {
                "positive_pressure": "sum(counted positive_contribution) / eligible_event_count",
                "negative_pressure": "sum(counted negative_contribution) / eligible_event_count",
                "net_pressure": "positive_pressure - negative_pressure",
                "gross_pressure": "positive_pressure + negative_pressure",
                "conflict_ratio": "2 * min(positive_pressure, negative_pressure) / gross_pressure",
            },
            "direction_conflict_threshold": _DIRECTION_CONFLICT_THRESHOLD,
            "direction_dominance_threshold": _DIRECTION_DOMINANCE_THRESHOLD,
            "mixed_effect_rule": "effect allocation = grounded impact_strength / max(1, sum(unique effect impact_strength)); multiply source strength, effect confidence * (1 - 0.5 * effect uncertainty), and publication-age decay",
            "unresolved_direction_policy": "mixed without valid two-sided effects stays unresolved and partial; uncertain is not assigned a sign",
            "score": "50 + 50 * net_pressure",
            "missing_factor_policy": "omit missing factors and renormalize available weights; mark partial",
        },
        "filters": {"target_type": target_type, "target_id": normalized_target_id, "limit": limit},
    }


__all__ = [
    "TEXT_EVIDENCE_SCORE_VERSION",
    "normalize_evidence_target_id",
    "calculate_text_evidence_scores",
]
