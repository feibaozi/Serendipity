"""Package E4 core unit tests: Heat crowding 4-quadrant, logic keywords, and CB 1m T+0 lead-lag."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest

from app.stock_research.heat_and_cb import (
    SHANGHAI_TZ,
    get_market_heat_crowding,
    get_stock_heat_and_cb,
)

pytestmark = pytest.mark.core


def _write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def test_heat_crowding_quadrant_and_coverage_start(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"

    _write_parquet(
        qdc / "cn_theme_heat/em_hot_rank/full/all.parquet",
        pd.DataFrame(
            [
                {"snap_date": "2026-06-29", "current_rank": 1, "symbol": "SZ000725", "name": "京东方A", "last_price": 7.95, "change": 0.16, "pct_chg": 2.05},
                {"snap_date": "2026-12-22", "current_rank": 1, "symbol": "SH600745", "name": "闻泰科技", "last_price": 42.0, "change": 2.1, "pct_chg": 5.26},
                {"snap_date": "2026-12-22", "current_rank": 2, "symbol": "SZ000725", "name": "京东方A", "last_price": 8.1, "change": 0.1, "pct_chg": 1.25},
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_theme_heat/em_hot_up/full/all.parquet",
        pd.DataFrame(
            [
                {"snap_date": "2026-12-22", "rank_change": 1200, "current_rank": 1, "symbol": "SH600745", "name": "闻泰科技", "last_price": 42.0, "change": 2.1, "pct_chg": 5.26},
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_theme_heat/em_keyword/full/all.parquet",
        pd.DataFrame(
            [
                {"snap_time": "2026-12-22 19:00:00", "symbol": "SH600745", "concept_name": "半导体", "concept_code": "BK1036", "heat": 1500, "snap_date": "2026-12-22"},
                {"snap_time": "2026-12-22 19:00:00", "symbol": "SH600745", "concept_name": "AI手机", "concept_code": "BK1120", "heat": 900, "snap_date": "2026-12-22"},
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_theme_heat/em_concept_board/full/all.parquet",
        pd.DataFrame(
            [
                {"snap_date": "2026-12-21", "rank": 1, "sector_name": "半导体概念", "sector_code": "BK1036", "last_price": 1200.0, "change": 40.0, "pct_chg": 3.45, "market_cap": 1000000, "turnover_rate": 4.2, "up_count": 30, "down_count": 5, "leading_stock": "闻泰科技", "leading_stock_chg": 10.0},
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_mainflow_1d/full/2026-12.parquet",
        pd.DataFrame(
            [
                {"trade_date": "2026-12-22", "symbol": "600745.XSHG", "name": "闻泰科技", "pct_chg": 5.26, "last_price": 42.0, "today_main_net_inflow": 8500.0, "today_main_net_inflow_ratio": 6.8},
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_chips/cyq_perf/full/2026-12.parquet",
        pd.DataFrame(
            [
                # Simulate real-world 1-day lag: cyq_perf latest is 2026-12-21 while theme heat is 2026-12-22
                {"ts_code": "600745.SH", "trade_date": date(2026, 12, 21), "winner_rate": 82.5},
            ]
        ),
    )

    res = get_market_heat_crowding(trade_date="2026-12-22", limit=50, qdc_root=qdc)
    assert res["status"] == "ready"
    assert res["trade_date"] == "2026-12-22"
    assert res["chips_trade_date"] == "2026-12-21"
    assert res["coverage_start_date"] == "2026-06-29"
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert len(res["points"]) == 2
    p0 = res["points"][0]
    assert p0["code6"] == "600745"
    assert p0["rank_change"] == 1200
    assert p0["main_net_inflow_ratio"] == pytest.approx(6.8, abs=1e-2)
    assert p0["winner_rate"] == pytest.approx(82.5, abs=1e-2)
    assert p0["top_keywords"] == ["半导体", "AI手机"]
    # Second stock missing mainflow/chips stays NULL (ADR-02)
    assert res["points"][1]["winner_rate"] is None
    assert len(res["concept_top15"]) == 1


def test_stock_heat_and_cb_lead_lag_and_graceful_no_cb(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"

    # Graceful empty state for stock without linked CB (e.g. 600519)
    empty_res = get_stock_heat_and_cb("600519.SH", trade_date="2026-12-22", qdc_root=qdc)
    assert empty_res["cb_linkage"]["has_cb"] is False
    assert empty_res["cb_linkage"]["reason"] == "no_active_cb_linked"
    assert empty_res["writes_performed"] is False
    assert empty_res["llm_calls"] == 0

    # Synthetic CB leading stock by exactly 1 minute (k=1m correlation should be ~+1.0!)
    base_dt = datetime(2026, 12, 22, 9, 30, tzinfo=SHANGHAI_TZ)
    deltas = [0.002 * ((i % 5) - 2) + 0.001 for i in range(40)]
    cb_rows = []
    st_rows = []
    cb_px = 100.0
    st_px = 40.0
    for i in range(40):
        ts_ms = int((base_dt + timedelta(minutes=i)).timestamp() * 1000)
        cb_open = cb_px
        cb_px = cb_px * (1.0 + deltas[i])
        st_open = st_px
        # Stock reacts to CB's previous minute delta (1-minute lag!)
        st_delta = deltas[i - 1] if i > 0 else 0.0
        st_px = st_px * (1.0 + st_delta)
        cb_rows.append({"ts": ts_ms, "symbol": "110081.XSHG", "open": cb_open, "close": cb_px, "amount": 500_000.0})
        st_rows.append({"ts": ts_ms, "symbol": "600745.XSHG", "open": st_open, "close": st_px, "amount": 1_000_000.0})

    _write_parquet(qdc / "cn_cb_1m/full/2026-12-22.parquet", pd.DataFrame(cb_rows))
    _write_parquet(qdc / "stocks_1m/full/2026-12-22.parquet", pd.DataFrame(st_rows))
    _write_parquet(
        qdc / "cn_cb_tick/full/2026-12-22.parquet",
        pd.DataFrame(
            [
                # 100 手 = 1,000 张 @ 100 元 = 100,000 元 active buy
                {"code": "110081", "trade_date": date(2026, 12, 22), "seq": 1, "t": "09:31", "price": 100.0, "volume": 100, "bs": 0},
                # 40 手 = 400 张 @ 100 元 = 40,000 元 active sell
                {"code": "110081", "trade_date": date(2026, 12, 22), "seq": 2, "t": "09:32", "price": 100.0, "volume": 40, "bs": 1},
            ]
        ),
    )

    res = get_stock_heat_and_cb("600745.SH", trade_date="2026-12-22", qdc_root=qdc)
    cb = res["cb_linkage"]
    assert cb["has_cb"] is True
    assert cb["cb_symbol"] == "110081.XSHG"
    assert cb["series"][0]["time"] == "09:30"
    k1 = next(x for x in cb["lead_lag"] if x["lag_minutes"] == 1)
    assert k1["correlation"] is not None
    assert k1["correlation"] > 0.95
    assert cb["tick_summary"]["active_buy_amt"] == pytest.approx(100_000.0, abs=1e-2)
    assert cb["tick_summary"]["active_sell_amt"] == pytest.approx(40_000.0, abs=1e-2)
    assert cb["tick_summary"]["net_active_amt"] == pytest.approx(60_000.0, abs=1e-2)
