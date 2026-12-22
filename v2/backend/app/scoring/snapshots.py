from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope
from app.scoring.context import StockEvaluationContext


def _json_dump(value: Any) -> str:
    return json.dumps(
        value if value is not None else {},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def validate_context_scope(context: StockEvaluationContext) -> dict:
    snap_id = str(context.universe_snapshot_id or "").strip()
    if snap_id in {"qdc_native:all_a", "qdc_native_all_a"}:
        return {
            "status": "resolved",
            "universe_snapshot_id": snap_id,
            "trade_date": context.trade_date,
            "source": "qdc_market",
        }
    scope = resolve_universe_scope(context.universe_snapshot_id)
    if scope.get("status") != "resolved" or scope.get("trade_date") != context.trade_date:
        raise ValueError("universe scope must resolve to the evaluation trade_date")
    return scope


def _row_to_snapshot(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["score"] = _json_load(item.pop("score_json", "{}"), {})
    item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
    return item


def current_research_rows(rows: list[dict], domain_id: str, cutoff: str) -> list[dict]:
    """Reject old configuration, unrelated nodes and post-cutoff research scores."""
    from app.object_graph.service import domain_context
    from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION

    nodes, fingerprint = domain_context(domain_id)
    pairs = {(str(code).split('.')[0], node['node_id']) for node in nodes
             for code in node.get('a_share_tickers') or []}
    end = datetime.fromisoformat(cutoff).astimezone(timezone.utc)
    accepted = [row for row in rows if row.get('score_kind') == 'research_fit'
            and row.get('score_version') == STOCK_ALPHA_SCORE_VERSION
            and row.get('domain_id') == domain_id and row.get('config_hash') == fingerprint
            and (row.get('stock_code'), row.get('chain_node_id')) in pairs
            and datetime.fromisoformat(row['analysis_cutoff']).astimezone(timezone.utc) <= end]
    return sorted(accepted, key=lambda row: datetime.fromisoformat(row['analysis_cutoff']).timestamp(), reverse=True)


def persist_stock_score_snapshot(
    stock_code: str,
    score: dict[str, Any],
    *,
    context: StockEvaluationContext,
    stock_name: str | None = None,
    evidence_record_key: str | None = None,
) -> dict[str, Any]:
    """Persist one explainable stock score as a date/scope isolated fact."""
    context.validate_score(stock_code, score)
    normalized_code = context.stock_code
    if evidence_record_key is not None and evidence_record_key != context.record_key:
        raise ValueError("evidence_record_key does not match evaluation context")
    if not isinstance(score, dict) or score.get("total_score") is None:
        raise ValueError("stock score must contain total_score")

    scope = validate_context_scope(context)
    init_db()
    scope_id = context.universe_snapshot_id
    score_version = context.score_version
    as_of = context.analysis_cutoff
    snapshot_date = context.trade_date
    snapshot_id = context.record_key
    score = {**score, "as_of": as_of, "evaluation_context": context.to_dict()}
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO stock_score_snapshot_v2
            (snapshot_id, stock_code, stock_name, score_type, score_version,
             score_schema_version, universe_snapshot_id, scope_status, snapshot_date,
             as_of, total_score, rating, score_json, source_quality_json,
             evidence_record_key, created_at, updated_at,
             score_kind, analysis_cutoff, domain_id, chain_node_id, config_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                stock_name=excluded.stock_name,
                score_type=excluded.score_type,
                score_schema_version=excluded.score_schema_version,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                as_of=excluded.as_of,
                total_score=excluded.total_score,
                rating=excluded.rating,
                score_json=excluded.score_json,
                source_quality_json=excluded.source_quality_json,
                evidence_record_key=excluded.evidence_record_key,
                updated_at=excluded.updated_at
            """,
            (
                snapshot_id,
                normalized_code,
                stock_name,
                str(score.get("score_type") or "stock_alpha"),
                score_version,
                str(score.get("score_schema_version") or "score_v2_protocol_v1"),
                scope_id,
                scope.get("status") or "scope_missing",
                snapshot_date,
                as_of,
                float(score.get("total_score") or 0),
                score.get("rating"),
                _json_dump(score),
                _json_dump(score.get("source_quality") or {}),
                evidence_record_key,
                now,
                now,
                context.score_kind, context.analysis_cutoff, context.domain_id,
                context.chain_node_id, context.config_hash,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM stock_score_snapshot_v2 WHERE snapshot_id=?",
            (snapshot_id,),
        ).fetchone()
    finally:
        conn.close()

    result = _row_to_snapshot(row)
    result["universe_scope"] = scope
    return result


def list_stock_score_snapshots(
    context: StockEvaluationContext,
    *,
    limit: int = 90,
) -> dict[str, Any]:
    init_db()
    scope = validate_context_scope(context)
    identity = context.to_dict()
    exact = [key for key in identity if key not in {"analysis_cutoff", "trade_date"}]
    clauses = [f"{key}=?" for key in exact]
    clauses.extend(["analysis_cutoff<=?", "snapshot_date<=?"])
    params: list[Any] = [identity[key] for key in exact] + [context.analysis_cutoff, context.trade_date]
    params.append(max(1, min(int(limit), 3650)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM stock_score_snapshot_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY analysis_cutoff DESC LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    snapshots = [_row_to_snapshot(row) for row in rows]
    snapshots.reverse()
    return {
        "stock_code": context.stock_code,
        "score_version": context.score_version,
        "context": context.to_dict(),
        "universe_snapshot_id": scope.get("universe_snapshot_id"),
        "scope_status": scope.get("status"),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
    }


def get_stock_score_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT snapshot_date) AS date_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   MIN(snapshot_date) AS min_snapshot_date,
                   MAX(snapshot_date) AS max_snapshot_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN evidence_record_key IS NOT NULL THEN 1 ELSE 0 END) AS evidenced_count
            FROM stock_score_snapshot_v2
            """
        ).fetchone()
    finally:
        conn.close()
    result = dict(row)
    row_count = int(result.get("row_count") or 0)
    result["evidence_coverage_pct"] = round(
        int(result.get("evidenced_count") or 0) / row_count * 100,
        2,
    ) if row_count else 0
    return result
