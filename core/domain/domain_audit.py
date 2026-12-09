"""Reusable helpers for summarizing domain graph audits."""

from __future__ import annotations

from collections import Counter
from typing import Any


STATUS_OK = "ok"
STATUS_WARNING = "warning"
STATUS_ERROR = "error"
STATUS_LABELS = {
    STATUS_OK: '通过',
    STATUS_WARNING: '待优化',
    STATUS_ERROR: '阻塞',
}
GRAPH_ISSUE_LABELS = {
    "EMPTY_CHAIN": "全局骨架缺失",
    "TOO_FEW_NODES_ERROR": "节点覆盖不足",
    "TOO_FEW_NODES_WARNING": "节点覆盖偏少",
    "TOO_FEW_TOP_LEVEL_SUBCHAINS": "一级子链偏少",
    "SHALLOW_DEPTH": "层级偏浅",
    "TOO_FEW_INTERNAL_NODES": "中间承接不足",
    "HIGH_LEAF_RATIO": "叶子节点过密",
}


def serialize_validation_report(report: Any) -> dict[str, Any]:
    return {
        "domain_id": report.domain_id,
        "display_name": report.display_name or report.domain_id,
        "is_valid": report.is_valid,
        "error_count": report.error_count,
        "warning_count": report.warning_count,
        "info_count": report.info_count,
        "metrics": dict(report.metrics),
        "issues": [
            {
                "severity": issue.severity,
                "category": issue.category,
                "message": issue.message,
                "detail": issue.detail,
                "code": getattr(issue, "code", ""),
            }
            for issue in report.issues
        ],
    }


def classify_report_status(report: Any) -> str:
    if report.error_count:
        return STATUS_ERROR
    if report.warning_count:
        return STATUS_WARNING
    return STATUS_OK


def _iter_graph_issues(report: Any) -> list[Any]:
    return [
        issue
        for issue in report.issues
        if issue.category == "chains" and issue.severity in {"WARNING", "ERROR"}
    ]


def count_graph_issues(report: Any) -> int:
    return len(_iter_graph_issues(report))


def label_graph_issue_code(code: str) -> str:
    return GRAPH_ISSUE_LABELS.get(code or "", "未分类结构问题")


def summarize_report_graph_issue_codes(report: Any) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for issue in _iter_graph_issues(report):
        counter[str(getattr(issue, "code", "") or "UNCLASSIFIED")] += 1
    return dict(counter)


def build_domain_graph_issue_rows(reports: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    totals: Counter[str] = Counter()
    domain_hits: Counter[str] = Counter()
    for report in reports.values():
        seen_codes: set[str] = set()
        for issue in _iter_graph_issues(report):
            code = str(getattr(issue, "code", "") or "UNCLASSIFIED")
            totals[code] += 1
            if code not in seen_codes:
                domain_hits[code] += 1
                seen_codes.add(code)

    return [
        {
            '问题类型': label_graph_issue_code(code),
            '编码': code,
            '出现次数': count,
            '影响领域': domain_hits.get(code, 0),
        }
        for code, count in totals.most_common(limit)
    ]


def build_domain_graph_audit_rows(reports: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for domain_id, report in sorted(reports.items()):
        metrics = dict(report.metrics)
        status = classify_report_status(report)
        issue_counts = summarize_report_graph_issue_codes(report)
        primary_code = max(issue_counts, key=issue_counts.get) if issue_counts else ""
        rows.append({
            '领域': domain_id,
            '名称': report.display_name or domain_id,
            '状态': STATUS_LABELS.get(status, status),
            '标准': metrics.get("chain_granularity_profile", "-"),
            '节点数': metrics.get("chain_node_count", 0),
            '层级深度': metrics.get("chain_max_depth", 0),
            '一级子链': metrics.get("chain_max_top_level_branch_count", 0),
            '图谱问题': count_graph_issues(report),
            '主要问题': label_graph_issue_code(primary_code) if primary_code else '-',
            '标的/供应商': metrics.get("chain_supplier_count", 0),
        })
    return rows


def summarize_domain_graph_audit(reports: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "total": len(reports),
        STATUS_OK: 0,
        STATUS_WARNING: 0,
        STATUS_ERROR: 0,
        "graph_issue_count": 0,
        "top_graph_issue_code": "",
        "top_graph_issue_label": "",
        "top_graph_issue_count": 0,
    }
    issue_rows = build_domain_graph_issue_rows(reports, limit=1)
    if issue_rows:
        top_issue = issue_rows[0]
        summary["top_graph_issue_code"] = top_issue['编码']
        summary["top_graph_issue_label"] = top_issue['问题类型']
        summary["top_graph_issue_count"] = top_issue['出现次数']
    for report in reports.values():
        summary[classify_report_status(report)] += 1
        summary["graph_issue_count"] += count_graph_issues(report)
    return summary
