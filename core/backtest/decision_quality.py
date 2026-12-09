"""决策质量评估：衡量推送/忽略动作的后续表现。"""

from __future__ import annotations

import pandas as pd


def _to_number(value):
    if pd.isna(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _accuracy(frame: pd.DataFrame, predicate) -> float | None:
    if frame.empty:
        return None
    correct = sum(1 for _, row in frame.iterrows() if predicate(row))
    return round(correct / len(frame), 3)


def _trend_label(actions_df: pd.DataFrame) -> str:
    closed = actions_df.dropna(subset=["decision_correct"]).copy()
    if len(closed) < 4:
        return "积累中"

    closed = closed.sort_values("date", ascending=False)
    recent = closed.head(min(5, len(closed)))["decision_correct"].astype(float).mean()
    baseline_frame = closed.iloc[5:] if len(closed) > 5 else closed
    baseline = baseline_frame["decision_correct"].astype(float).mean()

    if recent >= baseline + 0.15:
        return "改善中"
    if recent <= baseline - 0.15:
        return "走弱"
    return "稳定"


def evaluate_decision_quality(actions_df: pd.DataFrame, returns_df: pd.DataFrame) -> dict:
    del returns_df
    if actions_df.empty:
        return {
            "promoted_count": 0,
            "promoted_accuracy": None,
            "ignored_count": 0,
            "ignored_accuracy": None,
            "missed_opportunities": 0,
            "total_decisions": 0,
            "trend": "积累中",
        }

    actions_df = actions_df.copy()
    promoted = actions_df[actions_df["action_type"] == "promote_to_module2"]
    ignored = actions_df[actions_df["action_type"] == "ignore"]

    promoted_accuracy = _accuracy(promoted, lambda row: (_to_number(row.get("theme_return_30d")) or 0) > 0)
    ignored_accuracy = _accuracy(ignored, lambda row: (_to_number(row.get("theme_return_30d")) or 0) <= 0.02)
    missed_opportunities = sum(
        1
        for _, row in ignored.iterrows()
        if (_to_number(row.get("theme_return_30d")) or 0) > 0.20
    )

    return {
        "promoted_count": len(promoted),
        "promoted_accuracy": promoted_accuracy,
        "ignored_count": len(ignored),
        "ignored_accuracy": ignored_accuracy,
        "missed_opportunities": int(missed_opportunities),
        "total_decisions": len(actions_df),
        "trend": _trend_label(actions_df),
    }
