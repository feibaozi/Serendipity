"""Deterministic, auditable metrics derived from overseas fact observations."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from statistics import mean
from typing import Any

from app.db.connection import get_conn, init_db
from app.data_history.overseas_facts import (
    COMMODITY_SERIES,
    MACRO_SERIES,
    SERIES_CATALOG,
    _date_text,
    _window,
)


DERIVED_SOURCE_ID = "derived/overseas_fact_metrics_v1"
METRIC_VERSION = "overseas_fact_metrics_v1"
LOOKBACK_DAYS = 180
PERCENTILE_WINDOW = 60


def _pct_change(current: float, previous: float | None) -> float | None:
    if previous in (None, 0):
        return None
    return round((current / previous - 1) * 100, 6)


def _normalise_observations(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    indexed: dict[tuple[str, str], dict[str, Any]] = {}
    for item in observations:
        trade_date = _date_text(item.get("trade_date") or item.get("date"))
        value = float(item["value"])
        source_id = str(item.get("source_id") or "")
        if not source_id:
            raise ValueError("overseas metric observation requires source_id")
        indexed[(trade_date, source_id)] = {
            "trade_date": trade_date,
            "series_id": str(item["series_id"]),
            "series_name": str(item.get("series_name") or item["series_id"]),
            "source_id": source_id,
            "value": value,
        }
    return [indexed[key] for key in sorted(indexed)]


def calculate_overseas_metrics(
    observations: list[dict[str, Any]],
    *,
    start_date: str,
    end_date: str,
    moving_window_short: int = 5,
    moving_window_long: int = 20,
    percentile_window: int = PERCENTILE_WINDOW,
) -> list[dict[str, Any]]:
    """Calculate metrics using observation order, never calendar-day padding."""
    start, end = _window(start_date, end_date)
    if moving_window_short < 2 or moving_window_long < moving_window_short:
        raise ValueError("moving windows are invalid")
    if percentile_window < moving_window_long:
        raise ValueError("percentile window must cover the long moving window")
    rows = _normalise_observations(observations)
    result: list[dict[str, Any]] = []
    for index, item in enumerate(rows):
        if not start <= item["trade_date"] <= end:
            continue
        history = rows[: index + 1]
        values = [float(row["value"]) for row in history]
        short_values = values[-moving_window_short:]
        long_values = values[-moving_window_long:]
        percentile_values = values[-percentile_window:]
        change_1d = _pct_change(item["value"], values[-2] if len(values) >= 2 else None)
        change_5d = _pct_change(item["value"], values[-moving_window_short - 1] if len(values) > moving_window_short else None)
        moving_avg_5 = round(mean(short_values), 6) if len(short_values) == moving_window_short else None
        moving_avg_20 = round(mean(long_values), 6) if len(long_values) == moving_window_long else None
        percentile_60 = round(sum(value <= item["value"] for value in percentile_values) / len(percentile_values) * 100, 6) if percentile_values else None
        if moving_avg_5 is None or moving_avg_20 is None or change_5d is None:
            trend_label = "insufficient_history"
            quality_status = "partial"
        elif moving_avg_5 > moving_avg_20 and change_5d > 0:
            trend_label = "uptrend"
            quality_status = "passed"
        elif moving_avg_5 < moving_avg_20 and change_5d < 0:
            trend_label = "downtrend"
            quality_status = "passed"
        else:
            trend_label = "range"
            quality_status = "passed"
        result.append({
            "trade_date": item["trade_date"],
            "series_id": item["series_id"],
            "series_name": item["series_name"],
            "source_id": item["source_id"],
            "derived_source_id": DERIVED_SOURCE_ID,
            "base_value": item["value"],
            "change_1d_pct": change_1d,
            "change_5d_pct": change_5d,
            "moving_avg_5": moving_avg_5,
            "moving_avg_20": moving_avg_20,
            "percentile_60": percentile_60,
            "trend_label": trend_label,
            "lookback_observation_count": len(percentile_values),
            "metric_version": METRIC_VERSION,
            "quality_status": quality_status,
            "calculation": {
                "input_date_count": len(percentile_values),
                "input_start_date": history[-len(percentile_values)]["trade_date"] if percentile_values else None,
                "input_end_date": history[-1]["trade_date"] if history else None,
                "observation_calendar": "source_observed",
                "moving_window_short": moving_window_short,
                "moving_window_long": moving_window_long,
                "percentile_window": percentile_window,
            },
        })
    return result


def _load_observations(start_date: str, end_date: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT trade_date, series_id, series_name, source_id, close AS value
            FROM overseas_commodity_daily_v2
            WHERE trade_date>=? AND trade_date<=? AND close IS NOT NULL
            UNION ALL
            SELECT trade_date, series_id, series_name, source_id, value
            FROM macro_series_daily_v2
            WHERE trade_date>=? AND trade_date<=? AND value IS NOT NULL
            ORDER BY series_id, source_id, trade_date
            """,
            (start_date, end_date, start_date, end_date),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _calculated_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def materialize_overseas_fact_metrics(
    start_date: str,
    end_date: str,
    *,
    lookback_days: int = LOOKBACK_DAYS,
) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    if lookback_days < 0 or lookback_days > 3650:
        raise ValueError("lookback_days must be between 0 and 3650")
    lookback_start = (date.fromisoformat(start) - timedelta(days=lookback_days)).isoformat()
    observations = _load_observations(lookback_start, end)
    by_series: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for observation in observations:
        by_series.setdefault((str(observation["series_id"]), str(observation["source_id"])), []).append(observation)
    derived_rows: list[dict[str, Any]] = []
    for series_observations in by_series.values():
        derived_rows.extend(calculate_overseas_metrics(series_observations, start_date=start, end_date=end))
    if not derived_rows:
        return {
            "start_date": start,
            "end_date": end,
            "lookback_start_date": lookback_start,
            "metric_version": METRIC_VERSION,
            "status": "blocked",
            "quality_state": "no_source_observations",
            "rows_written": 0,
            "series_count": 0,
            "writes_performed": False,
        }
    calculated_at = _calculated_at()
    payload = [
        {
            **row,
            "calculated_at": calculated_at,
            "calculation_json": json.dumps(row.pop("calculation"), ensure_ascii=False, sort_keys=True),
        }
        for row in derived_rows
    ]
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO overseas_fact_derived_daily_v2
            (trade_date,series_id,series_name,source_id,derived_source_id,base_value,
             change_1d_pct,change_5d_pct,moving_avg_5,moving_avg_20,percentile_60,
             trend_label,lookback_observation_count,metric_version,quality_status,
             calculated_at,calculation_json)
            VALUES
            (:trade_date,:series_id,:series_name,:source_id,:derived_source_id,:base_value,
             :change_1d_pct,:change_5d_pct,:moving_avg_5,:moving_avg_20,:percentile_60,
             :trend_label,:lookback_observation_count,:metric_version,:quality_status,
             :calculated_at,:calculation_json)
            ON CONFLICT(trade_date,series_id,source_id,metric_version) DO UPDATE SET
              series_name=excluded.series_name,derived_source_id=excluded.derived_source_id,
              base_value=excluded.base_value,change_1d_pct=excluded.change_1d_pct,
              change_5d_pct=excluded.change_5d_pct,moving_avg_5=excluded.moving_avg_5,
              moving_avg_20=excluded.moving_avg_20,percentile_60=excluded.percentile_60,
              trend_label=excluded.trend_label,lookback_observation_count=excluded.lookback_observation_count,
              quality_status=excluded.quality_status,calculated_at=excluded.calculated_at,
              calculation_json=excluded.calculation_json
            """,
            payload,
        )
        conn.commit()
    finally:
        conn.close()
    partial_count = sum(1 for row in derived_rows if row["quality_status"] != "passed")
    return {
        "start_date": start,
        "end_date": end,
        "lookback_start_date": lookback_start,
        "metric_version": METRIC_VERSION,
        "status": "partial" if partial_count else "passed",
        "quality_state": "insufficient_history" if partial_count else "passed",
        "rows_written": len(derived_rows),
        "partial_rows": partial_count,
        "series_count": len({row["series_id"] for row in derived_rows}),
        "writes_performed": True,
    }


def get_overseas_fact_metrics(start_date: str, end_date: str, *, series_id: str | None = None) -> dict[str, Any]:
    start, end = _window(start_date, end_date)
    catalog_ids = {item["series_id"] for item in SERIES_CATALOG}
    if series_id and series_id not in catalog_ids:
        raise ValueError(f"Unknown overseas fact series: {series_id}")
    init_db()
    conn = get_conn()
    try:
        if series_id:
            rows = conn.execute(
                "SELECT * FROM overseas_fact_derived_daily_v2 WHERE series_id=? AND trade_date>=? AND trade_date<=? AND metric_version=? ORDER BY trade_date",
                (series_id, start, end, METRIC_VERSION),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM overseas_fact_derived_daily_v2 WHERE trade_date>=? AND trade_date<=? AND metric_version=? ORDER BY series_id,trade_date",
                (start, end, METRIC_VERSION),
            ).fetchall()
    finally:
        conn.close()
    by_series: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        item = dict(row)
        try:
            item["calculation"] = json.loads(item.pop("calculation_json") or "{}")
        except json.JSONDecodeError:
            item["calculation"] = {}
            item.pop("calculation_json", None)
        by_series.setdefault(str(item["series_id"]), []).append(item)
    series_ids = [series_id] if series_id else sorted(by_series)
    return {
        "start_date": start,
        "end_date": end,
        "metric_version": METRIC_VERSION,
        "status": "passed" if by_series else "blocked",
        "row_count": len(rows),
        "by_series": {item_series: by_series.get(item_series, []) for item_series in series_ids},
    }


__all__ = [
    "DERIVED_SOURCE_ID",
    "METRIC_VERSION",
    "calculate_overseas_metrics",
    "get_overseas_fact_metrics",
    "materialize_overseas_fact_metrics",
]
