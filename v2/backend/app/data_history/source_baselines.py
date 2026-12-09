from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.data_history.market_context_source_probe import get_market_context_source_probe_job
from app.db.connection import get_conn, init_db


BASELINE_VERSION = "primary_source_v1"
MIN_EVIDENCE_DATES = 21
REQUIRED_CATEGORIES = ("broken_board", "sector_daily", "watch_quotes")
OPTIONAL_CATEGORIES = ("market_breadth",)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _row_to_baseline(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["warnings"] = _json_load(payload.pop("warnings_json", "[]"), [])
    payload["evidence"] = _json_load(payload.pop("evidence_json", "{}"), {})
    return payload


def list_source_baselines(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    safe_limit = max(1, min(int(limit or 20), 100))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM data_source_baseline_v2
            ORDER BY updated_at DESC, category ASC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_baseline(row)) is not None]


def get_source_baseline(category: str, baseline_version: str = BASELINE_VERSION) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT *
            FROM data_source_baseline_v2
            WHERE category=? AND baseline_version=?
            LIMIT 1
            """,
            (category, baseline_version),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_baseline(row)


def _report_for_job(job: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    summary = job.get("summary") or {}
    report = summary.get("cross_source_report") or {}
    dates = [str(item) for item in (summary.get("requested_dates") or []) if str(item)]
    return report, sorted(set(dates))


def approve_source_baselines(
    *,
    job_id: str,
    selections: list[dict[str, str]],
    approved_by: str = "user",
) -> dict[str, Any]:
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise ValueError("Historical source probe job not found")
    if job.get("status") in {"queued", "running"}:
        raise ValueError("Source probe must finish before a primary baseline can be approved")

    summary = job.get("summary") or {}
    if summary.get("read_only") is not True or summary.get("writes_performed") is not False:
        raise ValueError("Only a read-only source probe can produce a primary baseline")
    report, dates = _report_for_job(job)
    if len(dates) < MIN_EVIDENCE_DATES:
        raise ValueError(f"Primary baseline requires at least {MIN_EVIDENCE_DATES} unique trading dates")

    category_reports = {
        str(item.get("category")): item
        for item in (report.get("categories") or [])
        if item.get("category")
    }
    missing_categories = [category for category in REQUIRED_CATEGORIES if category not in category_reports]
    if missing_categories:
        raise ValueError(f"Source probe is missing required categories: {', '.join(missing_categories)}")

    selected_by_category: dict[str, str] = {}
    for selection in selections:
        category = str(selection.get("category") or "").strip()
        source_id = str(selection.get("primary_source_id") or "").strip()
        if category in selected_by_category:
            raise ValueError(f"Duplicate primary baseline selection for category: {category}")
        if category not in {*REQUIRED_CATEGORIES, *OPTIONAL_CATEGORIES}:
            raise ValueError(f"Unsupported primary baseline category: {category}")
        if not source_id:
            raise ValueError(f"Primary source is required for category: {category}")
        selected_by_category[category] = source_id

    missing_selections = [category for category in REQUIRED_CATEGORIES if category not in selected_by_category]
    if missing_selections:
        raise ValueError(f"Primary source selection is incomplete: {', '.join(missing_selections)}")

    unknown_categories = [category for category in selected_by_category if category not in category_reports]
    if unknown_categories:
        raise ValueError(f"Source probe is missing selected categories: {', '.join(unknown_categories)}")

    rows_to_write: list[tuple[Any, ...]] = []
    overall_status = "ready"
    now = _utc_now()
    selected_categories = list(REQUIRED_CATEGORIES)
    if "market_breadth" in selected_by_category:
        selected_categories.append("market_breadth")

    for category in selected_categories:
        category_report = category_reports[category]
        operational_status = str(category_report.get("operational_status") or "blocked")
        usable_source_ids = [str(item) for item in (category_report.get("usable_source_ids") or [])]
        source_id = selected_by_category[category]
        if source_id not in usable_source_ids:
            raise ValueError(f"Selected source is not usable in {category}: {source_id}")
        if operational_status not in {"ready", "ready_with_warnings"}:
            raise ValueError(f"Category is not operationally ready: {category}")
        if operational_status == "ready_with_warnings":
            overall_status = "ready_with_warnings"

        selected_result = next(
            (
                item
                for item in (summary.get("results") or [])
                if str(item.get("candidate_id") or "") == source_id
                and str(item.get("status") or "") == "passed"
            ),
            None,
        )
        if selected_result is None:
            raise ValueError(f"Selected source has no passed probe result: {source_id}")

        coverage = next(
            (
                item
                for item in (category_report.get("coverage_by_source") or [])
                if str(item.get("source_id") or "") == source_id
            ),
            {},
        )
        warnings = list(category_report.get("source_blockers") or [])
        evidence = {
            "policy": "single_source_allowed",
            "operational_status": operational_status,
            "comparison_status": category_report.get("status"),
            "comparison_basis": category_report.get("comparison_basis"),
            "usable_source_ids": usable_source_ids,
            "coverage_by_source": category_report.get("coverage_by_source") or [],
            "selected_probe_result": selected_result,
            "read_only": True,
            "writes_performed": False,
        }
        rows_to_write.append(
            (
                str(uuid.uuid4()),
                BASELINE_VERSION,
                "historical_market_context",
                category,
                source_id,
                operational_status,
                job_id,
                dates[0],
                dates[-1],
                len(dates),
                int(coverage.get("observed_date_count") or 0),
                len(warnings),
                json.dumps(warnings, ensure_ascii=False, default=str),
                json.dumps(evidence, ensure_ascii=False, default=str),
                str(approved_by or "user")[:100],
                now,
                now,
                now,
            )
        )

    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany(
            """
            INSERT INTO data_source_baseline_v2
            (baseline_id, baseline_version, scope, category, primary_source_id,
             operational_status, source_probe_job_id, evidence_start_date,
             evidence_end_date, expected_date_count, observed_date_count,
             warning_count, warnings_json, evidence_json, approved_by,
             approved_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(category, baseline_version) DO UPDATE SET
                scope=excluded.scope,
                primary_source_id=excluded.primary_source_id,
                operational_status=excluded.operational_status,
                source_probe_job_id=excluded.source_probe_job_id,
                evidence_start_date=excluded.evidence_start_date,
                evidence_end_date=excluded.evidence_end_date,
                expected_date_count=excluded.expected_date_count,
                observed_date_count=excluded.observed_date_count,
                warning_count=excluded.warning_count,
                warnings_json=excluded.warnings_json,
                evidence_json=excluded.evidence_json,
                approved_by=excluded.approved_by,
                approved_at=excluded.approved_at,
                updated_at=excluded.updated_at
            """,
            rows_to_write,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    baselines = list_source_baselines(limit=20)
    selected_rows = [item for item in baselines if item.get("category") in selected_categories]
    return {
        "baseline_version": BASELINE_VERSION,
        "scope": "historical_market_context",
        "source_probe_job_id": job_id,
        "status": overall_status,
        "expected_date_count": len(dates),
        "read_only_evidence": True,
        "writes_to_fact_tables": False,
        "baselines": selected_rows,
    }
