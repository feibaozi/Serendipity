"""Derived market cockpit acceleration store (Scheme S1).

Read-only over D:\\数据\\QDCData; maintains lightweight pre-aggregated SQLite tables
in `market_cockpit.sqlite` for millisecond cockpit queries, paired with zero-copy
DuckDB intraday Parquet reads for 1m/5m historical replay.
"""
from __future__ import annotations

from app.market_cockpit.store import (
    connect_cockpit_ro,
    connect_cockpit_rw,
    default_cockpit_db_path,
    ensure_cockpit_schema,
)

__all__ = [
    "connect_cockpit_ro",
    "connect_cockpit_rw",
    "default_cockpit_db_path",
    "ensure_cockpit_schema",
]
