from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from typing import Any, Optional

from app.db.connection import get_conn


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _hash_text(value: str) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def ensure_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    owns_connection = conn is None
    active_conn = conn or get_conn()
    try:
        active_conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS llm_task_run_v2 (
                task_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_type TEXT NOT NULL,
                domain_id TEXT,
                payload_hash TEXT NOT NULL,
                prompt_version TEXT NOT NULL DEFAULT 'legacy',
                schema_version TEXT NOT NULL DEFAULT 'legacy',
                model TEXT,
                key_slot TEXT,
                selection_reason TEXT,
                status TEXT NOT NULL DEFAULT 'queued',
                latency_ms INTEGER NOT NULL DEFAULT 0,
                error_category TEXT,
                error_text TEXT,
                output_text TEXT,
                output_json TEXT,
                input_hash TEXT,
                output_hash TEXT,
                cache_hit INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_llm_task_run_v2_cache
                ON llm_task_run_v2(task_type, domain_id, payload_hash, status, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_llm_task_run_v2_status
                ON llm_task_run_v2(task_type, status, created_at DESC);
            """
        )
        if owns_connection:
            active_conn.commit()
    finally:
        if owns_connection:
            active_conn.close()


def insert_run(
    task: Any,
    *,
    model: str,
    key_slot: str,
    status: str,
    selection_reason: str = "",
) -> int:
    conn = get_conn()
    try:
        ensure_schema(conn)
        payload_hash = task.payload_hash()
        cur = conn.execute(
            """
            INSERT INTO llm_task_run_v2
            (task_type, domain_id, payload_hash, prompt_version, schema_version,
             model, key_slot, selection_reason, status, input_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(task.task_type),
                task.domain_id,
                payload_hash,
                str(getattr(task, "prompt_version", "legacy") or "legacy"),
                str(getattr(task, "schema_version", "legacy") or "legacy"),
                model,
                key_slot,
                selection_reason,
                status,
                payload_hash,
                _utc_now(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def update_run(
    run_id: int,
    *,
    status: str,
    latency_ms: int = 0,
    error_text: str = "",
    output_text: Optional[str] = None,
    output_json: Optional[str] = None,
    error_category: str = "",
    cache_hit: Optional[bool] = None,
) -> None:
    conn = get_conn()
    try:
        ensure_schema(conn)
        assignments = [
            "status = ?",
            "latency_ms = ?",
            "error_category = ?",
            "error_text = ?",
            "output_text = ?",
            "output_json = ?",
            "output_hash = ?",
            "finished_at = ?",
        ]
        params: list[object] = [
            status,
            int(latency_ms or 0),
            error_category or None,
            str(error_text or "")[:2000] if status != "success" else str(error_text or "")[:2000],
            output_text,
            output_json,
            _hash_text(output_text) if output_text is not None else None,
            _utc_now(),
        ]
        if cache_hit is not None:
            assignments.append("cache_hit = ?")
            params.append(1 if cache_hit else 0)
        params.append(int(run_id))
        conn.execute(
            f"UPDATE llm_task_run_v2 SET {', '.join(assignments)} WHERE task_run_id = ?",
            tuple(params),
        )
        conn.commit()
    finally:
        conn.close()


def lookup_cached_result(task: Any, ttl_seconds: int) -> Optional[dict[str, object]]:
    if int(ttl_seconds or 0) <= 0:
        return None
    conn = get_conn()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT task_run_id, model, key_slot, selection_reason, latency_ms,
                   output_text, created_at
            FROM llm_task_run_v2
            WHERE task_type = ?
              AND COALESCE(domain_id, '') = COALESCE(?, '')
              AND payload_hash = ?
              AND prompt_version = ?
              AND schema_version = ?
              AND status = 'success'
              AND key_slot != 'router_cache'
              AND output_text IS NOT NULL
              AND TRIM(output_text) != ''
            ORDER BY task_run_id DESC
            LIMIT 1
            """,
            (
                str(task.task_type),
                task.domain_id,
                task.payload_hash(),
                str(getattr(task, "prompt_version", "legacy") or "legacy"),
                str(getattr(task, "schema_version", "legacy") or "legacy"),
            ),
        ).fetchone()
        if not row:
            return None
        created_at = datetime.fromisoformat(str(row["created_at"]))
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        age_seconds = int((datetime.now(timezone.utc) - created_at).total_seconds())
        if age_seconds > int(ttl_seconds):
            return None
        return {
            "run_id": int(row["task_run_id"]),
            "model": str(row["model"] or ""),
            "key_slot": str(row["key_slot"] or ""),
            "latency_ms": int(row["latency_ms"] or 0),
            "error_text": str(row["output_text"] or ""),
            "cache_age_sec": max(0, age_seconds),
            "selection_reason": str(row["selection_reason"] or ""),
        }
    finally:
        conn.close()


def has_attempt(task: Any) -> bool:
    """Return whether this exact V2 task payload has already been attempted.

    The payload hash is the existing durable identity for a task. Using it for
    the daily news pass avoids another ledger table while still distinguishing
    changed article text or a changed prompt/schema contract.
    """
    conn = get_conn()
    try:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT 1
            FROM llm_task_run_v2
            WHERE task_type = ?
              AND COALESCE(domain_id, '') = COALESCE(?, '')
              AND payload_hash = ?
              AND prompt_version = ?
              AND schema_version = ?
            LIMIT 1
            """,
            (
                str(task.task_type),
                task.domain_id,
                task.payload_hash(),
                str(getattr(task, "prompt_version", "legacy") or "legacy"),
                str(getattr(task, "schema_version", "legacy") or "legacy"),
            ),
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def list_runs(limit: int = 50, task_type: Optional[str] = None) -> list[dict[str, object]]:
    conn = get_conn()
    try:
        ensure_schema(conn)
        sql = "SELECT * FROM llm_task_run_v2 WHERE 1=1"
        params: list[object] = []
        if task_type:
            sql += " AND task_type = ?"
            params.append(task_type)
        sql += " ORDER BY task_run_id DESC LIMIT ?"
        params.append(max(1, int(limit)))
        return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]
    finally:
        conn.close()
