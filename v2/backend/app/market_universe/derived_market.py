from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from statistics import median
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope


DEFAULT_METRIC_VERSION = "universe_market_metrics_v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _metric_snapshot_id(universe_snapshot_id: str, as_of_date: str, metric_version: str) -> str:
    raw = f"universe_market_metric:{universe_snapshot_id}:{as_of_date}:{metric_version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _normalize_metric_row(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item["source_quality"] = _json_load(item.pop("source_quality_json", None), {})
    item["features"] = _json_load(item.pop("features_json", None), {})
    return item


def _daily_rows_for_scope(universe_snapshot_id: str, as_of_date: str) -> list[dict[str, Any]]:
    """Choose one highest-quality daily row per included universe member."""
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            WITH ranked_daily AS (
                SELECT d.stock_code, d.pct_change, d.amount, d.source_id,
                       d.quality_status, d.fetched_at,
                       ROW_NUMBER() OVER (
                           PARTITION BY d.stock_code
                           ORDER BY
                               CASE LOWER(COALESCE(d.quality_status, 'unknown'))
                                   WHEN 'passed' THEN 0
                                   WHEN 'partial' THEN 1
                                   WHEN 'degraded' THEN 2
                                   ELSE 3
                               END,
                               d.fetched_at DESC,
                               d.source_id ASC
                       ) AS row_rank
                FROM stock_daily_v2 d
                JOIN market_universe_member_v2 m
                  ON m.stock_code=d.stock_code
                WHERE m.snapshot_id=? AND m.is_included=1 AND d.trade_date=?
            )
            SELECT stock_code, pct_change, amount, source_id, quality_status, fetched_at
            FROM ranked_daily
            WHERE row_rank=1
            ORDER BY stock_code
            """,
            (universe_snapshot_id, as_of_date),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows]


def _included_member_count(universe_snapshot_id: str) -> int:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM market_universe_member_v2 WHERE snapshot_id=? AND is_included=1",
            (universe_snapshot_id,),
        ).fetchone()
    finally:
        conn.close()
    return int(row["count"] or 0) if row else 0


def _build_metric_payload(scope: dict[str, Any], daily_rows: list[dict[str, Any]]) -> dict[str, Any]:
    snapshot = scope.get("snapshot") or {}
    universe_snapshot_id = str(scope.get("universe_snapshot_id") or "")
    as_of_date = str(snapshot.get("as_of_date") or "")
    member_count = _included_member_count(universe_snapshot_id)
    observed_count = len(daily_rows)
    missing_count = max(0, member_count - observed_count)
    pct_changes = [float(row["pct_change"]) for row in daily_rows if row.get("pct_change") is not None]
    amounts = [float(row["amount"]) for row in daily_rows if row.get("amount") is not None]
    up_count = sum(1 for value in pct_changes if value > 0)
    down_count = sum(1 for value in pct_changes if value < 0)
    flat_count = sum(1 for value in pct_changes if value == 0)
    limit_up_proxy_count = sum(1 for value in pct_changes if value >= 9.8)
    limit_down_proxy_count = sum(1 for value in pct_changes if value <= -9.8)
    source_ids = sorted({str(row.get("source_id")) for row in daily_rows if row.get("source_id")})
    daily_quality_counts = dict(sorted(Counter(str(row.get("quality_status") or "unknown") for row in daily_rows).items()))
    coverage_pct = round(observed_count / member_count * 100, 4) if member_count else 0.0
    if member_count == 0:
        quality_status = "failed"
    elif not bool(scope.get("is_strict")):
        quality_status = "degraded"
    elif missing_count or any(status != "passed" for status in daily_quality_counts):
        quality_status = "partial"
    else:
        quality_status = "passed"

    features = {
        "metric_version": DEFAULT_METRIC_VERSION,
        "member_count": member_count,
        "daily_observed_count": observed_count,
        "daily_missing_count": missing_count,
        "coverage_pct": coverage_pct,
        "pct_change_observed_count": len(pct_changes),
        "amount_observed_count": len(amounts),
        "up_count": up_count,
        "down_count": down_count,
        "flat_count": flat_count,
        "limit_up_proxy_count": limit_up_proxy_count,
        "limit_down_proxy_count": limit_down_proxy_count,
        "total_amount": round(sum(amounts), 4) if amounts else None,
        "avg_pct_change": round(sum(pct_changes) / len(pct_changes), 6) if pct_changes else None,
        "median_pct_change": round(float(median(pct_changes)), 6) if pct_changes else None,
        "derivation": {
            "member_set": "market_universe_member_v2.is_included=1 for the explicit universe snapshot",
            "daily_row_selection": "one row per stock_code; passed quality, then fetched_at DESC, then source_id ASC",
            "up_count": "pct_change > 0",
            "down_count": "pct_change < 0",
            "flat_count": "pct_change == 0",
            "limit_up_proxy_count": "pct_change >= 9.8; proxy only, not board/ST-adjusted limit validation",
            "limit_down_proxy_count": "pct_change <= -9.8; proxy only, not board/ST-adjusted limit validation",
            "total_amount": "sum(amount) for the selected daily rows with a numeric amount",
        },
    }
    source_quality = {
        "universe_scope": {
            "status": scope.get("status"),
            "is_strict": bool(scope.get("is_strict")),
            "rule_id": snapshot.get("rule_id"),
            "rule_version": snapshot.get("rule_version"),
            "market": snapshot.get("market"),
            "as_of_date": as_of_date,
            "snapshot_quality_status": snapshot.get("quality_status"),
            "state_quality_status": snapshot.get("state_quality_status"),
        },
        "stock_daily": {
            "source_ids": source_ids,
            "quality_counts": daily_quality_counts,
            "observed_count": observed_count,
            "missing_member_count": missing_count,
        },
    }
    return {
        "metric_snapshot_id": _metric_snapshot_id(universe_snapshot_id, as_of_date, DEFAULT_METRIC_VERSION),
        "universe_snapshot_id": universe_snapshot_id,
        "as_of_date": as_of_date,
        "metric_version": DEFAULT_METRIC_VERSION,
        "scope_status": str(scope.get("status") or "scope_missing"),
        "quality_status": quality_status,
        "member_count": member_count,
        "observed_count": observed_count,
        "missing_count": missing_count,
        "coverage_pct": coverage_pct,
        "up_count": up_count,
        "down_count": down_count,
        "flat_count": flat_count,
        "limit_up_proxy_count": limit_up_proxy_count,
        "limit_down_proxy_count": limit_down_proxy_count,
        "total_amount": features["total_amount"],
        "avg_pct_change": features["avg_pct_change"],
        "median_pct_change": features["median_pct_change"],
        "source_quality_json": _json_dump(source_quality),
        "features_json": _json_dump(features),
    }


def build_universe_market_metric(
    universe_snapshot_id: str | None,
    *,
    metric_version: str = DEFAULT_METRIC_VERSION,
) -> dict[str, Any]:
    """Build a scope-bound market metric row without falling back to latest scope."""
    scope = resolve_universe_scope(universe_snapshot_id)
    if scope.get("status") != "resolved":
        return {
            "ok": False,
            "data": {"universe_scope": scope},
            "error": f"Universe scope is {scope.get('status')}",
        }
    if metric_version != DEFAULT_METRIC_VERSION:
        return {
            "ok": False,
            "data": {"universe_scope": scope},
            "error": f"Unsupported metric_version: {metric_version}",
        }

    snapshot = scope.get("snapshot") or {}
    as_of_date = str(snapshot.get("as_of_date") or "")
    if not as_of_date:
        return {
            "ok": False,
            "data": {"universe_scope": scope},
            "error": "Universe snapshot is missing as_of_date",
        }
    payload = _build_metric_payload(scope, _daily_rows_for_scope(str(scope["universe_snapshot_id"]), as_of_date))
    now = _now()
    payload["created_at"] = now
    payload["updated_at"] = now

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO universe_market_metric_daily_v2
            (metric_snapshot_id, universe_snapshot_id, as_of_date, metric_version,
             scope_status, quality_status, member_count, observed_count, missing_count,
             coverage_pct, up_count, down_count, flat_count, limit_up_proxy_count,
             limit_down_proxy_count, total_amount, avg_pct_change, median_pct_change,
             source_quality_json, features_json, created_at, updated_at)
            VALUES
            (:metric_snapshot_id, :universe_snapshot_id, :as_of_date, :metric_version,
             :scope_status, :quality_status, :member_count, :observed_count, :missing_count,
             :coverage_pct, :up_count, :down_count, :flat_count, :limit_up_proxy_count,
             :limit_down_proxy_count, :total_amount, :avg_pct_change, :median_pct_change,
             :source_quality_json, :features_json, :created_at, :updated_at)
            ON CONFLICT(universe_snapshot_id, as_of_date, metric_version) DO UPDATE SET
                scope_status=excluded.scope_status,
                quality_status=excluded.quality_status,
                member_count=excluded.member_count,
                observed_count=excluded.observed_count,
                missing_count=excluded.missing_count,
                coverage_pct=excluded.coverage_pct,
                up_count=excluded.up_count,
                down_count=excluded.down_count,
                flat_count=excluded.flat_count,
                limit_up_proxy_count=excluded.limit_up_proxy_count,
                limit_down_proxy_count=excluded.limit_down_proxy_count,
                total_amount=excluded.total_amount,
                avg_pct_change=excluded.avg_pct_change,
                median_pct_change=excluded.median_pct_change,
                source_quality_json=excluded.source_quality_json,
                features_json=excluded.features_json,
                updated_at=excluded.updated_at
            """,
            payload,
        )
        conn.commit()
        saved = conn.execute(
            "SELECT * FROM universe_market_metric_daily_v2 WHERE universe_snapshot_id=? AND as_of_date=? AND metric_version=?",
            (payload["universe_snapshot_id"], payload["as_of_date"], payload["metric_version"]),
        ).fetchone()
    finally:
        conn.close()
    result = _normalize_metric_row(dict(saved))
    result["universe_scope"] = scope
    return {"ok": True, "data": result, "error": None}


def get_universe_market_metric(
    universe_snapshot_id: str | None,
    *,
    as_of_date: str | None = None,
    metric_version: str = DEFAULT_METRIC_VERSION,
) -> dict[str, Any]:
    scope = resolve_universe_scope(universe_snapshot_id)
    if scope.get("status") != "resolved":
        return {
            "ok": False,
            "data": {"universe_scope": scope},
            "error": f"Universe scope is {scope.get('status')}",
        }
    clauses = ["universe_snapshot_id=?", "metric_version=?"]
    params: list[Any] = [scope["universe_snapshot_id"], metric_version]
    if as_of_date:
        clauses.append("as_of_date=?")
        params.append(str(as_of_date)[:10])
    conn = get_conn()
    try:
        row = conn.execute(
            f"SELECT * FROM universe_market_metric_daily_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY as_of_date DESC, updated_at DESC LIMIT 1",
            params,
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {"ok": True, "data": None, "error": None}
    result = _normalize_metric_row(dict(row))
    result["universe_scope"] = scope
    return {"ok": True, "data": result, "error": None}
