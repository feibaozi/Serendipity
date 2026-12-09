from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


def _json_dump(value: Any, default: Any) -> str:
    return json.dumps(value if value is not None else default, ensure_ascii=False, sort_keys=True, default=str)


def _json_load(value: str | None, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
        return parsed
    except (TypeError, json.JSONDecodeError):
        return default


def _snapshot_at(value: Any) -> str:
    raw = str(value or "").strip()
    return raw or datetime.now(timezone.utc).isoformat()


def _snapshot_id(trade_date: str, snapshot_type: str) -> str:
    raw = f"market_snapshot:{trade_date}:{snapshot_type}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sector_source_id(source_summary: Any) -> str | None:
    for source in source_summary if isinstance(source_summary, list) else []:
        if not isinstance(source, dict) or source.get("label") != "sector_daily":
            continue
        value = str(source.get("sector_source_id") or "").strip()
        return value or None
    return None


def _decode_snapshot_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    for field, default in (
        ("market_breadth_json", {}),
        ("sector_leaders_json", []),
        ("watch_quotes_json", []),
        ("source_summary_json", []),
        ("quality_flags_json", []),
        ("evidence_refs_json", []),
    ):
        item[field.removesuffix("_json")] = _json_load(item.pop(field), default)
    item["sector_source_id"] = _sector_source_id(item.get("source_summary"))
    return item


def normalize_market_snapshot(
    snapshot: dict[str, Any],
    *,
    snapshot_type: str = "close",
    evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        raise ValueError("market snapshot must be an object")
    snapshot_at = _snapshot_at(snapshot.get("snapshot_at"))
    trade_date = snapshot_at[:10]
    if len(trade_date) != 10:
        raise ValueError("market snapshot has invalid snapshot_at")
    return {
        "snapshot_id": _snapshot_id(trade_date, snapshot_type),
        "snapshot_at": snapshot_at,
        "trade_date": trade_date,
        "snapshot_type": snapshot_type,
        "market_status": str(snapshot.get("status") or "unknown"),
        "market_breadth_json": _json_dump(snapshot.get("market_breadth"), {}),
        "sector_leaders_json": _json_dump(snapshot.get("sector_leaders"), []),
        "watch_quotes_json": _json_dump(snapshot.get("watch_quotes"), []),
        "source_summary_json": _json_dump(snapshot.get("source_summary"), []),
        "quality_flags_json": _json_dump(snapshot.get("quality_flags"), []),
        "evidence_refs_json": _json_dump(evidence_refs, []),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def upsert_market_snapshot(
    snapshot: dict[str, Any],
    *,
    snapshot_type: str = "close",
    evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    row = normalize_market_snapshot(snapshot, snapshot_type=snapshot_type, evidence_refs=evidence_refs)
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json, created_at)
            VALUES
            (:snapshot_id, :snapshot_at, :trade_date, :snapshot_type, :market_status,
             :market_breadth_json, :sector_leaders_json, :watch_quotes_json,
             :source_summary_json, :quality_flags_json, :evidence_refs_json, :created_at)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                snapshot_at=excluded.snapshot_at,
                market_status=excluded.market_status,
                market_breadth_json=excluded.market_breadth_json,
                sector_leaders_json=excluded.sector_leaders_json,
                watch_quotes_json=excluded.watch_quotes_json,
                source_summary_json=excluded.source_summary_json,
                quality_flags_json=excluded.quality_flags_json,
                evidence_refs_json=excluded.evidence_refs_json,
                created_at=excluded.created_at
            """,
            row,
        )
        conn.commit()
        saved = conn.execute(
            "SELECT * FROM market_snapshot_daily_v2 WHERE snapshot_id=?",
            (row["snapshot_id"],),
        ).fetchone()
    finally:
        conn.close()
    return _decode_snapshot_row(saved)


def list_market_snapshots(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    snapshot_type: str | None = None,
    limit: int = 90,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if start_date:
        clauses.append("trade_date>=?")
        params.append(start_date[:10])
    if end_date:
        clauses.append("trade_date<=?")
        params.append(end_date[:10])
    if snapshot_type:
        clauses.append("snapshot_type=?")
        params.append(snapshot_type)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 3650)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM market_snapshot_daily_v2{where} "
            "ORDER BY trade_date DESC, snapshot_type LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    return [_decode_snapshot_row(row) for row in rows]


def get_market_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   COUNT(DISTINCT snapshot_type) AS snapshot_type_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(created_at) AS latest_created_at,
                   SUM(CASE WHEN market_status='passed' THEN 0 ELSE 1 END) AS non_passed_count
            FROM market_snapshot_daily_v2
            """
        ).fetchone()
        evidence_rows = conn.execute(
            "SELECT source_summary_json, quality_flags_json, evidence_refs_json FROM market_snapshot_daily_v2"
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    row_count = result.get("row_count") or 0
    result["non_passed_rate"] = round((result.get("non_passed_count") or 0) / row_count * 100, 4) if row_count else 0
    source_stats: dict[str, dict[str, Any]] = {}
    quality_flags: set[str] = set()
    evidence_ref_count = 0
    for row in evidence_rows:
        for ref in _json_load(row["evidence_refs_json"], []):
            if ref:
                evidence_ref_count += 1
        quality_flags.update(str(flag) for flag in _json_load(row["quality_flags_json"], []) if flag)
        for source in _json_load(row["source_summary_json"], []):
            if not isinstance(source, dict):
                continue
            source_id = str(source.get("source_id") or "").strip()
            if not source_id:
                continue
            item = source_stats.setdefault(source_id, {"source_id": source_id, "row_count": 0, "quality_flags": set()})
            item["row_count"] += 1
            item["quality_flags"].update(str(flag) for flag in source.get("quality_flags") or [] if flag)
    result["source_count"] = len(source_stats)
    result["source_ids"] = sorted(source_stats)
    result["sources"] = [
        {
            "source_id": source_id,
            "row_count": int(source_stats[source_id]["row_count"]),
            "quality_flags": sorted(source_stats[source_id]["quality_flags"]),
        }
        for source_id in sorted(source_stats)
    ]
    result["quality_flags"] = sorted(quality_flags)
    result["evidence_ref_count"] = evidence_ref_count
    return result
