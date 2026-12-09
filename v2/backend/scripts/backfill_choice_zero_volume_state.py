"""Materialize Choice zero-volume observations as non-tradable history state.

This is a narrow historical repair for Choice members whose Tushare daily row
is absent.  A row is accepted only when Choice returns all OHLC fields and
explicitly reports zero volume and zero amount.  No price row is synthesized.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.data_sources.choice_excel_client import ChoiceExcelClient  # noqa: E402
from app.db.connection import get_conn, init_db  # noqa: E402

SOURCE_ID = "choice/excel-zero-volume-state"
DATA_VERSION = "choice_zero_volume_state_v1"
STRICT_STATUSES = ("passed", "verified")


def _choice_symbol(stock_code: str) -> str:
    code = str(stock_code).strip()
    if code.startswith("92"):
        return f"{code}.BJ"
    if code.startswith(("6", "68", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


def _candidate_pairs(conn: Any, start_date: str, end_date: str) -> list[tuple[str, str]]:
    rows = conn.execute(
        """
        SELECT DISTINCT m.stock_code, m.as_of_date
        FROM choice_sector_membership_v2 m
        JOIN trade_calendar_v2 t
          ON t.trade_date=m.as_of_date AND t.market='CN_A_SHARE' AND t.is_open=1
        LEFT JOIN stock_daily_v2 d
          ON d.trade_date=m.as_of_date AND d.stock_code=m.stock_code
         AND d.source_id='tushare/daily'
         AND LOWER(COALESCE(d.quality_status,'unknown')) IN (?,?)
        LEFT JOIN stock_basic_v2 b
          ON b.stock_code=m.stock_code AND b.source_id='tushare/stock_basic'
        LEFT JOIN stock_master_history_v2 h
          ON h.stock_code=m.stock_code AND h.as_of_date=m.as_of_date
         AND h.source_id IN ('tushare/history-state-materialized', ?)
        WHERE m.source_id='choice/sector' AND m.is_member=1
          AND m.as_of_date BETWEEN ? AND ?
          AND d.stock_code IS NULL
          AND (b.stock_code IS NULL OR
               (replace(COALESCE(b.list_date,''),'-','')='' OR
                replace(b.list_date,'-','') <= replace(m.as_of_date,'-','')) AND
               (replace(COALESCE(b.delist_date,''),'-','')='' OR
                replace(b.delist_date,'-','') > replace(m.as_of_date,'-','')))
          AND (h.stock_code IS NULL OR COALESCE(h.is_suspended,0)<>1)
        ORDER BY m.stock_code, m.as_of_date
        """,
        (*STRICT_STATUSES, SOURCE_ID, start_date, end_date),
    ).fetchall()
    return [(str(row[0]), str(row[1])) for row in rows]


def _is_zero_volume_observation(row: dict[str, Any]) -> bool:
    required = ("open", "high", "low", "close")
    if any(row.get(field) in (None, "") for field in required):
        return False
    try:
        return float(row.get("volume") or 0) == 0 and float(row.get("amount") or 0) == 0
    except (TypeError, ValueError):
        return False


def _normalize_date(value: Any) -> str:
    raw = str(value or "").replace("-", "").replace("/", "")
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return str(value or "").strip()[:10]


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair missing Choice member-day state from zero-volume evidence")
    parser.add_argument("--start", default="2024-09-02")
    parser.add_argument("--end", default="2026-09-07")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    init_db()
    conn = get_conn()
    try:
        pairs = _candidate_pairs(conn, args.start, args.end)
        by_code: dict[str, list[str]] = {}
        for code, trade_date in pairs:
            by_code.setdefault(code, []).append(trade_date)
        result: dict[str, Any] = {
            "start_date": args.start,
            "end_date": args.end,
            "candidate_pair_count": len(pairs),
            "candidate_code_count": len(by_code),
            "write_requested": bool(args.write),
            "source_id": SOURCE_ID,
            "accepted_pairs": [],
            "unresolved_pairs": [],
            "written_count": 0,
        }
        if not pairs:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        accepted: list[dict[str, Any]] = []
        with ChoiceExcelClient(timeout_seconds=30) as client:
            for code, dates in sorted(by_code.items()):
                frame = client.query_daily_ohlcv(_choice_symbol(code), dates)
                for row in frame.to_dict("records"):
                    item = {str(key): value for key, value in row.items()}
                    item["stock_code"] = code
                    item["trade_date"] = _normalize_date(item.get("trade_date"))
                    if _is_zero_volume_observation(item):
                        accepted.append(item)
                    else:
                        result["unresolved_pairs"].append({"stock_code": code, "trade_date": item.get("trade_date")})

        result["accepted_pairs"] = [
            {"stock_code": item["stock_code"], "trade_date": item["trade_date"]}
            for item in accepted
        ]
        if args.write:
            run_id = f"choice-zero-volume-state:{uuid.uuid4().hex}"
            fetched_at = datetime.now(timezone.utc).isoformat()
            for item in accepted:
                master = conn.execute(
                    "SELECT stock_name, list_date, delist_date FROM stock_basic_v2 "
                    "WHERE stock_code=? AND source_id='tushare/stock_basic' LIMIT 1",
                    (item["stock_code"],),
                ).fetchone()
                conn.execute(
                    """
                    INSERT INTO stock_master_history_v2
                    (stock_code, entity_id, as_of_date, canonical_name, list_status,
                     is_st, is_suspended, list_date, delist_date, source_id,
                     source_run_id, fetched_at, data_version, quality_status, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(stock_code, as_of_date, source_id) DO UPDATE SET
                        is_suspended=excluded.is_suspended,
                        source_run_id=excluded.source_run_id,
                        fetched_at=excluded.fetched_at,
                        data_version=excluded.data_version,
                        quality_status=excluded.quality_status,
                        raw_json=excluded.raw_json
                    """,
                    (
                        item["stock_code"],
                        f"stock:{item['stock_code']}",
                        item["trade_date"],
                        str(master["stock_name"] if master else ""),
                        "L",
                        0,
                        1,
                        master["list_date"] if master else None,
                        master["delist_date"] if master else None,
                        SOURCE_ID,
                        run_id,
                        fetched_at,
                        DATA_VERSION,
                        "verified",
                        json.dumps(
                            {
                                "evidence_type": "choice_zero_volume_observation",
                                "choice_symbol": _choice_symbol(item["stock_code"]),
                                "open": item.get("open"),
                                "high": item.get("high"),
                                "low": item.get("low"),
                                "close": item.get("close"),
                                "volume": item.get("volume"),
                                "amount": item.get("amount"),
                                "rule": "all OHLC present and volume=0 and amount=0; no price fact written",
                            },
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                    ),
                )
            conn.commit()
            result["written_count"] = len(accepted)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if not result["unresolved_pairs"] else 2
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
