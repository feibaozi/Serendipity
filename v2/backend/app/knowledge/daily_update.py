"""Backend orchestration for one daily knowledge-layer update.

This service deliberately stops at a registered Vault change set.  The
existing accept/reject/rollback endpoints remain the only write boundary.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.evidence.interpretation import materialize_missing_confirmed_interpretations
from app.evidence.repository import list_evidence_relations
from app.knowledge.change_set_repository import register_knowledge_change_set
from app.knowledge.eligibility import is_knowledge_eligible
from app.knowledge.knowledge_summary import (
    build_knowledge_summary_patch_batch_preview,
    build_knowledge_summary_patch_preview,
)


def _as_of(value: str) -> str:
    normalized = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(normalized).isoformat()
    except ValueError as exc:
        raise ValueError("as_of must be YYYY-MM-DD") from exc


def _relation_ids(as_of: str) -> dict[str, Any]:
    """Read every relation visible at the cutoff, without exposing audit noise.

    The repository's historical read reports a table-wide ``history_missing``
    counter. That counter is useful to the evidence audit, but it is not a
    knowledge-update failure and must not be returned as one.
    """

    page_size = 5000
    offset = 0
    relation_ids: list[str] = []
    total_count = 0
    while True:
        listed = list_evidence_relations(
            review_status="confirmed",
            as_of=as_of,
            limit=page_size,
            offset=offset,
        )
        if offset == 0:
            total_count = int(listed.get("total_count") or 0)
        rows = listed.get("relations") or []
        page_ids = [
            str(item.get("relation_id") or "").strip()
            for item in rows
            if is_knowledge_eligible(item) and str(item.get("relation_id") or "").strip()
        ]
        relation_ids.extend(page_ids)
        next_offset = offset + len(rows)
        if not rows or len(rows) < page_size or (total_count and next_offset >= total_count):
            break
        offset = next_offset
    return {
        "relation_ids": list(dict.fromkeys(relation_ids)),
        "total_count": total_count,
    }


def _chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[index : index + size] for index in range(0, len(values), size)]


def _has_pending_write(preview: dict[str, Any]) -> bool:
    write_actions = {"create", "create_page_link", "propose_page_link", "append", "update"}
    return any(str(item.get("action") or "") in write_actions for item in preview.get("operations") or [])


def _preview(
    relation_ids: list[str],
    *,
    as_of: str,
    vault_path: str,
) -> dict[str, Any]:
    if len(relation_ids) == 1:
        return build_knowledge_summary_patch_preview(
            relation_id=relation_ids[0],
            vault_path=vault_path,
            as_of=as_of,
        )
    return build_knowledge_summary_patch_batch_preview(
        relation_ids=relation_ids,
        vault_path=vault_path,
        as_of=as_of,
    )


def run_daily_knowledge_update(
    *,
    as_of: str,
    vault_path: str,
    relation_limit: int = 20,
) -> dict[str, Any]:
    """Prepare one daily knowledge update without writing to the Vault.

    Confirmed relations are selected at the requested historical cutoff.  The
    existing interpretation and knowledge-summary functions provide their own
    input-hash caches, so repeated runs do not repeat LLM work for unchanged
    relations.
    """

    normalized_as_of = _as_of(as_of)
    safe_limit = max(1, min(int(relation_limit), 20))
    selected = _relation_ids(normalized_as_of)
    relation_ids = selected["relation_ids"]
    if not relation_ids:
        return {
            "status": "normal_empty",
            "quality_status": "passed",
            "as_of": normalized_as_of,
            "vault_path": vault_path,
            "relation_ids": [],
            "relation_count": 0,
            "total_confirmed_relation_count": selected["total_count"],
            "interpretation": {
                "status": "normal_empty",
                "llm_calls": 0,
            },
            "previews": [],
            "change_set_ids": [],
            "batch_count": 0,
            "truncated": False,
            "write_performed": False,
            "formal_score_impact": False,
        }

    interpretation = materialize_missing_confirmed_interpretations(
        as_of=normalized_as_of,
    )
    previews: list[dict[str, Any]] = []
    change_set_ids: list[str] = []
    unchanged_batch_count = 0
    for batch_ids in _chunks(relation_ids, safe_limit):
        try:
            preview = _preview(
                batch_ids,
                as_of=normalized_as_of,
                vault_path=vault_path,
            )
            change_set_id = str(preview.get("change_set_id") or "").strip()
            if change_set_id:
                if _has_pending_write(preview):
                    register_knowledge_change_set(preview, vault_path)
                    change_set_ids.append(change_set_id)
                else:
                    unchanged_batch_count += 1
                    preview["registration_status"] = "no_changes"
        except Exception as exc:
            preview = {
                "status": "blocked",
                "preview_only": True,
                "write_performed": False,
                "relation_ids": batch_ids,
                "error": str(exc)[:500],
                "formal_score_impact": False,
            }
        previews.append(preview)

    preview_statuses = [str(item.get("status") or "blocked") for item in previews]
    status = "passed" if preview_statuses and all(value == "previewed" for value in preview_statuses) else "partial"
    return {
        "status": status,
        "quality_status": status,
        "as_of": normalized_as_of,
        "vault_path": vault_path,
        "relation_ids": relation_ids,
        "relation_count": len(relation_ids),
        "total_confirmed_relation_count": selected["total_count"],
        "truncated": False,
        "batch_count": len(previews),
        "interpretation": interpretation,
        "previews": previews,
        "change_set_ids": change_set_ids,
        "unchanged_batch_count": unchanged_batch_count,
        "write_performed": False,
        "formal_score_impact": False,
        "source_policy": "confirmed_relations_only",
        "policy": [
            "只读取 as_of 可见的已确认证据关系。",
            "解释和知识摘要按输入哈希复用，未变化的关系不重复调用 LLM。",
            "没有待写入操作的批次不登记新的变更集。",
            "本入口只登记待审核变更集，不直接写入或覆盖 Vault。",
        ],
    }


__all__ = ["run_daily_knowledge_update"]
