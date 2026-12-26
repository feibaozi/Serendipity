"""Core unit tests for dirty upstream dividend guardrails in A-share event backtest."""
from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest

from app.quant_studio.backtest_event import load_corporate_actions
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.execution_astock import (
    CorporateAction,
    PortfolioLedger,
    PositionLot,
)


@pytest.mark.core
def test_load_corporate_actions_blocks_corrupt_pdf_year_dividends(tmp_path: Path) -> None:
    qdc_root = tmp_path / "qdc"
    div_dir = qdc_root / "cn_dividend" / "full"
    div_dir.mkdir(parents=True, exist_ok=True)

    df = pl.DataFrame(
        {
            "symbol": ["601658.XSHG", "601328.XSHG", "601988.XSHG"],
            "ex_date": ["2026-12-11", "2026-12-11", "2026-12-11"],
            "realized_cash_per_share": [2026.0, 0.168, 0.119],
            "cash_per_share": [2026.0, 0.168, 0.119],
            "cash": [20260.0, 1.68, 1.19],
            "bonus_total": [0.0, 0.0, 0.0],
            "bonus_share": [0.0, 0.0, 0.0],
            "convert_share": [0.0, 0.0, 0.0],
            "progress": ["实施分配", "实施分配", "实施分配"],
            "is_realized": [True, True, True],
            "yield_price": [5.74, 7.20, 5.10],
            "div_yield": [35296.16, 2.33, 2.33],
        }
    )
    df.write_parquet(div_dir / "all.parquet")

    cfg = QuantStudioConfig(
        qdc_root=qdc_root,
        quant_lake_root=tmp_path / "lake",
        market_db_path=tmp_path / "mkt.sqlite",
        app_db_path=tmp_path / "app.sqlite",
    )
    actions = load_corporate_actions("2026-12-01", "2026-12-31", config=cfg)
    day_acts = actions.get("2026-12-11", {})
    # Corrupt 2026 RMB/share row must be rejected; legitimate bank dividends preserved
    assert "601658.XSHG" not in day_acts
    assert abs(day_acts["601328.XSHG"].cash_per_share - 0.168) < 1e-9
    assert abs(day_acts["601988.XSHG"].cash_per_share - 0.119) < 1e-9


@pytest.mark.core
def test_portfolio_ledger_skips_corrupt_cash_dividend_exceeding_price_ratio() -> None:
    ledger = PortfolioLedger(
        cash=10000.0,
        positions={
            "601658.XSHG": PositionLot(
                instrument_id="601658.XSHG",
                total_shares=13400,
                sellable_shares=13400,
                avg_cost=5.60,
                last_price=5.74,
            ),
            "601328.XSHG": PositionLot(
                instrument_id="601328.XSHG",
                total_shares=10000,
                sellable_shares=10000,
                avg_cost=7.10,
                last_price=7.20,
            ),
        },
    )
    events = ledger.apply_corporate_actions(
        {
            "601658.XSHG": CorporateAction("601658.XSHG", "2026-12-11", cash_per_share=2026.0),
            "601328.XSHG": CorporateAction("601328.XSHG", "2026-12-11", cash_per_share=0.168),
        }
    )
    # Only legitimate 10000 * 0.168 = 1680 RMB should be paid out
    assert abs(ledger.cash - 11680.0) < 1e-6
    ev_map = {e["instrument_id"]: e for e in events}
    assert ev_map["601658.XSHG"]["cash_dividend"] == 0.0
    assert ev_map["601658.XSHG"]["skipped_corrupt_cash_per_share"] == 2026.0
    assert abs(ev_map["601328.XSHG"]["cash_dividend"] - 1680.0) < 1e-6


@pytest.mark.core
def test_event_backtest_exits_stock_dropped_from_index_universe_without_fake_suspension(
    tmp_path: Path,
) -> None:
    """When a held HS300 constituent leaves HS300 (w_000300 -> None), it must sell cleanly."""
    from app.quant_studio.backtest_event import run_event_backtest
    from app.quant_studio.backtest_vectorized import BacktestRunConfig
    from app.quant_studio.contracts import TargetIntent
    from app.quant_studio.data_provider import QdcDuckDbPanelProvider

    lake_root = tmp_path / "lake"
    pit_dir = lake_root / "pit_panels"
    pit_dir.mkdir(parents=True, exist_ok=True)

    days = ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
    rows = []
    for idx, d in enumerate(days):
        # 002568.XSHE is in HS300 on days 0-1, then DROPPED from HS300 on days 2-4!
        rows.append(
            {
                "trade_day": d,
                "instrument_id": "002568.XSHE",
                "open": 10.0 + idx * 0.2,
                "high": 10.5 + idx * 0.2,
                "low": 9.8 + idx * 0.2,
                "close": 10.1 + idx * 0.2,
                "hfq_close": 10.1 + idx * 0.2,
                "volume_shares": 1e7,
                "amount_yuan": 1e8,
                "ret_1d": 0.01,
                "market_cap": 2e10,
                "listed_days": 500,
                "up_limit": 11.5,
                "down_limit": 9.0,
                "is_st": False,
                "is_suspended": False,
                "is_limit_up": False,
                "is_limit_down": False,
                "is_one_word_limit_up": False,
                "is_one_word_limit_down": False,
                "is_tradable": True,
                "sw_l1_code": "SW1",
                "sw_l2_code": "SW101",
                "w_000300": 0.5 if idx <= 1 else None,
            }
        )
        # 600519.XSHG remains in HS300 throughout
        rows.append(
            {
                "trade_day": d,
                "instrument_id": "600519.XSHG",
                "open": 100.0 + idx,
                "high": 102.0 + idx,
                "low": 99.0 + idx,
                "close": 101.0 + idx,
                "hfq_close": 101.0 + idx,
                "volume_shares": 5e6,
                "amount_yuan": 5e8,
                "ret_1d": 0.01,
                "market_cap": 2e12,
                "listed_days": 1000,
                "up_limit": 115.0,
                "down_limit": 90.0,
                "is_st": False,
                "is_suspended": False,
                "is_limit_up": False,
                "is_limit_down": False,
                "is_one_word_limit_up": False,
                "is_one_word_limit_down": False,
                "is_tradable": True,
                "sw_l1_code": "SW1",
                "sw_l2_code": "SW101",
                "w_000300": 0.5,
            }
        )

    pl.DataFrame(rows).write_parquet(pit_dir / "pit_daily_2025.parquet")
    cfg = QuantStudioConfig(
        qdc_root=tmp_path / "empty_qdc",
        quant_lake_root=lake_root,
        market_db_path=tmp_path / "mkt.sqlite",
        app_db_path=tmp_path / "app.sqlite",
    )
    prov = QdcDuckDbPanelProvider(config=cfg)

    # Day 0: buy 50% 002568 + 50% 600519; Day 2 (after 002568 exits HS300): rotate to 100% 600519
    intents = [
        TargetIntent(trade_day="2025-01-02", instrument_id="002568.XSHE", target_weight=0.5),
        TargetIntent(trade_day="2025-01-02", instrument_id="600519.XSHG", target_weight=0.5),
        TargetIntent(trade_day="2025-01-06", instrument_id="600519.XSHG", target_weight=1.0),
    ]
    res = run_event_backtest(
        BacktestRunConfig(
            strategy_id="test_hs300_exit",
            universe_id="HS300",
            start_date="2025-01-02",
            end_date="2025-01-08",
            initial_capital=1_000_000.0,
        ),
        provider=prov,
        intents=intents,
        benchmark_returns={d: 0.0 for d in days},
        corporate_actions={},
        persist=False,
        write_db=False,
        quant_config=cfg,
    )
    suspended_blocks = res["blocked_df"].filter(pl.col("block_reason") == "suspended")
    assert suspended_blocks.height == 0
    sell_002568 = res["trades_df"].filter(
        (pl.col("instrument_id") == "002568.XSHE") & (pl.col("side") == "sell")
    )
    assert sell_002568.height == 1
    assert sell_002568["trade_day"][0] == "2025-01-07"

