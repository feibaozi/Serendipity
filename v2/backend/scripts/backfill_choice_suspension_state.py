"""Backfill point-in-time suspension evidence for Choice canonical materialization.

This is deliberately narrower than a full universe-state rebuild.  It only
promotes an existing historical state row when Tushare ``suspend_d`` contains
an explicit full-day suspension event and the verified local daily source has
no quote for the same stock/date pair.  It never creates a price row and never
uses a neighboring date as evidence.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_sources.tushare_client import query_tushare_df_paginated
from app.db.connection import get_conn, init_db
from app.market_universe.state import verify_stock_master_history_records


STATE_SOURCE_ID = "tushare/history-state-materialized"
STRICT_STATUSES = ("passed", "verified")


def _date(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return date.fromisoformat(raw[:10]).isoformat()


def _code(value: Any) -> str:
    match = re.search(r"(\d{6})", str(value or "").upper())
    if not match:
        raise ValueError(f"invalid stock code: {value!r}")
    return match.group(1)


def _load_local_evidence(
    conn: Any,
    pairs: list[tuple[str, str]],
) -> tuple[set[tuple[str, str]], dict[tuple[str, str], dict[str, Any]]]:
    """Join the event pairs in SQLite instead of generating thousands of ORs."""

    conn.execute(
        "CREATE TEMP TABLE choice_suspension_pairs "
        "(stock_code TEXT NOT NULL, as_of_date TEXT NOT NULL, "
        "PRIMARY KEY(stock_code, as_of_date))"
    )
    conn.executemany(
        "INSERT INTO choice_suspension_pairs(stock_code, as_of_date) VALUES (?, ?)",
        pairs,
    )
    quote_pairs = {
        (str(row["stock_code"]), str(row["trade_date"]))
        for row in conn.execute(
            """
            SELECT p.stock_code, p.as_of_date AS trade_date
            FROM choice_suspension_pairs p
            JOIN stock_daily_v2 d
              ON d.stock_code=p.stock_code AND d.trade_date=p.as_of_date
            WHERE d.source_id=?
              AND LOWER(COALESCE(d.quality_status,'unknown')) IN (?,?)
            """,
            ("tushare/daily", *STRICT_STATUSES),
        ).fetchall()
    }
    state_rows = {
        (str(row["stock_code"]), str(row["as_of_date"])): dict(row)
        for row in conn.execute(
            """
            SELECT h.stock_code, h.as_of_date, h.is_suspended, h.raw_json,
                   h.quality_status
            FROM choice_suspension_pairs p
            JOIN stock_master_history_v2 h
              ON h.stock_code=p.stock_code AND h.as_of_date=p.as_of_date
            WHERE h.source_id=?
            """,
            (STATE_SOURCE_ID,),
        ).fetchall()
    }
    conn.execute("DROP TABLE choice_suspension_pairs")
    return quote_pairs, state_rows


def _load_suspend_events(start_date: str, end_date: str) -> dict[tuple[str, str], list[dict[str, Any]]]:
    frame = query_tushare_df_paginated(
        "suspend_d",
        params={"start_date": start_date.replace("-", ""), "end_date": end_date.replace("-", "")},
        fields="ts_code,trade_date,suspend_timing,suspend_type",
        page_size=5000,
        max_pages=100,
        dedupe_keys=("ts_code", "trade_date", "suspend_type"),
        strict_complete=True,
    )
    events: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for raw in frame.to_dict("records"):
        event = {str(key): value for key, value in raw.items()}
        pair = (_code(event.get("ts_code")), _date(event.get("trade_date")))
        events[pair].append(event)
    return dict(events)


def run(*, start_date: str, end_date: str, write: bool) -> dict[str, Any]:
    start = _date(start_date)
    end = _date(end_date)
    if start > end:
        raise ValueError("start_date must not be later than end_date")

    init_db()
    events = _load_suspend_events(start, end)
    suspension_pairs = sorted(
        pair
        for pair, rows in events.items()
        if any(str(row.get("suspend_type") or "").strip().upper() == "S" for row in rows)
    )
    conn = get_conn()
    try:
        quote_pairs, state_rows = _load_local_evidence(conn, suspension_pairs)
        updates: list[tuple[int, str, str, str]] = []
        missing_state_count = 0
        quote_conflict_count = 0
        already_suspended_count = 0
        for pair in suspension_pairs:
            if pair in quote_pairs:
                quote_conflict_count += 1
                continue
            row = state_rows.get(pair)
            if row is None:
                missing_state_count += 1
                continue
            current = row.get("is_suspended")
            if current == 1:
                already_suspended_count += 1
                continue
            if current not in (None, ""):
                quote_conflict_count += 1
                continue
            evidence = {}
            try:
                evidence = json.loads(row.get("raw_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                evidence = {}
            if not isinstance(evidence, dict):
                evidence = {}
            raw_evidence = evidence.setdefault("raw_evidence", {})
            if not isinstance(raw_evidence, dict):
                raw_evidence = {}
                evidence["raw_evidence"] = raw_evidence
            event_types = {
                str(item.get("suspend_type") or "").strip().upper()
                for item in events[pair]
            }
            raw_evidence["suspension_source"] = (
                "suspend_d_conflict_no_daily_reference"
                if {"S", "R"}.issubset(event_types)
                else "suspend_d_plus_daily_absence"
            )
            raw_evidence["daily_quote_on_date"] = False
            raw_evidence["suspension_events_on_date"] = events[pair]
            updates.append((1, json.dumps(evidence, ensure_ascii=False, sort_keys=True), pair[0], pair[1]))

        if write and updates:
            conn.executemany(
                """
                UPDATE stock_master_history_v2
                SET is_suspended=?, raw_json=?
                WHERE stock_code=? AND as_of_date=? AND source_id=?
                """,
                [(*update, STATE_SOURCE_ID) for update in updates],
            )
            conn.commit()
    finally:
        conn.close()

    affected_dates = sorted({item[3] for item in updates})
    verification = None
    if write and affected_dates:
        verification = verify_stock_master_history_records(
            source_id=STATE_SOURCE_ID,
            as_of_dates=affected_dates,
            write=True,
        )
    return {
        "range": {"start_date": start, "end_date": end},
        "suspend_event_pair_count": len(suspension_pairs),
        "quote_conflict_count": quote_conflict_count,
        "already_suspended_count": already_suspended_count,
        "missing_state_count": missing_state_count,
        "candidate_update_count": len(updates),
        "affected_date_count": len(affected_dates),
        "write_requested": write,
        "verification": verification,
        "status": "complete",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default="2024-09-02")
    parser.add_argument("--end-date", default="2026-09-07")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(start_date=args.start_date, end_date=args.end_date, write=args.write), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
