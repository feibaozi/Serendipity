from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, init_db


CHANGE_SET_STATUSES = {"previewed", "accepted", "rejected", "conflicted", "expired"}
DECISION_STATUSES = {"accepted", "rejected"}
TERMINAL_STATUSES = {"accepted", "rejected", "expired"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _status(value: Any) -> str:
    normalized = str(value or "").strip()
    if normalized not in CHANGE_SET_STATUSES:
        raise ValueError(f"unsupported knowledge change-set status: {normalized}")
    return normalized


def _summary(row: Any, scope: Any | None = None) -> dict[str, Any]:
    relation_ids = [str(row["relation_id"])] if str(row["relation_id"] or "").strip() else []
    evidence_ids = [str(row["evidence_id"])] if str(row["evidence_id"] or "").strip() else []
    scope_type = "relation"
    if scope is not None:
        scope_type = str(scope["scope_type"] or "relation")
        try:
            relation_ids = [str(value) for value in json.loads(scope["relation_ids_json"] or "[]") if str(value).strip()]
        except (TypeError, ValueError, json.JSONDecodeError):
            relation_ids = []
        try:
            evidence_ids = [str(value) for value in json.loads(scope["evidence_ids_json"] or "[]") if str(value).strip()]
        except (TypeError, ValueError, json.JSONDecodeError):
            evidence_ids = []
    if not relation_ids and str(row["relation_id"] or "").strip():
        relation_ids = [str(row["relation_id"])]
    if not evidence_ids and str(row["evidence_id"] or "").strip():
        evidence_ids = [str(row["evidence_id"])]
    return {
        "change_set_id": row["change_set_id"],
        "relation_id": row["relation_id"],
        "evidence_id": row["evidence_id"],
        "vault_path": row["vault_path"],
        "as_of": row["as_of"],
        "status": row["status"],
        "base_fingerprint": row["base_fingerprint"],
        "operation_count": int(row["operation_count"] or 0),
        "manifest_path": row["manifest_path"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "decided_at": row["decided_at"],
        "scope_type": scope_type,
        "source_kind": ("navigation_research" if str(row["relation_id"]).startswith("navresearch_") else
                        "market_driver_impact" if str(row["relation_id"]).startswith("driver_reading_") else
                        "standard_text_relation" if str(row["relation_id"]).startswith("stdrel_") else "evidence_relation"),
        "relation_ids": relation_ids,
        "evidence_ids": evidence_ids,
        "relation_count": len(relation_ids),
        "evidence_count": len(evidence_ids),
    }


def _scope_row(conn: Any, change_set_id: str) -> Any | None:
    return conn.execute(
        "SELECT scope_type, relation_ids_json, evidence_ids_json "
        "FROM knowledge_change_scope_v2 WHERE change_set_id=?",
        (str(change_set_id),),
    ).fetchone()


def _id_list(values: Any, fallback: Any = None) -> list[str]:
    items = values if isinstance(values, list) else ([fallback] if fallback else [])
    result: list[str] = []
    for value in items:
        normalized = str(value or "").strip()
        if normalized and normalized not in result:
            result.append(normalized)
    return result


def get_knowledge_change_set(change_set_id: str, *, include_operations: bool = False) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM knowledge_change_set_v2 WHERE change_set_id=?",
            (str(change_set_id or "").strip(),),
        ).fetchone()
        if row is None:
            return None
        result = _summary(row, _scope_row(conn, str(change_set_id)))
        if include_operations:
            result["operations"] = [
                dict(operation)
                for operation in conn.execute(
                    """
                    SELECT operation_id, operation_type, action, path,
                           base_sha256, proposed_sha256, decision
                    FROM knowledge_change_operation_v2
                    WHERE change_set_id=?
                    ORDER BY operation_id
                    """,
                    (str(change_set_id),),
                ).fetchall()
            ]
        return result
    finally:
        conn.close()


def register_knowledge_change_set(result: dict[str, Any], vault_path: str) -> dict[str, Any] | None:
    """Persist one preview's workflow metadata without storing generated Markdown."""

    change_set_id = str(result.get("change_set_id") or "").strip()
    operations = list(result.get("operations") or [])
    if not change_set_id or not operations:
        return None
    status = _status(result.get("status"))
    if status not in {"previewed", "conflicted"}:
        raise ValueError("only previewed or conflicted previews can be registered")

    now = _now()
    init_db()
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT status FROM knowledge_change_set_v2 WHERE change_set_id=?",
            (change_set_id,),
        ).fetchone()
        from app.knowledge.vault_guard import assert_not_personal_vault_path

        normalized_vault_path = str(assert_not_personal_vault_path(vault_path).resolve())
        if existing is not None and str(existing["status"]) in TERMINAL_STATUSES:
            conn.execute(
                """
                UPDATE knowledge_change_set_v2
                SET vault_path=?, updated_at=?
                WHERE change_set_id=?
                """,
                (normalized_vault_path, now, change_set_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO knowledge_change_set_v2
                (change_set_id, relation_id, evidence_id, vault_path, as_of, status,
                 base_fingerprint, operation_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(change_set_id) DO UPDATE SET
                    relation_id=excluded.relation_id,
                    evidence_id=excluded.evidence_id,
                    vault_path=excluded.vault_path,
                    as_of=excluded.as_of,
                    status=excluded.status,
                    base_fingerprint=excluded.base_fingerprint,
                    operation_count=excluded.operation_count,
                    updated_at=excluded.updated_at
                """,
                (
                    change_set_id,
                    str(result.get("relation_id") or ""),
                    result.get("evidence_id"),
                    normalized_vault_path,
                    result.get("as_of"),
                    status,
                    str(result.get("base_fingerprint") or change_set_id),
                    len(operations),
                    now,
                    now,
                ),
            )
            conn.execute(
                "DELETE FROM knowledge_change_operation_v2 WHERE change_set_id=?",
                (change_set_id,),
            )
            conn.executemany(
                """
                INSERT INTO knowledge_change_operation_v2
                (change_set_id, operation_id, operation_type, action, path,
                 base_sha256, proposed_sha256, decision)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        change_set_id,
                        str(operation.get("operation_id") or ""),
                        str(operation.get("operation_type") or ""),
                        str(operation.get("action") or ""),
                        str(operation.get("path") or ""),
                        operation.get("base_sha256"),
                        operation.get("proposed_sha256"),
                        "conflicted" if operation.get("action") == "conflict" else "pending",
                    )
                    for operation in operations
                ],
            )
            relation_ids = _id_list(result.get("relation_ids"), result.get("relation_id"))
            evidence_ids = _id_list(result.get("evidence_ids"), result.get("evidence_id"))
            scope_type = str(result.get("scope_type") or ("relation_batch" if len(relation_ids) > 1 else "relation"))
            if scope_type not in {"relation", "relation_batch"}:
                raise ValueError("unsupported knowledge change-set scope type")
            conn.execute(
                """
                INSERT INTO knowledge_change_scope_v2
                (change_set_id, scope_type, relation_ids_json, evidence_ids_json)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(change_set_id) DO UPDATE SET
                    scope_type=excluded.scope_type,
                    relation_ids_json=excluded.relation_ids_json,
                    evidence_ids_json=excluded.evidence_ids_json
                """,
                (
                    change_set_id,
                    scope_type,
                    json.dumps(relation_ids, ensure_ascii=False, sort_keys=True),
                    json.dumps(evidence_ids, ensure_ascii=False, sort_keys=True),
                ),
            )
        conn.commit()
    finally:
        conn.close()
    return get_knowledge_change_set(change_set_id)


def mark_knowledge_change_set_expired(change_set_id: str) -> bool:
    init_db()
    conn = get_conn()
    try:
        cursor = conn.execute(
            """
            UPDATE knowledge_change_set_v2
            SET status='expired', updated_at=?
            WHERE change_set_id=? AND status IN ('previewed', 'conflicted')
            """,
            (_now(), str(change_set_id or "").strip()),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def decide_knowledge_change_set(
    change_set_id: str,
    *,
    status: str,
    manifest_path: str | None,
) -> dict[str, Any]:
    decision_status = _status(status)
    if decision_status not in DECISION_STATUSES:
        raise ValueError("knowledge change-set decision must be accepted or rejected")
    now = _now()
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT status FROM knowledge_change_set_v2 WHERE change_set_id=?",
            (str(change_set_id or "").strip(),),
        ).fetchone()
        if row is None:
            raise ValueError(f"knowledge change-set does not exist: {change_set_id}")
        if str(row["status"]) not in {"previewed", "conflicted"}:
            raise ValueError(f"knowledge change-set is not pending: {change_set_id}")
        if decision_status == "accepted":
            conn.execute(
                """
                UPDATE knowledge_change_operation_v2
                SET decision=CASE
                    WHEN action IN ('unchanged', 'link_present') THEN 'unchanged'
                    ELSE 'accepted'
                END
                WHERE change_set_id=?
                """,
                (str(change_set_id),),
            )
        else:
            conn.execute(
                "UPDATE knowledge_change_operation_v2 SET decision='rejected' WHERE change_set_id=?",
                (str(change_set_id),),
            )
        conn.execute(
            """
            UPDATE knowledge_change_set_v2
            SET status=?, manifest_path=?, updated_at=?, decided_at=?
            WHERE change_set_id=?
            """,
            (decision_status, manifest_path, now, now, str(change_set_id)),
        )
        conn.commit()
    finally:
        conn.close()
    return get_knowledge_change_set(change_set_id, include_operations=True) or {}


def list_knowledge_change_sets(
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    if status:
        status = _status(status)
    safe_limit = max(1, min(int(limit), 200))
    safe_offset = max(0, min(int(offset), 100000))
    init_db()
    conn = get_conn()
    try:
        where = " WHERE status=?" if status else ""
        params: tuple[Any, ...] = (status,) if status else ()
        total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM knowledge_change_set_v2{where}",
                params,
            ).fetchone()[0]
        )
        rows = conn.execute(
            f"""
            SELECT * FROM knowledge_change_set_v2{where}
            ORDER BY updated_at DESC, change_set_id
            LIMIT ? OFFSET ?
            """,
            (*params, safe_limit, safe_offset),
        ).fetchall()
        return {
            "items": [_summary(row, _scope_row(conn, str(row["change_set_id"]))) for row in rows],
            "total": total,
            "limit": safe_limit,
            "offset": safe_offset,
        }
    finally:
        conn.close()


__all__ = [
    "decide_knowledge_change_set",
    "get_knowledge_change_set",
    "list_knowledge_change_sets",
    "mark_knowledge_change_set_expired",
    "register_knowledge_change_set",
]
