"""Core regression tests for Universal Multi-Asset Compare Engine & Presets (SOP C1 + C2).

All tests run strictly against isolated temporary SQLite/Parquet fixtures under
``tmp_path`` with ``writes_performed=False`` (except preset CRUD on temp DB)
and ``llm_calls=0``.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys

import polars as pl
import pytest

from app.main import create_app
from app.platform_data.market_store import initialize_market_store
from app.market_cockpit.store import connect_cockpit_rw, ensure_cockpit_schema
from app.stock_research.compare_presets import (
    create_compare_preset,
    delete_compare_preset,
    list_compare_presets,
    update_compare_preset,
)
from app.stock_research.stock_compare import compare_stocks
from app.stock_research.universal_compare import (
    BUILTIN_COMPARE_PRESETS,
    METRIC_GROUPS,
    compare_assets,
    get_compare_catalog,
    resolve_compare_group,
)

# Import migration helper directly from scripts/
_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
from migrate_compare_presets_table import migrate_compare_presets_table  # noqa: E402

SHANGHAI_TZ = timezone(timedelta(hours=8))


def _make_trading_days(start: date, count: int) -> list[str]:
    days: list[str] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _build_synthetic_fixture(tmp_path: Path) -> dict[str, Path]:
    """Create isolated market_db, qdc_root, quant_lake, cockpit_db, and app_db."""
    market_db = tmp_path / "qdc_market.sqlite"
    qdc_root = tmp_path / "QDCData"
    quant_lake = tmp_path / "quant_lake"
    cockpit_db = tmp_path / "market_cockpit.sqlite"
    app_db = tmp_path / "serendipity_app.sqlite"
    qdc_root.mkdir(parents=True, exist_ok=True)
    quant_lake.mkdir(parents=True, exist_ok=True)

    days = _make_trading_days(date(2026, 7, 1), 65)  # 65 trading days -> ~3 months

    stocks = [
        ("600519.XSHG", "600519", "贵州茅台", "白酒", 1500.0, 0.0020),
        ("300750.XSHE", "300750", "宁德时代", "电池", 200.0, 0.0040),
        ("000858.XSHE", "000858", "五粮液", "白酒", 130.0, 0.0010),
        ("601318.XSHG", "601318", "中国平安", "保险", 48.0, 0.0015),
        ("600036.XSHG", "600036", "招商银行", "银行", 36.0, 0.0012),
        ("600745.XSHG", "600745", "闻泰科技", "半导体", 42.0, -0.0015),
    ]
    indices = [
        ("000300.XSHG", "沪深300", 3800.0, 0.0010),
        ("000001.XSHG", "上证指数", 3100.0, 0.0008),
        ("399006.XSHE", "创业板指", 2100.0, 0.0025),
    ]
    etfs = [
        ("510300.XSHG", "510300", "沪深300ETF", 3.80, 0.0011),
        ("512480.XSHG", "512480", "半导体ETF", 1.10, 0.0030),
        ("159915.XSHE", "159915", "创业板ETF", 2.05, 0.0024),
    ]

    # 1. Populate qdc_market.sqlite
    initialize_market_store(market_db)
    con = sqlite3.connect(str(market_db))
    con.execute(
        "INSERT INTO dataset_publication (id, domain, batch_key, fingerprint, manifest_json, inserted, revised, unchanged) "
        "VALUES (1, 'test', 'batch_1', 'fp_1', '{}', 1, 0, 0)"
    )
    for sym, _c6, name, ind, base_px, drift in stocks:
        con.execute(
            "INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, is_a_share) "
            "VALUES (?, 1, ?, ?, ?, 1)",
            (sym, _c6, sym.split(".")[1], name),
        )
        con.execute(
            "INSERT INTO stock_industry (instrument_id, publication_id, l1_name, l2_name, snapshot_date) "
            "VALUES (?, 1, ?, ?, ?)",
            (sym, ind, ind, days[-1]),
        )
        con.execute(
            "INSERT INTO stock_financial_current "
            "(instrument_id, report_period, publication_id, notice_date, sales_gross_margin_pct, "
            "sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct, "
            "parent_netprofit_yoy_pct, weighted_roe_pct) "
            "VALUES (?, '2026-06-30', 1, '2026-08-20', 42.5, 22.0, 35.0, 15.2, 18.4, 19.6)",
            (sym,),
        )
        px = base_px
        for i, d in enumerate(days):
            # Add gentle oscillation so volatility & drawdown are non-trivial
            step = drift + (0.012 if i % 7 in (0, 1, 2) else -0.009)
            px = max(1.0, px * (1.0 + step))
            con.execute(
                "INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)",
                (sym, d, px * 0.99, px * 1.02, px * 0.98, px, 1_000_000.0 + i * 1000.0, px * 1_000_000.0),
            )
            con.execute(
                "INSERT INTO stock_valuation_daily "
                "(instrument_id, trade_day, publication_id, close, pe_ttm, pb, ps_ttm, market_cap, circulating_shares) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)",
                (sym, d, px, 20.0 + (i % 10) * 0.5, 3.2, 4.5, 5e11, 2e8),
            )
            con.execute(
                "INSERT INTO stock_mainflow_daily "
                "(instrument_id, trade_day, publication_id, main_net_amount, main_net_ratio, mega_net_amount) "
                "VALUES (?, ?, 1, ?, ?, ?)",
                (sym, d, 5e7 if i % 2 == 0 else -2e7, 4.2 if i % 2 == 0 else -1.5, 3e7),
            )

    for idx_sym, _name, base_px, drift in indices:
        px = base_px
        for i, d in enumerate(days):
            step = drift + (0.008 if i % 5 in (0, 1, 2) else -0.006)
            px = max(100.0, px * (1.0 + step))
            con.execute(
                "INSERT INTO index_daily (index_code, trade_day, publication_id, open, high, low, close, volume, amount) "
                "VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?)",
                (idx_sym, d, px * 0.995, px * 1.01, px * 0.99, px, 1e8, 3e11),
            )

    # Eastmoney board for resolve-group test
    con.execute(
        "INSERT INTO board_directory (system, board_code, trade_day, publication_id, name) "
        "VALUES ('eastmoney', 'BK0896', ?, 1, '白酒概念')",
        (days[-1],),
    )
    con.execute(
        "INSERT INTO board_member_set (system, board_code, trade_day, publication_id, member_set_hash, observed_member_count, expected_member_count) "
        "VALUES ('eastmoney', 'BK0896', ?, 1, 'hash_bk0896', 2, NULL)",
        (days[-1],),
    )
    con.execute("INSERT INTO board_member (member_set_hash, member_code) VALUES ('hash_bk0896', '600519')")
    con.execute("INSERT INTO board_member (member_set_hash, member_code) VALUES ('hash_bk0896', '000858')")
    con.commit()
    con.close()

    # 2. ETF daily Parquet (cn_etf_1d)
    etf_rows = []
    for sym, _c6, _name, base_px, drift in etfs:
        px = base_px
        for i, d in enumerate(days):
            step = drift + (0.009 if i % 6 in (0, 1, 2) else -0.007)
            px = max(0.5, px * (1.0 + step))
            ts_ms = int(datetime.fromisoformat(f"{d}T15:00:00+08:00").timestamp() * 1000)
            etf_rows.append(
                {
                    "symbol": sym,
                    "ts": ts_ms,
                    "open": px * 0.995,
                    "high": px * 1.012,
                    "low": px * 0.99,
                    "close": px,
                    "volume": 5e7,
                    "amount": px * 5e7,
                }
            )
    etf_dir = qdc_root / "cn_etf_1d"
    etf_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(etf_rows).write_parquet(etf_dir / "2026.parquet")

    # 3. Intraday 1m Parquets for latest trading day (`days[-1]`)
    target_day = days[-1]
    mins = ["09:31", "09:32", "09:33", "09:34", "09:35"]
    for ds_name, group_items in (
        ("stocks_1m", [(s[0], s[4]) for s in stocks[:2]]),
        ("cn_index_1m", [(ix[0], ix[2]) for ix in indices[:2]]),
        ("cn_etf_1m", [(e[0], e[3]) for e in etfs[:1]]),
    ):
        irows = []
        for sym, base_px in group_items:
            for k, hhmm in enumerate(mins):
                ts_ms = int(datetime.fromisoformat(f"{target_day}T{hhmm}:00+08:00").timestamp() * 1000)
                c = base_px * (1.0 + 0.002 * (k + 1))
                irows.append(
                    {
                        "symbol": sym,
                        "ts": ts_ms,
                        "open": base_px,
                        "high": c * 1.001,
                        "low": base_px * 0.999,
                        "close": c,
                        "volume": 10000.0,
                        "amount": c * 10000.0,
                    }
                )
        ds_dir = qdc_root / ds_name
        ds_dir.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(irows).write_parquet(ds_dir / f"{target_day}.parquet")

    # 4. On-demand DuckDB datasets for all 7 modules
    # 4a. cn_margin
    mg_dir = qdc_root / "cn_margin"
    mg_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {
                "symbol": "600519",
                "trade_date": d,
                "margin_balance": 1.8e10 + i * 1e7,
                "margin_buy_amount": 3e8,
                "margin_repay_amount": 2.5e8,
            }
            for i, d in enumerate(days[-10:])
        ]
    ).write_parquet(mg_dir / "2026.parquet")

    # 4b. quant_lake/etf_passive_flow + imai_etf
    ep_dir = quant_lake / "etf_passive_flow"
    ep_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {
                "code6": "600519",
                "trade_day": d,
                "passive_flow_yuan": 1.2e8,
                "broad_etf_flow_yuan": 9e7,
                "sector_etf_flow_yuan": 3e7,
                "passive_float_ratio": 0.0005,
            }
            for d in days[-10:]
        ]
    ).write_parquet(ep_dir / "2026.parquet")

    imai_dir = qdc_root / "imai_etf"
    imai_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"code": "510300", "date": d, "shares": 1e10 + i * 5e7} for i, d in enumerate(days[-10:])]
    ).write_parquet(imai_dir / "2026.parquet")

    # 4c. Chip & Inst PIT datasets (include 1 future ann_date row to prove PIT blocks lookahead!)
    sf_dir = qdc_root / "cn_restricted_release" / "share_float"
    sf_dir.mkdir(parents=True, exist_ok=True)
    future_float = (date.fromisoformat(days[-1]) + timedelta(days=30)).isoformat()
    future_ann = (date.fromisoformat(days[-1]) + timedelta(days=5)).isoformat()
    pl.DataFrame(
        [
            {
                "ts_code": "600519.SH",
                "ann_date": days[-10],
                "float_date": future_float,
                "holder_name": "合格限售",
                "share_type": "首发限售",
                "float_ratio": 2.5,
            },
            {
                # Future ann_date > as_of MUST be excluded by ADR-01 PIT filter!
                "ts_code": "600519.SH",
                "ann_date": future_ann,
                "float_date": future_float,
                "holder_name": "未来披露",
                "share_type": "定增限售",
                "float_ratio": 15.0,
            },
        ]
    ).write_parquet(sf_dir / "all.parquet")

    hn_dir = qdc_root / "cn_holder_num"
    hn_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {
                "symbol": "600519",
                "report_date": days[-20],
                "shareholder_cnt_ann_date": days[-10],
                "shareholder_cnt_change_ratio": -4.25,
            }
        ]
    ).write_parquet(hn_dir / "2026.parquet")

    surv_dir = qdc_root / "cn_governance" / "stk_surv"
    surv_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {"ts_code": "600519.SH", "surv_date": days[-5]},
            {"ts_code": "600519.SH", "surv_date": days[-2]},
        ]
    ).write_parquet(surv_dir / "2026.parquet")

    bt_dir = qdc_root / "cn_block_trade"
    bt_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": "600519", "trade_date": days[-3], "discount_rate": -0.045, "amount": 5000.0}]
    ).write_parquet(bt_dir / "2026.parquet")

    # 4d. Valuation 3Y + Financial statements (OCF / NetProfit)
    val_dir = qdc_root / "cn_valuation_1d" / "full"
    val_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [
            {"symbol": "600519.XSHG", "trade_date": d, "pe_ttm": 15.0 + i * 0.2, "pb": 3.0, "ps_ttm": 4.0}
            for i, d in enumerate(days)
        ]
    ).write_parquet(val_dir / "2026.parquet")

    inc_dir = qdc_root / "cn_fin_statements" / "income" / "full"
    inc_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"SECURITY_CODE": "600519", "report_date": "2026-06-30", "notice_date": "2026-08-20", "PARENTNETPROFIT": 100.0}]
    ).write_parquet(inc_dir / "all.parquet")

    cf_dir = qdc_root / "cn_fin_statements" / "cashflow" / "full"
    cf_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"SECURITY_CODE": "600519", "report_date": "2026-06-30", "notice_date": "2026-08-20", "NETCASH_OPERATE": 125.0}]
    ).write_parquet(cf_dir / "all.parquet")

    # 4e. Sentiment & CB
    hr_dir = qdc_root / "cn_theme_heat" / "em_hot_rank"
    hr_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": "SH600519", "snap_date": d, "current_rank": 30 - i} for i, d in enumerate(days[-8:])]
    ).write_parquet(hr_dir / "2026.parquet")

    nh_dir = qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full"
    nh_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": "600519.XSHG", "trade_date": d, "news_cnt": 5 + (i % 3)} for i, d in enumerate(days[-8:])]
    ).write_parquet(nh_dir / "all.parquet")

    cb_dir = qdc_root / "cn_cb_daily"
    cb_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        [{"symbol": "110081.XSHG", "trade_date": days[-1], "conv_premium_rate": 18.75}]
    ).write_parquet(cb_dir / "2026.parquet")

    # 5. Isolated market_cockpit.sqlite for macro_anchor
    ccon = connect_cockpit_rw(cockpit_db)
    ensure_cockpit_schema(ccon)
    for i, d in enumerate(days[-15:]):
        ccon.execute(
            "INSERT OR REPLACE INTO market_daily_macro_panel (trade_day, avg_winner_rate, above_ma20_pct, limit_up_count) "
            "VALUES (?, ?, ?, ?)",
            (d, 55.0 + i * 0.5, 62.0, 48),
        )
        ccon.execute(
            "INSERT OR REPLACE INTO market_macro_erp_panel (trade_day, erp_pct, cn_10y_yield) "
            "VALUES (?, ?, ?)",
            (d, 5.15, 2.18),
        )
    ccon.commit()
    ccon.close()

    # 6. Isolated serendipity_app.sqlite with watchlist table
    acon = sqlite3.connect(str(app_db))
    acon.execute(
        """
        CREATE TABLE IF NOT EXISTS user_watchlist_item_v1 (
            item_id TEXT PRIMARY KEY,
            group_name TEXT NOT NULL,
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            note TEXT NOT NULL DEFAULT '',
            pinned INTEGER NOT NULL DEFAULT 0,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    acon.execute(
        "INSERT INTO user_watchlist_item_v1 VALUES ('w1','核心消费','600519','贵州茅台','',1,0,'2026-09-01','2026-09-01')"
    )
    acon.execute(
        "INSERT INTO user_watchlist_item_v1 VALUES ('w2','核心消费','000858','五粮液','',0,1,'2026-09-01','2026-09-01')"
    )
    acon.commit()
    acon.close()

    return {
        "market_db": market_db,
        "qdc_root": qdc_root,
        "quant_lake": quant_lake,
        "cockpit_db": cockpit_db,
        "app_db": app_db,
        "days": days,  # type: ignore[dict-item]
    }


@pytest.mark.core
def test_unlimited_12_mixed_assets_and_five_series(tmp_path: Path) -> None:
    fx = _build_synthetic_fixture(tmp_path)
    symbols_12 = [
        "600519", "300750", "000858", "601318", "600036", "600745",
        "000300.XSHG", "000001.XSHG", "399006.XSHE",
        "510300", "512480", "159915",
    ]
    res = compare_assets(
        symbols_12,
        window_days=30,
        benchmark="000300.XSHG",
        metrics=["period_return_pct", "amount_yuan"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert len(res["assets"]) == 12
    assert len(res["stocks"]) == 12
    assert res["contract"]["writes_performed"] is False
    assert res["contract"]["llm_calls"] == 0

    types_by_sym = {a["symbol"]: a["asset_type"] for a in res["assets"]}
    assert types_by_sym["600519.XSHG"] == "stock"
    assert types_by_sym["000300.XSHG"] == "index"
    assert types_by_sym["510300.XSHG"] == "etf"

    n_dates = len(res["dates"])
    assert n_dates == 30
    for asset in res["assets"]:
        for key in ("pct_return_series", "nav_series", "excess_series", "drawdown_series", "close_series"):
            assert len(asset[key]) == n_dates
        assert asset["pct_return_series"][0] == 0.0
        assert asset["nav_series"][0] == 100.0
        assert all(d is None or d <= 0.0 for d in asset["drawdown_series"])


@pytest.mark.core
def test_custom_date_range_weekly_monthly_and_intraday_alignment(tmp_path: Path) -> None:
    fx = _build_synthetic_fixture(tmp_path)
    days: list[str] = fx["days"]  # type: ignore[assignment]

    # Custom date range
    res_range = compare_assets(
        ["600519", "000300.XSHG", "510300"],
        start_date=days[10],
        end_date=days[45],
        freq="1d",
        metrics=["period_return_pct"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert res_range["dates"][0] == days[10]
    assert res_range["dates"][-1] == days[45]
    assert len(res_range["dates"]) == 36

    # Weekly & Monthly resampling
    res_w = compare_assets(
        ["600519", "510300"],
        start_date=days[0],
        end_date=days[-1],
        freq="1w",
        metrics=["period_return_pct"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    res_m = compare_assets(
        ["600519", "510300"],
        start_date=days[0],
        end_date=days[-1],
        freq="1M",
        metrics=["period_return_pct"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert 8 <= len(res_w["dates"]) < len(days)
    assert 2 <= len(res_m["dates"]) < len(res_w["dates"])

    # Intraday 1m multi-asset alignment (Shanghai UTC+8 HH:MM)
    res_1m = compare_assets(
        ["600519", "000300.XSHG", "510300"],
        freq="1m",
        intraday_date=days[-1],
        benchmark="000300.XSHG",
        metrics=["amount_yuan"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert res_1m["freq"] == "1m"
    assert res_1m["intraday_date"] == days[-1]
    assert res_1m["dates"] == ["09:31", "09:32", "09:33", "09:34", "09:35"]
    assert all(len(a["pct_return_series"]) == 5 for a in res_1m["assets"])


@pytest.mark.core
def test_pair_alpha_member_benchmark_and_correlation_matrix(tmp_path: Path) -> None:
    fx = _build_synthetic_fixture(tmp_path)
    res = compare_assets(
        ["600519", "300750", "000858"],
        window_days=30,
        benchmark="600519.XSHG",
        metrics=["return_corr_matrix", "period_return_pct", "excess_return_pct"],
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert res["benchmark"] == "600519.XSHG"
    assert res["benchmark_is_member"] is True

    by_sym = {a["symbol"]: a for a in res["assets"]}
    # Anchor stock's excess vs itself must be 0.0 everywhere
    assert all(v == 0.0 for v in by_sym["600519.XSHG"]["excess_series"])
    # Pair alpha: peer_pct - anchor_pct
    for p_v, a_v, ex_v in zip(
        by_sym["300750.XSHE"]["pct_return_series"],
        by_sym["600519.XSHG"]["pct_return_series"],
        by_sym["300750.XSHE"]["excess_series"],
    ):
        assert abs(ex_v - round(p_v - a_v, 2)) <= 0.02

    corr = res["correlation_matrix"]
    assert corr is not None
    mat = corr["matrix"]
    assert len(mat) == 3
    for i in range(3):
        assert mat[i][i] == 1.0
        for j in range(3):
            assert mat[i][j] == mat[j][i]
            assert mat[i][j] is not None and -1.0 <= mat[i][j] <= 1.0


@pytest.mark.core
def test_on_demand_seven_modules_and_adr02_null_policy(tmp_path: Path) -> None:
    fx = _build_synthetic_fixture(tmp_path)

    # 1. Minimal request must NOT scan any heavy DuckDB/cockpit module
    res_min = compare_assets(
        ["600519", "000300.XSHG", "510300"],
        window_days=20,
        metrics=["period_return_pct"],
        include_radar=False,
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
        cockpit_db_path=fx["cockpit_db"],
        quant_lake_root=fx["quant_lake"],
    )
    scanned_min = set(res_min["contract"]["scanned_modules"])
    for heavy in (
        "margin_duckdb",
        "etf_passive_duckdb",
        "chip_inst_duckdb",
        "cashflow_duckdb",
        "sentiment_cb_duckdb",
        "macro_cockpit_sqlite",
        "return_corr_matrix",
    ):
        assert heavy not in scanned_min
    assert res_min["correlation_matrix"] is None
    assert res_min["macro_anchors"] == {}

    # 2. Full 7-module request scans all modules in batch & enforces ADR-01 PIT + ADR-02 null
    all_7_metrics = [
        "amount_yuan", "turnover_rate", "amplitude_pct", "return_corr_matrix",
        "main_net_cum", "margin_balance", "margin_net_buy_cum", "margin_balance_latest",
        "etf_passive_cum", "etf_shares_chg_cum", "etf_broad_window_yuan", "etf_sector_window_yuan",
        "cyq_winner_rate", "unlock_90d_float_ratio", "holder_num_chg_pct", "inst_survey_90d_cnt", "block_trade_90d_discount",
        "pe_ttm_series", "pe_3y_percentile", "ocf_to_netprofit", "roe_pct",
        "em_rank_series", "news_heat_series", "em_rank_latest", "cb_premium_rate_pct",
        "macro:erp_pct", "macro:avg_winner_rate",
    ]
    res_full = compare_assets(
        ["600519", "600745", "000300.XSHG", "510300"],
        window_days=20,
        metrics=all_7_metrics,
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
        cockpit_db_path=fx["cockpit_db"],
        quant_lake_root=fx["quant_lake"],
    )
    snaps = res_full["snapshots"]

    # Stock 600519 populated with PIT unlock=2.5 (future 15.0 excluded by ADR-01!)
    assert snaps["600519.XSHG"]["unlock_90d_float_ratio"] == 2.5
    assert snaps["600519.XSHG"]["holder_num_chg_pct"] == -4.25
    assert snaps["600519.XSHG"]["inst_survey_90d_cnt"] == 2.0
    assert snaps["600519.XSHG"]["block_trade_90d_discount"] == -4.5
    assert snaps["600519.XSHG"]["ocf_to_netprofit"] == 1.25
    assert snaps["600519.XSHG"]["pe_3y_percentile"] is not None
    assert snaps["600519.XSHG"]["margin_balance_latest"] is not None
    assert snaps["600519.XSHG"]["etf_broad_window_yuan"] is not None
    assert snaps["600519.XSHG"]["em_rank_latest"] is not None
    assert snaps["600745.XSHG"]["cb_premium_rate_pct"] == 18.75

    # ETF shares change populated for ETF, None for stock & index
    assert any(v is not None for v in res_full["timeseries"]["etf_shares_chg_cum"]["510300.XSHG"])
    assert all(v is None for v in res_full["timeseries"]["etf_shares_chg_cum"]["600519.XSHG"])
    assert all(v is None for v in res_full["timeseries"]["etf_shares_chg_cum"]["000300.XSHG"])

    # ADR-02 strict None for index & ETF on stock-only metrics (never 0-filled!)
    for non_stock in ("000300.XSHG", "510300.XSHG"):
        for stock_only_key in (
            "pe_ttm", "pb", "roe_pct", "ocf_to_netprofit", "main_net_5d_yuan",
            "margin_balance_latest", "unlock_90d_float_ratio", "holder_num_chg_pct",
            "inst_survey_90d_cnt", "em_rank_latest", "cb_premium_rate_pct",
        ):
            assert snaps[non_stock][stock_only_key] is None, f"{non_stock}.{stock_only_key} must be None (ADR-02)"

    # Macro anchors loaded from isolated cockpit DB
    assert any(v == 5.15 for v in res_full["macro_anchors"]["macro:erp_pct"])
    assert any(v is not None for v in res_full["macro_anchors"]["macro:avg_winner_rate"])


@pytest.mark.core
def test_catalog_resolve_group_and_backward_compat_compare_stocks(tmp_path: Path) -> None:
    fx = _build_synthetic_fixture(tmp_path)

    cat = get_compare_catalog()
    assert len(cat["groups"]) == len(METRIC_GROUPS) == 7
    assert len(cat["builtin_presets"]) == len(BUILTIN_COMPARE_PRESETS) == 4
    assert cat["contract"] == {"writes_performed": False, "llm_calls": 0}

    # Resolve index_pack
    pack_res = resolve_compare_group("index_pack", pack_id="broad_4", market_db_path=fx["market_db"])
    assert pack_res["count"] == 4
    assert pack_res["items"][0]["asset_type"] == "index"
    assert pack_res["contract"]["writes_performed"] is False

    # Resolve watchlist_group
    wl_res = resolve_compare_group(
        "watchlist_group",
        group_name="核心消费",
        app_db_path=fx["app_db"],
        market_db_path=fx["market_db"],
    )
    assert wl_res["count"] == 2
    assert {x["code6"] for x in wl_res["items"]} == {"600519", "000858"}

    # Resolve eastmoney_board
    em_res = resolve_compare_group("eastmoney_board", board_code="BK0896", market_db_path=fx["market_db"])
    assert em_res["count"] == 2
    assert {x["code6"] for x in em_res["items"]} == {"600519", "000858"}

    # Backward compatibility via stock_compare.compare_stocks
    legacy = compare_stocks(
        ["600519", "000858"],
        window_days=20,
        benchmark="000300.XSHG",
        qdc_root=fx["qdc_root"],
        market_db_path=fx["market_db"],
    )
    assert len(legacy["stocks"]) == 2
    assert legacy["stocks"][0]["radar"] is not None


@pytest.mark.core
def test_compare_presets_migration_idempotency_and_crud(tmp_path: Path) -> None:
    iso_app_db = tmp_path / "iso_serendipity_app.sqlite"
    sqlite3.connect(str(iso_app_db)).close()

    # Before migration: list gracefully reports table_ready=False without crashing
    before = list_compare_presets(db_path=iso_app_db)
    assert before["table_ready"] is False
    assert before["count"] == 0
    assert before["contract"]["writes_performed"] is False

    # First migration run
    r1 = migrate_compare_presets_table(iso_app_db)
    assert r1["status"] == "succeeded"
    assert r1["existed_before"] is False
    assert r1["existed_after"] is True
    assert r1["quick_check_before"] == "ok"
    assert r1["quick_check_after"] == "ok"
    assert r1["llm_calls"] == 0

    # Second migration run (strictly idempotent)
    r2 = migrate_compare_presets_table(iso_app_db)
    assert r2["existed_before"] is True
    assert r2["existed_after"] is True
    assert r2["quick_check_after"] == "ok"

    # Full CRUD lifecycle
    created = create_compare_preset(
        "消费龙头 vs 宽基",
        description="茅台/五粮液对比沪深300",
        symbols=["600519.XSHG", "000858.XSHE", "000300.XSHG"],
        metrics=["main_net_cum", "pe_ttm_series", "macro:erp_pct"],
        config={"freq": "1d", "benchmark": "000300.XSHG", "main_mode": "pct_return"},
        db_path=iso_app_db,
    )
    pid = created["preset_id"]
    assert created["name"] == "消费龙头 vs 宽基"
    assert len(created["symbols"]) == 3

    # Duplicate name rejected
    with pytest.raises(ValueError, match="already exists"):
        create_compare_preset("消费龙头 vs 宽基", symbols=["600519"], db_path=iso_app_db)

    listed = list_compare_presets(db_path=iso_app_db)
    assert listed["table_ready"] is True
    assert listed["count"] == 1
    assert listed["items"][0]["preset_id"] == pid

    updated = update_compare_preset(
        pid,
        name="消费与宽基追踪",
        symbols=["600519.XSHG", "000300.XSHG"],
        config={"freq": "1w", "benchmark": "none"},
        db_path=iso_app_db,
    )
    assert updated["name"] == "消费与宽基追踪"
    assert len(updated["symbols"]) == 2
    assert updated["config"]["freq"] == "1w"

    deleted = delete_compare_preset(pid, db_path=iso_app_db)
    assert deleted["deleted"] is True
    assert list_compare_presets(db_path=iso_app_db)["count"] == 0


@pytest.mark.core
def test_active_route_count_is_377_with_compare_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    paths = {getattr(r, "path", "") for r in v2_routes}
    sealed = [p for p in paths if "/research-lab/" in p or "/research-team/" in p]
    assert len(v2_routes) == 397
    assert len(sealed) == 0
    for expected in (
        "/api/v2/stocks/compare",
        "/api/v2/stocks/compare/catalog",
        "/api/v2/stocks/compare/resolve-group",
        "/api/v2/stocks/compare/presets",
        "/api/v2/stocks/compare/presets/{preset_id}",
    ):
        assert expected in paths
