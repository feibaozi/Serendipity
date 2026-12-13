"""Core unit tests for Package Q5A: Intraday 5m/Tick Streaming Microstructure Aggregator."""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.main import create_app
from app.quant_studio.intraday_aggregator import (
    INTRADAY_FACTOR_SPECS,
    aggregate_tick_dataframe,
    list_intraday_catalog,
    stream_aggregate_5m_parquet,
    stream_aggregate_tick_parquet,
)


@pytest.mark.core
def test_tick_hygiene_unsorted_bs8_bs2_and_lots_unit(tmp_path: Path) -> None:
    """Must sort by (code, trade_date, seq), drop bs=8, separate bs=2/09:25, and use lots x100."""
    # Intentionally unsorted seq with bs=8 zero-vol matching row & bs=2 opening auction
    raw = pl.DataFrame(
        {
            "code": ["600519.SH"] * 6,
            "trade_date": ["2026-01-05"] * 6,
            "seq": [5, 2, 1, 4, 3, 6],
            "t": ["09:31:00", "09:25:00", "09:20:00", "09:30:10", "09:30:05", "09:32:00"],
            "price": [100.0, 100.0, 100.0, 100.0, 100.0, 100.0],
            # lots: seq=1 is bs=8 (dropped), seq=2 is bs=2 open auction (10 lots),
            # seq=3 is bs=0 active buy 30 lots (=300,000 yuan >= 200k large),
            # seq=4 is bs=1 active sell 10 lots (=100,000 yuan < 200k),
            # seq=5 is bs=0 active buy 10 lots (=100,000 yuan),
            # seq=6 is bs=8 zero-vol (dropped)
            "volume": [10, 10, 50, 10, 30, 0],
            "bs": [0, 2, 8, 1, 0, 8],
        }
    )

    out_mem = aggregate_tick_dataframe(raw)
    assert out_mem.height == 1
    row = out_mem.to_dicts()[0]
    assert row["instrument_id"] == "600519.XSHG"
    # Continuous buy = (30+10)*100*100 = 400,000; sell = 10*100*100 = 100,000 -> imb = 300k/500k = 0.6
    assert abs(row["tick_active_buy_imbalance"] - 0.6) < 1e-6
    # Large net buy = +300,000 / 500,000 = 0.6
    assert abs(row["tick_large_net_buy_ratio"] - 0.6) < 1e-6
    # Avg trade size = 500,000 / 3 = 166,666.67
    assert abs(row["tick_avg_trade_size"] - (500_000.0 / 3.0)) < 1e-2
    # Open auction vol share = 10 / (10 + 30 + 10 + 10) = 10 / 60 = 1/6
    assert abs(row["tick_open_auction_vol_share"] - (10.0 / 60.0)) < 1e-6

    # Verify DuckDB streaming parquet path matches in-memory calculation exactly
    pq = tmp_path / "tick_sample.parquet"
    raw.write_parquet(pq)
    out_stream = stream_aggregate_tick_parquet(pq)
    srow = out_stream.to_dicts()[0]
    assert abs(srow["tick_active_buy_imbalance"] - row["tick_active_buy_imbalance"]) < 1e-6
    assert abs(srow["tick_large_net_buy_ratio"] - row["tick_large_net_buy_ratio"]) < 1e-6
    assert abs(srow["tick_open_auction_vol_share"] - row["tick_open_auction_vol_share"]) < 1e-6


@pytest.mark.core
def test_5m_streaming_aggregator_and_routes(tmp_path: Path) -> None:
    # Build 1 day of synthetic 5m bars (2026-01-05 Beijing time -> UTC-8)
    # 2026-01-05 09:35 CST = 2026-01-05 01:35 UTC = 1767576900000 ms
    base_ms = 1767576900000
    bars = []
    # 6 open bars (09:35..10:00) + 6 tail bars (14:35..15:00)
    offsets_min = [0, 5, 10, 15, 20, 25, 300, 305, 310, 315, 320, 325]
    closes = [10.0, 10.1, 10.2, 10.15, 10.3, 10.5, 10.6, 10.7, 10.65, 10.8, 10.9, 11.0]
    for m, c in zip(offsets_min, closes):
        bars.append(
            {
                "ts": base_ms + m * 60_000,
                "symbol": "000001.SZ",
                "open": c - 0.05,
                "high": c + 0.05,
                "low": c - 0.08,
                "close": c,
                "volume": 1000.0 + m * 10.0,
                "amount": (1000.0 + m * 10.0) * c,
                "source": "qdc",
            }
        )
    pq = tmp_path / "m5.parquet"
    pl.DataFrame(bars).write_parquet(pq)
    out = stream_aggregate_5m_parquet(pq)
    assert out.height == 1
    r = out.to_dicts()[0]
    assert r["instrument_id"] == "000001.XSHE"
    assert r["intraday_open30_ret"] > 0.0
    assert r["intraday_tail30_mom"] > 0.0
    assert r["intraday_pv_corr"] > 0.5

    assert len(INTRADAY_FACTOR_SPECS) == 10
    cat = list_intraday_catalog()
    assert cat["factor_count"] == 10

    app = create_app()
    paths = {getattr(rt, "path", "") for rt in app.routes}
    assert "/api/v2/quant/intraday/catalog" in paths
    assert "/api/v2/quant/intraday/aggregate" in paths
