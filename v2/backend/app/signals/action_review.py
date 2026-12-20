from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.backtests.benchmark import DEFAULT_BENCHMARK_CODE, list_benchmark_daily_records
from app.data_history.stock_daily import list_stock_daily_records
from app.db.connection import get_conn, init_db
from app.signals.cohort_explanation import explain_trade_signal_cohort
from app.signals.trade_execution import list_trade_signal_snapshots
from app.themes.configuration import QDC_NATIVE_SCOPE_STATUS


TRADE_SIGNAL_REVIEW_VERSION = "trade_signal_review_rule_v1"
DEFAULT_REVIEW_HORIZONS = (5, 10, 20)
_ACCEPTED_DAILY_QUALITY = {"verified", "passed"}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _json(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True, default=str)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _date10(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw[:10]
    if len(raw) >= 8 and raw[:8].isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    return ""


def _select_daily_rows(stock_code: str, start_date: str) -> list[dict[str, Any]]:
    rows = list_stock_daily_records(stock_code, start_date=start_date, limit=5000)
    selected: dict[str, dict[str, Any]] = {}
    quality_rank = {"verified": 0, "passed": 1}
    for row in rows:
        trade_date = _date10(row.get("trade_date"))
        quality = str(row.get("quality_status") or "unknown").strip().lower()
        if not trade_date or quality not in _ACCEPTED_DAILY_QUALITY:
            continue
        if _number(row.get("open")) is None and _number(row.get("close")) is None:
            continue
        candidate = {**row, "trade_date": trade_date}
        current = selected.get(trade_date)
        if current is None:
            selected[trade_date] = candidate
            continue
        current_rank = quality_rank.get(str(current.get("quality_status") or "").lower(), 99)
        candidate_rank = quality_rank.get(quality, 99)
        candidate_fetched = str(candidate.get("fetched_at") or "")
        current_fetched = str(current.get("fetched_at") or "")
        if (
            candidate_rank < current_rank
            or (candidate_rank == current_rank and candidate_fetched > current_fetched)
            or (candidate_rank == current_rank and candidate_fetched == current_fetched and str(candidate.get("source_id") or "") < str(current.get("source_id") or ""))
        ):
            selected[trade_date] = candidate
    return [selected[key] for key in sorted(selected)]


def _select_benchmark_rows(benchmark_code: str, start_date: str) -> list[dict[str, Any]]:
    rows = list_benchmark_daily_records(benchmark_code, start_date=start_date, limit=5000)
    selected: dict[str, dict[str, Any]] = {}
    quality_rank = {"verified": 0, "passed": 1}
    for row in rows:
        trade_date = _date10(row.get("trade_date"))
        quality = str(row.get("quality_status") or "unknown").strip().lower()
        close = _number(row.get("close"))
        if not trade_date or close is None or close <= 0 or quality not in _ACCEPTED_DAILY_QUALITY:
            continue
        current = selected.get(trade_date)
        if current is None:
            selected[trade_date] = {**row, "trade_date": trade_date}
            continue
        current_rank = quality_rank.get(str(current.get("quality_status") or "").lower(), 99)
        candidate_rank = quality_rank.get(quality, 99)
        candidate_fetched = str(row.get("fetched_at") or "")
        current_fetched = str(current.get("fetched_at") or "")
        if candidate_rank < current_rank or (candidate_rank == current_rank and candidate_fetched > current_fetched):
            selected[trade_date] = {**row, "trade_date": trade_date}
    return [selected[key] for key in sorted(selected)]


def _benchmark_outcome(
    benchmark_rows: list[dict[str, Any]],
    entry_date: str,
    exit_date: str,
) -> dict[str, Any]:
    benchmark_entry = next((row for row in benchmark_rows if row["trade_date"] >= entry_date), None)
    benchmark_exit = next((row for row in benchmark_rows if row["trade_date"] >= exit_date), None)
    if benchmark_entry is None or benchmark_exit is None:
        return {
            "benchmark_status": "unavailable",
            "benchmark_entry_trade_date": benchmark_entry.get("trade_date") if benchmark_entry else None,
            "benchmark_exit_trade_date": benchmark_exit.get("trade_date") if benchmark_exit else None,
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "outcome": "not_compared",
        }
    entry_close = _number(benchmark_entry.get("close"))
    exit_close = _number(benchmark_exit.get("close"))
    if entry_close is None or exit_close is None or entry_close <= 0:
        return {
            "benchmark_status": "unavailable",
            "benchmark_entry_trade_date": benchmark_entry["trade_date"],
            "benchmark_exit_trade_date": benchmark_exit["trade_date"],
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "outcome": "not_compared",
        }
    benchmark_return = round((exit_close / entry_close - 1) * 100, 4)
    return {
        "benchmark_status": "passed",
        "benchmark_entry_trade_date": benchmark_entry["trade_date"],
        "benchmark_exit_trade_date": benchmark_exit["trade_date"],
        "benchmark_return_pct": benchmark_return,
        "excess_return_pct": None,
        "outcome": "not_compared",
    }


def _max_drawdown(entry_price: float, rows: list[dict[str, Any]]) -> float | None:
    prices = [entry_price]
    prices.extend(float(_number(row.get("close"))) for row in rows if _number(row.get("close")) is not None)
    if not prices:
        return None
    peak = prices[0]
    worst = 0.0
    for price in prices:
        peak = max(peak, price)
        if peak > 0:
            worst = min(worst, (price - peak) / peak * 100)
    return round(worst, 4)


def _review_horizon(
    snapshot: dict[str, Any],
    daily_rows: list[dict[str, Any]],
    horizon_days: int,
    benchmark_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    snapshot_date = _date10(snapshot.get("snapshot_date"))
    future_rows = [row for row in daily_rows if row["trade_date"] > snapshot_date]
    entry = next((row for row in future_rows if (_number(row.get("open")) or 0) > 0), None)
    if entry is None:
        return {
            "horizon_days": horizon_days,
            "status": "insufficient_data",
            "entry_trade_date": None,
            "entry_price": None,
            "exit_trade_date": None,
            "exit_price": None,
            "forward_return_pct": None,
            "max_drawdown_pct": None,
            "benchmark_status": "unavailable",
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "outcome": "not_compared",
            "observed_session_count": 0,
            "expected_session_count": horizon_days + 1,
            "quality_status": "insufficient",
            "detail": {"reason": "没有找到信号日之后的有效开盘价"},
        }

    entry_price = float(_number(entry.get("open")) or 0)
    path = [
        row
        for row in future_rows
        if row["trade_date"] >= entry["trade_date"] and (_number(row.get("close")) or 0) > 0
    ]
    if len(path) <= horizon_days:
        return {
            "horizon_days": horizon_days,
            "status": "ongoing",
            "entry_trade_date": entry["trade_date"],
            "entry_price": entry_price,
            "exit_trade_date": None,
            "exit_price": None,
            "forward_return_pct": None,
            "max_drawdown_pct": _max_drawdown(entry_price, path),
            "benchmark_status": "unavailable",
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "outcome": "not_compared",
            "observed_session_count": len(path),
            "expected_session_count": horizon_days + 1,
            "quality_status": "partial",
            "detail": {"reason": "后续交易日尚未覆盖完整"},
        }

    exit_row = path[horizon_days]
    exit_price = float(_number(exit_row.get("close")) or 0)
    benchmark = _benchmark_outcome(benchmark_rows, entry["trade_date"], exit_row["trade_date"])
    stock_return = round((exit_price / entry_price - 1) * 100, 4) if entry_price else None
    benchmark_return = benchmark.get("benchmark_return_pct")
    excess_return = round(stock_return - benchmark_return, 4) if stock_return is not None and benchmark_return is not None else None
    if excess_return is not None:
        benchmark["excess_return_pct"] = excess_return
        benchmark["outcome"] = "outperformed" if excess_return > 0 else ("underperformed" if excess_return < 0 else "matched")
    return {
        "horizon_days": horizon_days,
        "status": "settled",
        "entry_trade_date": entry["trade_date"],
        "entry_price": entry_price,
        "exit_trade_date": exit_row["trade_date"],
        "exit_price": exit_price,
        "forward_return_pct": stock_return,
        "max_drawdown_pct": _max_drawdown(entry_price, path[: horizon_days + 1]),
        "benchmark_status": benchmark.get("benchmark_status"),
        "benchmark_return_pct": benchmark_return,
        "excess_return_pct": excess_return,
        "outcome": benchmark.get("outcome"),
        "observed_session_count": len(path[: horizon_days + 1]),
        "expected_session_count": horizon_days + 1,
        "quality_status": "passed",
        "detail": {
            "entry_policy": "first_valid_open_after_signal_date",
            "exit_policy": "horizon_trade_close",
            "pricing_mode": "raw",
            "source_ids": sorted({str(row.get("source_id") or "") for row in path[: horizon_days + 1]} - {""}),
            "benchmark": benchmark,
        },
    }


def _persist_review(snapshot: dict[str, Any], review: dict[str, Any], universe_snapshot_id: str | None) -> dict[str, Any]:
    snapshot_id = str(snapshot.get("snapshot_id") or "")
    horizon_days = int(review["horizon_days"])
    review_id = f"trade_signal_review:{snapshot_id}:{horizon_days}"
    now = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO trade_signal_review_v2
            (review_id, snapshot_id, stock_code, stock_name, domain_id, theme_id, chain_node_id,
             score_version, review_version, universe_snapshot_id, scope_status, snapshot_date,
             action_label, total_score, horizon_days, entry_trade_date, entry_price,
             exit_trade_date, exit_price, forward_return_pct, max_drawdown_pct, status,
             quality_status, detail_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id, horizon_days) DO UPDATE SET
                stock_name=excluded.stock_name,
                domain_id=excluded.domain_id,
                theme_id=excluded.theme_id,
                chain_node_id=excluded.chain_node_id,
                score_version=excluded.score_version,
                review_version=excluded.review_version,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                snapshot_date=excluded.snapshot_date,
                action_label=excluded.action_label,
                total_score=excluded.total_score,
                entry_trade_date=excluded.entry_trade_date,
                entry_price=excluded.entry_price,
                exit_trade_date=excluded.exit_trade_date,
                exit_price=excluded.exit_price,
                forward_return_pct=excluded.forward_return_pct,
                max_drawdown_pct=excluded.max_drawdown_pct,
                status=excluded.status,
                quality_status=excluded.quality_status,
                detail_json=excluded.detail_json,
                updated_at=excluded.updated_at
            """,
            (
                review_id,
                snapshot_id,
                snapshot.get("stock_code"),
                snapshot.get("stock_name"),
                snapshot.get("domain_id"),
                snapshot.get("theme_id"),
                snapshot.get("chain_node_id"),
                snapshot.get("score_version"),
                TRADE_SIGNAL_REVIEW_VERSION,
                universe_snapshot_id,
                snapshot.get("scope_status") or QDC_NATIVE_SCOPE_STATUS,
                snapshot.get("snapshot_date"),
                snapshot.get("action_label") or "observe",
                snapshot.get("total_score"),
                horizon_days,
                review.get("entry_trade_date"),
                review.get("entry_price"),
                review.get("exit_trade_date"),
                review.get("exit_price"),
                review.get("forward_return_pct"),
                review.get("max_drawdown_pct"),
                review.get("status"),
                review.get("quality_status"),
                _json(review.get("detail") or {}),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {"review_id": review_id, **review}


def _summary_by_action(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        label = str(row.get("action_label") or "observe")
        bucket = grouped.setdefault(label, {"action_label": label, "snapshot_count": 0, "horizons": {}})
        bucket["snapshot_count"] += 1
        for review in row.get("horizons") or []:
            horizon = str(review.get("horizon_days"))
            stats = bucket["horizons"].setdefault(horizon, {"settled_count": 0, "benchmark_compared_count": 0, "outperformed_count": 0, "return_values": [], "drawdown_values": [], "excess_values": []})
            if review.get("status") == "settled":
                stats["settled_count"] += 1
                if review.get("forward_return_pct") is not None:
                    stats["return_values"].append(float(review["forward_return_pct"]))
                if review.get("max_drawdown_pct") is not None:
                    stats["drawdown_values"].append(float(review["max_drawdown_pct"]))
                if review.get("benchmark_status") == "passed":
                    stats["benchmark_compared_count"] += 1
                    if review.get("excess_return_pct") is not None:
                        stats["excess_values"].append(float(review["excess_return_pct"]))
                    if review.get("outcome") == "outperformed":
                        stats["outperformed_count"] += 1
    summary = []
    for bucket in grouped.values():
        horizons = {}
        for horizon, stats in bucket["horizons"].items():
            values = stats.pop("return_values")
            drawdowns = stats.pop("drawdown_values")
            excess_values = stats.pop("excess_values")
            horizons[horizon] = {
                **stats,
                "average_forward_return_pct": round(sum(values) / len(values), 4) if values else None,
                "average_max_drawdown_pct": round(sum(drawdowns) / len(drawdowns), 4) if drawdowns else None,
                "average_excess_return_pct": round(sum(excess_values) / len(excess_values), 4) if excess_values else None,
                "benchmark_win_rate_pct": round(stats["outperformed_count"] / stats["benchmark_compared_count"] * 100, 4) if stats["benchmark_compared_count"] else None,
            }
        summary.append({**bucket, "horizons": horizons})
    return sorted(summary, key=lambda item: (-int(item["snapshot_count"]), item["action_label"]))


TRADE_SIGNAL_SUMMARY_VERSION = "trade_signal_summary_rule_v1"
TRADE_SIGNAL_COHORT_VERSION = "trade_signal_cohort_review_rule_v1"


def _review_detail(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(str(value or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _benchmark_detail(value: Any) -> dict[str, Any]:
    detail = _review_detail(value)
    nested = detail.get("benchmark")
    return {**(nested if isinstance(nested, dict) else {}), **detail}


def _review_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    settled = [row for row in rows if str(row.get("status") or "") == "settled"]
    returns = [_number(row.get("forward_return_pct")) for row in settled]
    drawdowns = [_number(row.get("max_drawdown_pct")) for row in settled]
    benchmark_rows = []
    for row in settled:
        detail = _benchmark_detail(row.get("detail_json"))
        if detail.get("benchmark_status") == "passed" and _number(detail.get("excess_return_pct")) is not None:
            benchmark_rows.append((row, detail))
    excess = [_number(detail.get("excess_return_pct")) for _, detail in benchmark_rows]
    outperformed_count = sum(1 for _, detail in benchmark_rows if detail.get("outcome") == "outperformed")
    values = [value for value in returns if value is not None]
    drawdown_values = [value for value in drawdowns if value is not None]
    excess_values = [value for value in excess if value is not None]
    review_count = len(rows)
    return {
        "snapshot_count": len({str(row.get("snapshot_id") or "") for row in rows if row.get("snapshot_id")}),
        "review_count": review_count,
        "settled_count": len(settled),
        "coverage_pct": round(len(settled) / review_count * 100, 4) if review_count else None,
        "average_forward_return_pct": round(sum(values) / len(values), 4) if values else None,
        "average_excess_return_pct": round(sum(excess_values) / len(excess_values), 4) if excess_values else None,
        "average_max_drawdown_pct": round(sum(drawdown_values) / len(drawdown_values), 4) if drawdown_values else None,
        "benchmark_compared_count": len(benchmark_rows),
        "outperformed_count": outperformed_count,
        "benchmark_win_rate_pct": round(outperformed_count / len(benchmark_rows) * 100, 4) if benchmark_rows else None,
    }


def _summary_group(rows: list[dict[str, Any]], *, key: str, label: str, **extra: Any) -> dict[str, Any]:
    return {"key": key, "label": label, **extra, **_review_metrics(rows)}


def _sorted_summary_groups(groups: dict[str, list[dict[str, Any]]], labels: dict[str, str], extras: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    extras = extras or {}
    result = [
        _summary_group(rows, key=key, label=labels.get(key, key), **extras.get(key, {}))
        for key, rows in groups.items()
    ]
    return sorted(result, key=lambda item: (-int(item["review_count"]), str(item["label"])))


def _summary_for_horizon(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_action: dict[str, list[dict[str, Any]]] = {}
    by_domain: dict[str, list[dict[str, Any]]] = {}
    by_theme: dict[str, list[dict[str, Any]]] = {}
    by_stock: dict[str, list[dict[str, Any]]] = {}
    action_labels: dict[str, str] = {}
    domain_labels: dict[str, str] = {}
    theme_labels: dict[str, str] = {}
    stock_labels: dict[str, str] = {}
    theme_extras: dict[str, dict[str, Any]] = {}
    for row in rows:
        action_key = str(row.get("action_label") or "observe")
        domain_id = str(row.get("domain_id") or "unassigned")
        theme_id = str(row.get("theme_id") or "unassigned")
        stock_code = str(row.get("stock_code") or "unknown")
        theme_key = f"{domain_id}/{theme_id}"
        for groups, key in ((by_action, action_key), (by_domain, domain_id), (by_theme, theme_key), (by_stock, stock_code)):
            groups.setdefault(key, []).append(row)
        action_labels[action_key] = action_key
        domain_labels[domain_id] = domain_id
        theme_labels[theme_key] = theme_key
        stock_labels[stock_code] = str(row.get("stock_name") or stock_code)
        theme_extras[theme_key] = {"domain_id": domain_id, "theme_id": theme_id}
    return {
        "overall": _summary_group(rows, key="all", label="全部"),
        "by_action": _sorted_summary_groups(by_action, action_labels),
        "by_domain": _sorted_summary_groups(by_domain, domain_labels),
        "by_theme": _sorted_summary_groups(by_theme, theme_labels, theme_extras),
        "by_stock": _sorted_summary_groups(by_stock, stock_labels),
    }


def _list_persisted_review_rows(
    *,
    domain_id: str | None,
    theme_id: str | None,
    action_label: str | None,
    snapshot_date: str | None,
    horizons: list[int],
    limit: int,
) -> list[dict[str, Any]]:
    clauses = ["horizon_days IN ({})".format(",".join("?" for _ in horizons))]
    params: list[Any] = list(horizons)
    if domain_id:
        clauses.append("domain_id = ?")
        params.append(domain_id)
    if theme_id:
        clauses.append("theme_id = ?")
        params.append(theme_id)
    if action_label:
        clauses.append("action_label = ?")
        params.append(action_label)
    if snapshot_date:
        clauses.append("snapshot_date = ?")
        params.append(snapshot_date)
    params.append(max(1, min(int(limit), 20000)))
    init_db()
    conn = get_conn()
    try:
        return [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT *
                FROM trade_signal_review_v2
                WHERE {' AND '.join(clauses)}
                ORDER BY snapshot_date DESC, stock_code, horizon_days
                LIMIT ?
                """,
                params,
            ).fetchall()
        ]
    finally:
        conn.close()


def _cohort_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {
            "cohort_key": "",
            "snapshot_date": None,
            "domain_id": None,
            "theme_id": None,
            "action_label": None,
            "horizon_days": None,
            "member_count": 0,
            "settled_count": 0,
            "coverage_pct": None,
            "portfolio_return_pct": None,
            "benchmark_return_pct": None,
            "excess_return_pct": None,
            "average_member_return_pct": None,
            "average_max_drawdown_pct": None,
            "benchmark_compared_count": 0,
            "benchmark_status": "unavailable",
            "status": "insufficient",
            "top_contributors": [],
        }
    first = rows[0]
    snapshot_date = _date10(first.get("snapshot_date"))
    domain = str(first.get("domain_id") or "unassigned")
    theme = str(first.get("theme_id") or "unassigned")
    action = str(first.get("action_label") or "observe")
    horizon = int(first.get("horizon_days") or 0)
    member_count = len(rows)
    settled = [row for row in rows if row.get("status") == "settled" and _number(row.get("forward_return_pct")) is not None]
    returns = [_number(row.get("forward_return_pct")) for row in settled]
    return_values = [value for value in returns if value is not None]
    drawdowns = [_number(row.get("max_drawdown_pct")) for row in settled]
    drawdown_values = [value for value in drawdowns if value is not None]
    benchmark_values: list[float] = []
    contributors: list[dict[str, Any]] = []
    for row in settled:
        detail = _benchmark_detail(row.get("detail_json"))
        benchmark_value = _number(detail.get("benchmark_return_pct"))
        if detail.get("benchmark_status") == "passed" and benchmark_value is not None:
            benchmark_values.append(benchmark_value)
        stock_return = _number(row.get("forward_return_pct"))
        if stock_return is not None:
            contributors.append(
                {
                    "stock_code": str(row.get("stock_code") or ""),
                    "stock_name": row.get("stock_name"),
                    "forward_return_pct": round(stock_return, 4),
                    "contribution_pct_points": round(stock_return / member_count, 4),
                }
            )
    portfolio_return = sum(return_values) / member_count if return_values else None
    benchmark_return = sum(benchmark_values) / len(benchmark_values) if benchmark_values else None
    excess_return = portfolio_return - benchmark_return if portfolio_return is not None and benchmark_return is not None else None
    result = {
        "cohort_key": f"{snapshot_date}|{domain}|{theme}|{action}|{horizon}",
        "snapshot_date": snapshot_date,
        "domain_id": domain,
        "theme_id": theme,
        "action_label": action,
        "horizon_days": horizon,
        "member_count": member_count,
        "settled_count": len(settled),
        "coverage_pct": round(len(settled) / member_count * 100, 4) if member_count else None,
        "portfolio_return_pct": round(portfolio_return, 4) if portfolio_return is not None else None,
        "benchmark_return_pct": round(benchmark_return, 4) if benchmark_return is not None else None,
        "excess_return_pct": round(excess_return, 4) if excess_return is not None else None,
        "average_member_return_pct": round(sum(return_values) / len(return_values), 4) if return_values else None,
        "average_max_drawdown_pct": round(sum(drawdown_values) / len(drawdown_values), 4) if drawdown_values else None,
        "benchmark_compared_count": len(benchmark_values),
        "benchmark_status": "observed" if benchmark_values else "unavailable",
        "status": "passed" if len(settled) == member_count and member_count else ("partial" if settled else "insufficient"),
        "top_contributors": sorted(contributors, key=lambda item: abs(float(item["contribution_pct_points"])), reverse=True)[:5],
    }
    result["explanation"] = explain_trade_signal_cohort(result)
    return result


def list_trade_signal_review_cohorts(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    action_label: str | None = None,
    snapshot_date: str | None = None,
    horizon_days: int | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    active_horizons = [int(horizon_days)] if horizon_days else list(DEFAULT_REVIEW_HORIZONS)
    active_horizons = sorted({item for item in active_horizons if item > 0}) or list(DEFAULT_REVIEW_HORIZONS)
    rows = _list_persisted_review_rows(
        domain_id=domain_id,
        theme_id=theme_id,
        action_label=action_label,
        snapshot_date=snapshot_date,
        horizons=active_horizons,
        limit=limit,
    )
    grouped: dict[tuple[str, str, str, str, int], list[dict[str, Any]]] = {}
    for row in rows:
        key = (
            _date10(row.get("snapshot_date")),
            str(row.get("domain_id") or "unassigned"),
            str(row.get("theme_id") or "unassigned"),
            str(row.get("action_label") or "observe"),
            int(row.get("horizon_days") or 0),
        )
        grouped.setdefault(key, []).append(row)
    cohorts = [_cohort_summary(group) for group in grouped.values()]
    cohorts.sort(key=lambda item: (str(item.get("snapshot_date") or ""), int(item.get("horizon_days") or 0)), reverse=True)
    return {
        "cohort_version": TRADE_SIGNAL_COHORT_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "action_label": action_label,
            "snapshot_date": snapshot_date,
            "horizon_days": horizon_days,
            "limit": limit,
        },
        "horizon_days": active_horizons,
        "review_row_count": len(rows),
        "cohort_count": len(cohorts),
        "cohorts": cohorts,
        "calculated_at": _now(),
    }


def summarize_trade_signal_reviews(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    action_label: str | None = None,
    snapshot_date: str | None = None,
    horizon_days: int | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    """Summarize persisted action reviews without recalculating market data."""
    init_db()
    active_horizons = [int(horizon_days)] if horizon_days else list(DEFAULT_REVIEW_HORIZONS)
    active_horizons = sorted({item for item in active_horizons if item > 0}) or list(DEFAULT_REVIEW_HORIZONS)
    rows = _list_persisted_review_rows(
        domain_id=domain_id,
        theme_id=theme_id,
        action_label=action_label,
        snapshot_date=snapshot_date,
        horizons=active_horizons,
        limit=limit,
    )
    by_horizon = {
        str(horizon): _summary_for_horizon([row for row in rows if int(row.get("horizon_days") or 0) == horizon])
        for horizon in active_horizons
    }
    compared_count = sum(
        1
        for row in rows
        if _benchmark_detail(row.get("detail_json")).get("benchmark_status") == "passed"
        and _number(_benchmark_detail(row.get("detail_json")).get("excess_return_pct")) is not None
    )
    return {
        "summary_version": TRADE_SIGNAL_SUMMARY_VERSION,
        "filters": {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "action_label": action_label,
            "snapshot_date": snapshot_date,
            "horizon_days": horizon_days,
            "limit": limit,
        },
        "horizon_days": active_horizons,
        "review_row_count": len(rows),
        "benchmark": {
            "status": "observed" if compared_count else "unavailable",
            "compared_row_count": compared_count,
        },
        "by_horizon": by_horizon,
        "calculated_at": _now(),
    }


def review_trade_signal_history(
    stock_code: str,
    *,
    limit: int = 90,
    as_of: str | None = None,
    domain_id: str | None = None,
    theme_id: str | None = None,
    universe_snapshot_id: str | None = None,
    horizons: tuple[int, ...] = DEFAULT_REVIEW_HORIZONS,
    benchmark_code: str = DEFAULT_BENCHMARK_CODE,
) -> dict[str, Any]:
    snapshots_data = list_trade_signal_snapshots(
        stock_code,
        limit=limit,
        as_of=as_of,
        domain_id=domain_id,
        theme_id=theme_id,
        universe_snapshot_id=universe_snapshot_id,
    )
    snapshots = snapshots_data.get("snapshots") or []
    active_horizons = tuple(sorted({int(item) for item in horizons if int(item) > 0})) or DEFAULT_REVIEW_HORIZONS
    review_start = min((_date10(item.get("snapshot_date")) for item in snapshots), default=date.today().isoformat())
    daily_rows = _select_daily_rows(stock_code, review_start) if snapshots else []
    benchmark_rows = _select_benchmark_rows(benchmark_code, review_start) if snapshots else []
    if as_of:
        from app.stock_research.evaluation import observation_cutoff, _trade_date_at
        target = _trade_date_at(observation_cutoff(as_of))
        daily_rows = [row for row in daily_rows if str(row.get("trade_date") or "")[:10] <= target]
        benchmark_rows = [row for row in benchmark_rows if str(row.get("trade_date") or "")[:10] <= target]
    reviewed_snapshots = []
    persisted_rows = []
    for snapshot in snapshots:
        reviews = [_review_horizon(snapshot, daily_rows, horizon, benchmark_rows) if as_of else _persist_review(snapshot, _review_horizon(snapshot, daily_rows, horizon, benchmark_rows), universe_snapshot_id) for horizon in active_horizons]
        persisted_rows.extend(reviews)
        reviewed_snapshots.append(
            {
                "snapshot_id": snapshot.get("snapshot_id"),
                "snapshot_date": snapshot.get("snapshot_date"),
                "stock_code": snapshot.get("stock_code"),
                "stock_name": snapshot.get("stock_name"),
                "domain_id": snapshot.get("domain_id"),
                "theme_id": snapshot.get("theme_id"),
                "action_label": snapshot.get("action_label"),
                "total_score": snapshot.get("total_score"),
                "horizons": reviews,
            }
        )
    settled_count = sum(1 for row in persisted_rows if row.get("status") == "settled")
    return {
        "stock_code": str(stock_code).strip(),
        "domain_id": domain_id,
        "theme_id": theme_id,
        "universe_snapshot_id": snapshots_data.get("universe_snapshot_id"),
        "scope_status": snapshots_data.get("scope_status"),
        "review_version": TRADE_SIGNAL_REVIEW_VERSION,
        "benchmark": {
            "benchmark_code": benchmark_code,
            "status": "observed" if benchmark_rows else "unavailable",
            "row_count": len(benchmark_rows),
        },
        "horizons": list(active_horizons),
        "snapshot_count": len(reviewed_snapshots),
        "review_count": len(persisted_rows),
        "settled_count": settled_count,
        "coverage_status": "passed" if persisted_rows and settled_count == len(persisted_rows) else ("partial" if persisted_rows else "insufficient"),
        "snapshots": reviewed_snapshots,
        "by_action": _summary_by_action(reviewed_snapshots),
        "calculated_at": _now(),
    }


__all__ = [
    "DEFAULT_REVIEW_HORIZONS",
    "TRADE_SIGNAL_REVIEW_VERSION",
    "TRADE_SIGNAL_SUMMARY_VERSION",
    "TRADE_SIGNAL_COHORT_VERSION",
    "list_trade_signal_review_cohorts",
    "review_trade_signal_history",
    "summarize_trade_signal_reviews",
]
