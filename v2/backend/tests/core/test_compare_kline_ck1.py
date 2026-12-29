"""Core regression tests for CK1: Universal Compare OHLC, qfq default, minute resampling & multi-day intraday.

All tests run strictly against isolated temporary SQLite/Parquet fixtures under
``tmp_path`` with ``writes_performed=False`` and ``llm_calls=0``.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import polars as pl
import pytest

from app.api.stocks import StockCompareRequest
from app.main import create_app
from app.platform_data.market_store import initialize_market_store
from app.stock_research.stock_compare import compare_stocks
from app.stock_research.universal_compare import (
    VALID_ADJUSTS,
    VALID_FREQS,
    VALID_PRESET_WINDOWS,
    compare_assets,
    get_compare_catalog,
)

SHANGHAI_TZ = timezone(timedelta(hours=8))


def _make_trading_days(start: date, count: int) -> list[str]:
    days: list[str] = []
    cur = start
    while len(days) < count:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)
    return days


def _build_ck1_fixture(tmp_path: Path) -> dict[str, object]:
    """Build isolated market_db + QDC Parquet fixture with split factor, suspension, 1m (6d) & 5m (2d)."""
    market_db = tmp_path / "qdc_market.sqlite"
    qdc_root = tmp_path / "QDCData"
    qdc_root.mkdir(parents=True, exist_ok=True)

    days = _make_trading_days(date(2026, 8, 3), 25)
    split_day = days[12]
    suspend_day = days[18]

    initialize_market_store(market_db)
    con = sqlite3.connect(str(market_db))
    con.execute(
        "INSERT INTO dataset_publication (id, domain, batch_key, fingerprint, manifest_json, inserted, revised, unchanged) "
        "VALUES (1, 'test', 'ck1', 'fp_ck1', '{}', 1, 0, 0)"
    )
    con.execute(
        "INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, is_a_share) "
        "VALUES ('600519.XSHG', 1, '600519', 'XSHG', '贵州茅台', 1)"
    )
    con.execute(
        "INSERT INTO instrument_identity (instrument_id, publication_id, code6, market, name, is_a_share) "
        "VALUES ('000858.XSHE', 1, '000858', 'XSHE', '五粮液', 1)"
    )

    # Adjustment factors for 600519: 1.0 before split_day, 2.0 on/after split_day
    con.execute(
        "INSERT INTO stock_adj_factor (instrument_id, effective_day, publication_id, hfq_factor) "
        "VALUES ('600519.XSHG', ?, 1, 1.0)",
        (days[0],),
    )
    con.execute(
        "INSERT INTO stock_adj_factor (instrument_id, effective_day, publication_id, hfq_factor) "
        "VALUES ('600519.XSHG', ?, 1, 2.0)",
        (split_day,),
    )

    for i, d in enumerate(days):
        # 600519: raw price halves on split_day to simulate 10-for-10 split
        raw_c = 200.0 + i * 2.0 if i < 12 else (200.0 + i * 2.0) / 2.0
        con.execute(
            "INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan) "
            "VALUES ('600519.XSHG', ?, 1, ?, ?, ?, ?, ?, ?)",
            (d, raw_c * 0.99, raw_c * 1.02, raw_c * 0.98, raw_c, 100000.0 + i * 100.0, raw_c * 100000.0),
        )
        # 000858: suspended on suspend_day (ADR-02 missing bar check)
        if d != suspend_day:
            c2 = 120.0 + i * 1.0
            con.execute(
                "INSERT INTO stock_daily (instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan) "
                "VALUES ('000858.XSHE', ?, 1, ?, ?, ?, ?, ?, ?)",
                (d, c2 * 0.99, c2 * 1.015, c2 * 0.985, c2, 80000.0, c2 * 80000.0),
            )
        # Index 000300.XSHG
        ix_c = 3800.0 + i * 10.0
        con.execute(
            "INSERT INTO index_daily (index_code, trade_day, publication_id, open, high, low, close, volume, amount) "
            "VALUES ('000300.XSHG', ?, 1, ?, ?, ?, ?, ?, ?)",
            (d, ix_c - 5.0, ix_c + 15.0, ix_c - 12.0, ix_c, 1e8, 3e11),
        )
    con.commit()
    con.close()

    # ETF daily Parquet (cn_etf_1d)
    etf_rows = []
    for i, d in enumerate(days):
        px = 3.80 + i * 0.02
        ts_ms = int(datetime.fromisoformat(f"{d}T15:00:00+08:00").timestamp() * 1000)
        etf_rows.append(
            {
                "symbol": "510300.XSHG",
                "ts": ts_ms,
                "open": px - 0.01,
                "high": px + 0.03,
                "low": px - 0.02,
                "close": px,
                "volume": 5e7,
                "amount": px * 5e7,
            }
        )
    etf_dir = qdc_root / "cn_etf_1d"
    etf_dir.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(etf_rows).write_parquet(etf_dir / "2026.parquet")

    # 5m Parquets across the last 2 trading days (full 48 bars/day: 09:35..11:30 & 13:05..15:00)
    bar_5m_times: list[str] = []
    t_cur = datetime(2026, 1, 1, 9, 35)
    while t_cur <= datetime(2026, 1, 1, 11, 30):
        bar_5m_times.append(t_cur.strftime("%H:%M"))
        t_cur += timedelta(minutes=5)
    t_cur = datetime(2026, 1, 1, 13, 5)
    while t_cur <= datetime(2026, 1, 1, 15, 0):
        bar_5m_times.append(t_cur.strftime("%H:%M"))
        t_cur += timedelta(minutes=5)
    assert len(bar_5m_times) == 48

    for d_idx, d in enumerate(days[-2:]):
        for ds_name, sym, base_px in (
            ("stocks_5m", "600519.XSHG", 110.0 + d_idx * 2.0),
            ("cn_index_5m", "000300.XSHG", 4000.0 + d_idx * 15.0),
            ("cn_etf_5m", "510300.XSHG", 4.20 + d_idx * 0.05),
        ):
            rows_5m = []
            for k, hhmm in enumerate(bar_5m_times):
                ts_ms = int(datetime.fromisoformat(f"{d}T{hhmm}:00+08:00").timestamp() * 1000)
                o = base_px + k * 0.1
                c = o + 0.08
                h = c + 0.05
                l = o - 0.04
                rows_5m.append(
                    {
                        "symbol": sym,
                        "ts": ts_ms,
                        "open": o,
                        "high": h,
                        "low": l,
                        "close": c,
                        "volume": 1000.0,
                        "amount": c * 1000.0,
                    }
                )
            ds_dir = qdc_root / ds_name
            ds_dir.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(rows_5m).write_parquet(ds_dir / f"{d}.parquet")

    # 1m Parquets across the last 6 trading days (3 bars/day) to test intraday_days=5
    for d_idx, d in enumerate(days[-6:]):
        for ds_name, sym, base_px in (
            ("stocks_1m", "600519.XSHG", 108.0 + d_idx),
            ("cn_index_1m", "000300.XSHG", 3980.0 + d_idx * 5.0),
            ("cn_etf_1m", "510300.XSHG", 4.15 + d_idx * 0.02),
        ):
            rows_1m = []
            for k, hhmm in enumerate(("09:31", "09:32", "09:33")):
                ts_ms = int(datetime.fromisoformat(f"{d}T{hhmm}:00+08:00").timestamp() * 1000)
                c = base_px + k * 0.1
                rows_1m.append(
                    {
                        "symbol": sym,
                        "ts": ts_ms,
                        "open": base_px,
                        "high": c + 0.05,
                        "low": base_px - 0.05,
                        "close": c,
                        "volume": 500.0,
                        "amount": c * 500.0,
                    }
                )
            ds_dir = qdc_root / ds_name
            ds_dir.mkdir(parents=True, exist_ok=True)
            pl.DataFrame(rows_1m).write_parquet(ds_dir / f"{d}.parquet")

    return {
        "market_db": market_db,
        "qdc_root": qdc_root,
        "days": days,
        "split_day": split_day,
        "suspend_day": suspend_day,
    }


@pytest.mark.core
def test_ck1_ohlc_alignment_and_adr02_null_on_suspended_bar(tmp_path: Path) -> None:
    fx = _build_ck1_fixture(tmp_path)
    days: list[str] = fx["days"]  # type: ignore[assignment]
    suspend_day: str = fx["suspend_day"]  # type: ignore[assignment]

    res = compare_assets(
        ["600519.XSHG", "000858.XSHE", "000300.XSHG", "510300.XSHG"],
        start_date=days[0],
        end_date=days[-1],
        freq="1d",
        metrics=["period_return_pct"],
        include_radar=False,
        qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
        market_db_path=fx["market_db"],  # type: ignore[arg-type]
    )
    assert res["adjust"] == "qfq"
    assert res["contract"]["writes_performed"] is False
    assert res["contract"]["llm_calls"] == 0

    n = len(res["dates"])
    assert n == len(days)
    suspend_idx = res["dates"].index(suspend_day)

    by_sym = {a["symbol"]: a for a in res["assets"]}
    for sym, asset in by_sym.items():
        for k in ("open_series", "high_series", "low_series", "close_series", "volume_series", "amount_series"):
            assert len(asset[k]) == n, f"{sym}.{k} length mismatch"
        for i in range(n):
            o, h, l, c = (
                asset["open_series"][i],
                asset["high_series"][i],
                asset["low_series"][i],
                asset["close_series"][i],
            )
            if o is not None:
                assert h is not None and l is not None and c is not None
                assert h >= max(o, c) - 1e-4
                assert l <= min(o, c) + 1e-4

    # ADR-02: suspended stock MUST have strict None for OHLCV on suspend_day (never 0)
    wly = by_sym["000858.XSHE"]
    for k in ("open_series", "high_series", "low_series", "volume_series", "amount_series"):
        assert wly[k][suspend_idx] is None


@pytest.mark.core
def test_ck1_qfq_vs_hfq_vs_raw_adjustment_math(tmp_path: Path) -> None:
    fx = _build_ck1_fixture(tmp_path)
    days: list[str] = fx["days"]  # type: ignore[assignment]

    common = dict(
        symbols=["600519.XSHG", "000300.XSHG", "510300.XSHG"],
        start_date=days[0],
        end_date=days[-1],
        freq="1d",
        metrics=["period_return_pct"],
        include_radar=False,
        qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
        market_db_path=fx["market_db"],  # type: ignore[arg-type]
    )
    res_qfq = compare_assets(**common, adjust="qfq")
    res_hfq = compare_assets(**common, adjust="hfq")
    res_raw = compare_assets(**common, adjust="raw")

    q_st = next(a for a in res_qfq["assets"] if a["symbol"] == "600519.XSHG")
    h_st = next(a for a in res_hfq["assets"] if a["symbol"] == "600519.XSHG")
    r_st = next(a for a in res_raw["assets"] if a["symbol"] == "600519.XSHG")

    # Day 0 (pre-split, hfq=1.0, latest_hfq=2.0): qfq = raw * 0.5, hfq = raw * 1.0
    assert abs(q_st["close_series"][0] - r_st["close_series"][0] * 0.5) < 1e-3
    assert abs(q_st["open_series"][0] - r_st["open_series"][0] * 0.5) < 1e-3
    assert abs(h_st["close_series"][0] - r_st["close_series"][0]) < 1e-3

    # Last day (post-split, hfq=2.0, latest_hfq=2.0): qfq == raw, hfq == raw * 2.0
    assert abs(q_st["close_series"][-1] - r_st["close_series"][-1]) < 1e-3
    assert abs(h_st["close_series"][-1] - r_st["close_series"][-1] * 2.0) < 1e-3

    # qfq & hfq MUST produce identical cumulative returns across the split!
    assert abs(q_st["pct_return_series"][-1] - h_st["pct_return_series"][-1]) <= 0.05

    # Index & ETF stay raw across qfq/hfq/raw
    for non_stock in ("000300.XSHG", "510300.XSHG"):
        q_ns = next(a for a in res_qfq["assets"] if a["symbol"] == non_stock)
        h_ns = next(a for a in res_hfq["assets"] if a["symbol"] == non_stock)
        r_ns = next(a for a in res_raw["assets"] if a["symbol"] == non_stock)
        assert q_ns["close_series"] == r_ns["close_series"]
        assert h_ns["close_series"] == r_ns["close_series"]


@pytest.mark.core
def test_ck1_minute_resampling_15m_30m_60m_from_batch_5m(tmp_path: Path) -> None:
    fx = _build_ck1_fixture(tmp_path)
    days: list[str] = fx["days"]  # type: ignore[assignment]

    common = dict(
        symbols=["600519.XSHG", "000300.XSHG", "510300.XSHG"],
        start_date=days[-2],
        end_date=days[-1],
        metrics=["period_return_pct"],
        include_radar=False,
        qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
        market_db_path=fx["market_db"],  # type: ignore[arg-type]
    )
    r5 = compare_assets(**common, freq="5m")
    r15 = compare_assets(**common, freq="15m")
    r30 = compare_assets(**common, freq="30m")
    r60 = compare_assets(**common, freq="60m")

    assert len(r5["dates"]) == 96
    assert len(r15["dates"]) == 32
    assert len(r30["dates"]) == 16
    assert len(r60["dates"]) == 8

    # Check exact A-share 60m session end labels
    expected_60m = [
        f"{days[-2]} 10:30",
        f"{days[-2]} 11:30",
        f"{days[-2]} 14:00",
        f"{days[-2]} 15:00",
        f"{days[-1]} 10:30",
        f"{days[-1]} 11:30",
        f"{days[-1]} 14:00",
        f"{days[-1]} 15:00",
    ]
    assert r60["dates"] == expected_60m

    # Verify OHLCV aggregation math on first 60m bucket (12 x 5m bars)
    s5 = next(a for a in r5["assets"] if a["symbol"] == "600519.XSHG")
    s60 = next(a for a in r60["assets"] if a["symbol"] == "600519.XSHG")
    assert abs(s60["open_series"][0] - s5["open_series"][0]) < 1e-3
    assert abs(s60["close_series"][0] - s5["close_series"][11]) < 1e-3
    assert abs(s60["high_series"][0] - max(s5["high_series"][:12])) < 1e-3
    assert abs(s60["low_series"][0] - min(s5["low_series"][:12])) < 1e-3
    assert abs(s60["volume_series"][0] - sum(s5["volume_series"][:12])) < 1e-2


@pytest.mark.core
def test_ck1_multiday_intraday_5d_and_preset_windows(tmp_path: Path) -> None:
    fx = _build_ck1_fixture(tmp_path)
    days: list[str] = fx["days"]  # type: ignore[assignment]

    # 5-day continuous 1m intraday (fixture has 6 days x 3 bars -> must return last 5 days = 15 bars)
    res_5d = compare_stocks(
        ["600519.XSHG", "000300.XSHG", "510300.XSHG"],
        freq="1m",
        intraday_date=days[-1],
        intraday_days=5,
        metrics=["period_return_pct"],
        include_radar=False,
        qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
        market_db_path=fx["market_db"],  # type: ignore[arg-type]
    )
    assert res_5d["intraday_days"] == 5
    assert len(res_5d["dates"]) == 15
    returned_days = sorted({d[:10] for d in res_5d["dates"]})
    assert returned_days == days[-5:]
    assert res_5d["start_date"] == days[-5]
    assert res_5d["end_date"] == days[-1]

    # Preset windows: 6m / 1y / 3y / 5y / all / ytd all accepted
    for pw in VALID_PRESET_WINDOWS:
        r_pw = compare_assets(
            ["600519.XSHG", "000300.XSHG"],
            preset_window=pw,
            metrics=["period_return_pct"],
            include_radar=False,
            qdc_root=fx["qdc_root"],  # type: ignore[arg-type]
            market_db_path=fx["market_db"],  # type: ignore[arg-type]
        )
        assert r_pw["preset_window"] == pw
        assert len(r_pw["dates"]) > 0

    # Invalid intraday_days rejected
    with pytest.raises(ValueError, match="intraday_days"):
        compare_assets(["600519.XSHG"], freq="1m", intraday_days=21, market_db_path=fx["market_db"])  # type: ignore[arg-type]


@pytest.mark.core
def test_ck1_catalog_request_defaults_and_route_conservation(monkeypatch: pytest.MonkeyPatch) -> None:
    cat = get_compare_catalog()
    assert tuple(cat["supported_freqs"]) == VALID_FREQS
    assert tuple(cat["supported_adjusts"]) == VALID_ADJUSTS
    assert tuple(cat["supported_preset_windows"]) == VALID_PRESET_WINDOWS
    assert cat["contract"] == {"writes_performed": False, "llm_calls": 0}

    req = StockCompareRequest(symbols=["600519.XSHG"])
    assert req.adjust == "qfq"
    assert req.intraday_days == 1

    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "0")
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    sealed = [getattr(r, "path", "") for r in v2_routes if "/research-lab/" in getattr(r, "path", "") or "/research-team/" in getattr(r, "path", "")]
    assert len(v2_routes) == 396
    assert len(sealed) == 0
