from __future__ import annotations

import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from app.db.connection import get_project_root


_ROOT_FILES = ("README.md", "SCHEMA.md", "index.md", "log.md")
_IGNORED_ROOT_FILES = {"README.md", "SCHEMA.md", "index.md", "log.md", "欢迎.md", "创建链接.md"}
_SOURCE_REQUIRED_FIELDS = (
    "doc_id",
    "doc_type",
    "evidence_id",
    "relation_id",
    "relation_status",
    "source_id",
    "quality_status",
    "sync_status",
)
_MARKDOWN_LINK_RE = re.compile(r"(?<!!)!?\[[^\]]*\]\(([^)]+)\)")
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]")
_ROOT_EVIDENCE_MARKER_RE = re.compile(r"<!--\s*serendipity:(index|log):([^\s>]+)\s*-->")
_ROOT_RELATION_RE = re.compile(r"relation\s+`([^`]+)`")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _finding(
    severity: str,
    category: str,
    message: str,
    *,
    path: str | None = None,
    line: int | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "severity": severity,
        "category": category,
        "message": message,
        "path": path,
        "line": line,
        "details": details or {},
    }


def _vault_root(vault_path: str) -> Path:
    raw = _text(vault_path)
    if not raw:
        raise ValueError("vault_path is required")
    from app.knowledge.vault_guard import assert_managed_vault_path

    return assert_managed_vault_path(raw)


def _as_of(value: str | None) -> str | None:
    raw = _text(value)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError("as_of must be an ISO date") from exc


def _relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root).as_posix()


def _read_frontmatter(text: str) -> tuple[dict[str, Any] | None, int | None, str | None]:
    if not text.startswith("---"):
        return None, None, "frontmatter block is missing"
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, 1, "frontmatter must start with ---"
    closing = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if closing is None:
        return None, len(lines), "frontmatter closing --- is missing"
    try:
        value = yaml.safe_load("\n".join(lines[1:closing]))
    except yaml.YAMLError as exc:
        return None, 1, f"frontmatter YAML is invalid: {exc}"
    if not isinstance(value, dict):
        return None, 1, "frontmatter must parse to a mapping"
    return value, None, None


def _resolve_markdown_target(root: Path, current: Path, raw_target: str) -> Path | None:
    target = raw_target.strip().split("#", 1)[0].split("?", 1)[0].strip()
    if not target or target.startswith(("http://", "https://", "mailto:", "#")):
        return None
    candidate = (current.parent / target).resolve()
    if candidate.exists():
        return candidate
    if not target.lower().endswith(".md"):
        candidate = (current.parent / f"{target}.md").resolve()
        if candidate.exists():
            return candidate
    return candidate


def _resolve_wikilink(root: Path, current: Path, raw_target: str) -> Path | None:
    target = raw_target.strip()
    if not target:
        return None
    candidate = _resolve_markdown_target(root, current, target)
    if candidate and candidate.exists():
        return candidate
    name = target.rsplit("/", 1)[-1]
    if not name.lower().endswith(".md"):
        name = f"{name}.md"
    matches = list(root.rglob(name))
    return matches[0].resolve() if len(matches) == 1 else (candidate or (root / name).resolve())


def _existing_db_evidence_state() -> tuple[set[str], set[str], dict[str, str], str | None]:
    db_path = get_project_root() / "data" / "serendipity_v2.db"
    if not db_path.exists():
        return set(), set(), {}, "V2 database file is not available"
    import sqlite3

    try:
        conn = sqlite3.connect(db_path)
        try:
            evidence_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='raw_evidence_v2'"
            ).fetchone()
            relation_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_relation_v2'"
            ).fetchone()
            relevance_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='evidence_relation_relevance_v2'"
            ).fetchone()
            if not evidence_table or not relation_table or not relevance_table:
                return set(), set(), {}, "V2 evidence tables are not available"
            evidence_ids = {str(row[0]) for row in conn.execute("SELECT evidence_id FROM raw_evidence_v2")}
            rows = conn.execute(
                "SELECT r.relation_id, r.review_status, "
                "CASE WHEN e.evidence_type='news_policy_article' THEN "
                "CASE WHEN m.processing_status='succeeded' THEN m.match_result ELSE 'unmatched' END "
                "ELSE rr.relevance_class END AS relevance_class "
                "FROM evidence_relation_v2 r "
                "LEFT JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
                "LEFT JOIN news_object_match_v2 m ON m.relation_id=r.relation_id "
                "LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=r.relation_id"
            ).fetchall()
            confirmed_relation_ids = {
                str(row[0]) for row in rows if str(row[1] or "") == "confirmed"
            }
            relevance_by_relation = {
                str(row[0]): str(row[2] or "unmatched")
                for row in rows
                if str(row[1] or "") == "confirmed"
            }
            tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'news_policy_raw_v2' in tables:
                evidence_ids.update(str(r[0]) for r in conn.execute('SELECT news_id FROM news_policy_raw_v2'))
            if {'standard_text_relation_v2', 'news_standard_reading_v2'} <= tables:
                standard = {str(r[0]) for r in conn.execute('SELECT r.relation_id FROM standard_text_relation_v2 r '
                    "JOIN news_standard_reading_v2 n USING(reading_id) WHERE n.status='succeeded'")}
                confirmed_relation_ids.update(standard)
                relevance_by_relation.update({key: 'standard_text' for key in standard})
            return evidence_ids, confirmed_relation_ids, relevance_by_relation, None
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return set(), set(), {}, f"V2 evidence database check failed: {exc}"


def scan_vault(*, vault_path: str, as_of: str | None = None) -> dict[str, Any]:
    """Run a read-only integrity scan over an Obsidian Vault."""

    root = _vault_root(vault_path)
    cutoff = _as_of(as_of)
    files = sorted(
        path
        for path in root.rglob("*.md")
        if ".obsidian" not in path.parts and path.is_file()
    )
    relative_files = {_relative(root, path): path for path in files}
    active_files = [
        path for path in files if not _relative(root, path).startswith("05_Review/")
    ]
    active_relative_files = {_relative(root, path): path for path in active_files}
    findings: list[dict[str, Any]] = []
    connected: set[str] = set()
    doc_ids: dict[str, list[str]] = {}
    source_evidence_paths: dict[str, list[str]] = {}
    source_relation_paths: dict[str, list[str]] = {}
    page_evidence_refs: dict[str, list[str]] = {}
    page_relation_refs: dict[str, list[str]] = {}
    source_page_count = 0
    link_count = 0
    root_evidence_marker_count = 0

    for required in _ROOT_FILES:
        if required not in relative_files:
            findings.append(_finding("error", "missing_root_file", f"缺少固定入口文件：{required}", path=required))

    db_evidence_ids, db_relation_ids, db_relevance_by_relation, db_error = _existing_db_evidence_state()

    for path in active_files:
        relative_path = _relative(root, path)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            findings.append(_finding("error", "file_read_failed", f"文件无法读取：{exc}", path=relative_path))
            continue

        frontmatter, frontmatter_line, frontmatter_error = _read_frontmatter(text)
        if frontmatter_error and relative_path.startswith("01_Sources/") and path.name != "README.md":
            findings.append(_finding("error", "frontmatter_invalid", frontmatter_error, path=relative_path, line=frontmatter_line))
        elif frontmatter:
            doc_id = _text(frontmatter.get("doc_id"))
            evidence_id = _text(frontmatter.get("evidence_id"))
            doc_type = _text(frontmatter.get("doc_type"))
            relation_id = _text(frontmatter.get("relation_id"))
            if doc_id:
                doc_ids.setdefault(doc_id, []).append(relative_path)
            if relative_path.startswith("01_Sources/") and doc_type == "source" and evidence_id:
                source_evidence_paths.setdefault(evidence_id, []).append(relative_path)
                if relation_id:
                    source_relation_paths.setdefault(relation_id, []).append(relative_path)
            else:
                evidence_refs = [evidence_id] if evidence_id else []
                raw_evidence_refs = frontmatter.get("evidence_ids")
                if isinstance(raw_evidence_refs, list):
                    evidence_refs.extend(_text(value) for value in raw_evidence_refs if _text(value))
                relation_refs = [relation_id] if relation_id else []
                raw_relation_refs = frontmatter.get("relation_ids")
                if isinstance(raw_relation_refs, list):
                    relation_refs.extend(_text(value) for value in raw_relation_refs if _text(value))
                if evidence_refs:
                    page_evidence_refs[relative_path] = list(dict.fromkeys(evidence_refs))
                if relation_refs:
                    page_relation_refs[relative_path] = list(dict.fromkeys(relation_refs))

            if doc_type == "knowledge_summary_proposal" and relation_id and not db_error:
                relevance_class = db_relevance_by_relation.get(relation_id)
                if relevance_class not in {"direct", "indirect"}:
                    findings.append(
                        _finding(
                            "warning",
                            "stale_knowledge_summary_relation",
                            "知识摘要关系当前不再是已确认的直接或间接影响；页面保留为历史资料，不应作为当前影响依据",
                            path=relative_path,
                            details={"relation_id": relation_id, "relevance_class": relevance_class or "not_confirmed"},
                        )
                    )

            if relative_path.startswith("01_Sources/") and path.name != "README.md":
                source_page_count += 1
                required = _SOURCE_REQUIRED_FIELDS
                if frontmatter.get('source_kind') == 'standard_news':
                    # Canonical news is shared by several independent standard relations.
                    required = tuple(field for field in required if field != 'relation_id') + ('news_id', 'content_sha256')
                missing_fields = [field for field in required if not _text(frontmatter.get(field))]
                if missing_fields:
                    findings.append(
                        _finding(
                            "error",
                            "source_frontmatter_incomplete",
                            f"Source 页面缺少 Frontmatter 字段：{', '.join(missing_fields)}",
                            path=relative_path,
                            details={"missing_fields": missing_fields},
                        )
                    )
                if _text(frontmatter.get("doc_type")) != "source":
                    findings.append(_finding("warning", "source_doc_type_mismatch", "01_Sources 页面 doc_type 应为 source", path=relative_path))
                if db_error:
                    findings.append(_finding("warning", "database_check_unavailable", db_error, path=relative_path))
                else:
                    if evidence_id and evidence_id not in db_evidence_ids:
                        findings.append(_finding("error", "source_evidence_missing", "Source 页面 evidence_id 不存在于数据库", path=relative_path, details={"evidence_id": evidence_id}))
                    if relation_id and relation_id not in db_relation_ids:
                        findings.append(_finding("error", "source_relation_missing", "Source 页面 relation_id 不存在于已确认关系", path=relative_path, details={"relation_id": relation_id}))
                if cutoff:
                    for field in ("event_date", "published_at"):
                        value = _text(frontmatter.get(field))[:10]
                        if value and value > cutoff:
                            findings.append(_finding("warning", "future_source", f"Source 页面 {field} 晚于检查截面 {cutoff}", path=relative_path, details={"field": field, "value": value, "as_of": cutoff}))
            elif relative_path not in _IGNORED_ROOT_FILES and not relative_path.endswith("/README.md") and not frontmatter:
                findings.append(_finding("info", "page_without_frontmatter", "页面没有 Frontmatter；非 Source 页面暂不阻断", path=relative_path))

        for line_number, line in enumerate(text.splitlines(), start=1):
            for match in _MARKDOWN_LINK_RE.finditer(line):
                raw_target = match.group(1).strip()
                if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                link_count += 1
                target = _resolve_markdown_target(root, path, raw_target)
                if target is None or not target.exists() or root not in target.parents and target != root:
                    findings.append(_finding("error", "broken_link", f"Markdown 链接不存在：{raw_target}", path=relative_path, line=line_number, details={"target": raw_target}))
                else:
                    connected.add(relative_path)
                    connected.add(_relative(root, target))
            for match in _WIKILINK_RE.finditer(line):
                raw_target = match.group(1).strip()
                link_count += 1
                target = _resolve_wikilink(root, path, raw_target)
                if target is None or not target.exists() or root not in target.parents and target != root:
                    findings.append(_finding("error", "broken_wikilink", f"Wiki 链接不存在：{raw_target}", path=relative_path, line=line_number, details={"target": raw_target}))
                else:
                    connected.add(relative_path)
                    connected.add(_relative(root, target))

    index_marker_ids: set[str] = set()
    for document_name in ("index.md", "log.md"):
        path = relative_files.get(document_name)
        if path is None:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        markers = [match for match in _ROOT_EVIDENCE_MARKER_RE.finditer(text) if match.group(1) == document_name[:-3]]
        root_evidence_marker_count += len(markers)
        marker_counts = Counter(match.group(2) for match in markers)
        if document_name == "index.md":
            index_marker_ids.update(marker_counts)
        for evidence_id, count in marker_counts.items():
            if count > 1:
                findings.append(
                    _finding(
                        "warning",
                        "duplicate_root_evidence_marker",
                        f"{document_name} 中 evidence marker 重复：{evidence_id}",
                        path=document_name,
                        details={"evidence_id": evidence_id, "count": count},
                    )
                )
            if not db_error and evidence_id not in db_evidence_ids:
                findings.append(
                    _finding(
                        "error",
                        "root_evidence_missing",
                        f"{document_name} 的 evidence_id 不存在于数据库：{evidence_id}",
                        path=document_name,
                        details={"evidence_id": evidence_id},
                    )
                )
        if document_name == "log.md" and not db_error:
            for match in _ROOT_RELATION_RE.finditer(text):
                relation_id = match.group(1)
                if relation_id not in db_relation_ids:
                    findings.append(
                        _finding(
                            "error",
                            "root_relation_missing",
                            f"log.md 的 relation_id 不存在于已确认关系：{relation_id}",
                            path=document_name,
                            details={"relation_id": relation_id},
                        )
                    )

    for value, paths in doc_ids.items():
        if len(paths) > 1:
            findings.append(_finding("error", "duplicate_doc_id", f"doc_id 重复：{value}", details={"doc_id": value, "paths": paths}))
    for value, paths in source_evidence_paths.items():
        if len(paths) > 1:
            findings.append(_finding("warning", "duplicate_source_evidence_page", f"同一 evidence_id 存在多个 Source 页面：{value}", details={"evidence_id": value, "paths": paths}))

    for relative_path, evidence_refs in page_evidence_refs.items():
        for evidence_id in evidence_refs:
            for source_path in source_evidence_paths.get(evidence_id, []):
                connected.update({relative_path, source_path})
    for relative_path, relation_refs in page_relation_refs.items():
        for relation_id in relation_refs:
            for source_path in source_relation_paths.get(relation_id, []):
                connected.update({relative_path, source_path})

    for evidence_id, paths in source_evidence_paths.items():
        if evidence_id not in index_marker_ids:
            findings.append(
                _finding(
                    "info",
                    "source_not_indexed",
                    "Source 页面尚未登记到 index.md；不影响证据有效性",
                    path=paths[0],
                    details={"evidence_id": evidence_id},
                )
            )

    for relative_path in sorted(active_relative_files):
        if relative_path in _IGNORED_ROOT_FILES or relative_path.endswith("/README.md"):
            continue
        if relative_path in connected:
            continue
        if relative_path.startswith("01_Sources/"):
            findings.append(_finding("info", "unreferenced_source", "Source 页面尚未被其他页面链接；这不影响来源事实保存", path=relative_path))
        else:
            findings.append(_finding("warning", "orphan_page", "页面没有任何入链，可能是孤立页面", path=relative_path))

    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    info_count = sum(1 for item in findings if item["severity"] == "info")
    status = "blocked" if error_count else "partial" if warning_count else "passed"
    return {
        "status": status,
        "vault_path": str(root),
        "as_of": cutoff,
        "read_only": True,
        "summary": {
            "file_count": len(files),
            "checked_file_count": len(active_files),
            "review_archive_file_count": len(files) - len(active_files),
            "source_page_count": source_page_count,
            "root_file_count": sum(1 for item in _ROOT_FILES if item in relative_files),
            "root_evidence_marker_count": root_evidence_marker_count,
            "link_count": link_count,
            "finding_count": len(findings),
            "error_count": error_count,
            "warning_count": warning_count,
            "info_count": info_count,
        },
        "findings": findings,
        "policy": [
            "本扫描只读取 Vault，不创建、删除或修改任何文件。",
            "数据库仍是事实和证据关系的唯一权威来源，Source 页面必须能回溯到数据库。",
            "05_Review 下的变更提案、快照和审计报告是工作流归档，不参与活动知识图谱的断链、重复 ID 和孤立页检查。",
            "已确认关系存在即满足 Source/日志回溯；direct 是正式影响准入条件，不用于否认 context 关系本身。",
            "活动知识页按双向连通性识别孤立页；孤立 Source 仅提示，关系失去 direct 资格的摘要页提示复核。",
        ],
    }


__all__ = ["scan_vault"]
