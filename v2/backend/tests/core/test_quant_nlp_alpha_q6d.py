"""Core unit tests for SOP 16 Package Q6D: Local GPU Financial NLP Alternative Factor Factory.

Uses an injectable deterministic lightweight CPU semantic encoder (0 network, 0 paid LLM tokens)
to rigorously verify:
1. Strict ADR-14 `available_date` anti-lookahead (T+1 documents NEVER leak into T day features).
2. News novelty: duplicate/copied news -> novelty ~= 0; brand-new topic -> novelty >> 0.
3. Analyst dispersion: bullish consensus across orgs -> dispersion ~= 0; bullish vs bearish split -> high dispersion.
4. Report sentiment delta: transition from negative prior 60d to positive recent 20d -> positive delta.
5. Parquet persistence & seamless registration into `quant_factor_v1` + catalog endpoint.
"""
from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from app.api.quant_studio import api_nlp_alpha_catalog
from app.db.connection import get_conn, init_db
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.nlp_alpha_factors import (
    NlpAlphaBuildRequest,
    build_nlp_alpha_factors,
    list_nlp_alpha_catalog,
)


pytestmark = pytest.mark.core


def _deterministic_financial_encoder(texts: list[str]) -> np.ndarray:
    """Deterministic 4-D semantic unit-vector encoder for offline unit testing."""
    # Axis 0: Bullish/Positive; Axis 1: Bearish/Negative; Axis 2: Topic A (AI Server); Axis 3: Topic B (Biotech)
    vecs = np.zeros((len(texts), 4), dtype=np.float32)
    for i, raw in enumerate(texts):
        t = str(raw).lower()
        if any(k in t for k in ("超预期", "买入", "盈利能力", "earnings beat", "bullish", "利好", "高增")):
            vecs[i, 0] += 1.0
        if any(k in t for k in ("低于预期", "亏损", "下调", "earnings miss", "bearish", "利空", "暴雷")):
            vecs[i, 1] += 1.0
        if any(k in t for k in ("液冷", "算力", "gpu", "服务器")):
            vecs[i, 2] += 1.0
        if any(k in t for k in ("创新药", "临床", "fda", "生物医药")):
            vecs[i, 3] += 1.0
        if float(np.linalg.norm(vecs[i])) < 1e-6:
            vecs[i] = np.array([0.5, 0.5, 0.5, 0.5], dtype=np.float32)
    return vecs


def _isolated_quant_cfg(tmp_path) -> QuantStudioConfig:
    return QuantStudioConfig(
        qdc_root=tmp_path / "empty_qdc",
        quant_lake_root=tmp_path / "quant_lake",
        market_db_path=None,
        app_db_path=tmp_path / "isolated-v2.db",
    )


def test_nlp_available_date_strict_anti_lookahead(tmp_path) -> None:
    init_db()
    cfg = _isolated_quant_cfg(tmp_path)

    # Full dataset includes a huge bearish shock on T+1 (2026-01-21)
    reports_full = pl.DataFrame(
        [
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-10", "org_name": "OrgA", "text_content": "业绩超预期买入评级"},
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-20", "org_name": "OrgB", "text_content": "盈利能力持续改善利好"},
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-21", "org_name": "OrgC", "text_content": "业绩大幅低于预期暴雷下调"},
        ]
    )
    reports_trunc = reports_full.filter(pl.col("available_date") <= "2026-01-20")

    news_full = pl.DataFrame(
        [
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-10", "news_id": "n1", "text_content": "液冷算力服务器订单"},
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-20", "news_id": "n2", "text_content": "液冷算力服务器扩容"},
            {"instrument_id": "600519.XSHG", "available_date": "2026-01-21", "news_id": "n3", "text_content": "创新药临床FDA突破"},
        ]
    )
    news_trunc = news_full.filter(pl.col("available_date") <= "2026-01-20")

    req = NlpAlphaBuildRequest(start_date="2026-01-01", end_date="2026-01-25", register_in_db=False)
    build_nlp_alpha_factors(
        req,
        quant_config=cfg,
        custom_encoder=_deterministic_financial_encoder,
        reports_df_override=reports_full,
        news_df_override=news_full,
    )
    full_sent = pl.read_parquet(cfg.factors_dir / "nlp_report_sentiment_delta" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")
    full_disp = pl.read_parquet(cfg.factors_dir / "nlp_analyst_dispersion" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")
    full_nov = pl.read_parquet(cfg.factors_dir / "nlp_news_novelty" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")

    cfg2 = QuantStudioConfig(
        qdc_root=tmp_path / "empty_qdc2",
        quant_lake_root=tmp_path / "quant_lake2",
        market_db_path=None,
        app_db_path=tmp_path / "isolated-v2.db",
    )
    build_nlp_alpha_factors(
        req,
        quant_config=cfg2,
        custom_encoder=_deterministic_financial_encoder,
        reports_df_override=reports_trunc,
        news_df_override=news_trunc,
    )
    trunc_sent = pl.read_parquet(cfg2.factors_dir / "nlp_report_sentiment_delta" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")
    trunc_disp = pl.read_parquet(cfg2.factors_dir / "nlp_analyst_dispersion" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")
    trunc_nov = pl.read_parquet(cfg2.factors_dir / "nlp_news_novelty" / "v1.parquet").filter(pl.col("trade_day") == "2026-01-20")

    # Exact identity on T=2026-01-20: T+1 bearish report & biotech news have ZERO effect on T
    assert abs(float(full_sent["raw_value"][0]) - float(trunc_sent["raw_value"][0])) < 1e-12
    assert abs(float(full_disp["raw_value"][0]) - float(trunc_disp["raw_value"][0])) < 1e-12
    assert abs(float(full_nov["raw_value"][0]) - float(trunc_nov["raw_value"][0])) < 1e-12


def test_nlp_sentiment_dispersion_and_novelty_semantics(tmp_path) -> None:
    init_db()
    cfg = _isolated_quant_cfg(tmp_path)

    reports = pl.DataFrame(
        [
            # Stock A: prior negative -> recent bullish (positive sentiment delta) & unanimous bullish orgs (low dispersion)
            {"instrument_id": "000001.XSHE", "available_date": "2025-12-01", "org_name": "Org1", "text_content": "业绩低于预期亏损下调"},
            {"instrument_id": "000001.XSHE", "available_date": "2026-01-15", "org_name": "Org1", "text_content": "业绩超预期买入高增"},
            {"instrument_id": "000001.XSHE", "available_date": "2026-01-16", "org_name": "Org2", "text_content": "业绩超预期买入利好"},
            # Stock B: bullish vs bearish split across 2 orgs (high semantic dispersion)
            {"instrument_id": "000002.XSHE", "available_date": "2026-01-15", "org_name": "Org1", "text_content": "业绩超预期买入高增"},
            {"instrument_id": "000002.XSHE", "available_date": "2026-01-16", "org_name": "Org2", "text_content": "业绩大幅低于预期亏损暴雷下调"},
        ]
    )

    news = pl.DataFrame(
        [
            # Stock A: repeated/copied AI server news -> novelty ~= 0
            {"instrument_id": "000001.XSHE", "available_date": "2026-01-05", "news_id": "a1", "text_content": "液冷算力服务器订单增长"},
            {"instrument_id": "000001.XSHE", "available_date": "2026-01-10", "news_id": "a2", "text_content": "液冷算力服务器订单增长"},
            {"instrument_id": "000001.XSHE", "available_date": "2026-01-16", "news_id": "a3", "text_content": "液冷算力服务器订单增长"},
            # Stock B: historical AI server news, then brand-new biotech FDA catalyst -> high novelty
            {"instrument_id": "000002.XSHE", "available_date": "2026-01-05", "news_id": "b1", "text_content": "液冷算力服务器订单增长"},
            {"instrument_id": "000002.XSHE", "available_date": "2026-01-16", "news_id": "b2", "text_content": "创新药临床FDA获批突破"},
        ]
    )

    req = NlpAlphaBuildRequest(start_date="2026-01-01", end_date="2026-01-31", register_in_db=True)
    res = build_nlp_alpha_factors(
        req,
        quant_config=cfg,
        custom_encoder=_deterministic_financial_encoder,
        reports_df_override=reports,
        news_df_override=news,
    )
    assert res["status"] == "succeeded"
    assert res["zero_token_cost"] is True
    assert len(res["factors"]) == 3

    sent_df = pl.read_parquet(cfg.factors_dir / "nlp_report_sentiment_delta" / "v1.parquet")
    disp_df = pl.read_parquet(cfg.factors_dir / "nlp_analyst_dispersion" / "v1.parquet")
    nov_df = pl.read_parquet(cfg.factors_dir / "nlp_news_novelty" / "v1.parquet")

    # 1. Sentiment delta positive for Stock A turnaround (prior negative -> recent positive)
    sent_a = float(
        sent_df.filter((pl.col("instrument_id") == "000001.XSHE") & (pl.col("trade_day") == "2026-01-16"))["raw_value"][0]
    )
    assert sent_a > 1.0

    # 2. Analyst dispersion: consensus Stock A ~= 0, opposing Stock B >> Stock A
    disp_a = float(
        disp_df.filter((pl.col("instrument_id") == "000001.XSHE") & (pl.col("trade_day") == "2026-01-16"))["raw_value"][0]
    )
    disp_b = float(
        disp_df.filter((pl.col("instrument_id") == "000002.XSHE") & (pl.col("trade_day") == "2026-01-16"))["raw_value"][0]
    )
    assert disp_a < 0.05
    assert disp_b > 0.80
    assert disp_b > disp_a + 0.7

    # 3. News novelty: copied news Stock A ~= 0, brand-new topic Stock B >> Stock A
    nov_a = float(
        nov_df.filter((pl.col("instrument_id") == "000001.XSHE") & (pl.col("trade_day") == "2026-01-16"))["raw_value"][0]
    )
    nov_b = float(
        nov_df.filter((pl.col("instrument_id") == "000002.XSHE") & (pl.col("trade_day") == "2026-01-16"))["raw_value"][0]
    )
    assert nov_a < 0.05
    assert nov_b > 0.80

    # 4. Seamless registration into quant_factor_v1 + catalog check
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT factor_id, category, compute_mode FROM quant_factor_v1 WHERE category = 'nlp_alpha' ORDER BY factor_id"
        ).fetchall()
    finally:
        conn.close()
    assert [r["factor_id"] for r in rows] == [
        "nlp_analyst_dispersion",
        "nlp_news_novelty",
        "nlp_report_sentiment_delta",
    ]
    cat = list_nlp_alpha_catalog(quant_config=cfg)
    assert cat["count"] == 3
    assert all(item["cached"] for item in cat["items"])
    api_cat = api_nlp_alpha_catalog()
    assert api_cat["count"] == 3
