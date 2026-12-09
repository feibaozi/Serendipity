from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.evidence.repository import get_evidence_relation_context
from app.knowledge.change_set_repository import (
    decide_knowledge_change_set,
    get_knowledge_change_set,
    mark_knowledge_change_set_expired,
    register_knowledge_change_set,
)
from app.knowledge.knowledge_patch import (
    _accept_preview_result,
    _accepted_change_set_result,
    _base_fingerprint,
    _read_page,
    _sha256,
    _stable_change_set_id,
    _vault_root,
    build_knowledge_patch_preview,
)


_TARGET_TYPES = {"domain", "theme", "chain_node", "stock"}
_EDGE_TYPES = {"domain", "theme", "chain_node", "stock"}


def _text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


def _as_of(value: str) -> str:
    normalized = _text(value, 10)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized):
        raise ValueError("as_of must be YYYY-MM-DD")
    return normalized


def _list_text(value: Any, field: str, *, item_limit: int = 120, max_items: int = 12) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{field} must be an array")
    result: list[str] = []
    for item in value[:max_items]:
        normalized = _text(item, item_limit)
        if normalized and normalized not in result:
            result.append(normalized)
    return result


def _normalize_edges(value: Any) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("relation_edges must be an array")
    result: list[dict[str, str]] = []
    for item in value[:12]:
        if not isinstance(item, dict):
            raise ValueError("relation_edges items must be objects")
        target_type = _text(item.get("target_type"), 30)
        target_id = _text(item.get("target_id"), 200)
        relation_type = _text(item.get("relation_type"), 80)
        note = _text(item.get("note"), 500)
        if target_type not in _EDGE_TYPES or not target_id or not relation_type:
            raise ValueError("relation_edges require target_type, target_id and relation_type")
        normalized = {
            "target_type": target_type,
            "target_id": target_id,
            "relation_type": relation_type,
            "note": note,
        }
        if normalized not in result:
            result.append(normalized)
    return result


def normalize_writeback_payload(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = {
        "aliases": _list_text(payload.get("aliases"), "aliases"),
        "relation_edges": _normalize_edges(payload.get("relation_edges")),
        "user_viewpoint": _text(payload.get("user_viewpoint"), 2000),
        "hypotheses": _list_text(payload.get("hypotheses"), "hypotheses", item_limit=500),
        "review_tags": _list_text(payload.get("review_tags"), "review_tags", item_limit=80),
    }
    if not any((normalized["aliases"], normalized["relation_edges"], normalized["user_viewpoint"], normalized["hypotheses"], normalized["review_tags"])):
        raise ValueError("structured writeback must contain at least one user field")
    return normalized


def _payload_hash(payload: dict[str, Any]) -> str:
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:20]


def _writeback_block(*, relation_id: str, as_of: str, payload: dict[str, Any]) -> str:
    digest = _payload_hash(payload)
    lines = [
        "",
        "## 用户结构化研究记录",
        "",
        f"> 关系 `{relation_id}` · 观察截面 `{as_of}` · 来源 `user_asserted`",
        "> 本节只记录用户明确提交的研究内容，不改写数据库事实、正式关系、评分、动作信号、简报或回测。",
        "",
    ]
    if payload["aliases"]:
        lines.extend(["### 确认别名", "", *[f"- {item}" for item in payload["aliases"]], ""])
    if payload["relation_edges"]:
        lines.extend(["### 用户关系边", ""])
        for edge in payload["relation_edges"]:
            note = f" · {edge['note']}" if edge["note"] else ""
            lines.append(
                f"- `{edge['target_type']}:{edge['target_id']}` · `{edge['relation_type']}` · user_asserted{note}"
            )
        lines.append("")
    if payload["user_viewpoint"]:
        lines.extend(["### 用户观点", "", payload["user_viewpoint"], ""])
    if payload["hypotheses"]:
        lines.extend(["### 用户假设", "", *[f"- {item}" for item in payload["hypotheses"]], ""])
    if payload["review_tags"]:
        lines.extend(["### 复核标签", "", *[f"- `{item}`" for item in payload["review_tags"]], ""])
    lines.extend([f"<!-- serendipity:user-structured-writeback:{digest} -->", ""])
    return "\n".join(lines)


def build_knowledge_writeback_preview(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str,
    aliases: list[str] | None = None,
    relation_edges: list[dict[str, Any]] | None = None,
    user_viewpoint: str | None = None,
    hypotheses: list[str] | None = None,
    review_tags: list[str] | None = None,
) -> dict[str, Any]:
    effective_as_of = _as_of(as_of)
    payload = normalize_writeback_payload(
        {
            "aliases": aliases,
            "relation_edges": relation_edges,
            "user_viewpoint": user_viewpoint,
            "hypotheses": hypotheses,
            "review_tags": review_tags,
        }
    )
    context = get_evidence_relation_context(relation_id, as_of=effective_as_of)
    if context is None:
        raise ValueError(f"relation_id does not exist: {relation_id}")
    relation = context.get("relation") or {}
    if relation.get("review_status") != "confirmed" or not relation.get("formal_eligible"):
        raise ValueError("structured writeback requires a direct confirmed evidence relation")
    target_type = _text(relation.get("target_type"), 30)
    target_id = _text(relation.get("target_id"), 200)
    if target_type not in _TARGET_TYPES or not target_id:
        raise ValueError("confirmed relation has no supported knowledge-page target")

    base = build_knowledge_patch_preview(
        relation_id=relation_id,
        vault_path=vault_path,
        as_of=effective_as_of,
    )
    if base.get("status") in {"blocked", "empty"}:
        return {**base, "formal_score_impact": False}

    page_operation = next(
        (
            item
            for item in base.get("operations") or []
            if item.get("operation_type") == "knowledge_page_link"
            and item.get("target_type") == target_type
            and item.get("target_id") == target_id
        ),
        None,
    )
    if page_operation is None:
        raise ValueError("confirmed relation has no mapped knowledge page")

    root = _vault_root(vault_path)
    block = _writeback_block(relation_id=relation_id, as_of=effective_as_of, payload=payload)
    proposed_content = str(page_operation.get("content") or "")
    marker = next(
        line for line in block.splitlines() if line.startswith("<!-- serendipity:user-structured-writeback:")
    )
    if marker not in proposed_content:
        separator = "" if proposed_content.endswith("\n") else "\n"
        proposed_content = f"{proposed_content}{separator}{block}"
    current_content, base_hash = _read_page(root, str(page_operation["path"]))
    if base_hash is None:
        action = "create"
    elif current_content == proposed_content:
        action = "unchanged"
    else:
        action = "conflict" if page_operation.get("action") == "conflict" else "propose_page_link"
    page_operation = {
        **page_operation,
        "operation_type": "user_structured_writeback",
        "action": action,
        "base_sha256": base_hash,
        "proposed_sha256": _sha256(proposed_content),
        "content": proposed_content,
        "writeback": payload,
        "write_allowed": False,
    }
    operations = [
        page_operation if item.get("path") == page_operation.get("path") else item
        for item in base.get("operations") or []
    ]
    operations.sort(key=lambda item: str(item.get("operation_id") or ""))
    conflicts = [item for item in operations if item.get("action") == "conflict"]
    evidence_id = _text(base.get("evidence_id"))
    change_set_id = _stable_change_set_id(
        relation_id=relation_id,
        evidence_id=evidence_id,
        as_of=base.get("as_of"),
        operations=operations,
    ).replace("kb_change_", "kb_writeback_")
    return {
        **base,
        "status": "conflicted" if conflicts else "previewed",
        "change_set_id": change_set_id,
        "base_fingerprint": _base_fingerprint(
            relation_id=relation_id,
            evidence_id=evidence_id,
            as_of=base.get("as_of"),
            operations=operations,
        ),
        "source_policy": "confirmed_relation_user_structured_writeback",
        "operations": operations,
        "conflicts": [
            {
                "operation_id": item["operation_id"],
                "path": item["path"],
                "reason": "Vault 中现有内容与本次用户结构化回写不同，未允许覆盖",
                "base_sha256": item.get("base_sha256"),
                "proposed_sha256": item.get("proposed_sha256"),
            }
            for item in conflicts
        ],
        "writeback": payload,
        "formal_score_impact": False,
        "counts": {
            **(base.get("counts") or {}),
            "operation_count": len(operations),
            "structured_writeback_count": 1,
            "conflict_count": len(conflicts),
        },
        "policy": [
            "仅写入用户明确提交的别名、关系边、观点、假设和复核标签。",
            "用户内容保存在 Obsidian 知识页，不反向修改数据库事实、关系或评分。",
            "写入与既有 Source 页、对象页、索引和日志共享一个变更集，可整体回退。",
        ],
    }


def accept_knowledge_writeback(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str,
    change_set_id: str,
    confirm_write: bool,
    aliases: list[str] | None = None,
    relation_edges: list[dict[str, Any]] | None = None,
    user_viewpoint: str | None = None,
    hypotheses: list[str] | None = None,
    review_tags: list[str] | None = None,
) -> dict[str, Any]:
    if not confirm_write:
        raise ValueError("必须明确确认写入 Vault")
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id, include_operations=True)
    if existing and existing.get("status") == "accepted":
        if Path(str(existing["vault_path"])).expanduser().resolve() != root:
            raise ValueError("vault_path 与已采纳变更集登记路径不一致")
        return _accepted_change_set_result(existing)
    result = build_knowledge_writeback_preview(
        relation_id=relation_id,
        vault_path=str(root),
        as_of=as_of,
        aliases=aliases,
        relation_edges=relation_edges,
        user_viewpoint=user_viewpoint,
        hypotheses=hypotheses,
        review_tags=review_tags,
    )
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("结构化回写变更集已过期：请重新生成预览")
    if result.get("status") != "previewed":
        raise ValueError("只有无冲突的 previewed 结构化回写变更集才能采纳")
    return _accept_preview_result(result=result, root=root, change_set_id=change_set_id)


def reject_knowledge_writeback(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str,
    change_set_id: str,
    aliases: list[str] | None = None,
    relation_edges: list[dict[str, Any]] | None = None,
    user_viewpoint: str | None = None,
    hypotheses: list[str] | None = None,
    review_tags: list[str] | None = None,
) -> dict[str, Any]:
    root = _vault_root(vault_path)
    result = build_knowledge_writeback_preview(
        relation_id=relation_id,
        vault_path=str(root),
        as_of=as_of,
        aliases=aliases,
        relation_edges=relation_edges,
        user_viewpoint=user_viewpoint,
        hypotheses=hypotheses,
        review_tags=review_tags,
    )
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("结构化回写变更集已过期：请重新生成预览")
    if result.get("status") != "previewed":
        raise ValueError("只有无冲突的 previewed 结构化回写变更集才能拒绝")
    from app.knowledge.knowledge_patch import _manifest_markdown, _manifest_path

    registered = register_knowledge_change_set(result, str(root))
    if registered and registered.get("status") not in {"previewed", "conflicted"}:
        raise ValueError("结构化回写变更集已经处理或过期，不能重复拒绝")
    manifest = _manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        _manifest_markdown(result=result, status="rejected", manifest_path=manifest),
        encoding="utf-8",
        newline="\n",
    )
    decide_knowledge_change_set(change_set_id, status="rejected", manifest_path=str(manifest.relative_to(root)))
    return {
        **result,
        "status": "rejected",
        "preview_only": False,
        "write_performed": False,
        "manifest_path": str(manifest.relative_to(root)),
        "written_paths": [],
        "lifecycle": "generated -> linted -> previewed -> rejected",
    }


__all__ = [
    "accept_knowledge_writeback",
    "build_knowledge_writeback_preview",
    "normalize_writeback_payload",
    "reject_knowledge_writeback",
]
