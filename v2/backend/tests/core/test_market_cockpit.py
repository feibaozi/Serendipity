"""Core offline unit tests for Market Cockpit Terminal (Scheme A + S1)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.market_cockpit.capital_queries import (
    get_capital_leaders,
    get_capital_overview,
    get_etf_flows,
)
from app.market_cockpit.queries import (
    get_cockpit_status,
    get_instrument_bars,
    get_instrument_catalog,
    get_instrument_intraday,
    get_macro_panel_series,
)
from app.market_cockpit.sentiment_queries import (
    get_lhb_overview,
    get_sentiment_and_ladder,
)
from app.market_cockpit.sync import sync_market_cockpit

SH_TZ = timezone(timedelta(hours=8))


def _write_pq(path: Path, table: pa.Table) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def _seed_synthetic_qdc(root: Path) -> None:
    # 1. cn_index_1d: 30 trading days for 000001.XSHG
    days = [date(2026, 11, 2) + timedelta(days=i) for i in range(30)]
    ts_list = [int(datetime(d.year, d.month, d.day, 0, 0, tzinfo=SH_TZ).timestamp() * 1000) for d in days]
    closes = [3500.0 + i * 5.0 for i in range(30)]
    _write_pq(
        root / "cn_index_1d" / "2026.parquet",
        pa.table({
            "ts": ts_list,
            "symbol": ["000001.XSHG"] * 30,
            "open": [c - 2.0 for c in closes],
            "high": [c + 6.0 for c in closes],
            "low": [c - 5.0 for c in closes],
            "close": closes,
            "volume": [1e9] * 30,
            "amount": [5e11] * 30,
            "source": ["test"] * 30,
        }),
    )

    # 2. cn_index_1m for 2026-11-15 (5 bars)
    target_day = days[13]
    t0 = datetime(target_day.year, target_day.month, target_day.day, 9, 31, tzinfo=SH_TZ)
    m_ts = [int((t0 + timedelta(minutes=i)).timestamp() * 1000) for i in range(5)]
    _write_pq(
        root / "cn_index_1m" / f"{target_day.isoformat()}.parquet",
        pa.table({
            "ts": m_ts,
            "symbol": ["000001.XSHG"] * 5,
            "open": [3562.0, 3563.0, 3564.0, 3566.0, 3565.0],
            "high": [3564.0, 3565.0, 3567.0, 3568.0, 3567.0],
            "low": [3561.0, 3562.0, 3563.0, 3564.0, 3564.0],
            "close": [3563.0, 3564.0, 3566.0, 3565.0, 3567.0],
            "volume": [1e8, 2e8, 1.5e8, 1e8, 1.2e8],
            "amount": [1e10, 2e10, 1.5e10, 1e10, 1.2e10],
            "source": ["test"] * 5,
        }),
    )

    # 3. cn_daily_full + cn_mainflow_1d + cn_chips + cn_tech_calc + cn_hsgt + cn_limit_flag
    _write_pq(
        root / "cn_daily_full" / "2026-11.parquet",
        pa.table({
            "ts": ts_list[:5] * 2,
            "symbol": ["000001.XSHE"] * 5 + ["600519.XSHG"] * 5,
            "open": [10.0, 10.2, 10.4, 10.1, 10.5, 1500.0, 1510.0, 1505.0, 1520.0, 1530.0],
            "high": [10.3, 10.5, 10.6, 10.4, 10.8, 1520.0, 1525.0, 1515.0, 1535.0, 1545.0],
            "low": [9.9, 10.1, 10.2, 10.0, 10.4, 1490.0, 1500.0, 1495.0, 1510.0, 1520.0],
            "close": [10.2, 10.4, 10.1, 10.5, 10.7, 1510.0, 1505.0, 1520.0, 1530.0, 1540.0],
            "volume": [1e6] * 10,
            "amount": [1e8] * 10,
            "source": ["test"] * 10,
        }),
    )
    d_strs = [d.isoformat() for d in days[:5]]
    _write_pq(
        root / "cn_mainflow_1d" / "2026-11.parquet",
        pa.table({
            "trade_date": d_strs,
            "symbol": ["000001.XSHE"] * 5,
            "today_main_net_inflow": [1e8, -5e7, 2e8, 3e8, -1e8],
            "today_mega_order_net_inflow": [6e7, -2e7, 1e8, 1.5e8, -5e7],
            "today_large_order_net_inflow": [4e7, -3e7, 1e8, 1.5e8, -5e7],
            "today_mid_order_net_inflow": [-4e7, 2e7, -1e8, -1e8, 5e7],
            "today_small_order_net_inflow": [-6e7, 3e7, -1e8, -2e8, 5e7],
        }),
    )
    _write_pq(
        root / "cn_chips" / "2026-11.parquet",
        pa.table({
            "ts_code": ["000001.SZ"] * 5,
            "trade_date": days[:5],
            "winner_rate": [45.0, 52.0, 8.0, 92.0, 61.5],
        }),
    )
    _write_pq(
        root / "cn_hsgt" / "all.parquet",
        pa.table({
            "trade_date": days[:5],
            "north_money": [1200.0] * 5,
            "south_money": [45.0] * 5,
            "north_metric": ["turnover"] * 5,
            "north_unit": ["CNY_100million"] * 5,
            "north_turnover_cny": [1200.0, 1300.0, 1100.0, 1400.0, 1500.0],
            "north_net_buy_cny": [None] * 5,
            "south_net_buy_hkd": [45.0, 50.0, -10.0, 60.0, 35.0],
            "south_cumulative_net_buy_hkd": [30000.0] * 5,
        }),
    )
    _write_pq(
        root / "cn_limit_flag" / "2026-11.parquet",
        pa.table({
            "date": days[:5],
            "symbol": ["000001.XSHE"] * 5,
            "close_limit_up": [True, False, True, True, False],
            "close_limit_down": [False, False, False, False, True],
            "touched_up": [True, True, True, True, False],
            "pct_chg": [10.0, 3.5, 10.0, 10.0, -10.0],
        }),
    )


@pytest.mark.core
def test_market_cockpit_sync_bars_and_intraday_replay(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc"
    _seed_synthetic_qdc(qdc_root)
    db_path = tmp_path / "market_cockpit.sqlite"

    # Full sync + idempotent incremental re-sync
    res1 = sync_market_cockpit(source_root=qdc_root, db_path=db_path, since_date="2026-11-01", full=True)
    assert res1["status"] == "succeeded"
    assert res1["llm_calls"] == 0
    res2 = sync_market_cockpit(source_root=qdc_root, db_path=db_path, full=False)
    assert res2["status"] == "succeeded"

    status = get_cockpit_status(db_path=db_path)
    assert status["ready"] is True
    assert status["writes_performed"] is False
    assert status["available_dates_count"] == 5

    catalog = get_instrument_catalog(db_path=db_path)
    assert len(catalog["indices"]) >= 9
    assert len(catalog["featured_etfs"]) >= 10

    # Daily bars + indicators + overlay join
    bars = get_instrument_bars(
        symbol="000001.XSHG",
        period="1d",
        limit=30,
        overlay="avg_winner_rate",
        qdc_root=qdc_root,
        db_path=db_path,
    )
    assert len(bars["bars"]) == 30
    last = bars["latest_bar"]
    assert last is not None
    assert last["ma5"] is not None and last["ma20"] is not None
    assert last["macd_dif"] is not None and last["kdj_k"] is not None
    assert len(bars["overlay_series"]) == 5

    # Historical intraday replay (click-a-day drilldown)
    target_day = (date(2026, 11, 2) + timedelta(days=13)).isoformat()
    intra = get_instrument_intraday(
        symbol="000001.XSHG",
        trade_date=target_day,
        freq="1m",
        qdc_root=qdc_root,
        db_path=db_path,
    )
    assert intra["trade_date"] == target_day
    assert len(intra["points"]) == 5
    assert intra["points"][0]["time"] == "09:31"
    assert intra["points"][-1]["time"] == "09:35"
    assert intra["pre_close"] == pytest.approx(3560.0)
    assert intra["prev_trade_date"] == (date(2026, 11, 2) + timedelta(days=12)).isoformat()
    assert intra["next_trade_date"] == (date(2026, 11, 2) + timedelta(days=14)).isoformat()

    # ADR-04 honest HSGT north_metric preservation
    macro = get_macro_panel_series(limit=10, db_path=db_path)
    assert macro["ready"] is True
    assert macro["latest_day"]["north_metric"] == "turnover"
    assert macro["latest_day"]["north_unit"] == "CNY_100million"


@pytest.mark.core
def test_market_cockpit_phase2_capital_etf_and_leaders(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc"
    _seed_synthetic_qdc(qdc_root)
    days = [date(2026, 11, 2) + timedelta(days=i) for i in range(5)]
    ts_list = [int(datetime(d.year, d.month, d.day, 0, 0, tzinfo=SH_TZ).timestamp() * 1000) for d in days]
    d_strs = [d.isoformat() for d in days]

    # Seed ETF daily + shares + nav
    _write_pq(
        qdc_root / "cn_etf_1d" / "2026-11.parquet",
        pa.table({
            "ts": ts_list,
            "symbol": ["510300.XSHG"] * 5,
            "open": [4.0, 4.05, 4.1, 4.08, 4.12],
            "high": [4.08, 4.12, 4.15, 4.14, 4.18],
            "low": [3.98, 4.02, 4.06, 4.04, 4.10],
            "close": [4.05, 4.10, 4.08, 4.12, 4.16],
            "volume": [1e8] * 5,
            "amount": [4.1e8] * 5,
            "source": ["test"] * 5,
        }),
    )
    _write_pq(
        qdc_root / "imai_etf" / "2026-11.parquet",
        pa.table({
            "date": days,
            "code": ["510300"] * 5,
            "name": ["沪深300ETF"] * 5,
            "exchange": ["SSE"] * 5,
            "etf_type": ["ETF"] * 5,
            "shares": [1e9, 1.05e9, 1.02e9, 1.10e9, 1.20e9],
            "source": ["test"] * 5,
        }),
    )
    # Seed margin + call auction
    _write_pq(
        qdc_root / "cn_margin" / "2026-11.parquet",
        pa.table({
            "trade_date": d_strs,
            "exchange": ["SSE"] * 5,
            "symbol": ["600519"] * 5,
            "name": ["贵州茅台"] * 5,
            "margin_balance": [2e10, 2.05e10, 2.03e10, 2.1e10, 2.15e10],
            "margin_buy_amount": [5e8, 6e8, 4e8, 7e8, 8e8],
            "margin_repay_amount": [4e8, 3e8, 5e8, 4e8, 5e8],
            "short_sell_balance": [1e7] * 5,
            "margin_total_balance": [2.01e10, 2.06e10, 2.04e10, 2.11e10, 2.16e10],
        }),
    )
    _write_pq(
        qdc_root / "cn_auction_1d" / "2026-11.parquet",
        pa.table({
            "trade_date": [d_strs[-1], d_strs[-1]],
            "symbol": ["600519.XSHG", "000001.XSHE"],
            "name": ["贵州茅台", "平安银行"],
            "auction_price": [1550.0, 10.1],
            "auction_change": [3.5, -3.2],
            "auction_amount": [2e8, 1.2e8],
            "auction_turnover_rate": [0.5, 0.8],
            "call_auction_vol_ratio": [2.4, 1.9],
        }),
    )

    db_path = tmp_path / "market_cockpit.sqlite"
    res = sync_market_cockpit(source_root=qdc_root, db_path=db_path, since_date="2026-11-01", full=True)
    assert res["status"] == "succeeded"

    ov = get_capital_overview(trade_date=d_strs[-1], limit=10, db_path=db_path)
    assert ov["ready"] is True
    assert ov["writes_performed"] is False
    assert ov["etf_flow_trade_day"] == d_strs[-1]
    assert len(ov["etf_category_summary"]) == 1
    assert ov["etf_category_summary"][0]["category"] == "broad"

    ef = get_etf_flows(trade_date=d_strs[-1], category="broad", sort="inflow", limit=10, db_path=db_path)
    assert ef["ready"] is True
    assert ef["items"][0]["code"] == "510300"
    assert ef["items"][0]["est_net_flow_yuan"] > 0

    ld = get_capital_leaders(trade_date=d_strs[-1], limit=5, qdc_root=qdc_root)
    assert ld["margin_trade_day"] == d_strs[-1]
    assert ld["margin_top_buy"][0]["code"] == "600519"
    assert ld["auction_surge"][0]["code"] == "600519"
    assert ld["auction_plunge"][0]["code"] == "000001"


@pytest.mark.core
def test_market_cockpit_phase3_sentiment_ladder_and_lhb(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc"
    _seed_synthetic_qdc(qdc_root)
    day = date(2026, 11, 6)
    day_str = day.isoformat()

    _write_pq(
        qdc_root / "cn_limitupdown_1d" / "2026-11.parquet",
        pa.table({
            "symbol": ["000001.XSHE", "600519.XSHG", "300750.XSHE"],
            "name": ["平安银行", "贵州茅台", "宁德时代"],
            "trade_date": [day, day, day],
            "tag": ["涨停", "涨停", "炸板"],
            "limit_up_streak": ["3连板", "首板", None],
            "limit_up_time": ["09:35:00", "10:15:00", "09:40:00"],
            "last_limit_up_time": ["09:35:00", "10:15:00", None],
            "open_times": [0, 1, 2],
            "order_block": [1.5e8, 8e7, 0.0],
            "amount": [1.2e9, 2.5e9, 3.1e9],
            "turnover_rate": [5.2, 2.1, 8.4],
            "pct_chg": [10.0, 10.0, 4.5],
            "auction_chg": [4.2, 1.8, 3.1],
            "auction_amount": [5e7, 8e7, 6e7],
            "main_net_amount": [2e8, 3e8, -1e8],
            "sector": ["银行", "白酒", "锂电池"],
        }),
    )
    _write_pq(
        qdc_root / "cn_lhb" / "2026-11.parquet",
        pa.table({
            "symbol": ["000001", "000001"],
            "name": ["平安银行", "平安银行"],
            "rank_date": [day_str, day_str],
            "direction": ["买入", "买入"],
            "seq_no": [1, 2],
            "broker_branch_name": ["机构专用", "国泰海通上海江苏路营业部"],
            "buy_amount": [1.2e8, 8e7],
            "sell_amount": [1e7, 5e6],
            "net_amount": [1.1e8, 7.5e7],
            "type": ["涨幅偏离值达7%", "涨幅偏离值达7%"],
        }),
    )

    db_path = tmp_path / "market_cockpit.sqlite"
    res = sync_market_cockpit(source_root=qdc_root, db_path=db_path, since_date="2026-11-01", full=True)
    assert res["status"] == "succeeded"

    sl = get_sentiment_and_ladder(trade_date=day_str, limit=15, db_path=db_path)
    assert sl["ready"] is True
    assert sl["writes_performed"] is False
    assert [g["label"] for g in sl["ladder_groups"]] == ["3连板", "首板"]
    assert len(sl["broken_pool"]) == 1
    assert sl["broken_pool"][0]["code6"] == "300750"

    lhb = get_lhb_overview(trade_date=day_str, limit=15, db_path=db_path)
    assert lhb["ready"] is True
    assert lhb["institution_stocks"][0]["code6"] == "000001"
    assert lhb["institution_stocks"][0]["net_yuan"] == pytest.approx(1.1e8)
    assert lhb["hot_branches"][0]["branch_name"] == "国泰海通上海江苏路营业部"
    assert len(lhb["stock_list"][0]["seats"]) == 2


@pytest.mark.core
def test_market_cockpit_phase4_intraday_indicators_minute_kline_and_tick_flow(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc"
    _seed_synthetic_qdc(qdc_root)
    prev_day = date(2026, 11, 14)
    target_day = date(2026, 11, 15)
    prev_str = prev_day.isoformat()
    target_str = target_day.isoformat()

    # Seed previous day 1m bars (30 bars) for cross-day EMA/RSI warm-up
    prev_ts = [
        int(datetime(prev_day.year, prev_day.month, prev_day.day, 14, 30 + m, tzinfo=SH_TZ).timestamp() * 1000)
        for m in range(30)
    ]
    _write_pq(
        qdc_root / "cn_index_1m" / f"{prev_str}.parquet",
        pa.table({
            "ts": prev_ts,
            "symbol": ["000001.XSHG"] * 30,
            "open": [3540.0 + m * 0.5 for m in range(30)],
            "high": [3542.0 + m * 0.5 for m in range(30)],
            "low": [3539.0 + m * 0.5 for m in range(30)],
            "close": [3541.0 + m * 0.5 for m in range(30)],
            "volume": [1e7] * 30,
            "amount": [1e9] * 30,
            "source": ["test"] * 30,
        }),
    )

    # Seed 15m minute K-lines across target_day to verify Shanghai TZ formatting & RSI
    m15_ts = [
        int(datetime(target_day.year, target_day.month, target_day.day, 9, 45, tzinfo=SH_TZ).timestamp() * 1000)
        + i * 15 * 60 * 1000
        for i in range(10)
    ]
    _write_pq(
        qdc_root / "cn_index_15m" / f"{target_str}.parquet",
        pa.table({
            "ts": m15_ts,
            "symbol": ["000001.XSHG"] * 10,
            "open": [3560.0 + i for i in range(10)],
            "high": [3562.0 + i for i in range(10)],
            "low": [3559.0 + i for i in range(10)],
            "close": [3561.0 + i for i in range(10)],
            "volume": [5e7] * 10,
            "amount": [5e9] * 10,
            "source": ["test"] * 10,
        }),
    )

    # Seed cn_tick (lots * 100) + cn_etf_tick (shares * 1) for target_day
    _write_pq(
        qdc_root / "cn_tick" / f"{target_str}.parquet",
        pa.table({
            "code": ["600519", "000001", "300750"],
            "trade_date": [target_day, target_day, target_day],
            "seq": [1, 2, 3],
            "t": ["09:31", "09:32", "09:33"],
            "price": [1500.0, 12.0, 200.0],
            "volume": [10, 500, 10],  # lots: 1.5M mega buy, 600k large sell, 200k large buy
            "bs": [0, 1, 0],
        }),
    )
    _write_pq(
        qdc_root / "cn_etf_tick" / f"{target_str}.parquet",
        pa.table({
            "code": ["510300", "510300"],
            "trade_date": [target_day, target_day],
            "seq": [1, 2],
            "t": ["09:31", "09:34"],
            "price": [4.0, 4.0],
            "volume": [500000, 100000],  # shares: +2.0M mega buy, -400k large sell
            "bs": [0, 1],
        }),
    )

    # 1. Verify 15m minute K-lines use Shanghai HH:MM (never shifted to 23:xx) & compute RSI6
    b15 = get_instrument_bars(
        symbol="000001.XSHG",
        period="15m",
        end_date=target_str,
        limit=20,
        qdc_root=qdc_root,
    )
    assert len(b15["bars"]) == 10
    assert b15["bars"][0]["trade_day"] == f"{target_str} 09:45"
    assert b15["bars"][-1]["rsi6"] is not None
    assert b15["bars"][-1]["macd_dif"] is not None

    # 2. Verify 1m intraday cross-day warm-up + cn_tick & broad ETF tick flow
    intra = get_instrument_intraday(
        symbol="000001.XSHG",
        trade_date=target_str,
        freq="1m",
        include_flow=True,
        qdc_root=qdc_root,
    )
    assert len(intra["points"]) == 5
    # Warmed-up MACD/RSI/BOLL are non-null right at the first bar of target_day!
    assert intra["points"][0]["macd_dif"] is not None
    assert intra["points"][0]["rsi6"] is not None
    assert intra["points"][0]["boll_mid"] is not None
    flow = intra["intraday_flow"]
    assert flow is not None and flow["ready"] is True
    assert flow["scope"] == "market_all_a"
    assert len(flow["points"]) == 5
    # mega = +1.5M, large = -600k + 200k = -400k => main_net = +1.1M; broad_etf_net = +2.0M - 400k = +1.6M
    assert flow["summary"]["mega_net"] == pytest.approx(1_500_000.0)
    assert flow["summary"]["large_net"] == pytest.approx(-400_000.0)
    assert flow["summary"]["main_net"] == pytest.approx(1_100_000.0)
    assert flow["summary"]["broad_etf_net"] == pytest.approx(1_600_000.0)
