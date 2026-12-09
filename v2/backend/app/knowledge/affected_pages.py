from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.evidence.repository import (
    get_evidence_relation_context,
    list_evidence_relations,
)
from app.knowledge.obsidian_source import build_obsidian_source_preview
from app.knowledge.eligibility import is_knowledge_eligible


_PAGE_PATH_TEMPLATES: dict[str, str] = {
    "domain": "02_Knowledge/Domains/{slug}.md",
    "theme": "02_Knowledge/Themes/{slug}.md",
    "chain_node": "02_Knowledge/ChainNodes/{slug}.md",
    "stock": "02_Knowledge/Stocks/{slug}.md",
    "market": "02_Knowledge/Markets/{slug}.md",
    "catalyst_event": "02_Knowledge/Events/{slug}.md",
    "research_event": "03_Research/Reviews/{slug}.md",
}

_PAGE_TYPE_LABELS = {
    "domain": "领域",
    "theme": "题材",
    "chain_node": "产业链节点",
    "catalyst_event": "催化事件",
    "research_event": "研究事件",
    "stock": "个股",
    "market": "市场",
    "fact": "证据事实",
    "score_factor": "评分因子",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _iso_date(value: str | date | datetime | None) -> str | None:
    if value in (None, ""):
        return None
    raw = _text(value)[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError("as_of must be an ISO date") from exc


def _safe_segment(value: str) -> str:
    segment = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", _text(value), flags=re.UNICODE).strip("-")
    return segment[:120] or "untitled"


def _vault_root(vault_path: str | None) -> Path | None:
    raw = _text(vault_path)
    if not raw:
        return None
    from app.knowledge.vault_guard import assert_managed_vault_path

    return assert_managed_vault_path(raw)


def _page_path(target_type: str, target_id: str) -> str | None:
    template = _PAGE_PATH_TEMPLATES.get(target_type)
    if template is None:
        return None
    return template.format(slug=_safe_segment(target_id))


def _path_status(root: Path | None, relative_path: str | None) -> tuple[str, bool | None]:
    if relative_path is None:
        return "not_provisioned", None
    if root is None:
        return "not_checked", None
    target = (root / relative_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("generated page path escapes vault_path") from exc
    return ("exists", True) if target.is_file() else ("missing", False)


def list_affected_pages(
    *,
    relation_id: str,
    as_of: str | date | datetime | None = None,
    vault_path: str | None = None,
) -> dict[str, Any]:
    """Return the read-only page impact of one confirmed evidence relation.

    Relations are grouped by evidence ID so one source page can point to all
    confirmed targets without copying the source into multiple folders. This
    function never writes the database or Vault.
    """

    normalized_relation_id = _text(relation_id)
    if not normalized_relation_id:
        raise ValueError("relation_id is required")
    cutoff = _iso_date(as_of)
    context = get_evidence_relation_context(normalized_relation_id, as_of=cutoff)
    if context is None:
        raise ValueError(f"relation_id does not exist: {normalized_relation_id}")
    relation = context.get("relation") or {}
    if not is_knowledge_eligible(relation):
        return {
            "status": "blocked",
            "reason": "only confirmed impact or background relations can identify affected pages",
            "source_policy": "confirmed_knowledge_relations_only",
            "relation_id": normalized_relation_id,
            "evidence_id": _text(relation.get("evidence_id")),
            "as_of": cutoff,
            "source_page": None,
            "pages": [],
            "unmapped_targets": [],
            "counts": {"confirmed_relations": 0, "page_count": 0, "unmapped_count": 0},
        }

    evidence_id = _text(relation.get("evidence_id"))
    relations = []
    offset = 0
    while True:
        relation_bundle = list_evidence_relations(
            evidence_id=evidence_id, review_status="confirmed", as_of=cutoff,
            limit=5000, offset=offset,
        )
        rows = relation_bundle.get("relations") or []
        relations.extend(item for item in rows if is_knowledge_eligible(item))
        offset += len(rows)
        if len(rows) < 5000 or offset >= int(relation_bundle.get("total_count") or 0):
            break
    if not any(_text(item.get("relation_id")) == normalized_relation_id for item in relations):
        return {
            "status": "empty",
            "reason": "relation is not visible at the requested as_of",
            "source_policy": "confirmed_relations_only",
            "relation_id": normalized_relation_id,
            "evidence_id": evidence_id,
            "as_of": cutoff,
            "source_page": None,
            "pages": [],
            "unmapped_targets": [],
            "counts": {"confirmed_relations": 0, "page_count": 0, "unmapped_count": 0},
        }

    source_preview = build_obsidian_source_preview(relation_id=normalized_relation_id, as_of=cutoff)
    root = _vault_root(vault_path)
    source_status, source_exists = _path_status(root, str(source_preview["relative_path"]))
    source_page = {
        "doc_id": source_preview["doc_id"],
        "evidence_id": evidence_id,
        "relative_path": source_preview["relative_path"],
        "path_status": source_status,
        "exists": source_exists,
    }

    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    unmapped: list[dict[str, Any]] = []
    for item in relations:
        target_type = _text(item.get("target_type"))
        target_id = _text(item.get("target_id"))
        relative_path = _page_path(target_type, target_id)
        if relative_path is None:
            unmapped.append(
                {
                    "target_type": target_type,
                    "target_label": _PAGE_TYPE_LABELS.get(target_type, target_type),
                    "target_id": target_id,
                    "relation_id": _text(item.get("relation_id")),
                    "reason": "target type has no Knowledge/Research page contract",
                }
            )
            continue
        key = (target_type, target_id)
        if key not in grouped:
            path_status, exists = _path_status(root, relative_path)
            grouped[key] = {
                "page_type": target_type,
                "page_label": _PAGE_TYPE_LABELS.get(target_type, target_type),
                "target_id": target_id,
                "relative_path": relative_path,
                "path_status": path_status,
                "exists": exists,
                "relation_ids": [],
                "relation_types": [],
                "max_confidence": 0.0,
            }
        page = grouped[key]
        relation_key = _text(item.get("relation_id"))
        relation_type = _text(item.get("relation_type"))
        if relation_key and relation_key not in page["relation_ids"]:
            page["relation_ids"].append(relation_key)
        if relation_type and relation_type not in page["relation_types"]:
            page["relation_types"].append(relation_type)
        page["max_confidence"] = max(float(page["max_confidence"]), float(item.get("confidence") or 0.0))

    pages = sorted(grouped.values(), key=lambda item: (str(item["page_type"]), str(item["target_id"])))
    return {
        "status": "ready" if pages or unmapped else "empty",
        "reason": None,
        "source_policy": "confirmed_relation_bundle",
        "relation_id": normalized_relation_id,
        "evidence_id": evidence_id,
        "as_of": cutoff,
        "source_page": source_page,
        "pages": pages,
        "unmapped_targets": unmapped,
        "counts": {
            "confirmed_relations": len(relations),
            "page_count": len(pages),
            "unmapped_count": len(unmapped),
        },
        "notes": [
            "仅识别受影响页面，不创建页面、不修改数据库、不调用 LLM。",
            "同一来源只保留一个 Source 页面，目标页面通过关系 ID 引用该来源。",
        ],
    }


__all__ = ["list_affected_pages"]
