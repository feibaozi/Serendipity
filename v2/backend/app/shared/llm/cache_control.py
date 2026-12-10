from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable, Optional

from app.db.connection import get_conn

RUNTIME_STATE_SCOPE_ROUTING = "llm_routing_config"


def _has_table(conn, name: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
    )


def ensure_llm_cache_control_schema() -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS llm_runtime_state (
                scope VARCHAR(80) PRIMARY KEY,
                signature VARCHAR(120) NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def invalidate_llm_task_cache(
    *,
    domain_id: Optional[str] = None,
    task_types: Optional[Iterable[str]] = None,
    reason: str = "manual",
) -> int:
    ensure_llm_cache_control_schema()
    conn = get_conn()
    try:
        if not _has_table(conn, "llm_task_run"):
            return 0
        sql = "UPDATE llm_task_run SET status='invalidated' WHERE status='success'"
        params: list[object] = []
        if domain_id is not None:
            sql += " AND COALESCE(domain_id, '') = COALESCE(?, '')"
            params.append(domain_id)
        if task_types:
            task_list = [str(item) for item in task_types if str(item).strip()]
            if task_list:
                placeholders = ",".join("?" for _ in task_list)
                sql += f" AND task_type IN ({placeholders})"
                params.extend(task_list)
        cur = conn.execute(sql, tuple(params))
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def invalidate_empty_cached_success_rows(*, task_types: Optional[Iterable[str]] = None, reason: str = "empty_cache_payload") -> int:
    ensure_llm_cache_control_schema()
    conn = get_conn()
    try:
        if not _has_table(conn, "llm_task_run"):
            return 0
        sql = "UPDATE llm_task_run SET status='invalidated' WHERE status='success' AND error_text='cache_store:'"
        params: list[object] = []
        if task_types:
            task_list = [str(item) for item in task_types if str(item).strip()]
            if task_list:
                placeholders = ",".join("?" for _ in task_list)
                sql += f" AND task_type IN ({placeholders})"
                params.extend(task_list)
        cur = conn.execute(sql, tuple(params))
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def _hash_file(path: str | Path) -> str:
    file_path = Path(path)
    if not file_path.exists():
        return "missing"
    return hashlib.sha256(file_path.read_bytes()).hexdigest()


def reconcile_llm_routing_cache_signature(config_path: str | Path) -> dict[str, object]:
    ensure_llm_cache_control_schema()
    signature = _hash_file(config_path)
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT signature FROM llm_runtime_state WHERE scope=?",
            (RUNTIME_STATE_SCOPE_ROUTING,),
        ).fetchone()
        previous = str(row["signature"]) if row else ""
        invalidated = 0
        changed = bool(previous and previous != signature)
        if changed:
            invalidated = invalidate_llm_task_cache(reason="llm_routing_config_changed")
        conn.execute(
            """
            INSERT INTO llm_runtime_state(scope, signature, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(scope) DO UPDATE SET
                signature=excluded.signature,
                updated_at=CURRENT_TIMESTAMP
            """,
            (RUNTIME_STATE_SCOPE_ROUTING, signature),
        )
        conn.commit()
        return {
            "scope": RUNTIME_STATE_SCOPE_ROUTING,
            "signature": signature,
            "previous_signature": previous,
            "changed": changed,
            "invalidated": invalidated,
        }
    finally:
        conn.close()
