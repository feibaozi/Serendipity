"""Package E2 core unit tests: Strict PIT chip/inst engine, 3-list radars, and quant unlock filter."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from app.quant_studio.contracts import TargetIntent
from app.stock_research.chip_and_inst import (
    filter_intents_by_pit_unlock,
    get_market_chip_inst_radars,
    get_stock_chip_and_inst_intel,
)

pytestmark = pytest.mark.core


def _write_parquet(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def test_chip_and_inst_strict_pit_no_future_leakage(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc"

    # 1. share_float: one announced before as_of (2026-06-01), one announced AFTER as_of (2026-06-05 -> MUST NOT LEAK)
    _write_parquet(
        qdc / "cn_restricted_release/share_float/2026-06.parquet",
        pd.DataFrame(
            [
                {
                    "ts_code": "300308.SZ",
                    "ann_date": date(2026, 5, 20),
                    "float_date": date(2026, 6, 15),
                    "float_share": 1_000_000.0,
                    "float_ratio": 4.5,
                    "holder_name": "已知解禁股东A",
                    "share_type": "定增限售",
                },
                {
                    "ts_code": "300308.SZ",
                    "ann_date": date(2026, 6, 5),  # Future announcement relative to 2026-06-01!
                    "float_date": date(2026, 6, 20),
                    "float_share": 5_000_000.0,
                    "float_ratio": 25.0,
                    "holder_name": "未来公告股东B",
                    "share_type": "首发原股东限售",
                },
            ]
        ),
    )

    # 2. block_trade
    _write_parquet(
        qdc / "cn_block_trade/2026-05.parquet",
        pd.DataFrame(
            [
                {
                    "seq_no": 1,
                    "trade_date": date(2026, 5, 28),
                    "symbol": "300308",
                    "name": "中际旭创",
                    "pct_chg": 1.2,
                    "close": 120.0,
                    "trade_price": 114.0,
                    "discount_rate": -0.05,  # QDC stores decimal fraction (-0.05 = -5.0%)
                    "trade_count": 2,
                    "volume": 10.0,
                    "amount": 1140.0,
                    "turnover_to_circulating_market_cap": 0.12,
                },
                {
                    "seq_no": 2,
                    "trade_date": date(2026, 6, 5),  # Future trade -> MUST NOT LEAK
                    "symbol": "300308",
                    "name": "中际旭创",
                    "pct_chg": 0.0,
                    "close": 120.0,
                    "trade_price": 100.0,
                    "discount_rate": -0.16,
                    "trade_count": 1,
                    "volume": 50.0,
                    "amount": 5000.0,
                    "turnover_to_circulating_market_cap": 0.5,
                },
            ]
        ),
    )

    # 2b. cn_equity_events: seed BOTH repurchase (must NOT pollute as 减持!) and stk_holdertrade
    _write_parquet(
        qdc / "cn_equity_events/repurchase/all.parquet",
        pd.DataFrame(
            [
                {
                    "ts_code": "300308.SZ",
                    "ann_date": date(2026, 5, 25),
                    "proc": "实施",
                    "vol": 500_000.0,
                    "amount": 60_000_000.0,
                }
            ]
        ),
    )
    _write_parquet(
        qdc / "cn_equity_events/stk_holdertrade/all.parquet",
        pd.DataFrame(
            [
                {
                    "ts_code": "300308.SZ",
                    "ann_date": date(2026, 5, 22),
                    "holder_name": "核心高管甲",
                    "holder_type": "G",
                    "in_de": "IN",
                    "change_vol": 100_000.0,
                    "change_ratio": 0.01,
                    "avg_price": 115.5,
                }
            ]
        ),
    )

    # 3. holder_num: one announced before as_of, one announced AFTER as_of -> MUST NOT LEAK
    _write_parquet(
        qdc / "cn_holder_num/2026-06.parquet",
        pd.DataFrame(
            [
                {
                    "symbol": "300308",
                    "name": "中际旭创",
                    "report_date": "2026-03-31",
                    "shareholder_cnt_current": 80000.0,
                    "shareholder_cnt_prev": 90000.0,
                    "shareholder_cnt_change": -10000.0,
                    "shareholder_cnt_change_ratio": -11.11,
                    "avg_holdings_market_value": 500000.0,
                    "avg_holdings_shares": 4000.0,
                    "shareholder_cnt_ann_date": "2026-04-28",
                },
                {
                    "symbol": "300308",
                    "name": "中际旭创",
                    "report_date": "2026-05-31",
                    "shareholder_cnt_current": 60000.0,
                    "shareholder_cnt_prev": 80000.0,
                    "shareholder_cnt_change": -20000.0,
                    "shareholder_cnt_change_ratio": -25.0,
                    "avg_holdings_market_value": 700000.0,
                    "avg_holdings_shares": 5000.0,
                    "shareholder_cnt_ann_date": "2026-06-10",  # Future announcement!
                },
            ]
        ),
    )

    # 4. stk_surv: 3 surveys in recent 30d + 1 future survey (MUST NOT LEAK)
    _write_parquet(
        qdc / "cn_governance/stk_surv/2026-05.parquet",
        pd.DataFrame(
            [
                {"ts_code": "300308.SZ", "name": "中际旭创", "surv_date": date(2026, 5, 10), "rece_org": "易方达基金", "org_type": "基金公司", "rece_mode": "实地调研", "rece_place": "苏州"},
                {"ts_code": "300308.SZ", "name": "中际旭创", "surv_date": date(2026, 5, 18), "rece_org": "中信证券", "org_type": "证券公司", "rece_mode": "实地调研", "rece_place": "苏州"},
                {"ts_code": "300308.SZ", "name": "中际旭创", "surv_date": date(2026, 5, 25), "rece_org": "高毅资产", "org_type": "私募基金", "rece_mode": "电话会议", "rece_place": "线上"},
                {"ts_code": "300308.SZ", "name": "中际旭创", "surv_date": date(2026, 6, 8), "rece_org": "未来机构", "org_type": "基金公司", "rece_mode": "实地调研", "rece_place": "苏州"},
            ]
        ),
    )

    # 5. broker_recommend: 2 brokers in 202606 (new consensus vs 202605=0), 1 future 202607 (MUST NOT LEAK)
    _write_parquet(
        qdc / "cn_governance/broker_recommend/all.parquet",
        pd.DataFrame(
            [
                {"month": "202606", "broker": "中信证券", "ts_code": "300308.SZ", "name": "中际旭创"},
                {"month": "202606", "broker": "国泰君安", "ts_code": "300308.SZ", "name": "中际旭创"},
                {"month": "202607", "broker": "未来券商", "ts_code": "300308.SZ", "name": "中际旭创"},
            ]
        ),
    )

    # 6. free_top10 with explicit announce_date PIT
    _write_parquet(
        qdc / "cn_top_holders/free_top10/all.parquet",
        pd.DataFrame(
            [
                {
                    "seq_no": 1,
                    "shareholder_name": "香港中央结算有限公司",
                    "shareholder_type": "其它",
                    "symbol": "300308",
                    "name": "中际旭创",
                    "report_date": date(2026, 3, 31),
                    "end_holding_qty": 10000000,
                    "end_holding_qty_change": 500000.0,
                    "end_holding_qty_change_ratio": 5.26,
                    "end_holding_change": "增加",
                    "end_holding_market_cap": 1200000000.0,
                    "announce_date": date(2026, 4, 28),
                    "report_period": "20260331",
                }
            ]
        ),
    )

    res = get_stock_chip_and_inst_intel("300308.SZ", as_of_date="2026-06-01", qdc_root=qdc)
    assert res["writes_performed"] is False
    assert res["llm_calls"] == 0

    # Unlock PIT check: only 4.5% (not 29.5%)
    assert res["unlocks"]["summary"]["ratio_30d_pct"] == pytest.approx(4.5, abs=1e-4)
    assert [it["holder_name"] for it in res["unlocks"]["items"]] == ["已知解禁股东A"]
    # Block trade decimal -> pct check (-0.05 -> -5.0%)
    assert res["block_trades"]["summary"]["weighted_discount_rate_pct"] == pytest.approx(-5.0, abs=1e-2)
    # Equity events check: repurchase must NOT appear as fake 减持; only stk_holdertrade IN appears
    assert len(res["equity_events"]) == 1
    assert res["equity_events"][0]["holder_name"] == "核心高管甲"
    assert res["equity_events"][0]["direction"] == "增持"

    # Block trade PIT check: only 1140 wan, -5.0% discount
    assert res["block_trades"]["summary"]["total_amount_wan"] == pytest.approx(1140.0, abs=1e-2)
    assert res["block_trades"]["summary"]["weighted_discount_rate_pct"] == pytest.approx(-5.0, abs=1e-2)

    # Holder num PIT check: only 2026-03-31 period (announced 2026-04-28), never 2026-06-10!
    assert len(res["holder_num"]["periods"]) == 1
    assert res["holder_num"]["periods"][0]["report_date"] == "2026-03-31"
    assert res["holder_num"]["consecutive_decrease_periods"] == 1

    # Survey PIT check: 3 recent surveys (future 2026-06-08 excluded)
    assert res["surveys"]["summary"]["recent_30d_count"] == 3
    assert "未来机构" not in [it["rece_org"] for it in res["surveys"]["items"]]

    # Broker recommend PIT check
    assert res["broker_recommend"]["current_month_broker_count"] == 2
    assert res["broker_recommend"]["crowding_label"] == "新晋共识"
    assert "未来券商" not in res["broker_recommend"]["current_month_brokers"]

    # Quarterly lag notice present
    assert "滞后" in res["quarterly_holdings"]["quarterly_lag_notice"]
    assert len(res["quarterly_holdings"]["free_top10"]) == 1

    # Market-wide 3-list radar check
    radars = get_market_chip_inst_radars(trade_date="2026-06-01", limit=10, qdc_root=qdc)
    assert len(radars["broker_new_consensus"]) == 1
    assert radars["broker_new_consensus"][0]["is_new_consensus"] is True
    assert len(radars["survey_surge"]) == 1
    assert radars["survey_surge"][0]["recent_30d_count"] == 3
    assert len(radars["unlock_warning_30d"]) == 1
    assert radars["unlock_warning_30d"][0]["total_float_ratio_30d_pct"] == pytest.approx(4.5, abs=1e-2)


def test_chip_and_inst_graceful_empty_state_and_quant_unlock_filter(tmp_path: Path) -> None:
    qdc = tmp_path / "qdc_empty"
    qdc.mkdir(parents=True, exist_ok=True)

    # Graceful empty state when stock has zero unlocks / zero surveys / missing parquets
    empty_res = get_stock_chip_and_inst_intel("600519.SH", as_of_date="2026-06-01", qdc_root=qdc)
    assert empty_res["unlocks"]["summary"]["ratio_30d_pct"] == 0.0
    assert empty_res["unlocks"]["items"] == []
    assert empty_res["surveys"]["summary"]["recent_30d_count"] == 0
    assert empty_res["surveys"]["summary"]["surv_surge_ratio"] is None
    assert empty_res["broker_recommend"]["crowding_label"] == "本月未入选"

    # Quant PIT unlock filter test
    _write_parquet(
        qdc / "cn_restricted_release/share_float/2026-06.parquet",
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "ann_date": date(2026, 5, 20),
                    "float_date": date(2026, 6, 15),
                    "float_share": 1e7,
                    "float_ratio": 8.0,  # > 5% threshold -> SHOULD BE EXCLUDED
                    "holder_name": "大额解禁",
                    "share_type": "定增限售",
                },
                {
                    "ts_code": "000002.SZ",
                    "ann_date": date(2026, 6, 10),  # Announced AFTER signal day 2026-06-01 -> MUST NOT BE EXCLUDED!
                    "float_date": date(2026, 6, 20),
                    "float_share": 2e7,
                    "float_ratio": 15.0,
                    "holder_name": "未来才公告的解禁",
                    "share_type": "定增限售",
                },
            ]
        ),
    )

    intents = [
        TargetIntent(trade_day="2026-06-01", instrument_id="000001.XSHE", target_weight=0.5),
        TargetIntent(trade_day="2026-06-01", instrument_id="000002.XSHE", target_weight=0.5),
    ]
    kept, audit = filter_intents_by_pit_unlock(intents, exclude_unlock_30d_ratio_gt=5.0, qdc_root=qdc)
    assert audit["excluded_count"] == 1
    assert audit["pit_enforced"] is True
    assert [it.instrument_id for it in kept] == ["000002.XSHE"]
    # Weight re-normalized from 0.5 -> 1.0
    assert kept[0].target_weight == pytest.approx(1.0, abs=1e-6)
