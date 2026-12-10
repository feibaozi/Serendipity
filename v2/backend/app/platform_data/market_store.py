"""Unified QDC market & reference SQLite store (qdc_market.sqlite).

Single-writer append-only revision storage across 9 core market/reference domains
with WAL mode, foreign keys, partition-level idempotency, and unified watermarks.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


DOMAINS: tuple[str, ...] = (
    "identity_calendar",
    "reference_events",
    "stock_daily",
    "index_daily",
    "limit_status",
    "board_industry",
    "valuation_mainflow",
    "financial_current",
    "overseas_macro",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS dataset_publication (
    id INTEGER PRIMARY KEY,
    domain TEXT NOT NULL,
    batch_key TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    source_min_day TEXT,
    source_max_day TEXT,
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    inserted INTEGER NOT NULL,
    revised INTEGER NOT NULL,
    unchanged INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dataset_publication_domain_id
    ON dataset_publication(domain, id DESC);

CREATE TABLE IF NOT EXISTS product_pointer (
    product_id TEXT PRIMARY KEY,
    domain TEXT NOT NULL,
    purpose TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    pause_reason TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1))
);

CREATE TABLE IF NOT EXISTS consumer_pending (
    domain TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    acknowledged_at TEXT,
    PRIMARY KEY (domain, publication_id)
);

CREATE TABLE IF NOT EXISTS sync_partition_state (
    domain TEXT NOT NULL,
    scope_key TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    synced_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    PRIMARY KEY (domain, scope_key, relative_path)
);

-- Group 2: Identity & Calendar
CREATE TABLE IF NOT EXISTS instrument_identity (
    instrument_id TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    code6 TEXT NOT NULL,
    market TEXT NOT NULL,
    name TEXT,
    listing_date TEXT,
    status TEXT,
    is_a_share INTEGER NOT NULL DEFAULT 1 CHECK (is_a_share IN (0, 1)),
    predecessor_json TEXT,
    PRIMARY KEY (instrument_id, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_instrument_identity_code_market
    ON instrument_identity(code6, market, publication_id DESC);

CREATE TABLE IF NOT EXISTS trade_calendar (
    exchange TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    is_open INTEGER,
    pretrade_day TEXT,
    nexttrade_day TEXT,
    confirmed INTEGER,
    PRIMARY KEY (exchange, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_trade_calendar_day
    ON trade_calendar(trade_day, exchange, publication_id DESC);

-- Group 3: Adjustment Factors, Suspensions & ST Intervals
CREATE TABLE IF NOT EXISTS stock_adj_factor (
    instrument_id TEXT NOT NULL,
    effective_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    hfq_factor REAL NOT NULL,
    PRIMARY KEY (instrument_id, effective_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_adj_inst_day
    ON stock_adj_factor(instrument_id, effective_day DESC, publication_id DESC);

CREATE TABLE IF NOT EXISTS stock_suspend (
    instrument_id TEXT NOT NULL,
    start_day TEXT NOT NULL,
    origin TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    resume_day TEXT,
    PRIMARY KEY (instrument_id, start_day, origin, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_suspend_window
    ON stock_suspend(start_day, resume_day, instrument_id);

CREATE TABLE IF NOT EXISTS stock_st (
    instrument_id TEXT NOT NULL,
    start_day TEXT NOT NULL,
    origin TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    end_day TEXT,
    PRIMARY KEY (instrument_id, start_day, origin, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_st_window
    ON stock_st(start_day, end_day, instrument_id);

-- Group 4: Stock & Index Daily Bars (amount_yuan confirmed as yuan)
CREATE TABLE IF NOT EXISTS stock_daily (
    instrument_id TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume_shares REAL,
    amount_yuan REAL,
    PRIMARY KEY (instrument_id, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_daily_day_inst
    ON stock_daily(trade_day, instrument_id, publication_id DESC);

CREATE TABLE IF NOT EXISTS index_daily (
    index_code TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    volume REAL,
    amount REAL,
    PRIMARY KEY (index_code, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_index_daily_day_code
    ON index_daily(trade_day, index_code, publication_id DESC);

-- Group 5: Limit Up/Down & Intraday Touch Status
CREATE TABLE IF NOT EXISTS stock_limit_status (
    instrument_id TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    trading_state TEXT,
    close_limit_up INTEGER,
    close_limit_down INTEGER,
    touched_up INTEGER,
    touched_down INTEGER,
    pct_chg REAL,
    limit_up_time TEXT,
    board_start_time TEXT,
    limit_up_streak TEXT,
    tag TEXT,
    sector TEXT,
    PRIMARY KEY (instrument_id, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_limit_day_inst
    ON stock_limit_status(trade_day, instrument_id, publication_id DESC);

-- Group 6: Boards & Industry Mapping
CREATE TABLE IF NOT EXISTS board_directory (
    system TEXT NOT NULL,
    board_code TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    name TEXT,
    classification TEXT,
    directory_pct REAL,
    PRIMARY KEY (system, board_code, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_board_directory_day
    ON board_directory(system, trade_day, board_code, publication_id DESC);

CREATE TABLE IF NOT EXISTS board_daily (
    system TEXT NOT NULL,
    board_code TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    open REAL,
    high REAL,
    low REAL,
    close REAL,
    price_pct REAL,
    volume REAL,
    amount REAL,
    PRIMARY KEY (system, board_code, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_board_daily_day
    ON board_daily(system, trade_day, board_code, publication_id DESC);

CREATE TABLE IF NOT EXISTS board_member_set (
    system TEXT NOT NULL,
    board_code TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    member_set_hash TEXT NOT NULL,
    observed_member_count INTEGER NOT NULL,
    expected_member_count INTEGER,
    PRIMARY KEY (system, board_code, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_board_member_set_day
    ON board_member_set(system, trade_day, board_code, publication_id DESC);

CREATE TABLE IF NOT EXISTS board_member (
    member_set_hash TEXT NOT NULL,
    member_code TEXT NOT NULL,
    PRIMARY KEY (member_set_hash, member_code)
);

CREATE TABLE IF NOT EXISTS stock_industry (
    instrument_id TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    l1_name TEXT,
    l2_name TEXT,
    l3_name TEXT,
    sw_code TEXT,
    snapshot_date TEXT,
    PRIMARY KEY (instrument_id, publication_id)
);

-- Group 7: Valuation & Main Order Flow (A-share admitted; yuan / %)
CREATE TABLE IF NOT EXISTS stock_valuation_daily (
    instrument_id TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    close REAL,
    pe_ttm REAL,
    pb REAL,
    ps_ttm REAL,
    market_cap REAL,
    circulating_market_cap REAL,
    total_shares REAL,
    circulating_shares REAL,
    PRIMARY KEY (instrument_id, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_valuation_day_inst
    ON stock_valuation_daily(trade_day, instrument_id, publication_id DESC);

CREATE TABLE IF NOT EXISTS stock_mainflow_daily (
    instrument_id TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    main_net_amount REAL,
    main_net_ratio REAL,
    mega_net_amount REAL,
    mega_net_ratio REAL,
    large_net_amount REAL,
    large_net_ratio REAL,
    PRIMARY KEY (instrument_id, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_mainflow_day_inst
    ON stock_mainflow_daily(trade_day, instrument_id, publication_id DESC);

-- Group 8: Current Financial Indicators (A-share / listing_identity matched; no .NQ)
CREATE TABLE IF NOT EXISTS stock_financial_current (
    instrument_id TEXT NOT NULL,
    report_period TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    report_type TEXT,
    notice_date TEXT,
    update_date TEXT,
    currency TEXT,
    listed_at_report_date INTEGER,
    sales_gross_margin_pct REAL,
    sales_net_margin_pct REAL,
    debt_to_assets_pct REAL,
    total_operating_revenue_yoy_pct REAL,
    parent_netprofit_yoy_pct REAL,
    weighted_roe_pct REAL,
    PRIMARY KEY (instrument_id, report_period, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_stock_financial_period_inst
    ON stock_financial_current(report_period, instrument_id, publication_id DESC);

-- Group 9: Overseas & Macro Daily / Monthly
CREATE TABLE IF NOT EXISTS overseas_market_daily (
    category TEXT NOT NULL,
    symbol TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES dataset_publication(id),
    name TEXT,
    close REAL,
    value REAL,
    unit TEXT,
    PRIMARY KEY (category, symbol, trade_day, publication_id)
);
CREATE INDEX IF NOT EXISTS idx_overseas_cat_day
    ON overseas_market_daily(category, trade_day, symbol, publication_id DESC);
"""


def connect_rw(path: str | Path) -> sqlite3.Connection:
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target, timeout=60.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA temp_store=MEMORY")
    return conn


def connect_ro(path: str | Path) -> sqlite3.Connection:
    target = Path(path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Market database not found: {target}")
    conn = sqlite3.connect(target.as_uri() + "?mode=ro", uri=True, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def initialize_market_store(path: str | Path) -> Path:
    target = Path(path).resolve()
    conn = connect_rw(target)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
    return target


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def hash_member_set(members: Iterable[str]) -> tuple[str, list[str]]:
    ordered = sorted(set(members))
    digest = hashlib.sha256(canonical_json(ordered).encode("utf-8")).hexdigest()
    return digest, ordered


def _load_existing_latest(
    conn: sqlite3.Connection,
    table: str,
    key_cols: Sequence[str],
    val_cols: Sequence[str],
    *,
    day_col: str | None = None,
    day_bounds: tuple[str, str] | None = None,
) -> dict[tuple[Any, ...], tuple[Any, ...]]:
    has_any = conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
    if has_any is None:
        return {}
    all_cols = ", ".join([*key_cols, *val_cols])
    key_expr = ", ".join(key_cols)
    where_clause = ""
    params: list[Any] = []
    if day_col and day_bounds is not None:
        where_clause = f"WHERE {day_col} BETWEEN ? AND ?"
        params.extend(day_bounds)
    sql = (
        f"SELECT {all_cols} FROM ("
        f"  SELECT {all_cols}, ROW_NUMBER() OVER ("
        f"    PARTITION BY {key_expr} ORDER BY publication_id DESC"
        f"  ) AS rn "
        f"  FROM {table} {where_clause}"
        f") WHERE rn = 1"
    )
    existing: dict[tuple[Any, ...], tuple[Any, ...]] = {}
    key_len = len(key_cols)
    for row in conn.execute(sql, params):
        raw = tuple(row)
        existing[raw[:key_len]] = raw[key_len:]
    return existing


def append_table_revisions(
    conn: sqlite3.Connection,
    *,
    publication_id: int,
    table: str,
    key_cols: Sequence[str],
    val_cols: Sequence[str],
    rows: Sequence[tuple[Any, ...]],
    day_col: str | None = None,
    day_bounds: tuple[str, str] | None = None,
) -> tuple[int, int, int]:
    """Append-only diff & bulk insert for one table inside an active transaction.

    Each row must be a tuple of ``(*key_values, *val_values)``.
    Returns ``(inserted, revised, unchanged)``.
    """
    if not rows:
        return 0, 0, 0
    key_len = len(key_cols)
    existing = _load_existing_latest(
        conn, table, key_cols, val_cols, day_col=day_col, day_bounds=day_bounds
    )
    to_insert: list[tuple[Any, ...]] = []
    inserted = revised = unchanged = 0
    for row in rows:
        key = row[:key_len]
        val = row[key_len:]
        old = existing.get(key)
        if old is None:
            inserted += 1
            to_insert.append((*key, publication_id, *val))
            existing[key] = val
        elif old == val:
            unchanged += 1
        else:
            revised += 1
            to_insert.append((*key, publication_id, *val))
            existing[key] = val
    if to_insert:
        cols = [*key_cols, "publication_id", *val_cols]
        placeholders = ", ".join("?" for _ in cols)
        conn.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({placeholders})",
            to_insert,
        )
    return inserted, revised, unchanged


def upsert_product_pointer(
    conn: sqlite3.Connection,
    *,
    product_id: str,
    domain: str,
    purpose: str,
    definition: Mapping[str, Any],
    publication_id: int,
    pause_reason: str | None = None,
    enabled: bool = True,
) -> None:
    conn.execute(
        """
        INSERT INTO product_pointer (
            product_id, domain, purpose, definition_json, publication_id, pause_reason, enabled
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(product_id) DO UPDATE SET
            domain = excluded.domain,
            purpose = excluded.purpose,
            definition_json = excluded.definition_json,
            publication_id = excluded.publication_id,
            pause_reason = excluded.pause_reason,
            enabled = excluded.enabled
        """,
        (
            product_id,
            domain,
            purpose,
            canonical_json(dict(definition)),
            publication_id,
            pause_reason,
            1 if enabled else 0,
        ),
    )


def pause_product(path: str | Path, product_id: str, reason: str) -> None:
    if not reason or not reason.strip():
        raise ValueError("pause_reason must be nonempty")
    conn = connect_rw(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        updated = conn.execute(
            "UPDATE product_pointer SET pause_reason=?, enabled=0 WHERE product_id=?",
            (reason.strip(), product_id),
        ).rowcount
        if updated == 0:
            raise ValueError(f"Unknown product_id: {product_id}")
        conn.commit()
    finally:
        conn.close()


def _market_identity(value: Any) -> tuple[str, str] | None:
    """Parse explicit market-qualified security codes (e.g. 600519.SH / 600519.XSHG)."""
    parts = str(value).strip().upper().split(".")
    markets = {
        "SH": "XSHG",
        "XSHG": "XSHG",
        "SZ": "XSHE",
        "XSHE": "XSHE",
        "BJ": "XBSE",
        "XBSE": "XBSE",
    }
    if len(parts) != 2:
        return None
    if parts[1] in markets and parts[0].isdigit():
        return parts[0], markets[parts[1]]
    if parts[0] in markets and parts[1].isdigit():
        return parts[1], markets[parts[0]]
    return None


def _read_partition(path: Path, columns: list[str], predicate: Any = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read one Parquet partition with pre/post SHA-256 tamper/in-flight-write verification."""
    import pyarrow.dataset as ds

    before = path.stat()
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    dataset = ds.dataset(path, format="parquet")
    rows = dataset.to_table(columns=columns, filter=predicate).to_pylist()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"Partition changed during read: {path.name}")
    # Rehash catches replacement with preserved filesystem timestamps.
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Partition changed during read: {path.name}")
    return rows, {"sha256": digest, "schema": str(dataset.schema), "bytes": before.st_size}
