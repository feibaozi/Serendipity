from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.themes.configuration import resolve_domain_universe_scope
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION


THEME_STAGE_VERSION = "theme_stage_rule_v2"
THEME_STAGE_WEIGHTS = {
    "current_score": 0.60 / 0.85,
    "momentum_5d": 0.25 / 0.85,
}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date_text(value: Any) -> str:
    text = str(value or "")[:10]
    try:
        date.fromisoformat(text)
    except ValueError:
        return ""
    return text


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, value)), 4)


def _direction_sign(value: Any) -> float:
    direction = str(value or "").strip().lower()
    if direction == "positive":
        return 1.0
    if direction == "negative":
        return -1.0
    return 0.0


def _history_rows(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = [row for row in history if isinstance(row, dict) and _date_text(row.get("snapshot_date"))]
    return sorted(rows, key=lambda row: _date_text(row.get("snapshot_date")))


def _score_at_or_before(rows: list[dict[str, Any]], target: str) -> float | None:
    values = [
        _number(row.get("total_score"))
        for row in rows
        if _date_text(row.get("snapshot_date")) <= target
    ]
    return values[-1] if values else None


def compute_theme_stage(
    history: list[dict[str, Any]],
    *,
    as_of: str | None = None,
    previous_stage_label: str | None = None,
) -> dict[str, Any]:
    rows = _history_rows(history)
    if as_of is not None:
        requested_date = _date_text(as_of)
        if not requested_date:
            raise ValueError("invalid_stage_date")
        rows = [row for row in rows if _date_text(row.get("snapshot_date")) <= requested_date]
    if not rows:
        raise ValueError("theme score history is empty")
    fingerprints = {(row.get("source_quality") or {}).get("config_hash") for row in rows}
    if len(fingerprints) > 1:
        raise ValueError("mixed_score_configuration")
    latest = rows[-1]
    snapshot_date = _date_text(as_of) or _date_text(latest.get("snapshot_date"))
    current_score = _score_at_or_before(rows, snapshot_date)
    if current_score is None:
        raise ValueError("theme score is missing for stage date")
    prior_5d = _score_at_or_before(rows, (date.fromisoformat(snapshot_date) - timedelta(days=7)).isoformat())
    prior_20d = _score_at_or_before(rows, (date.fromisoformat(snapshot_date) - timedelta(days=30)).isoformat())
    momentum_5d = round(current_score - prior_5d, 4) if prior_5d is not None else None
    momentum_20d = round(current_score - prior_20d, 4) if prior_20d is not None else None

    momentum_score = _clip(50 + (momentum_5d or 0) * 5 + (momentum_20d or 0) * 2)
    stage_score = round(
        current_score * THEME_STAGE_WEIGHTS["current_score"]
        + momentum_score * THEME_STAGE_WEIGHTS["momentum_5d"],
        4,
    )

    short_change = momentum_5d or 0
    if current_score >= 80 and short_change >= 3:
        stage_label = "高潮"
    elif current_score >= 65 and short_change >= 1:
        stage_label = "主线"
    elif current_score >= 55 and short_change >= 3:
        stage_label = "启动"
    elif current_score >= 60 and short_change <= -3:
        stage_label = "分歧"
    elif current_score < 55 or short_change <= -4:
        stage_label = "退潮"
    else:
        stage_label = "观察"

    source_quality = latest.get("source_quality") or {}
    if not isinstance(source_quality, dict):
        source_quality = {}
    missing_items = [str(item) for item in source_quality.get("missing_factor_ids") or [] if item]
    if prior_5d is None:
        missing_items.append("theme_score_history_5d")
    quality_status = "passed" if rows and prior_5d is not None and not missing_items else "partial"
    quality_state = "warmup" if prior_5d is None else "source_incomplete" if missing_items else "passed"
    confidence = round(
        min(100, max(0, (70 if prior_5d is not None else 45) - min(len(missing_items) * 10, 40))),
        2,
    )
    rules = [
        {
            "rule_id": "high_score_rising",
            "label": "高分上行",
            "threshold": "current_score >= 80 and momentum_5d >= 3",
            "observed": f"{current_score:.2f}, {short_change:.2f}",
            "status": "hit" if stage_label == "高潮" else "miss",
        },
        {
            "rule_id": "mainline_rising",
            "label": "中高分持续上行",
            "threshold": "current_score >= 65 and momentum_5d >= 1",
            "observed": f"{current_score:.2f}, {short_change:.2f}",
            "status": "hit" if stage_label == "主线" else "miss",
        },
        {
            "rule_id": "divergence",
            "label": "高分回落",
            "threshold": "current_score >= 60 and momentum_5d <= -3",
            "observed": f"{current_score:.2f}, {short_change:.2f}",
            "status": "hit" if stage_label == "分歧" else "miss",
        },
        {
            "rule_id": "decay",
            "label": "低分或明显回落",
            "threshold": "current_score < 55 or momentum_5d <= -4",
            "observed": f"{current_score:.2f}, {short_change:.2f}",
            "status": "hit" if stage_label == "退潮" else "miss",
        },
    ]
    return {
        "stage_version": THEME_STAGE_VERSION,
        "snapshot_date": snapshot_date,
        "as_of": latest.get("as_of") or f"{snapshot_date}T00:00:00+08:00",
        "stage_label": stage_label,
        "stage_score": stage_score,
        "confidence": confidence,
        "previous_stage_label": previous_stage_label,
        "stage_changed": int(bool(previous_stage_label and previous_stage_label != stage_label)),
        "features": {
            "current_score": round(current_score, 4),
            "prior_score_5d": prior_5d,
            "prior_score_20d": prior_20d,
            "momentum_5d": momentum_5d,
            "momentum_20d": momentum_20d,
            "momentum_score": momentum_score,
            "rules": rules,
        },
        "weights": dict(THEME_STAGE_WEIGHTS),
        "source_quality": {
            "config_hash": source_quality.get("config_hash"),
            "quality_status": quality_status,
            "quality_state": quality_state,
            "missing_items": missing_items,
            "score_snapshot_count": len(rows),
            "source_ids": list(source_quality.get("source_ids") or []),
        },
        "evidence_refs": [
            {"type": "theme_score_snapshot", "snapshot_date": row.get("snapshot_date"), "snapshot_id": row.get("snapshot_id")}
            for row in rows[-2:]
        ],
        "quality_status": quality_status,
    }


def _json_dump(value: Any) -> str:
    import json

    return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _json_load(value: str | None, default: Any) -> Any:
    import json

    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _stage_id(domain_id: str, theme_id: str, score_version: str, snapshot_date: str, scope_id: str | None) -> str:
    return f"theme_stage:{domain_id}:{theme_id}:{THEME_STAGE_VERSION}:{score_version}:{snapshot_date}:{scope_id or 'scope_missing'}"


def _row_to_stage(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["features"] = _json_load(item.pop("features_json", "{}"), {})
    item["weights"] = _json_load(item.pop("weights_json", "{}"), {})
    item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
    item["evidence_refs"] = _json_load(item.pop("evidence_refs_json", "[]"), [])
    return item


def persist_theme_stage_snapshot(
    domain_id: str,
    theme_id: str,
    theme_name: str,
    stage: dict[str, Any],
    *,
    score_version: str,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    init_db()
    snapshot_date = _date_text(stage.get("snapshot_date"))
    if not domain_id or not theme_id or not snapshot_date:
        raise ValueError("domain_id, theme_id and snapshot_date are required")
    from app.themes.configuration import validate_score_configuration

    if stage.get("stage_version") != THEME_STAGE_VERSION:
        raise ValueError("stage_version_mismatch")
    validate_score_configuration(
        domain_id, theme_id, {**stage, "score_version": score_version},
        version=THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
    )
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    scope_id = scope.get("universe_snapshot_id")
    stage_id = _stage_id(domain_id, theme_id, score_version, snapshot_date, scope_id)
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        previous = conn.execute(
            """
            SELECT stage_label FROM theme_stage_snapshot_v2
            WHERE domain_id=? AND theme_id=? AND snapshot_date<?
              AND stage_version=? AND score_version=?
              AND json_extract(source_quality_json, '$.config_hash')=?
              AND ((universe_snapshot_id=? ) OR (universe_snapshot_id IS NULL AND ? IS NULL))
            ORDER BY snapshot_date DESC LIMIT 1
            """,
            (domain_id, theme_id, snapshot_date, THEME_STAGE_VERSION, score_version,
             stage["source_quality"]["config_hash"], scope_id, scope_id),
        ).fetchone()
        previous_label = stage.get("previous_stage_label") or (previous["stage_label"] if previous else None)
        changed = int(bool(previous_label and previous_label != stage.get("stage_label")))
        conn.execute(
            """
            INSERT INTO theme_stage_snapshot_v2
            (stage_snapshot_id, domain_id, theme_id, theme_name, stage_version, score_version,
             universe_snapshot_id, scope_status, snapshot_date, as_of, stage_label, stage_score,
             confidence, previous_stage_label, stage_changed, features_json, weights_json,
             source_quality_json, evidence_refs_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT DO UPDATE SET
                stage_snapshot_id=excluded.stage_snapshot_id,
                theme_name=excluded.theme_name,
                score_version=excluded.score_version,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                as_of=excluded.as_of,
                stage_label=excluded.stage_label,
                stage_score=excluded.stage_score,
                confidence=excluded.confidence,
                previous_stage_label=excluded.previous_stage_label,
                stage_changed=excluded.stage_changed,
                features_json=excluded.features_json,
                weights_json=excluded.weights_json,
                source_quality_json=excluded.source_quality_json,
                evidence_refs_json=excluded.evidence_refs_json,
                updated_at=excluded.updated_at
            """,
            (
                stage_id,
                domain_id,
                theme_id,
                theme_name or theme_id,
                THEME_STAGE_VERSION,
                score_version,
                scope_id,
                scope.get("status") or "scope_missing",
                snapshot_date,
                stage.get("as_of") or f"{snapshot_date}T00:00:00+08:00",
                stage.get("stage_label") or "观察",
                float(stage.get("stage_score") or 0),
                float(stage.get("confidence") or 0),
                previous_label,
                changed,
                _json_dump(stage.get("features") or {}),
                _json_dump(stage.get("weights") or {}),
                _json_dump({**(stage.get("source_quality") or {}), "quality_status": stage.get("quality_status")}),
                _json_dump(stage.get("evidence_refs") or []),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM theme_stage_snapshot_v2 WHERE stage_snapshot_id=?", (stage_id,)).fetchone()
        result = _row_to_stage(row)
        result["universe_scope"] = scope
        return result
    finally:
        conn.close()


def list_theme_stage_snapshots(
    domain_id: str,
    theme_id: str,
    *,
    limit: int = 90,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    from app.themes.configuration import score_configuration_hash

    config_hash = score_configuration_hash(domain_id, theme_id)
    init_db()
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    safe_limit = max(1, min(int(limit), 3650))
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM theme_stage_snapshot_v2
                WHERE domain_id=? AND theme_id=?
                  AND score_version=?
                  AND stage_version=? AND json_extract(source_quality_json, '$.config_hash')=?
                  AND ((universe_snapshot_id=? ) OR (universe_snapshot_id IS NULL AND ? IS NULL))
                ORDER BY snapshot_date DESC LIMIT ?
            ) ORDER BY snapshot_date ASC
            """,
            (domain_id, theme_id, THEME_MAINLINE_DYNAMIC_SCORE_VERSION, THEME_STAGE_VERSION, config_hash,
             scope.get("universe_snapshot_id"), scope.get("universe_snapshot_id"), safe_limit),
        ).fetchall()
    finally:
        conn.close()
    snapshots = [_row_to_stage(row) for row in rows]
    return {
        "domain_id": domain_id,
        "theme_id": theme_id,
        "stage_version": THEME_STAGE_VERSION,
        "score_version": THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
        "universe_snapshot_id": scope.get("universe_snapshot_id"),
        "scope_status": scope.get("status"),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "latest": snapshots[-1] if snapshots else None,
    }


def get_theme_stage_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT snapshot_date) AS date_count,
                   COUNT(DISTINCT domain_id) AS domain_count,
                   COUNT(DISTINCT theme_id) AS theme_count,
                   MIN(snapshot_date) AS min_snapshot_date,
                   MAX(snapshot_date) AS max_snapshot_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN source_quality_json LIKE '%\\\"quality_status\\\":\\\"partial\\\"%' THEN 1 ELSE 0 END) AS partial_count
            FROM theme_stage_snapshot_v2
            """
        ).fetchone()
    finally:
        conn.close()
    return dict(row)


__all__ = [
    "THEME_STAGE_VERSION",
    "THEME_STAGE_WEIGHTS",
    "compute_theme_stage",
    "get_theme_stage_snapshot_quality",
    "list_theme_stage_snapshots",
    "persist_theme_stage_snapshot",
]
