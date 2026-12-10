"""Non-fact records for explainable, object-scoped data exceptions.

The exception ledger deliberately does not change source facts or coverage
math.  It records why a narrow gap exists so the scheduler can distinguish an
issuer disclosure problem from a broken data pipeline.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


EXCEPTION_RESOLUTION_STATES = {
    "detected",
    "searching",
    "confirmed",
    "manual_review",
    "resolved",
    "dismissed",
}

FINANCIAL_BOUNDARY_CLASSIFICATION = "individual_boundary"
FINANCIAL_BOUNDARY_COVERAGE_POLICY = "exempt"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _row_to_case(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    item["blocking"] = bool(item.get("blocking"))
    item["retryable"] = bool(item.get("retryable"))
    item["scope"] = _json_load(item.pop("scope_json", "{}"), {})
    item["evidence_ids"] = _json_load(item.pop("evidence_ids_json", "[]"), [])
    return item


def _fingerprint(
    *,
    object_type: str,
    object_key: str,
    exception_type: str,
    affected_periods: list[str],
) -> str:
    payload = {
        "object_type": object_type,
        "object_key": object_key,
        "exception_type": exception_type,
        "affected_periods": sorted(set(affected_periods)),
    }
    return hashlib.sha256(_json_dump(payload).encode("utf-8")).hexdigest()


def list_exception_cases(
    *,
    status: str | None = None,
    object_type: str | None = None,
    object_key: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("resolution_state=?")
        params.append(str(status).strip())
    if object_type:
        clauses.append("object_type=?")
        params.append(str(object_type).strip())
    if object_key:
        clauses.append("object_key=?")
        params.append(str(object_key).strip())
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit or 100), 500)))
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='data_exception_case_v2'"
        ).fetchone():
            return []
        rows = conn.execute(
            f"SELECT * FROM data_exception_case_v2{where} "
            "ORDER BY blocking DESC, updated_at DESC LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_case(row)) is not None]


def get_exception_case(case_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM data_exception_case_v2 WHERE case_id=?",
            (str(case_id).strip(),),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_case(row)


def get_exception_summary() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_count,
                SUM(CASE WHEN blocking=1 THEN 1 ELSE 0 END) AS blocking_count,
                SUM(CASE WHEN resolution_state IN ('detected', 'searching', 'manual_review') THEN 1 ELSE 0 END) AS pending_count,
                SUM(CASE WHEN resolution_state='confirmed' THEN 1 ELSE 0 END) AS confirmed_count,
                SUM(CASE WHEN resolution_state='resolved' THEN 1 ELSE 0 END) AS resolved_count,
                SUM(CASE WHEN resolution_state='manual_review' THEN 1 ELSE 0 END) AS manual_review_count
            FROM data_exception_case_v2
            """
        ).fetchone()
    finally:
        conn.close()
    result = dict(row or {})
    for key, value in list(result.items()):
        result[key] = int(value or 0)
    result["system_blocking_count"] = result.get("blocking_count", 0)
    result["non_blocking_count"] = max(0, result.get("total_count", 0) - result.get("blocking_count", 0))
    result["active_count"] = result.get("pending_count", 0) + result.get("confirmed_count", 0)
    return result


def upsert_source_no_observation_case(
    *,
    object_type: str,
    object_key: str,
    affected_periods: list[str],
    scope: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
    source_run_id: str | None = None,
    resolution_note: str | None = None,
) -> dict[str, Any]:
    """Create or refresh one non-blocking pending investigation case.

    An empty source response is not automatically treated as confirmed issuer
    behaviour.  It is isolated from the system gate while awaiting evidence.
    Network, authentication and parsing failures never use this function.
    """

    normalized_type = str(object_type or "").strip()
    normalized_key = str(object_key or "").strip()
    periods = sorted({str(item).strip() for item in affected_periods if str(item).strip()})
    if not normalized_type or not normalized_key or not periods:
        raise ValueError("object_type, object_key and affected_periods are required")

    exception_type = "source_no_observation"
    fingerprint = _fingerprint(
        object_type=normalized_type,
        object_key=normalized_key,
        exception_type=exception_type,
        affected_periods=periods,
    )
    now = _utc_now()
    scope_payload = {
        **dict(scope or {}),
        "affected_periods": periods,
        "source_ids": sorted({str(item).strip() for item in source_ids or [] if str(item).strip()}),
    }
    init_db()
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT case_id, resolution_state, blocking, retryable FROM data_exception_case_v2 WHERE fingerprint=?",
            (fingerprint,),
        ).fetchone()
        if existing:
            case_id = str(existing["case_id"])
            state = str(existing["resolution_state"] or "detected")
            conn.execute(
                """
                UPDATE data_exception_case_v2
                   SET scope_json=?, source_run_id=COALESCE(?, source_run_id),
                       last_checked_at=?, resolution_note=COALESCE(?, resolution_note),
                       updated_at=?
                 WHERE case_id=?
                """,
                (_json_dump(scope_payload), source_run_id, now, resolution_note, now, case_id),
            )
        else:
            case_id = f"exc-{uuid.uuid4().hex}"
            state = "detected"
            conn.execute(
                """
                INSERT INTO data_exception_case_v2
                (case_id, fingerprint, object_type, object_key, exception_type,
                 availability_state, resolution_state, impact_scope, blocking,
                 retryable, scope_json, evidence_ids_json, source_run_id,
                 detected_at, last_checked_at, resolution_note, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'not_observed', ?, 'limited', 0, 0, ?, '[]', ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    fingerprint,
                    normalized_type,
                    normalized_key,
                    exception_type,
                    state,
                    _json_dump(scope_payload),
                    source_run_id,
                    now,
                    now,
                    resolution_note,
                    now,
                    now,
                ),
            )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM data_exception_case_v2 WHERE case_id=?",
            (case_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_case(row) or {}


def upsert_source_boundary_case(
    *,
    object_type: str,
    object_key: str,
    boundary_start: str,
    boundary_end: str,
    scope: dict[str, Any] | None = None,
    source_ids: list[str] | None = None,
    source_run_id: str | None = None,
    resolution_note: str | None = None,
) -> dict[str, Any]:
    """Record a verified, non-blocking boundary of an upstream source.

    A source boundary is different from a pipeline failure: the source was
    checked and does not provide the requested fact for this object and date
    range.  It is confirmed in the ledger so full-population jobs can scope
    around it without weakening explicit-object strict checks.
    """

    normalized_type = str(object_type or "").strip()
    normalized_key = str(object_key or "").strip()
    start = str(boundary_start or "").strip()
    end = str(boundary_end or "").strip()
    if not normalized_type or not normalized_key or not start or not end:
        raise ValueError("object_type, object_key, boundary_start and boundary_end are required")
    if end < start:
        raise ValueError("boundary_end must not be before boundary_start")

    exception_type = "source_boundary"
    fingerprint = _fingerprint(
        object_type=normalized_type,
        object_key=normalized_key,
        exception_type=exception_type,
        affected_periods=[f"{start}:{end}"],
    )
    now = _utc_now()
    scope_payload = {
        **dict(scope or {}),
        "boundary_start": start,
        "boundary_end": end,
        "source_ids": sorted({str(item).strip() for item in source_ids or [] if str(item).strip()}),
    }

    init_db()
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT case_id FROM data_exception_case_v2 WHERE fingerprint=?",
            (fingerprint,),
        ).fetchone()
        if existing:
            case_id = str(existing["case_id"])
            conn.execute(
                """
                UPDATE data_exception_case_v2
                   SET availability_state='source_boundary',
                       resolution_state='confirmed', impact_scope='limited',
                       blocking=0, retryable=1, scope_json=?,
                       source_run_id=COALESCE(?, source_run_id),
                       last_checked_at=?, resolution_note=COALESCE(?, resolution_note),
                       updated_at=?
                 WHERE case_id=?
                """,
                (_json_dump(scope_payload), source_run_id, now, resolution_note, now, case_id),
            )
        else:
            case_id = f"exc-{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO data_exception_case_v2
                (case_id, fingerprint, object_type, object_key, exception_type,
                 availability_state, resolution_state, impact_scope, blocking,
                 retryable, scope_json, evidence_ids_json, source_run_id,
                 detected_at, last_checked_at, resolution_note, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'source_boundary', 'source_boundary',
                        'confirmed', 'limited', 0, 1, ?, '[]', ?, ?, ?, ?, ?, ?)
                """,
                (
                    case_id,
                    fingerprint,
                    normalized_type,
                    normalized_key,
                    _json_dump(scope_payload),
                    source_run_id,
                    now,
                    now,
                    resolution_note,
                    now,
                    now,
                ),
            )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM data_exception_case_v2 WHERE case_id=?",
            (case_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_case(row) or {}


def upsert_individual_boundary_case(
    *,
    object_type: str,
    object_key: str,
    report_periods: list[str],
    fields: list[str],
    evidence: dict[str, Any],
    field_cells: list[dict[str, str]] | None = None,
    source_ids: list[str] | None = None,
    source_run_id: str | None = None,
    resolution_note: str | None = None,
    case_id: str | None = None,
) -> dict[str, Any]:
    """Persist a confirmed, field-scoped individual boundary.

    This is intentionally explicit. A caller must provide the exact stock,
    report periods, fields, and evidence; an empty source response alone is
    not enough to create this case.
    """

    normalized_type = str(object_type or "").strip()
    normalized_key = str(object_key or "").strip()
    raw_cells = field_cells or [
        {"report_period": str(period), "field": str(field)}
        for period in report_periods
        for field in fields
    ]
    normalized_cells = sorted(
        {
            (str(item.get("report_period") or "").strip(), str(item.get("field") or "").strip())
            for item in raw_cells
            if isinstance(item, dict)
            and str(item.get("report_period") or "").strip()
            and str(item.get("field") or "").strip()
        }
    )
    periods = sorted({period for period, _field in normalized_cells})
    normalized_fields = sorted({field for _period, field in normalized_cells})
    if not normalized_type or not normalized_key or not normalized_cells:
        raise ValueError("object_type, object_key and field-scoped cells are required")
    if not isinstance(evidence, dict) or not evidence:
        raise ValueError("evidence is required for an individual boundary")

    fingerprint = _fingerprint(
        object_type=normalized_type,
        object_key=normalized_key,
        exception_type=FINANCIAL_BOUNDARY_CLASSIFICATION,
        affected_periods=[f"{period}|{field}" for period, field in normalized_cells],
    )
    now = _utc_now()
    scope_payload = {
        "classification": FINANCIAL_BOUNDARY_CLASSIFICATION,
        "coverage_policy": FINANCIAL_BOUNDARY_COVERAGE_POLICY,
        "application_policy": "exclude_from_aggregate_show_on_stock_detail",
        "field_scope": {
            "stock_code": normalized_key,
            "report_periods": periods,
            "fields": normalized_fields,
            "cells": [
                {"report_period": period, "field": field}
                for period, field in normalized_cells
            ],
        },
        "source_ids": sorted({str(item).strip() for item in source_ids or [] if str(item).strip()}),
        "evidence": evidence,
        "last_verified_at": now,
    }

    init_db()
    conn = get_conn()
    try:
        existing = None
        if case_id:
            existing = conn.execute(
                "SELECT case_id FROM data_exception_case_v2 WHERE case_id=?",
                (str(case_id).strip(),),
            ).fetchone()
        if existing is None:
            existing = conn.execute(
                "SELECT case_id FROM data_exception_case_v2 WHERE fingerprint=?",
                (fingerprint,),
            ).fetchone()

        if existing:
            resolved_case_id = str(existing["case_id"])
            conn.execute(
                """
                UPDATE data_exception_case_v2
                   SET fingerprint=?, exception_type='individual_boundary',
                       availability_state='individual_boundary',
                       resolution_state='confirmed', impact_scope='limited',
                       blocking=0, retryable=0, scope_json=?,
                       source_run_id=COALESCE(?, source_run_id),
                       last_checked_at=?, resolution_note=COALESCE(?, resolution_note),
                       updated_at=?
                 WHERE case_id=?
                """,
                (
                    fingerprint,
                    _json_dump(scope_payload),
                    source_run_id,
                    now,
                    resolution_note,
                    now,
                    resolved_case_id,
                ),
            )
        else:
            resolved_case_id = f"exc-{uuid.uuid4().hex}"
            conn.execute(
                """
                INSERT INTO data_exception_case_v2
                (case_id, fingerprint, object_type, object_key, exception_type,
                 availability_state, resolution_state, impact_scope, blocking,
                 retryable, scope_json, evidence_ids_json, source_run_id,
                 detected_at, last_checked_at, resolution_note, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'individual_boundary', 'individual_boundary',
                        'confirmed', 'limited', 0, 0, ?, '[]', ?, ?, ?, ?, ?, ?)
                """,
                (
                    resolved_case_id,
                    fingerprint,
                    normalized_type,
                    normalized_key,
                    _json_dump(scope_payload),
                    source_run_id,
                    now,
                    now,
                    resolution_note,
                    now,
                    now,
                ),
            )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM data_exception_case_v2 WHERE case_id=?",
            (resolved_case_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_case(row) or {}


def list_confirmed_financial_exemption_cells() -> list[dict[str, Any]]:
    """Return exact confirmed financial cells excluded from effective coverage."""

    cells: list[dict[str, Any]] = []
    for case in list_exception_cases(status="confirmed", object_type="stock_financial", limit=500):
        if case.get("blocking"):
            continue
        scope = case.get("scope") or {}
        if (
            scope.get("classification") != FINANCIAL_BOUNDARY_CLASSIFICATION
            or scope.get("coverage_policy") != FINANCIAL_BOUNDARY_COVERAGE_POLICY
        ):
            continue
        field_scope = scope.get("field_scope") or {}
        stock_code = str(field_scope.get("stock_code") or case.get("object_key") or "").strip()
        periods = field_scope.get("report_periods") or []
        fields = field_scope.get("fields") or []
        if not stock_code:
            continue
        exact_cells = field_scope.get("cells") or []
        if exact_cells:
            candidates = [
                {
                    "report_period": item.get("report_period"),
                    "field": item.get("field"),
                }
                for item in exact_cells
                if isinstance(item, dict)
            ]
        else:
            candidates = [
                {"report_period": period, "field": field}
                for period in periods
                for field in fields
            ]
        for item in candidates:
            period_text = str(item.get("report_period") or "").strip()
            field_text = str(item.get("field") or "").strip()
            if period_text and field_text:
                cells.append(
                    {
                        "case_id": case.get("case_id"),
                        "stock_code": stock_code,
                        "report_period": period_text,
                        "field": field_text,
                        "last_checked_at": case.get("last_checked_at"),
                        "evidence": scope.get("evidence") or {},
                    }
                )
    return cells


def materialize_financial_boundary_cases(
    coverage: dict[str, Any],
    *,
    source_ids: list[str],
    source_run_id: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Record unresolved fields after the complete deterministic fallback chain.

    The caller must only invoke this after exact-source, supplemental-source,
    and formula attempts have completed without provider errors. The scope is
    copied field-by-field from coverage details, so unrelated periods or
    fields are never exempted together.
    """

    normalized_sources = sorted({str(item).strip() for item in source_ids if str(item).strip()})
    if len(normalized_sources) < 2:
        raise ValueError("at least two verified financial sources are required")
    if int(coverage.get("source_failed_count") or 0) > 0:
        raise ValueError("cannot materialize financial boundaries while a source failed")

    grouped: dict[str, list[dict[str, str]]] = {}
    for detail in coverage.get("details") or []:
        if not isinstance(detail, dict):
            continue
        if str(detail.get("status") or "") not in {"reported_incomplete", "missing_overdue"}:
            continue
        stock_code = str(detail.get("stock_code") or "").strip()
        period = str(detail.get("report_period") or "").strip()
        if not stock_code or not period:
            continue
        fields = [str(field).strip() for field in detail.get("missing_fields") or [] if str(field).strip()]
        if fields:
            grouped.setdefault(stock_code, []).extend(
                {"report_period": period, "field": field}
                for field in fields
            )

    cases = []
    for stock_code, cells in sorted(grouped.items()):
        unique_cells = sorted({(item["report_period"], item["field"]) for item in cells})
        case = upsert_individual_boundary_case(
            object_type="stock_financial",
            object_key=stock_code,
            report_periods=[period for period, _field in unique_cells],
            fields=[field for _period, field in unique_cells],
            field_cells=[{"report_period": period, "field": field} for period, field in unique_cells],
            source_ids=normalized_sources,
            source_run_id=source_run_id,
            evidence={
                "verification_type": "fallback_chain_exhausted",
                "verified_at": _utc_now(),
                "source_ids": normalized_sources,
                "coverage_as_of": coverage.get("as_of"),
                "source_evidence": evidence or {},
            },
            resolution_note="确定性财务回退链已完成；当前字段缺少语义等价数据，暂作为个股边界记录，后续新数据源接入时重新核验。",
        )
        cases.append(case)
    return {
        "created_or_updated_count": len(cases),
        "cases": cases,
        "cell_count": sum(len((case.get("scope") or {}).get("field_scope", {}).get("cells") or []) for case in cases),
    }


def sync_financial_exception_cases(
    coverage: dict[str, Any],
    *,
    source_run_id: str | None = None,
    source_observations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Materialize isolated financial no-observation cases from coverage detail."""

    grouped: dict[str, list[dict[str, Any]]] = {}
    for detail in coverage.get("details") or []:
        if not isinstance(detail, dict):
            continue
        if str(detail.get("status") or "") != "missing_overdue":
            continue
        if str(detail.get("reason") or "") != "no_record":
            continue
        stock_code = str(detail.get("stock_code") or "").strip()
        if stock_code:
            grouped.setdefault(stock_code, []).append(detail)

    # The coverage endpoint intentionally bounds its detail payload.  Preserve
    # executor-level observations as well so a symbol outside that bounded
    # sample cannot disappear from the exception ledger.
    for observation in source_observations or []:
        if not isinstance(observation, dict):
            continue
        stock_code = str(observation.get("symbol") or observation.get("stock_code") or "").strip()
        periods = [
            str(period).strip()
            for period in (
                observation.get("periods")
                or observation.get("source_no_observation_periods")
                or ([observation.get("report_period")] if observation.get("report_period") else [])
            )
            if str(period).strip()
        ]
        if stock_code and periods:
            grouped.setdefault(stock_code, []).extend(
                {
                    "stock_code": stock_code,
                    "report_period": period,
                    "period_type": None,
                    "expected_due_date": None,
                    "source_id": observation.get("source_id"),
                    "status": "missing_overdue",
                    "reason": "source_no_observation",
                    "message": observation.get("message"),
                }
                for period in periods
            )

    cases = []
    for stock_code, details in grouped.items():
        periods = sorted({str(item.get("report_period") or "").strip() for item in details if item.get("report_period")})
        cases.append(
            upsert_source_no_observation_case(
                object_type="stock_financial",
                object_key=stock_code,
                affected_periods=periods,
                scope={
                    "as_of": coverage.get("as_of"),
                    "report_periods": periods,
                    "expected_due_dates": {
                        str(item.get("report_period")): item.get("expected_due_date")
                        for item in details
                        if item.get("report_period")
                    },
                    "reason": "source returned no record for an overdue report period",
                    "executor_observations": [
                        {
                            "reason": item.get("reason"),
                            "message": item.get("message"),
                        }
                        for item in details
                        if item.get("reason") or item.get("message")
                    ],
                },
                source_ids=[
                    str(item.get("source_id"))
                    for item in details
                    if item.get("source_id")
                ],
                source_run_id=source_run_id,
                resolution_note="待公开资料核验：当前仅确认源端未返回目标报告期。",
            )
        )
    return {
        "created_or_updated_count": len(cases),
        "cases": cases,
        "summary": get_exception_summary(),
    }


def update_exception_case(
    case_id: str,
    *,
    resolution_state: str,
    impact_scope: str | None = None,
    blocking: bool | None = None,
    retryable: bool | None = None,
    evidence_ids: list[str] | None = None,
    llm_run_id: str | None = None,
    next_review_at: str | None = None,
    resolution_note: str | None = None,
) -> dict[str, Any]:
    normalized_state = str(resolution_state or "").strip()
    if normalized_state not in EXCEPTION_RESOLUTION_STATES:
        raise ValueError(f"unsupported exception resolution state: {normalized_state}")
    current = get_exception_case(case_id)
    if current is None:
        raise ValueError(f"exception case not found: {case_id}")
    assignments = ["resolution_state=?", "last_checked_at=?", "updated_at=?"]
    values: list[Any] = [normalized_state, _utc_now(), _utc_now()]
    for column, value in (
        ("impact_scope", impact_scope),
        ("blocking", None if blocking is None else int(blocking)),
        ("retryable", None if retryable is None else int(retryable)),
        ("llm_run_id", llm_run_id),
        ("next_review_at", next_review_at),
        ("resolution_note", resolution_note),
    ):
        if value is not None:
            assignments.append(f"{column}=?")
            values.append(value)
    if evidence_ids is not None:
        assignments.append("evidence_ids_json=?")
        values.append(_json_dump(evidence_ids))
    values.append(str(case_id).strip())
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE data_exception_case_v2 SET {', '.join(assignments)} WHERE case_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()
    return get_exception_case(case_id) or {}


__all__ = [
    "EXCEPTION_RESOLUTION_STATES",
    "get_exception_case",
    "get_exception_summary",
    "list_exception_cases",
    "list_confirmed_financial_exemption_cells",
    "materialize_financial_boundary_cases",
    "sync_financial_exception_cases",
    "upsert_individual_boundary_case",
    "upsert_source_boundary_case",
    "update_exception_case",
    "upsert_source_no_observation_case",
]
