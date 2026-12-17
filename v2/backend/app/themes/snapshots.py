from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any

from app.db.connection import get_conn, init_db
from app.themes.configuration import resolve_domain_universe_scope
from app.themes.score_history import (
    THEME_SCORE_HISTORY_VIEW_VERSION,
    normalize_theme_score_history_snapshot,
)


def _json_dump(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _snapshot_date(as_of: str) -> str:
    observed = datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))
    if observed.tzinfo is None:
        raise ValueError("snapshot as_of requires an explicit timezone")
    return observed.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()


def _snapshot_id(
    domain_id: str,
    theme_id: str,
    score_version: str,
    snapshot_date: str,
    universe_snapshot_id: str | None,
) -> str:
    scope = str(universe_snapshot_id or 'scope_missing').strip() or 'scope_missing'
    return f"theme_mainline:{domain_id}:{theme_id}:{score_version}:{snapshot_date}:{scope}"


def _row_to_snapshot(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["score"] = _json_load(item.pop("score_json", "{}"), {})
    item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
    return normalize_theme_score_history_snapshot(item)


def persist_theme_score_snapshot(
    domain_id: str,
    theme: dict[str, Any],
    score: dict[str, Any] | None = None,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    init_db()
    active_score = score or theme.get("mainline_score") or {}
    if not active_score.get("total_score") and active_score.get("total_score") != 0:
        raise ValueError("Theme mainline score is missing total_score")
    theme_id = str(theme.get("theme_id") or "").strip()
    if not domain_id or not theme_id:
        raise ValueError("domain_id and theme_id are required")
    score_version = str(active_score.get("score_version") or "unknown_score")
    from app.themes.configuration import validate_score_configuration
    from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION

    validate_score_configuration(domain_id, theme_id, active_score, version=THEME_MAINLINE_DYNAMIC_SCORE_VERSION)
    as_of = str(active_score.get("as_of") or datetime.now(timezone.utc).isoformat())
    universe_scope = resolve_domain_universe_scope(universe_snapshot_id)
    snapshot_date = _snapshot_date(as_of)
    scope_id = universe_scope.get("universe_snapshot_id")
    snapshot_id = _snapshot_id(domain_id, theme_id, score_version, snapshot_date, scope_id)
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        exact_row = conn.execute(
            """
            SELECT snapshot_id, universe_snapshot_id
            FROM theme_score_snapshot_v2
            WHERE domain_id=? AND theme_id=? AND score_version=? AND snapshot_date=?
              AND ((universe_snapshot_id=? ) OR (universe_snapshot_id IS NULL AND ? IS NULL))
            LIMIT 1
            """,
            (domain_id, theme_id, score_version, snapshot_date, scope_id, scope_id),
        ).fetchone()
        if exact_row is not None:
            snapshot_id = exact_row["snapshot_id"]
        conn.execute(
            """
            INSERT INTO theme_score_snapshot_v2
            (snapshot_id, domain_id, theme_id, theme_name, score_type, score_version,
             score_schema_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, rating, score_json, source_quality_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                theme_name=excluded.theme_name,
                score_type=excluded.score_type,
                score_schema_version=excluded.score_schema_version,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                as_of=excluded.as_of,
                total_score=excluded.total_score,
                rating=excluded.rating,
                score_json=excluded.score_json,
                source_quality_json=excluded.source_quality_json,
                updated_at=excluded.updated_at
            """,
            (
                snapshot_id,
                domain_id,
                theme_id,
                str(theme.get("theme_name") or theme_id),
                str(active_score.get("score_type") or "theme_mainline"),
                score_version,
                str(active_score.get("score_schema_version") or "score_v2_protocol_v1"),
                universe_scope.get("universe_snapshot_id"),
                universe_scope.get("status") or "scope_missing",
                snapshot_date,
                as_of,
                float(active_score.get("total_score") or 0),
                active_score.get("rating"),
                _json_dump(active_score),
                _json_dump(active_score.get("source_quality") or {}),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM theme_score_snapshot_v2 WHERE snapshot_id=?",
            (snapshot_id,),
        ).fetchone()
        result = _row_to_snapshot(row)
        result["universe_scope"] = universe_scope
        return result
    finally:
        conn.close()


def list_theme_score_snapshots(
    domain_id: str,
    theme_id: str,
    limit: int = 90,
    score_version: str | None = "theme_mainline_dynamic_v3",
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    from app.themes.configuration import score_configuration_hash
    from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION

    if score_version != THEME_MAINLINE_DYNAMIC_SCORE_VERSION:
        raise ValueError("score_version_mismatch")
    config_hash = score_configuration_hash(domain_id, theme_id)
    init_db()
    universe_scope = resolve_domain_universe_scope(universe_snapshot_id)
    safe_limit = max(1, min(int(limit), 3650))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM theme_score_snapshot_v2
                WHERE domain_id=? AND theme_id=? AND score_version=?
                  AND json_extract(source_quality_json, '$.config_hash')=?
                  AND ((universe_snapshot_id=? ) OR (universe_snapshot_id IS NULL AND ? IS NULL))
                ORDER BY snapshot_date DESC
                LIMIT ?
            ) ORDER BY snapshot_date ASC
            """,
            (domain_id, theme_id, score_version, config_hash, universe_scope.get("universe_snapshot_id"), universe_scope.get("universe_snapshot_id"), safe_limit),
        ).fetchall()
        snapshots = [_row_to_snapshot(row) for row in rows]
        return {
            "domain_id": domain_id,
            "theme_id": theme_id,
            "score_version": score_version,
            "history_view_version": THEME_SCORE_HISTORY_VIEW_VERSION,
            "universe_snapshot_id": universe_scope.get("universe_snapshot_id"),
            "scope_status": universe_scope.get("status"),
            "universe_scope": universe_scope,
            "snapshot_count": len(snapshots),
            "snapshots": snapshots,
        }
    finally:
        conn.close()


def list_theme_score_history_as_of(
    domain_id: str,
    theme_id: str,
    *,
    as_of: str | None = None,
    limit: int = 90,
    score_version: str | None = "theme_mainline_dynamic_v3",
    target_universe_snapshot_id: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    """Read one score per date while preserving each date's universe scope."""

    from app.themes.configuration import score_configuration_hash
    from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION

    if score_version != THEME_MAINLINE_DYNAMIC_SCORE_VERSION:
        raise ValueError("score_version_mismatch")
    config_hash = score_configuration_hash(domain_id, theme_id)
    requested_as_of = str(as_of or "").strip()[:10] or None
    target_scope = str(target_universe_snapshot_id or "").strip() or None
    safe_limit = max(1, min(int(limit), 3650))
    params: list[Any] = [domain_id, theme_id, config_hash]
    where = "domain_id=? AND theme_id=? AND json_extract(source_quality_json, '$.config_hash')=?"
    if score_version:
        where += " AND score_version=?"
        params.append(score_version)
    if target_scope:
        where += " AND universe_snapshot_id IS NOT NULL"
    if requested_as_of:
        where += " AND snapshot_date<=?"
        params.append(requested_as_of)
    if analysis_cutoff:
        from app.scoring.context import analysis_cutoff_for_date
        cutoff = analysis_cutoff_for_date(requested_as_of, analysis_cutoff)
        where += " AND julianday(as_of)<=julianday(?)"
        params.append(cutoff)
    order_params: list[Any] = []
    if requested_as_of and target_scope:
        preferred_scope_order = (
            "CASE WHEN snapshot_date=? AND universe_snapshot_id=? THEN 2 "
            "WHEN universe_snapshot_id IS NOT NULL THEN 1 ELSE 0 END DESC"
        )
        order_params.extend([requested_as_of, target_scope])
    else:
        preferred_scope_order = "CASE WHEN universe_snapshot_id IS NOT NULL THEN 1 ELSE 0 END DESC"
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM theme_score_snapshot_v2
            WHERE {where}
            ORDER BY snapshot_date DESC, {preferred_scope_order}, updated_at DESC, snapshot_id DESC
            """,
            [*params, *order_params],
        ).fetchall()
    finally:
        conn.close()

    by_date: dict[str, Any] = {}
    for row in rows:
        snapshot_date = str(row["snapshot_date"] or "").strip()[:10]
        if snapshot_date and snapshot_date not in by_date:
            by_date[snapshot_date] = row
    selected_rows = [by_date[key] for key in sorted(by_date)[-safe_limit:]]
    snapshots = [_row_to_snapshot(row) for row in selected_rows]
    target_scope_match = True
    if requested_as_of and target_scope:
        target_scope_match = any(
            str(row.get("snapshot_date") or "")[:10] == requested_as_of
            and str(row.get("universe_snapshot_id") or "").strip() == target_scope
            for row in snapshots
        )
    return {
        "domain_id": domain_id,
        "theme_id": theme_id,
        "score_version": score_version,
        "history_view_version": THEME_SCORE_HISTORY_VIEW_VERSION,
        "scope_mode": "per_trade_date",
        "target_universe_snapshot_id": target_scope,
        "target_scope_match": target_scope_match,
        "snapshot_count": len(snapshots),
        "scope_count": len({str(row.get("universe_snapshot_id") or "") for row in snapshots}),
        "snapshots": snapshots,
    }


def get_theme_score_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            '''
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT snapshot_date) AS date_count,
                   COUNT(DISTINCT domain_id) AS domain_count,
                   COUNT(DISTINCT theme_id) AS theme_count,
                   MIN(snapshot_date) AS min_snapshot_date,
                   MAX(snapshot_date) AS max_snapshot_date,
                   MAX(updated_at) AS latest_updated_at
            FROM theme_score_snapshot_v2
            '''
        ).fetchone()
        source_rows = conn.execute(
            "SELECT source_quality_json FROM theme_score_snapshot_v2"
        ).fetchall()
    finally:
        conn.close()
    result = dict(row)
    source_stats: dict[str, dict[str, Any]] = {}
    evidence_count = 0
    failed_count = 0
    fallback_count = 0
    missing_factor_ids: set[str] = set()
    for source_row in source_rows:
        quality = _json_load(source_row["source_quality_json"], {})
        if not isinstance(quality, dict):
            continue
        evidence_count += int(quality.get("evidence_count") or 0)
        failed_count += int(quality.get("failed_count") or 0)
        fallback_count += int(quality.get("fallback_count") or 0)
        missing_factor_ids.update(str(value) for value in quality.get("missing_factor_ids") or [] if value)
        for source_id in quality.get("source_ids") or []:
            normalized = str(source_id or "").strip()
            if normalized:
                item = source_stats.setdefault(normalized, {"source_id": normalized, "row_count": 0})
                item["row_count"] += 1
    result["source_count"] = len(source_stats)
    result["source_ids"] = sorted(source_stats)
    result["sources"] = [source_stats[source_id] for source_id in sorted(source_stats)]
    result["evidence_count"] = evidence_count
    result["failed_count"] = failed_count
    result["fallback_count"] = fallback_count
    result["missing_factor_ids"] = sorted(missing_factor_ids)
    return result
