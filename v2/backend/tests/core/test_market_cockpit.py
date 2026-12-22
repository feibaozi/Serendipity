"""Core offline unit tests for Market Cockpit Terminal (Scheme A + S1)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.market_cockpit.queries import (
    get_cockpit_status,
    get_instrument_bars,
    get_instrument_catalog,
    get_instrument_intraday,
    get_macro_panel_series,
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
