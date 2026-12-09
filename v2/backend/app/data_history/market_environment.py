from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION


def _dump(value: Any, default: Any) -> str:
    return json.dumps(value if value is not None else default, ensure_ascii=False, sort_keys=True, default=str)


def _load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _row_to_snapshot(row) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    for field, default in (
        ("features_json", {}),
        ("weights_json", {}),
        ("factor_breakdown_json", []),
        ("source_quality_json", {}),
        ("evidence_refs_json", []),
    ):
        item[field.removesuffix("_json")] = _load(item.pop(field), default)
    return item


def persist_market_environment_score(score: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(score, dict):
        raise ValueError("market environment score must be an object")
    trade_date = str(score.get("trade_date") or "").strip()[:10]
    if len(trade_date) != 10:
        raise ValueError("market environment score requires trade_date")
    now = datetime.now(timezone.utc).isoformat()
    row = {
        "snapshot_id": f"me-{trade_date}-{str(score.get('score_version') or MARKET_ENVIRONMENT_SCORE_VERSION)}",
        "trade_date": trade_date,
        "as_of": str(score.get("as_of") or f"{trade_date}T00:00:00+08:00"),
        "score_version": str(score.get("score_version") or MARKET_ENVIRONMENT_SCORE_VERSION),
        "total_score": float(score.get("total_score") or 0),
        "regime_label": str(score.get("regime_label") or "震荡环境"),
        "quality_status": str(score.get("quality_status") or "unknown"),
        "confidence": float(score.get("confidence")) if score.get("confidence") is not None else None,
        "features_json": _dump(score.get("features"), {}),
        "weights_json": _dump(score.get("weights"), {}),
        "factor_breakdown_json": _dump(score.get("factors"), []),
        "source_quality_json": _dump(score.get("source_quality"), {}),
        "evidence_refs_json": _dump(
            sorted({ref for factor in score.get("factors") or [] for ref in factor.get("source_refs") or []}),
            [],
        ),
        "created_at": now,
        "updated_at": now,
    }
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_environment_snapshot_v2
            (snapshot_id, trade_date, as_of, score_version, score_schema_version,
             total_score, regime_label, quality_status, confidence, features_json,
             weights_json, factor_breakdown_json, source_quality_json, evidence_refs_json,
             created_at, updated_at)
            VALUES
            (:snapshot_id, :trade_date, :as_of, :score_version, 'score_v2_protocol_v1',
             :total_score, :regime_label, :quality_status, :confidence, :features_json,
             :weights_json, :factor_breakdown_json, :source_quality_json, :evidence_refs_json,
             :created_at, :updated_at)
            ON CONFLICT(trade_date, score_version) DO UPDATE SET
                as_of=excluded.as_of,
                total_score=excluded.total_score,
                regime_label=excluded.regime_label,
                quality_status=excluded.quality_status,
                confidence=excluded.confidence,
                features_json=excluded.features_json,
                weights_json=excluded.weights_json,
                factor_breakdown_json=excluded.factor_breakdown_json,
                source_quality_json=excluded.source_quality_json,
                evidence_refs_json=excluded.evidence_refs_json,
                updated_at=excluded.updated_at
            """,
            row,
        )
        conn.commit()
        saved = conn.execute(
            "SELECT * FROM market_environment_snapshot_v2 WHERE trade_date=? AND score_version=?",
            (trade_date, row["score_version"]),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_snapshot(saved) or {}


def list_market_environment_snapshots(limit: int = 90) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM market_environment_snapshot_v2 ORDER BY trade_date DESC, updated_at DESC LIMIT ?",
            (max(1, min(int(limit), 3650)),),
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_snapshot(row) for row in rows if row is not None]


def get_latest_market_environment_snapshot(trade_date: str | None = None) -> dict[str, Any] | None:
    target_date = str(trade_date or "").strip()[:10]
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_environment_snapshot_v2 WHERE score_version=? "
            + ("AND trade_date=? " if target_date else "")
            + "ORDER BY trade_date DESC,julianday(as_of) DESC,updated_at DESC LIMIT 1",
            (MARKET_ENVIRONMENT_SCORE_VERSION, target_date) if target_date else (MARKET_ENVIRONMENT_SCORE_VERSION,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_snapshot(row)


def get_market_environment_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT trade_date) AS date_count,
                   MIN(trade_date) AS min_trade_date,
                   MAX(trade_date) AS max_trade_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN quality_status='passed' THEN 0 ELSE 1 END) AS partial_count
            FROM market_environment_snapshot_v2
            """
        ).fetchone()
    finally:
        conn.close()
    result = dict(row)
    row_count = int(result.get("row_count") or 0)
    result["partial_rate"] = round(int(result.get("partial_count") or 0) / row_count * 100, 2) if row_count else 0
    return result
