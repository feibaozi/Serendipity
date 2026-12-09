"""Atomic publication of typed daily facts to an explicit SQLite database."""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import date
from pathlib import Path
from typing import Iterable, Mapping


VALUES = ("open", "high", "low", "close", "volume", "amount")
SCHEMA = """
CREATE TABLE IF NOT EXISTS daily_publication (
    id INTEGER PRIMARY KEY,
    batch_key TEXT NOT NULL UNIQUE,
    input_fingerprint TEXT NOT NULL,
    input_manifest TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    inserted INTEGER NOT NULL,
    revised INTEGER NOT NULL,
    unchanged INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS daily_revision (
    instrument_id TEXT NOT NULL,
    trade_day TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES daily_publication(id),
    open REAL, high REAL, low REAL, close REAL,
    volume REAL, amount REAL,
    PRIMARY KEY (instrument_id, trade_day, publication_id)
);
CREATE TABLE IF NOT EXISTS daily_pending (
    publication_id INTEGER PRIMARY KEY REFERENCES daily_publication(id),
    acknowledged_at TEXT
);
CREATE TABLE IF NOT EXISTS daily_product (
    product_id TEXT PRIMARY KEY,
    purpose TEXT NOT NULL,
    definition TEXT NOT NULL,
    publication_id INTEGER NOT NULL REFERENCES daily_publication(id),
    reference_path TEXT,
    reference_publication_id INTEGER,
    pause_reason TEXT,
    production_enabled INTEGER NOT NULL DEFAULT 0 CHECK (production_enabled IN (0,1)),
    CHECK ((reference_path IS NULL) = (reference_publication_id IS NULL))
);
CREATE VIEW IF NOT EXISTS daily_current AS
SELECT r.* FROM daily_revision r
WHERE r.publication_id = (
    SELECT MAX(v.publication_id) FROM daily_revision v
    WHERE v.instrument_id=r.instrument_id AND v.trade_day=r.trade_day
);
"""


def _connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize(path: str | Path) -> None:
    """Create the store at a caller-selected, existing parent directory."""
    conn = _connect(path)
    try:
        conn.executescript(SCHEMA)
    finally:
        conn.close()


def _normalize(records: Iterable[Mapping]) -> tuple[list[dict], int]:
    unique = {}
    duplicates = 0
    for record in records:
        instrument = record["instrument_id"]
        day = record["trade_day"]
        if not isinstance(instrument, str) or not instrument.strip():
            raise ValueError("instrument_id must be a nonempty string")
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError("trade_day must use YYYY-MM-DD")
        row = {"instrument_id": instrument, "trade_day": day}
        for field in VALUES:
            value = record[field]
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ValueError(f"{field} must be numeric or null")
                value = float(value)
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"{field} must be finite and nonnegative")
            row[field] = value
        key = (instrument, day)
        if key in unique:
            if unique[key] != row:
                raise ValueError(f"Conflicting input values for {instrument} {day}")
            duplicates += 1
        unique[key] = row
    return [unique[key] for key in sorted(unique)], duplicates


def import_daily(path: str | Path, records: Iterable[Mapping], *, batch_key: str,
                 input_manifest: Mapping | None = None, reference_publications: Mapping | None = None) -> dict:
    """Publish an explicitly ordered batch; callers must resolve source precedence.

    Input uses canonical security IDs, ISO trade days, unadjusted OHLC,
    volume in shares and amount in yuan. Omitted keys never delete old facts.
    Reusing a batch key with different canonical values is an error.
    """
    if not isinstance(batch_key, str) or not batch_key.strip():
        raise ValueError("batch_key must be a nonempty string")
    rows, duplicates = _normalize(records)
    if not rows:
        raise ValueError("An empty selection cannot publish a daily batch")
    fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"),
                                             allow_nan=False).encode()).hexdigest()
    manifest = json.dumps(input_manifest or {}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    conn = _connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute("SELECT * FROM daily_publication WHERE batch_key=?", (batch_key,)).fetchone()
        if previous:
            if previous["input_fingerprint"] != fingerprint or previous["input_manifest"] != manifest:
                raise ValueError("Batch key already published with different input")
            from .daily_products import advance_reference_products
            advance_reference_products(conn, reference_publications or {})
            conn.commit()
            return {**dict(previous), "reused": True, "duplicate_rows": duplicates}
        changed = []
        inserted = revised = unchanged = 0
        for row in rows:
            old = conn.execute("SELECT * FROM daily_current WHERE instrument_id=? AND trade_day=?",
                               (row["instrument_id"], row["trade_day"])).fetchone()
            if old and all(old[field] == row[field] for field in VALUES):
                unchanged += 1
            else:
                changed.append(row)
                if old:
                    revised += 1
                else:
                    inserted += 1
        cursor = conn.execute(
            "INSERT INTO daily_publication(batch_key,input_fingerprint,input_manifest,inserted,revised,unchanged) VALUES(?,?,?,?,?,?)",
            (batch_key, fingerprint, manifest, inserted, revised, unchanged),
        )
        publication_id = cursor.lastrowid
        conn.executemany(
            "INSERT INTO daily_revision(instrument_id,trade_day,publication_id,open,high,low,close,volume,amount) "
            "VALUES(:instrument_id,:trade_day,:publication_id,:open,:high,:low,:close,:volume,:amount)",
            [{**row, "publication_id": publication_id} for row in changed],
        )
        if changed:
            conn.execute("INSERT INTO daily_pending(publication_id) VALUES(?)", (publication_id,))
            from .daily_products import advance_daily_products
            advance_daily_products(conn, publication_id, changed)
        from .daily_products import advance_reference_products
        advance_reference_products(conn, reference_publications or {})
        result = dict(conn.execute("SELECT * FROM daily_publication WHERE id=?", (publication_id,)).fetchone())
        conn.commit()
        return {**result, "reused": False, "duplicate_rows": duplicates}
    finally:
        conn.close()


def read_pending(path: str | Path, *, limit: int = 100) -> list[dict]:
    """Read durable change notifications without claiming or executing work."""
    if type(limit) is not int or limit <= 0:
        raise ValueError("Pending limit must be a positive integer")
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN")
        pending = conn.execute(
            "SELECT p.publication_id,b.inserted,b.revised FROM daily_pending p "
            "JOIN daily_publication b ON b.id=p.publication_id "
            "WHERE p.acknowledged_at IS NULL ORDER BY p.publication_id LIMIT ?", (limit,)
        ).fetchall()
        result = []
        for item in pending:
            keys = conn.execute(
                "SELECT instrument_id,trade_day FROM daily_revision WHERE publication_id=? "
                "ORDER BY instrument_id,trade_day", (item["publication_id"],)
            ).fetchall()
            result.append({**dict(item), "changed_keys": [dict(key) for key in keys]})
        return result
    finally:
        conn.close()


def acknowledge_pending(path: str | Path, publication_id: int) -> bool:
    """Confirm handled changes; return whether this call first acknowledged them."""
    conn = _connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        found = conn.execute("SELECT acknowledged_at FROM daily_pending WHERE publication_id=?",
                             (publication_id,)).fetchone()
        if found is None:
            raise ValueError("Unknown pending publication")
        changed = found["acknowledged_at"] is None
        if changed:
            conn.execute("UPDATE daily_pending SET acknowledged_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') "
                         "WHERE publication_id=?", (publication_id,))
        conn.commit()
        return changed
    finally:
        conn.close()


def read_daily(path: str | Path, *, instrument_id: str, start: str, end: str,
               publication_id: int | None = None) -> list[dict]:
    """Read current values or reconstruct values visible at a publication."""
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN")
        if publication_id is None:
            publication_id = conn.execute("SELECT MAX(id) FROM daily_publication").fetchone()[0]
            if publication_id is None:
                return []
        if conn.execute("SELECT 1 FROM daily_publication WHERE id=?", (publication_id,)).fetchone() is None:
            raise ValueError("Unknown publication")
        rows = conn.execute(
            "SELECT r.* FROM daily_revision r WHERE r.instrument_id=? AND r.trade_day BETWEEN ? AND ? "
            "AND r.publication_id=(SELECT MAX(v.publication_id) FROM daily_revision v "
            "WHERE v.instrument_id=r.instrument_id AND v.trade_day=r.trade_day AND v.publication_id<=?) "
            "ORDER BY r.trade_day", (instrument_id, start, end, publication_id),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
