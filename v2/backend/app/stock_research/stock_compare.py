"""Backward-compatible thin delegation layer for Multi-Stock Compare Workbench.

Delegates to ``app.stock_research.universal_compare.compare_assets`` while
preserving the legacy ``compare_stocks()`` signature and default behavior.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from app.stock_research.universal_compare import (
    DEFAULT_WINDOW_OPTIONS,
    compare_assets,
)

VALID_WINDOWS = DEFAULT_WINDOW_OPTIONS


def compare_stocks(
    symbols: Sequence[str | dict[str, Any]],
    *,
    window_days: int = 60,
    preset_window: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str = "1d",
    intraday_date: str | None = None,
    intraday_days: int = 1,
    benchmark: str = "000300.XSHG",
    adjust: str = "qfq",
    as_of_date: str | None = None,
    metrics: Sequence[str] | None = None,
    include_radar: bool = True,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
    cockpit_db_path: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Compare >= 1 A-share stocks / indices / ETFs over aligned periods (0 LLM, read-only)."""
    return compare_assets(
        symbols,
        window_days=window_days,
        preset_window=preset_window,
        start_date=start_date,
        end_date=end_date,
        freq=freq,
        intraday_date=intraday_date,
        intraday_days=intraday_days,
        benchmark=benchmark,
        adjust=adjust,
        as_of_date=as_of_date,
        metrics=metrics,
        include_radar=include_radar,
        qdc_root=qdc_root,
        market_db_path=market_db_path,
        cockpit_db_path=cockpit_db_path,
        quant_lake_root=quant_lake_root,
    )
