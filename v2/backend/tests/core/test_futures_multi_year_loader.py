"""Regression: futures hedge loader must read every year partition inside [start, end], not only 2026."""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.quant_studio.config import get_quant_config
from app.quant_studio.execution_multi_asset import _load_futures_series


@pytest.mark.core
def test_load_futures_series_spans_multiple_year_partitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    qdc = tmp_path / "qdc"
    bars = qdc / "cn_futures_1d" / "bars" / "full"
    bars.mkdir(parents=True)
    for year, day in [(2018, "2018-03-01"), (2019, "2019-03-01"), (2026, "2026-03-02")]:
        pl.DataFrame(
            {
                "symbol": [f"IC{str(year)[2:]}03.CFX"],
                "trade_date": [day],
                "open": [5000.0],
                "high": [5100.0],
                "low": [4900.0],
                "close": [5050.0],
                "volume": [1000.0],
                "open_interest": [2000.0],
                "turnover": [1.0e9],
                "settle": [5040.0],
                "pre_settle": [5000.0],
                "variety": ["IC"],
                "exchange": ["CFFEX"],
            }
        ).write_parquet(bars / f"{year}.parquet")
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(tmp_path / "quant_lake"))

    df = _load_futures_series("IC", get_quant_config(), "2018-01-01", "2019-12-31")
    assert sorted(df["trade_day"].to_list()) == ["2018-03-01", "2019-03-01"]

    df_all = _load_futures_series("IC", get_quant_config(), "2018-01-01", "2026-12-31")
    assert df_all.height == 3


@pytest.mark.core
def test_multi_asset_rotation_is_strictly_causal_no_same_day_close_lookahead() -> None:
    """Perturbing day t's close must NOT change the order executed at day t's open."""
    from datetime import date, timedelta
    from app.quant_studio.execution_multi_asset import (
        MultiAssetBacktestRequest,
        run_multi_asset_rotation_backtest,
    )

    days = [(date(2025, 1, 2) + timedelta(days=i)).isoformat() for i in range(20)]
    rows = []
    for i, d in enumerate(days):
        # Asset A trends up slowly; Asset B flat
        rows.append({"trade_day": d, "instrument_id": "510300.XSHG", "open": 4.0 + 0.01 * i, "close": 4.0 + 0.01 * i, "volume": 1e6})
        rows.append({"trade_day": d, "instrument_id": "510500.XSHG", "open": 5.0, "close": 5.0, "volume": 1e6})
    df_base = pl.DataFrame(rows)

    # On the first rebalance day (idx = lookback + 1 = 6), spike Asset B's close AFTER open
    rebal_day = days[6]
    df_pert = df_base.with_columns(
        pl.when((pl.col("trade_day") == rebal_day) & (pl.col("instrument_id") == "510500.XSHG"))
        .then(pl.lit(9.0))
        .otherwise(pl.col("close"))
        .alias("close")
    )

    req = MultiAssetBacktestRequest(
        asset_class="cn_etf",
        top_k=1,
        lookback_days=5,
        rebalance_interval=10,
        persist_as_pod=False,
    )
    res_base = run_multi_asset_rotation_backtest(req, panel_override=df_base)
    res_pert = run_multi_asset_rotation_backtest(req, panel_override=df_pert)

    # On rebal_day, if strictly causal, Asset A (not B!) is bought at open; B's close spike at end of rebal_day
    # must NOT affect rebal_day's portfolio NAV at all (since B is not held).
    nav_base_t = res_base["curve"][6]["nav"]
    nav_pert_t = res_pert["curve"][6]["nav"]
    assert nav_base_t == pytest.approx(nav_pert_t, abs=1e-9)
