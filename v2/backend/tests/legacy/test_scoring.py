from fastapi.testclient import TestClient

from app.main import app
from app.scoring import explainable
from app.scoring.explainable import compute_stock_alpha_score, compute_stock_fact_score


def test_compute_stock_alpha_score_is_domain_aware_and_partial_when_inputs_are_missing():
    profile = {
        "profile_at": "2026-08-14T16:00:00+00:00",
        "daily_summary": {"return_20d": 12, "return_60d": 24},
        "financial_summary": {"netprofit_yoy": 35, "debt_to_assets": 42},
        "quote": {"amount": 600000, "pct_change": 4.2},
        "source_summary": [
            {"label": "stock_daily", "ok": True, "source_id": "fake/daily", "latest_date": "2026-08-14"},
            {"label": "financial", "ok": True, "source_id": "fake/financial", "latest_date": "2026-06-30"},
            {"label": "realtime_quote", "ok": True, "source_id": "fake/quote", "latest_date": "2026-08-14"},
        ],
    }
    result = compute_stock_alpha_score(
        profile,
        context={
            "domain_id": "minor_metals_all",
            "chain_node_id": "ndfeb_magnet",
            "chain_node_name": "钕铁硼永磁",
            "source_id": "domain_chain:minor_metals_all",
            "mapped_to_chain": True,
        },
    )

    assert result["score_version"] == "stock_alpha_rule_v1"
    assert result["score_type"] == "stock_alpha"
    assert len(result["factors"]) == 7
    assert result["quality_status"] == "partial"
    assert "valuation" in result["missing_items"]
    assert "theme_purity" in result["source_quality"]["proxy_factor_ids"]
    assert result["context"]["chain_node_id"] == "ndfeb_magnet"


def test_compute_stock_alpha_score_never_reads_retired_text_adjustment(monkeypatch):
    monkeypatch.setattr(
        explainable,
        "build_text_formal_input",
        lambda **_: (_ for _ in ()).throw(AssertionError("retired text input must not be read")),
        raising=False,
    )
    result = compute_stock_alpha_score(
        {
            "symbol": "600499.SH",
            "profile_at": "2026-08-14T16:00:00+00:00",
            "daily_summary": {"return_20d": 12, "return_60d": 24},
            "financial_summary": {"netprofit_yoy": 35, "debt_to_assets": 42},
            "quote": {"amount": 600000, "pct_change": 4.2},
            "source_summary": [],
        },
        context={"mapped_to_chain": True},
    )

    assert "text_adjustment" not in result
    assert "base_total_score" not in result
    assert result["total_score"] == round(sum(round(f["score"] * f["weight"], 4) for f in result["factors"]), 4)


def test_financial_boundary_does_not_generate_a_pseudo_score():
    profile = {
        "profile_at": "2026-09-10T16:00:00+00:00",
        "financial_boundary": {
            "is_boundary": True,
            "cells": [{"report_period": "2026-06-30", "field": "netprofit_yoy"}],
        },
        "daily_summary": {"return_20d": 80, "return_60d": 120},
        "financial_summary": {"netprofit_yoy": None, "debt_to_assets": None},
        "quote": {"amount": 999999, "pct_change": 9.9},
        "source_summary": [],
    }

    alpha = compute_stock_alpha_score(profile, context={"mapped_to_chain": True})
    regular = compute_stock_fact_score(profile, {})

    for result in (alpha, regular):
        assert result["total_score"] is None
        assert result["rating"] is None
        assert result["factors"] == []
        assert result["input_status"] == "individual_boundary"
        assert result["source_quality"]["quality_status"] == "individual_boundary"


def test_compute_stock_alpha_score_uses_persisted_valuation_fact():
    profile = {
        "profile_at": "2026-09-10T16:00:00+00:00",
        "daily_summary": {"return_20d": 12, "return_60d": 24},
        "financial_summary": {"netprofit_yoy": 35, "debt_to_assets": 42},
        "quote": {"amount": 600000, "pct_change": 4.2},
        "fact_evidence": {
            "trade_date": "2026-09-10",
            "facts": {
                "valuation": {
                    "key": "valuation",
                    "label": "每日估值与流动性",
                    "status": "passed",
                    "row_count": 1,
                    "latest_date": "2026-09-10",
                    "source_ids": ["tushare/daily_basic"],
                    "rows": [{"pe_ttm": 22.5, "pb": 2.3}],
                }
            },
        },
        "source_summary": [],
    }
    result = compute_stock_alpha_score(
        profile,
        context={"mapped_to_chain": True, "role": "core_mid"},
    )

    valuation = next(item for item in result["factors"] if item["factor_id"] == "valuation")
    assert valuation["missing"] is False
    assert valuation["source_field"] == "fact_evidence.valuation.pe_ttm / pb"
    assert result["source_quality"]["fact_trade_date"] == "2026-09-10"
    assert result["quality_status"] == "usable_with_proxy"


def test_mapped_stock_without_role_is_usable_with_neutral_role_proxy():
    result = compute_stock_alpha_score(
        {
            "daily_summary": {"return_20d": 12, "return_60d": 24},
            "financial_summary": {"netprofit_yoy": 35, "debt_to_assets": 42},
            "quote": {"amount": 600000, "pct_change": 4.2},
            "fact_evidence": {
                "facts": {
                    "valuation": {
                        "key": "valuation",
                        "status": "passed",
                        "row_count": 1,
                        "source_ids": ["tushare/daily_basic"],
                        "rows": [{"pe_ttm": 22.5, "pb": 2.3}],
                    }
                }
            },
            "source_summary": [],
        },
        context={"mapped_to_chain": True},
    )

    leader = next(item for item in result["factors"] if item["factor_id"] == "leader_score")
    assert leader["missing"] is False
    assert leader["raw_value"]["proxy"] is True
    assert result["quality_status"] == "usable_with_proxy"


