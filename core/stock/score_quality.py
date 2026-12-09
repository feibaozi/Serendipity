"""Quality metadata helpers for stock five-dimension scores."""

from __future__ import annotations

import json
from typing import Any


QUALITY_COLUMNS = {
    "market_data_status": "VARCHAR(20) DEFAULT 'unknown'",
    "market_data_date": "DATE",
    "financial_data_status": "VARCHAR(20) DEFAULT 'unknown'",
    "financial_data_date": "DATE",
    "score_quality_flags": "TEXT DEFAULT '[]'",
}


def ensure_score_quality_columns(conn: Any) -> None:
    """Add score-quality columns when an older local DB has not migrated yet."""
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(stock_five_dim_score)").fetchall()}
    for name, ddl in QUALITY_COLUMNS.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE stock_five_dim_score ADD COLUMN {name} {ddl}")


def table_has_score_quality_columns(conn: Any) -> bool:
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(stock_five_dim_score)").fetchall()}
    return set(QUALITY_COLUMNS).issubset(columns)


def _row_to_dict(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def build_score_quality(conn: Any, stock_code: str, score_date: str, publish_date_used: str | None = None) -> dict[str, Any]:
    """Return quality metadata for one stock score row.

    Status values:
    - complete: exact same-date market row exists / financial row exists.
    - stale: only an older market or financial row is available.
    - missing: no supporting row exists.
    """
    code = str(stock_code or "").strip()
    as_of = str(score_date or "").strip()[:10]
    flags: list[str] = []

    market = _row_to_dict(
        conn.execute(
            "SELECT date FROM stock_daily WHERE stock_code=? AND date<=? ORDER BY date DESC LIMIT 1",
            (code, as_of),
        ).fetchone()
    )
    if not market:
        market_status = "missing"
        market_date = None
        flags.append("missing_market_data")
    else:
        market_date = str(market.get("date") or "")[:10]
        market_status = "complete" if market_date == as_of else "stale"
        if market_status == "stale":
            flags.append("stale_market_data")

    financial = None
    if publish_date_used:
        financial = _row_to_dict(
            conn.execute(
                "SELECT publish_date FROM financial_data WHERE stock_code=? AND publish_date=? LIMIT 1",
                (code, str(publish_date_used)[:10]),
            ).fetchone()
        )
    if financial is None:
        financial = _row_to_dict(
            conn.execute(
                "SELECT publish_date FROM financial_data WHERE stock_code=? AND publish_date<=? ORDER BY publish_date DESC, report_period DESC LIMIT 1",
                (code, as_of),
            ).fetchone()
        )
    if not financial:
        financial_status = "missing"
        financial_date = None
        flags.append("missing_financial_data")
    else:
        financial_date = str(financial.get("publish_date") or "")[:10]
        financial_status = "complete" if financial_date and financial_date <= as_of else "stale"
        if financial_status == "stale":
            flags.append("stale_financial_data")

    return {
        "market_data_status": market_status,
        "market_data_date": market_date,
        "financial_data_status": financial_status,
        "financial_data_date": financial_date,
        "score_quality_flags": json.dumps(flags, ensure_ascii=True),
    }


def score_quality_label(row: dict[str, Any]) -> tuple[str, list[str]]:
    """Convert stored quality metadata to a compact UI label and warnings."""
    market_status = str(row.get("market_data_status") or "unknown")
    financial_status = str(row.get("financial_data_status") or "unknown")
    flags_raw = row.get("score_quality_flags") or "[]"
    try:
        flags = [str(item) for item in json.loads(flags_raw)]
    except Exception:
        flags = []

    if market_status == "complete":
        label = "formal_score_market_complete"
    elif market_status == "stale":
        label = "formal_score_market_stale"
    elif market_status == "missing":
        label = "formal_score_market_missing"
    else:
        label = "formal_score_quality_unknown"

    warnings: list[str] = []
    if "missing_market_data" in flags:
        warnings.append("missing_market_data")
    if "stale_market_data" in flags:
        warnings.append("stale_market_data")
    if financial_status == "missing" or "missing_financial_data" in flags:
        warnings.append("missing_financial_data")
    return label, warnings
