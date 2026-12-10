"""Build read-only board and member readers for normal application routes."""
from __future__ import annotations

import sqlite3

from app.db.connection import get_market_db_path
from app.platform_data.board_reader import QdcMarketBoardReader


def configured_published_board_reader():
    """Return the unified qdc_market.sqlite board reader when SERENDIPITY_MARKET_DB is configured."""
    market_db = get_market_db_path(configured_only=True)
    if market_db is None:
        return None
    try:
        return QdcMarketBoardReader(market_db)
    except (OSError, sqlite3.Error) as exc:
        raise ValueError("published_board_store_unavailable") from exc
