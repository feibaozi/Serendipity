"""Package S5 offline unit tests: Research T+5/10/20 settlement, static backtest hfq/raw,
a_share_fact_check_v2 real constraints, 000300.XSHG benchmark, and historical replay benchmark.
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.backtests.benchmark import get_benchmark_coverage, list_benchmark_daily_records
from app.backtests.industry_attribution import get_static_backtest_industry_attribution
from app.backtests.readiness import get_backtest_readiness
from app.backtests.static_executor import (
    A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
    execute_static_backtest,
    get_static_backtest,
)
from app.platform_data.market_store import initialize_market_store
from app.research.service import calculate_basket_returns
from app.signals.historical_replay import (
    DEFAULT_REPLAY_BENCHMARK_CODE,
    run_historical_signal_replay,
)


def _build_s5_qdc_fixture(db_path: Path) -> list[str]:
    """Create a 30-day QDC fixture with ex-dividend split, limit-up/down, suspension, ST & 000300.XSHG."""
    initialize_market_store(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        pub_ids: dict[str, int] = {}
        for dom in (
            "identity_calendar",
            "reference_events",
            "stock_daily",
            "index_daily",
            "limit_status",
            "board_industry",
        ):
            cur = conn.execute(
                """
                INSERT INTO dataset_publication(
                    domain, batch_key, fingerprint, manifest_json,
                    source_min_day, source_max_day, inserted, revised, unchanged
                ) VALUES (?, ?, ?, '{}', '2026-06-01', '2026-07-15', 100, 0, 0)
                """,
                (dom, f"s5-{dom}-1", f"fp-{dom}"),
            )
            pub_ids[dom] = int(cur.lastrowid)

        days: list[str] = []
        d = date(2026, 6, 1)
        while len(days) < 25:
            if d.weekday() < 5:
                days.append(d.isoformat())
            d += timedelta(days=1)

        for day in days:
            conn.execute(
                "INSERT INTO trade_calendar(publication_id, exchange, trade_day, is_open) VALUES (?, 'SSE', ?, 1)",
                (pub_ids["identity_calendar"], day),
            )

        for iid, code6, mkt, name, list_dt in [
            ("600519.XSHG", "600519", "SH", "贵州茅台", "2001-08-27"),
            ("000001.XSHE", "000001", "SZ", "平安银行", "1991-04-03"),
            ("000002.XSHE", "000002", "SZ", "*ST测试停牌", "1991-01-29"),
        ]:
            conn.execute(
                """
                INSERT INTO instrument_identity(
                    publication_id, instrument_id, code6, market, name, listing_date, status
                ) VALUES (?, ?, ?, ?, ?, ?, 'active')
                """,
                (pub_ids["identity_calendar"], iid, code6, mkt, name, list_dt),
            )

        for iid, l1, l2, l3 in [
            ("600519.XSHG", "食品饮料", "白酒Ⅱ", "白酒Ⅲ"),
            ("000001.XSHE", "银行", "股份制银行Ⅱ", "股份制银行Ⅲ"),
            ("000002.XSHE", "房地产", "房地产开发", "住宅开发"),
        ]:
            conn.execute(
                """
                INSERT INTO stock_industry(
                    publication_id, instrument_id, l1_name, l2_name, l3_name, sw_code, snapshot_date
                ) VALUES (?, ?, ?, ?, ?, '801000', ?)
                """,
                (pub_ids["board_industry"], iid, l1, l2, l3, days[-1]),
            )

        # 600519.XSHG: 2:1 ex-dividend split on days[3] (raw 1000 -> 500, hfq_factor 2.0 -> 4.0)
        # => close_hfq is strictly 2000.0 every single day (exact 0.0% HFQ return, -50.0% raw return)
        # Also insert a FUTURE adj_factor after days[-1] to prove zero future leakage!
        conn.execute(
            "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, '600519.XSHG', '1900-01-01', 2.0)",
            (pub_ids["reference_events"],),
        )
        conn.execute(
            "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, '600519.XSHG', ?, 4.0)",
            (pub_ids["reference_events"], days[3]),
        )
        conn.execute(
            "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, '600519.XSHG', '2026-12-01', 99.0)",
            (pub_ids["reference_events"],),
        )
        for iid in ("000001.XSHE", "000002.XSHE"):
            conn.execute(
                "INSERT INTO stock_adj_factor(publication_id, instrument_id, effective_day, hfq_factor) VALUES (?, ?, '1900-01-01', 1.0)",
                (pub_ids["reference_events"], iid),
            )

        # ST interval & exit-day suspension on 000002.XSHE
        conn.execute(
            "INSERT INTO stock_st(publication_id, instrument_id, start_day, end_day, origin) VALUES (?, '000002.XSHE', '2026-01-01', NULL, 'qdc_st')",
            (pub_ids["reference_events"],),
        )
        conn.execute(
            "INSERT INTO stock_suspend(publication_id, instrument_id, start_day, resume_day, origin) VALUES (?, '000002.XSHE', ?, ?, 'qdc_suspend')",
            (pub_ids["reference_events"], days[-1], days[-1]),
        )

        for idx, day in enumerate(days):
            # 600519: constant HFQ 2000.0
            raw_600519 = 1000.0 if idx < 3 else 500.0
            conn.execute(
                """
                INSERT INTO stock_daily(publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan)
                VALUES (?, '600519.XSHG', ?, ?, ?, ?, ?, 1000000.0, 1000000000.0)
                """,
                (pub_ids["stock_daily"], day, raw_600519, raw_600519, raw_600519, raw_600519),
            )
            # 000001: +10% linearly from 10.0 to 11.0
            p1 = 10.0 + (idx / (len(days) - 1)) * 1.0
            conn.execute(
                """
                INSERT INTO stock_daily(publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan)
                VALUES (?, '000001.XSHE', ?, ?, ?, ?, ?, 5000000.0, 55000000.0)
                """,
                (pub_ids["stock_daily"], day, p1, p1, p1, p1),
            )
            # 000002: suspended on final day (omit bar on days[-1])
            if idx < len(days) - 1:
                conn.execute(
                    """
                    INSERT INTO stock_daily(publication_id, instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan)
                    VALUES (?, '000002.XSHE', ?, 8.0, 8.0, 8.0, 8.0, 2000000.0, 16000000.0)
                    """,
                    (pub_ids["stock_daily"], day),
                )

            # Index 000300.XSHG: 4000 * (1 + 0.01 * idx) => T+5 is +5%, T+10 is +10%, T+20 is +20%
            idx_close = 4000.0 * (1.0 + 0.01 * idx)
            conn.execute(
                """
                INSERT INTO index_daily(publication_id, index_code, trade_day, open, high, low, close, volume, amount)
                VALUES (?, '000300.XSHG', ?, ?, ?, ?, ?, 1e8, 1e11)
                """,
                (pub_ids["index_daily"], day, idx_close, idx_close, idx_close, idx_close),
            )
            # Also 000001.XSHG for configurable benchmark test
            conn.execute(
                """
                INSERT INTO index_daily(publication_id, index_code, trade_day, open, high, low, close, volume, amount)
                VALUES (?, '000001.XSHG', ?, 3000.0, 3000.0, 3000.0, 3000.0, 1e8, 1e11)
                """,
                (pub_ids["index_daily"], day),
            )

            # Real limit_status facts:
            # - 600519: always normal
            conn.execute(
                """
                INSERT INTO stock_limit_status(
                    publication_id, instrument_id, trade_day, trading_state, pct_chg,
                    close_limit_up, close_limit_down, touched_up, touched_down
                ) VALUES (?, '600519.XSHG', ?, 'normal', 0.0, 0, 0, 0, 0)
                """,
                (pub_ids["limit_status"], day),
            )
            # - 000001: real close_limit_up on entry day (idx==0), broken board on idx==2, close_limit_down on exit day (idx==len-1)
            lu = 1 if idx == 0 else 0
            ld = 1 if idx == len(days) - 1 else 0
            tu = 1 if idx in (0, 2) else 0
            conn.execute(
                """
                INSERT INTO stock_limit_status(
                    publication_id, instrument_id, trade_day, trading_state, pct_chg,
                    close_limit_up, close_limit_down, touched_up, touched_down
                ) VALUES (?, '000001.XSHE', ?, 'normal', ?, ?, ?, ?, ?)
                """,
                (pub_ids["limit_status"], day, 10.0 if lu else (-10.0 if ld else 1.5), lu, ld, tu, ld),
            )
            # - 000002: suspended on exit day
            conn.execute(
                """
                INSERT INTO stock_limit_status(
                    publication_id, instrument_id, trade_day, trading_state, pct_chg,
                    close_limit_up, close_limit_down, touched_up, touched_down
                ) VALUES (?, '000002.XSHE', ?, ?, 0.0, 0, 0, 0, 0)
                """,
                (pub_ids["limit_status"], day, "suspended" if idx == len(days) - 1 else "normal"),
            )

        conn.commit()
    finally:
        conn.close()
    return days


def test_s5_research_event_settlement_hfq_vs_raw_and_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """T+5/10/20 research basket settlement uses qdc_market.sqlite with hfq/raw & 000300.XSHG."""
    qdc_db = tmp_path / "qdc_s5_res.sqlite"
    days = _build_s5_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    basket_hfq = [
        {"stock_code": "600519", "stock_name": "贵州茅台", "weight": 1.0, "entry_trade_date": days[0]}
    ]
    res_hfq = calculate_basket_returns(
        basket_hfq,
        horizons=[5, 10, 20],
        benchmark_symbol="000300.SH",  # alias must seamlessly normalize to 000300.XSHG
        pricing_mode="hfq",
    )
    assert len(res_hfq) == 3
    for row, expected_bm in zip(res_hfq, (5.0, 10.0, 20.0)):
        assert row["status"] == "settled"
        assert row["basket_return_pct"] == pytest.approx(0.0, abs=1e-4)
        assert row["benchmark_return_pct"] == pytest.approx(expected_bm, abs=1e-4)
        assert row["excess_return_pct"] == pytest.approx(-expected_bm, abs=1e-4)
        assert row["detail"]["pricing_mode"] == "hfq"
        assert row["detail"]["publication_id"] is not None
        assert row["detail"]["benchmark"]["symbol"] == "000300.XSHG"

    # Compare raw mode explicitly: 2:1 ex-dividend split on days[3] shows -50.0% raw return
    basket_raw = [
        {"stock_code": "600519", "stock_name": "贵州茅台", "weight": 1.0, "entry_trade_date": days[0]}
    ]
    res_raw = calculate_basket_returns(
        basket_raw,
        horizons=[5, 10, 20],
        pricing_mode="raw",
    )
    assert res_raw[0]["basket_return_pct"] == pytest.approx(-50.0, abs=1e-4)
    assert res_raw[0]["detail"]["pricing_mode"] == "raw"


def test_s5_static_backtest_hfq_raw_and_a_share_fact_check_v2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Static backtest runs directly on qdc_market.sqlite with hfq/raw, real constraints v2,
    000300.XSHG benchmark, zero future leakage, and Shenwan QDC attribution.
    """
    qdc_db = tmp_path / "qdc_s5_bt.sqlite"
    days = _build_s5_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))

    # Readiness passes without any legacy market_universe_snapshot_v2 rows
    ready = get_backtest_readiness(
        None,
        entry_date=days[0],
        end_date=days[-1],
        valuation_policy="carry_forward_last_close",
        symbols=["600519", "000001", "000002"],
    )
    assert ready["ok"] is True
    assert ready["data"]["strict_ready"] is True
    assert ready["data"]["source_mode"] == "qdc_market"

    # Benchmark coverage passes directly from qdc_market.sqlite index_daily
    bm_cov = get_benchmark_coverage("000300.XSHG", start_date=days[0], end_date=days[-1])
    assert bm_cov["strict_ready"] is True
    assert bm_cov["benchmark_code"] == "000300.XSHG"
    assert len(list_benchmark_daily_records("000300.XSHG", start_date=days[0], end_date=days[-1])) == len(days)

    # 1) HFQ + a_share_fact_check_v2 on 3 stocks (normal + limit-up/down + suspended/ST)
    bt_hfq = execute_static_backtest(
        universe_snapshot_id=f"qdc_universe:{days[0]}",
        entry_date=days[0],
        end_date=days[-1],
        pricing_mode="hfq",
        execution_constraint_model=A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
        benchmark_code="000300.XSHG",
        symbols=["600519", "000001", "000002"],
    )
    assert bt_hfq["ok"] is True, bt_hfq
    data = bt_hfq["data"]
    assert data["pricing_mode"] == "hfq"
    assert data["benchmark_code"] == "000300.XSHG"
    assert data["execution_constraint_model"] == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL

    pos_by_code = {p["stock_code"]: p for p in data["positions"]}
    # 600519: exact 0.0% HFQ return (proves ex-div adjusted AND future adj_factor=99.0 ignored!)
    assert pos_by_code["600519"]["return_pct"] == pytest.approx(0.0, abs=1e-4)
    assert pos_by_code["600519"]["execution_constraint_status"] == "passed"
    assert pos_by_code["600519"]["is_realizable"] == 1

    # 000001: +10% return, entry_limit_up_observed & exit_limit_down_observed => blocked, not realizable
    assert pos_by_code["000001"]["return_pct"] == pytest.approx(10.0, abs=1e-4)
    assert pos_by_code["000001"]["is_realizable"] == 0
    assert pos_by_code["000001"]["execution_constraint_status"] == "blocked"
    assert "entry_limit_up_observed" in pos_by_code["000001"]["execution_constraint_reasons"]
    assert "exit_limit_down_observed" in pos_by_code["000001"]["execution_constraint_reasons"]

    # 000002: exit_suspended & st_interval_active => blocked, stale mark carried forward
    assert pos_by_code["000002"]["is_realizable"] == 0
    assert pos_by_code["000002"]["is_stale_mark"] == 1
    assert "exit_suspended" in pos_by_code["000002"]["execution_constraint_reasons"]
    assert "st_interval_active" in pos_by_code["000002"]["execution_constraint_reasons"]

    csum = data["summary"]["execution_constraint_summary"]
    assert csum["model"] == A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL
    assert csum["proxy_threshold_used"] is False
    assert csum["future_data_used"] is False
    assert csum["limit_events"]["real_limit_up_days"] == 1
    assert csum["limit_events"]["real_limit_down_days"] == 1
    assert csum["limit_events"]["broken_board_days"] == 1
    assert csum["suspension"]["suspended_day_count"] == 1
    assert csum["st_risk"]["st_position_count"] == 1
    assert csum["audit_event_count"] >= 4

    # Persisted run and QDC Shenwan industry attribution work cleanly
    loaded = get_static_backtest(data["run_id"])
    assert loaded is not None
    assert loaded["pricing_mode"] == "hfq"
    attr = get_static_backtest_industry_attribution(data["run_id"], level="l1")
    assert attr is not None and attr["status"] == "ready"
    assert attr["provenance"]["taxonomy"] == "shenwan_qdc"
    assert len(attr["rows"]) == 3

    # 2) Raw mode comparison on 600519 shows -50.0% unadjusted drop
    bt_raw = execute_static_backtest(
        universe_snapshot_id=f"qdc_universe:{days[0]}",
        entry_date=days[0],
        end_date=days[-1],
        pricing_mode="raw",
        execution_constraint_model=A_SHARE_FACT_CHECK_V2_CONSTRAINT_MODEL,
        symbols=["600519"],
    )
    assert bt_raw["ok"] is True
    assert bt_raw["data"]["pricing_mode"] == "raw"
    assert bt_raw["data"]["positions"][0]["return_pct"] == pytest.approx(-50.0, abs=1e-4)


def test_s5_historical_replay_default_and_configurable_benchmark(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Historical signal replay defaults to 000300.XSHG and supports configurable benchmark_code."""
    qdc_db = tmp_path / "qdc_s5_replay.sqlite"
    days = _build_s5_qdc_fixture(qdc_db)
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(qdc_db))
    assert DEFAULT_REPLAY_BENCHMARK_CODE == "000300.XSHG"

    res_default = run_historical_signal_replay(
        run_id="replay-default-1",
        start_date=days[0],
        end_date=days[1],
        domain_ids=["ai_server"],
        mode="partial",
    )
    assert res_default["results"][0]["detail"]["benchmark"]["code"] == "000300.XSHG"
    assert res_default["results"][0]["detail"]["benchmark"]["available"] is True

    res_custom = run_historical_signal_replay(
        run_id="replay-custom-1",
        start_date=days[0],
        end_date=days[1],
        domain_ids=["ai_server"],
        mode="partial",
        benchmark_code="000001.SH",
    )
    assert res_custom["results"][0]["detail"]["benchmark"]["code"] == "000001.XSHG"
    assert res_custom["results"][0]["detail"]["benchmark"]["available"] is True
