from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.catalysts.effects import (
    FORMAL_CATALYST_ORIGIN,
    is_formal_event_visible,
    project_catalyst_event,
)
from app.db.connection import get_conn, init_db
from app.evidence.repository import get_evidence_relation_review_states


def _dump(value: Any, default: Any) -> str:
    return json.dumps(
        value if value is not None else default,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )


def _load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _row_to_event(row) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    for field, default in (
        ("matched_terms_json", []),
        ("evidence_refs_json", []),
        ("features_json", {}),
    ):
        item[field.removesuffix("_json")] = _load(item.pop(field), default)
    return item


def _as_of_date(value: str | None) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        try:
            return date.fromisoformat(raw[:10]).isoformat()
        except ValueError:
            pass
    return datetime.now(timezone.utc).date().isoformat()


def persist_catalyst_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    now = datetime.now(timezone.utc).isoformat()
    for index, event in enumerate(events or []):
        if not isinstance(event, dict) or not str(event.get("event_id") or "").strip():
            skipped.append({"index": str(index), "reason": "event_id is required"})
            continue
        try:
            features = event.get("features") if isinstance(event.get("features"), dict) else {}
            relation_id = str(features.get("evidence_relation_id") or "").strip()
            if features.get("formal_origin") != FORMAL_CATALYST_ORIGIN or not relation_id:
                raise ValueError("formal catalyst event requires a confirmed evidence relation")
            if "base_impact_score" not in features:
                raise ValueError("formal catalyst event requires base_impact_score")
            event_date = str(event.get("event_date") or "").strip()[:10]
            news_id = str(event.get("news_id") or "").strip()
            source_id = str(event.get("source_id") or "").strip()
            if len(event_date) != 10 or not news_id or not source_id:
                raise ValueError("event_date, news_id and source_id are required")
            rows.append(
                {
                    "event_id": str(event["event_id"]),
                    "news_id": news_id,
                    "event_date": event_date,
                    "event_time": event.get("event_time"),
                    "as_of": str(event.get("as_of") or now),
                    "published_at": event.get("published_at"),
                    "event_type": str(event.get("event_type") or "unknown"),
                    "direction": str(event.get("direction") or "neutral"),
                    "impact_scope": str(event.get("impact_scope") or "unmapped"),
                    "impact_score": float(event.get("impact_score") or 0),
                    "freshness_score": float(event.get("freshness_score") or 0),
                    "confidence": float(event.get("confidence") or 0),
                    "domain_id": event.get("domain_id"),
                    "theme_id": event.get("theme_id"),
                    "chain_node_id": event.get("chain_node_id"),
                    "stock_code": event.get("stock_code"),
                    "stock_name": event.get("stock_name"),
                    "title": str(event.get("title") or ""),
                    "summary": str(event.get("summary") or ""),
                    "source": event.get("source"),
                    "source_id": source_id,
                    "url": event.get("url"),
                    "matched_terms_json": _dump(event.get("matched_terms"), []),
                    "evidence_refs_json": _dump(event.get("evidence_refs"), []),
                    "features_json": _dump(features, {}),
                    "quality_status": str(event.get("quality_status") or "unknown"),
                    "created_at": str(event.get("created_at") or now),
                    "updated_at": now,
                }
            )
        except (TypeError, ValueError) as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO catalyst_event_v2
            (event_id, news_id, event_date, event_time, as_of, published_at,
             event_type, direction, impact_scope, impact_score, freshness_score,
             confidence, domain_id, theme_id, chain_node_id, stock_code,
             stock_name, title, summary, source, source_id, url,
             matched_terms_json, evidence_refs_json, features_json,
             quality_status, created_at, updated_at)
            VALUES
            (:event_id, :news_id, :event_date, :event_time, :as_of, :published_at,
             :event_type, :direction, :impact_scope, :impact_score, :freshness_score,
             :confidence, :domain_id, :theme_id, :chain_node_id, :stock_code,
             :stock_name, :title, :summary, :source, :source_id, :url,
             :matched_terms_json, :evidence_refs_json, :features_json,
             :quality_status, :created_at, :updated_at)
            ON CONFLICT(event_id) DO UPDATE SET
                news_id=excluded.news_id,
                event_date=excluded.event_date,
                event_time=excluded.event_time,
                as_of=catalyst_event_v2.as_of,
                published_at=excluded.published_at,
                event_type=excluded.event_type,
                direction=excluded.direction,
                impact_scope=excluded.impact_scope,
                impact_score=excluded.impact_score,
                freshness_score=excluded.freshness_score,
                confidence=excluded.confidence,
                domain_id=excluded.domain_id,
                theme_id=excluded.theme_id,
                chain_node_id=excluded.chain_node_id,
                stock_code=excluded.stock_code,
                stock_name=excluded.stock_name,
                title=excluded.title,
                summary=excluded.summary,
                source=excluded.source,
                source_id=excluded.source_id,
                url=excluded.url,
                matched_terms_json=excluded.matched_terms_json,
                evidence_refs_json=excluded.evidence_refs_json,
                features_json=excluded.features_json,
                quality_status=excluded.quality_status,
                updated_at=excluded.updated_at
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "received_count": len(events or []),
        "written_count": len(rows),
        "skipped_count": len(skipped),
        "skipped": skipped,
    }


def _table_exists(conn, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def list_catalyst_events(
    *,
    domain_id: str | None = None,
    theme_id: str | None = None,
    event_type: str | None = None,
    direction: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    as_of: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    init_db()
    effective_as_of = _as_of_date(as_of or end_date)
    conn = get_conn()
    try:
        has_legacy_evidence = _table_exists(conn, "evidence_relation_v2") and _table_exists(conn, "raw_evidence_v2")
        clauses: list[str] = ["json_valid(features_json)=1", "json_extract(features_json, '$.formal_origin')=?"]
        if has_legacy_evidence:
            clauses.append(
                "NOT EXISTS (SELECT 1 FROM evidence_relation_v2 r "
                "JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
                "WHERE r.relation_id=json_extract(catalyst_event_v2.features_json, '$.evidence_relation_id') "
                "AND e.evidence_type='news_policy_article')"
            )
        params: list[Any] = [FORMAL_CATALYST_ORIGIN]
        for column, value in (
            ("domain_id", domain_id),
            ("theme_id", theme_id),
            ("event_type", event_type),
            ("direction", direction),
        ):
            if value:
                clauses.append(f"{column}=?")
                params.append(str(value))
        if start_date:
            clauses.append("event_date>=?")
            params.append(str(start_date)[:10])
        if end_date:
            clauses.append("event_date<=?")
            params.append(str(end_date)[:10])
        clauses.extend((
            "event_date<=?",
            "(published_at IS NULL OR substr(published_at, 1, 10)<=?)",
            "substr(as_of, 1, 10)<=?",
        ))
        params.extend((effective_as_of, effective_as_of, effective_as_of))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 1000)))
        rows = conn.execute(
            f"SELECT * FROM catalyst_event_v2{where} "
            "ORDER BY event_date DESC, event_time DESC, impact_score DESC, event_id LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    raw_events = [_row_to_event(row) for row in rows]
    relation_ids = [
        str((event.get("features") or {}).get("evidence_relation_id") or "").strip()
        for event in raw_events
        if isinstance(event, dict) and isinstance(event.get("features"), dict)
    ]
    direct_relation_ids: set[str] = set()
    if relation_ids:
        conn = get_conn()
        try:
            if _table_exists(conn, "evidence_relation_relevance_v2"):
                direct_relation_ids = {
                    str(row["relation_id"])
                    for row in conn.execute(
                        "SELECT relation_id FROM evidence_relation_relevance_v2 "
                        "WHERE relevance_class='direct' AND relation_id IN ({})".format(
                            ",".join("?" for _ in relation_ids)
                        ),
                        relation_ids,
                    ).fetchall()
                }
        finally:
            conn.close()
    review_states = get_evidence_relation_review_states(relation_ids, as_of=effective_as_of)
    projected: list[dict[str, Any]] = []
    for event in raw_events:
        if event is None:
            continue
        relation_id = str((event.get("features") or {}).get("evidence_relation_id") or "").strip()
        review_event = review_states.get(relation_id)
        if (
            not review_event
            or review_event.get("review_status") != "confirmed"
            or relation_id not in direct_relation_ids
        ):
            continue
        features = event.get("features") if isinstance(event.get("features"), dict) else {}
        event["features"] = {
            **features,
            "relation_review_event_id": review_event["review_event_id"],
            "relation_review_effective_at": review_event["effective_at"],
        }
        item = project_catalyst_event(event, as_of=effective_as_of)
        if is_formal_event_visible(item):
            projected.append(item)
    return projected


def get_catalyst_event_quality(*, domain_id: str | None = None) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        clauses: list[str] = ["json_valid(features_json)=1", "json_extract(features_json, '$.formal_origin')=?"]
        if _table_exists(conn, "evidence_relation_v2") and _table_exists(conn, "raw_evidence_v2"):
            clauses.append(
                "NOT EXISTS (SELECT 1 FROM evidence_relation_v2 r "
                "JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
                "WHERE r.relation_id=json_extract(catalyst_event_v2.features_json, '$.evidence_relation_id') "
                "AND e.evidence_type='news_policy_article')"
            )
        params: list[Any] = [FORMAL_CATALYST_ORIGIN]
        if domain_id:
            clauses.append("domain_id=?")
            params.append(domain_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT news_id) AS news_count,
                   COUNT(DISTINCT event_date) AS date_count,
                   COUNT(DISTINCT domain_id) AS domain_count,
                   COUNT(DISTINCT theme_id) AS theme_count,
                   MIN(event_date) AS min_event_date,
                   MAX(event_date) AS max_event_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN quality_status='passed' THEN 0 ELSE 1 END) AS warning_count,
                   SUM(CASE WHEN impact_scope='unmapped' THEN 1 ELSE 0 END) AS unmapped_count
            FROM catalyst_event_v2{where}
            """,
            params,
        ).fetchone()
    finally:
        conn.close()
    result = dict(row)
    row_count = int(result.get("row_count") or 0)
    result["warning_rate"] = round(int(result.get("warning_count") or 0) / row_count * 100, 2) if row_count else 0
    result["unmapped_rate"] = round(int(result.get("unmapped_count") or 0) / row_count * 100, 2) if row_count else 0
    result["domain_id"] = domain_id
    return result
