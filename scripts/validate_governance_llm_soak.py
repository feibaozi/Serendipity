"""Validate the router-backed governance digest workflow for one or more domains."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.change_report import create_or_update_domain_change_report, get_latest_actionable_report
from core.domain.domain_loader import get_domain_loader
from core.llm.task_router import list_task_runs, summarize_task_runs


DIGEST_TASK_TYPE = "L5_governance_digest"


def _safe_print(text: str) -> None:
    data = (text + "\n").encode("utf-8", errors="replace")
    try:
        sys.stdout.buffer.write(data)
    except Exception:
        print(text)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate governance digest routing and report health")
    parser.add_argument("--domains", nargs="*", help="Specific domain ids to validate")
    parser.add_argument("--lookback-days", type=int, default=7, help="Lookback window when refreshing reports")
    parser.add_argument("--refresh-report", action="store_true", help="Regenerate the latest change report before validation")
    parser.add_argument("--limit-task-runs", type=int, default=20, help="How many recent router task runs to inspect per domain")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any domain has warnings")
    return parser.parse_args()


def resolve_domains(args: argparse.Namespace) -> list[str]:
    if args.domains:
        return list(dict.fromkeys(args.domains))
    loader = get_domain_loader()
    return sorted(loader.load_all().keys())


def _pending_total(report: dict[str, Any]) -> int:
    counts = report.get("action_counts") or {}
    if counts:
        return int(counts.get("total", 0) or 0)
    summary = report.get("summary") or {}
    total = 0
    for key in (
        "pending_theme_candidates_count",
        "pending_chain_candidates",
        "pending_stock_candidates",
        "pending_followup_count",
    ):
        total += int(summary.get(key, 0) or 0)
    return total


def validate_domain(domain_id: str, *, refresh_report: bool, lookback_days: int, limit_task_runs: int) -> dict[str, Any]:
    report = None
    refresh_error = ""
    if refresh_report:
        try:
            report = create_or_update_domain_change_report(
                domain_id,
                report_date=date.today().isoformat(),
                lookback_days=lookback_days,
            )
        except Exception as exc:
            refresh_error = str(exc)
    actionable = get_latest_actionable_report(domain_id)
    if actionable is None and report is not None:
        actionable = report

    task_runs = list_task_runs(limit=limit_task_runs, task_types=[DIGEST_TASK_TYPE], domain_id=domain_id)
    task_summary = summarize_task_runs(limit=max(limit_task_runs, 50), task_types=[DIGEST_TASK_TYPE], domain_id=domain_id)

    warnings: list[str] = []
    status = "ok"
    if refresh_error:
        status = "error"
        warnings.append(f"report refresh failed: {refresh_error}")
    if actionable is None:
        status = "error"
        warnings.append("missing change report")
        return {
            "domain_id": domain_id,
            "status": status,
            "warnings": warnings,
            "pending_total": 0,
            "llm_digest_status": "missing",
            "llm_digest_text": "",
            "task_summary": task_summary,
            "recent_task_runs": task_runs,
        }

    pending_total = _pending_total(actionable)
    llm_digest = actionable.get("llm_digest") or (actionable.get("summary") or {}).get("llm_digest") or {}
    llm_digest_status = str(llm_digest.get("status") or "missing")
    llm_digest_text = str(actionable.get("llm_digest_text") or llm_digest.get("text") or "").strip()
    latest_run = task_runs[0] if task_runs else {}

    if pending_total > 0 and llm_digest_status not in {"success", "failed"}:
        status = "warn"
        warnings.append(f"pending queue exists but llm digest status is {llm_digest_status}")
    if pending_total > 0 and llm_digest_status == "failed":
        status = "warn"
        warnings.append(f"llm digest failed: {llm_digest.get('reason') or 'unknown'}")
    if pending_total == 0 and llm_digest_status == "failed":
        status = "warn"
        warnings.append("queue cleared but latest llm digest is failed")
    if refresh_report and pending_total > 0 and not task_runs:
        status = "warn"
        warnings.append("report refreshed but no digest router runs were recorded")

    return {
        "domain_id": domain_id,
        "status": status,
        "warnings": warnings,
        "report_date": actionable.get("report_date", ""),
        "report_status": actionable.get("status", ""),
        "derived_status": actionable.get("derived_status", ""),
        "pending_total": pending_total,
        "focus_section": actionable.get("focus_section", ""),
        "llm_digest_status": llm_digest_status,
        "llm_digest_text": llm_digest_text,
        "llm_digest_reason": str(llm_digest.get("reason") or ""),
        "latest_task_status": latest_run.get("status", ""),
        "latest_task_slot": latest_run.get("key_slot", ""),
        "latest_task_model": latest_run.get("model", ""),
        "latest_task_selection_reason": latest_run.get("selection_reason", ""),
        "latest_task_cache_source_slot": latest_run.get("cache_source_slot", ""),
        "latest_task_cache_source_run_id": latest_run.get("cache_source_run_id", 0),
        "task_summary": task_summary,
        "recent_task_runs": task_runs,
    }


def main() -> int:
    args = parse_args()
    domains = resolve_domains(args)
    results = [
        validate_domain(
            domain_id,
            refresh_report=args.refresh_report,
            lookback_days=args.lookback_days,
            limit_task_runs=args.limit_task_runs,
        )
        for domain_id in domains
    ]

    if args.json:
        _safe_print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for item in results:
            status = str(item.get("status") or "ok").upper()
            slot_label = item.get('latest_task_slot', '-') or '-'
            if slot_label == 'router_cache' and item.get('latest_task_cache_source_slot'):
                slot_label = f"router_cache -> {item.get('latest_task_cache_source_slot')}"
            _safe_print(
                f"{status} {item['domain_id']} | report={item.get('report_date', '--')} | "
                f"pending={item.get('pending_total', 0)} | digest={item.get('llm_digest_status', 'missing')} | "
                f"slot={slot_label} | model={item.get('latest_task_model', '-') or '-'}"
            )
            if item.get("focus_section"):
                _safe_print(f"  focus: {item['focus_section']}")
            if item.get("llm_digest_text"):
                _safe_print(f"  ai: {item['llm_digest_text']}")
            for warning in item.get("warnings") or []:
                _safe_print(f"  - WARN: {warning}")

    has_problem = any(item.get("status") in {"warn", "error"} for item in results)
    if args.strict and has_problem:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
