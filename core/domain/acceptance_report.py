"""Persistent acceptance reports for newly created domains."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
from typing import Any

from core.domain.domain_validator import validate_domain

REPORT_ROOT = Path("data/reports/domain_acceptance")


ACTION_LABELS = {
    "graph": "生成图谱产物",
    "stock_daily": "补齐日行情",
    "theme_hot": "初始化题材热度",
    "financial_data": "补齐财务数据",
    "stock_five_dim": "补齐个股评分",
    "bottleneck_runtime": "补齐瓶颈评分",
}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _check(name: str, ok: bool, detail: str, *, blocking: bool = False, metric: Any = "", actions: list[str] | None = None) -> dict[str, Any]:
    metric_text = "-" if metric is None or metric == "" else str(metric)
    status = "通过" if ok else ("阻断" if blocking else "待修复")
    return {
        "name": name,
        "ok": bool(ok),
        "blocking": bool(blocking and not ok),
        "metric": metric_text,
        "detail": detail,
        "repair_actions": list(actions or []),
        "row": {
            "\u68c0\u67e5\u9879": name,
            "\u72b6\u6001": status,
            "\u5173\u952e\u6570\u636e": metric_text,
            "\u8bf4\u660e": detail,
        },
    }


def _validation_issues(report: Any) -> list[dict[str, Any]]:
    return [
        {
            "severity": issue.severity,
            "category": issue.category,
            "message": issue.message,
            "detail": issue.detail,
            "code": issue.code,
        }
        for issue in getattr(report, "issues", []) or []
    ]


def _safe_bootstrap_snapshot(domain_id: str) -> dict[str, Any]:
    try:
        from core.domain.bootstrap import get_domain_bootstrap_snapshot

        return get_domain_bootstrap_snapshot(domain_id)
    except Exception as exc:
        return {
            "metrics": {},
            "steps": {},
            "readiness": {"status": "error", "label": "\u9a8c\u6536\u5931\u8d25", "message": str(exc)},
        }


def build_domain_acceptance_report(
    domain_id: str,
    *,
    validation_summary: dict[str, Any] | None = None,
    bootstrap_actions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a durable post-create acceptance report for one domain."""

    validation_summary = validation_summary or {}
    bootstrap_actions = list(bootstrap_actions or [])
    validation_error = ""
    validation_report = None
    try:
        validation_report = validate_domain(domain_id, include_data=True)
    except Exception as exc:
        validation_error = str(exc)

    snapshot = _safe_bootstrap_snapshot(domain_id)
    metrics = dict(snapshot.get("metrics") or {})
    metrics.update(validation_summary.get("metrics") or {})
    if validation_report is not None:
        metrics.update(validation_report.metrics or {})

    steps = snapshot.get("steps") or {}
    readiness = snapshot.get("readiness") or validation_summary.get("readiness") or {}
    is_valid = bool(validation_summary.get("is_valid"))
    display_name = validation_summary.get("display_name") or domain_id
    validation_issues = []
    if validation_report is not None:
        is_valid = bool(validation_report.is_valid)
        display_name = validation_report.display_name or display_name
        validation_issues = _validation_issues(validation_report)

    chain_count = int(metrics.get("chain_count", 0) or 0)
    chain_node_count = int(metrics.get("chain_node_count", 0) or 0)
    chain_ticker_count = int(metrics.get("chain_ticker_count", 0) or 0)
    theme_rows = int(metrics.get("theme_hot_score_rows", 0) or 0)
    stock_rows = int(metrics.get("stock_five_dim_score_rows", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)
    stock_daily_pct = float(metrics.get("stock_daily_coverage_pct", 0) or 0)
    financial_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    stock_score_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    no_stock_needed = chain_ticker_count == 0

    checks = [
        _check(
            "领域配置可加载",
            is_valid and not validation_error,
            "领域 YAML 能被加载器和校验器正常读取。" if not validation_error else validation_error,
            blocking=True,
            metric="通过" if is_valid else "未通过",
        ),
        _check(
            "产业链 JSON 已挂载",
            chain_count > 0,
            "至少存在一条产业链配置，后续图谱、个股和瓶颈分才有依据。",
            blocking=True,
            metric=chain_count,
        ),
        _check(
            "产业链颗粒度达标",
            chain_node_count >= 25,
            "新领域需要足够的节点颗粒度，才能支撑导航、瓶颈打分和个股映射。",
            blocking=chain_count == 0,
            metric=chain_node_count,
        ),
        _check(
            "全局图谱与子链产物",
            bool(steps.get("graph")),
            "已生成全局图谱和子产业链结构，仪表盘和研究工作台可正常展示。",
            metric="ready" if steps.get("graph") else "missing",
            actions=["graph"],
        ),
        _check(
            "题材热度时间序列",
            theme_rows > 0,
            "仪表盘趋势图和题材池筛选需要该表有历史行。",
            metric=theme_rows,
            actions=["theme_hot"],
        ),
        _check(
            "链上 A 股日行情",
            no_stock_needed or bool(steps.get("stock_daily")) or stock_daily_pct >= 80.0,
            "个股研究台、五维评分和回溯复盘都依赖日行情覆盖。",
            metric="无链上 A 股" if no_stock_needed else f"{stock_daily_pct:.1f}%",
            actions=["stock_daily"],
        ),
        _check(
            "链上 A 股财务数据",
            no_stock_needed or bool(steps.get("financial_data")) or financial_pct >= 80.0,
            "财务覆盖不足时，个股桌的估值和基本面评估会偏空。",
            metric="无链上 A 股" if no_stock_needed else f"{financial_pct:.1f}%",
            actions=["financial_data"],
        ),
        _check(
            "个股五维评分",
            no_stock_needed or bool(steps.get("stock_five_dim")) or stock_score_pct >= 80.0,
            "个股研究台的排序、筛选和深度分析依赖该覆盖率。",
            metric="无链上 A 股" if no_stock_needed else f"{stock_score_pct:.1f}% / {stock_rows} rows",
            actions=["stock_five_dim"],
        ),
        _check(
            "瓶颈评分时间序列",
            bottleneck_rows > 0,
            "研究工作台的瓶颈趋势图和子链打分需要该表有历史行。",
            metric=bottleneck_rows,
            actions=["bottleneck_runtime"],
        ),
    ]

    blocking_failed = [item for item in checks if item.get("blocking")]
    failed = [item for item in checks if not item.get("ok")]
    if blocking_failed:
        status = "blocked"
        status_text = "阻断"
    elif failed:
        status = "needs_repair"
        status_text = "待修复"
    else:
        status = "passed"
        status_text = "通过"

    repair_actions: list[str] = []
    for item in checks:
        if item.get("ok"):
            continue
        for action in item.get("repair_actions") or []:
            if action not in repair_actions:
                repair_actions.append(action)

    next_actions = [ACTION_LABELS.get(action, action) for action in repair_actions]
    if not next_actions:
        next_actions = ["该领域已具备进入日常盯盘、题材池和个股研究的基础条件。"]

    return {
        "domain_id": domain_id,
        "display_name": display_name,
        "generated_at": _now_iso(),
        "status": status,
        "status_text": status_text,
        "readiness": readiness,
        "metrics": metrics,
        "checks": checks,
        "repair_actions": repair_actions,
        "next_actions": next_actions,
        "bootstrap_actions": bootstrap_actions,
        "validation_issues": validation_issues,
    }


def save_domain_acceptance_report(report: dict[str, Any], *, root: str | Path = REPORT_ROOT) -> Path:
    domain_id = str(report.get("domain_id") or "").strip()
    if not domain_id:
        raise ValueError("acceptance report missing domain_id")
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    path = root_path / f"{domain_id}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_domain_acceptance_report(domain_id: str, *, root: str | Path = REPORT_ROOT) -> dict[str, Any] | None:
    path = Path(root) / f"{domain_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def refresh_domain_acceptance_report(domain_id: str, *, bootstrap_actions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    report = build_domain_acceptance_report(domain_id, bootstrap_actions=bootstrap_actions)
    path = save_domain_acceptance_report(report)
    report["path"] = str(path)
    return report


def run_acceptance_repair(domain_id: str, *, force: bool = True) -> dict[str, Any]:
    report = build_domain_acceptance_report(domain_id)
    actions = list(report.get("repair_actions") or [])
    bootstrap_result = None
    if actions:
        from core.domain.bootstrap import run_domain_bootstrap

        bootstrap_result = run_domain_bootstrap(domain_id, actions=actions, force=force)
        report = build_domain_acceptance_report(
            domain_id,
            bootstrap_actions=bootstrap_result.get("results") or [],
        )
    path = save_domain_acceptance_report(report)
    report["path"] = str(path)
    return {
        "domain_id": domain_id,
        "actions": actions,
        "bootstrap_result": bootstrap_result,
        "report": report,
    }
