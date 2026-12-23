"""SQLite schema & connection helpers for `market_cockpit.sqlite` (Scheme S1).

Guarantees:
1. Completely isolated from `qdc_market.sqlite` (9-domain contract untouched) and
   `serendipity_app.sqlite` (no bloat in personal backup archive).
2. Read-only connections enforce SQLite URI `?mode=ro` + `PRAGMA query_only=ON`.
3. Path resolution respects `SERENDIPITY_COCKPIT_DB`; if unset and `SERENDIPITY_MARKET_DB`
   points to an isolated directory, defaults to sibling `market_cockpit.sqlite` so
   isolated tests never touch the formal D-drive database.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from urllib.parse import quote

DEFAULT_FORMAL_COCKPIT_DB = Path(r"D:\数据\SerendipityDATAbase\market_cockpit.sqlite")

COCKPIT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cockpit_sync_watermark (
    dataset TEXT PRIMARY KEY,
    first_trade_day TEXT,
    last_trade_day TEXT,
    row_count INTEGER NOT NULL DEFAULT 0,
    source_fingerprint TEXT,
    synced_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS market_daily_macro_panel (
    trade_day TEXT PRIMARY KEY,
    total_amount_yuan REAL,
    up_count INTEGER,
    down_count INTEGER,
    flat_count INTEGER,
    -- Mainflow tiers (yuan, from cn_mainflow_1d)
    main_net_inflow REAL,
    mega_net_inflow REAL,
    large_net_inflow REAL,
    mid_net_inflow REAL,
    small_net_inflow REAL,
    mainflow_stock_count INTEGER,
    -- Margin trading (yuan, from cn_margin)
    margin_balance REAL,
    margin_buy_amount REAL,
    margin_repay_amount REAL,
    margin_net_buy REAL,
    short_sell_balance REAL,
    margin_total_balance REAL,
    -- HSGT North/South (ADR-04: explicit metric & unit)
    north_value REAL,
    north_metric TEXT,
    north_unit TEXT,
    south_net_buy_hkd REAL,
    south_cumulative_net_buy_hkd REAL,
    -- Market-wide chips profit distribution (from cn_chips)
    avg_winner_rate REAL,
    chips_low_pct REAL,
    chips_high_pct REAL,
    chips_stock_count INTEGER,
    -- Market-wide technical breadth (from cn_tech_calc)
    above_ma20_pct REAL,
    above_ma60_pct REAL,
    macd_golden_pct REAL,
    kdj_oversold_pct REAL,
    kdj_overbought_pct REAL,
    tech_stock_count INTEGER,
    -- Limit-up sentiment & promotion (from cn_limit_flag + cn_limitupdown_1d + cn_limit_sentiment)
    limit_up_count INTEGER,
    limit_down_count INTEGER,
    touched_up_count INTEGER,
    broken_board_count INTEGER,
    broken_board_rate REAL,
    max_streak INTEGER,
    streak_2_plus_count INTEGER,
    promotion_1_to_2_rate REAL,
    promotion_2_to_3_rate REAL,
    prev_limit_up_avg_pct REAL,
    limit_order_total_yuan REAL,
    -- Call auction (from cn_auction_1d)
    auction_total_amount REAL,
    auction_surge_count INTEGER,
    auction_plunge_count INTEGER,
    -- Index options ATM IV (from cn_opt_index_1d)
    opt_atm_iv_300 REAL,
    opt_atm_iv_50 REAL,
    opt_atm_iv_1000 REAL
);

CREATE TABLE IF NOT EXISTS etf_daily_flow_panel (
    trade_day TEXT NOT NULL,
    code TEXT NOT NULL,
    symbol TEXT NOT NULL,
    name TEXT,
    exchange TEXT,
    etf_type TEXT,
    category TEXT NOT NULL DEFAULT 'other',
    close REAL,
    pct_chg REAL,
    amount_yuan REAL,
    shares REAL,
    shares_change REAL,
    est_net_flow_yuan REAL,
    unit_nav REAL,
    premium_rate_pct REAL,
    PRIMARY KEY (trade_day, code)
);
CREATE INDEX IF NOT EXISTS idx_etf_flow_day_abs ON etf_daily_flow_panel (trade_day, est_net_flow_yuan DESC);
CREATE INDEX IF NOT EXISTS idx_etf_flow_code_day ON etf_daily_flow_panel (code, trade_day);

CREATE TABLE IF NOT EXISTS limit_ladder_daily (
    trade_day TEXT NOT NULL,
    symbol TEXT NOT NULL,
    code6 TEXT NOT NULL,
    name TEXT,
    status TEXT NOT NULL, -- 'limit_up' | 'broken' | 'limit_down'
    streak INTEGER NOT NULL DEFAULT 0,
    first_limit_time TEXT,
    last_limit_time TEXT,
    open_times INTEGER,
    limit_order_yuan REAL,
    amount_yuan REAL,
    turnover_rate REAL,
    pct_chg REAL,
    auction_chg REAL,
    auction_amount_yuan REAL,
    main_net_amount_yuan REAL,
    sector TEXT,
    theme TEXT,
    reason TEXT,
    PRIMARY KEY (trade_day, symbol)
);
CREATE INDEX IF NOT EXISTS idx_limit_ladder_day_status ON limit_ladder_daily (trade_day, status, streak DESC);

CREATE TABLE IF NOT EXISTS lhb_daily_detail (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_day TEXT NOT NULL,
    symbol TEXT NOT NULL,
    code6 TEXT NOT NULL,
    name TEXT,
    direction TEXT,
    seq_no INTEGER,
    branch_name TEXT NOT NULL,
    is_institution INTEGER NOT NULL DEFAULT 0,
    buy_amount_yuan REAL,
    sell_amount_yuan REAL,
    net_amount_yuan REAL,
    lhb_type TEXT
);
CREATE INDEX IF NOT EXISTS idx_lhb_day_symbol ON lhb_daily_detail (trade_day, symbol);
CREATE INDEX IF NOT EXISTS idx_lhb_day_branch ON lhb_daily_detail (trade_day, branch_name);
CREATE INDEX IF NOT EXISTS idx_lhb_day_inst ON lhb_daily_detail (trade_day, is_institution);

CREATE TABLE IF NOT EXISTS market_macro_erp_panel (
    trade_day TEXT PRIMARY KEY,
    hs300_pe_ttm REAL,
    hs300_earnings_yield_pct REAL,
    hs300_dv_ttm REAL,
    hs300_member_count INTEGER,
    pe_source TEXT,
    cn_10y_yield REAL,
    cn_1y_yield REAL,
    cn_aaa_10y_yield REAL,
    erp_pct REAL,
    div_spread_pct REAL,
    cn_term_spread_bp REAL,
    cn_credit_spread_bp REAL,
    us_10y_yield REAL,
    us_10y_real_yield REAL,
    us_breakeven_10y REAL,
    cn_us_10y_spread_bp REAL,
    usdcnh_close REAL,
    erp_pct_rank_5y REAL,
    erp_pct_rank_10y REAL,
    policy_total INTEGER,
    monetary_cnt INTEGER,
    regulation_cnt INTEGER,
    enforcement_cnt INTEGER,
    policy_total_20d_ma REAL,
    monetary_cnt_20d_ma REAL,
    regulation_cnt_20d_ma REAL
);
"""


def default_cockpit_db_path() -> Path:
    explicit = os.environ.get("SERENDIPITY_COCKPIT_DB", "").strip()
    if explicit:
        return Path(explicit)
    market_env = os.environ.get("SERENDIPITY_MARKET_DB", "").strip()
    if market_env:
        return Path(market_env).resolve().parent / "market_cockpit.sqlite"
    return DEFAULT_FORMAL_COCKPIT_DB


def _sqlite_ro_uri(path: Path) -> str:
    resolved = path.resolve().as_posix()
    return f"file:{quote(resolved, safe='/:')}?mode=ro"


def connect_cockpit_ro(db_path: Path | None = None) -> sqlite3.Connection:
    path = (db_path or default_cockpit_db_path()).resolve()
    if not path.exists():
        raise FileNotFoundError(f"market_cockpit.sqlite not found: {path}")
    conn = sqlite3.connect(_sqlite_ro_uri(path), uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def connect_cockpit_rw(db_path: Path | None = None) -> sqlite3.Connection:
    path = (db_path or default_cockpit_db_path()).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def ensure_cockpit_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(COCKPIT_SCHEMA_SQL)
    conn.commit()
