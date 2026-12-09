"""Unified post-create bootstrap flow for domain initialization."""

from __future__ import annotations

from typing import Any

from core.domain.domain_loader import load_domain
from core.domain.domain_validator import collect_domain_chain_tickers, summarize_domain_readiness, validate_domain
from db.connection import get_conn


BOOTSTRAP_ACTIONS = ("graph", "stock_daily", "theme_hot", "financial_data", "stock_five_dim", "bottleneck_runtime")
GOVERNANCE_REFRESH_ACTION = "governance_refresh"


def _build_step_result(action: str, status: str, message: str, **extra: Any) -> dict[str, Any]:
    payload = {
        "action": action,
        "status": status,
        "message": message,
    }
    payload.update(extra)
    return payload


def _domain_metrics(domain_id: str) -> dict[str, Any]:
    report = validate_domain(domain_id, include_data=True)
    payload = {
        "report": report,
        "readiness": summarize_domain_readiness(report),
        "metrics": dict(report.metrics or {}),
    }
    payload["metrics"].update(_stock_daily_coverage(domain_id))
    return payload


def _stock_daily_coverage(domain_id: str) -> dict[str, Any]:
    try:
        config = load_domain(domain_id)
        tickers = sorted(collect_domain_chain_tickers(config.chains or []))
    except Exception:
        tickers = []
    total = len(tickers)
    if not total:
        return {
            "stock_daily_covered_ticker_count": 0,
            "stock_daily_missing_ticker_count": 0,
            "stock_daily_coverage_pct": 0.0,
            "stock_daily_missing_ticker_sample": "",
        }
    conn = get_conn()
    try:
        placeholders = ",".join("?" for _ in tickers)
        rows = conn.execute(
            f"SELECT DISTINCT stock_code FROM stock_daily WHERE stock_code IN ({placeholders})",
            tickers,
        ).fetchall()
    finally:
        conn.close()
    covered = {str(row[0]).strip() for row in rows if str(row[0]).strip()}
    missing = [code for code in tickers if code not in covered]
    return {
        "stock_daily_covered_ticker_count": len(covered),
        "stock_daily_missing_ticker_count": len(missing),
        "stock_daily_coverage_pct": round(len(covered) / total * 100, 1),
        "stock_daily_missing_ticker_sample": ", ".join(missing[:8]),
    }


def _should_refresh_governance(results: list[dict[str, Any]]) -> bool:
    refreshable = {"theme_hot", "financial_data", "stock_five_dim", "bottleneck_runtime"}
    return any(item.get("status") == "success" and item.get("action") in refreshable for item in results)


def _build_governance_refresh_message(payload: dict[str, Any]) -> str:
    artifact_summary = payload.get("artifact_summary") or {}
    official = artifact_summary.get("official") or {}
    candidate = artifact_summary.get("candidate") or {}
    followups = artifact_summary.get("followups") or {}
    return (
        "Governance registry refreshed"
        f" (official themes: {int(official.get('themes', 0) or 0)},"
        f" candidate themes: {int(candidate.get('themes', 0) or 0)},"
        f" pending chain nodes: {int(candidate.get('chain_nodes', 0) or 0)},"
        f" pending stocks: {int(candidate.get('stocks', 0) or 0)},"
        f" pending follow-ups: {int(followups.get('pending', 0) or 0)})"
    )


def get_domain_bootstrap_snapshot(domain_id: str) -> dict[str, Any]:
    snapshot = _domain_metrics(domain_id)
    metrics = snapshot["metrics"]
    graph_ready = bool(metrics.get("global_graph_exists")) and bool(metrics.get("subchains_exists"))
    stock_daily_coverage_pct = float(metrics.get("stock_daily_coverage_pct", 0) or 0)
    theme_ready = int(metrics.get("theme_hot_score_rows", 0) or 0) > 0
    chain_ticker_count = int(metrics.get("chain_ticker_count", 0) or 0)
    stock_daily_ready = chain_ticker_count == 0 or stock_daily_coverage_pct >= 80.0
    financial_coverage_pct = float(metrics.get("financial_coverage_pct", 0) or 0)
    financial_ready = chain_ticker_count == 0 or financial_coverage_pct >= 80.0
    stock_score_coverage_pct = float(metrics.get("stock_score_coverage_pct", 0) or 0)
    stock_ready = chain_ticker_count == 0 or stock_score_coverage_pct >= 80.0
    bottleneck_ready = int(metrics.get("bottleneck_ranking_rows", 0) or 0) > 0
    snapshot["steps"] = {
        "graph": graph_ready,
        "stock_daily": stock_daily_ready,
        "theme_hot": theme_ready,
        "financial_data": financial_ready,
        "stock_five_dim": stock_ready,
        "bottleneck_runtime": bottleneck_ready,
    }
    return snapshot


def run_domain_bootstrap(
    domain_id: str,
    actions: list[str] | tuple[str, ...] | None = None,
    *,
    theme_days: int = 30,
    stock_days: int = 30,
    force: bool = False,
) -> dict[str, Any]:
    selected_actions = list(actions or BOOTSTRAP_ACTIONS)
    invalid_actions = [action for action in selected_actions if action not in BOOTSTRAP_ACTIONS]
    if invalid_actions:
        raise ValueError(f"Unsupported bootstrap actions: {', '.join(invalid_actions)}")

    before = get_domain_bootstrap_snapshot(domain_id)
    before_steps = dict(before["steps"])
    results: list[dict[str, Any]] = []

    for action in selected_actions:
        already_ready = bool(before_steps.get(action))
        if already_ready and not force:
            results.append(_build_step_result(action, "skipped", "Already initialized"))
            continue

        try:
            if action == "graph":
                from scripts.backfill_graph_artifacts import backfill_domains

                payload = backfill_domains([domain_id])
                graph_result = payload[0] if payload else {}
                node_count = len((graph_result.get("graph") or {}).get("nodes", []) or [])
                subchain_count = len(graph_result.get("subchains") or [])
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        "Graph artifacts generated",
                        node_count=node_count,
                        subchain_count=subchain_count,
                    )
                )
            elif action == "theme_hot":
                from scripts.backfill_theme_hot_score import backfill as backfill_theme_hot_history

                backfill_theme_hot_history(domain_id=domain_id, days=theme_days)
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        f"Theme hot-score history initialized ({theme_days} days)",
                    )
                )
            elif action == "stock_daily":
                from scripts.backfill_stock_daily import backfill as backfill_stock_daily

                payload = backfill_stock_daily([domain_id], days=max(stock_days, 30))
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        "Stock daily market data initialized",
                        target_codes=payload.get("target_codes", 0),
                        synced_codes=payload.get("synced_codes", 0),
                        covered_after=payload.get("covered_after", 0),
                        rows_inserted=payload.get("rows_inserted", 0),
                        missing_after=payload.get("missing_after", []),
                    )
                )
            elif action == "financial_data":
                from scripts.backfill_domain_financial import backfill as backfill_domain_financial

                payload = backfill_domain_financial(domain_id=domain_id)
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        "Financial coverage initialized",
                        target_stocks=payload.get("target_stocks", 0),
                        synced_codes=payload.get("synced_codes", 0),
                        rows_inserted=payload.get("rows_inserted", 0),
                        coverage_pct=payload.get("financial_coverage_pct", 0),
                        missing_tickers=payload.get("financial_missing_ticker_count", 0),
                    )
                )
            elif action == "stock_five_dim":
                from scripts.backfill_stock_five_dim import backfill as backfill_stock_five_dim_history

                payload = backfill_stock_five_dim_history(domain_id=domain_id, days=stock_days)
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        "Stock five-dimension history initialized",
                        scored_rows=payload.get("scored_rows", 0),
                        covered_stocks=payload.get("covered_stocks", 0),
                        pool_size=payload.get("pool_size", 0),
                    )
                )
            elif action == "bottleneck_runtime":
                from core.scheduler.jobs import run_bottleneck_scoring

                payload = run_bottleneck_scoring([domain_id])
                domain_payload = (payload.get("domains") or {}).get(domain_id) or {}
                results.append(
                    _build_step_result(
                        action,
                        "success",
                        "Bottleneck runtime initialized",
                        scored_nodes=domain_payload.get("scored_nodes", 0),
                        scored_chains=domain_payload.get("scored_chains", 0),
                    )
                )
        except Exception as exc:
            results.append(_build_step_result(action, "error", str(exc)))

    governance_refresh = None
    if _should_refresh_governance(results):
        try:
            from core.domain.candidate_registry import refresh_domain_governance

            governance_refresh = refresh_domain_governance(domain_id, auto_report=True)
            results.append(
                _build_step_result(
                    GOVERNANCE_REFRESH_ACTION,
                    "success",
                    _build_governance_refresh_message(governance_refresh),
                    artifact_summary=governance_refresh.get("artifact_summary") or {},
                    report_status=((governance_refresh.get("report") or {}).get("status") or ""),
                )
            )
        except Exception as exc:
            results.append(_build_step_result(GOVERNANCE_REFRESH_ACTION, "error", str(exc)))

    after = get_domain_bootstrap_snapshot(domain_id)
    acceptance_report = None
    acceptance_report_path = ""
    try:
        from core.domain.acceptance_report import build_domain_acceptance_report, save_domain_acceptance_report

        acceptance_report = build_domain_acceptance_report(domain_id, bootstrap_actions=results)
        acceptance_report_path = str(save_domain_acceptance_report(acceptance_report))
        acceptance_report["path"] = acceptance_report_path
    except Exception as exc:
        results.append(_build_step_result("acceptance_report", "error", str(exc)))

    return {
        "domain_id": domain_id,
        "requested_actions": selected_actions,
        "before": before,
        "after": after,
        "results": results,
        "governance_refresh": governance_refresh,
        "acceptance_report": acceptance_report,
        "acceptance_report_path": acceptance_report_path,
        "ok": not any(item["status"] == "error" for item in results),
    }
