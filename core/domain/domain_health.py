"""Helpers for turning domain validation reports into UI-friendly health snapshots."""

from __future__ import annotations

from typing import Any, Dict, List

from core.domain.domain_validator import DomainValidationIssue, summarize_domain_readiness, validate_domain


SEVERITY_ORDER = {"ERROR": 0, "WARNING": 1, "INFO": 2}


def _sorted_issues(issues: List[DomainValidationIssue]) -> List[DomainValidationIssue]:
    return sorted(
        issues,
        key=lambda item: (
            SEVERITY_ORDER.get(item.severity, 99),
            item.category,
            item.message,
        ),
    )


def _build_progress_summary(metrics: dict[str, Any]) -> str:
    financial_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    stock_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    theme_rows = int(metrics.get("theme_hot_score_rows", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)
    return (
        f"\u8d22\u52a1\u8986\u76d6 {financial_pct:.1f}% | "
        f"\u4e2a\u80a1\u8bc4\u5206\u8986\u76d6 {stock_pct:.1f}% | "
        f"\u9898\u6750\u8bc4\u5206\u8bb0\u5f55 {theme_rows} | "
        f"\u74f6\u9888\u8bc4\u5206\u8bb0\u5f55 {bottleneck_rows}"
    )


def _build_next_action(readiness: dict[str, Any], metrics: dict[str, Any]) -> str:
    status = str(readiness.get("status") or "")
    financial_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    stock_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    financial_missing = int(metrics.get("financial_missing_ticker_count", 0) or 0)
    stock_missing = int(metrics.get("stock_score_missing_ticker_count", 0) or 0)

    if status == "missing_chain":
        return "\u5148\u8865\u9f50\u9886\u57df\u4ea7\u4e1a\u94fe JSON\uff0c\u518d\u7ee7\u7eed\u56fe\u8c31\u548c\u9898\u6750\u521d\u59cb\u5316\u3002"
    if status == "missing_graph":
        return "\u5148\u751f\u6210\u5168\u5c40\u56fe\u8c31\u548c\u5b50\u4ea7\u4e1a\u94fe\u56fe\u8c31\uff0c\u4fdd\u8bc1\u5de5\u4f5c\u53f0\u548c\u4eea\u8868\u76d8\u53ef\u7528\u3002"
    if status == "bootstrap_pending":
        return "\u5148\u5b8c\u6210\u9886\u57df\u521d\u59cb\u5316\u52a8\u4f5c\uff0c\u518d\u56de\u5230\u65e5\u5e38\u76d1\u63a7\u548c\u7814\u7a76\u6d41\u7a0b\u3002"
    if financial_missing > 0 and financial_pct < 100:
        return f"\u8fd8\u6709 {financial_missing} \u53ea\u94fe\u4e0a\u4e2a\u80a1\u7f3a\u5c11\u8d22\u52a1\u6570\u636e\uff0c\u5efa\u8bae\u4f18\u5148\u8865\u9f50\u8d22\u52a1\u56de\u586b\u3002"
    if stock_missing > 0 and stock_pct < 100:
        return f"\u8fd8\u6709 {stock_missing} \u53ea\u94fe\u4e0a\u4e2a\u80a1\u7f3a\u5c11\u6b63\u5f0f\u8bc4\u5206\uff0c\u5efa\u8bae\u8865\u9f50\u4e2a\u80a1\u4e94\u7ef4\u8bc4\u5206\u3002"
    if status == "runtime_pending":
        return "\u8fd0\u884c\u4e00\u6b21\u65e5\u5e38\u8c03\u5ea6\u6216\u8865\u9f50\u56de\u586b\u4efb\u52a1\uff0c\u8ba9\u8fd0\u884c\u65f6\u6570\u636e\u8fdb\u5165\u7a33\u5b9a\u72b6\u6001\u3002"
    return "\u5f53\u524d\u53ef\u4ee5\u8fdb\u5165\u6b63\u5e38\u76d1\u63a7\u548c\u7814\u7a76\u4f7f\u7528\u3002"


def get_domain_health_snapshot(domain_id: str, include_data: bool = True) -> Dict[str, Any]:
    report = validate_domain(domain_id, include_data=include_data)
    readiness = summarize_domain_readiness(report)
    sorted_issues = _sorted_issues(report.issues)
    metrics = dict(report.metrics)

    if report.error_count:
        status = "error"
        headline = f"\u9886\u57df {report.display_name or domain_id} \u5b58\u5728\u963b\u65ad\u6027\u95ee\u9898"
    elif report.warning_count:
        status = "warning"
        headline = f"\u9886\u57df {report.display_name or domain_id} \u4ecd\u6709\u5f85\u5b8c\u5584\u9879"
    elif readiness.get("status") != "operational":
        status = "warning"
        headline = f"\u9886\u57df {report.display_name or domain_id} \u5c1a\u672a\u5b8c\u5168\u5c31\u7eea"
    else:
        status = "ok"
        headline = f"\u9886\u57df {report.display_name or domain_id} \u72b6\u6001\u6b63\u5e38"

    top_messages = [f"[{issue.severity}] {issue.message}" for issue in sorted_issues[:4]]
    progress_summary = _build_progress_summary(metrics)
    next_action = _build_next_action(readiness, metrics)

    return {
        "domain_id": domain_id,
        "display_name": report.display_name or domain_id,
        "status": status,
        "headline": headline,
        "summary": " | ".join(top_messages) if top_messages else progress_summary,
        "progress_summary": progress_summary,
        "next_action": next_action,
        "issues": sorted_issues,
        "metrics": metrics,
        "readiness": readiness,
        "error_count": report.error_count,
        "warning_count": report.warning_count,
        "info_count": report.info_count,
        "is_valid": report.is_valid,
    }
