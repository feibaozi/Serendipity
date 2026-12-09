"""Find point-in-time historical seed dates from materialized V2 facts.

This module is intentionally read-only. It never invents a missing date or
uses the current theme state; every candidate must be backed by the exact
snapshot date and universe scope supplied by the caller.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, init_db
from app.signals.trade_execution import TRADE_SIGNAL_SCORE_VERSION
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION


HISTORICAL_SEED_VERSION = "historical_seed_v1"
SEED_TYPES = ("first_valid", "confirmation", "lagged")
SETTLEMENT_HORIZONS = (5, 10, 20)
MIN_SETTLEMENT_HORIZON = 20
ACTION_RANK = {
    "candidate": 4,
    "research": 3,
    "focus": 3,
    "track": 2,
    "watch": 1,
}


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "") if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _number(value: Any) -> float | None:
    try:
        if value in (None, "", "-"):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _strict_universe(
    conn: Any,
    *,
    domain_id: str,
    trade_date: str,
    requested_snapshot_id: str | None,
) -> tuple[dict[str, Any] | None, list[str]]:
    if requested_snapshot_id:
        rows = conn.execute(
            "SELECT * FROM market_universe_snapshot_v2 WHERE snapshot_id=?",
            (requested_snapshot_id,),
        ).fetchall()
    else:
        # Historical materialization can intentionally reuse one fixed,
        # verified universe across a date range. Rank candidate scopes by the
        # number of current-version layers they actually cover for this date.
        rows = conn.execute(
            """
            SELECT s.*,
                   (SELECT COUNT(*) FROM theme_score_snapshot_v2 x
                    WHERE x.domain_id=? AND x.snapshot_date=?
                      AND x.universe_snapshot_id=s.snapshot_id
                      AND x.score_version=? AND x.scope_status='resolved') AS score_count,
                   (SELECT COUNT(*) FROM theme_stage_snapshot_v2 x
                    WHERE x.domain_id=? AND x.snapshot_date=?
                      AND x.universe_snapshot_id=s.snapshot_id
                      AND x.stage_version=? AND x.scope_status='resolved') AS stage_count,
                   (SELECT COUNT(*) FROM chain_opportunity_snapshot_v2 x
                    WHERE x.domain_id=? AND x.snapshot_date=?
                      AND x.universe_snapshot_id=s.snapshot_id
                      AND x.score_version=? AND x.scope_status='resolved') AS chain_count,
                   (SELECT COUNT(*) FROM trade_signal_snapshot_v2 x
                    WHERE x.domain_id=? AND x.snapshot_date=?
                      AND x.universe_snapshot_id=s.snapshot_id
                      AND x.score_version=? AND x.scope_status='resolved') AS signal_count
            FROM market_universe_snapshot_v2 s
            WHERE s.status='completed'
              AND s.quality_status='verified'
              AND s.state_quality_status='verified'
            ORDER BY (score_count > 0) + (stage_count > 0) +
                     (chain_count > 0) + (signal_count > 0) DESC,
                     (score_count + stage_count + chain_count + signal_count) DESC,
                     CASE WHEN s.as_of_date=? THEN 0 ELSE 1 END,
                     CASE WHEN s.rule_id='BACKTEST_A' THEN 0 ELSE 1 END,
                     s.as_of_date DESC, s.rule_id, s.snapshot_id
            """,
            (
                domain_id, trade_date, THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
                domain_id, trade_date, THEME_STAGE_VERSION,
                domain_id, trade_date, CHAIN_OPPORTUNITY_SCORE_VERSION,
                domain_id, trade_date, TRADE_SIGNAL_SCORE_VERSION,
                trade_date,
            ),
        ).fetchall()
    if not rows:
        return None, ["universe_snapshot_missing"]
    for row in rows:
        item = dict(row)
        if (
            str(item.get("status") or "").lower() == "completed"
            and str(item.get("quality_status") or "").lower() == "verified"
            and str(item.get("state_quality_status") or "").lower() == "verified"
        ):
            return item, []
    return None, ["universe_snapshot_not_strict"]


def _rows_for_date(conn: Any, *, domain_id: str, trade_date: str, universe_snapshot_id: str) -> dict[str, list[dict[str, Any]]]:
    queries = {
        "theme_score": (
            """
            SELECT * FROM theme_score_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
              AND score_version=? AND scope_status='resolved'
            ORDER BY updated_at DESC
            """,
            (domain_id, trade_date, universe_snapshot_id, THEME_MAINLINE_DYNAMIC_SCORE_VERSION),
        ),
        "theme_stage": (
            """
            SELECT * FROM theme_stage_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
              AND stage_version=? AND scope_status='resolved'
            ORDER BY updated_at DESC
            """,
            (domain_id, trade_date, universe_snapshot_id, THEME_STAGE_VERSION),
        ),
        "chain": (
            """
            SELECT * FROM chain_opportunity_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
              AND score_version=? AND scope_status='resolved'
            ORDER BY updated_at DESC
            """,
            (domain_id, trade_date, universe_snapshot_id, CHAIN_OPPORTUNITY_SCORE_VERSION),
        ),
        "signal": (
            """
            SELECT * FROM trade_signal_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND universe_snapshot_id=?
              AND score_version=? AND scope_status='resolved'
            ORDER BY updated_at DESC
            """,
            (domain_id, trade_date, universe_snapshot_id, TRADE_SIGNAL_SCORE_VERSION),
        ),
    }
    result: dict[str, list[dict[str, Any]]] = {}
    for key, (query, params) in queries.items():
        result[key] = [dict(row) for row in conn.execute(query, params).fetchall()]
    return result


def _latest_by(rows: list[dict[str, Any]], field: str) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = str(row.get(field) or "").strip()
        if key and key not in latest:
            latest[key] = row
    return latest


def _signal_sort_key(row: dict[str, Any]) -> tuple[int, float, str]:
    score = _number(row.get("total_score"))
    return (
        ACTION_RANK.get(str(row.get("action_label") or "").strip().lower(), 0),
        score if score is not None else -1.0,
        str(row.get("stock_code") or ""),
    )


def _select_signals(rows: list[dict[str, Any]], stock_limit: int) -> list[dict[str, Any]]:
    by_stock: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = str(row.get("stock_code") or "").strip()
        if code and code not in by_stock:
            by_stock[code] = row
    return sorted(by_stock.values(), key=_signal_sort_key, reverse=True)[: max(1, min(int(stock_limit), 50))]


def _settlement_readiness(conn: Any, *, trigger_date: str, signals: list[dict[str, Any]]) -> dict[str, Any]:
    future_dates = [
        str(item)[:10]
        for item in get_open_trade_dates(trigger_date, "2099-12-31", market="CN_A_SHARE")
    ]
    targets: dict[str, dict[str, Any]] = {}
    stock_codes = [str(row.get("stock_code") or "") for row in signals]
    for horizon in SETTLEMENT_HORIZONS:
        target_date = future_dates[horizon] if len(future_dates) > horizon else None
        covered_codes: list[str] = []
        benchmark_covered_date_count = 0
        if target_date:
            rows = conn.execute(
                """
                SELECT DISTINCT stock_code FROM stock_daily_v2
                WHERE stock_code IN ({}) AND trade_date>=? AND trade_date<=?
                  AND close IS NOT NULL
                GROUP BY stock_code
                HAVING COUNT(DISTINCT trade_date)>=?
                """.format(",".join("?" for _ in stock_codes) or "NULL"),
                (*stock_codes, trigger_date, target_date, horizon + 1),
            ).fetchall() if stock_codes else []
            covered_codes = [str(row[0]) for row in rows]
            benchmark_covered_date_count = int(conn.execute(
                """
                SELECT COUNT(DISTINCT trade_date) FROM benchmark_daily_v2
                WHERE benchmark_code='000300.SH' AND trade_date>=? AND trade_date<=?
                  AND close IS NOT NULL
                """,
                (trigger_date, target_date),
            ).fetchone()[0] or 0)
        benchmark_ready = bool(target_date and benchmark_covered_date_count >= horizon + 1)
        targets[str(horizon)] = {
            "target_date": target_date,
            "ready": bool(
                target_date
                and len(covered_codes) == len(stock_codes)
                and stock_codes
                and benchmark_ready
            ),
            "covered_stock_count": len(covered_codes),
            "stock_count": len(stock_codes),
            "benchmark_covered_date_count": benchmark_covered_date_count,
            "benchmark_ready": benchmark_ready,
        }
    benchmark_count = conn.execute(
        "SELECT COUNT(DISTINCT trade_date) FROM benchmark_daily_v2 WHERE benchmark_code='000300.SH' AND close IS NOT NULL"
    ).fetchone()[0]
    return {
        "future_trade_date_count": max(0, len(future_dates) - 1),
        "horizons": targets,
        "benchmark_000300_rows": int(benchmark_count or 0),
        "ready_for_all_standard_horizons": all(item["ready"] for item in targets.values()),
    }


def _build_date_candidate(
    conn: Any,
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str | None,
    stock_limit: int,
) -> tuple[list[dict[str, Any]], list[str], str | None]:
    scope, scope_reasons = _strict_universe(
        conn,
        domain_id=domain_id,
        trade_date=trade_date,
        requested_snapshot_id=universe_snapshot_id,
    )
    if not scope:
        return [], scope_reasons, None
    scope_id = str(scope["snapshot_id"])
    rows = _rows_for_date(
        conn,
        domain_id=domain_id,
        trade_date=trade_date,
        universe_snapshot_id=scope_id,
    )
    scores = _latest_by(rows["theme_score"], "theme_id")
    stages = _latest_by(rows["theme_stage"], "theme_id")
    chains = _latest_by(rows["chain"], "node_id")
    signals_by_theme: dict[str, list[dict[str, Any]]] = {}
    for signal in rows["signal"]:
        theme_id = str(signal.get("theme_id") or "").strip()
        if theme_id:
            signals_by_theme.setdefault(theme_id, []).append(signal)

    candidates: list[dict[str, Any]] = []
    incomplete_reasons: set[str] = set()
    for theme_id, score_row in sorted(scores.items()):
        stage_row = stages.get(theme_id)
        chain_row = chains.get(theme_id)
        selected_signals = _select_signals(signals_by_theme.get(theme_id, []), stock_limit)
        reasons: list[str] = []
        if not stage_row:
            reasons.append("theme_stage_missing")
        if not chain_row:
            reasons.append("chain_opportunity_missing_for_theme")
        if not selected_signals:
            reasons.append("trade_signal_missing_for_theme")
        if reasons:
            incomplete_reasons.update(reasons)
            continue
        settlement = _settlement_readiness(
            conn,
            trigger_date=trade_date,
            signals=selected_signals,
        )
        if not settlement.get("horizons", {}).get(str(MIN_SETTLEMENT_HORIZON), {}).get("ready"):
            incomplete_reasons.add("t20_settlement_data_incomplete")
            continue
        score_json = _json(score_row.get("score_json"), {})
        score = _number(score_row.get("total_score"))
        stage_score = _number(stage_row.get("stage_score"))
        chain_score = _number(chain_row.get("total_score"))
        candidates.append({
            "theme_id": theme_id,
            "theme_name": score_row.get("theme_name") or theme_id,
            "trade_date": trade_date,
            "universe_snapshot_id": scope_id,
            "universe_snapshot_as_of_date": scope.get("as_of_date"),
            "universe_scope_date_relation": "same_date" if str(scope.get("as_of_date") or "")[:10] == trade_date else "fixed_scope",
            "scope_status": "resolved",
            "theme_score": score,
            "theme_rating": score_row.get("rating"),
            "stage_label": stage_row.get("stage_label"),
            "stage_score": stage_score,
            "chain_node_id": str(chain_row.get("node_id") or theme_id),
            "chain_node_name": chain_row.get("node_name") or theme_id,
            "chain_score": chain_score,
            "signal_count": len(signals_by_theme.get(theme_id, [])),
            "selected_signals": [
                {
                    "stock_code": str(signal.get("stock_code") or ""),
                    "stock_name": signal.get("stock_name"),
                    "action_label": signal.get("action_label"),
                    "total_score": _number(signal.get("total_score")),
                    "snapshot_id": signal.get("snapshot_id"),
                    "chain_node_id": signal.get("chain_node_id"),
                    "quality_status": _json(signal.get("source_quality_json"), {}).get("quality_status")
                    or _json(signal.get("score_json"), {}).get("quality_status"),
                }
                for signal in selected_signals
            ],
            "settlement": settlement,
            "source_snapshot_ids": {
                "theme_score": score_row.get("snapshot_id"),
                "theme_stage": stage_row.get("stage_snapshot_id"),
                "chain_opportunity": chain_row.get("snapshot_id"),
                "trade_signal": [signal.get("snapshot_id") for signal in selected_signals],
            },
            "score_evidence": {
                "theme_score_json": score_json,
                "stage_features": _json(stage_row.get("features_json"), {}),
                "chain_score_json": _json(chain_row.get("score_json"), {}),
            },
        })
    if not candidates:
        reasons = sorted(incomplete_reasons) or ["historical_seed_layer_coverage_incomplete"]
        return [], reasons, scope_id
    return candidates, [], scope_id


def list_historical_seed_candidates(
    *,
    domain_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    universe_snapshot_id: str | None = None,
    stock_limit: int = 5,
    limit: int = 200,
) -> dict[str, Any]:
    """Return one candidate per theme, with deterministic date choices."""
    domain = str(domain_id or "").strip()
    if not domain:
        raise ValueError("domain_id is required")
    init_db()
    conn = get_conn()
    try:
        bounds = conn.execute(
            """
            SELECT MIN(snapshot_date) AS min_date, MAX(snapshot_date) AS max_date
            FROM theme_score_snapshot_v2
            WHERE domain_id=? AND score_version=? AND scope_status='resolved'
            """,
            (domain, THEME_MAINLINE_DYNAMIC_SCORE_VERSION),
        ).fetchone()
    finally:
        conn.close()
    inferred_start = bounds["min_date"] if bounds and bounds["min_date"] else None
    inferred_end = bounds["max_date"] if bounds and bounds["max_date"] else None
    if not start_date and not inferred_start:
        raise ValueError("该领域没有可用的历史题材评分快照")
    start = _parse_date(start_date or inferred_start, "start_date")
    end = _parse_date(end_date or inferred_end or start, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date")
    trade_dates = [str(item)[:10] for item in get_open_trade_dates(start, end, market="CN_A_SHARE")]
    conn = get_conn()
    try:
        observed_theme_ids = {
            str(row[0])
            for row in conn.execute(
                """
                SELECT DISTINCT theme_id FROM theme_score_snapshot_v2
                WHERE domain_id=? AND score_version=? AND scope_status='resolved'
                """,
                (domain, THEME_MAINLINE_DYNAMIC_SCORE_VERSION),
            ).fetchall()
            if str(row[0] or "").strip()
        }
        by_theme: dict[str, list[dict[str, Any]]] = {}
        excluded_dates: list[dict[str, Any]] = []
        scope_by_date: dict[str, str] = {}
        for trade_date in trade_dates:
            date_candidates, reasons, scope_id = _build_date_candidate(
                conn,
                domain_id=domain,
                trade_date=trade_date,
                universe_snapshot_id=universe_snapshot_id,
                stock_limit=stock_limit,
            )
            if scope_id:
                scope_by_date[trade_date] = scope_id
            if reasons:
                excluded_dates.append({"trade_date": trade_date, "reasons": reasons, "universe_snapshot_id": scope_id})
            for item in date_candidates:
                by_theme.setdefault(str(item["theme_id"]), []).append(item)

        candidates: list[dict[str, Any]] = []
        for theme_id, points in sorted(by_theme.items()):
            points.sort(key=lambda item: str(item["trade_date"]))
            primary = points[0]
            confirmation = points[1] if len(points) >= 2 else None
            lagged = points[2] if len(points) >= 3 else None
            options = []
            for seed_type, point in (("first_valid", primary), ("confirmation", confirmation), ("lagged", lagged)):
                if not point:
                    continue
                options.append({
                    "seed_type": seed_type,
                    "trigger_date": point["trade_date"],
                    "label": {
                        "first_valid": "首个完整信号日",
                        "confirmation": "后续确认日",
                        "lagged": "滞后识别日",
                    }[seed_type],
                    "settlement": point.get("settlement") or {},
                })
            candidates.append({
                "candidate_id": f"seed_{domain}_{theme_id}",
                "domain_id": domain,
                "theme_id": theme_id,
                "theme_name": primary["theme_name"],
                "primary_date": primary["trade_date"],
                "confirmation_date": confirmation["trade_date"] if confirmation else None,
                "lagged_date": lagged["trade_date"] if lagged else None,
                "valid_date_count": len(points),
                "valid_dates": points,
                "seed_options": options,
                "source_mode": "historical_materialized_snapshots",
                "future_data_used": False,
            })
        candidates = candidates[: max(1, min(int(limit), 200))]
        themes_with_candidates = len(candidates)
        candidate_theme_ids = {str(item["theme_id"]) for item in candidates}
        return {
            "ok": True,
            "data": {
                "candidate_version": HISTORICAL_SEED_VERSION,
                "domain_id": domain,
                "start_date": start,
                "end_date": end,
                "universe_snapshot_id": universe_snapshot_id,
                "scope_policy": "explicit_fixed_scope" if universe_snapshot_id else "best_verified_scope_per_date",
                "source_mode": "historical_materialized_snapshots",
                "future_data_used": False,
                "writes_performed": False,
                "expected_trade_date_count": len(trade_dates),
                "scanned_trade_date_count": len(trade_dates),
                "eligible_date_count": len({point["trade_date"] for values in by_theme.values() for point in values}),
                "candidate_count": themes_with_candidates,
                "themes_with_candidates": themes_with_candidates,
                "themes_without_candidates": len(observed_theme_ids - candidate_theme_ids),
                "scope_by_date": scope_by_date,
                "excluded_dates": excluded_dates,
                "candidates": candidates,
            },
            "error": None,
        }
    finally:
        conn.close()


def get_historical_seed_selection(
    *,
    domain_id: str,
    theme_id: str,
    trigger_date: str,
    universe_snapshot_id: str,
    stock_limit: int = 5,
) -> dict[str, Any]:
    """Validate and load one exact point for event creation."""
    domain = str(domain_id or "").strip()
    theme = str(theme_id or "").strip()
    trade_date = _parse_date(trigger_date, "trigger_date")
    scope_id = str(universe_snapshot_id or "").strip()
    if not domain or not theme or not scope_id:
        return {"ok": False, "data": None, "error": "domain_id, theme_id and universe_snapshot_id are required"}
    init_db()
    conn = get_conn()
    try:
        points, reasons, resolved_scope_id = _build_date_candidate(
            conn,
            domain_id=domain,
            trade_date=trade_date,
            universe_snapshot_id=scope_id,
            stock_limit=stock_limit,
        )
        point = next((item for item in points if str(item["theme_id"]) == theme), None)
        if not point:
            return {
                "ok": False,
                "data": None,
                "error": "Historical seed point is not complete for the exact date and universe scope: "
                + ", ".join(reasons or ["theme_not_found"]),
            }
        point["settlement"] = _settlement_readiness(
            conn,
            trigger_date=trade_date,
            signals=point["selected_signals"],
        )
        return {
            "ok": True,
            "data": {
                "candidate_version": HISTORICAL_SEED_VERSION,
                "domain_id": domain,
                "theme_id": theme,
                "trigger_date": trade_date,
                "universe_snapshot_id": resolved_scope_id,
                "scope_status": "resolved",
                "source_mode": "historical_materialized_snapshots",
                "future_data_used": False,
                "point": point,
            },
            "error": None,
        }
    finally:
        conn.close()


__all__ = [
    "HISTORICAL_SEED_VERSION",
    "MIN_SETTLEMENT_HORIZON",
    "SEED_TYPES",
    "get_historical_seed_selection",
    "list_historical_seed_candidates",
]
