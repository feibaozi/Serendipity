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
