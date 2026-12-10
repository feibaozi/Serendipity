from __future__ import annotations

import json
from collections import Counter
from datetime import date
from statistics import median
from typing import Any

from app.backtests.benchmark import DEFAULT_BENCHMARK_CODE, list_benchmark_daily_records
from app.db.connection import get_conn, init_db
from app.market_discovery.anomaly import DEFAULT_PROFILE_ID, PROFILE_WEIGHTS
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    resolve_business_sector_source,
)
from app.research.statistical_inference import build_research_statistical_inference
from app.signals.action_review import _date10, _number, _review_horizon


REVERSE_DISCOVERY_EVALUATION_RULE_VERSION = "reverse_discovery_evaluation_rule_v1"
DEFAULT_EVALUATION_HORIZONS = (5, 10, 20)
DEFAULT_MIN_SIGNAL_SCORE = 55.0
DEFAULT_COMPARISON_PROFILE_IDS = (
    "market_confirmation",
    "capital_driven",
    "industrial_spread",
    "conservative",
)
DEFAULT_COMPARISON_THRESHOLDS = (45.0, 55.0, 65.0)
STRICT_QUALITY_STATUSES = {"verified", "passed"}
STRICT_INTERVAL_QUALITY_STATUSES = {"verified", "passed", "reviewed"}


def _normalize_date(value: Any, field_name: str) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback
    return parsed


def _quality_rank(value: Any) -> int:
    return {"verified": 0, "passed": 1}.get(str(value or "").lower(), 99)


def _load_snapshots(
    *,
    start_date: str,
    end_date: str,
    sector_type: str,
    profile_id: str,
    min_signal_score: float,
    limit: int,
    sector_source_id: str | None = None,
) -> list[dict[str, Any]]:
    sector_source_id = resolve_business_sector_source(sector_source_id)
    clauses = [
        "s.trade_date>=?",
        "s.trade_date<=?",
        "s.profile_id=?",
        "s.future_data_used=0",
        "s.quality_status!='blocked'",
        "(s.anomaly_score>=? OR s.capital_score>=?)",
    ]
    scoped_universe_snapshot_id = f"market_all_v1:{CHOICE_SECTOR_SOURCE_ID}"
    clauses.append("s.universe_snapshot_id=?")
    params: list[Any] = [start_date, end_date, profile_id, min_signal_score, min_signal_score, scoped_universe_snapshot_id]
    if sector_type != "all":
        clauses.append("s.sector_type=?")
        params.append(sector_type)
    safe_limit = max(1, min(int(limit), 2000))
    init_db()
    conn = get_conn()
    try:
        has_choice_registry = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_registry_v2'"
            ).fetchone()
        )
        if has_choice_registry:
            rows = conn.execute(
                f"""
                SELECT s.*, COALESCE(NULLIF(s.sector_name, ''), r.canonical_name) AS resolved_sector_name
                FROM sector_anomaly_snapshot_v2 s
                LEFT JOIN choice_sector_registry_v2 r
                  ON r.source_id=? AND r.sector_type=s.sector_type AND r.sector_code=s.sector_code
                WHERE {' AND '.join(clauses)}
                ORDER BY s.trade_date ASC, COALESCE(s.anomaly_score, s.capital_score) DESC,
                         s.sector_type, s.sector_code
                LIMIT ?
                """,
                [CHOICE_SECTOR_SOURCE_ID, *params, safe_limit],
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT s.*, s.sector_name AS resolved_sector_name
                FROM sector_anomaly_snapshot_v2 s
                WHERE {' AND '.join(clauses)}
                ORDER BY s.trade_date ASC, COALESCE(s.anomaly_score, s.capital_score) DESC,
                         s.sector_type, s.sector_code
                LIMIT ?
                """,
                [*params, safe_limit],
            ).fetchall()
    finally:
        conn.close()

    snapshots: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["sector_name"] = item.get("resolved_sector_name") or item.get("sector_name") or item.get("sector_code")
        item.pop("resolved_sector_name", None)
        item["components"] = _json_load(item.pop("components_json", "{}"), {})
        item["evidence"] = _json_load(item.pop("evidence_json", "{}"), {})
        item["missing_items"] = _json_load(item.pop("missing_items_json", "[]"), [])
        item["future_data_used"] = bool(item.get("future_data_used"))
        snapshots.append(item)
    return snapshots


def _load_sector_members(
    conn: Any,
    sector_id: str,
    as_of_date: str,
    sector_source_id: str | None = None,
) -> list[str]:
    resolve_business_sector_source(sector_source_id)
    rows = conn.execute(
        """
        SELECT stock_code
        FROM choice_sector_membership_v2
        WHERE sector_id=? AND as_of_date=? AND is_member=1
          AND source_id=?
          AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
        """,
        (sector_id, as_of_date, CHOICE_SECTOR_SOURCE_ID),
    ).fetchall()
    return sorted({
        str(row["stock_code"]).strip()
        for row in rows
        if str(row["stock_code"] or "").strip()
    })


def _load_daily_rows(conn: Any, stock_codes: list[str], start_date: str) -> dict[str, list[dict[str, Any]]]:
    selected: dict[tuple[str, str], dict[str, Any]] = {}
    normalized_codes = sorted({str(code).strip() for code in stock_codes if str(code).strip()})
    for offset in range(0, len(normalized_codes), 800):
        chunk = normalized_codes[offset:offset + 800]
        placeholders = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"""
            SELECT * FROM stock_daily_v2
            WHERE stock_code IN ({placeholders}) AND trade_date>=?
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
            ORDER BY stock_code, trade_date, fetched_at DESC, source_id ASC
            """,
            [*chunk, start_date],
        ).fetchall()
        for row in rows:
            item = dict(row)
            code = str(item.get("stock_code") or "").strip()
            trade_date = _date10(item.get("trade_date"))
            if not code or not trade_date:
                continue
            if _number(item.get("open")) is None and _number(item.get("close")) is None:
                continue
            key = (code, trade_date)
            current = selected.get(key)
            if current is None:
                selected[key] = {**item, "trade_date": trade_date}
                continue
            if (
                _quality_rank(item.get("quality_status")) < _quality_rank(current.get("quality_status"))
                or (
                    _quality_rank(item.get("quality_status")) == _quality_rank(current.get("quality_status"))
                    and str(item.get("fetched_at") or "") > str(current.get("fetched_at") or "")
                )
            ):
                selected[key] = {**item, "trade_date": trade_date}
    result: dict[str, list[dict[str, Any]]] = {}
    for (code, _), row in selected.items():
        result.setdefault(code, []).append(row)
    for rows in result.values():
        rows.sort(key=lambda item: str(item.get("trade_date") or ""))
    return result


def _portfolio_drawdown(member_rows: dict[str, list[dict[str, Any]]], member_reviews: list[dict[str, Any]]) -> float | None:
    valid = {
        str(review.get("stock_code") or ""): review
        for review in member_reviews
        if review.get("status") == "settled"
        and _number(review.get("entry_price")) is not None
        and _number(review.get("exit_price")) is not None
    }
    if not valid:
        return None
    daily_values: dict[str, list[float]] = {}
    for code, review in valid.items():
        entry_date = str(review.get("entry_trade_date") or "")
        exit_date = str(review.get("exit_trade_date") or "")
        entry_price = _number(review.get("entry_price"))
        if not entry_date or not exit_date or not entry_price or entry_price <= 0:
            continue
        prices = {
            _date10(row.get("trade_date")): _number(row.get("close"))
            for row in member_rows.get(code, [])
            if entry_date <= _date10(row.get("trade_date")) <= exit_date
        }
        for trade_date, close in sorted(prices.items()):
            if close is not None and close > 0:
                daily_values.setdefault(trade_date, []).append(float(close) / entry_price)
    points = [sum(values) / len(values) for _, values in sorted(daily_values.items()) if values]
    if not points:
        return None
    peak = points[0]
    worst = 0.0
    for value in points:
        peak = max(peak, value)
        worst = min(worst, (value / peak - 1) * 100 if peak > 0 else 0.0)
    return round(worst, 4)


def _evaluate_snapshot(
    snapshot: dict[str, Any],
    *,
    members: list[str],
    daily_rows: dict[str, list[dict[str, Any]]],
    benchmark_rows: list[dict[str, Any]],
    horizons: tuple[int, ...],
) -> dict[str, Any]:
    signal_date = _date10(snapshot.get("trade_date"))
    horizon_results: list[dict[str, Any]] = []
    for horizon in horizons:
        member_reviews: list[dict[str, Any]] = []
        for stock_code in members:
            review = _review_horizon(
                {"snapshot_date": signal_date},
                daily_rows.get(stock_code, []),
                horizon,
                benchmark_rows,
            )
            member_reviews.append({"stock_code": stock_code, **review})
        settled = [item for item in member_reviews if item.get("status") == "settled"]
        returns = [_number(item.get("forward_return_pct")) for item in settled]
        returns = [value for value in returns if value is not None]
        benchmark_returns = [_number(item.get("benchmark_return_pct")) for item in settled]
        benchmark_returns = [value for value in benchmark_returns if value is not None]
        excess_returns = [_number(item.get("excess_return_pct")) for item in settled]
        excess_returns = [value for value in excess_returns if value is not None]
        status = "insufficient_data"
        if settled and len(settled) == len(members):
            status = "settled"
        elif settled:
            status = "partial"
        elif any(item.get("status") == "ongoing" for item in member_reviews):
            status = "ongoing"
        missing_codes = [
            item["stock_code"]
            for item in member_reviews
            if item.get("status") != "settled"
        ]
        horizon_results.append({
            "horizon_days": horizon,
            "status": status,
            "member_count": len(members),
            "settled_member_count": len(settled),
            "settlement_coverage_pct": round(len(settled) / len(members) * 100, 4) if members else 0.0,
            "basket_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
            "benchmark_return_pct": round(sum(benchmark_returns) / len(benchmark_returns), 4) if benchmark_returns else None,
            "excess_return_pct": round(sum(excess_returns) / len(excess_returns), 4) if excess_returns else None,
            "max_drawdown_pct": _portfolio_drawdown(daily_rows, member_reviews),
            "benchmark_compared_member_count": len(benchmark_returns),
            "member_reviews": member_reviews,
            "missing_member_codes": missing_codes[:100],
            "detail": {
                "basket_policy": "equal_weight_settled_members",
                "entry_policy": "first_valid_open_after_signal_date_per_member",
                "exit_policy": "horizon_trade_close_per_member",
                "pricing_mode": "raw",
                "strict_daily_quality_statuses": sorted(STRICT_QUALITY_STATUSES),
            },
        })
    return {
        "snapshot_id": snapshot.get("snapshot_id"),
        "trade_date": signal_date,
        "sector_id": snapshot.get("sector_id"),
        "sector_type": snapshot.get("sector_type"),
        "sector_code": snapshot.get("sector_code"),
        "sector_name": snapshot.get("sector_name"),
        "profile_id": snapshot.get("profile_id"),
        "anomaly_score": snapshot.get("anomaly_score"),
        "capital_score": snapshot.get("capital_score"),
        "snapshot_quality_status": snapshot.get("quality_status"),
        "member_count": len(members),
        "membership_status": "passed" if members else "missing",
        "horizons": horizon_results,
    }


def _aggregate_horizon(results: list[dict[str, Any]], horizon: int) -> dict[str, Any]:
    rows = [
        next((item for item in result["horizons"] if item["horizon_days"] == horizon), None)
        for result in results
    ]
    rows = [item for item in rows if item is not None]
    observed = [item for item in rows if item.get("basket_return_pct") is not None]
    returns = [float(item["basket_return_pct"]) for item in observed]
    excess = [float(item["excess_return_pct"]) for item in rows if item.get("excess_return_pct") is not None]
    drawdowns = [float(item["max_drawdown_pct"]) for item in rows if item.get("max_drawdown_pct") is not None]
    full_settled = sum(item.get("status") == "settled" for item in rows)
    partial = sum(item.get("status") == "partial" for item in rows)
    positive = sum(value > 0 for value in returns)
    status = "passed" if rows and full_settled == len(rows) else "partial" if observed else "blocked"
    return {
        "horizon_days": horizon,
        "signal_count": len(rows),
        "settled_signal_count": full_settled,
        "partial_signal_count": partial,
        "observed_signal_count": len(observed),
        "settlement_coverage_pct": round(full_settled / len(rows) * 100, 4) if rows else 0.0,
        "average_basket_return_pct": round(sum(returns) / len(returns), 4) if returns else None,
        "median_basket_return_pct": round(median(returns), 4) if returns else None,
        "positive_rate_pct": round(positive / len(returns) * 100, 4) if returns else None,
        "average_excess_return_pct": round(sum(excess) / len(excess), 4) if excess else None,
        "average_max_drawdown_pct": round(sum(drawdowns) / len(drawdowns), 4) if drawdowns else None,
        "benchmark_compared_signal_count": sum(item.get("benchmark_compared_member_count", 0) > 0 for item in rows),
        "status": status,
    }


def _prepare_market_inputs(
    snapshots: list[dict[str, Any]],
    *,
    start_date: str,
    sector_source_id: str | None = None,
) -> tuple[dict[tuple[str, str], list[str]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], set[str]]:
    init_db()
    conn = get_conn()
    try:
        member_cache: dict[tuple[str, str], list[str]] = {}
        all_codes: set[str] = set()
        for snapshot in snapshots:
            key = (str(snapshot.get("sector_id") or ""), _date10(snapshot.get("trade_date")))
            members = member_cache.setdefault(key, _load_sector_members(conn, *key, sector_source_id))
            all_codes.update(members)
        daily_rows = _load_daily_rows(conn, sorted(all_codes), start_date)
    finally:
        conn.close()
    return member_cache, daily_rows, _select_benchmark_rows(DEFAULT_BENCHMARK_CODE, start_date), all_codes


def _build_evaluation_result(
    *,
    snapshots: list[dict[str, Any]],
    start_date: str,
    end_date: str,
    sector_type: str,
    profile_id: str,
    min_signal_score: float,
    horizons: tuple[int, ...],
    prepared: tuple[dict[tuple[str, str], list[str]], dict[str, list[dict[str, Any]]], list[dict[str, Any]], set[str]],
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    member_cache, daily_rows, benchmark_rows, _ = prepared
    selected_codes: set[str] = set()
    results: list[dict[str, Any]] = []
    missing_reasons: Counter[str] = Counter()
    for snapshot in snapshots:
        key = (str(snapshot.get("sector_id") or ""), _date10(snapshot.get("trade_date")))
        members = member_cache.get(key, [])
        selected_codes.update(members)
        if not members:
            missing_reasons["historical_membership_missing"] += 1
        evaluated = _evaluate_snapshot(
            snapshot,
            members=members,
            daily_rows=daily_rows,
            benchmark_rows=benchmark_rows,
            horizons=horizons,
        )
        for horizon in evaluated["horizons"]:
            if horizon["status"] != "settled":
                missing_reasons[f"t_plus_{horizon['horizon_days']}_{horizon['status']}"] += 1
        results.append(evaluated)

    by_horizon = {
        str(horizon): _aggregate_horizon(results, horizon)
        for horizon in horizons
    }
    status = "passed" if results and all(item["status"] == "passed" for item in by_horizon.values()) else "partial" if results else "blocked"
    return {
        "status": status,
        "evaluation_rule_version": REVERSE_DISCOVERY_EVALUATION_RULE_VERSION,
        "source": "sector_anomaly_snapshot_v2",
        "start_date": start_date,
        "end_date": end_date,
        "sector_type": sector_type,
        "sector_source_id": sector_source_id,
        "profile_id": profile_id,
        "min_signal_score": float(min_signal_score),
        "horizons": list(horizons),
        "signal_count": len(results),
        "benchmark": {
            "code": DEFAULT_BENCHMARK_CODE,
            "available": bool(benchmark_rows),
            "strict_quality_statuses": sorted(STRICT_QUALITY_STATUSES),
        },
        "input_contract": {
            "future_data_used": False,
            "writes_performed": False,
            "membership_policy": "signal_date_exact_or_strict_interval",
            "basket_policy": "equal_weight_settled_members",
            "entry_policy": "first_valid_open_after_signal_date_per_member",
            "exit_policy": "horizon_trade_close_per_member",
            "pricing_mode": "raw",
            "strict_membership_quality_statuses": sorted(STRICT_QUALITY_STATUSES),
            "strict_interval_quality_statuses": sorted(STRICT_INTERVAL_QUALITY_STATUSES),
            "eligible_snapshot_quality_statuses": ["passed", "partial"],
            "membership_source": CHOICE_SECTOR_SOURCE_ID,
            "membership_policy_detail": "Choice exact-date point-in-time membership only",
            "sector_source_id": sector_source_id,
        },
        "coverage": {
            "benchmark_row_count": len(benchmark_rows),
            "member_stock_count": len(selected_codes),
            "priced_stock_count": sum(bool(daily_rows.get(code)) for code in selected_codes),
            "priced_stock_coverage_pct": round(sum(bool(daily_rows.get(code)) for code in selected_codes) / len(selected_codes) * 100, 4) if selected_codes else 0.0,
        },
        "by_horizon": by_horizon,
        "missing_reasons": dict(sorted(missing_reasons.items())),
        "signals": results,
    }


def _build_comparison_statistical_inference(result: dict[str, Any], *, as_of_date: str) -> dict[str, Any]:
    horizon_samples: dict[int, list[dict[str, Any]]] = {}
    for horizon in DEFAULT_EVALUATION_HORIZONS:
        samples: list[dict[str, Any]] = []
        for signal in result.get("signals", []):
            horizon_result = next(
                (item for item in signal.get("horizons", []) if item.get("horizon_days") == horizon),
                None,
            )
            excess_return = _number((horizon_result or {}).get("excess_return_pct"))
            if (horizon_result or {}).get("status") != "settled" or excess_return is None:
                continue
            samples.append({
                "research_event_id": signal.get("snapshot_id"),
                "excess_return_pct": excess_return,
                "sample_origin": "historical_reconstructed",
            })
        horizon_samples[horizon] = samples
    return build_research_statistical_inference(horizon_samples, as_of_date=as_of_date)


def evaluate_historical_reverse_discovery(
    *,
    start_date: str,
    end_date: str,
    sector_type: str = "all",
    profile_id: str = DEFAULT_PROFILE_ID,
    min_signal_score: float = DEFAULT_MIN_SIGNAL_SCORE,
    horizons: tuple[int, ...] = DEFAULT_EVALUATION_HORIZONS,
    limit: int = 500,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    start = _normalize_date(start_date, "start_date")
    end = _normalize_date(end_date, "end_date")
    if start > end:
        raise ValueError("end_date must be on or after start_date")
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError("sector_type must be all, industry, or concept")
    sector_source_id = resolve_business_sector_source(sector_source_id)
    if profile_id not in PROFILE_WEIGHTS:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    active_horizons = tuple(sorted({int(item) for item in horizons if int(item) > 0}))
    if active_horizons != DEFAULT_EVALUATION_HORIZONS:
        raise ValueError("historical reverse discovery evaluation requires T+5, T+10, and T+20")
    if min_signal_score < 0 or min_signal_score > 100:
        raise ValueError("min_signal_score must be between 0 and 100")

    snapshots = _load_snapshots(
        start_date=start,
        end_date=end,
        sector_type=sector_type,
        profile_id=profile_id,
        min_signal_score=float(min_signal_score),
        limit=limit,
        sector_source_id=sector_source_id,
    )
    prepared = _prepare_market_inputs(snapshots, start_date=start, sector_source_id=sector_source_id)
    return _build_evaluation_result(
        snapshots=snapshots,
        start_date=start,
        end_date=end,
        sector_type=sector_type,
        profile_id=profile_id,
        min_signal_score=float(min_signal_score),
        horizons=active_horizons,
        prepared=prepared,
        sector_source_id=sector_source_id,
    )


def compare_historical_reverse_discovery(
    *,
    start_date: str,
    end_date: str,
    sector_type: str = "all",
    profile_ids: tuple[str, ...] = DEFAULT_COMPARISON_PROFILE_IDS,
    thresholds: tuple[float, ...] = DEFAULT_COMPARISON_THRESHOLDS,
    limit: int = 500,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    start = _normalize_date(start_date, "start_date")
    end = _normalize_date(end_date, "end_date")
    if start > end:
        raise ValueError("end_date must be on or after start_date")
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError("sector_type must be all, industry, or concept")
    sector_source_id = resolve_business_sector_source(sector_source_id)

    selected_profiles = tuple(dict.fromkeys(str(item).strip() for item in profile_ids if str(item).strip()))
    if not selected_profiles or any(item not in PROFILE_WEIGHTS for item in selected_profiles):
        raise ValueError("profile_ids must contain known observation profiles")
    selected_thresholds = tuple(sorted({round(float(item), 4) for item in thresholds}))
    if not selected_thresholds or any(item < 0 or item > 100 for item in selected_thresholds):
        raise ValueError("thresholds must contain values between 0 and 100")

    cells: list[dict[str, Any]] = []
    for selected_profile in selected_profiles:
        source_snapshots = _load_snapshots(
            start_date=start,
            end_date=end,
            sector_type=sector_type,
            profile_id=selected_profile,
            min_signal_score=0.0,
            limit=limit,
            sector_source_id=sector_source_id,
        )
        prepared = _prepare_market_inputs(source_snapshots, start_date=start, sector_source_id=sector_source_id)
        for threshold in selected_thresholds:
            snapshots = [
                item for item in source_snapshots
                if max(
                    value for value in (
                        _number(item.get("anomaly_score")),
                        _number(item.get("capital_score")),
                    ) if value is not None
                ) >= threshold
            ]
            result = _build_evaluation_result(
                snapshots=snapshots,
                start_date=start,
                end_date=end,
                sector_type=sector_type,
                profile_id=selected_profile,
                min_signal_score=threshold,
                horizons=DEFAULT_EVALUATION_HORIZONS,
                prepared=prepared,
                sector_source_id=sector_source_id,
            )
            cells.append({
                "profile_id": selected_profile,
                "min_signal_score": threshold,
                "status": result["status"],
                "signal_count": result["signal_count"],
                "coverage": result["coverage"],
                "by_horizon": result["by_horizon"],
                "missing_reasons": result["missing_reasons"],
                "statistical_inference": _build_comparison_statistical_inference(result, as_of_date=end),
            })

    cell_statuses = [str(cell["status"]) for cell in cells]
    return {
        "status": "passed" if cell_statuses and all(item == "passed" for item in cell_statuses) else "partial" if any(item in {"passed", "partial"} for item in cell_statuses) else "blocked",
        "comparison_rule_version": "reverse_discovery_comparison_rule_v1",
        "source": "sector_anomaly_snapshot_v2",
        "start_date": start,
        "end_date": end,
        "sector_type": sector_type,
        "sector_source_id": sector_source_id,
        "profiles": list(selected_profiles),
        "thresholds": list(selected_thresholds),
        "horizons": list(DEFAULT_EVALUATION_HORIZONS),
        "input_contract": {
            "future_data_used": False,
            "writes_performed": False,
            "same_source_facts": True,
            "comparison_policy": "same_saved_snapshots_per_profile_filtered_by_threshold",
            "basket_policy": "equal_weight_settled_members",
            "pricing_mode": "raw",
        },
        "cells": cells,
    }


def _select_benchmark_rows(benchmark_code: str, start_date: str) -> list[dict[str, Any]]:
    rows = list_benchmark_daily_records(benchmark_code, start_date=start_date, limit=10000)
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        trade_date = _date10(row.get("trade_date"))
        close = _number(row.get("close"))
        quality = str(row.get("quality_status") or "").lower()
        if not trade_date or close is None or close <= 0 or quality not in STRICT_QUALITY_STATUSES:
            continue
        current = selected.get(trade_date)
        if current is None or str(row.get("fetched_at") or "") > str(current.get("fetched_at") or ""):
            selected[trade_date] = {**row, "trade_date": trade_date}
    return [selected[key] for key in sorted(selected)]


__all__ = [
    "DEFAULT_COMPARISON_PROFILE_IDS",
    "DEFAULT_COMPARISON_THRESHOLDS",
    "DEFAULT_EVALUATION_HORIZONS",
    "DEFAULT_MIN_SIGNAL_SCORE",
    "REVERSE_DISCOVERY_EVALUATION_RULE_VERSION",
    "compare_historical_reverse_discovery",
    "evaluate_historical_reverse_discovery",
]
