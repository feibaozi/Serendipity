"""Package S4 offline unit tests: M4 stock_fact_rule_v3 (5 QDC domains + 5 boundary cases)."""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.platform_data.market_store import initialize_market_store
from app.platform_data.query_facade import search_instruments
from app.scoring.stock_fact_v3 import STOCK_FACT_V3_VERSION, compute_stock_fact_v3
from app.stock_research.evaluation import evaluate_stock


def _build_s4_qdc_fixture(db_path: Path) -> str:
    """Create an isolated qdc_market.sqlite fixture covering all 5 S4 boundary cases."""
    initialize_market_store(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        pub_ids: dict[str, int] = {}
        for dom in ("identity_calendar", "reference_events", "stock_daily", "limit_status", "valuation_mainflow", "financial_current", "board_industry"):
            cur = conn.execute(
                """
                INSERT INTO dataset_publication(
                    domain, batch_key, fingerprint, manifest_json,
                    source_min_day, source_max_day, inserted, revised, unchanged
                ) VALUES (?, ?, ?, '{}', '2026-08-01', '2026-12-08', 100, 0, 0)
                """,
                (dom, f"s4-{dom}-1", f"fp-{dom}"),
            )
            pub_ids[dom] = int(cur.lastrowid)
        id_pub = pub_ids["identity_calendar"]
        ref_pub = pub_ids["reference_events"]
        daily_pub = pub_ids["stock_daily"]
        lim_pub = pub_ids["limit_status"]
        val_pub = pub_ids["valuation_mainflow"]
        fin_pub = pub_ids["financial_current"]
        board_pub = pub_ids["board_industry"]
        # 75 consecutive trading days ending on 2026-12-08 (skipping weekends)
        days: list[str] = []
        d = date(2026, 8, 1)
        while d <= date(2026, 12, 8):
            if d.weekday() < 5:
                days.append(d.isoformat())
            d += timedelta(days=1)
        days = days[-75:]
        latest_day = days[-1]  # 2026-12-08

        for day in days:
            conn.execute(
                "INSERT INTO trade_calendar(publication_id, exchange, trade_day, is_open) VALUES (?, 'SSE', ?, 1)",
                (id_pub, day),
            )

        instruments = [
            ("600519.XSHG", "600519", "SH", "贵州茅台", "2001-08-27", "active"),
            ("000004.XSHE", "000004", "SZ", "*ST国华", "1991-01-14", "active"),
            ("000002.XSHE", "000002", "SZ", "万科A", "1991-01-29", "active"),
            ("688999.XSHG", "688999", "SH", "科创次新", "2026-10-01", "active"),
        ]
        for iid, code6, mkt, name, list_dt, status in instruments:
            conn.execute(
                """
                INSERT INTO instrument_identity(
                    publication_id, instrument_id, code6, market, name, listing_date, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (id_pub, iid, code6, mkt, name, list_dt, status),
            )

        conn.execute(
            """
            INSERT INTO stock_industry(
                publication_id, instrument_id, l1_name, l2_name, l3_name, sw_code, snapshot_date
            ) VALUES (?, '600519.XSHG', '食品饮料', '白酒Ⅱ', '白酒Ⅲ', '851251', ?)
            """,
            (board_pub, latest_day),
        )

        # 1) Normal stock + cross-ex-dividend test on 600519.XSHG:
        #    On days[-3] (ex-div day), raw close splits 1000 -> 500 while hfq_factor doubles 2.0 -> 4.0.
        #    So close_hfq is strictly constant 2000.0 over the last 6 days (5d HFQ return == 0.0%).
        ex_div_idx = len(days) - 3
        conn.execute(
            "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, '600519.XSHG', '1900-01-01', 2.0)",
            (ref_pub,),
        )
        conn.execute(
            "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, '600519.XSHG', ?, 4.0)",
            (ref_pub, days[ex_div_idx]),
        )
        for idx, day in enumerate(days):
            if idx < len(days) - 6:
                raw_close = 900.0 + idx * 1.2
            elif idx < ex_div_idx:
                raw_close = 1000.0
            else:
                raw_close = 500.0
            conn.execute(
                """
                INSERT INTO stock_daily(
                    publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan
                ) VALUES (?, '600519.XSHG', ?, ?, ?, ?, ?, ?, ?)
                """,
                (daily_pub, day, raw_close, raw_close * 1.01, raw_close * 0.99, raw_close, 2_500_000.0, 2_500_000_000.0),
            )
            # Also populate ST stock 000004.XSHE
            conn.execute(
                """
                INSERT INTO stock_daily(
                    publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan
                ) VALUES (?, '000004.XSHE', ?, 12.0, 12.2, 11.8, 12.0, 1_000_000.0, 12_000_000.0)
                """,
                (daily_pub, day),
            )
            # Suspended stock 000002.XSHE: omit daily bar on latest_day (truly suspended)
            if day != latest_day:
                conn.execute(
                    """
                    INSERT INTO stock_daily(
                        publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan
                    ) VALUES (?, '000002.XSHE', ?, 8.0, 8.2, 7.9, 8.0, 5_000_000.0, 40_000_000.0)
                    """,
                    (daily_pub, day),
                )
            # New IPO stock 688999.XSHG: only last 25 days, no financials
            if idx >= len(days) - 25:
                conn.execute(
                    """
                    INSERT INTO stock_daily(
                        publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan
                    ) VALUES (?, '688999.XSHG', ?, 50.0, 51.0, 49.0, 50.5, 3_000_000.0, 151_500_000.0)
                    """,
                    (daily_pub, day),
                )

        # Valuation on latest_day (and 5d mainflow)
        for iid, pe, pb, mv, cmv, cshares in [
            ("600519.XSHG", 20.5, 6.2, 1.8e12, 1.8e12, 1_250_000_000.0),
            ("000004.XSHE", 45.0, 3.1, 2.0e9, 1.8e9, 150_000_000.0),
            ("000002.XSHE", 15.0, 0.9, 9.0e10, 8.0e10, 10_000_000_000.0),
            ("688999.XSHG", 35.0, 4.5, 1.2e10, 4.0e9, 80_000_000.0),
        ]:
            conn.execute(
                """
                INSERT INTO stock_valuation_daily(
                    publication_id, instrument_id, trade_day, pe_ttm, pb, ps_ttm,
                    market_cap, circulating_market_cap, total_shares, circulating_shares
                ) VALUES (?, ?, ?, ?, ?, 8.0, ?, ?, ?, ?)
                """,
                (val_pub, iid, latest_day, pe, pb, mv, cmv, cshares, cshares),
            )
            for mday in days[-5:]:
                if iid == "000002.XSHE" and mday == latest_day:
                    continue
                conn.execute(
                    """
                    INSERT INTO stock_mainflow_daily(
                        publication_id, instrument_id, trade_day,
                        main_net_amount, main_net_ratio,
                        mega_net_amount, mega_net_ratio,
                        large_net_amount, large_net_ratio
                    ) VALUES (?, ?, ?, 150000000.0, 6.0, 100000000.0, 4.0, 50000000.0, 2.0)
                    """,
                    (val_pub, iid, mday),
                )

        # Current financials for 600519, 000004, 000002 — INTENTIONALLY OMITTED for 688999.XSHG
        for iid, gm, nm, debt, rev_yoy, np_yoy, roe in [
            ("600519.XSHG", 91.5, 52.0, 18.5, 15.2, 16.0, 24.5),
            ("000004.XSHE", 35.0, -5.0, 62.0, -10.0, -25.0, 2.0),
            ("000002.XSHE", 18.0, 5.0, 72.0, -5.0, -8.0, 4.5),
        ]:
            conn.execute(
                """
                INSERT INTO stock_financial_current(
                    publication_id, instrument_id, report_period, report_type,
                    notice_date, update_date, currency, listed_at_report_date,
                    sales_gross_margin_pct, sales_net_margin_pct, debt_to_assets_pct,
                    total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct
                ) VALUES (?, ?, '2026-09-30', 'Q3', '2026-10-28', '2026-10-28', 'CNY', 1, ?, ?, ?, ?, ?, ?)
                """,
                (fin_pub, iid, gm, nm, debt, rev_yoy, np_yoy, roe),
            )

        # Trading risk: ST interval for 000004.XSHE, suspend interval for 000002.XSHE, limit_status rows
        conn.execute(
            """
            INSERT INTO stock_st(publication_id, instrument_id, start_day, end_day, origin)
            VALUES (?, '000004.XSHE', '2026-05-01', NULL, 'qdc_st')
            """,
            (ref_pub,),
        )
        conn.execute(
            """
            INSERT INTO stock_suspend(publication_id, instrument_id, start_day, resume_day, origin)
            VALUES (?, '000002.XSHE', ?, ?, 'qdc_suspend')
            """,
            (ref_pub, latest_day, latest_day),
        )
        for iid, pct, state, up, dn in [
            ("600519.XSHG", 1.25, "normal", 0, 0),
            ("000004.XSHE", -4.98, "normal", 0, 1),
            ("000002.XSHE", 0.0, "suspended", 0, 0),
            ("688999.XSHG", 2.10, "normal", 0, 0),
        ]:
            conn.execute(
                """
                INSERT INTO stock_limit_status(
                    publication_id, instrument_id, trade_day, trading_state, pct_chg,
                    close_limit_up, close_limit_down, touched_up, touched_down
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lim_pub, iid, latest_day, state, pct, up, dn, up, dn),
            )
        conn.commit()
    finally:
        conn.close()
    return latest_day


def test_s4_five_boundary_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    qdc_db = tmp_path / "qdc_s4.sqlite"
    latest_day = _build_s4_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    # Case 1 + Case 5: Normal stock (600519.XSHG) + cross-ex-dividend HFQ return distortion-free
    normal = compute_stock_fact_v3("600519", latest_day)
    assert normal["score_version"] == STOCK_FACT_V3_VERSION
    assert normal["instrument_id"] == "600519.XSHG"
    assert normal["quality_status"] == "passed"
    assert normal["weights_renormalized"] is False
    assert normal["formal_text_adjustment"] is False
    assert normal["time_mode"] == "current_revision"
    assert normal["total_score"] is not None and 0 < normal["total_score"] <= 100
    d_price = normal["qdc_five_domains"]["price_liquidity"]
    d_val = normal["qdc_five_domains"]["valuation"]
    d_mf = normal["qdc_five_domains"]["mainflow"]
    d_fin = normal["qdc_five_domains"]["financial_current"]
    d_risk = normal["qdc_five_domains"]["trading_risk"]
    assert d_price["amount_yuan"] == pytest.approx(2_500_000_000.0)
    assert d_price["amount_unit"] == "yuan"
    assert d_price["hfq_factor"] == pytest.approx(4.0)
    # Cross-ex-div 5d HFQ return must be 0.0% despite raw close halving from 1000 -> 500
    assert d_price["return_5d_hfq_pct"] == pytest.approx(0.0, abs=1e-6)
    # Self-computed circulating turnover = 2,500,000 / 1,250,000,000 * 100 = 0.2%
    assert d_val["circulating_turnover_pct"] == pytest.approx(0.2, abs=1e-6)
    assert d_mf["main_net_amount"] == pytest.approx(150_000_000.0)
    assert d_fin["weighted_roe_pct"] == pytest.approx(24.5)
    assert d_fin["notice_date"] == "2026-10-28"
    assert d_risk["risk_status"] == "normal"
    assert d_risk["is_st"] is False
    assert d_risk["is_suspended"] is False

    # Case 2: ST stock (000004.XSHE, also close_limit_down=1)
    st_res = compute_stock_fact_v3("000004.XSHE", latest_day)
    st_risk = st_res["qdc_five_domains"]["trading_risk"]
    assert st_risk["is_st"] is True
    assert "st_risk_warning" in st_risk["risk_flags"]
    assert "close_limit_down" in st_risk["risk_flags"]
    assert st_risk["risk_status"] == "restricted"

    # Case 3: Suspended day (000002.XSHE) — no daily bar, NOT 0-filled
    susp_res = compute_stock_fact_v3("000002", latest_day)
    susp_risk = susp_res["qdc_five_domains"]["trading_risk"]
    susp_price = susp_res["qdc_five_domains"]["price_liquidity"]
    assert susp_risk["is_suspended"] is True
    assert susp_risk["risk_status"] == "restricted"
    assert "suspended_on_trade_day" in susp_risk["risk_flags"]
    assert susp_price["trade_day_observed"] is False
    assert susp_price["score"] is None
    assert susp_res["weights_renormalized"] is True
    assert "price_liquidity" in susp_res["missing_dimensions"]
    assert susp_res["total_score"] is not None

    # Case 4: New IPO / missing financials (688999.XSHG) — ADR-02 weight renormalization, NO 0-fill
    ipo_res = compute_stock_fact_v3("688999.SH", latest_day)
    ipo_fin = ipo_res["qdc_five_domains"]["financial_current"]
    assert ipo_fin["status"] == "missing"
    assert ipo_fin["score"] is None
    assert ipo_res["weights_renormalized"] is True
    assert ipo_res["missing_dimensions"] == ["financial_current"]
    assert ipo_res["available_dimension_count"] == 3
    active_factors = [f for f in ipo_res["factors"] if not f["missing"]]
    assert sum(f["weight"] for f in active_factors) == pytest.approx(1.0, abs=1e-4)
    expected_total = round(sum(f["score"] * f["weight"] for f in active_factors), 2)
    assert ipo_res["total_score"] == pytest.approx(expected_total, abs=0.05)


def test_s4_evaluate_stock_decoupled_from_legacy_universe_and_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """evaluate_stock & search_instruments work purely on qdc_market.sqlite with empty legacy tables."""
    qdc_db = tmp_path / "qdc_s4_eval.sqlite"
    latest_day = _build_s4_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    # Search works directly against instrument_identity
    hits = search_instruments("茅台", limit=5)
    assert len(hits) == 1
    assert hits[0]["stock_code"] == "600519"
    assert hits[0]["ts_code"] == "600519.SH"
    assert hits[0]["instrument_id"] == "600519.XSHG"

    # evaluate_stock succeeds without market_universe_snapshot_v2 or trade_calendar_v2 rows
    for sym in ("600519", "600519.SH", "600519.XSHG"):
        result = evaluate_stock(sym, as_of=f"{latest_day}T16:00:00+08:00")
        assert result["ok"] is True
        data = result["data"]
        assert data["context"]["trade_date"] == latest_day
        assert data["context"]["instrument_id"] == "600519.XSHG"
        assert data["fact_score"]["score_version"] == STOCK_FACT_V3_VERSION
        assert data["fact_score"]["formal_text_adjustment"] is False
        assert data["profile"]["daily_summary"]["latest_amount_unit"] == "yuan"
        assert data["profile"]["daily_summary"]["return_adj_mode"] == "hfq"
        assert "qdc_five_domains" in data["profile"]

    # Unknown stock returns clean stock_not_found without crashing or network calls
    missing = evaluate_stock("999999", as_of=f"{latest_day}T16:00:00+08:00")
    assert missing["ok"] is False
    assert missing["error"] == "stock_not_found"


def test_s4_theme_fact_summary_and_market_snapshot_use_qdc_without_legacy_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Themes fact summary and market snapshot use QDC directly when SERENDIPITY_MARKET_DB is set."""
    from app.market_data.snapshot import build_market_snapshot
    from app.themes.service import build_fact_score_summary

    qdc_db = tmp_path / "qdc_s4_theme_snap.sqlite"
    latest_day = _build_s4_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    summary = build_fact_score_summary(
        [{"stock_code": "600519", "stock_name": "贵州茅台"}],
        mapped_count=1,
        fact_date=latest_day,
    )
    assert summary["score_version"] == STOCK_FACT_V3_VERSION
    assert summary["scored_count"] == 1
    assert summary["status"] == "passed"

    snap = build_market_snapshot(symbols=["600519"], sector_limit=5)
    assert snap["ok"] is True
    assert snap["data"]["sector_source_id"] == "eastmoney"
    assert snap["data"]["market_breadth"]["trade_date"] == latest_day
    assert len(snap["data"]["watch_quotes"]) == 1
    assert snap["data"]["watch_quotes"][0]["stock_code"] == "600519"

