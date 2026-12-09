from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_universe.scope import resolve_universe_scope
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION
from app.themes.stages import compute_theme_stage


HISTORICAL_THEME_STAGE_RECOMPUTE_VERSION = "historical_theme_stage_recompute_v1"


def _date_text(value: Any) -> str:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed


def _scope_clause(scope_id: str) -> tuple[str, list[Any]]:
    return "universe_snapshot_id=?", [scope_id]


def _row_with_json(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["score"] = _load_json(item.pop("score_json", "{}"), {})
    item["source_quality"] = _load_json(item.pop("source_quality_json", "{}"), {})
    return item


def _stage_with_json(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["features"] = _load_json(item.pop("features_json", "{}"), {})
    item["weights"] = _load_json(item.pop("weights_json", "{}"), {})
    item["source_quality"] = _load_json(item.pop("source_quality_json", "{}"), {})
    item["evidence_refs"] = _load_json(item.pop("evidence_refs_json", "[]"), [])
    return item


def _visible_event(event: dict[str, Any], target_date: str) -> bool:
    event_date = _date_text(event.get("event_date"))
    published_date = _date_text(event.get("published_at"))
    as_of_date = _date_text(event.get("as_of"))
    if not event_date or event_date > target_date:
        return False
    if published_date and published_date > target_date:
        return False
    if as_of_date and as_of_date > target_date:
        return False
    return True


def _strict_scope(scope: dict[str, Any]) -> bool:
    snapshot = scope.get("snapshot") or {}
    return (
        str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
        and str(snapshot.get("quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
        and str(snapshot.get("state_quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    )


def _load_inputs(*, domain_id: str, target_date: str, universe_snapshot_id: str) -> dict[str, Any]:
    init_db()
    scope_sql, scope_params = _scope_clause(universe_snapshot_id)
    conn = get_conn()
    try:
        target_rows = conn.execute(
            f"""
            SELECT * FROM theme_score_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND score_version=? AND {scope_sql}
            ORDER BY updated_at DESC, snapshot_id
            """,
            [domain_id, target_date, THEME_MAINLINE_DYNAMIC_SCORE_VERSION, *scope_params],
        ).fetchall()
        score_rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
        stage_rows = conn.execute(
            f"""
            SELECT * FROM theme_stage_snapshot_v2
            WHERE domain_id=? AND snapshot_date=? AND score_version=? AND {scope_sql}
            ORDER BY updated_at DESC, stage_snapshot_id
            """,
            [domain_id, target_date, THEME_MAINLINE_DYNAMIC_SCORE_VERSION, *scope_params],
        ).fetchall()
        for target in target_rows:
            theme_id = str(target["theme_id"] or "").strip()
            score_version = str(target["score_version"] or "").strip()
            if not theme_id or not score_version:
                continue
            history = conn.execute(
                f"""
                SELECT * FROM theme_score_snapshot_v2
                WHERE domain_id=? AND theme_id=? AND score_version=?
                  AND snapshot_date<=? AND {scope_sql}
                ORDER BY snapshot_date ASC, updated_at ASC, snapshot_id ASC
                """,
                [domain_id, theme_id, score_version, target_date, *scope_params],
            ).fetchall()
            score_rows[(theme_id, score_version)] = [_row_with_json(row) for row in history]
    finally:
        conn.close()

    original_by_theme: dict[str, dict[str, Any]] = {}
    for row in stage_rows:
        theme_id = str(row["theme_id"] or "").strip()
        if theme_id and theme_id not in original_by_theme:
            original_by_theme[theme_id] = _stage_with_json(row)
    return {
        "targets": [_row_with_json(row) for row in target_rows],
        "score_rows": score_rows,
        "original_by_theme": original_by_theme,
    }


def _original_payload(original: dict[str, Any] | None) -> dict[str, Any] | None:
    if original is None:
        return None
    return {
        "stage_snapshot_id": original.get("stage_snapshot_id"),
        "stage_version": original.get("stage_version"),
        "stage_label": original.get("stage_label"),
        "stage_score": original.get("stage_score"),
        "confidence": original.get("confidence"),
        "quality_status": (original.get("source_quality") or {}).get("quality_status"),
    }


def _recompute_one(target: dict[str, Any], inputs: dict[str, Any], target_date: str) -> dict[str, Any]:
    theme_id = str(target.get("theme_id") or "").strip()
    score_version = str(target.get("score_version") or "").strip()
    history = inputs["score_rows"].get((theme_id, score_version), [])
    original = inputs["original_by_theme"].get(theme_id)
    if not history:
        return {
            "theme_id": theme_id,
            "theme_name": target.get("theme_name") or theme_id,
            "status": "blocked",
            "missing_inputs": ["theme_score_history"],
            "original": _original_payload(original),
        }
    try:
        stage = compute_theme_stage(
            history,
            as_of=target_date,
            previous_stage_label=(original or {}).get("previous_stage_label"),
        )
    except (TypeError, ValueError) as exc:
        return {
            "theme_id": theme_id,
            "theme_name": target.get("theme_name") or theme_id,
            "status": "blocked",
            "missing_inputs": ["theme_stage_calculation"],
            "error": f"{exc.__class__.__name__}: {exc}",
            "original": _original_payload(original),
        }

    original_label = str((original or {}).get("stage_label") or "")
    original_score = (original or {}).get("stage_score")
    recomputed_label = str(stage.get("stage_label") or "")
    recomputed_score = stage.get("stage_score")
    score_delta = None
    if original_score is not None and recomputed_score is not None:
        score_delta = round(float(recomputed_score) - float(original_score), 4)
    label_changed = bool(original and original_label != recomputed_label)
    changed = label_changed or score_delta not in (None, 0)
    quality_status = str(stage.get("quality_status") or "partial")
    return {
        "theme_id": theme_id,
        "theme_name": target.get("theme_name") or theme_id,
        "status": "partial" if quality_status != "passed" else "changed" if changed else "unchanged",
        "missing_inputs": list((stage.get("source_quality") or {}).get("missing_items") or []),
        "original": _original_payload(original),
        "recomputed": {
            "stage_version": stage.get("stage_version"),
            "stage_label": recomputed_label,
            "stage_score": recomputed_score,
            "confidence": stage.get("confidence"),
            "quality_status": quality_status,
            "features": stage.get("features") or {},
            "weights": stage.get("weights") or {},
            "evidence_refs": stage.get("evidence_refs") or [],
        },
        "stage_score_delta": score_delta,
        "stage_label_changed": label_changed,
        "source_summary": {
            "score_snapshot_count": len(history),
            "score_version": score_version,
        },
    }


def recompute_historical_theme_stage(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str | None,
) -> dict[str, Any]:
    target_date = _date_text(trade_date)
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not target_date:
        raise ValueError("historical theme stage recompute requires an ISO trade_date")
    if not normalized_domain:
        raise ValueError("historical theme stage recompute requires domain_id")
    if not scope_id:
        raise ValueError("historical theme stage recompute requires universe_snapshot_id")

    scope = resolve_universe_scope(scope_id)
    inputs = _load_inputs(
        domain_id=normalized_domain,
        target_date=target_date,
        universe_snapshot_id=scope_id,
    )
    targets = inputs["targets"]
    gate = {
        "strict_ready": bool(_strict_scope(scope) and targets),
        "universe_scope": scope,
        "target_theme_score_count": len(targets),
        "blocking_reasons": [],
    }
    if not _strict_scope(scope):
        gate["blocking_reasons"].append("universe_snapshot_not_strict")
    if not targets:
        gate["blocking_reasons"].append("theme_score_target_coverage_missing")

    base = {
        "recompute_version": HISTORICAL_THEME_STAGE_RECOMPUTE_VERSION,
        "mode": "read_only",
        "trade_date": target_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "writes_performed": False,
        "future_data_used": False,
        "gate": gate,
        "rules": {
            "source_policy": "only current-version persisted theme score history bounded by target date",
            "future_data_policy": "score snapshot dates after target date are excluded",
            "recomputed_component": "theme_stage_snapshot_v2 -> compute_theme_stage",
        },
    }
    if not gate["strict_ready"]:
        return {
            **base,
            "status": "blocked",
            "result_count": 0,
            "changed_count": 0,
            "unchanged_count": 0,
            "partial_count": 0,
            "blocked_count": 0,
            "results": [],
        }

    results = [_recompute_one(target, inputs, target_date) for target in targets]
    return {
        **base,
        "status": "partial" if any(item["status"] in {"partial", "blocked"} for item in results) else "succeeded",
        "result_count": len(results),
        "changed_count": sum(item["status"] == "changed" for item in results),
        "unchanged_count": sum(item["status"] == "unchanged" for item in results),
        "partial_count": sum(item["status"] == "partial" for item in results),
        "blocked_count": sum(item["status"] == "blocked" for item in results),
        "results": results,
    }


__all__ = [
    "HISTORICAL_THEME_STAGE_RECOMPUTE_VERSION",
    "recompute_historical_theme_stage",
]
