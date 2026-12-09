"""Persisted follow-up tasks for governance actions that need later backfill."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.domain.candidate_registry import _audit, _from_json, _to_json, ensure_governance_schema
from db.connection import get_conn


FOLLOWUP_STATUSES = {"pending", "completed", "waived"}


def register_followup_task(
    domain_id: str,
    entity_type: str,
    entity_key: str,
    task_type: str,
    title: str,
    *,
    status: str = "pending",
    details: Optional[Dict[str, Any]] = None,
    note: str = "",
) -> Dict[str, Any]:
    ensure_governance_schema()
    if status not in FOLLOWUP_STATUSES:
        raise ValueError(f"Unsupported follow-up status: {status}")
    conn = get_conn()
    try:
        existing = conn.execute(
            """SELECT * FROM governance_followup_task
               WHERE domain_id=? AND entity_type=? AND entity_key=? AND task_type=?""",
            (domain_id, entity_type, entity_key, task_type),
        ).fetchone()
        payload = _to_json(details or {})
        if existing:
            before = dict(existing)
            conn.execute(
                """UPDATE governance_followup_task
                   SET title=?, status=?, details_json=?, note=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (title, status, payload, note, existing["id"]),
            )
            row = conn.execute("SELECT * FROM governance_followup_task WHERE id=?", (existing["id"],)).fetchone()
            _audit(conn, "governance_followup_task", f"{domain_id}:{entity_type}:{entity_key}:{task_type}", domain_id, status, before, dict(row), note)
        else:
            conn.execute(
                """INSERT INTO governance_followup_task
                   (domain_id, entity_type, entity_key, task_type, title, status, details_json, note)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (domain_id, entity_type, entity_key, task_type, title, status, payload, note),
            )
            row = conn.execute(
                """SELECT * FROM governance_followup_task
                   WHERE domain_id=? AND entity_type=? AND entity_key=? AND task_type=?""",
                (domain_id, entity_type, entity_key, task_type),
            ).fetchone()
            _audit(conn, "governance_followup_task", f"{domain_id}:{entity_type}:{entity_key}:{task_type}", domain_id, "insert", None, dict(row), note)
        conn.commit()
        item = dict(row)
        item["details"] = _from_json(item.get("details_json"), {})
    finally:
        conn.close()
    return item


def list_followup_tasks(domain_id: str, statuses: Optional[List[str]] = None, limit: int = 20) -> List[Dict[str, Any]]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
        sql = "SELECT * FROM governance_followup_task WHERE domain_id=?"
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql += f" AND status IN ({placeholders})"
            params.extend(statuses)
        sql += " ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END, updated_at DESC, created_at DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["details"] = _from_json(item.get("details_json"), {})
            result.append(item)
        return result
    finally:
        conn.close()


def get_followup_summary(domain_id: str) -> Dict[str, Any]:
    ensure_governance_schema()
    conn = get_conn()
    try:
        rows = conn.execute(
            """SELECT status, COUNT(*) AS cnt
               FROM governance_followup_task
               WHERE domain_id=?
               GROUP BY status""",
            (domain_id,),
        ).fetchall()
        latest = conn.execute(
            """SELECT id, entity_type, entity_key, task_type, title, status, updated_at
               FROM governance_followup_task
               WHERE domain_id=?
               ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
                        updated_at DESC, created_at DESC
               LIMIT 1""",
            (domain_id,),
        ).fetchone()
        return {
            "counts": {row["status"]: int(row["cnt"]) for row in rows},
            "latest": dict(latest) if latest else None,
        }
    finally:
        conn.close()


def set_followup_task_status(task_id: int, status: str, note: str = "") -> Dict[str, Any]:
    ensure_governance_schema()
    if status not in FOLLOWUP_STATUSES:
        raise ValueError(f"Unsupported follow-up status: {status}")
    conn = get_conn()
    try:
        existing = conn.execute("SELECT * FROM governance_followup_task WHERE id=?", (task_id,)).fetchone()
        if existing is None:
            raise ValueError(f"Follow-up task not found: {task_id}")
        before = dict(existing)
        conn.execute(
            """UPDATE governance_followup_task
               SET status=?, note=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=?""",
            (status, note, task_id),
        )
        row = conn.execute("SELECT * FROM governance_followup_task WHERE id=?", (task_id,)).fetchone()
        _audit(
            conn,
            "governance_followup_task",
            f"{before.get('domain_id')}:{before.get('entity_type')}:{before.get('entity_key')}:{before.get('task_type')}",
            str(before.get("domain_id") or ""),
            status,
            before,
            dict(row),
            note,
        )
        conn.commit()
        item = dict(row)
        item["details"] = _from_json(item.get("details_json"), {})
    finally:
        conn.close()
    from core.domain.change_report import sync_latest_domain_change_report
    sync_latest_domain_change_report(str(item.get("domain_id") or ""))
    return item


def complete_followup_tasks(
    domain_id: str,
    *,
    task_type: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_keys: Optional[List[str]] = None,
    note: str = "",
) -> int:
    ensure_governance_schema()
    conn = get_conn()
    try:
        params: List[Any] = [domain_id]
        sql = "SELECT * FROM governance_followup_task WHERE domain_id=? AND status='pending'"
        if task_type:
            sql += " AND task_type=?"
            params.append(task_type)
        if entity_type:
            sql += " AND entity_type=?"
            params.append(entity_type)
        if entity_keys:
            placeholders = ",".join("?" for _ in entity_keys)
            sql += f" AND entity_key IN ({placeholders})"
            params.extend(entity_keys)
        rows = conn.execute(sql, params).fetchall()
        for row in rows:
            before = dict(row)
            conn.execute(
                """UPDATE governance_followup_task
                   SET status='completed', note=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (note, row["id"]),
            )
            updated = conn.execute("SELECT * FROM governance_followup_task WHERE id=?", (row["id"],)).fetchone()
            _audit(
                conn,
                "governance_followup_task",
                f"{before.get('domain_id')}:{before.get('entity_type')}:{before.get('entity_key')}:{before.get('task_type')}",
                domain_id,
                "completed",
                before,
                dict(updated),
                note,
            )
        conn.commit()
        completed = len(rows)
    finally:
        conn.close()
    from core.domain.change_report import sync_latest_domain_change_report
    sync_latest_domain_change_report(domain_id)
    return completed
