from __future__ import annotations

import json
import hashlib
import re
from datetime import date
from pathlib import Path
from typing import Any

from app.evidence.repository import get_evidence_relation_context
from app.knowledge.eligibility import is_knowledge_eligible


def _text(value: Any) -> str:
    return str(value or "").strip()


def _date_text(value: Any) -> str | None:
    raw = _text(value)
    if not raw:
        return None
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except ValueError:
            return None
    return None


def _yaml_string(value: Any) -> str:
    return json.dumps(_text(value), ensure_ascii=False)


def _yaml_list(values: Any) -> str:
    return json.dumps(_clean_list(values), ensure_ascii=False)


def _clean_list(values: Any) -> list[str]:
    items = values if isinstance(values, list) else []
    cleaned: list[str] = []
    for item in items:
        value = _text(item)
        if not value or value.lower() in {"none", "null", "nan"}:
            continue
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


def _slug(value: str) -> str:
    normalized = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value, flags=re.UNICODE).strip("-")
    return normalized[:48] or "untitled"


def _source_kind(evidence_type: str) -> str:
    value = evidence_type.lower()
    if value == "news_policy_article":
        return "News"
    if "policy" in value or "announcement" in value:
        return "Policy"
    if "overseas" in value:
        return "Overseas"
    return "News"


def _source_record(context: dict[str, Any]) -> dict[str, Any]:
    article = context.get("source_article")
    if isinstance(article, dict):
        return article
    evidence = context.get("evidence")
    return evidence if isinstance(evidence, dict) else {}


def _visible_at_as_of(relation: dict[str, Any], source: dict[str, Any], as_of: str | None) -> bool:
    if not as_of:
        return True
    cutoff = _date_text(as_of)
    if cutoff is None:
        raise ValueError("as_of must be an ISO date")
    published = _date_text(source.get("published_at"))
    event_date = _date_text(source.get("event_date"))
    if published and published > cutoff:
        return False
    if event_date and event_date > cutoff:
        return False
    source_metadata = source.get("source_metadata") or {}
    for observed in (source.get("first_seen_at"), source_metadata.get("available_time"),
                     source_metadata.get("available_date")):
        observed_date = _date_text(observed)
        if observed_date and observed_date > cutoff:
            return False
    valid_from = _date_text(relation.get("valid_from"))
    valid_to = _date_text(relation.get("valid_to"))
    if valid_from and valid_from > cutoff:
        return False
    if valid_to and valid_to < cutoff:
        return False
    return True


def build_obsidian_source_preview(*, relation_id: str, as_of: str | None = None) -> dict[str, Any]:
    """Render one confirmed evidence relation as a deterministic source page.

    This function only returns a document representation. It never creates a
    directory, writes a file, calls an LLM, or updates a V2 table.
    """

    context = get_evidence_relation_context(relation_id, as_of=as_of)
    if context is None:
        raise ValueError(f"relation_id does not exist: {relation_id}")
    relation = context.get("relation") or {}
    if not is_knowledge_eligible(relation):
        raise ValueError("only confirmed impact or background relations can generate an Obsidian source preview")
    evidence = context.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("source evidence does not exist")
    source = _source_record(context)
    if not _visible_at_as_of(relation, source, as_of):
        raise ValueError("source relation is not visible at the requested as_of")

    evidence_id = _text(evidence.get("evidence_id"))
    title = _text(source.get("title")) or _text(evidence.get("title")) or evidence_id
    event_date = (
        _date_text(source.get("event_date"))
        or _date_text(source.get("published_at"))
        or _date_text(relation.get("valid_from"))
        or _date_text(as_of)
        or "undated"
    )
    evidence_type = _text(evidence.get("evidence_type")) or "news"
    text_quality = context.get("text_quality") or {
        "level": "metadata_only",
        "label": "仅有元数据",
        "body_available": False,
        "citation_ready": False,
        "reason": "未读取到文本质量信息。",
    }
    source_news_id = _text(source.get("news_id"))
    source_metadata = source.get("source_metadata") or {}
    doc_id = f"source_{evidence_id}"
    relative_path = (
        f"01_Sources/{_source_kind(evidence_type)}/{event_date[:4]}/{event_date[5:7]}/"
        f"{event_date}__source__{evidence_id}__{_slug(title)}.md"
    )
    related_domains = _clean_list(evidence.get("related_domain_ids"))
    related_themes = _clean_list(evidence.get("related_themes"))
    related_chain_nodes = _clean_list(evidence.get("related_chain_nodes"))
    related_stocks = _clean_list(evidence.get("related_stocks"))
    target_type = _text(relation.get("target_type"))
    target_id = _text(relation.get("target_id"))
    content = _text(source.get("content"))
    summary = _text(source.get("summary")) or _text(evidence.get("summary"))
    frontmatter = {
        "doc_id": doc_id,
        "doc_type": "source",
        "evidence_id": evidence_id,
        "relation_id": _text(relation.get("relation_id")),
        "relation_status": "confirmed",
        "relevance_class": (relation.get("relevance") or {}).get("relevance_class"),
        "source_news_id": source_news_id or None,
        "source_id": _text(source.get("source_id")) or _text(evidence.get("source_provider")),
        "source_url": source.get("url") or evidence.get("url"),
        "published_at": source.get("published_at") or evidence.get("published_at"),
        "event_date": event_date if event_date != "undated" else None,
        "fetched_at": source.get("fetched_at") or evidence.get("fetched_at"),
        "domain_ids": related_domains,
        "theme_ids": related_themes,
        "chain_node_ids": related_chain_nodes,
        "stock_codes": related_stocks,
        "relation_target_type": target_type,
        "relation_target_id": target_id,
        "quality_status": text_quality.get("level"),
        "content_hash": f"sha256:{_text(evidence.get('content_hash'))}" if _text(evidence.get("content_hash")) else None,
        "sync_status": "preview",
    }
    if source_metadata:
        frontmatter["published_at"] = source.get("published_at")
        frontmatter["source_published_time"] = source_metadata.get("publish_time")
        frontmatter.update({key: source_metadata.get(key) for key in (
            "publish_precision", "available_time", "available_rule", "source_timezone", "body_completeness")})
    frontmatter_lines = ["---"]
    for key, value in frontmatter.items():
        if isinstance(value, list):
            frontmatter_lines.append(f"{key}: {_yaml_list(value)}")
        elif value is None:
            frontmatter_lines.append(f"{key}: null")
        else:
            frontmatter_lines.append(f"{key}: {_yaml_string(value)}")
    frontmatter_lines.append("---")

    body = [f"# {title}", "", "## 原文摘要", "", summary or "当前来源没有保存摘要。", "", "## 原文正文", ""]
    if content and text_quality.get("body_available"):
        if source_metadata.get("body_completeness") == "unspecified":
            body.append("以下为已保存的来源正文，完整性未确认。")
        body.append(content)
    else:
        body.append("当前来源未提供可读取的独立正文；本页不将摘要伪装为原文。")
    body.extend(
        [
            "",
            "## 来源与证据",
            "",
            f"- 证据 ID：`{evidence_id}`",
            f"- 关系 ID：`{_text(relation.get('relation_id'))}`",
            f"- 关系类型：`{_text(relation.get('relation_type'))}`",
            f"- 文本质量：`{_text(text_quality.get('level'))}` · { _text(text_quality.get('reason')) }",
            f"- 来源：{_text(source.get('source')) or _text(evidence.get('source_name')) or _text(evidence.get('source_provider'))}",
        ]
    )
    if source.get("url") or evidence.get("url"):
        body.append(f"- 原文链接：{source.get('url') or evidence.get('url')}")

    return {
        "preview_only": True,
        "write_performed": False,
        "source_policy": "confirmed_relation_source_preview",
        "doc_id": doc_id,
        "relative_path": relative_path,
        "frontmatter": frontmatter,
        "markdown": "\n".join([*frontmatter_lines, "", *body]) + "\n",
        "text_quality": text_quality,
        "relation": relation,
    }


def export_obsidian_source(
    *,
    relation_id: str,
    vault_path: str,
    as_of: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Write one confirmed source preview to an explicitly selected Vault.

    The caller chooses the Vault root. The renderer controls the relative path,
    so an export cannot select an arbitrary filename. Existing files are
    idempotent when their content is identical and become conflicts otherwise.
    """

    from app.knowledge.vault_guard import assert_managed_vault_path

    root = assert_managed_vault_path(str(vault_path or "").strip())

    preview = build_obsidian_source_preview(relation_id=relation_id, as_of=as_of)
    frontmatter = dict(preview["frontmatter"])
    frontmatter["sync_status"] = "exported"
    markdown = str(preview["markdown"]).replace(
        'sync_status: "preview"',
        'sync_status: "exported"',
        1,
    )
    root_resolved = root.resolve()
    target = root / str(preview["relative_path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    target_resolved = target.resolve()
    try:
        target_resolved.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError("generated source path escapes vault_path") from exc

    digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    status = "created"
    write_performed = True
    if target_resolved.exists():
        existing = target_resolved.read_text(encoding="utf-8")
        if existing == markdown:
            status = "unchanged"
            write_performed = False
        elif not overwrite:
            raise ValueError("target file exists with different content; set overwrite=true to replace it")
        else:
            status = "updated"

    if write_performed:
        with target_resolved.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(markdown)

    return {
        **preview,
        "preview_only": False,
        "write_performed": write_performed,
        "source_policy": "confirmed_relation_source_export",
        "frontmatter": frontmatter,
        "markdown": markdown,
        "export_status": status,
        "vault_path": str(root_resolved),
        "absolute_path": str(target_resolved),
        "markdown_sha256": digest,
        "overwrite": bool(overwrite),
    }


__all__ = ["build_obsidian_source_preview", "export_obsidian_source"]
