from __future__ import annotations

import json
from datetime import date
from typing import Any


PREFERENCE_VALUES: dict[str, tuple[str, ...]] = {
    "investment_horizon": ("short", "medium", "long", "mixed"),
    "tracking_mode": ("event_driven", "trend", "mixed"),
    "market_scope": ("a_share", "a_share_overseas", "a_share_overseas_commodity_macro"),
    "research_purpose": ("theme_discovery", "project_tracking", "chain_analysis"),
    "chain_scope": ("full_chain", "focus_chain", "reverse_expansion"),
    "mapping_preference": ("a_share_first", "include_reference"),
}
ALLOWED_HORIZON_DAYS = (5, 10, 20, 30, 60, 90)
ALLOWED_FOCUS_FACTORS = (
    "policy",
    "supply_demand",
    "price",
    "technology",
    "capex",
    "exports",
    "capital",
)
DEFAULT_RESEARCH_PREFERENCES: dict[str, Any] = {
    "investment_horizon": "mixed",
    "horizon_days": [5, 10, 20],
    "tracking_mode": "mixed",
    "market_scope": "a_share",
    "focus_factors": ["policy", "supply_demand", "capital"],
    "research_purpose": "chain_analysis",
    "chain_scope": "full_chain",
    "mapping_preference": "a_share_first",
}
CREATION_ORIGIN_TYPES = ("direct_creation", "reverse_discovery")


def _text(value: Any) -> str:
    return str(value or "").strip()


def normalize_research_preferences(raw: dict[str, Any] | None) -> dict[str, Any]:
    source = raw if isinstance(raw, dict) else {}
    result = dict(DEFAULT_RESEARCH_PREFERENCES)
    for key, allowed in PREFERENCE_VALUES.items():
        value = _text(source.get(key))
        if not value:
            continue
        if value not in allowed:
            raise ValueError(f"research_preferences.{key} 不支持：{value}")
        result[key] = value

    raw_days = source.get("horizon_days", result["horizon_days"])
    if isinstance(raw_days, (str, int, float)):
        raw_days = [raw_days]
    if not isinstance(raw_days, list) or not raw_days:
        raise ValueError("research_preferences.horizon_days 必须是非空数组")
    horizon_days: list[int] = []
    for item in raw_days:
        try:
            day = int(item)
        except (TypeError, ValueError) as exc:
            raise ValueError("research_preferences.horizon_days 必须只包含整数") from exc
        if day not in ALLOWED_HORIZON_DAYS:
            raise ValueError(f"research_preferences.horizon_days 不支持：{day}")
        if day not in horizon_days:
            horizon_days.append(day)
    result["horizon_days"] = sorted(horizon_days)

    raw_factors = source.get("focus_factors", result["focus_factors"])
    if isinstance(raw_factors, str):
        raw_factors = [raw_factors]
    if not isinstance(raw_factors, list) or not raw_factors:
        raise ValueError("research_preferences.focus_factors 必须是非空数组")
    focus_factors: list[str] = []
    for item in raw_factors:
        factor = _text(item)
        if factor not in ALLOWED_FOCUS_FACTORS:
            raise ValueError(f"research_preferences.focus_factors 不支持：{factor}")
        if factor not in focus_factors:
            focus_factors.append(factor)
    result["focus_factors"] = focus_factors
    return result


def normalize_creation_origin(origin_type: str | None, source_candidate_id: str | None = None) -> dict[str, Any]:
    normalized_type = _text(origin_type) or "direct_creation"
    if normalized_type not in CREATION_ORIGIN_TYPES:
        raise ValueError(f"创建来源不支持：{normalized_type}")
    candidate_id = _text(source_candidate_id)
    if normalized_type == "reverse_discovery" and not candidate_id:
        raise ValueError("反向发现创建必须提供 source_candidate_id")
    if normalized_type == "direct_creation" and candidate_id:
        raise ValueError("主动创建不能携带 source_candidate_id")
    return {"type": normalized_type, **({"candidate_id": candidate_id} if candidate_id else {})}


def _candidate_source_facts(candidate_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    from app.market_discovery.candidates import get_candidate_draft

    candidate = get_candidate_draft(candidate_id)
    if not isinstance(candidate, dict):
        raise ValueError(f"反向候选不存在：{candidate_id}")
    if _text(candidate.get("status")) != "approved":
        raise ValueError("反向候选必须先通过治理，才能进入领域创建")
    payload = candidate.get("candidate") if isinstance(candidate.get("candidate"), dict) else {}
    evidence = candidate.get("evidence") if isinstance(candidate.get("evidence"), dict) else {}
    source_facts = {
        "candidate_id": _text(candidate.get("candidate_id")),
        "candidate_name": _text(candidate.get("candidate_name")) or _text(payload.get("candidate_name")),
        "trigger_date": _text(candidate.get("trigger_date"))[:10],
        "source_snapshot_ids": list(candidate.get("source_snapshot_ids") or []),
        "source_sector_ids": [
            _text(item.get("sector_code") or item.get("sector_id"))
            for item in (payload.get("source_sectors") or [])
            if isinstance(item, dict) and _text(item.get("sector_code") or item.get("sector_id"))
        ],
        "universe_scope_id": _text(payload.get("universe_scope_id")),
        "candidate_score": candidate.get("candidate_score"),
        "diffusion_score": candidate.get("diffusion_score"),
        "future_data_used": bool(candidate.get("future_data_used") or payload.get("future_data_used")),
        "source_refs": list(evidence.get("source_refs") or []),
    }
    try:
        source_facts["trigger_date"] = date.fromisoformat(source_facts["trigger_date"]).isoformat()
    except ValueError as exc:
        raise ValueError("反向候选缺少合法 trigger_date") from exc
    return candidate, source_facts


def build_creation_context(
    *,
    origin_type: str | None = None,
    source_candidate_id: str | None = None,
    preferences: dict[str, Any] | None = None,
) -> dict[str, Any]:
    origin = normalize_creation_origin(origin_type, source_candidate_id)
    normalized_preferences = normalize_research_preferences(preferences)
    source_facts: dict[str, Any] = {}
    if origin["type"] == "reverse_discovery":
        _, source_facts = _candidate_source_facts(origin["candidate_id"])
        origin = {
            "type": "reverse_discovery",
            "candidate_id": origin["candidate_id"],
            "trigger_date": source_facts["trigger_date"],
            "source_snapshot_ids": list(source_facts["source_snapshot_ids"]),
        }
    return {
        "mode": "reverse_discovery" if origin["type"] == "reverse_discovery" else "direct",
        "origin": origin,
        "source_facts": source_facts,
        "research_preferences": normalized_preferences,
    }


def apply_creation_metadata(domain_yaml: str, context: dict[str, Any] | None) -> str:
    """Apply trusted creation metadata before the existing config validator runs."""
    if not context:
        return domain_yaml
    import yaml

    try:
        parsed = yaml.safe_load(domain_yaml) or {}
    except yaml.YAMLError:
        return domain_yaml
    if not isinstance(parsed, dict):
        return domain_yaml
    preferences = context.get("research_preferences")
    if isinstance(preferences, dict):
        parsed["research_preferences"] = preferences
    origin = context.get("origin")
    if isinstance(origin, dict):
        normalized_origin = dict(origin)
        snapshot_ids = normalized_origin.get("source_snapshot_ids")
        if isinstance(snapshot_ids, str):
            try:
                normalized_origin["source_snapshot_ids"] = json.loads(snapshot_ids)
            except json.JSONDecodeError:
                normalized_origin["source_snapshot_ids"] = []
        parsed["origin"] = normalized_origin
    return yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False)


def build_prompt_context(context: dict[str, Any] | None) -> str:
    if not context:
        return ""
    return json.dumps(
        {
            "mode": context.get("mode"),
            "origin": context.get("origin") or {},
            "research_preferences": context.get("research_preferences") or {},
            "source_facts": context.get("source_facts") or {},
        },
        ensure_ascii=False,
        indent=2,
        default=str,
    )


__all__ = [
    "ALLOWED_FOCUS_FACTORS",
    "ALLOWED_HORIZON_DAYS",
    "DEFAULT_RESEARCH_PREFERENCES",
    "build_creation_context",
    "build_prompt_context",
    "apply_creation_metadata",
    "normalize_creation_origin",
    "normalize_research_preferences",
]
