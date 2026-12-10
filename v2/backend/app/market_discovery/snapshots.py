from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from typing import Any, Callable

from app.db.connection import get_conn, init_db
from app.market_discovery.anomaly import ANOMALY_RULE_VERSION, DEFAULT_PROFILE_ID, PROFILE_WEIGHTS, calculate_sector_anomaly
from app.market_discovery.attribution import ATTRIBUTION_RULE_VERSION, build_attribution_context, calculate_sector_attribution
from app.market_discovery.capital import calculate_sector_capital
from app.market_universe.sectors import list_sector_registry
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    resolve_business_sector_source,
)


UNIVERSE_SNAPSHOT_ID = "market_all_v1"
SNAPSHOT_TABLE = "sector_anomaly_snapshot_v2"


def _scope_id(universe_snapshot_id: str, sector_source_id: str | None) -> str:
    """Keep source-bound snapshot identities separate without mixing facts."""

    base = str(universe_snapshot_id or UNIVERSE_SNAPSHOT_ID).strip()
    return f"{base}:{resolve_business_sector_source(sector_source_id)}"


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _snapshot_id(trade_date: str, sector_id: str, rule_version: str, profile_id: str, universe_snapshot_id: str) -> str:
    key = "|".join((trade_date, sector_id, rule_version, profile_id, universe_snapshot_id))
    return f"sas-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def persist_sector_anomaly_snapshot(
    result: dict[str, Any],
    *,
    sector_id: str,
    universe_snapshot_id: str = UNIVERSE_SNAPSHOT_ID,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    trade_date = _normalize_date(result.get("trade_date"))
    sector_id = str(sector_id or "").strip()
    if not sector_id:
        raise ValueError("sector_id is required")
    profile_id = str(result.get("profile_id") or DEFAULT_PROFILE_ID).strip()
    rule_version = str(result.get("rule_version") or ANOMALY_RULE_VERSION).strip()
    resolved_source_id = resolve_business_sector_source(
        sector_source_id or str(result.get("sector_source_id") or "").strip()
    )
    scoped_universe_snapshot_id = _scope_id(universe_snapshot_id, resolved_source_id)
    snapshot_id = _snapshot_id(trade_date, sector_id, rule_version, profile_id, scoped_universe_snapshot_id)
    now = _now()
    components = {
        "factor_details": result.get("factor_details") or [],
        "input_summary": result.get("input_summary") or {},
        "calculation": result.get("calculation") or {},
        "score_status": result.get("score_status"),
        "used_weight": result.get("used_weight"),
        "capital_rule_version": result.get("capital_rule_version"),
        "capital_factor_details": result.get("capital_factor_details") or [],
        "capital_input_summary": result.get("capital_input_summary") or {},
        "capital_calculation": result.get("capital_calculation") or {},
        "capital_score_status": result.get("capital_score_status"),
        "capital_used_weight": result.get("capital_used_weight"),
        "attribution_rule_version": result.get("attribution_rule_version"),
        "attribution": result.get("attribution") or {},
        "attribution_input_summary": result.get("attribution_input_summary") or {},
        "attribution_calculation": result.get("attribution_calculation") or {},
        "attribution_evidence": result.get("attribution_evidence") or [],
        "cause_confidence_status": result.get("cause_confidence_status"),
        "cause_confidence_components": result.get("cause_confidence_components") or {},
        "cause_confidence_weights": result.get("cause_confidence_weights") or {},
        "sector_source_id": resolved_source_id,
    }
    evidence = {
        "source_refs": result.get("source_refs") or [],
        "readiness": result.get("readiness") or {},
    }
    readiness = result.get("readiness") or {}
    capital_layer = (readiness.get("layers") or {}).get("capital_flow") or {}
    capital_data_mode = str(
        result.get("capital_data_mode")
        or capital_layer.get("data_mode")
        or "missing"
    )
    missing_items = sorted({str(item) for item in (result.get("missing_items") or []) if str(item).strip()})
    params = (
        snapshot_id,
        trade_date,
        sector_id,
        str(result.get("sector_type") or ""),
        str(result.get("sector_code") or ""),
        str(result.get("sector_name") or "") or None,
        scoped_universe_snapshot_id,
        rule_version,
        profile_id,
        result.get("anomaly_score"),
        str(result.get("quality_status") or result.get("status") or "blocked"),
        result.get("capital_score"),
        None,
        None,
        None,
        capital_data_mode,
        _json(components),
        _json(evidence),
        _json(missing_items),
        int(bool(result.get("future_data_used", False))),
        now,
        now,
    )
    init_db()
    conn = get_conn()
    try:
        existing = conn.execute(
            """
            SELECT snapshot_id FROM sector_anomaly_snapshot_v2
            WHERE trade_date=? AND sector_id=? AND rule_version=? AND profile_id=? AND universe_snapshot_id=?
            """,
            (trade_date, sector_id, rule_version, profile_id, scoped_universe_snapshot_id),
        ).fetchone()
        conn.execute(
            """
            INSERT INTO sector_anomaly_snapshot_v2
                (snapshot_id, trade_date, sector_id, sector_type, sector_code, sector_name,
                 universe_snapshot_id, rule_version, profile_id, anomaly_score, quality_status,
                 capital_score, cause_confidence, preheat_score, risk_score, capital_data_mode,
                 components_json, evidence_json, missing_items_json, future_data_used, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(trade_date, sector_id, rule_version, profile_id, universe_snapshot_id)
            DO UPDATE SET
                sector_type=excluded.sector_type,
                sector_code=excluded.sector_code,
                sector_name=excluded.sector_name,
                anomaly_score=excluded.anomaly_score,
                quality_status=excluded.quality_status,
                capital_score=excluded.capital_score,
                cause_confidence=excluded.cause_confidence,
                preheat_score=excluded.preheat_score,
                risk_score=excluded.risk_score,
                capital_data_mode=excluded.capital_data_mode,
                components_json=excluded.components_json,
                evidence_json=excluded.evidence_json,
                missing_items_json=excluded.missing_items_json,
                future_data_used=excluded.future_data_used,
                updated_at=excluded.updated_at
            """,
            params,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "snapshot_id": snapshot_id,
        "write_action": "updated" if existing else "inserted",
        "sector_source_id": resolved_source_id,
        "universe_snapshot_id": scoped_universe_snapshot_id,
        "capital_data_mode": capital_data_mode,
        "writes_performed": True,
        "future_data_used": False,
    }


def _decode_row(row: Any) -> dict[str, Any]:
    result = dict(row)
    for field, fallback in (("components_json", {}), ("evidence_json", {}), ("missing_items_json", [])):
        try:
            result[field.removesuffix("_json")] = json.loads(result.pop(field) or "")
        except (TypeError, json.JSONDecodeError):
            result[field.removesuffix("_json")] = fallback
    result["future_data_used"] = bool(result.get("future_data_used"))
    result["sector_source_id"] = (result.get("components") or {}).get("sector_source_id") or None
    return result


def _restore_sector_name(conn: Any, snapshot: dict[str, Any]) -> dict[str, Any]:
    if str(snapshot.get("sector_name") or "").strip():
        return snapshot
    row = conn.execute(
        """
        SELECT canonical_name
        FROM choice_sector_registry_v2
        WHERE source_id=? AND sector_type=? AND sector_code=?
        """,
        (CHOICE_SECTOR_SOURCE_ID, str(snapshot.get("sector_type") or ""), str(snapshot.get("sector_code") or "")),
    ).fetchone()
    if row and str(row["canonical_name"] or "").strip():
        snapshot["sector_name"] = str(row["canonical_name"]).strip()
    return snapshot


def list_sector_anomaly_snapshots(
    *,
    trade_date: str,
    sector_type: str = "all",
    profile_id: str = DEFAULT_PROFILE_ID,
    quality_status: str | None = None,
    limit: int = 100,
    offset: int = 0,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    if profile_id not in PROFILE_WEIGHTS:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    sector_source_id = resolve_business_sector_source(sector_source_id)
    scoped_universe_snapshot_id = _scope_id(UNIVERSE_SNAPSHOT_ID, sector_source_id)
    clauses = ["trade_date=?", "profile_id=?"]
    params: list[Any] = [selected_date, profile_id]
    clauses.append("universe_snapshot_id=?")
    params.append(scoped_universe_snapshot_id)
    if sector_type != "all":
        clauses.append("sector_type=?")
        params.append(sector_type)
    if quality_status:
        clauses.append("quality_status=?")
        params.append(quality_status)
    where = " AND ".join(clauses)
    safe_limit = max(1, min(int(limit), 5000))
    safe_offset = max(0, int(offset))
    init_db()
    conn = get_conn()
    try:
        count = int(conn.execute(f"SELECT COUNT(*) AS count FROM {SNAPSHOT_TABLE} WHERE {where}", params).fetchone()["count"])
        rows = conn.execute(
            f"""
            SELECT * FROM {SNAPSHOT_TABLE}
            WHERE {where}
            ORDER BY anomaly_score IS NULL, anomaly_score DESC, sector_name, sector_code
            LIMIT ? OFFSET ?
            """,
            [*params, safe_limit, safe_offset],
        ).fetchall()
        snapshots = [
            _restore_sector_name(conn, _decode_row(row))
            for row in rows
        ]
    finally:
        conn.close()
    return {
        "trade_date": selected_date,
        "sector_type": sector_type,
        "profile_id": profile_id,
        "rule_version": ANOMALY_RULE_VERSION,
        "sector_source_id": sector_source_id,
        "universe_snapshot_id": scoped_universe_snapshot_id,
        "count": count,
        "limit": safe_limit,
        "offset": safe_offset,
        "snapshots": snapshots,
    }


def get_sector_anomaly_snapshot(snapshot_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM sector_anomaly_snapshot_v2 WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        result = _restore_sector_name(conn, _decode_row(row)) if row else None
    finally:
        conn.close()
    return result


def run_sector_anomaly_snapshot_batch(
    *,
    trade_date: str,
    sector_type: str = "all",
    profile_id: str = DEFAULT_PROFILE_ID,
    sector_limit: int = 5000,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    if sector_type not in {"all", "industry", "concept"}:
        raise ValueError(f"Unsupported sector_type: {sector_type}")
    if profile_id not in PROFILE_WEIGHTS:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    sector_source_id = resolve_business_sector_source(sector_source_id)
    normalized_limit = max(1, min(int(sector_limit), 5000))
    if sector_type == "all":
        # The sector catalog also stores ``board`` rows for universe management,
        # but anomaly discovery is defined only for industry and concept data.
        registry = []
        for registry_type in ("industry", "concept"):
            registry.extend(list_sector_registry(
                sector_type=registry_type,
                source_id=sector_source_id,
                limit=normalized_limit,
            ))
        registry.sort(key=lambda row: (
            str(row.get("sector_type") or ""),
            str(row.get("canonical_name") or row.get("sector_name") or ""),
            str(row.get("sector_code") or ""),
        ))
        registry = registry[:normalized_limit]
    else:
        registry = list_sector_registry(
            sector_type=sector_type,
            source_id=sector_source_id,
            limit=normalized_limit,
        )
    counters = {"passed": 0, "partial": 0, "blocked": 0, "inserted": 0, "updated": 0, "scored": 0}
    capital_counters = {"passed": 0, "partial": 0, "blocked": 0, "scored": 0}
    capital_modes: set[str] = set()
    attribution_counters = {"passed": 0, "partial": 0, "blocked": 0, "scored": 0}
    attribution_context = build_attribution_context(selected_date)
    for index, row in enumerate(registry, start=1):
        result = calculate_sector_anomaly(
            selected_date,
            sector_type=str(row.get("sector_type") or ""),
            sector_code=str(row.get("sector_code") or ""),
            profile_id=profile_id,
            sector_source_id=sector_source_id,
        )
        capital_result = calculate_sector_capital(
            selected_date,
            sector_type=str(row.get("sector_type") or ""),
            sector_code=str(row.get("sector_code") or ""),
            sector_source_id=sector_source_id,
        )
        result["capital_rule_version"] = capital_result["rule_version"]
        result["capital_score"] = capital_result["capital_score"]
        result["capital_score_status"] = capital_result["capital_score_status"]
        result["capital_used_weight"] = capital_result["capital_used_weight"]
        result["capital_data_mode"] = capital_result["capital_data_mode"]
        result["capital_factor_details"] = capital_result["capital_factor_details"]
        result["capital_input_summary"] = capital_result["capital_input_summary"]
        result["capital_calculation"] = capital_result["capital_calculation"]
        result["missing_items"] = sorted(set((result.get("missing_items") or []) + (capital_result.get("missing_items") or [])))
        if result.get("quality_status") != "blocked" and capital_result.get("quality_status") != "passed":
            result["quality_status"] = "partial"
            result["status"] = "partial"
        result["source_refs"] = (result.get("source_refs") or []) + (capital_result.get("capital_source_refs") or [])
        attribution_result = calculate_sector_attribution(
            selected_date,
            sector_type=str(row.get("sector_type") or ""),
            sector_code=str(row.get("sector_code") or ""),
            sector_name=str(row.get("canonical_name") or row.get("sector_name") or ""),
            context=attribution_context,
            sector_source_id=sector_source_id,
        )
        result["cause_confidence"] = attribution_result["cause_confidence"]
        result["attribution_rule_version"] = ATTRIBUTION_RULE_VERSION
        result["attribution"] = attribution_result
        result["attribution_input_summary"] = attribution_result["input_summary"]
        result["attribution_calculation"] = attribution_result["calculation"]
        result["attribution_evidence"] = attribution_result["evidence"]
        result["cause_confidence_status"] = attribution_result["cause_confidence_status"]
        result["cause_confidence_components"] = attribution_result["cause_confidence_components"]
        result["cause_confidence_weights"] = attribution_result["cause_confidence_weights"]
        result["missing_items"] = sorted(set((result.get("missing_items") or []) + (attribution_result.get("missing_items") or [])))
        if result.get("quality_status") != "blocked" and attribution_result.get("quality_status") != "passed":
            result["quality_status"] = "partial"
            result["status"] = "partial"
        result["source_refs"] = (result.get("source_refs") or []) + (attribution_result.get("source_refs") or [])
        stored = persist_sector_anomaly_snapshot(
            result,
            sector_id=str(row.get("sector_id") or ""),
            sector_source_id=sector_source_id,
        )
        status = str(result.get("quality_status") or "blocked")
        counters[status] = counters.get(status, 0) + 1
        counters[stored["write_action"]] = counters.get(stored["write_action"], 0) + 1
        capital_modes.add(str(stored.get("capital_data_mode") or "missing"))
        capital_status = str(capital_result.get("quality_status") or "blocked")
        capital_counters[capital_status] = capital_counters.get(capital_status, 0) + 1
        if capital_result.get("capital_score") is not None:
            capital_counters["scored"] += 1
        attribution_status = str(attribution_result.get("quality_status") or "blocked")
        attribution_counters[attribution_status] = attribution_counters.get(attribution_status, 0) + 1
        if attribution_result.get("cause_confidence") is not None:
            attribution_counters["scored"] += 1
        if result.get("anomaly_score") is not None:
            counters["scored"] += 1
        if progress_callback:
            progress_callback({
                "status": "running",
                "processed_count": index,
                "total_count": len(registry),
                "passed_count": counters["passed"],
                "partial_count": counters["partial"],
                "blocked_count": counters["blocked"],
                "scored_count": counters["scored"],
                "capital_scored_count": capital_counters["scored"],
                "capital_passed_count": capital_counters["passed"],
                "capital_partial_count": capital_counters["partial"],
                "capital_blocked_count": capital_counters["blocked"],
                "attribution_scored_count": attribution_counters["scored"],
                "attribution_passed_count": attribution_counters["passed"],
                "attribution_partial_count": attribution_counters["partial"],
                "attribution_blocked_count": attribution_counters["blocked"],
                "updated_at": _now(),
            })
    overall_status = "succeeded" if registry and counters["blocked"] == 0 and counters["partial"] == 0 else "partial" if registry else "blocked"
    return {
        "status": overall_status,
        "trade_date": selected_date,
        "sector_type": sector_type,
        "profile_id": profile_id,
        "rule_version": ANOMALY_RULE_VERSION,
        "sector_source_id": sector_source_id,
        "universe_snapshot_id": _scope_id(UNIVERSE_SNAPSHOT_ID, sector_source_id),
        "total_count": len(registry),
        "processed_count": len(registry),
        "quality_counts": {key: counters.get(key, 0) for key in ("passed", "partial", "blocked")},
        "scored_count": counters["scored"],
        "inserted_count": counters["inserted"],
        "updated_count": counters["updated"],
        "writes_performed": bool(registry),
        "future_data_used": False,
        "capital_data_mode": next(iter(capital_modes)) if len(capital_modes) == 1 else "mixed" if capital_modes else "missing",
        "capital_quality_counts": {key: capital_counters.get(key, 0) for key in ("passed", "partial", "blocked")},
        "capital_scored_count": capital_counters["scored"],
        "attribution_quality_counts": {key: attribution_counters.get(key, 0) for key in ("passed", "partial", "blocked")},
        "attribution_scored_count": attribution_counters["scored"],
    }
