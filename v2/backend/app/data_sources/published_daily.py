"""Compatibility no-op adapter after retiring legacy daily-pilot cutover routing.

All active QDC market reads now go directly through unified qdc_market.sqlite
(SERENDIPITY_MARKET_DB) via app.platform_data.query_facade.
"""
from __future__ import annotations

import sqlite3


def daily_route_configuration(purpose: str = "daily_observation"):
    return None


def shared_daily_scope(
    symbol=None,
    start_date=None,
    end_date=None,
    *,
    purpose: str = "daily_observation",
):
    return None


def daily_scope_checker(*, purpose: str = "daily_observation"):
    return lambda symbol=None, start_date=None, end_date=None: None


def routed_daily_reader(
    symbol,
    start_date=None,
    end_date=None,
    *,
    purpose: str = "daily_observation",
):
    return None


def routed_daily_readers(configuration, symbols, start_date=None, end_date=None):
    return {}


def latest_daily_observation_date(legacy_conn, configuration):
    try:
        row = legacy_conn.execute("SELECT MAX(trade_date) FROM stock_daily_v2").fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc).lower():
            raise
        row = None
    return str(row[0]) if row and row[0] else None


def read_routed_daily(
    symbol=None,
    start_date=None,
    end_date=None,
    limit: int = 500,
    cursor=None,
    *,
    explicit_source=None,
    purpose: str = "daily_observation",
):
    return None
