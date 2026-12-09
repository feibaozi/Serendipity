"""Persistence helpers for market source refresh and diagnostic history."""

from __future__ import annotations

from typing import Any
import json


def ensure_market_source_log_table(conn: Any | None = None) -> None:
    owns_conn = conn is None
    if conn is None:
        from db.connection import get_conn

        conn = get_conn()
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS market_source_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type VARCHAR(40) NOT NULL,
                status VARCHAR(20) NOT NULL,
                generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                active_source VARCHAR(80),
                active_source_tier VARCHAR(40),
                active_date DATE,
                active_quality VARCHAR(30),
                summary_json TEXT DEFAULT '{}',
                rows_json TEXT DEFAULT '[]',
                error_text TEXT DEFAULT ''
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_market_source_log_event ON market_source_log(event_type, generated_at)")
        if owns_conn:
            conn.commit()
    finally:
        if owns_conn:
            conn.close()


def record_market_source_log(event_type: str, payload: dict[str, Any], *, status: str | None = None, error_text: str = "") -> None:
    from db.connection import get_conn

    summary = payload.get("summary") or {}
    rows = payload.get("rows") or payload.get("attempts") or []
    if status is None:
        status = str(payload.get("status") or summary.get("status") or ("failed" if error_text else "success"))
    conn = get_conn()
    try:
        ensure_market_source_log_table(conn)
        conn.execute(
            """INSERT INTO market_source_log
               (event_type, status, active_source, active_source_tier, active_date, active_quality,
                summary_json, rows_json, error_text)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                event_type,
                status,
                summary.get("active_source") or payload.get("source") or "",
                summary.get("active_source_tier") or payload.get("source_tier") or "",
                summary.get("active_date") or payload.get("latest_date") or "",
                summary.get("active_quality") or payload.get("quality_status") or "",
                json.dumps(summary or payload, ensure_ascii=False, default=str),
                json.dumps(rows, ensure_ascii=False, default=str),
                str(error_text or payload.get("error") or "")[:500],
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_market_source_logs(event_type: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        ensure_market_source_log_table(conn)
        params: list[Any] = []
        sql = """SELECT id, event_type, status, generated_at, active_source, active_source_tier,
                        active_date, active_quality, summary_json, rows_json, error_text
                 FROM market_source_log"""
        if event_type:
            sql += " WHERE event_type=?"
            params.append(event_type)
        sql += " ORDER BY generated_at DESC, id DESC LIMIT ?"
        params.append(int(limit))
        rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
        for row in rows:
            for key, default in (("summary_json", {}), ("rows_json", [])):
                try:
                    row[key] = json.loads(row.get(key) or json.dumps(default))
                except Exception:
                    row[key] = default
        return rows
    finally:
        conn.close()
