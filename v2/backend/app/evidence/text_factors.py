from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.eligibility import NEWS_MATCH_JOIN, impact_eligibility_sql, evidence_cutoffs, register_evidence_time_functions


TEXT_FACTOR_PREVIEW_VERSION = "text_factor_preview_v1"
TEXT_INTERPRETATION_SCHEMA_VERSION = "impact_mechanism_schema_v2"
_QUALITY_VALUES = {"high": 1.0, "medium": 0.75, "low": 0.5, "unknown": 0.0}
_NUMERIC_FACTORS = ("relevance", "novelty", "credibility", "persistence")
_AVAILABLE_AT_CUTOFF = """(
    (e.evidence_type='news_policy_article' AND s.news_id IS NOT NULL
     AND COALESCE(substr(COALESCE(n.published_at, e.published_at), 1, 10),
                  substr(s.first_seen_at, 1, 10)) <= ?
     AND substr(s.first_seen_at, 1, 10) <= ?
     AND (s.lifecycle_status='active' OR substr(s.expired_at, 1, 10) > ?))
    OR (COALESCE(e.evidence_type, '') <> 'news_policy_article'
        AND COALESCE(substr(e.published_at, 1, 10), substr(e.fetched_at, 1, 10),
                     substr(i.as_of, 1, 10)) <= ?)
)"""


def _visible_date(value: str | None, field_name: str) -> str | None:
    if value is None or not str(value).strip():
        return None
    text = str(value).strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"{field_name} must be YYYY-MM-DD")
    latest_allowed = date.today()
    if parsed > latest_allowed:
        raise ValueError(
            f"{field_name} cannot be in the future; latest_allowed_date={latest_allowed.isoformat()}"
        )
    return text


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, number))


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return default
    return parsed


def _feature_vector(row: Any) -> dict[str, Any]:
    payload = _load_json(row["feature_json"], {})
    features = payload.get("features") if isinstance(payload, dict) else {}
    features = features if isinstance(features, dict) else {}
    vector = {key: _number(features.get(key)) for key in _NUMERIC_FACTORS}
    vector.update(
        {
            "impact_scope": str(features.get("impact_scope") or "unknown"),
            "direction": str(features.get("direction") or row["direction"] or "uncertain"),
            "transmission_stage": str(
                features.get("transmission_stage") or row["transmission_stage"] or "unknown"
            ),
            "evidence_quality": str(
                features.get("evidence_quality") or row["evidence_quality"] or "unknown"
            ),
            "time_horizon": str(features.get("time_horizon") or "uncertain"),
        }
    )
    vector["evidence_quality_value"] = _QUALITY_VALUES.get(vector["evidence_quality"], 0.0)
    vector["confidence"] = _number(payload.get("confidence")) if isinstance(payload, dict) else None
    vector["uncertainty"] = _number(payload.get("uncertainty")) if isinstance(payload, dict) else None
    return vector


def _row_to_item(row: Any) -> dict[str, Any]:
    source_ids = _load_json(row["source_evidence_ids_json"], [])
    if not isinstance(source_ids, list):
        source_ids = []
    return {
        "snapshot_id": row["snapshot_id"],
        "relation_id": row["relation_id"],
        "evidence_id": row["evidence_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "event_date": row["event_date"],
        "as_of": row["as_of"],
        "review_status": row["review_status"],
        "relation_review_status": row["relation_review_status"],
        "status": row["status"],
        "factor_vector": _feature_vector(row),
        "source_evidence_ids": source_ids,
        "prompt_version": row["prompt_version"],
        "schema_version": row["schema_version"],
        "factor_version": TEXT_FACTOR_PREVIEW_VERSION,
        "score_input_status": "preview_only",
    }


def _aggregate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        groups[(str(item["target_type"]), str(item["target_id"]))].append(item)

    result = []
    for (target_type, target_id), rows in groups.items():
        numeric = {}
        for key in (*_NUMERIC_FACTORS, "evidence_quality_value", "confidence", "uncertainty"):
            values = [row["factor_vector"].get(key) for row in rows]
            values = [float(value) for value in values if value is not None]
            numeric[key] = round(sum(values) / len(values), 4) if values else None
        directions = Counter(str(row["factor_vector"].get("direction") or "uncertain") for row in rows)
        stages = Counter(str(row["factor_vector"].get("transmission_stage") or "unknown") for row in rows)
        evidence_ids = sorted(
            {
                str(evidence_id)
                for row in rows
                for evidence_id in row.get("source_evidence_ids") or [row["evidence_id"]]
                if str(evidence_id).strip()
            }
        )
        result.append(
            {
                "target_type": target_type,
                "target_id": target_id,
                "snapshot_count": len(rows),
                "numeric_factors": numeric,
                "direction_distribution": dict(directions),
                "stage_distribution": dict(stages),
                "evidence_ids": evidence_ids,
                "factor_version": TEXT_FACTOR_PREVIEW_VERSION,
                "score_input_status": "preview_only",
            }
        )
    return sorted(result, key=lambda item: (item["target_type"], item["target_id"]))


def list_text_factor_preview(
    *,
    relation_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
    cutoff_at: str | None = None,
    source_cutoff_at: str | None = None,
) -> dict[str, Any]:
    if limit < 1 or limit > 5000 or offset < 0:
        raise ValueError("limit or offset is out of range")
    as_of = _visible_date(as_of, "as_of")
    review_cutoff = as_of or date.today().isoformat()
    processing, source = evidence_cutoffs(date.fromisoformat(review_cutoff), cutoff_at, source_cutoff_at)
    init_db()
    clauses = [
        "i.status='generated'",
        "i.schema_version=?",
        "i.as_of IS NOT NULL",
        "substr(i.as_of, 1, 10) <= ?",
        "evidence_visible(i.created_at, ?, 0)=1",
        "evidence_visible(r.created_at, ?, 0)=1",
        "((e.evidence_type='news_policy_article' AND s.news_id IS NOT NULL "
        "AND evidence_visible(COALESCE(n.published_at,e.published_at,s.first_seen_at), ?, 1)=1 "
        "AND evidence_visible(s.first_seen_at, ?, 0)=1 "
        "AND (s.lifecycle_status='active' OR (s.expired_at IS NOT NULL AND evidence_visible(s.expired_at, ?, 0)=0)) "
        "AND evidence_visible(m.decided_at, ?, 0)=1) "
        "OR (COALESCE(e.evidence_type,'')<>'news_policy_article' "
        "AND evidence_visible(COALESCE(e.published_at,e.fetched_at), ?, 1)=1))",
        "evidence_visible(e.fetched_at, ?, 0)=1",
        "review_state.review_status='confirmed'",
        impact_eligibility_sql('i.as_of'),
    ]
    params: list[Any] = [
        processing.isoformat(), processing.isoformat(),
        TEXT_INTERPRETATION_SCHEMA_VERSION,
        date.today().isoformat(),
        processing.isoformat(), processing.isoformat(), source.isoformat(),
        processing.isoformat(), processing.isoformat(), processing.isoformat(),
        source.isoformat(), processing.isoformat(),
    ]
    for field, value in (("i.relation_id", relation_id), ("i.target_type", target_type), ("i.target_id", target_id)):
        if value:
            clauses.append(f"{field}=?")
            params.append(str(value))
    if as_of:
        clauses.append("i.as_of <= ?")
        params.append(str(as_of))
    where = " WHERE " + " AND ".join(clauses)
    conn = get_conn()
    try:
        register_evidence_time_functions(conn)
        total = int(
            conn.execute(
                f"""
                WITH review_ranked AS (
                    SELECT relation_id, review_status,
                           ROW_NUMBER() OVER (
                               PARTITION BY relation_id
                               ORDER BY effective_at DESC, created_at DESC, review_event_id DESC
                           ) AS review_row_number
                    FROM evidence_relation_review_event_v2
                    WHERE evidence_visible(effective_at, ?, 0)=1 AND evidence_visible(created_at, ?, 0)=1
                ), review_as_of AS (
                    SELECT relation_id, review_status
                    FROM review_ranked
                    WHERE review_row_number=1
                ), ranked AS (
                    SELECT i.relation_id,
                           ROW_NUMBER() OVER (
                               PARTITION BY i.relation_id
                               ORDER BY substr(i.as_of, 1, 10) ASC, i.created_at ASC, i.snapshot_id ASC
                           ) AS anchor_rank
                    FROM text_interpretation_snapshot_v2 i
                    JOIN evidence_relation_v2 r ON r.relation_id=i.relation_id
                    LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=i.relation_id
                    {NEWS_MATCH_JOIN}
                    JOIN review_as_of review_state ON review_state.relation_id=r.relation_id
                    LEFT JOIN raw_evidence_v2 e ON e.evidence_id=i.evidence_id
                    LEFT JOIN news_policy_raw_v2 n
                      ON n.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
                    LEFT JOIN news_intake_state_v2 s
                      ON s.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
                    {where}
                )
                SELECT COUNT(*) FROM ranked WHERE anchor_rank=1
                """,
                params,
            ).fetchone()[0]
        )
        rows = conn.execute(
            f"""
                WITH review_ranked AS (
                    SELECT relation_id, review_status,
                           ROW_NUMBER() OVER (
                               PARTITION BY relation_id
                               ORDER BY effective_at DESC, created_at DESC, review_event_id DESC
                           ) AS review_row_number
                    FROM evidence_relation_review_event_v2
                    WHERE evidence_visible(effective_at, ?, 0)=1 AND evidence_visible(created_at, ?, 0)=1
                ), review_as_of AS (
                    SELECT relation_id, review_status
                    FROM review_ranked
                    WHERE review_row_number=1
                ), ranked AS (
                    SELECT i.*, review_state.review_status AS relation_review_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY i.relation_id
                           ORDER BY substr(i.as_of, 1, 10) ASC, i.created_at ASC, i.snapshot_id ASC
                       ) AS anchor_rank
                    FROM text_interpretation_snapshot_v2 i
                    JOIN evidence_relation_v2 r ON r.relation_id=i.relation_id
                    LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=i.relation_id
                    {NEWS_MATCH_JOIN}
                    JOIN review_as_of review_state ON review_state.relation_id=r.relation_id
                    LEFT JOIN raw_evidence_v2 e ON e.evidence_id=i.evidence_id
                    LEFT JOIN news_policy_raw_v2 n
              ON n.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
            LEFT JOIN news_intake_state_v2 s
              ON s.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
                    {where}
            )
            SELECT * FROM ranked
            WHERE anchor_rank=1
            ORDER BY as_of ASC, snapshot_id ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
        items = [_row_to_item(row) for row in rows]
        return {
            "factor_version": TEXT_FACTOR_PREVIEW_VERSION,
            "score_input_status": "preview_only",
            "formal_score_impact": False,
            "items": items,
            "aggregates": _aggregate(items),
            "total": total,
            "limit": limit,
            "offset": offset,
            "filters": {
                "relation_id": relation_id,
                "target_type": target_type,
                "target_id": target_id,
                "as_of": as_of,
            },
            "rule": {
                "numeric_factors": list(_NUMERIC_FACTORS),
                "evidence_quality_values": dict(_QUALITY_VALUES),
                "note": "仅提供标准化文本因子旁路预览，不进入正式评分、动作信号或每日简报。",
            },
        }
    finally:
        conn.close()


def compare_text_factor_coverage(
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    as_of: str | None = None,
    limit: int = 5000,
    offset: int = 0,
) -> dict[str, Any]:
    """Compare deterministic, semantic and human-confirmed evidence edges.

    This is an audit report only. It deliberately does not convert the counts
    into a score and does not write a materialized result.
    """
    if limit < 1 or limit > 5000 or offset < 0:
        raise ValueError("limit or offset is out of range")
    as_of = _visible_date(as_of, "as_of")
    init_db()
    clauses = ["r.review_status='confirmed'", impact_eligibility_sql('?')]
    cutoff = as_of or date.today().isoformat()
    join_params: list[Any] = [
        cutoff,
        cutoff,
        cutoff,
        cutoff,
        TEXT_INTERPRETATION_SCHEMA_VERSION,
        date.today().isoformat(),
    ]
    params: list[Any] = [cutoff]
    for field, value in (("r.target_type", target_type), ("r.target_id", target_id)):
        if value:
            clauses.append(f"{field}=?")
            params.append(str(value))
    if as_of:
        clauses.append("COALESCE(r.valid_from, substr(r.created_at, 1, 10)) <= ?")
        params.append(str(as_of))
    where = " WHERE " + " AND ".join(clauses)
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT
                r.target_type,
                r.target_id,
                COUNT(DISTINCT r.relation_id) AS confirmed_relation_count,
                COUNT(DISTINCT r.evidence_id) AS evidence_count,
                COUNT(DISTINCT CASE WHEN r.match_method='rule' THEN r.relation_id END) AS rule_relation_count,
                COUNT(DISTINCT CASE WHEN r.match_method='llm_proposal' THEN r.relation_id END) AS llm_relation_count,
                COUNT(DISTINCT CASE WHEN r.match_method='human' THEN r.relation_id END) AS human_relation_count,
                COUNT(DISTINCT CASE WHEN i.relation_id IS NOT NULL AND {_AVAILABLE_AT_CUTOFF}
                                    THEN i.relation_id END) AS interpretation_count
            FROM evidence_relation_v2 r
            LEFT JOIN evidence_relation_relevance_v2 rr ON rr.relation_id=r.relation_id
            {NEWS_MATCH_JOIN}
            LEFT JOIN text_interpretation_snapshot_v2 i
              ON i.relation_id=r.relation_id
             AND i.status='generated'
              AND i.schema_version=?
              AND i.as_of IS NOT NULL
              AND substr(i.as_of, 1, 10) <= ?
            LEFT JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id
            LEFT JOIN news_policy_raw_v2 n
              ON n.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
            LEFT JOIN news_intake_state_v2 s
              ON s.news_id=json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{{}}' END, '$.source_news_id')
            {where}
            GROUP BY r.target_type, r.target_id
            ORDER BY r.target_type, r.target_id
            LIMIT ? OFFSET ?
            """,
            [*join_params, *params, limit, offset],
        ).fetchall()
        factor_data = list_text_factor_preview(
            target_type=target_type,
            target_id=target_id,
            as_of=as_of,
            limit=5000,
            offset=0,
        )
        aggregate_map = {
            (str(item["target_type"]), str(item["target_id"])): item
            for item in factor_data["aggregates"]
        }
        items = []
        for row in rows:
            key = (str(row["target_type"]), str(row["target_id"]))
            rule_count = int(row["rule_relation_count"] or 0)
            llm_count = int(row["llm_relation_count"] or 0)
            human_count = int(row["human_relation_count"] or 0)
            if rule_count and llm_count:
                assessment = "overlap"
            elif llm_count:
                assessment = "semantic_increment"
            elif rule_count:
                assessment = "keyword_only"
            elif human_count:
                assessment = "manual_only"
            else:
                assessment = "unclassified"
            items.append(
                {
                    "target_type": row["target_type"],
                    "target_id": row["target_id"],
                    "confirmed_relation_count": int(row["confirmed_relation_count"] or 0),
                    "evidence_count": int(row["evidence_count"] or 0),
                    "rule_relation_count": rule_count,
                    "llm_relation_count": llm_count,
                    "human_relation_count": human_count,
                    "interpretation_count": int(row["interpretation_count"] or 0),
                    "assessment": assessment,
                    "factor_aggregate": aggregate_map.get(key),
                }
            )
        return {
            "comparison_version": "text_factor_comparison_v1",
            "read_only": True,
            "formal_score_impact": False,
            "items": items,
            "total": len(items),
            "limit": limit,
            "offset": offset,
            "filters": {"target_type": target_type, "target_id": target_id, "as_of": as_of},
            "definitions": {
                "rule_relation_count": "确定性关键词或规则命中的已确认关系",
                "llm_relation_count": "LLM 提议并经确认的关系",
                "human_relation_count": "人工直接建立并确认的关系",
                "semantic_increment": "存在 LLM 提议关系且没有规则关系的目标对象",
            },
        }
    finally:
        conn.close()


__all__ = [
    "TEXT_FACTOR_PREVIEW_VERSION",
    "TEXT_INTERPRETATION_SCHEMA_VERSION",
    "compare_text_factor_coverage",
    "list_text_factor_preview",
]
