from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.evidence.impact_summary import build_text_impact_summary


_TARGET_FOLDERS = {
    "domain": "Domains",
    "theme": "Themes",
    "chain_node": "ChainNodes",
    "stock": "Stocks",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _yaml_string(value: Any) -> str:
    return json.dumps(_text(value), ensure_ascii=False)


def _yaml_list(values: Any) -> str:
    items = values if isinstance(values, list) else []
    unique: list[str] = []
    for item in items:
        value = _text(item)
        if value and value not in unique:
            unique.append(value)
    return json.dumps(unique, ensure_ascii=False)


def _slug(value: str) -> str:
    normalized = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value, flags=re.UNICODE).strip("-")
    return normalized[:80] or "untitled"


def _pct(value: Any) -> str:
    return f"{float(value or 0.0) * 100:.1f}%"


def _ordered_items(summary: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return sorted(
        [item for item in summary.get(key) or [] if isinstance(item, dict)],
        key=lambda item: (
            _text(item.get("event_date")) or "9999-99-99",
            _text(item.get("relation_id")),
            _text(item.get("snapshot_id")),
        ),
    )


def _item_lines(items: list[dict[str, Any]], *, empty_text: str) -> list[str]:
    if not items:
        return [empty_text]
    lines: list[str] = []
    for item in items:
        evidence_ids = ", ".join(_text(value) for value in item.get("evidence_ids") or [] if _text(value)) or "未绑定"
        lines.extend(
            [
                f"- **{_text(item.get('direction'))} · {_text(item.get('transmission_stage'))}** · "
                f"关系 `{_text(item.get('relation_id'))}` · 证据 `{evidence_ids}`",
                f"  - 事件日：{_text(item.get('event_date')) or '未标注'}；锚点：{_text(item.get('anchor_as_of')) or '未标注'}；"
                f"有效贡献：{_pct(item.get('contribution'))}；衰减：{_pct(item.get('time_decay'))}",
            ]
        )
        for mechanism in item.get("mechanisms") or []:
            if not isinstance(mechanism, dict):
                continue
            statement = _text(mechanism.get("statement")) or "暂无机制陈述"
            lines.append(
                f"  - 机制：{_text(mechanism.get('mechanism')) or '未标注'} · {statement}"
            )
        for risk in item.get("unknowns_and_risks") or []:
            if isinstance(risk, dict) and _text(risk.get("statement")):
                lines.append(f"  - 待验证：{_text(risk.get('statement'))}")
    return lines


def _summary_relative_path(*, target_type: str, target_id: str) -> str:
    folder = _TARGET_FOLDERS[target_type]
    return f"02_Knowledge/ImpactSummaries/{folder}/{_slug(target_id)}.md"


def build_obsidian_impact_summary_preview(
    *,
    target_type: str,
    target_id: str,
    as_of: str,
    limit: int = 500,
) -> dict[str, Any]:
    normalized_type = _text(target_type)
    normalized_id = _text(target_id)
    if normalized_type not in _TARGET_FOLDERS:
        raise ValueError("target_type must be domain, theme, chain_node, or stock")
    if not normalized_id:
        raise ValueError("target_id is required")

    summary = build_text_impact_summary(
        as_of=as_of,
        target_type=normalized_type,
        target_id=normalized_id,
        limit=limit,
    )
    headline = summary["headline"]
    relation_ids = sorted({
        _text(item.get("relation_id"))
        for key in ("supporting_evidence", "constraining_evidence", "unresolved_evidence")
        for item in summary.get(key) or []
        if _text(item.get("relation_id"))
    })
    evidence_ids = sorted({
        _text(evidence_id)
        for key in ("supporting_evidence", "constraining_evidence", "unresolved_evidence")
        for item in summary.get(key) or []
        for evidence_id in item.get("evidence_ids") or []
        if _text(evidence_id)
    })
    doc_id = f"impact_summary_{normalized_type}_{_slug(normalized_id)}"
    relative_path = _summary_relative_path(target_type=normalized_type, target_id=normalized_id)
    frontmatter = {
        "doc_id": doc_id,
        "doc_type": "object_impact_summary",
        "summary_version": summary["summary_version"],
        "target_type": normalized_type,
        "target_id": normalized_id,
        "as_of": summary["as_of"],
        "status": summary["status"],
        "directional_state": headline["directional_state"],
        "formal_score_impact": False,
        "relation_ids": relation_ids,
        "evidence_ids": evidence_ids,
        "sync_status": "preview",
    }
    frontmatter_lines = ["---"]
    for key, value in frontmatter.items():
        if isinstance(value, list):
            frontmatter_lines.append(f"{key}: {_yaml_list(value)}")
        elif isinstance(value, bool):
            frontmatter_lines.append(f"{key}: {'true' if value else 'false'}")
        else:
            frontmatter_lines.append(f"{key}: {_yaml_string(value)}")
    frontmatter_lines.append("---")

    body = [
        f"# {_text(target_id)} · 文本影响摘要",
        "",
        f"> 观察截面：{summary['as_of']} · 版本：{summary['summary_version']}",
        "> 本页是跨来源派生摘要，不是原文；不影响正式评分、催化事件、动作信号、每日简报或回测。",
        "",
        "## 当前结论",
        "",
        f"- 状态：`{summary['status']}` · 方向：`{headline['directional_state']}`",
        f"- 支持压力：{_pct(headline['positive_pressure'])} · 约束压力：{_pct(headline['negative_pressure'])}",
        f"- 净压力：{_pct(headline['net_pressure'])} · 冲突度：{_pct(headline['conflict_ratio'])}",
        f"- 关系：{headline['relation_count']} 条 · 快照：{headline['snapshot_count']} 条 · 证据：{headline['evidence_count']} 条",
        "",
        "## 支持证据",
        "",
        *_item_lines(_ordered_items(summary, "supporting_evidence"), empty_text="当前没有支持证据。"),
        "",
        "## 约束证据",
        "",
        *_item_lines(_ordered_items(summary, "constraining_evidence"), empty_text="当前没有约束证据。"),
        "",
        "## 未决证据",
        "",
        *_item_lines(_ordered_items(summary, "unresolved_evidence"), empty_text="当前没有未决证据。"),
        "",
        "## 规则边界",
        "",
        "- 同一对象可以同时存在不同方向的证据；净压力不等于没有证据。",
        "- 同一来源内的 `effects[]` 只作为机制拆解，不重复计入证据数量。",
        "- 该页由数据库事实和解释锚点确定性生成；Obsidian 只保存人工选择的知识资料，不是事实主库。",
        "",
    ]
    return {
        "preview_only": True,
        "write_performed": False,
        "source_policy": "object_impact_summary_preview",
        "doc_id": doc_id,
        "relative_path": relative_path,
        "frontmatter": frontmatter,
        "markdown": "\n".join([*frontmatter_lines, "", *body]) + "\n",
        "summary": summary,
    }


def _vault_root(vault_path: str) -> Path:
    from app.knowledge.vault_guard import assert_managed_vault_path

    return assert_managed_vault_path(_text(vault_path))


def export_obsidian_impact_summary(
    *,
    target_type: str,
    target_id: str,
    as_of: str,
    vault_path: str,
    overwrite: bool = False,
    limit: int = 500,
) -> dict[str, Any]:
    root = _vault_root(vault_path)
    preview = build_obsidian_impact_summary_preview(
        target_type=target_type,
        target_id=target_id,
        as_of=as_of,
        limit=limit,
    )
    markdown = str(preview["markdown"]).replace(
        'sync_status: "preview"',
        'sync_status: "exported"',
        1,
    )
    target = (root / str(preview["relative_path"])).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError("generated summary path escapes vault_path") from exc
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise ValueError(
            "Vault path is not writable; run the backend as the Windows user who owns the Vault "
            "or grant that user Modify permission"
        ) from exc

    status = "created"
    write_performed = True
    if target.exists():
        try:
            existing = target.read_text(encoding="utf-8")
        except PermissionError as exc:
            raise ValueError(
                "Vault target file is not readable; grant the backend user read permission"
            ) from exc
        if existing == markdown:
            status = "unchanged"
            write_performed = False
        elif not overwrite:
            raise ValueError("target file exists with different content; set overwrite=true to replace it")
        else:
            status = "updated"
    if write_performed:
        try:
            target.write_text(markdown, encoding="utf-8", newline="\n")
        except PermissionError as exc:
            raise ValueError(
                "Vault target file is not writable; close file locks and grant the backend user Modify permission"
            ) from exc

    digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
    frontmatter = dict(preview["frontmatter"])
    frontmatter["sync_status"] = "exported"
    return {
        **preview,
        "preview_only": False,
        "write_performed": write_performed,
        "source_policy": "object_impact_summary_export",
        "frontmatter": frontmatter,
        "markdown": markdown,
        "export_status": status,
        "vault_path": str(root),
        "absolute_path": str(target),
        "markdown_sha256": digest,
        "overwrite": bool(overwrite),
    }


__all__ = ["build_obsidian_impact_summary_preview", "export_obsidian_impact_summary"]
