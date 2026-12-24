"""Core offline unit tests for Wave 3 Package R5 0-LLM Anomaly & Divergence Signals."""
from __future__ import annotations

import pytest

from app.stock_research.anomaly_signals import evaluate_stock_anomaly_signals

pytestmark = pytest.mark.core


def test_r5_unlock_overhang_and_growth_valuation_mismatch():
    sigs = evaluate_stock_anomaly_signals(
        {
            "unlock_ratio_30d_pct": 5.4,
            "revenue_yoy_pct": 38.2,
            "netprofit_yoy_pct": 42.0,
            "pe_3y_percentile": 18.0,
        }
    )
    codes = [s["code"] for s in sigs]
    assert "unlock_overhang_near" in codes
    assert "growth_valuation_mismatch" in codes
    assert sigs[0]["tone"] == "risk"
    assert "5.4%" in sigs[0]["evidence"]
    assert "18%" in sigs[1]["evidence"]


def test_r5_high_level_divergence_and_bottom_chip_accumulation():
    div = evaluate_stock_anomaly_signals(
        {
            "pct_5d": 8.5,
            "main_net_5d_yuan": -2.5e8,
            "winner_rate_pct": 88.0,
        }
    )
    assert [s["code"] for s in div] == ["high_level_divergence"]
    assert div[0]["tone"] == "warning"

    acc = evaluate_stock_anomaly_signals(
        {
            "pct_20d": -7.2,
            "etf_passive_5d_yuan": 1.2e8,
            "holder_num_delta_pct": -4.5,
        }
    )
    assert [s["code"] for s in acc] == ["bottom_chip_accumulation"]
    assert acc[0]["tone"] == "bullish"


def test_r5_mainline_resonance_and_max_3_signal_cap():
    sigs = evaluate_stock_anomaly_signals(
        {
            "unlock_ratio_30d_pct": 4.0,
            "revenue_yoy_pct": 35.0,
            "pe_3y_percentile": 20.0,
            "pct_5d": 6.0,
            "pct_20d": 15.0,
            "main_net_5d_yuan": 3.0e8,
            "sector_rrg_leading": True,
        }
    )
    assert len(sigs) <= 3
    codes = [s["code"] for s in sigs]
    assert "mainline_resonance" in codes


def test_r5_empty_or_null_metrics_return_empty_list():
    assert evaluate_stock_anomaly_signals({}) == []
    assert evaluate_stock_anomaly_signals({"pe_3y_percentile": None, "pct_5d": None}) == []
