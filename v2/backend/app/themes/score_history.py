from __future__ import annotations

import math
from typing import Any


THEME_SCORE_HISTORY_VIEW_VERSION = "theme_score_history_view_v1"
THEME_SCORE_QUADRANT_THRESHOLD = 60.0


def _score_value(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, "", "-"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed < 0 or parsed > 100:
        return None
    return parsed


def _component_score(components: Any, key: str) -> float | None:
    if not isinstance(components, dict):
        return None
    component = components.get(key)
    if not isinstance(component, dict):
        return None
    return _score_value(component.get("total_score"))


def _quadrant(industrial_logic: float | None, market_confirmation: float | None) -> dict[str, Any]:
    threshold = THEME_SCORE_QUADRANT_THRESHOLD
    if industrial_logic is None or market_confirmation is None:
        key = "insufficient_data"
        label = "数据不足"
    elif industrial_logic >= threshold and market_confirmation >= threshold:
        key = "confirmed_mainline"
        label = "双高：主线确认"
    elif industrial_logic >= threshold:
        key = "logic_ahead"
        label = "产业领先：等待市场确认"
    elif market_confirmation >= threshold:
        key = "market_ahead"
        label = "市场先行：核验产业逻辑"
    else:
        key = "weak"
        label = "双低：暂不优先"
    return {
        "key": key,
        "label": label,
        "threshold": threshold,
        "industrial_logic_score": industrial_logic,
        "market_confirmation_score": market_confirmation,
    }


def normalize_theme_score_history_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Expose chart axes and quadrant without changing persisted snapshot data."""
    score = snapshot.get("score") if isinstance(snapshot.get("score"), dict) else {}
    industrial_logic = _component_score(score.get("components"), "industrial_logic")
    market_confirmation = _component_score(score.get("components"), "market_confirmation")
    mainline = _score_value(snapshot.get("total_score"))
    quality_status = "passed" if industrial_logic is not None and market_confirmation is not None else "partial"
    return {
        **snapshot,
        "history_view_version": THEME_SCORE_HISTORY_VIEW_VERSION,
        "score_axes": {
            "mainline": {"score": mainline, "available": mainline is not None},
            "industrial_logic": {"score": industrial_logic, "available": industrial_logic is not None},
            "market_confirmation": {"score": market_confirmation, "available": market_confirmation is not None},
        },
        "quadrant": _quadrant(industrial_logic, market_confirmation),
        "history_quality_status": quality_status,
    }


__all__ = [
    "THEME_SCORE_HISTORY_VIEW_VERSION",
    "THEME_SCORE_QUADRANT_THRESHOLD",
    "normalize_theme_score_history_snapshot",
]
