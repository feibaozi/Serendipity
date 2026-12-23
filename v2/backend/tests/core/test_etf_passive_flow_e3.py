"""Package E3 core unit tests: ETF PCF passive flow math, split-day exclusion, cash-sub filter, and 6th PIT factor."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import polars as pl
import pytest

from app.quant_studio.etf_passive_flow import (
    build_etf_passive_flow_year,
    get_market_etf_passive_leaders,
    get_stock_etf_passive_flow,
)

pytestmark = pytest.mark.core

SHANGHAI_TZ = timezone(timedelta(hours=8))


def _write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def _ts_ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, 0, 0, tzinfo=SHANGHAI_TZ).timestamp() * 1000)


def test_etf_passive_flow_split_exclusion_cash_sub_and_exact_math(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"
    lake = tmp_path / "quant_lake"

    d1 = date(2026, 12, 18)
    d2 = date(2026, 12, 21)

    # 3 ETFs:
    # - 510300 (broad): shares +900,000 (+1 CU, CU=900,000), qty=1300 shares of 000425, sub_flag='1' -> +1300 * 10.0 = +13,000 yuan
    # - 512480 (sector): shares +2,000,000 (+2 CU, CU=1,000,000), qty=500 shares of 000425, sub_flag='1' -> +1000 * 10.0 = +10,000 yuan
    # - 515000 (split day!): shares jump +50,000,000 on d2 due to 2:1 split -> MUST BE EXCLUDED!
    # - 512880 (must cash sub): sub_flag='2' -> MUST BE EXCLUDED and counted in must_cash_sub_etf_count!
    _write_parquet(
        qdc / "imai_etf/full/2026-12.parquet",
        pd.DataFrame(
            [
                {"date": d1, "code": "510300", "name": "沪深300ETF", "shares": 10_000_000.0},
                {"date": d2, "code": "510300", "name": "沪深300ETF", "shares": 10_900_000.0},
                {"date": d1, "code": "512480", "name": "半导体ETF", "shares": 5_000_000.0},
                {"date": d2, "code": "512480", "name": "半导体ETF", "shares": 7_000_000.0},
                {"date": d1, "code": "515000", "name": "科技ETF", "shares": 50_000_000.0},
                {"date": d2, "code": "515000", "name": "科技ETF", "shares": 100_000_000.0},
                {"date": d1, "code": "512880", "name": "证券ETF", "shares": 4_000_000.0},
                {"date": d2, "code": "512880", "name": "证券ETF", "shares": 6_000_000.0},
            ]
        ),
    )

    _write_parquet(
        qdc / "cn_etf_adj/split_events/full/all.parquet",
        pd.DataFrame(
            [
                {
                    "symbol": "515000.XSHG",
                    "code": "515000",
                    "kind": "拆分",
                    "nav_date": d2,
                    "ex_date": d2,
                    "shares_date": d2,
                    "ratio": 2.0,
                }
            ]
        ),
    )

    _write_parquet(
        qdc / "cn_etf_pcf/full/2026-12.parquet",
        pd.DataFrame(
            [
                {"trade_day": d2, "etf_code": "510300", "fund_name": "沪深300ETF", "instrument_id": "000425", "instrument_name": "徐工机械", "quantity": 1300.0, "substitution_flag": "1", "creation_redemption_unit": 900_000.0},
                {"trade_day": d2, "etf_code": "512480", "fund_name": "半导体ETF", "instrument_id": "000425", "instrument_name": "徐工机械", "quantity": 500.0, "substitution_flag": "1", "creation_redemption_unit": 1_000_000.0},
                {"trade_day": d2, "etf_code": "515000", "fund_name": "科技ETF", "instrument_id": "000425", "instrument_name": "徐工机械", "quantity": 800.0, "substitution_flag": "1", "creation_redemption_unit": 1_000_000.0},
                {"trade_day": d2, "etf_code": "512880", "fund_name": "证券ETF", "instrument_id": "000425", "instrument_name": "徐工机械", "quantity": 0.0, "substitution_flag": "2", "creation_redemption_unit": 1_000_000.0},
            ]
        ),
    )

    _write_parquet(
        qdc / "cn_daily_full/full/2026-12.parquet",
        pd.DataFrame(
            [
                {"ts": _ts_ms(d2), "symbol": "000425.XSHE", "open": 10.0, "high": 10.2, "low": 9.9, "close": 10.0, "volume": 100_000.0, "amount": 1_000_000.0},
            ]
        ),
    )

    # 1. Single-stock live DuckDB breakdown
    stock_res = get_stock_etf_passive_flow("000425.SZ", trade_date="2026-12-21", qdc_root=qdc)
    assert stock_res["status"] == "ready"
    assert stock_res["writes_performed"] is False
    assert stock_res["llm_calls"] == 0
    s = stock_res["summary"]
    assert s["broad_etf_flow_yuan"] == pytest.approx(13_000.0, abs=1e-2)
    assert s["sector_etf_flow_yuan"] == pytest.approx(10_000.0, abs=1e-2)
    assert s["total_passive_flow_yuan"] == pytest.approx(23_000.0, abs=1e-2)
    assert s["passive_turnover_ratio_pct"] == pytest.approx(2.3, abs=1e-2)
    assert s["contributing_etf_count"] == 2
    assert s["must_cash_sub_etf_count"] == 1
    assert s["split_excluded_etf_count"] == 1
    assert [e["etf_code"] for e in stock_res["top_etfs"]] == ["510300", "512480"]

    # 2. Yearly Parquet builder into isolated quant_lake
    build_res = build_etf_passive_flow_year(2026, qdc_root=qdc, quant_lake_root=lake)
    assert build_res["status"] == "succeeded"
    assert build_res["rows"] == 1
    pq_path = lake / "etf_passive_flow" / "2026.parquet"
    assert pq_path.is_file()
    df = pl.read_parquet(pq_path)
    row = df.row(0, named=True)
    assert row["passive_flow_yuan"] == pytest.approx(23_000.0, abs=1e-2)
    assert row["broad_etf_flow_yuan"] == pytest.approx(13_000.0, abs=1e-2)
    assert row["sector_etf_flow_yuan"] == pytest.approx(10_000.0, abs=1e-2)
    assert row["etf_passive_flow_5d_ratio"] == pytest.approx(0.023, abs=1e-6)
    assert row["passive_float_ratio"] is None  # ADR-02: missing circ_mcap stays NULL, never 0-filled

    # 3. Market-wide leaders reading from quant_lake
    leaders = get_market_etf_passive_leaders(trade_date="2026-12-21", qdc_root=qdc, quant_lake_root=lake)
    assert leaders["status"] == "ready"
    assert leaders["data_source"] == "quant_lake"
    assert leaders["inflow_top20"][0]["code6"] == "000425"
    assert leaders["inflow_top20"][0]["passive_flow_yuan"] == pytest.approx(23_000.0, abs=1e-2)

    # 4. Empty state uses consistent passive_turnover_ratio_pct key
    empty_res = get_stock_etf_passive_flow("999999.SZ", trade_date="2026-12-21", qdc_root=qdc)
    assert empty_res["status"] == "empty"
    assert "passive_turnover_ratio_pct" in empty_res["summary"]
    assert empty_res["summary"]["passive_turnover_ratio_pct"] is None


def test_etf_passive_flow_industry_map_uses_stock_industry_table(tmp_path: Path) -> None:
    import sqlite3
    from app.quant_studio.etf_passive_flow import _load_stock_name_and_industry_map

    db_path = tmp_path / "market.sqlite"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE instrument_identity (instrument_id TEXT, code6 TEXT, name TEXT)")
    conn.execute(
        "CREATE TABLE stock_industry (instrument_id TEXT, l1_name TEXT, snapshot_date TEXT)"
    )
    conn.execute("INSERT INTO instrument_identity VALUES ('688012.XSHG', '688012', '中微公司')")
    conn.execute("INSERT INTO stock_industry VALUES ('688012.XSHG', '机械设备', '2024-01-01')")
    conn.execute("INSERT INTO stock_industry VALUES ('688012.XSHG', '电子', '2026-12-01')")
    conn.commit()
    conn.close()

    name_map, ind_map = _load_stock_name_and_industry_map(market_db_path=db_path)
    assert name_map["688012"] == "中微公司"
    assert ind_map["688012"] == "电子"
