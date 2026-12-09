from __future__ import annotations

import hashlib
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, init_db
from app.knowledge.change_set_repository import get_knowledge_change_set


WRITE_ACTIONS = {"create", "create_page_link", "propose_page_link", "append", "update"}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _vault_root(vault_path: str) -> Path:
    from app.knowledge.vault_guard import assert_managed_vault_path

    return assert_managed_vault_path(_text(vault_path))


def _safe_target(root: Path, relative_path: str) -> Path:
    target = (root / str(relative_path)).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("page path escapes vault_path") from exc
    return target


def _read_target(root: Path, relative_path: str) -> tuple[str, str | None]:
    target = _safe_target(root, relative_path)
    if not target.is_file():
        return "", None
    content = target.read_text(encoding="utf-8")
    return content, _sha256(content)


def _snapshot_relative_path(change_set_id: str, operation_id: str) -> str:
    digest = hashlib.sha256(operation_id.encode("utf-8")).hexdigest()[:16]
    return f"05_Review/Snapshots/{change_set_id}/{digest}.md"


def prepare_change_set_snapshots(result: dict[str, Any], vault_path: str) -> list[dict[str, Any]]:
    """Save exact pre-accept content for every file the change set will write."""

    root = _vault_root(vault_path)
    change_set_id = _text(result.get("change_set_id"))
    if not change_set_id or Path(change_set_id).name != change_set_id:
        raise ValueError("invalid change_set_id")

    created_at = _now()
    snapshots: list[dict[str, Any]] = []
    for operation in result.get("operations") or []:
        if operation.get("action") not in WRITE_ACTIONS:
            continue
        operation_id = _text(operation.get("operation_id"))
        relative_path = _text(operation.get("path"))
        if not operation_id or not relative_path:
            raise ValueError("change-set operation is missing operation_id or path")
        current, current_hash = _read_target(root, relative_path)
        if current_hash != operation.get("base_sha256"):
            raise ValueError(f"变更集已过期，快照前页面发生变化：{relative_path}")

        snapshot_path = _snapshot_relative_path(change_set_id, operation_id) if current_hash else None
        if snapshot_path:
            snapshot_target = _safe_target(root, snapshot_path)
            snapshot_target.parent.mkdir(parents=True, exist_ok=True)
            if snapshot_target.exists():
                existing_snapshot = snapshot_target.read_text(encoding="utf-8")
                if _sha256(existing_snapshot) != current_hash or existing_snapshot != current:
                    raise ValueError(f"快照文件已存在但内容不一致：{snapshot_path}")
            else:
                snapshot_target.write_text(current, encoding="utf-8", newline="\n")

        snapshots.append(
            {
                "change_set_id": change_set_id,
                "operation_id": operation_id,
                "snapshot_path": snapshot_path,
                "original_exists": 1 if current_hash else 0,
                "original_sha256": current_hash,
                "accepted_sha256": operation.get("proposed_sha256"),
                "created_at": created_at,
            }
        )
    return snapshots


def persist_change_set_snapshots(change_set_id: str, snapshots: list[dict[str, Any]]) -> None:
    if not snapshots:
        return
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO knowledge_change_snapshot_v2
            (change_set_id, operation_id, snapshot_path, original_exists,
             original_sha256, accepted_sha256, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(change_set_id, operation_id) DO UPDATE SET
                snapshot_path=excluded.snapshot_path,
                original_exists=excluded.original_exists,
                original_sha256=excluded.original_sha256,
                accepted_sha256=excluded.accepted_sha256,
                created_at=excluded.created_at
            """,
            [
                (
                    str(item["change_set_id"]),
                    str(item["operation_id"]),
                    item.get("snapshot_path"),
                    int(item.get("original_exists") or 0),
                    item.get("original_sha256"),
                    item.get("accepted_sha256"),
                    str(item["created_at"]),
                )
                for item in snapshots
            ],
        )
        conn.commit()
    finally:
        conn.close()


def _rollback_manifest_path(root: Path, change_set_id: str) -> Path:
    if not change_set_id or Path(change_set_id).name != change_set_id:
        raise ValueError("invalid change_set_id")
    target = (root / "05_Review" / "Proposals" / f"{change_set_id}.rollback.md").resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("rollback manifest path escapes vault_path") from exc
    return target


def _record_requested(*, change_set_id: str, vault_path: str) -> str:
    rollback_id = f"kb_rollback_{uuid.uuid4().hex[:24]}"
    now = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO knowledge_change_rollback_v2
            (rollback_id, change_set_id, vault_path, status, error_text, requested_at)
            VALUES (?, ?, ?, 'requested', '', ?)
            ON CONFLICT(change_set_id) DO UPDATE SET
                rollback_id=excluded.rollback_id,
                vault_path=excluded.vault_path,
                status='requested',
                manifest_path=NULL,
                error_text='',
                requested_at=excluded.requested_at,
                completed_at=NULL
            """,
            (rollback_id, change_set_id, vault_path, now),
        )
        conn.commit()
    finally:
        conn.close()
    return rollback_id


def _update_rollback(
    rollback_id: str,
    *,
    status: str,
    manifest_path: str | None = None,
    error_text: str = "",
) -> None:
    if status not in {"requested", "rolled_back", "rollback_conflicted", "rollback_failed"}:
        raise ValueError(f"unsupported rollback status: {status}")
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE knowledge_change_rollback_v2
            SET status=?, manifest_path=?, error_text=?, completed_at=?
            WHERE rollback_id=?
            """,
            (status, manifest_path, error_text, _now(), rollback_id),
        )
        conn.commit()
    finally:
        conn.close()


def _rollback_row(change_set_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM knowledge_change_rollback_v2 WHERE change_set_id=?",
            (change_set_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def _snapshots(change_set_id: str) -> dict[str, dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        return {
            str(row["operation_id"]): dict(row)
            for row in conn.execute(
                "SELECT * FROM knowledge_change_snapshot_v2 WHERE change_set_id=?",
                (change_set_id,),
            ).fetchall()
        }
    finally:
        conn.close()


def get_change_set_rollback_availability(change_set_id: str) -> bool:
    """Return whether every accepted write operation has snapshot metadata."""

    init_db()
    conn = get_conn()
    try:
        accepted_count = int(
            conn.execute(
                """
                SELECT COUNT(*) FROM knowledge_change_operation_v2
                WHERE change_set_id=? AND decision='accepted'
                """,
                (change_set_id,),
            ).fetchone()[0]
        )
        snapshot_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM knowledge_change_snapshot_v2 WHERE change_set_id=?",
                (change_set_id,),
            ).fetchone()[0]
        )
        return accepted_count > 0 and accepted_count == snapshot_count
    finally:
        conn.close()


def _write_atomic(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="",
        dir=target.parent,
        prefix=f".{target.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        temp_path = Path(handle.name)
        handle.write(content)
    try:
        os.replace(temp_path, target)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _rollback_markdown(*, change_set: dict[str, Any], status: str, manifest_path: Path, error_text: str) -> str:
    lines = [
        "---",
        f"change_set_id: {change_set['change_set_id']}",
        "doc_type: knowledge_change_rollback",
        f"status: {status}",
        f"relation_id: {change_set['relation_id']}",
        f"updated_at: {_now()}",
        "---",
        "",
        f"# 知识变更集回退 {change_set['change_set_id']}",
        "",
        f"- 状态：`{status}`",
        f"- 关系 ID：`{change_set['relation_id']}`",
        f"- Vault：`{manifest_path.parents[2]}`",
    ]
    if error_text:
        lines.extend([f"- 结果：{error_text}"])
    lines.extend(
        [
            "",
            "回退只恢复接受前快照或删除本次新建页；发现用户在采纳后修改过任一目标页时，不会覆盖任何页面。",
            "",
        ]
    )
    return "\n".join(lines)


def rollback_knowledge_change_set(
    *,
    change_set_id: str,
    vault_path: str,
    confirm_rollback: bool,
) -> dict[str, Any]:
    if not confirm_rollback:
        raise ValueError("必须明确确认回退")
    change_set = get_knowledge_change_set(change_set_id, include_operations=True)
    if change_set is None:
        raise ValueError(f"knowledge change-set does not exist: {change_set_id}")
    root = _vault_root(vault_path)
    stored_root = Path(str(change_set["vault_path"])).expanduser().resolve()
    if root != stored_root:
        raise ValueError("vault_path 与变更集登记路径不一致")
    if change_set["status"] != "accepted":
        raise ValueError("只有已采纳的变更集才能回退")

    existing = _rollback_row(change_set_id)
    if existing and existing["status"] == "rolled_back":
        return {
            "status": "rolled_back",
            "rollback_status": "rolled_back",
            "rollback_id": existing["rollback_id"],
            "change_set_id": change_set_id,
            "write_performed": False,
            "idempotent": True,
            "manifest_path": existing.get("manifest_path"),
            "restored_paths": [],
            "deleted_paths": [],
            "conflicts": [],
            "error": None,
        }

    rollback_id = _record_requested(change_set_id=change_set_id, vault_path=str(root))
    snapshot_map = _snapshots(change_set_id)
    accepted_operations = [
        operation
        for operation in change_set.get("operations") or []
        if operation.get("decision") == "accepted"
    ]
    conflicts: list[dict[str, str]] = []
    missing_snapshots: list[str] = []
    for operation in accepted_operations:
        operation_id = str(operation["operation_id"])
        snapshot = snapshot_map.get(operation_id)
        if snapshot is None:
            missing_snapshots.append(operation_id)
            continue
        _, current_hash = _read_target(root, str(operation["path"]))
        if current_hash != snapshot.get("accepted_sha256"):
            conflicts.append(
                {
                    "operation_id": operation_id,
                    "path": str(operation["path"]),
                    "reason": "页面在采纳后发生变化，未覆盖用户修改",
                }
            )
        if int(snapshot.get("original_exists") or 0) and snapshot.get("snapshot_path"):
            snapshot_content, snapshot_hash = _read_target(root, str(snapshot["snapshot_path"]))
            if snapshot_hash != snapshot.get("original_sha256"):
                missing_snapshots.append(operation_id)

    if conflicts:
        error_text = "存在采纳后被修改的页面，未执行任何回退写入"
        _update_rollback(rollback_id, status="rollback_conflicted", error_text=error_text)
        return {
            "status": "rollback_conflicted",
            "rollback_status": "rollback_conflicted",
            "rollback_id": rollback_id,
            "change_set_id": change_set_id,
            "write_performed": False,
            "idempotent": False,
            "manifest_path": None,
            "restored_paths": [],
            "deleted_paths": [],
            "conflicts": conflicts,
            "error": error_text,
        }
    if missing_snapshots:
        error_text = f"回退快照缺失或损坏：{', '.join(missing_snapshots)}"
        _update_rollback(rollback_id, status="rollback_failed", error_text=error_text)
        return {
            "status": "rollback_failed",
            "rollback_status": "rollback_failed",
            "rollback_id": rollback_id,
            "change_set_id": change_set_id,
            "write_performed": False,
            "idempotent": False,
            "manifest_path": None,
            "restored_paths": [],
            "deleted_paths": [],
            "conflicts": [],
            "error": error_text,
        }

    restored_paths: list[str] = []
    deleted_paths: list[str] = []
    applied: list[tuple[Path, str | None]] = []
    try:
        for operation in accepted_operations:
            snapshot = snapshot_map[str(operation["operation_id"])]
            target = _safe_target(root, str(operation["path"]))
            previous_content, _ = _read_target(root, str(operation["path"]))
            applied.append((target, previous_content if target.is_file() else None))
            if int(snapshot.get("original_exists") or 0):
                content, _ = _read_target(root, str(snapshot["snapshot_path"]))
                _write_atomic(target, content)
                restored_paths.append(str(operation["path"]))
            elif target.exists():
                target.unlink()
                deleted_paths.append(str(operation["path"]))
    except OSError as exc:
        for target, previous_content in reversed(applied):
            try:
                if previous_content is None:
                    if target.exists():
                        target.unlink()
                else:
                    _write_atomic(target, previous_content)
            except OSError:
                pass
        error_text = f"回退写入失败：{exc}"
        _update_rollback(rollback_id, status="rollback_failed", error_text=error_text)
        return {
            "status": "rollback_failed",
            "rollback_status": "rollback_failed",
            "rollback_id": rollback_id,
            "change_set_id": change_set_id,
            "write_performed": False,
            "idempotent": False,
            "manifest_path": None,
            "restored_paths": [],
            "deleted_paths": [],
            "conflicts": [],
            "error": error_text,
        }

    manifest = _rollback_manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        _rollback_markdown(change_set=change_set, status="rolled_back", manifest_path=manifest, error_text=""),
        encoding="utf-8",
        newline="\n",
    )
    relative_manifest = str(manifest.relative_to(root))
    _update_rollback(rollback_id, status="rolled_back", manifest_path=relative_manifest)
    return {
        "status": "rolled_back",
        "rollback_status": "rolled_back",
        "rollback_id": rollback_id,
        "change_set_id": change_set_id,
        "write_performed": bool(restored_paths or deleted_paths),
        "idempotent": False,
        "manifest_path": relative_manifest,
        "restored_paths": restored_paths,
        "deleted_paths": deleted_paths,
        "conflicts": [],
        "error": None,
    }


__all__ = [
    "get_change_set_rollback_availability",
    "persist_change_set_snapshots",
    "prepare_change_set_snapshots",
    "rollback_knowledge_change_set",
]
