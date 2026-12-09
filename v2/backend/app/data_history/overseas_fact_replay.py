"""Read-only historical cutoff audit for overseas facts."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.overseas_fact_linkage import LINKAGE_VERSION
from app.data_history.overseas_fact_metrics import METRIC_VERSION
from app.db.connection import get_conn, init_db


REPLAY_READINESS_VERSION = "overseas_fact_replay_readiness_v1"


def _date_text(value: Any) -> str:
    raw = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def _window(start_date: Any, end_date: Any) -> tuple[str, str]:
    start = _date_text(start_date)
    end = _date_text(end_date)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    return start, end


def inspect_overseas_fact_replay_readiness(
    start_date: str,
    end_date: str,
    *,
    as_of_date: str,
) -> dict[str, Any]:
    """Verify that overseas metrics and links are cut off at ``as_of_date``."""
    start, end = _window(start_date, end_date)
    cutoff = _date_text(as_of_date)
    if cutoff < start:
        raise ValueError("as_of_date must be on or after start_date")

    init_db()
    conn = get_conn()
    try:
        metric_window = conn.execute(
            """
            SELECT trade_date, series_id
            FROM overseas_fact_derived_daily_v2
            WHERE trade_date>=? AND trade_date<=? AND metric_version=?
            ORDER BY trade_date, series_id
            """,
            (start, end, METRIC_VERSION),
        ).fetchall()
        metric_visible = [row for row in metric_window if str(row["trade_date"]) <= cutoff]
        link_window = conn.execute(
            """
            SELECT trade_date, series_id, target_type, target_id
            FROM overseas_fact_context_link_v2
            WHERE trade_date>=? AND trade_date<=? AND metric_version=?
            ORDER BY trade_date, series_id, target_id
            """,
            (start, end, METRIC_VERSION),
        ).fetchall()
        link_visible = [row for row in link_window if str(row["trade_date"]) <= cutoff]
    finally:
        conn.close()

    metric_future_excluded = len(metric_window) - len(metric_visible)
    link_future_excluded = len(link_window) - len(link_visible)
    blocking_reasons: list[str] = []
    if not metric_visible:
        blocking_reasons.append("overseas_fact_metrics_missing_before_cutoff")

    visible_series = sorted({str(row["series_id"]) for row in metric_visible})
    visible_targets = sorted({
        f"{row['target_type']}:{row['target_id']}"
        for row in link_visible
    })
    return {
        "readiness_version": REPLAY_READINESS_VERSION,
        "metric_version": METRIC_VERSION,
        "linkage_version": LINKAGE_VERSION,
        "start_date": start,
        "end_date": end,
        "as_of_date": cutoff,
        "status": "blocked" if blocking_reasons else "passed",
        "quality_state": "cutoff_verified" if not blocking_reasons else "missing_before_cutoff",
        "cutoff_applied": True,
        "future_rows_returned": 0,
        "metric_rows_in_window": len(metric_window),
        "metric_rows_visible": len(metric_visible),
        "metric_rows_excluded_future": metric_future_excluded,
        "link_rows_in_window": len(link_window),
        "link_rows_visible": len(link_visible),
        "link_rows_excluded_future": link_future_excluded,
        "latest_visible_metric_date": str(metric_visible[-1]["trade_date"]) if metric_visible else None,
        "latest_visible_link_date": str(link_visible[-1]["trade_date"]) if link_visible else None,
        "visible_series": visible_series,
        "visible_targets": visible_targets,
        "blocking_reasons": blocking_reasons,
        "consumption_policy": "audit_only_not_consumed_by_scores_or_daily_closeout",
    }


__all__ = ["REPLAY_READINESS_VERSION", "inspect_overseas_fact_replay_readiness"]
