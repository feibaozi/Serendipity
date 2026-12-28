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
