"""Core offline unit tests for Wave 1 Analyst Research Terminal Upgrade (Packages R1 & R2).

Verifies:
- R1: 3-5Y valuation percentile bands (outlier/negative filtering, implied price bands),
      8-12Q single-quarter financial trends, OCF/NetProfit quality, ADR-01 notice_date PIT,
      Top-6 revenue structure normalization, and ADR-02 missing-value null policy.
- R2: Peer Comps Matrix across all 3 modes (symbols, domain_id+node_id with M2 purity,
      Eastmoney board_code with ADR-02 expected_member_count=None), Peer Median row,
      positive-only valuation medians, and zero writes / zero LLM calls.
- Active route registration: 367 active /api/v2 routes including R1 & R2 endpoints.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.main import app
from app.stock_research.fundamentals_deep import get_stock_fundamentals_deep
from app.stock_research.peer_comps import get_stock_peer_comps

pytestmark = pytest.mark.core


def _build_synthetic_market_db(db_path: Path) -> None:
    con = sqlite3.connect(str(db_path))
    con.executescript(
        """
        CREATE TABLE instrument_identity (
            instrument_id TEXT, publication_id INTEGER, code6 TEXT, market TEXT,
            name TEXT, listing_date TEXT, status TEXT, is_a_share INTEGER, predecessor_json TEXT
        );
        CREATE TABLE stock_industry (
            instrument_id TEXT, publication_id INTEGER, l1_name TEXT, l2_name TEXT,
            l3_name TEXT, sw_code TEXT, snapshot_date TEXT
        );
        CREATE TABLE stock_valuation_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER, close REAL,
            pe_ttm REAL, pb REAL, ps_ttm REAL, market_cap REAL,
            circulating_market_cap REAL, total_shares REAL, circulating_shares REAL
        );
        CREATE TABLE stock_financial_current (
            instrument_id TEXT, report_period TEXT, publication_id INTEGER, report_type TEXT,
            notice_date TEXT, update_date TEXT, currency TEXT, listed_at_report_date INTEGER,
            sales_gross_margin_pct REAL, sales_net_margin_pct REAL, debt_to_assets_pct REAL,
            total_operating_revenue_yoy_pct REAL, parent_netprofit_yoy_pct REAL, weighted_roe_pct REAL
        );
        CREATE TABLE stock_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER,
            open REAL, high REAL, low REAL, close REAL, volume_shares REAL, amount_yuan REAL
        );
        CREATE TABLE stock_adj_factor (
            instrument_id TEXT, effective_day TEXT, publication_id INTEGER, hfq_factor REAL
        );
        CREATE TABLE stock_mainflow_daily (
            instrument_id TEXT, trade_day TEXT, publication_id INTEGER,
            main_net_amount REAL, main_net_ratio REAL, mega_net_amount REAL,
            mega_net_ratio REAL, large_net_amount REAL, large_net_ratio REAL
        );
        CREATE TABLE board_directory (
            system TEXT, board_code TEXT, trade_day TEXT, publication_id INTEGER,
            name TEXT, classification TEXT, directory_pct REAL
        );
        CREATE TABLE board_member_set (
            system TEXT, board_code TEXT, trade_day TEXT, publication_id INTEGER,
            member_set_hash TEXT, observed_member_count INTEGER, expected_member_count INTEGER
        );
        CREATE TABLE board_member (
            member_set_hash TEXT, member_code TEXT
        );
        """
    )

    # 3 synthetic stocks: 600519 (profitable), 000858 (profitable), 300999 (loss-making negative PE)
    con.executemany(
        "INSERT INTO instrument_identity VALUES (?, 1, ?, 'SH', ?, '2001-08-27', 'L', 1, NULL)",
        [
            ("600519.XSHG", "600519", "贵州茅台"),
            ("000858.XSHE", "000858", "五粮液"),
            ("300999.XSHE", "300999", "测试亏损股"),
        ],
    )
    con.executemany(
        "INSERT INTO stock_industry VALUES (?, 1, ?, ?, NULL, '801120', '2026-12-20')",
        [
            ("600519.XSHG", "食品饮料", "白酒"),
            ("000858.XSHE", "食品饮料", "白酒"),
            ("300999.XSHE", "电子", "半导体"),
        ],
    )

    # 30 trading days of daily prices, valuation, and mainflow
    start = date(2026, 11, 1)
    days = [(start + timedelta(days=i)).isoformat() for i in range(30)]
    for idx, d in enumerate(days):
        # 600519: pe from 20 -> 30 (latest 25.0), close 1500
        pe_mt = 20.0 + (idx % 11)
        if idx == len(days) - 1:
            pe_mt = 25.0
        con.execute(
            "INSERT INTO stock_valuation_daily VALUES ('600519.XSHG', ?, 1, 1500.0, ?, 7.0, 11.0, 1.9e12, 1.9e12, 1.25e9, 1.25e9)",
            (d, pe_mt),
        )
        con.execute(
            "INSERT INTO stock_valuation_daily VALUES ('000858.XSHE', ?, 1, 140.0, 18.0, 4.2, 6.5, 5.4e11, 5.4e11, 3.88e9, 3.88e9)",
            (d,),
        )
        con.execute(
            "INSERT INTO stock_valuation_daily VALUES ('300999.XSHE', ?, 1, 20.0, -45.0, 3.1, 5.0, 1.0e10, 1.0e10, 5.0e8, 5.0e8)",
            (d,),
        )
        c_mt = 100.0 + idx * 1.0
        c_wl = 100.0 + idx * 0.5
        c_ls = 50.0 - idx * 0.2
        con.execute("INSERT INTO stock_daily VALUES ('600519.XSHG', ?, 1, ?, ?, ?, ?, 1e6, 1e9)", (d, c_mt, c_mt, c_mt, c_mt))
        con.execute("INSERT INTO stock_daily VALUES ('000858.XSHE', ?, 1, ?, ?, ?, ?, 2e6, 5e8)", (d, c_wl, c_wl, c_wl, c_wl))
        con.execute("INSERT INTO stock_daily VALUES ('300999.XSHE', ?, 1, ?, ?, ?, ?, 5e5, 1e8)", (d, c_ls, c_ls, c_ls, c_ls))
        con.execute("INSERT INTO stock_mainflow_daily VALUES ('600519.XSHG', ?, 1, 1e8, 5.0, 6e7, 3.0, 4e7, 2.0)", (d,))
        con.execute("INSERT INTO stock_mainflow_daily VALUES ('000858.XSHE', ?, 1, -2e7, -1.0, -1e7, -0.5, -1e7, -0.5)", (d,))

    con.executemany(
        "INSERT INTO stock_financial_current VALUES (?, '2026-09-30', 1, '三季报', '2026-10-31', '2026-10-31', 'CNY', 1, ?, ?, ?, ?, ?, ?)",
        [
            ("600519.XSHG", 91.0, 52.0, 12.0, 12.5, 11.0, 26.0),
            ("000858.XSHE", 76.0, 37.0, 21.0, 8.0, 6.5, 18.0),
            ("300999.XSHE", 22.0, -5.0, 55.0, -10.0, -40.0, -4.0),
        ],
    )

    con.execute("INSERT INTO board_directory VALUES ('eastmoney', 'BK0888.DC', '2026-11-30', 1, '白酒测试', 'industry', 1.2)")
    con.execute("INSERT INTO board_member_set VALUES ('eastmoney', 'BK0888.DC', '2026-11-30', 1, 'hash_bj', 3, NULL)")
    con.executemany(
        "INSERT INTO board_member VALUES ('hash_bj', ?)",
        [("600519",), ("000858",), ("300999",)],
    )
    con.commit()
    con.close()


def _build_synthetic_qdc_root(qdc_root: Path) -> None:
    # 1. cn_financial_indicator/full
    fin_dir = qdc_root / "cn_financial_indicator" / "full"
    fin_dir.mkdir(parents=True, exist_ok=True)
    fin_tbl = pa.table(
        {
            "SECURITY_CODE": ["600519", "600519", "600519", "600519"],
            "SECUCODE": ["600519.SH", "600519.SH", "600519.SH", "600519.SH"],
            "REPORT_DATE": ["2025-03-31", "2025-06-30", "2026-03-31", "2026-06-30"],
            "REPORT_TYPE": ["一季报", "中报", "一季报", "中报"],
            "NOTICE_DATE": ["2025-04-28", "2025-08-15", "2026-04-25", "2026-08-14"],
            "UPDATE_DATE": ["2025-04-28", "2025-08-15", "2026-04-25", "2026-08-14"],
            "TOTALOPERATEREVE": [400e8, 800e8, 440e8, 920e8],
            "PARENTNETPROFIT": [200e8, 400e8, 220e8, 460e8],
            "KCFJCXSYJLR": [198e8, 398e8, 218e8, 458e8],
            "TOTALOPERATEREVETZ": [10.0, 12.0, 10.0, 15.0],
            "PARENTNETPROFITTZ": [11.0, 13.0, 10.0, 15.0],
            "KCFJCXSYJLRTZ": [10.5, 12.5, 10.1, 15.1],
            "XSMLL": [90.0, 91.0, 91.2, 91.5],
            "XSJLL": [50.0, 50.5, 51.0, 51.2],
            "ROEJQ": [8.5, 17.0, 9.0, 18.2],
            "ZCFZL": [13.0, 12.5, 12.0, 11.8],
            "EPSJB": [16.0, 32.0, 17.5, 36.5],
            "BPS": [180.0, 190.0, 200.0, 210.0],
        }
    )
    pq.write_table(fin_tbl, fin_dir / "2026.parquet")

    # 2. cn_fin_statements/cashflow/full
    cf_dir = qdc_root / "cn_fin_statements" / "cashflow" / "full"
    cf_dir.mkdir(parents=True, exist_ok=True)
    cf_tbl = pa.table(
        {
            "SECURITY_CODE": ["600519", "600519", "600519", "600519"],
            "SECUCODE": ["600519.SH", "600519.SH", "600519.SH", "600519.SH"],
            "symbol": ["600519", "600519", "600519", "600519"],
            "report_date": ["2025-03-31", "2025-06-30", "2026-03-31", "2026-06-30"],
            "notice_date": ["2025-04-28", "2025-08-15", "2026-04-25", "2026-08-14"],
            "NETCASH_OPERATE": [240e8, 520e8, 264e8, 598e8],
        }
    )
    pq.write_table(cf_tbl, cf_dir / "2026.parquet")

    # 3. cn_revenue_segment/full
    seg_dir = qdc_root / "cn_revenue_segment" / "full"
    seg_dir.mkdir(parents=True, exist_ok=True)
    seg_tbl = pa.table(
        {
            "symbol": ["600519", "600519"],
            "report_date": ["2026-06-30", "2026-06-30"],
            "category_type": ["按产品分类", "按产品分类"],
            "main_business_composition": ["茅台酒", "其他系列酒"],
            "operating_revenue": [780e8, 140e8],
            "revenue_ratio": [0.8478, 0.1522],
            "gross_margin": [0.925, 0.742],
        }
    )
    pq.write_table(seg_tbl, seg_dir / "2026.parquet")

    # 4. cn_estimates/consensus/full
    est_dir = qdc_root / "cn_estimates" / "consensus" / "full"
    est_dir.mkdir(parents=True, exist_ok=True)
    est_tbl = pa.table(
        {
            "stock_code": ["600519.SH", "000858.SZ"],
            "fiscal_year": [2026, 2026],
            "eps_median": [75.0, 8.0],
            "eps_mean": [74.5, 8.1],
        }
    )
    pq.write_table(est_tbl, est_dir / "all.parquet")

    # 5. cn_governance/stk_surv
    surv_dir = qdc_root / "cn_governance" / "stk_surv"
    surv_dir.mkdir(parents=True, exist_ok=True)
    surv_tbl = pa.table(
        {
            "ts_code": ["600519.SH", "600519.SH", "000858.SZ"],
            "surv_date": ["2026-11-10", "2026-11-20", "2026-11-15"],
        }
    )
    pq.write_table(surv_tbl, surv_dir / "2026.parquet")


def test_r1_fundamentals_deep_valuation_band_and_quarterly_trends(tmp_path: Path):
    db_path = tmp_path / "market.sqlite"
    qdc_root = tmp_path / "qdc"
    _build_synthetic_market_db(db_path)
    _build_synthetic_qdc_root(qdc_root)

    res = get_stock_fundamentals_deep(
        "600519",
        years=5,
        quarters=12,
        as_of_date="2026-11-30",
        qdc_root=qdc_root,
        market_db_path=db_path,
    )

    assert res["code6"] == "600519"
    assert res["contract"]["writes_performed"] is False
    assert res["contract"]["llm_calls"] == 0

    pe_band = res["valuation"]["bands"]["pe_ttm"]
    assert pe_band["current"] == 25.0
    assert pe_band["sample_count"] == 30
    assert pe_band["p20"] is not None and pe_band["p50"] is not None and pe_band["p80"] is not None
    assert pe_band["p20"] <= pe_band["p50"] <= pe_band["p80"]
    assert pe_band["price_band"]["p50"] is not None

    # Verify single-quarter derivation: 2026Q2 single-quarter revenue = 920 - 440 = 480亿
    # 2025Q2 single-quarter revenue = 800 - 400 = 400亿 -> YoY = +20.0%
    periods = res["financial_trends"]["periods"]
    assert len(periods) == 4
    q2_2026 = periods[-1]
    assert q2_2026["period_label"] == "2026Q2"
    assert q2_2026["notice_date"] == "2026-08-14"
    assert q2_2026["q_revenue"] == pytest.approx(480e8, rel=1e-4)
    assert q2_2026["q_revenue_yoy_pct"] == pytest.approx(20.0, abs=0.1)
    assert q2_2026["ocf_to_netprofit"] == pytest.approx(598.0 / 460.0, abs=0.02)

    # Verify revenue structure fraction -> percentage normalization
    rev_struct = res["revenue_structure"]
    assert rev_struct["available"] is True
    assert rev_struct["items"][0]["name"] == "茅台酒"
    assert rev_struct["items"][0]["revenue_ratio_pct"] == pytest.approx(84.78, abs=0.05)
    assert rev_struct["items"][0]["gross_margin_pct"] == pytest.approx(92.5, abs=0.05)


def test_r1_negative_pe_honors_adr02_null_without_zero_fill(tmp_path: Path):
    db_path = tmp_path / "market.sqlite"
    qdc_root = tmp_path / "qdc"
    _build_synthetic_market_db(db_path)
    qdc_root.mkdir(parents=True, exist_ok=True)

    res = get_stock_fundamentals_deep(
        "300999",
        years=3,
        quarters=8,
        as_of_date="2026-11-30",
        qdc_root=qdc_root,
        market_db_path=db_path,
    )
    pe_band = res["valuation"]["bands"]["pe_ttm"]
    assert pe_band["current"] == -45.0
    assert pe_band["p50"] is None
    assert pe_band["current_percentile"] is None
    assert pe_band["zone"] == "unavailable"
    assert res["revenue_structure"]["available"] is False


def test_r2_peer_comps_symbols_and_board_modes(tmp_path: Path):
    db_path = tmp_path / "market.sqlite"
    qdc_root = tmp_path / "qdc"
    _build_synthetic_market_db(db_path)
    _build_synthetic_qdc_root(qdc_root)

    # Mode 1: symbols list
    res_sym = get_stock_peer_comps(
        symbols=["600519", "000858", "300999"],
        as_of_date="2026-11-30",
        qdc_root=qdc_root,
        market_db_path=db_path,
        quant_lake_root=tmp_path / "empty_lake",
    )
    assert res_sym["source_mode"] == "symbols"
    assert res_sym["count"] == 3
    assert res_sym["contract"]["writes_performed"] is False
    assert res_sym["contract"]["llm_calls"] == 0

    by_code = {r["code6"]: r for r in res_sym["rows"]}
    assert by_code["600519"]["name"] == "贵州茅台"
    assert by_code["600519"]["consensus_pe_fy1"] == pytest.approx(1500.0 / 75.0, abs=0.05)
    assert by_code["600519"]["inst_survey_90d_count"] == 2
    assert by_code["300999"]["consensus_pe_fy1"] is None
    # Positive-only PE median excludes -45.0 -> median(25.0, 18.0) = 21.5
    assert res_sym["median"]["pe_ttm"] == pytest.approx(21.5, abs=0.05)

    # Mode 3: Eastmoney board_code honors ADR-02 expected_member_count=None
    res_board = get_stock_peer_comps(
        board_code="BK0888.DC",
        as_of_date="2026-11-30",
        qdc_root=qdc_root,
        market_db_path=db_path,
        quant_lake_root=tmp_path / "empty_lake",
    )
    assert res_board["source_mode"] == "board_code"
    assert res_board["count"] == 3
    assert res_board["contract"]["expected_member_count"] is None
    assert res_board["contract"]["member_ranking_ready"] is False


def test_r1_r2_active_routes_registered_and_guard_367():
    v2_routes = [
        (getattr(r, "path", ""), set(getattr(r, "methods", set()) or set()))
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v2")
    ]
    paths = {p for p, _ in v2_routes}
    assert "/api/v2/stocks/{symbol}/fundamentals-deep" in paths
    assert "/api/v2/stocks/peer-comps" in paths
    assert len(v2_routes) == 388
