"""Materialize missing historical state rows needed by Choice canonical data.

The script repairs only stock/date pairs that are both Choice members and have
an explicit Tushare full-day suspension event, but no local historical state
row and no verified daily quote.  Source events are fetched with pagination;
daily quotes are read from the already verified local fact table.  It never
creates a price row or infers suspension from silence alone.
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
from app.market_universe.state_backfill import materialize_history_state


STATE_SOURCE_ID = "tushare/history-state-materialized"
START_DATE = "2024-09-02"
END_DATE = "2026-09-07"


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


def _fetch_source_events(start_date: str, end_date: str) -> dict[str, list[dict[str, Any]]]:
    specs = {
        "namechange": (
            "20160101",
            "ts_code,name,start_date,end_date,ann_date,change_reason",
            5000,
            ("ts_code", "start_date", "end_date"),
        ),
        "suspend_d": (
            start_date.replace("-", ""),
            "ts_code,trade_date,suspend_timing,suspend_type",
            5000,
            ("ts_code", "trade_date", "suspend_type"),
        ),
        "stock_st": (
            start_date.replace("-", ""),
            "ts_code,name,trade_date,type,type_name",
            1000,
            ("ts_code", "trade_date"),
        ),
    }
    result: dict[str, list[dict[str, Any]]] = {}
    for endpoint, (query_start, fields, page_size, dedupe_keys) in specs.items():
        frame = query_tushare_df_paginated(
            endpoint,
            params={"start_date": query_start, "end_date": end_date.replace("-", "")},
            fields=fields,
            page_size=page_size,
            max_pages=1000,
            dedupe_keys=dedupe_keys,
            strict_complete=True,
        )
        result[endpoint] = [dict(row) for row in frame.to_dict("records")]
    return result


def _load_missing_pairs(
    conn: Any,
    suspension_events: list[dict[str, Any]],
) -> list[tuple[str, str]]:
    pairs = sorted(
        {
            (_code(row.get("ts_code")), _date(row.get("trade_date")))
            for row in suspension_events
            if str(row.get("suspend_type") or "").strip().upper() == "S"
        }
    )
    conn.execute(
        "CREATE TEMP TABLE choice_state_candidate_pairs "
        "(stock_code TEXT NOT NULL, as_of_date TEXT NOT NULL, "
        "PRIMARY KEY(stock_code, as_of_date))"
    )
    conn.executemany(
        "INSERT INTO choice_state_candidate_pairs(stock_code, as_of_date) VALUES (?, ?)",
        pairs,
    )
    rows = conn.execute(
        """
        SELECT p.stock_code, p.as_of_date
        FROM choice_state_candidate_pairs p
        JOIN choice_sector_membership_v2 m
          ON m.stock_code=p.stock_code AND m.as_of_date=p.as_of_date
        LEFT JOIN stock_daily_v2 d
          ON d.stock_code=p.stock_code AND d.trade_date=p.as_of_date
         AND d.source_id='tushare/daily'
         AND LOWER(COALESCE(d.quality_status,'unknown')) IN ('passed','verified')
        LEFT JOIN stock_master_history_v2 h
          ON h.stock_code=p.stock_code AND h.as_of_date=p.as_of_date
         AND h.source_id=?
        LEFT JOIN stock_basic_v2 b
          ON b.stock_code=p.stock_code AND b.source_id='tushare/stock_basic'
         AND LOWER(COALESCE(b.quality_status,'unknown')) IN ('passed','verified')
        WHERE m.source_id='choice/sector' AND m.is_member=1
          AND m.quality_status IN ('passed','verified','partial')
          AND d.stock_code IS NULL
          AND h.stock_code IS NULL
          AND (b.stock_code IS NULL OR b.list_date IS NULL OR b.list_date<=p.as_of_date)
          AND (b.stock_code IS NULL OR b.delist_date IS NULL OR b.delist_date>p.as_of_date)
        GROUP BY p.stock_code, p.as_of_date
        ORDER BY p.as_of_date, p.stock_code
        """,
        (STATE_SOURCE_ID,),
    ).fetchall()
    conn.execute("DROP TABLE choice_state_candidate_pairs")
    return [(str(row["stock_code"]), str(row["as_of_date"])) for row in rows]


def _load_master_rows(conn: Any, stock_codes: set[str]) -> list[dict[str, Any]]:
    if not stock_codes:
        return []
    placeholders = ",".join("?" for _ in stock_codes)
    rows = conn.execute(
        f"""
        SELECT stock_code, stock_name, ts_code, exchange, list_status,
               list_date, delist_date
        FROM stock_basic_v2
        WHERE source_id='tushare/stock_basic'
          AND LOWER(COALESCE(quality_status,'unknown')) IN ('passed','verified')
          AND stock_code IN ({placeholders})
        """,
        tuple(sorted(stock_codes)),
    ).fetchall()
    return [
        {
            "stock_code": str(row["stock_code"]),
            "ts_code": row["ts_code"],
            "canonical_name": row["stock_name"],
            "exchange": row["exchange"],
            "list_status": row["list_status"],
            "list_date": row["list_date"],
            "delist_date": row["delist_date"],
        }
        for row in rows
    ]


def _local_daily_by_date(conn: Any, pairs: list[tuple[str, str]]) -> dict[str, list[dict[str, Any]]]:
    if not pairs:
        return {}
    conn.execute(
        "CREATE TEMP TABLE choice_state_daily_pairs "
        "(stock_code TEXT NOT NULL, trade_date TEXT NOT NULL, "
        "PRIMARY KEY(stock_code, trade_date))"
    )
    conn.executemany(
        "INSERT INTO choice_state_daily_pairs(stock_code, trade_date) VALUES (?, ?)",
        pairs,
    )
    rows = conn.execute(
        """
        SELECT d.stock_code, d.trade_date, d.close, d.volume AS vol,
               d.amount
        FROM choice_state_daily_pairs p
        JOIN stock_daily_v2 d
          ON d.stock_code=p.stock_code AND d.trade_date=p.trade_date
        WHERE d.source_id='tushare/daily'
          AND LOWER(COALESCE(d.quality_status,'unknown')) IN ('passed','verified')
        """
    ).fetchall()
    conn.execute("DROP TABLE choice_state_daily_pairs")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row["trade_date"])].append(
            {
                "ts_code": str(row["stock_code"]),
                "trade_date": str(row["trade_date"]).replace("-", ""),
                "close": row["close"],
                "vol": row["vol"],
                "amount": row["amount"],
            }
        )
    return dict(grouped)


def run(*, start_date: str, end_date: str, write: bool) -> dict[str, Any]:
    init_db()
    events = _fetch_source_events(start_date, end_date)
    conn = get_conn()
    try:
        pairs = _load_missing_pairs(conn, events["suspend_d"])
        masters = _load_master_rows(conn, {code for code, _ in pairs})
        daily_by_date = _local_daily_by_date(conn, pairs)
    finally:
        conn.close()

    event_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for endpoint in ("suspend_d", "stock_st"):
        for row in events[endpoint]:
            raw_date = row.get("trade_date")
            if raw_date:
                event_by_date[f"{endpoint}:{_date(raw_date)}"].append(row)
    names = events["namechange"]
    affected_dates = sorted({as_of_date for _, as_of_date in pairs})
    pair_set = set(pairs)
    master_codes = {str(row["stock_code"]) for row in masters}
    missing_master_codes = sorted({code for code, _ in pairs} - master_codes)
    source_cache: dict[str, list[dict[str, Any]]] = {}
    counters = {
        "record_count": 0,
        "strict_date_count": 0,
        "partial_date_count": 0,
        "failed_date_count": 0,
    }
    failed_dates: list[str] = []

    def reader(endpoint: str, params: dict[str, Any], fields: str) -> list[dict[str, Any]]:
        if endpoint == "namechange":
            return names
        requested_date = _date(params.get("trade_date") or params.get("start_date"))
        if endpoint == "suspend_d":
            return event_by_date.get(f"suspend_d:{requested_date}", [])
        if endpoint == "stock_st":
            return event_by_date.get(f"stock_st:{requested_date}", [])
        if endpoint == "daily":
            return daily_by_date.get(requested_date, [])
        raise ValueError(f"unsupported reader endpoint: {endpoint}")

    for as_of_date in affected_dates:
        selected_pairs = {pair for pair in pair_set if pair[1] == as_of_date}
        selected_codes = {code for code, _ in selected_pairs}
        selected_masters = [row for row in masters if row["stock_code"] in selected_codes]
        run_id = f"choice-state-repair:{start_date}:{end_date}:{as_of_date}"
        materialized = materialize_history_state(
            as_of_date=as_of_date,
            master_rows=selected_masters,
            reader=reader,
            write=write,
            source_run_id=run_id,
            source_cache=source_cache,
        )
        verification = None
        if write:
            verification = verify_stock_master_history_records(
                source_id=STATE_SOURCE_ID,
                source_run_id=run_id,
                as_of_dates=[as_of_date],
                write=True,
            )
        counters["record_count"] += int(materialized.get("record_count") or 0)
        if write and verification is not None:
            if verification.get("strict_ready"):
                counters["strict_date_count"] += 1
            else:
                counters["partial_date_count"] += 1
                failed_dates.append(as_of_date)

    return {
        "range": {"start_date": start_date, "end_date": end_date},
        "suspend_event_count": len(events["suspend_d"]),
        "stock_st_event_count": len(events["stock_st"]),
        "namechange_event_count": len(events["namechange"]),
        "candidate_pair_count": len(pairs),
        "candidate_code_count": len({code for code, _ in pairs}),
        "affected_date_count": len(affected_dates),
        "missing_master_codes": missing_master_codes,
        "write_requested": write,
        "record_count": counters["record_count"],
        "strict_date_count": counters["strict_date_count"],
        "partial_date_count": counters["partial_date_count"],
        "failed_dates": failed_dates,
        "status": "complete",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", default=START_DATE)
    parser.add_argument("--end-date", default=END_DATE)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(start_date=args.start_date, end_date=args.end_date, write=args.write), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
