"""Validate the router-backed daily brief workflow for one or more domains."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.domain.domain_loader import get_domain_loader
from core.llm.task_router import list_task_runs, summarize_task_runs


BRIEF_TASK_TYPE = "L5_daily_brief"


def _safe_print(text: str) -> None:
    data = (text + "\n").encode("utf-8", errors="replace")
    try:
        sys.stdout.buffer.write(data)
    except Exception:
        print(text)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate daily brief routing and task-run health")
    parser.add_argument("--domains", nargs="*", help="Specific domain ids to validate")
    parser.add_argument("--date", dest="run_date", help="Anchor date in YYYY-MM-DD format (defaults to today)")
    parser.add_argument("--trigger-job", action="store_true", help="Run scheduler morning_brief before validation")
    parser.add_argument("--limit-task-runs", type=int, default=20, help="How many recent router task runs to inspect per domain")
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if any domain has warnings")
    return parser.parse_args()


def resolve_domains(args: argparse.Namespace) -> list[str]:
    if args.domains:
        return list(dict.fromkeys(args.domains))
    loader = get_domain_loader()
    return sorted(loader.load_all().keys())


def resolve_run_date(args: argparse.Namespace) -> date:
    if args.run_date:
        return date.fromisoformat(args.run_date)
    return date.today()


def _load_dashboard_status(domain_id: str, run_date: date) -> dict[str, Any]:
    from core.pipeline import get_pipeline

    data = get_pipeline().get_dashboard_data(domain_id, run_date)
    return {
        "data_status": str(data.get("data_status") or "unknown"),
        "hot_theme_count": len(data.get("hot_themes") or []),
        "anomaly_count": len(data.get("anomaly_alerts") or []),
        "international_signal_count": len(data.get("international_signals") or []),
        "catalyst_count": len(data.get("catalyst_today") or []),
    }


def validate_domain(domain_id: str, *, run_date: date, limit_task_runs: int, min_run_id: int = 0) -> dict[str, Any]:
    dashboard = _load_dashboard_status(domain_id, run_date)
    task_runs = list_task_runs(limit=limit_task_runs, task_types=[BRIEF_TASK_TYPE], domain_id=domain_id)
    task_summary = summarize_task_runs(limit=max(limit_task_runs, 50), task_types=[BRIEF_TASK_TYPE], domain_id=domain_id)
    relevant_runs = [row for row in task_runs if int(row.get("id") or 0) > int(min_run_id)] if min_run_id else task_runs
    latest_run = relevant_runs[0] if relevant_runs else (task_runs[0] if task_runs else {})
    latest_run_date = str(latest_run.get("created_at") or "")[:10]

    warnings: list[str] = []
    status = "ok"

    if dashboard["data_status"] == "empty":
        status = "skip"
        if latest_run and min_run_id:
            status = "warn"
            warnings.append("dashboard data is empty but trigger-job still recorded a new brief router run")
    else:
        if not latest_run:
            status = "warn"
            if min_run_id:
                warnings.append("dashboard data is ready but trigger-job did not record a new brief router run")
            else:
                warnings.append("dashboard data is ready but no brief router runs were recorded")
        elif latest_run.get("status") != "success":
            status = "warn"
            warnings.append(f"latest brief run status is {latest_run.get('status') or 'unknown'}")
        elif not min_run_id and latest_run_date not in {run_date.isoformat(), str(run_date.fromordinal(run_date.toordinal() - 1))}:
            status = "warn"
            warnings.append(f"latest brief run is stale ({latest_run_date or 'unknown'})")

    slot_label = str(latest_run.get("key_slot") or "")
    if slot_label == "router_cache" and latest_run.get("cache_source_slot"):
        slot_label = f"router_cache -> {latest_run.get('cache_source_slot')}"

    return {
        "domain_id": domain_id,
        "status": status,
        "warnings": warnings,
        "run_date": run_date.isoformat(),
        "data_status": dashboard["data_status"],
        "hot_theme_count": dashboard["hot_theme_count"],
        "anomaly_count": dashboard["anomaly_count"],
        "international_signal_count": dashboard["international_signal_count"],
        "catalyst_count": dashboard["catalyst_count"],
        "latest_task_id": int(latest_run.get("id") or 0),
        "latest_task_date": latest_run_date,
        "latest_task_status": latest_run.get("status", ""),
        "latest_task_slot": slot_label,
        "latest_task_model": latest_run.get("model", ""),
        "latest_task_selection_reason": latest_run.get("selection_reason", ""),
        "task_summary": task_summary,
        "recent_task_runs": task_runs,
    }


def main() -> int:
    args = parse_args()
    domains = resolve_domains(args)
    run_date = resolve_run_date(args)

    baseline_run_ids: dict[str, int] = {}
    if args.trigger_job:
        for domain_id in domains:
            existing = list_task_runs(limit=1, task_types=[BRIEF_TASK_TYPE], domain_id=domain_id)
            baseline_run_ids[domain_id] = int(existing[0].get("id") or 0) if existing else 0

        from core.scheduler.jobs import morning_brief

        morning_brief(run_date)

    results = [
        validate_domain(
            domain_id,
            run_date=run_date,
            limit_task_runs=args.limit_task_runs,
            min_run_id=baseline_run_ids.get(domain_id, 0),
        )
        for domain_id in domains
    ]

    if args.json:
        _safe_print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        for item in results:
            status = str(item.get("status") or "ok").upper()
            _safe_print(
                f"{status} {item['domain_id']} | date={item.get('run_date')} | "
                f"data={item.get('data_status')} | themes={item.get('hot_theme_count', 0)} | "
                f"brief={item.get('latest_task_status') or 'missing'} | "
                f"slot={item.get('latest_task_slot') or '-'} | model={item.get('latest_task_model') or '-'}"
            )
            for warning in item.get("warnings") or []:
                _safe_print(f"  - WARN: {warning}")

    has_problem = any(item.get("status") in {"warn", "error"} for item in results)
    if args.strict and has_problem:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
