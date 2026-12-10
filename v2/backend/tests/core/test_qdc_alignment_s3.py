from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api.market_discovery import (
    market_discovery_anomaly,
    market_discovery_readiness,
    list_market_discovery_anomaly_snapshots,
)
from app.data_history.market_breadth import (
    derive_market_breadth_from_qdc,
    derive_market_breadth_from_stock_daily,
)
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    EASTMONEY_QDC_SOURCE_ID,
    default_business_sector_source,
    resolve_business_sector_source,
)
from app.platform_data.board_reader import QdcMarketBoardReader
from app.platform_data.board_runtime import configured_published_board_reader
from app.platform_data.sync_engine import sync_qdc_market
from app.research.daily_brief import build_daily_research_brief
from app.scoring.market_environment import compute_market_environment_from_qdc


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _ts_ms(iso_day: str) -> int:
    dt = datetime.fromisoformat(f"{iso_day}T00:00:00").replace(tzinfo=SHANGHAI)
    return int(dt.astimezone(timezone.utc).timestamp() * 1000)


def _write_parquet(root: Path, rel: str, data: dict[str, list]) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(data), path)


def _build_multi_day_qdc(qdc_root: Path, store_path: Path) -> list[str]:
    """Build a 22-trading-day synthetic QDC store for full S3 verification."""
    days = []
    cur = date(2026, 11, 9)
    while len(days) < 22:
        if cur.weekday() < 5:
            days.append(cur)
        cur += timedelta(days=1)
    day_strs = [d.isoformat() for d in days]

    _write_parquet(
        qdc_root,
        "cn_governance/listing_identity/full/all.parquet",
        {
            "symbol": ["600519.XSHG", "000001.XSHE", "300750.XSHE"],
            "code6": ["600519", "000001", "300750"],
            "name": ["贵州茅台", "平安银行", "宁德时代"],
            "market": ["SH", "SZ", "SZ"],
            "listing_date": [date(2001, 8, 27), date(1991, 4, 3), date(2018, 6, 11)],
            "listing_type": ["online_ipo", "outside_source_date_range", "online_ipo"],
            "ipo_record_status": ["direct_ipo_available", "outside_source_date_range", "direct_ipo_available"],
            "predecessor_symbols": [None, None, None],
        },
    )
    _write_parquet(
        qdc_root,
        "trade_calendar/full/all.parquet",
        {
            "exchange": ["SSE"] * len(days),
            "cal_date": days,
            "is_open": [1] * len(days),
            "pretrade_date": [days[max(0, i - 1)] for i in range(len(days))],
            "nexttrade_date": [days[min(len(days) - 1, i + 1)] for i in range(len(days))],
            "confirmed": [True] * len(days),
        },
    )
    _write_parquet(
        qdc_root,
        "cn_adj_factor/full/all.parquet",
        {
            "symbol": ["600519.XSHG", "000001.XSHE", "300750.XSHE"],
            "d": [date(1900, 1, 1)] * 3,
            "hfq_factor": [1.0, 1.0, 1.0],
        },
    )
    _write_parquet(
        qdc_root,
        "cn_suspend/full/all.parquet",
        {"ts_code": [], "suspend_date": [], "resume_date": [], "source": []},
    )
    _write_parquet(
        qdc_root,
        "cn_st/full/all.parquet",
        {"ts_code": [], "st_start": [], "st_end": [], "source": []},
    )

    # Group by YYYY-MM
    by_month: dict[str, list[date]] = {}
    for d in days:
        by_month.setdefault(d.strftime("%Y-%m"), []).append(d)

    for ym, mdays in by_month.items():
        d_ts, d_sym, d_o, d_h, d_l, d_c, d_v, d_a, d_s = [], [], [], [], [], [], [], [], []
        idx_ts, idx_sym, idx_o, idx_h, idx_l, idx_c, idx_v, idx_a, idx_s = [], [], [], [], [], [], [], [], []
        ls_d, ls_sym, ls_st, ls_clu, ls_cld, ls_tu, ls_td, ls_pct = [], [], [], [], [], [], [], []
        bd_code, bd_dt, bd_o, bd_h, bd_l, bd_c, bd_pct, bd_v, bd_a = [], [], [], [], [], [], [], [], []
        bm_dt, bm_code, bm_con = [], [], []
        mf_dt, mf_sym, mf_m, mf_mr, mf_mg, mf_mgr, mf_lg, mf_lgr = [], [], [], [], [], [], [], []
        val_dt, val_sym, val_c, val_pe, val_pb, val_ps, val_mc, val_cmc, val_ts, val_cs = [], [], [], [], [], [], [], [], [], []

        for d in mdays:
            idx_pos = days.index(d)
            d_iso = d.isoformat()
            # 600519: up + limit up; 000001: touched_up broken board (+3%); 300750: down (-2%)
            specs = [
                ("600519.XSHG", 1500.0 + idx_pos, 10.0, True, False, True, False, 5e9 + idx_pos * 1e8, 5000.0),
                ("000001.XSHE", 12.0 + idx_pos * 0.1, 3.0, False, False, True, False, 2e9, 1200.0),
                ("300750.XSHE", 350.0 - idx_pos, -2.0, False, False, False, False, 3e9, -800.0),
            ]
            for sym, price, pct, clu, cld, tu, td, amt, mf_wan in specs:
                d_ts.append(_ts_ms(d_iso))
                d_sym.append(sym)
                d_o.append(price)
                d_h.append(price * 1.02)
                d_l.append(price * 0.99)
                d_c.append(price)
                d_v.append(1_000_000.0)
                d_a.append(amt)
                d_s.append("test")
                ls_d.append(d)
                ls_sym.append(sym)
                ls_st.append("traded")
                ls_clu.append(clu)
                ls_cld.append(cld)
                ls_tu.append(tu)
                ls_td.append(td)
                ls_pct.append(pct)
                mf_dt.append(d_iso)
                mf_sym.append(sym)
                mf_m.append(mf_wan)
                mf_mr.append(2.5)
                mf_mg.append(mf_wan * 0.6)
                mf_mgr.append(1.5)
                mf_lg.append(mf_wan * 0.4)
                mf_lgr.append(1.0)
                val_dt.append(d_iso)
                val_sym.append(sym)
                val_c.append(price)
                val_pe.append(20.0)
                val_pb.append(4.0)
                val_ps.append(6.0)
                val_mc.append(1e11)
                val_cmc.append(1e11)
                val_ts.append(1e9)
                val_cs.append(1e9)

            idx_ts.append(_ts_ms(d_iso))
            idx_sym.append("000300.XSHG")
            base_idx = 3900.0 + idx_pos * 10.0
            idx_o.append(base_idx)
            idx_h.append(base_idx + 15.0)
            idx_l.append(base_idx - 10.0)
            idx_c.append(base_idx + 5.0)
            idx_v.append(1e10)
            idx_a.append(3e11)
            idx_s.append("sse")

            bd_code.append("BK0145.DC")
            bd_dt.append(d)
            bd_o.append(19000.0)
            bd_h.append(19500.0)
            bd_l.append(18900.0)
            bd_c.append(19400.0 + idx_pos * 20.0)
            bd_pct.append(2.1 + idx_pos * 0.05)
            bd_v.append(8e7)
            bd_a.append(1.4e11 + idx_pos * 2e9)
            for con in ("600519.SH", "000001.SZ", "300750.SZ"):
                bm_dt.append(d)
                bm_code.append("BK0145.DC")
                bm_con.append(con)

        _write_parquet(qdc_root, f"cn_daily_full/full/{ym}.parquet", {"ts": d_ts, "symbol": d_sym, "open": d_o, "high": d_h, "low": d_l, "close": d_c, "volume": d_v, "amount": d_a, "source": d_s})
        _write_parquet(qdc_root, f"cn_index_1d/full/{ym}.parquet", {"ts": idx_ts, "symbol": idx_sym, "open": idx_o, "high": idx_h, "low": idx_l, "close": idx_c, "volume": idx_v, "amount": idx_a, "source": idx_s})
        _write_parquet(qdc_root, f"cn_limit_flag/status/full/{ym}.parquet", {"date": ls_d, "symbol": ls_sym, "trading_state": ls_st, "close_limit_up": ls_clu, "close_limit_down": ls_cld, "touched_up": ls_tu, "touched_down": ls_td, "pct_chg": ls_pct})
        _write_parquet(qdc_root, f"cn_board/dc_daily/full/{ym}.parquet", {"ts_code": bd_code, "trade_date": bd_dt, "open": bd_o, "high": bd_h, "low": bd_l, "close": bd_c, "pct_change": bd_pct, "vol": bd_v, "amount": bd_a})
        _write_parquet(qdc_root, f"cn_board/dc_member/full/{ym}.parquet", {"trade_date": bm_dt, "ts_code": bm_code, "con_code": bm_con})
        _write_parquet(qdc_root, f"cn_valuation_1d/full/{ym}.parquet", {"symbol": val_sym, "trade_date": val_dt, "close": val_c, "pe_ttm": val_pe, "pb": val_pb, "ps_ttm": val_ps, "market_cap": val_mc, "circulating_market_cap": val_cmc, "total_shares": val_ts, "circulating_shares": val_cs})
        _write_parquet(qdc_root, f"cn_mainflow_1d/full/{ym}.parquet", {"symbol": mf_sym, "trade_date": mf_dt, "today_main_net_inflow": mf_m, "today_main_net_inflow_ratio": mf_mr, "today_mega_order_net_inflow": mf_mg, "today_mega_order_net_inflow_ratio": mf_mgr, "today_large_order_net_inflow": mf_lg, "today_large_order_net_inflow_ratio": mf_lgr})

    _write_parquet(
        qdc_root,
        "cn_board/dc_index/full/all.parquet",
        {
            "ts_code": ["BK0145.DC"] * len(days),
            "trade_date": days,
            "name": ["上海板块"] * len(days),
            "idx_type": ["地域板块"] * len(days),
            "pct_change": [2.1 + i * 0.05 for i in range(len(days))],
        },
    )
    _write_parquet(
        qdc_root,
        "cn_industry_tdx/full/all.parquet",
        {
            "symbol": ["600519.XSHG"],
            "l1_name": ["日常消费"],
            "l2_name": ["食品饮料"],
            "l3_name": ["白酒"],
            "sw_code": ["801125"],
            "snapshot_date": [days[-1]],
        },
    )
    res = sync_qdc_market(
        source_root=qdc_root,
        store_path=store_path,
        domains=[
            "identity_calendar",
            "reference_events",
            "stock_daily",
            "index_daily",
            "limit_status",
            "board_industry",
            "valuation_mainflow",
        ],
        start_date=day_strs[0],
        end_date=day_strs[-1],
    )
    assert res["status"] == "succeeded", res
    return day_strs


def test_qdc_market_breadth_and_environment_real_limits_and_yuan(tmp_path, monkeypatch):
    qdc_root = tmp_path / "qdc"
    store = tmp_path / "qdc_market.sqlite"
    days = _build_multi_day_qdc(qdc_root, store)
    latest_day = days[-1]
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(store))

    # Breadth direct & via stock_daily router (never falls back to empty stock_daily_v2)
    b = derive_market_breadth_from_qdc(latest_day)
    assert b is not None
    assert b["trade_date"] == latest_day
    assert b["up_count"] == 2
    assert b["down_count"] == 1
    assert b["limit_up_count"] == 1
    assert b["limit_down_count"] == 0
    assert b["broken_board_count"] == 1  # 000001 touched_up=1, close_limit_up=0
    assert b["amount_unit"] == "CNY"
    assert b["amount"] == pytest.approx(5e9 + 21 * 1e8 + 2e9 + 3e9)
    assert b["quality_status"] == "passed"
    assert derive_market_breadth_from_stock_daily(latest_day)["broken_board_count"] == 1

    # Environment direct with 20+ day history + 000300.XSHG trend
    env = compute_market_environment_from_qdc(latest_day)
    assert env is not None
    assert env["trade_date"] == latest_day
    assert env["quality_status"] == "passed"
    assert env["confidence"] == 100.0
    assert env["benchmark_index"] == "000300.XSHG"
    assert env["features"]["risk_appetite"]["broken_board_count"] == 1
    assert env["features"]["liquidity"]["history_count"] == 20


def test_eastmoney_unlocked_discovery_and_daily_brief_out_of_window(tmp_path, monkeypatch):
    qdc_root = tmp_path / "qdc"
    store = tmp_path / "qdc_market.sqlite"
    days = _build_multi_day_qdc(qdc_root, store)
    latest_day = days[-1]

    # Without SERENDIPITY_MARKET_DB -> choice/sector default
    monkeypatch.delenv("SERENDIPITY_MARKET_DB", raising=False)
    assert default_business_sector_source() == CHOICE_SECTOR_SOURCE_ID
    assert resolve_business_sector_source(None) == CHOICE_SECTOR_SOURCE_ID
    assert resolve_business_sector_source("eastmoney") == EASTMONEY_QDC_SOURCE_ID
    with pytest.raises(ValueError):
        resolve_business_sector_source("tushare/ths_index")

    # With SERENDIPITY_MARKET_DB -> eastmoney becomes default first-class source
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(store))
    assert default_business_sector_source() == EASTMONEY_QDC_SOURCE_ID
    assert resolve_business_sector_source(None) == EASTMONEY_QDC_SOURCE_ID
    assert resolve_business_sector_source("choice/sector") == CHOICE_SECTOR_SOURCE_ID

    reader = configured_published_board_reader()
    assert isinstance(reader, QdcMarketBoardReader)

    # Readiness & member details via API function
    rdy = market_discovery_readiness(
        trade_date=latest_day,
        sector_type="all",
        sector_code="BK0145.DC",
        sector_source_id=None,
        published_reader=reader,
    )
    assert rdy.ok is True and rdy.data is not None
    assert rdy.data["sector_scope"]["sector_source_id"] == "eastmoney"
    obs = rdy.data["sectors"][0]["observation"]
    assert obs["board_code"] == "BK0145.DC"
    assert obs["expected_member_count"] is None
    assert obs["member_ranking_ready"] is False
    assert obs["matched_member_count"] == 3
    assert obs["mainflow_observed_count"] == 3
    assert obs["mainflow_net_amount_sum"] == pytest.approx((5000.0 + 1200.0 - 800.0) * 10000.0)
    all_obs = reader.observations(latest_day)
    assert len(all_obs) == 1
    assert len(all_obs[0]["recent_5d_closes"]) == 5

    # Anomaly API unlocked for eastmoney
    anom = market_discovery_anomaly(
        trade_date=latest_day,
        sector_type="all",
        sector_code="BK0145.DC",
        profile_id="market_confirmation",
        sector_source_id="eastmoney",
    )
    assert anom.ok is True and anom.data is not None
    assert anom.data["sector_source_id"] == "eastmoney"
    assert anom.data["anomaly_score"] is not None
    assert anom.data["expected_member_count"] is None
    assert anom.data["member_ranking_ready"] is False

    # Anomaly snapshots API unlocked for eastmoney
    snaps = list_market_discovery_anomaly_snapshots(
        trade_date=latest_day,
        sector_type="all",
        profile_id="market_confirmation",
        quality_status=None,
        limit=50,
        offset=0,
        sector_source_id="eastmoney",
    )
    assert snaps.ok is True and snaps.data is not None

    # Daily brief in-window: real breadth, environment, watermarks, board observations
    brief_in = build_daily_research_brief(
        trade_date=latest_day,
        published_board_reader=lambda *, trade_date: reader.observations(trade_date),
    )
    assert brief_in["ok"] is True
    mkt = brief_in["data"]["market"]
    assert mkt["breadth"]["broken_board_count"] == 1
    assert mkt["environment"]["quality_status"] == "passed"
    assert mkt["sector_observations_status"] == "observed"
    assert len(mkt["sector_observations"]) == 1
    assert mkt["qdc_watermarks"]["stock_daily"]["source_max_day"] == latest_day
    assert isinstance(mkt["recent_breadth_series"], list)
    assert len(mkt["recent_breadth_series"]) == 14
    assert mkt["recent_breadth_series"][-1]["trade_date"] == latest_day
    assert mkt["recent_breadth_series"][0]["trade_date"] < mkt["recent_breadth_series"][-1]["trade_date"]

    # Daily brief out-of-window: graceful partial degradation, never crashes
    brief_out = build_daily_research_brief(
        trade_date="2025-01-02",
        published_board_reader=lambda *, trade_date: reader.observations(trade_date),
    )
    assert brief_out["ok"] is True
    mkt_out = brief_out["data"]["market"]
    assert mkt_out["recent_breadth_series"] is None
    assert mkt_out["sector_observations"] is None
    assert mkt_out["sector_observations_status"] == "unavailable"
    assert "Observation outside published board dates" in (mkt_out["sector_observations_unavailable_reason"] or "")
