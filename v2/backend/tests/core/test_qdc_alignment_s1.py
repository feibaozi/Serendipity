from __future__ import annotations

from datetime import date, datetime, timezone
import math
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.market_store import DOMAINS, connect_ro, pause_product
from app.platform_data.query_facade import (
    get_board_observations,
    get_financial_current,
    get_index_daily,
    get_market_cross_section,
    get_overseas_daily,
    get_stock_daily,
    get_tradable_universe,
    get_trading_calendar,
    get_watermarks,
    resolve_instrument,
)
from app.platform_data.sync_engine import run_qdc_platform_sync, sync_qdc_market
from app.scheduler.runs import ALLOWED_TASKS


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _ts_ms(iso_day: str) -> int:
    dt = datetime.fromisoformat(f"{iso_day}T00:00:00").replace(tzinfo=SHANGHAI)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _write_parquet(root: Path, rel: str, data: dict[str, list]) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)
    return path


def _build_synthetic_qdc(root: Path) -> None:
    # 1. listing_identity (2 A-shares + 1 B-share + 1 future IPO)
    _write_parquet(
        root,
        "cn_governance/listing_identity/full/all.parquet",
        {
            "symbol": ["600519.XSHG", "000001.XSHE", "900901.XSHG", "688999.XSHG"],
            "code6": ["600519", "000001", "900901", "688999"],
            "name": ["贵州茅台", "平安银行", "云赛B股", "未来新股"],
            "market": ["SH", "SZ", "SH", "SH"],
            "listing_date": [date(2001, 8, 27), date(1991, 4, 3), date(1993, 7, 28), date(2026, 12, 20)],
            "listing_type": ["online_ipo", "outside_source_date_range", "b_share", "online_ipo"],
            "ipo_record_status": ["direct_ipo_available", "outside_source_date_range", "different_share_class", "direct_ipo_available"],
            "predecessor_symbols": [None, None, None, None],
        },
    )
    # 2. trade_calendar
    _write_parquet(
        root,
        "trade_calendar/full/all.parquet",
        {
            "exchange": ["SSE", "SSE", "SSE"],
            "cal_date": [date(2026, 6, 25), date(2026, 6, 26), date(2026, 12, 8)],
            "is_open": [1, 1, 1],
            "pretrade_date": [date(2026, 6, 24), date(2026, 6, 25), date(2026, 12, 7)],
            "nexttrade_date": [date(2026, 6, 26), date(2026, 6, 29), date(2026, 12, 9)],
            "confirmed": [True, True, True],
        },
    )
    # 3. cn_adj_factor, cn_suspend, cn_st
    _write_parquet(
        root,
        "cn_adj_factor/full/all.parquet",
        {
            "symbol": ["600519.XSHG", "600519.XSHG", "600519.XSHG", "000001.XSHE"],
            "d": [date(1900, 1, 1), date(2025, 12, 19), date(2026, 6, 26), date(1900, 1, 1)],
            "hfq_factor": [1.0, 8.0, 10.0, 1.0],
        },
    )
    _write_parquet(
        root,
        "cn_suspend/full/all.parquet",
        {
            "ts_code": ["000001.SZ"],
            "suspend_date": [date(2026, 12, 8)],
            "resume_date": [date(2026, 12, 10)],
            "source": ["tushare"],
        },
    )
    _write_parquet(
        root,
        "cn_st/full/all.parquet",
        {
            "ts_code": ["000001.SZ"],
            "st_start": [date(2026, 6, 25)],
            "st_end": [date(2026, 7, 1)],
            "source": ["baostock"],
        },
    )
    # 4. cn_daily_full (cross ex-dividend date 2026-06-26 + 2026-12-08)
    _write_parquet(
        root,
        "cn_daily_full/full/2026-06.parquet",
        {
            "ts": [_ts_ms("2026-06-25"), _ts_ms("2026-06-26")],
            "symbol": ["600519.XSHG", "600519.XSHG"],
            "open": [1000.0, 800.0],
            "high": [1020.0, 810.0],
            "low": [990.0, 795.0],
            "close": [1000.0, 800.0],
            "volume": [1000000.0, 1250000.0],
            "amount": [1005000000.0, 1002500000.0],
            "source": ["test", "test"],
        },
    )
    _write_parquet(
        root,
        "cn_daily_full/full/2026-12.parquet",
        {
            "ts": [_ts_ms("2026-12-08"), _ts_ms("2026-12-08")],
            "symbol": ["600519.XSHG", "000001.XSHE"],
            "open": [1300.0, 12.0],
            "high": [1320.0, 12.5],
            "low": [1290.0, 11.8],
            "close": [1310.0, 12.2],
            "volume": [3000000.0, 100000000.0],
            "amount": [3930000000.0, 1220000000.0],
            "source": ["test", "test"],
        },
    )
    # 5. cn_index_1d
    _write_parquet(
        root,
        "cn_index_1d/full/2026-12.parquet",
        {
            "ts": [_ts_ms("2026-12-08")],
            "symbol": ["000300.XSHG"],
            "open": [3900.0],
            "high": [3950.0],
            "low": [3890.0],
            "close": [3940.5],
            "volume": [200000000.0],
            "amount": [350000000000.0],
            "source": ["sse"],
        },
    )
    # 6. cn_limit_flag/status + cn_limitupdown_1d
    _write_parquet(
        root,
        "cn_limit_flag/status/full/2026-12.parquet",
        {
            "date": [date(2026, 12, 8), date(2026, 12, 8)],
            "symbol": ["600519.XSHG", "000001.XSHE"],
            "trading_state": ["traded", "traded"],
            "close_limit_up": [False, True],
            "close_limit_down": [False, False],
            "touched_up": [False, True],
            "touched_down": [False, False],
            "pct_chg": [1.5, 10.0],
        },
    )
    _write_parquet(
        root,
        "cn_limitupdown_1d/full/2026-12.parquet",
        {
            "symbol": ["000001.XSHE"],
            "trade_date": [date(2026, 12, 8)],
            "limit_up_time": ["10:15:00"],
            "board_start_time": ["10:15:00"],
            "limit_up_streak": ["2"],
            "tag": ["涨停"],
            "sector": ["银行"],
            "pct_chg": [10.0],
        },
    )
    # 7. cn_board (dc_index, dc_daily, dc_member) + cn_industry_tdx
    _write_parquet(
        root,
        "cn_board/dc_index/full/all.parquet",
        {
            "ts_code": ["BK0145.DC"],
            "trade_date": [date(2026, 12, 8)],
            "name": ["上海板块"],
            "idx_type": ["地域板块"],
            "pct_change": [3.57],
        },
    )
    _write_parquet(
        root,
        "cn_board/dc_daily/full/2026-12.parquet",
        {
            "ts_code": ["BK0145.DC"],
            "trade_date": [date(2026, 12, 8)],
            "open": [19012.36],
            "high": [19676.13],
            "low": [18907.38],
            "close": [19664.48],
            "pct_change": [3.57],
            "vol": [83999147.0],
            "amount": [143618632238.0],
        },
    )
    _write_parquet(
        root,
        "cn_board/dc_member/full/2026-12.parquet",
        {
            "trade_date": [date(2026, 12, 8), date(2026, 12, 8)],
            "ts_code": ["BK0145.DC", "BK0145.DC"],
            "con_code": ["600519.SH", "000001.SZ"],
        },
    )
    _write_parquet(
        root,
        "cn_industry_tdx/full/all.parquet",
        {
            "symbol": ["600519.XSHG"],
            "l1_name": ["日常消费"],
            "l2_name": ["食品饮料"],
            "l3_name": ["白酒"],
            "sw_code": ["801125"],
            "snapshot_date": [date(2026, 12, 3)],
        },
    )
    # 8. cn_valuation_1d + cn_mainflow_1d (includes B-share 900901.XSHG to verify rejection, and NaN to verify NULL)
    _write_parquet(
        root,
        "cn_valuation_1d/full/2026-12.parquet",
        {
            "symbol": ["600519.XSHG", "900901.XSHG"],
            "trade_date": ["2026-12-08", "2026-12-08"],
            "close": [1310.0, 0.5],
            "pe_ttm": [20.5, 10.0],
            "pb": [float("nan"), 1.2],
            "ps_ttm": [9.8, 1.0],
            "market_cap": [1.64e12, 1.0e9],
            "circulating_market_cap": [1.64e12, 1.0e9],
            "total_shares": [1.25e9, 2.0e9],
            "circulating_shares": [1.25e9, 2.0e9],
        },
    )
    _write_parquet(
        root,
        "cn_mainflow_1d/full/2026-12.parquet",
        {
            "symbol": ["600519.XSHG", "900901.XSHG"],
            "trade_date": ["2026-12-08", "2026-12-08"],
            "today_main_net_inflow": [1234.5, 50.0],
            "today_main_net_inflow_ratio": [3.2, 1.0],
            "today_mega_order_net_inflow": [1000.0, 20.0],
            "today_mega_order_net_inflow_ratio": [2.6, 0.4],
            "today_large_order_net_inflow": [234.5, 30.0],
            "today_large_order_net_inflow_ratio": [0.6, 0.6],
        },
    )
    # 9. cn_financial_indicator (includes .NQ row to verify rejection)
    _write_parquet(
        root,
        "cn_financial_indicator/full/2026-09.parquet",
        {
            "SECUCODE": ["600519.SH", "875004.NQ"],
            "REPORT_DATE": ["2026-09-30 00:00:00", "2026-09-30 00:00:00"],
            "REPORT_TYPE": ["三季报", "三季报"],
            "NOTICE_DATE": ["2026-10-30 00:00:00", "2026-10-30 00:00:00"],
            "UPDATE_DATE": ["2026-10-30 00:00:00", "2026-10-30 00:00:00"],
            "CURRENCY": ["CNY", "CNY"],
            "XSMLL": [91.5, 20.0],
            "XSJLL": [52.1, 5.0],
            "ZCFZL": [14.2, 40.0],
            "TOTALOPERATEREVETZ": [12.3, -2.0],
            "PARENTNETPROFITTZ": [13.4, -3.0],
            "ROEJQ": [float("nan"), 4.0],
        },
    )
    # 10. overseas & macro
    _write_parquet(
        root,
        "global_index_1d/full/all.parquet",
        {
            "ticker": ["SPX"],
            "name": ["S&P 500"],
            "date": [date(2026, 12, 8)],
            "close": [6100.25],
        },
    )
    _write_parquet(
        root,
        "us_futures_1d/full/all.parquet",
        {
            "ticker": ["GC"],
            "name": ["黄金"],
            "category": ["贵金属"],
            "date": [date(2026, 12, 8)],
            "close": [2700.5],
        },
    )
    _write_parquet(
        root,
        "cmo_commodity/indices/full/all.parquet",
        {"month": [date(2026, 11, 1)], "index_name": ["Precious Metals"], "value": [290.1]},
    )
    _write_parquet(
        root,
        "cmo_commodity/prices/full/all.parquet",
        {"month": [date(2026, 11, 1)], "commodity": ["Gold"], "unit": ["($/troy oz)"], "price": [2650.0]},
    )
    _write_parquet(
        root,
        "cn_macro_monthly/econ_indicator/full/all.parquet",
        {
            "indicator": ["cpi"],
            "sub_field": ["同比"],
            "ref_date": [date(2026, 11, 30)],
            "period_kind": ["month"],
            "value_abs": [None],
            "value_yoy": [0.8],
        },
    )
    _write_parquet(
        root,
        "cn_macro_monthly/industry_indicator/full/2026-12.parquet",
        {
            "indicator": ["macro_china_commodity_price_index"],
            "sub_field": ["最新值"],
            "ref_date": [date(2026, 12, 4)],
            "value": [1017.0],
            "src": ["eastmoney"],
        },
    )


def test_full_9_domains_sync_idempotency_revision_and_query_facade(tmp_path):
    qdc = tmp_path / "qdc_src"
    store = tmp_path / "out" / "qdc_market.sqlite"
    _build_synthetic_qdc(qdc)

    # First full sync
    res1 = sync_qdc_market(source_root=qdc, store_path=store, start_date="2026-01-01", end_date="2026-12-31")
    assert res1["status"] == "succeeded"
    assert res1["failed_domains"] == []
    assert set(res1["domain_status"].keys()) == set(DOMAINS)
    assert res1["total_inserted"] > 0
    assert res1["total_revised"] == 0

    # Second idempotent sync -> inserted=0, revised=0 across all 9 domains
    res2 = sync_qdc_market(source_root=qdc, store_path=store, start_date="2026-01-01", end_date="2026-12-31")
    assert res2["status"] == "succeeded"
    assert res2["total_inserted"] == 0
    assert res2["total_revised"] == 0
    assert all(res2["domain_status"][d]["reused"] is True for d in DOMAINS)

    # Verify query facade read-only enforcement & outputs
    wm = get_watermarks(store_path=store)
    assert all(wm["domains"][d]["status"] == "ready" for d in DOMAINS)

    inst = resolve_instrument("600519.SH", store_path=store)
    assert inst["instrument_id"] == "600519.XSHG"
    assert resolve_instrument("600519", store_path=store)["instrument_id"] == "600519.XSHG"

    cal = get_trading_calendar(exchange="SSE", start_date="2026-06-01", end_date="2026-12-31", open_only=True, store_path=store)
    assert [c["trade_day"] for c in cal] == ["2026-06-25", "2026-06-26", "2026-12-08"]

    # Tradable universe on 2026-12-08: excludes B-share 900901, future IPO 688999, suspended 000001
    uni = get_tradable_universe("2026-12-08", exclude_suspended=True, a_share_only=True, store_path=store)
    assert [i["instrument_id"] for i in uni["instruments"]] == ["600519.XSHG"]
    assert uni["suspended_filtered"] == 1

    # Tradable universe on 2026-06-25 with exclude_st=True excludes 000001
    uni_st = get_tradable_universe("2026-06-25", exclude_suspended=True, exclude_st=True, a_share_only=True, store_path=store)
    assert [i["instrument_id"] for i in uni_st["instruments"]] == ["600519.XSHG"]
    assert uni_st["st_filtered"] == 1

    # Raw vs HFQ vs QFQ adjustment consistency across ex-dividend day 2026-06-26
    raw_bars = get_stock_daily("600519.XSHG", "2026-06-25", "2026-06-26", adj_mode="raw", store_path=store)
    hfq_bars = get_stock_daily("600519.XSHG", "2026-06-25", "2026-06-26", adj_mode="hfq", store_path=store)
    qfq_bars = get_stock_daily("600519.XSHG", "2026-06-25", "2026-06-26", adj_mode="qfq", store_path=store)
    assert raw_bars[0]["close"] == 1000.0 and raw_bars[1]["close"] == 800.0
    assert raw_bars[0]["amount_yuan"] == 1005000000.0
    # 1000 * 8.0 == 800 * 10.0 == 8000.0 -> zero dividend distortion in HFQ!
    assert hfq_bars[0]["close"] == pytest.approx(8000.0)
    assert hfq_bars[1]["close"] == pytest.approx(8000.0)
    assert qfq_bars[0]["close"] == pytest.approx(800.0)
    assert qfq_bars[1]["close"] == pytest.approx(800.0)

    # Cross section: B-share rejected, NaN preserved as None (not 0), mainflow converted 万元->元
    cs = get_market_cross_section("2026-12-08", store_path=store)
    cs_map = {r["instrument_id"]: r for r in cs}
    assert "900901.XSHG" not in cs_map
    mt = cs_map["600519.XSHG"]
    assert mt["amount_yuan"] == pytest.approx(3930000000.0)
    assert mt["pb"] is None  # NaN -> NULL, never 0
    assert mt["main_net_amount"] == pytest.approx(1234.5 * 10000.0)
    assert mt["main_net_ratio"] == pytest.approx(3.2)
    pa_bank = cs_map["000001.XSHE"]
    assert pa_bank["close_limit_up"] == 1
    assert pa_bank["limit_up_streak"] == "2"

    # Index, Board, Financial (.NQ excluded & NaN->None), Overseas
    idx = get_index_daily("000300.XSHG", "2026-12-01", "2026-12-31", store_path=store)
    assert len(idx) == 1 and idx[0]["close"] == pytest.approx(3940.5)

    boards = get_board_observations("2026-12-08", board_code="BK0145.DC", include_members=True, store_path=store)
    assert len(boards) == 1
    assert boards[0]["price_pct"] == pytest.approx(3.57)
    assert boards[0]["expected_member_count"] is None
    assert boards[0]["members"] == ["000001.XSHE", "600519.XSHG"]

    fin = get_financial_current("600519.XSHG", store_path=store)
    assert len(fin) == 1
    assert fin[0]["report_period"] == "2026-09-30"
    assert fin[0]["weighted_roe_pct"] is None  # NaN -> NULL, never 0
    assert fin[0]["sales_gross_margin_pct"] == pytest.approx(91.5)
    assert get_financial_current("875004.NQ", store_path=store) == []

    ov = get_overseas_daily(category="global_index", symbol="SPX", store_path=store)
    assert len(ov) == 1 and ov[0]["close"] == pytest.approx(6100.25)

    # Revision preservation: revise 600519 close on 2026-12-08, old publication remains readable
    old_pub_id = res1["domain_status"]["stock_daily"]["publication_id"]
    _write_parquet(
        qdc,
        "cn_daily_full/full/2026-12.parquet",
        {
            "ts": [_ts_ms("2026-12-08"), _ts_ms("2026-12-08")],
            "symbol": ["600519.XSHG", "000001.XSHE"],
            "open": [1300.0, 12.0],
            "high": [1325.0, 12.5],
            "low": [1290.0, 11.8],
            "close": [1315.0, 12.2],
            "volume": [3000000.0, 100000000.0],
            "amount": [3945000000.0, 1220000000.0],
            "source": ["test", "test"],
        },
    )
    res3 = sync_qdc_market(
        source_root=qdc, store_path=store, domains=["stock_daily"], start_date="2026-01-01", end_date="2026-12-31"
    )
    assert res3["status"] == "succeeded"
    assert res3["domain_status"]["stock_daily"]["inserted"] == 0
    assert res3["domain_status"]["stock_daily"]["revised"] == 1
    # Latest reflects revised close 1315.0
    latest = get_stock_daily("600519.XSHG", "2026-12-08", "2026-12-08", store_path=store)
    assert latest[0]["close"] == pytest.approx(1315.0)
    # Historical publication still returns original 1310.0
    frozen = get_stock_daily("600519.XSHG", "2026-12-08", "2026-12-08", store_path=store, publication_id=old_pub_id)
    assert frozen[0]["close"] == pytest.approx(1310.0)

    # Verify connect_ro blocks writes
    ro = connect_ro(store)
    try:
        with pytest.raises(sqlite3.OperationalError):
            ro.execute("DELETE FROM stock_daily")
    finally:
        ro.close()

    # Verify pause_product
    pause_product(store, "qdc.stock_daily", "manual_check")
    wm2 = get_watermarks(store_path=store)
    assert wm2["domains"]["stock_daily"]["products"][0]["pause_reason"] == "manual_check"
    assert wm2["domains"]["stock_daily"]["products"][0]["enabled"] == 0


def test_corrupt_half_file_and_inflight_mutation_rejected_without_blocking_others(tmp_path):
    qdc = tmp_path / "qdc_src"
    store = tmp_path / "out" / "qdc_market.sqlite"
    _build_synthetic_qdc(qdc)

    # Path guardrail: target inside QDC source root must be hard rejected
    with pytest.raises(ValueError, match="outside"):
        sync_qdc_market(source_root=qdc, store_path=qdc / "bad.sqlite")

    # Truncate index_daily parquet to simulate half-written file
    bad_idx = qdc / "cn_index_1d/full/2026-12.parquet"
    bad_idx.write_bytes(b"PAR1_truncated_half_file")

    res = sync_qdc_market(source_root=qdc, store_path=store, start_date="2026-01-01", end_date="2026-12-31")
    assert res["status"] == "partial"
    assert res["failed_domains"] == ["index_daily"]
    assert res["domain_status"]["index_daily"]["status"] == "failed"
    assert res["domain_status"]["stock_daily"]["status"] == "published"
    assert res["domain_status"]["overseas_macro"]["status"] == "published"
    assert get_index_daily("000300.XSHG", "2026-12-01", "2026-12-31", store_path=store) == []

    # Simulate in-flight file mutation detected by post-read SHA-256 verification
    def mutate_on_read(rel: str, path: Path) -> None:
        if rel == "cn_daily_full/full/2026-12.parquet":
            raw = path.read_bytes()
            path.write_bytes(raw + b" ")

    store2 = tmp_path / "out2" / "qdc_market.sqlite"
    res_mut = sync_qdc_market(
        source_root=qdc,
        store_path=store2,
        domains=["identity_calendar", "stock_daily", "overseas_macro"],
        start_date="2026-01-01",
        end_date="2026-12-31",
        after_read_hook=mutate_on_read,
    )
    assert res_mut["status"] == "partial"
    assert res_mut["failed_domains"] == ["stock_daily"]
    assert "changed during read" in res_mut["domain_status"]["stock_daily"]["error"]
    assert res_mut["domain_status"]["overseas_macro"]["status"] == "published"


def test_scheduler_task_registration_and_execution(tmp_path):
    assert "qdc_platform_sync" in ALLOWED_TASKS
    qdc = tmp_path / "qdc_src"
    store = tmp_path / "out" / "qdc_market.sqlite"
    _build_synthetic_qdc(qdc)
    result = run_qdc_platform_sync(
        {
            "qdc_market": {
                "source_root": str(qdc),
                "store_path": str(store),
                "domains": ["identity_calendar", "stock_daily"],
            },
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
        }
    )
    assert result["status"] == "succeeded"
    assert result["domain_status"]["stock_daily"]["inserted"] == 2
