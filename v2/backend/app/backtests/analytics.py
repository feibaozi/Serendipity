"""Deterministic analytics for persisted V2 backtest facts.

This module deliberately does not execute trades or read from the database. It
turns an equity curve and position facts into a versioned, explainable payload.
"""

from __future__ import annotations

from collections import defaultdict
from math import sqrt
from statistics import mean, stdev
from typing import Any, Iterable


ANALYTICS_VERSION = "backtest_analytics_v2"
ANNUALIZATION_FACTOR = 252
DEFAULT_RISK_FREE_RATE = 0.0
MIN_ANNUALIZATION_OBSERVATIONS = 2
ROLLING_RISK_WINDOWS = (20, 60)
BENCHMARK_METRIC_FORMULAS = {
    "benchmark_cumulative_return_pct": "benchmark_final_nav / benchmark_initial_nav - 1",
    "excess_return_pct": "portfolio_cumulative_return - benchmark_cumulative_return",
    "correlation": "corr(portfolio daily returns, benchmark daily returns)",
    "beta": "cov(portfolio daily returns, benchmark daily returns) / var(benchmark daily returns)",
    "alpha_annualized_pct": "(mean(portfolio return - rf) - beta * mean(benchmark return - rf)) * 252",
    "tracking_error_pct": "std(portfolio daily return - benchmark daily return) * sqrt(252)",
    "information_ratio": "mean(active daily return) / std(active daily return) * sqrt(252)",
}


def _metric(
    value: float | int | None,
    *,
    status: str = "available",
    unit: str = "number",
    formula: str = "",
    sample_size: int = 0,
    reason: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "value": value,
        "status": status,
        "unit": unit,
        "formula": formula,
        "sample_size": sample_size,
    }
    if reason:
        result["reason"] = reason
    return result


def _not_available(*, unit: str, formula: str, sample_size: int, reason: str) -> dict[str, Any]:
    return _metric(
        None,
        status="not_available",
        unit=unit,
        formula=formula,
        sample_size=sample_size,
        reason=reason,
    )


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _sorted_curve(equity_curve: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        [dict(point) for point in equity_curve if point.get("trade_date")],
        key=lambda point: str(point["trade_date"]),
    )


def _percentile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def _daily_returns(curve: list[dict[str, Any]], initial_capital: float) -> list[float]:
    previous = initial_capital
    returns: list[float] = []
    for point in curve:
        nav = _as_float(point.get("portfolio_value"), previous)
        if previous > 0:
            returns.append(nav / previous - 1.0)
        previous = nav
    return returns


def _drawdown_series(
    curve: list[dict[str, Any]], initial_capital: float
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    running_peak = initial_capital
    running_peak_date: str | None = None
    rows: list[dict[str, Any]] = []
    max_drawdown = 0.0
    max_peak_date: str | None = None
    max_trough_date: str | None = None
    max_peak_value = initial_capital

    for point in curve:
        date = str(point["trade_date"])
        nav = _as_float(point.get("portfolio_value"), running_peak)
        if nav > running_peak:
            running_peak = nav
            running_peak_date = date
        drawdown = nav / running_peak - 1.0 if running_peak > 0 else 0.0
        rows.append(
            {
                "trade_date": date,
                "portfolio_value": nav,
                "running_peak": running_peak,
                "drawdown_pct": drawdown * 100.0,
            }
        )
        if drawdown < max_drawdown:
            max_drawdown = drawdown
            max_peak_date = running_peak_date
            max_trough_date = date
            max_peak_value = running_peak

    recovery_date: str | None = None
    if max_trough_date is not None:
        trough_index = next(
            (index for index, row in enumerate(rows) if row["trade_date"] == max_trough_date),
            None,
        )
        if trough_index is not None:
            for row in rows[trough_index + 1 :]:
                if _as_float(row["portfolio_value"]) >= max_peak_value:
                    recovery_date = row["trade_date"]
                    break

    return rows, {
        "max_drawdown": max_drawdown,
        "peak_date": max_peak_date,
        "trough_date": max_trough_date,
        "recovery_date": recovery_date,
    }


def _monthly_returns(curve: list[dict[str, Any]], initial_capital: float) -> list[dict[str, Any]]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for point in curve:
        date = str(point["trade_date"])
        grouped[date[:7]].append(_as_float(point.get("portfolio_value"), initial_capital))

    result: list[dict[str, Any]] = []
    previous_nav = initial_capital
    for month in sorted(grouped):
        end_nav = grouped[month][-1]
        result.append(
            {
                "month": month,
                "start_nav": previous_nav,
                "end_nav": end_nav,
                "return_pct": (end_nav / previous_nav - 1.0) * 100.0 if previous_nav else None,
                "trading_days": len(grouped[month]),
            }
        )
        previous_nav = end_nav
    return result


def _histogram(values_pct: list[float], bin_count: int = 12) -> list[dict[str, Any]]:
    if not values_pct:
        return []
    lower = min(values_pct)
    upper = max(values_pct)
    if lower == upper:
        return [{"lower_pct": lower, "upper_pct": upper, "count": len(values_pct)}]
    width = (upper - lower) / bin_count
    bins = [0] * bin_count
    for value in values_pct:
        index = min(int((value - lower) / width), bin_count - 1)
        bins[index] += 1
    return [
        {
            "lower_pct": lower + width * index,
            "upper_pct": lower + width * (index + 1),
            "count": count,
        }
        for index, count in enumerate(bins)
    ]


def _rolling_risk_series(
    curve: list[dict[str, Any]],
    daily_returns: list[float],
    *,
    annualization_factor: int,
    risk_free_rate: float,
) -> list[dict[str, Any]]:
    """Build rolling risk observations without filling insufficient windows."""

    rf_daily = (1.0 + risk_free_rate) ** (1.0 / annualization_factor) - 1.0 if annualization_factor else 0.0
    rows: list[dict[str, Any]] = []
    for index, point in enumerate(curve):
        row: dict[str, Any] = {"trade_date": point["trade_date"]}
        for window in ROLLING_RISK_WINDOWS:
            start = max(0, index - window + 1)
            sample = daily_returns[start : index + 1]
            sample_size = len(sample)
            has_full_window = sample_size >= window
            volatility = stdev(sample) * sqrt(annualization_factor) * 100.0 if has_full_window else None
            sample_std = stdev(sample) if has_full_window else None
            rolling_sharpe = (
                mean([value - rf_daily for value in sample]) / sample_std * sqrt(annualization_factor)
                if sample_std and has_full_window
                else None
            )
            row[f"volatility_{window}_pct"] = volatility
            row[f"sharpe_{window}"] = rolling_sharpe
            row[f"sample_{window}"] = sample_size
        rows.append(row)
    return rows


def _benchmark_analysis(
    curve: list[dict[str, Any]],
    benchmark_curve: Iterable[dict[str, Any]] | None,
    *,
    initial_capital: float,
    annualization_factor: int,
    risk_free_rate: float,
    benchmark_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Align a benchmark to the portfolio calendar without filling gaps."""

    metadata = dict(benchmark_metadata or {})
    benchmark_code = str(metadata.get("benchmark_code") or "") or None
    source_ids = [str(value) for value in (metadata.get("source_ids") or []) if value]
    expected_dates = [str(point["trade_date"]) for point in curve]
    raw_rows = [dict(row) for row in (benchmark_curve or []) if row.get("trade_date")]
    by_date: dict[str, dict[str, Any]] = {}
    for row in sorted(raw_rows, key=lambda item: str(item["trade_date"])):
        try:
            close = float(row.get("close"))
        except (TypeError, ValueError):
            continue
        if close <= 0:
            continue
        by_date[str(row["trade_date"])] = {"close": close, "source_id": row.get("source_id")}
        if row.get("source_id") and str(row["source_id"]) not in source_ids:
            source_ids.append(str(row["source_id"]))

    missing_dates = [trade_date for trade_date in expected_dates if trade_date not in by_date]
    metadata_status = str(metadata.get("status") or "").lower()
    strict_ready = bool(expected_dates) and not missing_dates and metadata_status not in {"blocked", "not_configured"}
    if benchmark_curve is None:
        status = "not_configured"
        reason = "benchmark_curve_not_provided"
    elif not strict_ready:
        status = "blocked"
        reason = str(metadata.get("reason") or "benchmark_coverage_incomplete")
    else:
        status = "ready"
        reason = None

    not_available_metrics = {
        name: _not_available(
            unit="percent" if name.endswith("_pct") else "ratio",
            formula=formula,
            sample_size=0,
            reason=reason or "benchmark_coverage_incomplete",
        )
        for name, formula in BENCHMARK_METRIC_FORMULAS.items()
    }
    if not strict_ready:
        return {
            "status": status,
            "metrics": not_available_metrics,
            "series": [
                {
                    "trade_date": trade_date,
                    "portfolio_value": _as_float(curve[index].get("portfolio_value"), initial_capital),
                    "benchmark_value": None,
                    "portfolio_return_pct": None,
                    "benchmark_return_pct": None,
                    "excess_return_pct": None,
                }
                for index, trade_date in enumerate(expected_dates)
            ],
            "provenance": {
                "status": status,
                "benchmark_code": benchmark_code,
                "source_ids": source_ids,
                "missing_dates": missing_dates,
                "reason": reason,
            },
            "quality": {
                "status": status,
                "expected_date_count": len(expected_dates),
                "observed_date_count": len(expected_dates) - len(missing_dates),
                "missing_dates": missing_dates,
                "source_ids": source_ids,
            },
        }

    base_close = by_date[expected_dates[0]]["close"]
    benchmark_values: list[float] = []
    benchmark_returns: list[float] = []
    for index, trade_date in enumerate(expected_dates):
        close = by_date[trade_date]["close"]
        benchmark_values.append(initial_capital * close / base_close)
        if index == 0:
            benchmark_returns.append(0.0)
        else:
            previous_close = by_date[expected_dates[index - 1]]["close"]
            benchmark_returns.append(close / previous_close - 1.0 if previous_close else 0.0)
    portfolio_returns = _daily_returns(curve, initial_capital)
    active_returns = [portfolio - benchmark for portfolio, benchmark in zip(portfolio_returns, benchmark_returns)]
    sample_size = len(active_returns)
    benchmark_final_return = benchmark_values[-1] / initial_capital - 1.0 if initial_capital else None
    portfolio_final_return = _as_float(curve[-1].get("portfolio_value"), initial_capital) / initial_capital - 1.0 if curve and initial_capital else None
    benchmark_mean = mean(benchmark_returns) if benchmark_returns else 0.0
    portfolio_mean = mean(portfolio_returns) if portfolio_returns else 0.0
    benchmark_variance = sum((value - benchmark_mean) ** 2 for value in benchmark_returns) / max(sample_size - 1, 1) if sample_size > 1 else 0.0
    portfolio_variance = sum((value - portfolio_mean) ** 2 for value in portfolio_returns) / max(sample_size - 1, 1) if sample_size > 1 else 0.0
    covariance = sum(
        (portfolio - portfolio_mean) * (benchmark - benchmark_mean)
        for portfolio, benchmark in zip(portfolio_returns, benchmark_returns)
    ) / max(sample_size - 1, 1) if sample_size > 1 else 0.0
    portfolio_std = sqrt(portfolio_variance)
    benchmark_std = sqrt(benchmark_variance)
    active_std = stdev(active_returns) if sample_size > 1 else None
    beta = covariance / benchmark_variance if sample_size >= 2 and benchmark_variance > 0 else None
    correlation = covariance / (portfolio_std * benchmark_std) if sample_size >= 2 and portfolio_std > 0 and benchmark_std > 0 else None
    rf_daily = (1.0 + risk_free_rate) ** (1.0 / annualization_factor) - 1.0 if annualization_factor else 0.0
    alpha = (
        (mean([value - rf_daily for value in portfolio_returns]) - beta * mean([value - rf_daily for value in benchmark_returns])) * annualization_factor
        if beta is not None and sample_size >= 2 else None
    )
    tracking_error = active_std * sqrt(annualization_factor) if active_std is not None else None
    information_ratio = mean(active_returns) / active_std * sqrt(annualization_factor) if active_std else None
    metrics = {
        "benchmark_cumulative_return_pct": _metric(benchmark_final_return * 100.0 if benchmark_final_return is not None else None, unit="percent", formula=BENCHMARK_METRIC_FORMULAS["benchmark_cumulative_return_pct"], sample_size=sample_size),
        "excess_return_pct": _metric((portfolio_final_return - benchmark_final_return) * 100.0 if portfolio_final_return is not None and benchmark_final_return is not None else None, unit="percent", formula=BENCHMARK_METRIC_FORMULAS["excess_return_pct"], sample_size=sample_size),
        "correlation": _metric(correlation, unit="ratio", formula=BENCHMARK_METRIC_FORMULAS["correlation"], sample_size=sample_size),
        "beta": _metric(beta, unit="ratio", formula=BENCHMARK_METRIC_FORMULAS["beta"], sample_size=sample_size),
        "alpha_annualized_pct": _metric(alpha * 100.0 if alpha is not None else None, unit="percent", formula=BENCHMARK_METRIC_FORMULAS["alpha_annualized_pct"], sample_size=sample_size),
        "tracking_error_pct": _metric(tracking_error * 100.0 if tracking_error is not None else None, unit="percent", formula=BENCHMARK_METRIC_FORMULAS["tracking_error_pct"], sample_size=sample_size),
        "information_ratio": _metric(information_ratio, unit="ratio", formula=BENCHMARK_METRIC_FORMULAS["information_ratio"], sample_size=sample_size),
    }
    return {
        "status": "ready",
        "metrics": metrics,
        "series": [
            {
                "trade_date": trade_date,
                "portfolio_value": _as_float(curve[index].get("portfolio_value"), initial_capital),
                "benchmark_value": benchmark_values[index],
                "portfolio_return_pct": portfolio_returns[index] * 100.0,
                "benchmark_return_pct": benchmark_returns[index] * 100.0,
                "excess_return_pct": active_returns[index] * 100.0,
            }
            for index, trade_date in enumerate(expected_dates)
        ],
        "provenance": {
            "status": "ready",
            "benchmark_code": benchmark_code,
            "source_ids": source_ids,
            "missing_dates": [],
            "base_date": expected_dates[0],
            "base_close": base_close,
        },
        "quality": {
            "status": "ready",
            "expected_date_count": len(expected_dates),
            "observed_date_count": len(expected_dates),
            "missing_dates": [],
            "source_ids": source_ids,
        },
    }


def _position_analysis(positions: Iterable[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = [dict(position) for position in positions]
    returns_pct = [_as_float(row.get("return_pct")) for row in rows]
    weights = [_as_float(row.get("weight")) for row in rows]
    winners = [value for value in returns_pct if value > 0]
    losers = [value for value in returns_pct if value < 0]
    contributions = []
    for row in rows:
        weight = _as_float(row.get("weight"))
        return_pct = _as_float(row.get("return_pct"))
        contributions.append(
            {
                "stock_code": row.get("stock_code"),
                "canonical_name": row.get("canonical_name"),
                "weight": weight,
                "return_pct": return_pct,
                "contribution_pct": weight * return_pct,
                "is_stale_mark": int(row.get("is_stale_mark") or 0),
            }
        )
    contributions.sort(key=lambda row: row["contribution_pct"], reverse=True)
    hhi = sum(weight * weight for weight in weights)
    stats = {
        "position_count": _metric(len(rows), unit="count", formula="number of persisted positions", sample_size=len(rows)),
        "winner_count": _metric(len(winners), unit="count", formula="return_pct > 0", sample_size=len(rows)),
        "loser_count": _metric(len(losers), unit="count", formula="return_pct < 0", sample_size=len(rows)),
        "win_rate_pct": _metric(
            len(winners) / len(rows) * 100.0 if rows else None,
            unit="percent",
            formula="winning positions / persisted positions",
            sample_size=len(rows),
        ),
        "average_winner_pct": _metric(mean(winners) if winners else None, unit="percent", formula="mean(positive position returns)", sample_size=len(winners)),
        "average_loser_pct": _metric(mean(losers) if losers else None, unit="percent", formula="mean(negative position returns)", sample_size=len(losers)),
        "profit_loss_ratio": _metric(
            mean(winners) / abs(mean(losers)) if winners and losers and mean(losers) else None,
            unit="ratio",
            formula="average winner / abs(average loser)",
            sample_size=len(rows),
            reason=None if winners and losers and mean(losers) else "需要同时存在盈利和亏损持仓",
        ),
        "hhi": _metric(hhi if rows else None, unit="ratio", formula="sum(weight^2)", sample_size=len(rows)),
        "effective_position_count": _metric(1.0 / hhi if hhi else None, unit="count", formula="1 / HHI", sample_size=len(rows)),
        "top_10_weight_pct": _metric(sum(sorted(weights, reverse=True)[:10]) * 100.0, unit="percent", formula="sum of ten largest weights", sample_size=len(rows)),
        "contribution_sum_pct": _metric(sum(row["contribution_pct"] for row in contributions), unit="percent", formula="sum(weight * position return)", sample_size=len(rows)),
    }
    return stats, contributions


def analyze_backtest(
    equity_curve: Iterable[dict[str, Any]],
    positions: Iterable[dict[str, Any]] | None = None,
    *,
    initial_capital: float = 1.0,
    annualization_factor: int = ANNUALIZATION_FACTOR,
    risk_free_rate: float = DEFAULT_RISK_FREE_RATE,
    analytics_version: str = ANALYTICS_VERSION,
    benchmark_curve: Iterable[dict[str, Any]] | None = None,
    benchmark_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return deterministic metrics and series for one persisted backtest run."""

    curve = _sorted_curve(equity_curve)
    positions = list(positions or [])
    trading_days = len(curve)
    nav_values = [_as_float(point.get("portfolio_value"), initial_capital) for point in curve]
    daily_returns = _daily_returns(curve, initial_capital)
    final_nav = nav_values[-1] if nav_values else initial_capital
    cumulative_return = final_nav / initial_capital - 1.0 if initial_capital else None
    drawdowns, drawdown_info = _drawdown_series(curve, initial_capital)
    monthly = _monthly_returns(curve, initial_capital)
    rolling_risk = _rolling_risk_series(
        curve,
        daily_returns,
        annualization_factor=annualization_factor,
        risk_free_rate=risk_free_rate,
    )
    returns_pct = [value * 100.0 for value in daily_returns]
    rf_daily = (1.0 + risk_free_rate) ** (1.0 / annualization_factor) - 1.0 if annualization_factor else 0.0
    excess_returns = [value - rf_daily for value in daily_returns]

    annualization_reason = "交易日样本少于 2 天" if trading_days < MIN_ANNUALIZATION_OBSERVATIONS else ""
    annualized_return: float | None = None
    if trading_days >= MIN_ANNUALIZATION_OBSERVATIONS and final_nav > 0 and initial_capital > 0:
        annualized_return = (final_nav / initial_capital) ** (annualization_factor / trading_days) - 1.0
    volatility: float | None = None
    if len(daily_returns) >= 2:
        volatility = stdev(daily_returns) * sqrt(annualization_factor)
    downside_variance = mean([min(value - rf_daily, 0.0) ** 2 for value in daily_returns]) if daily_returns else None
    downside_volatility = sqrt(downside_variance) * sqrt(annualization_factor) if downside_variance is not None else None
    sharpe = (annualized_return - risk_free_rate) / volatility if annualized_return is not None and volatility else None
    sortino = (annualized_return - risk_free_rate) / downside_volatility if annualized_return is not None and downside_volatility else None
    max_drawdown = drawdown_info["max_drawdown"]
    calmar = annualized_return / abs(max_drawdown) if annualized_return is not None and max_drawdown else None
    var_95 = _percentile(daily_returns, 0.05) if len(daily_returns) >= 2 else None
    tail = [value for value in daily_returns if var_95 is not None and value <= var_95]
    cvar_95 = mean(tail) if tail else None
    latest_rolling = rolling_risk[-1] if rolling_risk else {}

    stale_count = sum(int(point.get("stale_mark_count") or 0) for point in curve)
    actual_count = sum(int(point.get("actual_price_count") or 0) for point in curve)
    marked_count = actual_count + stale_count
    partial_dates = sum(
        1 for point in curve if str(point.get("quality_status") or "").lower() == "partial" or int(point.get("stale_mark_count") or 0) > 0
    )
    cash_ratios = []
    invested_ratios = []
    exposure_series = []
    for point in curve:
        portfolio_value = _as_float(point.get("portfolio_value"), 0.0)
        cash_value = _as_float(point.get("cash_value"), 0.0)
        invested_value = _as_float(point.get("invested_value"), 0.0)
        divisor = portfolio_value if portfolio_value > 0 else 1.0
        cash_pct = cash_value / divisor * 100.0
        invested_pct = invested_value / divisor * 100.0
        stale_mark_pct = (
            int(point.get("stale_mark_count") or 0)
            / max(int(point.get("actual_price_count") or 0) + int(point.get("stale_mark_count") or 0), 1)
            * 100.0
        )
        cash_ratios.append(cash_pct)
        invested_ratios.append(invested_pct)
        exposure_series.append(
            {
                "trade_date": point["trade_date"],
                "cash_pct": cash_pct,
                "invested_pct": invested_pct,
                "stale_mark_pct": stale_mark_pct,
                "delayed_entry_count": int(point.get("delayed_entry_count") or 0),
            }
        )

    position_metrics, contributions = _position_analysis(positions)
    benchmark = _benchmark_analysis(
        curve,
        benchmark_curve,
        initial_capital=initial_capital,
        annualization_factor=annualization_factor,
        risk_free_rate=risk_free_rate,
        benchmark_metadata=benchmark_metadata,
    )
    contribution_error = None
    if cumulative_return is not None and positions:
        contribution_error = sum(row["contribution_pct"] for row in contributions) - cumulative_return * 100.0

    consistency_errors = 0
    previous = initial_capital
    for point in curve:
        nav = _as_float(point.get("portfolio_value"), previous)
        derived = nav / previous - 1.0 if previous else 0.0
        stored = point.get("daily_return_pct")
        if stored is not None and abs(derived * 100.0 - _as_float(stored)) > 1e-6:
            consistency_errors += 1
        previous = nav

    return {
        "analytics_version": analytics_version,
        "metrics": {
            "returns": {
                "cumulative_return_pct": _metric(cumulative_return * 100.0 if cumulative_return is not None else None, unit="percent", formula="final_nav / initial_nav - 1", sample_size=trading_days),
                "annualized_return_pct": _metric(annualized_return * 100.0 if annualized_return is not None else None, status="available" if annualized_return is not None else "not_available", unit="percent", formula="final_nav^(252 / trading_days) - 1", sample_size=trading_days, reason=None if annualized_return is not None else annualization_reason),
                "average_daily_return_pct": _metric(mean(returns_pct) if returns_pct else None, unit="percent", formula="mean(daily returns)", sample_size=len(returns_pct)),
                "best_day_pct": _metric(max(returns_pct) if returns_pct else None, unit="percent", formula="max(daily returns)", sample_size=len(returns_pct)),
                "worst_day_pct": _metric(min(returns_pct) if returns_pct else None, unit="percent", formula="min(daily returns)", sample_size=len(returns_pct)),
            },
            "risk": {
                "annualized_volatility_pct": _metric(volatility * 100.0 if volatility is not None else None, status="available" if volatility is not None else "not_available", unit="percent", formula="std(daily returns) * sqrt(252)", sample_size=len(daily_returns), reason=None if volatility is not None else "交易日样本少于 2 天"),
                "downside_volatility_pct": _metric(downside_volatility * 100.0 if downside_volatility else None, status="available" if downside_volatility else "not_available", unit="percent", formula="sqrt(mean(min(excess return, 0)^2)) * sqrt(252)", sample_size=len(daily_returns), reason=None if downside_volatility else "没有足够的下行波动样本"),
                "sharpe": _metric(sharpe, status="available" if sharpe is not None else "not_available", unit="ratio", formula="(annualized return - risk free rate) / annualized volatility", sample_size=trading_days, reason=None if sharpe is not None else "年化收益或波动率不可用"),
                "sortino": _metric(sortino, status="available" if sortino is not None else "not_available", unit="ratio", formula="(annualized return - risk free rate) / downside volatility", sample_size=trading_days, reason=None if sortino is not None else "年化收益或下行波动率不可用"),
                "max_drawdown_pct": _metric(max_drawdown * 100.0, unit="percent", formula="min(nav / rolling peak - 1)", sample_size=trading_days),
                "max_drawdown_peak_date": drawdown_info["peak_date"],
                "max_drawdown_trough_date": drawdown_info["trough_date"],
                "max_drawdown_recovery_date": drawdown_info["recovery_date"],
                "calmar": _metric(calmar, status="available" if calmar is not None else "not_available", unit="ratio", formula="annualized return / abs(max drawdown)", sample_size=trading_days, reason=None if calmar is not None else "年化收益或最大回撤不可用"),
                "historical_var_95_pct": _metric(var_95 * 100.0 if var_95 is not None else None, status="available" if var_95 is not None else "not_available", unit="percent", formula="5th percentile of daily returns", sample_size=len(daily_returns), reason=None if var_95 is not None else "交易日样本少于 2 天"),
                "historical_cvar_95_pct": _metric(cvar_95 * 100.0 if cvar_95 is not None else None, status="available" if cvar_95 is not None else "not_available", unit="percent", formula="mean(returns <= historical VaR 95%)", sample_size=len(tail), reason=None if cvar_95 is not None else "没有足够的尾部样本"),
                "rolling_volatility_20_last_pct": _metric(latest_rolling.get("volatility_20_pct"), status="available" if latest_rolling.get("volatility_20_pct") is not None else "not_available", unit="percent", formula="std(last 20 daily returns) * sqrt(252)", sample_size=int(latest_rolling.get("sample_20") or 0), reason=None if latest_rolling.get("volatility_20_pct") is not None else "最近 20 个交易日样本不足"),
                "rolling_sharpe_20_last": _metric(latest_rolling.get("sharpe_20"), status="available" if latest_rolling.get("sharpe_20") is not None else "not_available", unit="ratio", formula="mean(excess daily return) / std(daily return) * sqrt(252), last 20 days", sample_size=int(latest_rolling.get("sample_20") or 0), reason=None if latest_rolling.get("sharpe_20") is not None else "最近 20 个交易日样本不足或波动率为 0"),
                "rolling_volatility_60_last_pct": _metric(latest_rolling.get("volatility_60_pct"), status="available" if latest_rolling.get("volatility_60_pct") is not None else "not_available", unit="percent", formula="std(last 60 daily returns) * sqrt(252)", sample_size=int(latest_rolling.get("sample_60") or 0), reason=None if latest_rolling.get("volatility_60_pct") is not None else "最近 60 个交易日样本不足"),
                "rolling_sharpe_60_last": _metric(latest_rolling.get("sharpe_60"), status="available" if latest_rolling.get("sharpe_60") is not None else "not_available", unit="ratio", formula="mean(excess daily return) / std(daily return) * sqrt(252), last 60 days", sample_size=int(latest_rolling.get("sample_60") or 0), reason=None if latest_rolling.get("sharpe_60") is not None else "最近 60 个交易日样本不足或波动率为 0"),
            },
            "exposure": {
                "average_invested_pct": _metric(mean(invested_ratios) if invested_ratios else None, unit="percent", formula="mean(invested value / portfolio value)", sample_size=trading_days),
                "average_cash_pct": _metric(mean(cash_ratios) if cash_ratios else None, unit="percent", formula="mean(cash value / portfolio value)", sample_size=trading_days),
                "max_cash_pct": _metric(max(cash_ratios) if cash_ratios else None, unit="percent", formula="max(cash value / portfolio value)", sample_size=trading_days),
                "actual_mark_pct": _metric(actual_count / marked_count * 100.0 if marked_count else None, unit="percent", formula="actual price observations / all marked observations", sample_size=marked_count),
                "stale_mark_pct": _metric(stale_count / marked_count * 100.0 if marked_count else 0.0, unit="percent", formula="stale marks / all marked observations", sample_size=marked_count),
                "partial_date_count": _metric(partial_dates, unit="count", formula="dates with partial valuation or stale marks", sample_size=trading_days),
            },
            "positions": position_metrics,
            "benchmark": benchmark["metrics"],
        },
        "series": {
            "nav": [
                {"trade_date": point["trade_date"], "portfolio_value": _as_float(point.get("portfolio_value"), initial_capital), "daily_return_pct": returns_pct[index]}
                for index, point in enumerate(curve)
            ],
            "drawdown": drawdowns,
            "monthly_returns": monthly,
            "rolling_risk": rolling_risk,
            "daily_return_distribution": {
                "histogram": _histogram(returns_pct),
                "p5_pct": _percentile(returns_pct, 0.05),
                "median_pct": _percentile(returns_pct, 0.50),
                "p95_pct": _percentile(returns_pct, 0.95),
                "positive_count": sum(value > 0 for value in returns_pct),
                "negative_count": sum(value < 0 for value in returns_pct),
            },
            "exposure": exposure_series,
            "contributions": contributions,
            "benchmark": benchmark["series"],
        },
        "provenance": {
            "analytics_version": analytics_version,
            "annualization_factor": annualization_factor,
            "risk_free_rate": risk_free_rate,
            "initial_capital": initial_capital,
            "price_mode": "inherited_from_backtest_run",
            "cost_model": "inherited_from_backtest_run",
            "benchmark_status": benchmark["status"],
            "benchmark": benchmark["provenance"],
        },
        "quality": {
            "status": "partial" if partial_dates else "passed",
            "trading_days": trading_days,
            "curve_start_date": curve[0]["trade_date"] if curve else None,
            "curve_end_date": curve[-1]["trade_date"] if curve else None,
            "stale_mark_count": stale_count,
            "actual_price_count": actual_count,
            "partial_date_count": partial_dates,
            "daily_return_consistency_error_count": consistency_errors,
            "contribution_reconciliation_error_pct": contribution_error,
            "benchmark_status": benchmark["status"],
            "benchmark_quality": benchmark["quality"],
            "warnings": (["存在停牌沿用估值日期"] if partial_dates else []) + (["存储日收益与净值推导不一致"] if consistency_errors else []) + (["benchmark coverage is incomplete; benchmark metrics are unavailable"] if benchmark["status"] != "ready" else []),
        },
    }
