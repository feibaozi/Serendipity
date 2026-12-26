"""Core offline unit tests for Multi-Day Continuous Intraday & Multi-Symbol Overlay (Package M1)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import HTTPException

from app.api.workspace_cockpit import workspace_cockpit_intraday
from app.main import create_app
from app.market_cockpit.queries import (
    INTRADAY_1M_MAX_DAYS,
    INTRADAY_FLOW_MAX_DAYS,
    INTRADAY_HARD_MAX_DAYS,
    get_instrument_intraday,
)

SH_TZ = timezone(timedelta(hours=8))


def _write_pq(path: Path, table: pa.Table) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def _seed_multi_day_qdc(root: Path, *, num_days: int = 70) -> list[date]:
    """Seed synthetic QDCData covering stocks, indices, ETFs (1d, 1m, 5m) and ticks."""
    days = [date(2026, 9, 1) + timedelta(days=i) for i in range(num_days)]
    ts_daily = [
        int(datetime(d.year, d.month, d.day, 0, 0, tzinfo=SH_TZ).timestamp() * 1000)
        for d in days
    ]

    # 1. Daily datasets: stock 600519.XSHG + 000858.XSHE, index 000300.XSHG, ETF 510300.XSHG
    stock_closes_a = [100.0 + i * 1.0 for i in range(num_days)]
    stock_closes_b = [50.0 + i * 0.5 for i in range(num_days)]
    _write_pq(
        root / "cn_daily_full" / "2026.parquet",
        pa.table({
            "ts": ts_daily + ts_daily,
            "symbol": ["600519.XSHG"] * num_days + ["000858.XSHE"] * num_days,
            "open": stock_closes_a + stock_closes_b,
            "high": [c + 1.0 for c in stock_closes_a] + [c + 0.5 for c in stock_closes_b],
            "low": [c - 1.0 for c in stock_closes_a] + [c - 0.5 for c in stock_closes_b],
            "close": stock_closes_a + stock_closes_b,
            "volume": [1e6] * (num_days * 2),
            "amount": [1e8] * (num_days * 2),
        }),
    )

    idx_closes = [4000.0 + i * 10.0 for i in range(num_days)]
    _write_pq(
        root / "cn_index_1d" / "2026.parquet",
        pa.table({
            "ts": ts_daily,
            "symbol": ["000300.XSHG"] * num_days,
            "open": idx_closes,
            "high": [c + 15.0 for c in idx_closes],
            "low": [c - 15.0 for c in idx_closes],
            "close": idx_closes,
            "volume": [1e9] * num_days,
            "amount": [3e11] * num_days,
        }),
    )

    etf_closes = [4.0 + i * 0.02 for i in range(num_days)]
    _write_pq(
        root / "cn_etf_1d" / "2026.parquet",
        pa.table({
            "ts": ts_daily,
            "symbol": ["510300.XSHG"] * num_days,
            "open": etf_closes,
            "high": [c + 0.03 for c in etf_closes],
            "low": [c - 0.03 for c in etf_closes],
            "close": etf_closes,
            "volume": [5e7] * num_days,
            "amount": [2e8] * num_days,
        }),
    )

    # 2. Minute 1m & 5m datasets for all days (3 bars/day for compact exact arithmetic)
    s1m_ts: list[int] = []
    s1m_sym: list[str] = []
    s1m_o: list[float] = []
    s1m_h: list[float] = []
    s1m_l: list[float] = []
    s1m_c: list[float] = []
    s1m_v: list[float] = []
    s1m_a: list[float] = []

    i1m_ts: list[int] = []
    i1m_sym: list[str] = []
    i1m_c: list[float] = []

    e1m_ts: list[int] = []
    e1m_sym: list[str] = []
    e1m_c: list[float] = []

    s5m_ts: list[int] = []
    s5m_sym: list[str] = []
    s5m_c: list[float] = []

    for idx, d in enumerate(days):
        base_a = stock_closes_a[idx]
        base_b = stock_closes_b[idx]
        base_i = idx_closes[idx]
        base_e = etf_closes[idx]

        # 3 1m bars per day: 09:31, 09:32, 09:33
        for m_off, (dp_a, vol_a) in enumerate([(0.0, 100.0), (2.0, 300.0), (4.0, 200.0)]):
            t_ms = int(datetime(d.year, d.month, d.day, 9, 31 + m_off, tzinfo=SH_TZ).timestamp() * 1000)
            c_a = base_a + dp_a
            s1m_ts.append(t_ms)
            s1m_sym.append("600519.XSHG")
            s1m_o.append(c_a)
            s1m_h.append(c_a + 0.5)
            s1m_l.append(c_a - 0.5)
            s1m_c.append(c_a)
            s1m_v.append(vol_a)
            s1m_a.append(c_a * vol_a)

            # Secondary stock 000858.XSHE: intentionally omit bar m_off==1 on last day to verify ADR-02 no zero-fill
            if not (idx == num_days - 1 and m_off == 1):
                c_b = base_b + m_off * 1.0
                s1m_ts.append(t_ms)
                s1m_sym.append("000858.XSHE")
                s1m_o.append(c_b)
                s1m_h.append(c_b + 0.2)
                s1m_l.append(c_b - 0.2)
                s1m_c.append(c_b)
                s1m_v.append(100.0)
                s1m_a.append(c_b * 100.0)

            i1m_ts.append(t_ms)
            i1m_sym.append("000300.XSHG")
            i1m_c.append(base_i + m_off * 10.0)

            e1m_ts.append(t_ms)
            e1m_sym.append("510300.XSHG")
            e1m_c.append(base_e + m_off * 0.02)

        # 2 5m bars per day: 09:35, 09:40
        for m_off in (0, 5):
            t5_ms = int(datetime(d.year, d.month, d.day, 9, 35 + m_off, tzinfo=SH_TZ).timestamp() * 1000)
            s5m_ts.append(t5_ms)
            s5m_sym.append("600519.XSHG")
            s5m_c.append(base_a + (1.0 if m_off == 0 else 2.0))

    _write_pq(
        root / "stocks_1m" / "2026.parquet",
        pa.table({
            "ts": s1m_ts,
            "symbol": s1m_sym,
            "open": s1m_o,
            "high": s1m_h,
            "low": s1m_l,
            "close": s1m_c,
            "volume": s1m_v,
            "amount": s1m_a,
        }),
    )
    _write_pq(
        root / "cn_index_1m" / "2026.parquet",
        pa.table({
            "ts": i1m_ts,
            "symbol": i1m_sym,
            "open": i1m_c,
            "high": i1m_c,
            "low": i1m_c,
            "close": i1m_c,
            "volume": [1e6] * len(i1m_c),
            "amount": [1e9] * len(i1m_c),
        }),
    )
    _write_pq(
        root / "cn_etf_1m" / "2026.parquet",
        pa.table({
            "ts": e1m_ts,
            "symbol": e1m_sym,
            "open": e1m_c,
            "high": e1m_c,
            "low": e1m_c,
            "close": e1m_c,
            "volume": [1e5] * len(e1m_c),
            "amount": [c * 1e5 for c in e1m_c],
        }),
    )
    _write_pq(
        root / "stocks_5m" / "2026.parquet",
        pa.table({
            "ts": s5m_ts,
            "symbol": s5m_sym,
            "open": s5m_c,
            "high": s5m_c,
            "low": s5m_c,
            "close": s5m_c,
            "volume": [500.0] * len(s5m_c),
            "amount": [c * 500.0 for c in s5m_c],
        }),
    )

    # 3. Synthetic tick parquet for last 6 days (for 5d vs 6d tick flow guardrail test)
    for d in days[-6:]:
        d_str = d.isoformat()
        _write_pq(
            root / "cn_tick" / f"{d_str}.parquet",
            pa.table({
                "trade_date": [d_str, d_str],
                "code": ["600519", "600519"],
                "t": ["09:31:10", "09:32:20"],
                "price": [150.0, 152.0],
                "volume": [100.0, 50.0],  # 100 lots * 100 * 150 = 1,500,000 (mega)
                "bs": [0, 1],             # 0=buy (+1.5M), 1=sell (-0.76M) -> net +740,000/day
            }),
        )

    return days


@pytest.mark.core
def test_single_day_backward_compatible(tmp_path: Path) -> None:
    days = _seed_multi_day_qdc(tmp_path, num_days=10)
    target = days[-1].isoformat()
    res = get_instrument_intraday(
        symbol="600519",
        trade_date=target,
        freq="1m",
        qdc_root=tmp_path,
    )
    assert res["symbol"] == "600519.XSHG"
    assert res["trade_date"] == target
    assert res["days_count"] == 1
    assert res["trade_dates"] == [target]
    assert res["freq"] == "1m"
    assert res["effective_freq"] == "1m"
    assert res["auto_downsampled"] is False
    assert res["truncated"] is False
    assert res["max_days_cap"] == INTRADAY_HARD_MAX_DAYS
    assert res["prev_trade_date"] == days[-2].isoformat()
    assert res["next_trade_date"] is None
    assert res["pre_close"] == pytest.approx(108.0)
    assert res["base_pre_close"] == pytest.approx(108.0)
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0
    assert len(res["points"]) == 3
    # Single-day time & slot_label stay HH:MM and dual VWAP / pct_chg match
    for pt in res["points"]:
        assert pt["date"] == target
        assert len(pt["time"]) == 5
        assert pt["slot_label"] == pt["time"]
        assert pt["avg_price"] == pt["cum_avg_price"]
        assert pt["pct_chg"] == pt["intraday_pct_chg"]


@pytest.mark.core
def test_five_day_dual_vwap_and_dual_pct(tmp_path: Path) -> None:
    days = _seed_multi_day_qdc(tmp_path, num_days=10)
    end_day = days[-1].isoformat()
    res = get_instrument_intraday(
        symbol="600519",
        trade_date=end_day,
        days=5,
        freq="1m",
        qdc_root=tmp_path,
    )
    expected_dates = [d.isoformat() for d in days[-5:]]
    assert res["days_count"] == 5
    assert res["trade_dates"] == expected_dates
    assert res["start_date"] == expected_dates[0]
    assert res["end_date"] == expected_dates[-1]
    assert res["base_pre_close"] == pytest.approx(104.0)  # days[-6] close = 100 + 4
    assert res["day_pre_closes"][expected_dates[0]] == pytest.approx(104.0)
    assert res["day_pre_closes"][expected_dates[-1]] == pytest.approx(108.0)
    assert res["day_boundaries"] == [0, 3, 6, 9, 12]
    assert len(res["points"]) == 15

    # Day 2 first point (index 3): daily VWAP resets to day 2 open/close (106.0),
    # while continuous VWAP carries Day 1 weighted prices (105..109) forward!
    p_day2_first = res["points"][3]
    assert p_day2_first["date"] == expected_dates[1]
    assert p_day2_first["slot_label"] == f"{expected_dates[1][5:]} 09:31"
    assert p_day2_first["avg_price"] == pytest.approx(106.0, rel=1e-4)
    assert p_day2_first["cum_avg_price"] != p_day2_first["avg_price"]

    # Last point (index 14): close = 109 + 4 = 113.0
    # pct_chg vs base_pre_close (104.0) = (113 - 104) / 104 * 100 = +8.65%
    # intraday_pct_chg vs day_pre_closes[-1] (108.0) = (113 - 108) / 108 * 100 = +4.63%
    last_pt = res["points"][-1]
    assert last_pt["close"] == pytest.approx(113.0)
    assert last_pt["pct_chg"] == pytest.approx(round((113.0 - 104.0) / 104.0 * 100.0, 2))
    assert last_pt["intraday_pct_chg"] == pytest.approx(round((113.0 - 108.0) / 108.0 * 100.0, 2))
    assert last_pt["pct_chg"] != last_pt["intraday_pct_chg"]


@pytest.mark.core
def test_mixed_asset_batch_overlay_and_adr02_missing(tmp_path: Path) -> None:
    days = _seed_multi_day_qdc(tmp_path, num_days=10)
    res = get_instrument_intraday(
        symbol="600519",
        trade_date=days[-1].isoformat(),
        days=5,
        overlay_symbols="000300.XSHG,510300.XSHG,000858,600519.XSHG,000300.XSHG",
        qdc_root=tmp_path,
    )
    # Primary symbol excluded and duplicates removed -> exactly 3 overlays
    ovs = res["overlay_series"]
    assert [o["symbol"] for o in ovs] == ["000300.XSHG", "510300.XSHG", "000858.XSHE"]
    assert [o["asset_type"] for o in ovs] == ["index", "etf", "stock"]

    # Index 000300: base_pre_close = 4000 + 4*10 = 4040.0; last close = 4090 + 20 = 4110.0
    idx_ov = ovs[0]
    assert idx_ov["base_pre_close"] == pytest.approx(4040.0)
    assert len(idx_ov["points"]) == 15
    assert idx_ov["points"][-1]["pct_chg"] == pytest.approx(
        round((4110.0 - 4040.0) / 4040.0 * 100.0, 2)
    )

    # ETF 510300: base_pre_close = 4.0 + 4*0.02 = 4.08
    etf_ov = ovs[1]
    assert etf_ov["base_pre_close"] == pytest.approx(4.08)
    assert len(etf_ov["points"]) == 15

    # Stock 000858: 1 bar intentionally omitted on last day -> 14 points (ADR-02: omitted, never zero-filled)
    stk_ov = ovs[2]
    assert len(stk_ov["points"]) == 14
    last_day_times = [p["time"] for p in stk_ov["points"] if p["date"] == days[-1].isoformat()]
    assert last_day_times == ["09:31", "09:33"]


@pytest.mark.core
def test_auto_downsample_truncation_and_inverted_dates(tmp_path: Path) -> None:
    days = _seed_multi_day_qdc(tmp_path, num_days=70)

    # 25 trading days -> auto downsample 1m -> 5m
    res_25 = get_instrument_intraday(
        symbol="600519",
        start_date=days[-25].isoformat(),
        end_date=days[-1].isoformat(),
        freq="1m",
        qdc_root=tmp_path,
    )
    assert res_25["days_count"] == 25
    assert res_25["freq"] == "1m"
    assert res_25["effective_freq"] == "5m"
    assert res_25["auto_downsampled"] is True
    assert res_25["truncated"] is False
    assert len(res_25["points"]) == 25 * 2  # 2 5m bars/day

    # 20 trading days boundary -> stays 1m
    res_20 = get_instrument_intraday(
        symbol="600519",
        trade_date=days[-1].isoformat(),
        days=INTRADAY_1M_MAX_DAYS,
        freq="1m",
        qdc_root=tmp_path,
    )
    assert res_20["days_count"] == 20
    assert res_20["effective_freq"] == "1m"
    assert res_20["auto_downsampled"] is False

    # 65 trading days -> truncated to latest 60 + auto 5m
    res_65 = get_instrument_intraday(
        symbol="600519",
        start_date=days[-65].isoformat(),
        end_date=days[-1].isoformat(),
        freq="1m",
        qdc_root=tmp_path,
    )
    assert res_65["truncated"] is True
    assert res_65["days_count"] == INTRADAY_HARD_MAX_DAYS
    assert res_65["start_date"] == days[-INTRADAY_HARD_MAX_DAYS].isoformat()
    assert res_65["effective_freq"] == "5m"
    assert res_65["auto_downsampled"] is True

    # Inverted dates -> ValueError in service & HTTP 400 in route handler
    with pytest.raises(ValueError, match="start_date"):
        get_instrument_intraday(
            symbol="600519",
            start_date=days[-1].isoformat(),
            end_date=days[-5].isoformat(),
            qdc_root=tmp_path,
        )
    with pytest.raises(HTTPException) as exc_info:
        workspace_cockpit_intraday(
            symbol="600519",
            start_date="2026-12-20",
            end_date="2026-12-10",
            days=1,
            freq="1m",
            asset_type="auto",
            overlay_symbols=None,
            include_flow=False,
        )
    assert exc_info.value.status_code == 400


@pytest.mark.core
def test_tick_flow_5d_vs_6d_guardrail(tmp_path: Path) -> None:
    days = _seed_multi_day_qdc(tmp_path, num_days=10)
    end_day = days[-1].isoformat()

    # 5 trading days -> stitched continuous tick flow enabled
    res_5 = get_instrument_intraday(
        symbol="600519",
        trade_date=end_day,
        days=INTRADAY_FLOW_MAX_DAYS,
        include_flow=True,
        qdc_root=tmp_path,
    )
    fl5 = res_5["intraday_flow"]
    assert fl5 is not None
    assert fl5["ready"] is True
    assert fl5["disabled_reason"] is None
    assert fl5["max_flow_days"] == 5
    assert fl5["tick_count"] == 10  # 2 ticks/day * 5 days
    assert len(fl5["points"]) == 15
    assert fl5["points"][0]["date"] == days[-5].isoformat()
    assert fl5["points"][-1]["date"] == end_day
    # Each day net = +1,500,000 - 760,000 = +740,000 -> 5 days = +3,700,000
    assert fl5["summary"]["main_net"] == pytest.approx(3_700_000.0)
    assert fl5["points"][-1]["cum_main_net"] == pytest.approx(3_700_000.0)

    # 6 trading days -> tick aggregation skipped with explicit ADR-02 disabled_reason
    res_6 = get_instrument_intraday(
        symbol="600519",
        trade_date=end_day,
        days=6,
        include_flow=True,
        qdc_root=tmp_path,
    )
    fl6 = res_6["intraday_flow"]
    assert fl6 is not None
    assert fl6["ready"] is False
    assert fl6["disabled_reason"] == "flow_days_limit_exceeded"
    assert fl6["max_flow_days"] == 5
    assert fl6["tick_count"] == 0
    assert fl6["summary"] is None
    assert fl6["points"] == []


@pytest.mark.core
def test_route_count_conservation_382() -> None:
    app = create_app()
    v2_routes = [
        r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")
    ]
    assert len(v2_routes) == 384
