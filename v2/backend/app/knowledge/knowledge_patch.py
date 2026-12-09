from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.knowledge.affected_pages import list_affected_pages
from app.knowledge.change_set_repository import (
    decide_knowledge_change_set,
    get_knowledge_change_set,
    mark_knowledge_change_set_expired,
    register_knowledge_change_set,
)
from app.knowledge.obsidian_source import build_obsidian_source_preview
from app.knowledge.vault_guard import assert_managed_vault_path
from app.knowledge.knowledge_rollback import (
    get_change_set_rollback_availability,
    persist_change_set_snapshots,
    prepare_change_set_snapshots,
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _vault_root(vault_path: str) -> Path:
    return assert_managed_vault_path(_text(vault_path))


def _sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _read_page(root: Path, relative_path: str) -> tuple[str, str | None]:
    target = (root / relative_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("generated page path escapes vault_path") from exc
    if not target.is_file():
        return "", None
    content = target.read_text(encoding="utf-8")
    return content, _sha256(content)


def _stable_change_set_id(
    *,
    relation_id: str,
    evidence_id: str,
    as_of: str | None,
    operations: list[dict[str, Any]],
) -> str:
    payload = json.dumps(
        {
            "relation_id": relation_id,
            "evidence_id": evidence_id,
            "as_of": as_of,
            "operations": [
                {
                    "operation_id": item.get("operation_id"),
                    "path": item.get("path"),
                    "base_sha256": item.get("base_sha256"),
                    "proposed_sha256": item.get("proposed_sha256"),
                }
                for item in sorted(operations, key=lambda value: str(value.get("operation_id") or ""))
            ],
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return f"kb_change_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:24]}"


def _base_fingerprint(
    *,
    relation_id: str,
    evidence_id: str,
    as_of: str | None,
    operations: list[dict[str, Any]],
) -> str:
    payload = {
        "relation_id": relation_id,
        "evidence_id": evidence_id,
        "as_of": as_of,
        "operations": [
            {
                "operation_id": item.get("operation_id"),
                "path": item.get("path"),
                "base_sha256": item.get("base_sha256"),
            }
            for item in sorted(operations, key=lambda value: str(value.get("operation_id") or ""))
        ],
    }
    return _sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _source_operation(
    *,
    root: Path,
    relation_id: str,
    source_page: dict[str, Any],
    as_of: str | None,
    current: tuple[str, str | None] | None = None,
    base: tuple[str, str | None] | None = None,
) -> dict[str, Any]:
    preview = build_obsidian_source_preview(relation_id=relation_id, as_of=as_of)
    proposed = str(preview["markdown"]).replace('sync_status: "preview"', 'sync_status: "exported"', 1)
    relative_path = str(source_page["relative_path"])
    existing, _ = current if current is not None else _read_page(root, relative_path)
    _, base_hash = base if base is not None else _read_page(root, relative_path)
    proposed_hash = _sha256(proposed)
    if base_hash is None:
        action = "create"
    elif existing == proposed:
        action = "unchanged"
    else:
        action = "conflict"
    return {
        "operation_id": f"source:{relative_path}",
        "operation_type": "source_page_sync",
        "action": action,
        "path": relative_path,
        "base_sha256": base_hash,
        "proposed_sha256": proposed_hash,
        "evidence_id": _text(source_page.get("evidence_id")),
        "relation_id": relation_id,
        "content": proposed,
        "write_allowed": False,
    }


def _knowledge_page_content(*, page: dict[str, Any], source_path: str, existing: str) -> tuple[str, bool]:
    source_link = f"[[{str(source_path).removesuffix('.md')}]]"
    if source_link in existing or source_path in existing:
        return existing, True

    if not existing:
        page_type = _text(page.get("page_type")) or "knowledge"
        target_id = _text(page.get("target_id"))
        content = "\n".join(
            [
                "---",
                f"doc_id: {page_type}_{target_id}",
                f"doc_type: {page_type}",
                f"target_id: {target_id}",
                "sync_status: exported",
                "---",
                "",
                f"# {_text(page.get('title')) or target_id}",
                "",
                "## 证据索引",
                "",
                f"- {source_link}",
                "",
            ]
        )
        return content, False

    separator = "" if existing.endswith("\n") else "\n"
    if "## 证据索引" in existing:
        content = f"{existing}{separator}\n- {source_link}\n"
    else:
        content = f"{existing}{separator}\n## 证据索引\n\n- {source_link}\n"
    return content, False


def _knowledge_page_operation(
    *,
    root: Path,
    source_path: str,
    page: dict[str, Any],
    current: tuple[str, str | None] | None = None,
    base: tuple[str, str | None] | None = None,
) -> dict[str, Any]:
    relative_path = str(page["relative_path"])
    existing, _ = current if current is not None else _read_page(root, relative_path)
    _, base_hash = base if base is not None else _read_page(root, relative_path)
    proposed, link_present = _knowledge_page_content(page=page, source_path=source_path, existing=existing)
    action = "link_present" if link_present else ("create_page_link" if base_hash is None else "propose_page_link")
    return {
        "operation_id": f"page:{page['page_type']}:{page['target_id']}",
        "operation_type": "knowledge_page_link",
        "action": action,
        "path": relative_path,
        "base_sha256": base_hash,
        "proposed_sha256": _sha256(proposed),
        "target_type": page["page_type"],
        "target_id": page["target_id"],
        "source_path": source_path,
        "relation_ids": page.get("relation_ids") or [],
        "relation_types": page.get("relation_types") or [],
        "max_confidence": page.get("max_confidence", 0.0),
        "content": proposed,
        "write_allowed": False,
    }


def _root_document_operation(
    *,
    root: Path,
    document_name: str,
    source_path: str,
    evidence_id: str,
    relation_id: str,
    date_label: str | None,
    current: tuple[str, str | None] | None = None,
    base: tuple[str, str | None] | None = None,
) -> dict[str, Any]:
    """Build a deterministic index/log append without copying source text."""

    if document_name not in {"index.md", "log.md"}:
        raise ValueError("unsupported knowledge root document")
    existing, _ = current if current is not None else _read_page(root, document_name)
    _, base_hash = base if base is not None else _read_page(root, document_name)
    marker = f"<!-- serendipity:{document_name[:-3]}:{evidence_id} -->"
    date_label = _text(date_label) or "source-date-unavailable"
    source_link = f"[{evidence_id}]({source_path})"
    if document_name == "index.md":
        entry = f"{marker}\n- `{date_label}` · 来源 {source_link} · relation `{relation_id}`\n"
        heading = "# Serendipity 知识索引\n\n## 已确认证据\n\n"
        operation_type = "vault_index_update"
    else:
        entry = f"{marker}\n- `{date_label}` · relation `{relation_id}` · evidence `{evidence_id}` · {source_link}\n"
        heading = "# Serendipity 知识日志\n\n## 已确认关系\n\n"
        operation_type = "vault_log_append"

    if marker in existing:
        proposed = existing
        action = "unchanged"
    elif not existing:
        proposed = heading + entry
        action = "create"
    else:
        separator = "" if existing.endswith("\n") else "\n"
        proposed = f"{existing}{separator}\n{entry}"
        action = "append"

    return {
        "operation_id": f"vault:{document_name}:{evidence_id}",
        "operation_type": operation_type,
        "action": action,
        "path": document_name,
        "base_sha256": base_hash,
        "proposed_sha256": _sha256(proposed),
        "target_type": "vault",
        "target_id": document_name[:-3],
        "source_path": source_path,
        "evidence_id": evidence_id,
        "relation_id": relation_id,
        "content": proposed,
        "write_allowed": False,
    }


def _batch_action(*, operation_type: str, original: tuple[str, str | None], proposed: str) -> str:
    """Classify the final action against the file state before the batch."""

    original_content, original_hash = original
    if proposed == original_content:
        return "unchanged" if operation_type not in {"knowledge_page_link"} else "link_present"
    if operation_type == "knowledge_page_link":
        return "create_page_link" if original_hash is None else "propose_page_link"
    if operation_type in {"vault_index_update", "vault_log_append"}:
        return "create" if original_hash is None else "append"
    return "create" if original_hash is None else "conflict"


def build_knowledge_patch_preview(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic, non-writing knowledge change-set preview."""

    root = _vault_root(vault_path)
    affected = list_affected_pages(relation_id=relation_id, as_of=as_of, vault_path=str(root))
    if affected["status"] == "blocked":
        return {
            "status": "blocked",
            "preview_only": True,
            "write_performed": False,
            "change_set_id": None,
            "relation_id": relation_id,
            "evidence_id": affected.get("evidence_id"),
            "as_of": affected.get("as_of"),
            "operations": [],
            "conflicts": [],
            "reason": affected.get("reason"),
        }

    source_page = affected.get("source_page")
    pages = affected.get("pages") or []
    if source_page is None:
        return {
            "status": "empty",
            "preview_only": True,
            "write_performed": False,
            "change_set_id": None,
            "relation_id": relation_id,
            "evidence_id": affected.get("evidence_id"),
            "as_of": affected.get("as_of"),
            "operations": [],
            "conflicts": [],
            "reason": "没有可生成变更集的 Source 页面",
        }

    source_preview = build_obsidian_source_preview(relation_id=relation_id, as_of=as_of)
    source_path = str(source_page["relative_path"])
    operations = [_source_operation(root=root, relation_id=relation_id, source_page=source_page, as_of=as_of)]
    operations.extend(_knowledge_page_operation(root=root, source_path=source_path, page=page) for page in pages)
    operations.extend(
        [
            _root_document_operation(
                root=root,
                document_name="index.md",
                source_path=source_path,
                evidence_id=str(affected.get("evidence_id") or ""),
                relation_id=relation_id,
                date_label=source_preview.get("frontmatter", {}).get("event_date")
                or affected.get("as_of"),
            ),
            _root_document_operation(
                root=root,
                document_name="log.md",
                source_path=source_path,
                evidence_id=str(affected.get("evidence_id") or ""),
                relation_id=relation_id,
                date_label=source_preview.get("frontmatter", {}).get("event_date")
                or affected.get("as_of"),
            ),
        ]
    )
    conflicts = [item for item in operations if item["action"] == "conflict"]
    status = "conflicted" if conflicts else "previewed"
    return {
        "status": status,
        "preview_only": True,
        "write_performed": False,
        "lifecycle": "generated -> linted -> previewed",
        "change_set_id": _stable_change_set_id(
            relation_id=relation_id,
            evidence_id=str(affected.get("evidence_id") or ""),
            as_of=affected.get("as_of"),
            operations=operations,
        ),
        "base_fingerprint": _base_fingerprint(
            relation_id=relation_id,
            evidence_id=str(affected.get("evidence_id") or ""),
            as_of=affected.get("as_of"),
            operations=operations,
        ),
        "relation_id": relation_id,
        "evidence_id": affected.get("evidence_id"),
        "as_of": affected.get("as_of"),
        "source_policy": "confirmed_relation_knowledge_patch_preview",
        "source_doc_id": source_preview.get("doc_id"),
        "operations": operations,
        "conflicts": [
            {
                "operation_id": item["operation_id"],
                "path": item["path"],
                "reason": "Vault 中现有内容与本次提案不同，未允许覆盖",
                "base_sha256": item["base_sha256"],
                "proposed_sha256": item["proposed_sha256"],
            }
            for item in conflicts
        ],
        "counts": {
            "operation_count": len(operations),
            "create_count": sum(item["action"] == "create" for item in operations),
            "link_proposal_count": sum(item["action"] in {"create_page_link", "propose_page_link"} for item in operations),
            "root_document_update_count": sum(
                item["operation_type"] in {"vault_index_update", "vault_log_append"}
                and item["action"] != "unchanged"
                for item in operations
            ),
            "unchanged_count": sum(item["action"] in {"unchanged", "link_present"} for item in operations),
            "conflict_count": len(conflicts),
        },
        "policy": [
            "本次只生成变更集预览，不写入 Vault；接口会登记结构化工作流元数据，不保存 Markdown 正文。",
            "Source 页面、对象页链接、根索引和日志由同一个变更集统一管理；知识页不复制原文。",
            "检测到用户现有页面内容变化时标记冲突，不覆盖用户笔记。",
            "人工采纳和拒绝在现有接口中明确触发；所有实际写入文件都进入同一组回退快照。",
        ],
    }


def _normalize_batch_relation_ids(relation_ids: list[str]) -> list[str]:
    normalized: list[str] = []
    for value in relation_ids:
        relation_id = _text(value)
        if relation_id and relation_id not in normalized:
            normalized.append(relation_id)
    if not 2 <= len(normalized) <= 20:
        raise ValueError("relation_ids must contain 2 to 20 unique relation IDs")
    return sorted(normalized)


def _batch_fingerprint(
    *,
    relation_ids: list[str],
    evidence_ids: list[str],
    as_of: str | None,
    operations: list[dict[str, Any]],
    change_set: bool,
) -> str:
    payload = {
        "scope_type": "relation_batch",
        "relation_ids": relation_ids,
        "evidence_ids": evidence_ids,
        "as_of": as_of,
        "operations": [
            {
                "operation_id": item.get("operation_id"),
                "path": item.get("path"),
                "base_sha256": item.get("base_sha256"),
                **({"proposed_sha256": item.get("proposed_sha256")} if change_set else {}),
            }
            for item in sorted(operations, key=lambda value: str(value.get("operation_id") or ""))
        ],
    }
    prefix = "kb_batch_" if change_set else ""
    digest = _sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return f"{prefix}{digest[:24]}"


def build_knowledge_patch_batch_preview(
    *,
    relation_ids: list[str],
    vault_path: str,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Build one deterministic preview for several confirmed relations."""

    selected_ids = _normalize_batch_relation_ids(relation_ids)
    root = _vault_root(vault_path)
    relation_results: list[dict[str, Any]] = []
    evidence_ids: list[str] = []
    base_states: dict[str, tuple[str, str | None]] = {}
    virtual_states: dict[str, tuple[str, str | None]] = {}
    operations_by_path: dict[str, dict[str, Any]] = {}

    def ensure_state(path: str) -> tuple[str, str | None]:
        if path not in base_states:
            base_states[path] = _read_page(root, path)
            virtual_states[path] = base_states[path]
        return base_states[path]

    def update_virtual(operation: dict[str, Any]) -> None:
        virtual_states[str(operation["path"])] = (
            str(operation.get("content") or ""),
            operation.get("proposed_sha256"),
        )

    def add_relation_metadata(operation: dict[str, Any], relation_id: str, evidence_id: str) -> None:
        relation_values = list(operation.get("relation_ids") or [])
        if relation_id not in relation_values:
            relation_values.append(relation_id)
        evidence_values = list(operation.get("evidence_ids") or [])
        if evidence_id and evidence_id not in evidence_values:
            evidence_values.append(evidence_id)
        operation["relation_ids"] = sorted(str(value) for value in relation_values if str(value).strip())
        operation["evidence_ids"] = sorted(str(value) for value in evidence_values if str(value).strip())

    for relation_id in selected_ids:
        affected = list_affected_pages(relation_id=relation_id, as_of=as_of, vault_path=str(root))
        relation_result = {
            "relation_id": relation_id,
            "status": affected.get("status"),
            "evidence_id": affected.get("evidence_id"),
            "page_count": int((affected.get("counts") or {}).get("page_count") or 0),
            "reason": affected.get("reason"),
        }
        relation_results.append(relation_result)
        if affected.get("status") in {"blocked", "empty"} or not affected.get("source_page"):
            return {
                "status": "blocked",
                "preview_only": True,
                "write_performed": False,
                "change_set_id": None,
                "scope_type": "relation_batch",
                "relation_id": selected_ids[0],
                "relation_ids": selected_ids,
                "evidence_ids": sorted(evidence_ids),
                "relation_results": relation_results,
                "operations": [],
                "conflicts": [],
                "reason": f"关系 {relation_id} 不可编译：{affected.get('reason') or affected.get('status')}",
            }

        evidence_id = _text(affected.get("evidence_id"))
        if evidence_id and evidence_id not in evidence_ids:
            evidence_ids.append(evidence_id)
        source_page = affected["source_page"]
        source_preview = build_obsidian_source_preview(relation_id=relation_id, as_of=as_of)
        source_path = str(source_page["relative_path"])
        ensure_state(source_path)
        if source_path not in operations_by_path:
            operation = _source_operation(
                root=root,
                relation_id=relation_id,
                source_page=source_page,
                as_of=as_of,
                current=virtual_states[source_path],
                base=base_states[source_path],
            )
            operation["relation_ids"] = [relation_id]
            operation["evidence_ids"] = [evidence_id] if evidence_id else []
            operations_by_path[source_path] = operation
            update_virtual(operation)
        else:
            add_relation_metadata(operations_by_path[source_path], relation_id, evidence_id)

        for page in affected.get("pages") or []:
            path = str(page["relative_path"])
            ensure_state(path)
            operation = _knowledge_page_operation(
                root=root,
                source_path=source_path,
                page=page,
                current=virtual_states[path],
                base=base_states[path],
            )
            operation["action"] = _batch_action(
                operation_type="knowledge_page_link",
                original=base_states[path],
                proposed=str(operation.get("content") or ""),
            )
            if path not in operations_by_path:
                operation["relation_ids"] = [relation_id]
                operation["evidence_ids"] = [evidence_id] if evidence_id else []
                operations_by_path[path] = operation
            else:
                existing = operations_by_path[path]
                existing["content"] = operation["content"]
                existing["proposed_sha256"] = operation["proposed_sha256"]
                existing["action"] = operation["action"]
                add_relation_metadata(existing, relation_id, evidence_id)
            update_virtual(operations_by_path[path])

        date_label = source_preview.get("frontmatter", {}).get("event_date") or affected.get("as_of")
        for document_name, operation_type in (("index.md", "vault_index_update"), ("log.md", "vault_log_append")):
            ensure_state(document_name)
            operation = _root_document_operation(
                root=root,
                document_name=document_name,
                source_path=source_path,
                evidence_id=evidence_id,
                relation_id=relation_id,
                date_label=date_label,
                current=virtual_states[document_name],
                base=base_states[document_name],
            )
            operation["operation_type"] = operation_type
            operation["action"] = _batch_action(
                operation_type=operation_type,
                original=base_states[document_name],
                proposed=str(operation.get("content") or ""),
            )
            operation["operation_id"] = f"vault:{document_name[:-3]}:batch"
            if document_name not in operations_by_path:
                operation["relation_ids"] = [relation_id]
                operation["evidence_ids"] = [evidence_id] if evidence_id else []
                operations_by_path[document_name] = operation
            else:
                existing = operations_by_path[document_name]
                existing["content"] = operation["content"]
                existing["proposed_sha256"] = operation["proposed_sha256"]
                existing["action"] = operation["action"]
                add_relation_metadata(existing, relation_id, evidence_id)
            update_virtual(operations_by_path[document_name])

    operations = sorted(operations_by_path.values(), key=lambda item: str(item.get("operation_id") or ""))
    conflicts = [item for item in operations if item.get("action") == "conflict"]
    scope_evidence_ids = sorted(evidence_ids)
    return {
        "status": "conflicted" if conflicts else "previewed",
        "preview_only": True,
        "write_performed": False,
        "lifecycle": "generated -> linted -> previewed",
        "change_set_id": _batch_fingerprint(
            relation_ids=selected_ids,
            evidence_ids=scope_evidence_ids,
            as_of=as_of,
            operations=operations,
            change_set=True,
        ),
        "base_fingerprint": _batch_fingerprint(
            relation_ids=selected_ids,
            evidence_ids=scope_evidence_ids,
            as_of=as_of,
            operations=operations,
            change_set=False,
        ),
        "scope_type": "relation_batch",
        "relation_id": selected_ids[0],
        "relation_ids": selected_ids,
        "evidence_id": scope_evidence_ids[0] if len(scope_evidence_ids) == 1 else None,
        "evidence_ids": scope_evidence_ids,
        "as_of": as_of,
        "source_policy": "confirmed_relations_batch",
        "relation_results": relation_results,
        "operations": operations,
        "conflicts": [
            {
                "operation_id": item["operation_id"],
                "path": item["path"],
                "reason": "Vault 中现有内容与本次批量提案不同，未允许覆盖",
                "base_sha256": item.get("base_sha256"),
                "proposed_sha256": item.get("proposed_sha256"),
            }
            for item in conflicts
        ],
        "counts": {
            "operation_count": len(operations),
            "relation_count": len(selected_ids),
            "evidence_count": len(scope_evidence_ids),
            "create_count": sum(item.get("action") == "create" for item in operations),
            "link_proposal_count": sum(item.get("action") in {"create_page_link", "propose_page_link"} for item in operations),
            "root_document_update_count": sum(
                item.get("operation_type") in {"vault_index_update", "vault_log_append"}
                and item.get("action") != "unchanged"
                for item in operations
            ),
            "unchanged_count": sum(item.get("action") in {"unchanged", "link_present"} for item in operations),
            "conflict_count": len(conflicts),
        },
        "policy": [
            "批量变更集只接收用户已确认的关系；任一关系不可见或任一页面冲突，整批不写入。",
            "同一来源只生成一个 Source 页面；对象页、根索引和日志由同一个变更集统一管理。",
            "本次不调用 LLM，不复制原文，不改变数据库事实、评分、动作信号或每日简报。",
        ],
    }


def _manifest_path(root: Path, change_set_id: str) -> Path:
    if not change_set_id or Path(change_set_id).name != change_set_id:
        raise ValueError("invalid change_set_id")
    target = (root / "05_Review" / "Proposals" / f"{change_set_id}.md").resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("change-set manifest path escapes vault_path") from exc
    return target


def _manifest_markdown(*, result: dict[str, Any], status: str, manifest_path: Path) -> str:
    lines = [
        "---",
        f"change_set_id: {result['change_set_id']}",
        "doc_type: knowledge_change_set",
        f"status: {status}",
        f"scope_type: {result.get('scope_type') or 'relation'}",
        f"relation_id: {result['relation_id']}",
        f"evidence_id: {result.get('evidence_id') or 'null'}",
        f"relation_ids: {json.dumps(result.get('relation_ids') or [result['relation_id']], ensure_ascii=False)}",
        f"evidence_ids: {json.dumps(result.get('evidence_ids') or ([result['evidence_id']] if result.get('evidence_id') else []), ensure_ascii=False)}",
        f"as_of: {result.get('as_of') or 'null'}",
        f"updated_at: {datetime.now(timezone.utc).isoformat()}",
        "---",
        "",
        f"# 知识变更集 {result['change_set_id']}",
        "",
        f"- 状态：`{status}`",
        f"- 关系 ID：`{result['relation_id']}`",
        f"- 作用域：`{result.get('scope_type') or 'relation'}` · 关系数 `{len(result.get('relation_ids') or [result['relation_id']])}`",
        f"- 证据 ID：`{result.get('evidence_id') or '无'}`",
        f"- Vault：`{manifest_path.parents[2]}`",
        "",
        "## 操作清单",
        "",
    ]
    for operation in result.get("operations") or []:
        lines.append(
            f"- `{operation['action']}` · `{operation['operation_type']}` · "
            f"`{operation['path']}` · `{operation['operation_id']}`"
        )
    lines.extend(
        [
            "",
            "## 边界",
            "",
            "本清单只记录人工对知识变更集的决定，不改变数据库事实、评分、动作信号、每日简报或回测。",
            "回退使用已登记的前像快照与当前文件哈希；不要手动修改本清单来伪造回退状态。",
            "",
        ]
    )
    return "\n".join(lines)


def _validate_decision_preview(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
) -> dict[str, Any]:
    result = build_knowledge_patch_preview(relation_id=relation_id, vault_path=vault_path, as_of=as_of)
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("变更集已过期：Vault 页面哈希或预览输入发生变化，请重新生成预览")
    if result.get("status") != "previewed":
        raise ValueError("只有无冲突的 previewed 变更集才能采纳")
    return result


def _accepted_change_set_result(change_set: dict[str, Any]) -> dict[str, Any]:
    operations = list(change_set.get("operations") or [])
    write_operations = [item for item in operations if item.get("decision") == "accepted"]
    return {
        "status": "accepted",
        "preview_only": False,
        "write_performed": False,
        "lifecycle": "generated -> linted -> previewed -> accepted",
        "change_set_id": change_set["change_set_id"],
        "base_fingerprint": change_set.get("base_fingerprint"),
        "scope_type": change_set.get("scope_type") or "relation",
        "relation_id": change_set["relation_id"],
        "relation_ids": change_set.get("relation_ids") or [change_set["relation_id"]],
        "evidence_id": change_set.get("evidence_id"),
        "evidence_ids": change_set.get("evidence_ids") or ([change_set["evidence_id"]] if change_set.get("evidence_id") else []),
        "as_of": change_set.get("as_of"),
        "operations": operations,
        "conflicts": [],
        "counts": {
            "operation_count": len(operations),
            "relation_count": len(change_set.get("relation_ids") or [change_set["relation_id"]]),
            "evidence_count": len(change_set.get("evidence_ids") or ([change_set["evidence_id"]] if change_set.get("evidence_id") else [])),
            "create_count": sum(item.get("action") == "create" for item in operations),
            "link_proposal_count": sum(item.get("action") in {"create_page_link", "propose_page_link"} for item in operations),
            "root_document_update_count": sum(
                item.get("operation_type") in {"vault_index_update", "vault_log_append"}
                and item.get("action") != "unchanged"
                for item in operations
            ),
            "unchanged_count": sum(item.get("action") in {"unchanged", "link_present"} for item in operations),
            "conflict_count": 0,
        },
        "policy": [
            "变更集已经采纳；本次请求保持幂等，不重复写入 Vault。",
            "如需撤销，请使用当前页面的回退按钮。",
        ],
        "manifest_path": change_set.get("manifest_path"),
        "written_paths": [],
        "snapshot_paths": [],
        "rollback_available": bool(write_operations) and get_change_set_rollback_availability(change_set["change_set_id"]),
    }


def _accept_preview_result(*, result: dict[str, Any], root: Path, change_set_id: str) -> dict[str, Any]:
    write_actions = {"create", "create_page_link", "propose_page_link", "append", "update"}
    for operation in result.get("operations") or []:
        if operation["action"] not in write_actions:
            continue
        _, current_hash = _read_page(root, str(operation["path"]))
        if current_hash != operation.get("base_sha256"):
            mark_knowledge_change_set_expired(change_set_id)
            raise ValueError(f"变更集已过期，页面发生变化：{operation['path']}")

    registered = register_knowledge_change_set(result, str(root))
    if registered and registered.get("status") not in {"previewed", "conflicted"}:
        raise ValueError("变更集已经处理或过期，不能重复采纳")

    snapshots = prepare_change_set_snapshots(result, str(root))
    persist_change_set_snapshots(change_set_id, snapshots)

    written: list[str] = []
    manifest = _manifest_path(root, change_set_id)
    file_journal: list[tuple[Path, str | None]] = []
    manifest_before = manifest.read_text(encoding="utf-8") if manifest.is_file() else None
    try:
        for operation in result.get("operations") or []:
            if operation["action"] not in write_actions:
                continue
            target = (root / str(operation["path"])).resolve()
            previous, previous_hash = _read_page(root, str(operation["path"]))
            file_journal.append((target, previous if previous_hash else None))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(operation.get("content") or ""), encoding="utf-8", newline="\n")
            written.append(str(operation["path"]))

        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(
            _manifest_markdown(result=result, status="accepted", manifest_path=manifest),
            encoding="utf-8",
            newline="\n",
        )
    except OSError as exc:
        for target, previous in reversed(file_journal):
            if previous is None:
                if target.exists():
                    target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(previous, encoding="utf-8", newline="\n")
        if manifest_before is None:
            if manifest.exists():
                manifest.unlink()
        else:
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text(manifest_before, encoding="utf-8", newline="\n")
        raise ValueError(f"变更集写入失败，已恢复本轮文件：{exc}") from exc
    decide_knowledge_change_set(
        change_set_id,
        status="accepted",
        manifest_path=str(manifest.relative_to(root)),
    )
    return {
        **result,
        "status": "accepted",
        "preview_only": False,
        "write_performed": bool(written),
        "manifest_path": str(manifest.relative_to(root)),
        "written_paths": written,
        "snapshot_paths": [item["snapshot_path"] for item in snapshots if item.get("snapshot_path")],
        "rollback_available": bool(snapshots),
        "lifecycle": "generated -> linted -> previewed -> accepted",
    }


def accept_knowledge_patch(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
    confirm_write: bool,
) -> dict[str, Any]:
    """Apply one fresh, hash-validated preview and record the decision in Vault."""

    if not confirm_write:
        raise ValueError("必须明确确认写入 Vault")
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id, include_operations=True)
    if existing and existing.get("status") == "accepted":
        stored_root = Path(str(existing["vault_path"])).expanduser().resolve()
        if stored_root != root:
            raise ValueError("vault_path 与已采纳变更集登记路径不一致")
        return _accepted_change_set_result(existing)
    result = _validate_decision_preview(
        relation_id=relation_id,
        vault_path=str(root),
        as_of=as_of,
        change_set_id=change_set_id,
    )
    return _accept_preview_result(result=result, root=root, change_set_id=change_set_id)


def reject_knowledge_patch(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
) -> dict[str, Any]:
    """Record a rejection without changing Source or knowledge pages."""

    root = _vault_root(vault_path)
    result = build_knowledge_patch_preview(relation_id=relation_id, vault_path=str(root), as_of=as_of)
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("变更集已过期：请重新生成预览后再处理")
    registered = register_knowledge_change_set(result, str(root))
    if registered and registered.get("status") not in {"previewed", "conflicted"}:
        raise ValueError("变更集已经处理或过期，不能重复拒绝")
    manifest = _manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(_manifest_markdown(result=result, status="rejected", manifest_path=manifest), encoding="utf-8", newline="\n")
    decide_knowledge_change_set(
        change_set_id,
        status="rejected",
        manifest_path=str(manifest.relative_to(root)),
    )
    return {
        **result,
        "status": "rejected",
        "preview_only": False,
        "write_performed": False,
        "manifest_path": str(manifest.relative_to(root)),
        "written_paths": [],
        "lifecycle": "generated -> linted -> previewed -> rejected",
    }


def _validate_batch_decision_preview(
    *,
    relation_ids: list[str],
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
) -> dict[str, Any]:
    result = build_knowledge_patch_batch_preview(
        relation_ids=relation_ids,
        vault_path=vault_path,
        as_of=as_of,
    )
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("变更集已过期：Vault 页面哈希或批量关系输入发生变化，请重新生成预览")
    if result.get("status") != "previewed":
        raise ValueError("只有无冲突的 previewed 批量变更集才能采纳")
    return result


def accept_knowledge_patch_batch(
    *,
    relation_ids: list[str],
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
    confirm_write: bool,
) -> dict[str, Any]:
    if not confirm_write:
        raise ValueError("必须明确确认写入 Vault")
    root = _vault_root(vault_path)
    existing = get_knowledge_change_set(change_set_id, include_operations=True)
    if existing and existing.get("status") == "accepted":
        stored_root = Path(str(existing["vault_path"])).expanduser().resolve()
        if stored_root != root:
            raise ValueError("vault_path 与已采纳变更集登记路径不一致")
        return _accepted_change_set_result(existing)
    result = _validate_batch_decision_preview(
        relation_ids=relation_ids,
        vault_path=str(root),
        as_of=as_of,
        change_set_id=change_set_id,
    )
    return _accept_preview_result(result=result, root=root, change_set_id=change_set_id)


def reject_knowledge_patch_batch(
    *,
    relation_ids: list[str],
    vault_path: str,
    as_of: str | None,
    change_set_id: str,
) -> dict[str, Any]:
    root = _vault_root(vault_path)
    result = build_knowledge_patch_batch_preview(
        relation_ids=relation_ids,
        vault_path=str(root),
        as_of=as_of,
    )
    if result.get("change_set_id") != change_set_id:
        mark_knowledge_change_set_expired(change_set_id)
        raise ValueError("变更集已过期：请重新生成批量预览后再处理")
    registered = register_knowledge_change_set(result, str(root))
    if registered and registered.get("status") not in {"previewed", "conflicted"}:
        raise ValueError("变更集已经处理或过期，不能重复拒绝")
    manifest = _manifest_path(root, change_set_id)
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(
        _manifest_markdown(result=result, status="rejected", manifest_path=manifest),
        encoding="utf-8",
        newline="\n",
    )
    decide_knowledge_change_set(
        change_set_id,
        status="rejected",
        manifest_path=str(manifest.relative_to(root)),
    )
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
    "accept_knowledge_patch",
    "accept_knowledge_patch_batch",
    "build_knowledge_patch_batch_preview",
    "build_knowledge_patch_preview",
    "reject_knowledge_patch",
    "reject_knowledge_patch_batch",
]
