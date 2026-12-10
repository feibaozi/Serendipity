from __future__ import annotations

import pytest

from app.backtests.analytics import analyze_backtest


def test_analytics_returns_and_drawdown_are_deterministic():
    result = analyze_backtest(
        [
            {"trade_date": "2026-01-02", "portfolio_value": 1.10, "daily_return_pct": 10.0, "actual_price_count": 2},
            {"trade_date": "2026-01-05", "portfolio_value": 0.99, "daily_return_pct": -10.0, "actual_price_count": 2},
            {"trade_date": "2026-01-06", "portfolio_value": 1.10, "daily_return_pct": 11.1111111111, "actual_price_count": 2},
        ],
        [
            {"stock_code": "000001", "canonical_name": "甲", "weight": 0.5, "return_pct": 20.0},
            {"stock_code": "000002", "canonical_name": "乙", "weight": 0.5, "return_pct": -2.0},
        ],
    )

    metrics = result["metrics"]
    assert round(metrics["returns"]["cumulative_return_pct"]["value"], 4) == 10.0
    assert round(metrics["risk"]["max_drawdown_pct"]["value"], 4) == -10.0
    assert metrics["risk"]["max_drawdown_trough_date"] == "2026-01-05"
    assert metrics["risk"]["max_drawdown_recovery_date"] == "2026-01-06"
    assert round(metrics["positions"]["win_rate_pct"]["value"], 4) == 50.0
    assert round(metrics["positions"]["hhi"]["value"], 4) == 0.5
    assert round(metrics["positions"]["effective_position_count"]["value"], 4) == 2.0
    assert result["quality"]["status"] == "passed"


def test_single_day_does_not_fake_annualized_risk_metrics():
    result = analyze_backtest(
        [{"trade_date": "2026-01-02", "portfolio_value": 1.02, "daily_return_pct": 2.0}],
    )

    risk = result["metrics"]["risk"]
    returns = result["metrics"]["returns"]
    assert returns["cumulative_return_pct"]["value"] == pytest.approx(2.0)
    assert returns["annualized_return_pct"]["status"] == "not_available"
    assert risk["annualized_volatility_pct"]["status"] == "not_available"
    assert risk["sharpe"]["status"] == "not_available"
    assert risk["historical_var_95_pct"]["status"] == "not_available"


def test_partial_marks_are_visible_in_quality_and_exposure_series():
    result = analyze_backtest(
        [
            {"trade_date": "2026-01-02", "portfolio_value": 1.0, "daily_return_pct": 0.0, "actual_price_count": 1, "stale_mark_count": 1, "quality_status": "partial", "cash_value": 0.25, "invested_value": 0.75},
            {"trade_date": "2026-01-05", "portfolio_value": 1.01, "daily_return_pct": 1.0, "actual_price_count": 2, "stale_mark_count": 0, "quality_status": "passed", "cash_value": 0.0, "invested_value": 1.01},
        ],
    )

    assert result["quality"]["status"] == "partial"
    assert result["quality"]["stale_mark_count"] == 1
    assert result["metrics"]["exposure"]["partial_date_count"]["value"] == 1
    assert result["series"]["exposure"][0]["stale_mark_pct"] == 50.0


def test_rolling_risk_preserves_insufficient_windows_and_calculates_full_window():
    curve = [
        {"trade_date": f"2026-02-{index:02d}", "portfolio_value": 1.0 + index * 0.001, "daily_return_pct": 0.1}
        for index in range(1, 22)
    ]
    result = analyze_backtest(curve)
    rolling = result["series"]["rolling_risk"]
    assert rolling[0]["volatility_20_pct"] is None
    assert rolling[18]["volatility_20_pct"] is None
    assert rolling[19]["volatility_20_pct"] is not None
    assert rolling[20]["sample_20"] == 20
    assert result["metrics"]["risk"]["rolling_volatility_60_last_pct"]["status"] == "not_available"


def test_benchmark_metrics_align_and_reconcile_with_portfolio_curve():
    result = analyze_backtest(
        [
            {"trade_date": "2026-08-03", "portfolio_value": 1.0},
            {"trade_date": "2026-08-04", "portfolio_value": 1.1},
            {"trade_date": "2026-08-05", "portfolio_value": 1.21},
        ],
        benchmark_curve=[
            {"trade_date": "2026-08-03", "close": 100.0, "source_id": "fake/index"},
            {"trade_date": "2026-08-04", "close": 105.0, "source_id": "fake/index"},
            {"trade_date": "2026-08-05", "close": 110.25, "source_id": "fake/index"},
        ],
        benchmark_metadata={
            "status": "ready",
            "benchmark_code": "000300.SH",
            "source_ids": ["fake/index"],
        },
    )

    benchmark = result["metrics"]["benchmark"]
    assert result["provenance"]["benchmark_status"] == "ready"
    assert benchmark["benchmark_cumulative_return_pct"]["value"] == pytest.approx(10.25)
    assert benchmark["excess_return_pct"]["value"] == pytest.approx(10.75)
    assert benchmark["beta"]["value"] == pytest.approx(2.0)
    assert benchmark["correlation"]["value"] == pytest.approx(1.0)
    assert result["series"]["benchmark"][-1]["benchmark_value"] == pytest.approx(1.1025)


def test_benchmark_metrics_are_blocked_when_one_portfolio_date_is_missing():
    result = analyze_backtest(
        [
            {"trade_date": "2026-08-03", "portfolio_value": 1.0},
            {"trade_date": "2026-08-04", "portfolio_value": 1.1},
        ],
        benchmark_curve=[{"trade_date": "2026-08-03", "close": 100.0}],
        benchmark_metadata={"status": "blocked", "reason": "benchmark_coverage_incomplete"},
    )

    benchmark = result["metrics"]["benchmark"]
    assert result["provenance"]["benchmark_status"] == "blocked"
    assert benchmark["beta"]["status"] == "not_available"
    assert result["quality"]["benchmark_quality"]["missing_dates"] == ["2026-08-04"]
