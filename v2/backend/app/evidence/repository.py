from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.evidence.semantic_relevance import (
    RELEVANCE_CLASSES,
    classify_relation_relevance,
    evaluate_rule_auto_confirmation,
)
from app.evidence.text_quality import assess_text_quality, summarize_text_quality
from app.market_universe.scope import resolve_universe_scope
from app.scoring.context import StockEvaluationContext


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass
    try:
        import math

        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
    except Exception:
        pass
    if hasattr(value, "item"):
        try:
            return _json_safe(value.item())
        except Exception:
            return str(value)
    return value


def _stable_json(value: Any) -> str:
    return json.dumps(_json_safe(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(value: Any) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8")).hexdigest()


def _source_provider(source_id: str | None) -> str:
    value = str(source_id or "unknown").strip() or "unknown"
    return value.split("/", 1)[0]


def upsert_raw_evidence(
    *,
    evidence_type: str,
    source_id: str | None,
    source_name: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    published_at: str | None = None,
    url: str | None = None,
    related_domain_ids: list[str] | None = None,
    related_themes: list[str] | None = None,
    related_chain_nodes: list[str] | None = None,
    related_stocks: list[str] | None = None,
    llm_extract: dict[str, Any] | None = None,
    reliability_score: float | None = None,
    raw_payload: dict[str, Any] | None = None,
) -> str:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    payload_for_hash = {
        "evidence_type": evidence_type,
        "source_id": source_id,
        "source_name": source_name,
        "title": title,
        "summary": summary,
        "published_at": published_at,
        "related_domain_ids": related_domain_ids or [],
        "related_themes": related_themes or [],
        "related_chain_nodes": related_chain_nodes or [],
        "related_stocks": related_stocks or [],
        "llm_extract": llm_extract or {},
        "raw_payload": raw_payload or {},
    }
    digest = content_hash(payload_for_hash)
    evidence_id = f"ev_{digest[:24]}"
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO raw_evidence_v2
            (evidence_id, evidence_type, source_provider, source_name, url, title, summary,
             published_at, fetched_at, content_hash, related_domain_ids_json, related_themes_json,
             related_chain_nodes_json, related_stocks_json, llm_extract_json, reliability_score, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT created_at FROM raw_evidence_v2 WHERE evidence_id=?), ?))
            """,
            (
                evidence_id,
                evidence_type,
                _source_provider(source_id),
                source_name or source_id,
                url,
                title,
                summary,
                published_at,
                now,
                digest,
                json.dumps(related_domain_ids or [], ensure_ascii=False),
                json.dumps(related_themes or [], ensure_ascii=False),
                json.dumps(related_chain_nodes or [], ensure_ascii=False),
                json.dumps(related_stocks or [], ensure_ascii=False),
                json.dumps(_json_safe(llm_extract or raw_payload or {}), ensure_ascii=False),
                reliability_score,
                evidence_id,
                now,
            ),
        )
        conn.commit()
        return evidence_id
    finally:
        conn.close()


EVIDENCE_RELATION_TARGET_TYPES = {
    "market",
    "fact",
    "domain",
    "theme",
    "chain_node",
    "stock",
    "catalyst_event",
    "score_factor",
    "research_event",
}
EVIDENCE_RELATION_TYPES = {
    "mentions",
    "supports",
    "contradicts",
    "affected",
    "catalyst",
    "supply",
    "demand",
    "risk",
    "company_exposure",
    "derived_from",
}
EVIDENCE_RELATION_MATCH_METHODS = {"rule", "llm_proposal", "human"}
EVIDENCE_RELATION_REVIEW_STATUSES = {"candidate", "confirmed", "rejected", "superseded"}
EVIDENCE_RELATION_LOW_CONFIDENCE_THRESHOLD = 0.70
_SAFE_TARGET_ID = re.compile(r"^[^\x00-\x1f\x7f]+$")


def _source_article_for_evidence(conn: Any, evidence: dict[str, Any]) -> dict[str, Any] | None:
    extract = evidence.get("llm_extract") if isinstance(evidence.get("llm_extract"), dict) else {}
    news_id = str(extract.get("source_news_id") or "").strip()
    if not news_id or not _table_exists(conn, "news_policy_raw_v2"):
        return None
    row = conn.execute(
        "SELECT n.news_id, n.published_at, n.event_date, n.title, n.summary, n.content, "
        "n.url, n.source, n.source_id, n.fetched_at, s.first_seen_at "
        "FROM news_policy_raw_v2 n "
        "LEFT JOIN news_intake_state_v2 s ON s.news_id=n.news_id "
        "WHERE n.news_id=?",
        (news_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def _relation_for_relevance(conn: Any, relation: dict[str, Any]) -> dict[str, Any]:
    if str(relation.get("target_type") or "") != "stock" or not _table_exists(conn, "stock_basic_v2"):
        return relation
    code_match = re.search(r"\d{6}", str(relation.get("target_id") or ""))
    if code_match is None:
        return relation
    row = conn.execute(
        """
        SELECT stock_name
        FROM stock_basic_v2
        WHERE substr(stock_code, 1, 6)=?
          AND stock_name IS NOT NULL
          AND trim(stock_name) != ''
        ORDER BY fetched_at DESC, source_id ASC
        LIMIT 1
        """,
        (code_match.group(0),),
    ).fetchone()
    if row is None:
        return relation
    return {**relation, "stock_name": str(row["stock_name"])}


def _store_relation_relevance(
    conn: Any,
    *,
    relation_id: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    if result["relevance_class"] not in RELEVANCE_CLASSES:
        raise RuntimeError("relation relevance classifier returned an invalid class")
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT INTO evidence_relation_relevance_v2
        (relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(relation_id) DO NOTHING
        """,
        (
            relation_id,
            result["relevance_class"],
            result["rule_version"],
            result["reason_code"],
            json.dumps(result["evidence_terms"], ensure_ascii=False),
            now,
        ),
    )
    stored = _relation_relevance(conn, relation_id)
    if stored is None:
        raise RuntimeError(f"failed to persist first relation relevance: {relation_id}")
    return stored


def _persist_relation_relevance(conn: Any, relation: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any]:
    return _store_relation_relevance(
        conn,
        relation_id=str(relation["relation_id"]),
        result=classify_relation_relevance(
            relation=_relation_for_relevance(conn, relation),
            evidence=evidence,
            source_article=_source_article_for_evidence(conn, evidence),
        ),
    )


def _relation_relevance(conn: Any, relation_id: str) -> dict[str, Any] | None:
    news = conn.execute(
        "SELECT e.evidence_type "
        "FROM evidence_relation_v2 r JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
        "WHERE r.relation_id=?", (relation_id,),
    ).fetchone()
    if news and news["evidence_type"] == "news_policy_article":
        match = conn.execute("SELECT * FROM news_object_match_v2 WHERE relation_id=?",
                             (relation_id,)).fetchone()
        result = match["match_result"] if match and match["processing_status"] == "succeeded" else "unmatched"
        return {"relation_id": relation_id, "relevance_class": result,
                "formal_eligible": result in {"direct", "indirect"},
                "rule_version": match["schema_version"] if match else None,
                "evaluated_at": match["decided_at"] if match else None,
                "reason_code": "frozen_object_match", "evidence_terms": []}
    row = conn.execute(
        "SELECT relation_id, relevance_class, rule_version, reason_code, evidence_terms_json, evaluated_at "
        "FROM evidence_relation_relevance_v2 WHERE relation_id=?",
        (relation_id,),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    try:
        item["evidence_terms"] = json.loads(item.pop("evidence_terms_json") or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        item["evidence_terms"] = []
        item.pop("evidence_terms_json", None)
    item["formal_eligible"] = item.get("relevance_class") == "direct"
    return item


def _relation_date(value: str | date | datetime | None, field_name: str) -> str | None:
    if value in (None, ""):
        return None
    raw = str(value)[:10]
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _review_cutoff(value: str | date | datetime | None, field_name: str) -> str:
    """Normalize a historical review cutoff to UTC.

    A date-only market observation closes at the end of the China trading day,
    not at UTC midnight. Audit events themselves are always written in UTC.
    """

    if value in (None, ""):
        return datetime.now(timezone.utc).isoformat()
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.fromisoformat(f"{value.isoformat()}T23:59:59.999999+08:00")
    else:
        raw = str(value).strip()
        if len(raw) == 10:
            try:
                parsed = datetime.fromisoformat(f"{date.fromisoformat(raw).isoformat()}T23:59:59.999999+08:00")
            except ValueError as exc:
                raise ValueError(f"{field_name} must be an ISO date or datetime") from exc
        else:
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError(f"{field_name} must be an ISO date or datetime") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _latest_review_events(
    conn: Any,
    relation_ids: list[str],
    *,
    as_of: str | date | datetime,
) -> dict[str, dict[str, Any]]:
    """Return the latest immutable audit event for each relation at `as_of`."""

    normalized_ids = sorted({str(value).strip() for value in relation_ids if str(value).strip()})
    if not normalized_ids:
        return {}
    cutoff = _review_cutoff(as_of, "as_of")
    placeholders = ",".join("?" for _ in normalized_ids)
    rows = conn.execute(
        f"""
        SELECT *
        FROM evidence_relation_review_event_v2
        WHERE relation_id IN ({placeholders}) AND effective_at <= ?
        ORDER BY relation_id, effective_at DESC, created_at DESC, rowid DESC
        """,
        [*normalized_ids, cutoff],
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        if _review_cutoff(item["created_at"], "created_at") > cutoff:
            continue
        latest.setdefault(str(item["relation_id"]), item)
    return latest


def _append_review_event(
    conn: Any,
    *,
    relation_id: str,
    review_status: str,
    reviewer_kind: str,
    review_reason: str | None = None,
    replacement_relation_id: str | None = None,
    effective_at: str | None = None,
) -> dict[str, Any]:
    if review_status not in EVIDENCE_RELATION_REVIEW_STATUSES:
        raise ValueError(f"review_status must be one of {sorted(EVIDENCE_RELATION_REVIEW_STATUSES)}")
    if reviewer_kind not in {"human", "system"}:
        raise ValueError("reviewer_kind must be human or system")
    now = datetime.now(timezone.utc).isoformat()
    event = {
        "review_event_id": f"rrev_{uuid.uuid4().hex}",
        "relation_id": relation_id,
        "review_status": review_status,
        "effective_at": effective_at or now,
        "reviewer_kind": reviewer_kind,
        "review_reason": str(review_reason or "").strip()[:1000],
        "replacement_relation_id": replacement_relation_id,
        "created_at": now,
    }
    conn.execute(
        """
        INSERT INTO evidence_relation_review_event_v2
        (review_event_id, relation_id, review_status, effective_at, reviewer_kind,
         review_reason, replacement_relation_id, created_at)
        VALUES
        (:review_event_id, :relation_id, :review_status, :effective_at, :reviewer_kind,
         :review_reason, :replacement_relation_id, :created_at)
        """,
        event,
    )
    return event


def _relation_target_exists(conn: Any, *, evidence_id: str, target_type: str, target_id: str) -> bool:
    """Resolve a relation target without creating a second object registry.

    Domain and chain targets are resolved from the existing configuration files;
    market/event targets are resolved from their existing V2 fact tables.
    ``score_factor`` is a structured reference, so its syntactic ID is the
    registry for now and its owning score record remains the source of truth.
    """
    if target_type == "fact":
        return target_id == evidence_id
    if target_type == "score_factor":
        return ":" in target_id or "." in target_id
    if target_type == "domain":
        try:
            from app.domains.catalog import load_domain_config

            load_domain_config(target_id)
            return True
        except (FileNotFoundError, ValueError, TypeError):
            return False
    if target_type == "market":
        return target_id == "CN_A_SHARE"
    if target_type in {"theme", "chain_node"} and "/" in target_id:
        from app.domains.catalog import flatten_chain_nodes, load_domain_chain

        domain_id, node_id = target_id.split("/", 1)
        try:
            return any(
                str(node.get("node_id")) == node_id
                and (target_type == "chain_node" or int(node.get("layer") or 0) >= 2)
                for node in flatten_chain_nodes(load_domain_chain(domain_id))
            )
        except (FileNotFoundError, ValueError, TypeError, KeyError):
            return False
    if target_type == "chain_node":
        try:
            from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain

            for item in list_domains():
                domain_id = str(item.get("domain_id") or "").strip()
                if not domain_id:
                    continue
                try:
                    if any(str(row.get("node_id")) == target_id for row in flatten_chain_nodes(load_domain_chain(domain_id))):
                        return True
                except (FileNotFoundError, ValueError, TypeError, KeyError):
                    continue
        except (ImportError, OSError, ValueError, TypeError):
            pass
        return False
    if target_type == "theme":
        evidence = conn.execute(
            "SELECT related_themes_json FROM raw_evidence_v2 WHERE evidence_id=?",
            (evidence_id,),
        ).fetchone()
        if evidence:
            try:
                if target_id in {str(item).strip() for item in json.loads(evidence[0] or "[]") if str(item).strip()}:
                    return True
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        for table in ("theme_score_snapshot_v2", "theme_stage_snapshot_v2"):
            if _table_exists(conn, table) and conn.execute(
                f"SELECT 1 FROM {table} WHERE theme_id=? LIMIT 1", (target_id,)
            ).fetchone():
                return True
        return False
    if target_type == "stock":
        normalized = target_id.upper().split(".", 1)[0]
        for table in ("stock_master_v2", "stock_basic_v2"):
            if _table_exists(conn, table) and conn.execute(
                f"SELECT 1 FROM {table} WHERE REPLACE(UPPER(stock_code), '.', '') LIKE ? LIMIT 1",
                (f"{normalized}%",),
            ).fetchone():
                return True
        return False
    table_by_type = {
        "catalyst_event": ("catalyst_event_v2", "event_id"),
        "research_event": ("research_event_v2", "research_event_id"),
    }
    table_info = table_by_type.get(target_type)
    if table_info:
        table, field = table_info
        return bool(
            _table_exists(conn, table)
            and conn.execute(f"SELECT 1 FROM {table} WHERE {field}=? LIMIT 1", (target_id,)).fetchone()
        )
    return False


def _table_exists(conn: Any, table: str) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table,),
        ).fetchone()
    )


def _relation_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    try:
        item["matched_terms"] = json.loads(item.pop("matched_terms_json") or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        item["matched_terms"] = []
        item.pop("matched_terms_json", None)
    return item


def _raw_evidence_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    for key, default in (
        ("related_domain_ids_json", []),
        ("related_themes_json", []),
        ("related_chain_nodes_json", []),
        ("related_stocks_json", []),
        ("llm_extract_json", {}),
    ):
        json_key = key
        output_key = key.removesuffix("_json")
        try:
            item[output_key] = json.loads(item.pop(json_key) or json.dumps(default, ensure_ascii=False))
        except (TypeError, ValueError, json.JSONDecodeError):
            item[output_key] = default
            item.pop(json_key, None)
    return item


def _relation_id(
    *,
    evidence_id: str,
    target_type: str,
    target_id: str,
    relation_type: str,
    valid_from: str | None,
    valid_to: str | None,
) -> str:
    key = "|".join(
        [evidence_id, target_type, target_id, relation_type, valid_from or "", valid_to or ""]
    )
    return f"rel_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:24]}"


def create_evidence_relation(
    *,
    evidence_id: str,
    target_type: str,
    target_id: str,
    relation_type: str,
    match_method: str = "rule",
    matched_terms: list[str] | None = None,
    confidence: float = 0.0,
    valid_from: str | date | datetime | None = None,
    valid_to: str | date | datetime | None = None,
    task_run_id: int | None = None,
    conn: Any | None = None,
) -> dict[str, Any]:
    owns_connection = conn is None
    if owns_connection:
        init_db()
    evidence_id = str(evidence_id or "").strip()
    target_type = str(target_type or "").strip()
    target_id = str(target_id or "").strip()
    relation_type = str(relation_type or "").strip()
    match_method = str(match_method or "").strip()
    if not evidence_id:
        raise ValueError("evidence_id is required")
    if target_type not in EVIDENCE_RELATION_TARGET_TYPES:
        raise ValueError(f"target_type must be one of {sorted(EVIDENCE_RELATION_TARGET_TYPES)}")
    if not target_id or len(target_id) > 200 or not _SAFE_TARGET_ID.match(target_id):
        raise ValueError("target_id is invalid")
    if ".." in target_id:
        raise ValueError("target_id is invalid")
    if relation_type not in EVIDENCE_RELATION_TYPES:
        raise ValueError(f"relation_type must be one of {sorted(EVIDENCE_RELATION_TYPES)}")
    if match_method not in EVIDENCE_RELATION_MATCH_METHODS:
        raise ValueError(f"match_method must be one of {sorted(EVIDENCE_RELATION_MATCH_METHODS)}")
    try:
        confidence = float(confidence)
    except (TypeError, ValueError) as exc:
        raise ValueError("confidence must be between 0 and 1") from exc
    if not 0 <= confidence <= 1:
        raise ValueError("confidence must be between 0 and 1")
    valid_from = _relation_date(valid_from, "valid_from")
    valid_to = _relation_date(valid_to, "valid_to")
    if valid_from and valid_to and valid_from > valid_to:
        raise ValueError("valid_from must be earlier than or equal to valid_to")
    terms = sorted({str(item).strip() for item in (matched_terms or []) if str(item).strip()})
    relation_id = _relation_id(
        evidence_id=evidence_id,
        target_type=target_type,
        target_id=target_id,
        relation_type=relation_type,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    now = datetime.now(timezone.utc).isoformat()
    conn = conn or get_conn()
    try:
        if not conn.execute("SELECT 1 FROM raw_evidence_v2 WHERE evidence_id=?", (evidence_id,)).fetchone():
            raise ValueError(f"evidence_id does not exist: {evidence_id}")
        if not _relation_target_exists(conn, evidence_id=evidence_id, target_type=target_type, target_id=target_id):
            raise ValueError(f"target_id cannot be resolved: {target_type}:{target_id}")
        if match_method == "llm_proposal":
            if task_run_id is None:
                raise ValueError("llm_proposal relations require task_run_id")
            if not _table_exists(conn, "llm_task_run_v2") or not conn.execute(
                "SELECT 1 FROM llm_task_run_v2 WHERE task_run_id=?", (task_run_id,)
            ).fetchone():
                raise ValueError(f"task_run_id does not exist: {task_run_id}")
        inserted = conn.execute(
            """
            INSERT INTO evidence_relation_v2
            (relation_id, evidence_id, target_type, target_id, relation_type,
             match_method, matched_terms_json, confidence, review_status,
             valid_from, valid_to, task_run_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'candidate', ?, ?, ?, ?)
            ON CONFLICT(relation_id) DO NOTHING
            """,
            (
                relation_id,
                evidence_id,
                target_type,
                target_id,
                relation_type,
                match_method,
                json.dumps(terms, ensure_ascii=False),
                confidence,
                valid_from,
                valid_to,
                task_run_id,
                now,
            ),
        )
        if inserted.rowcount:
            _append_review_event(
                conn,
                relation_id=relation_id,
                review_status="candidate",
                reviewer_kind="system",
                review_reason="relation_created",
                effective_at=now,
            )
        row = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (relation_id,)).fetchone()
        if row is None:
            raise RuntimeError(f"failed to persist evidence relation: {relation_id}")
        evidence_row = conn.execute("SELECT * FROM raw_evidence_v2 WHERE evidence_id=?", (evidence_id,)).fetchone()
        if evidence_row is None:
            raise RuntimeError(f"source evidence disappeared: {evidence_id}")
        relevance = (
            _persist_relation_relevance(conn, _relation_row(row), _raw_evidence_row(evidence_row))
            if inserted.rowcount and evidence_row["evidence_type"] != "news_policy_article"
            else _relation_relevance(conn, relation_id)
        )
        if owns_connection:
            conn.commit()
        result = _relation_row(row)
        result["relevance"] = relevance
        result["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
        return result
    finally:
        if owns_connection:
            conn.close()


def get_evidence_relation(relation_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (str(relation_id),)).fetchone()
        if row is None:
            return None
        result = _relation_row(row)
        relevance = _relation_relevance(conn, str(relation_id))
        result["relevance"] = relevance
        result["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
        return result
    finally:
        conn.close()


def list_evidence_relation_review_history(relation_id: str) -> dict[str, Any]:
    """Return the immutable review timeline for a single evidence relation."""

    init_db()
    relation_id = str(relation_id or "").strip()
    if not relation_id:
        raise ValueError("relation_id is required")
    conn = get_conn()
    try:
        relation = conn.execute(
            "SELECT relation_id, review_status FROM evidence_relation_v2 WHERE relation_id=?",
            (relation_id,),
        ).fetchone()
        if relation is None:
            raise ValueError(f"relation_id does not exist: {relation_id}")
        rows = conn.execute(
            """
            SELECT review_event_id, relation_id, review_status, effective_at,
                   reviewer_kind, review_reason, replacement_relation_id, created_at
            FROM evidence_relation_review_event_v2
            WHERE relation_id=?
            ORDER BY effective_at ASC, created_at ASC, rowid ASC
            """,
            (relation_id,),
        ).fetchall()
        events = [dict(row) for row in rows]
        return {
            "relation_id": relation_id,
            "current_projection_status": str(relation["review_status"]),
            "history_available": bool(events),
            "events": events,
            "event_count": len(events),
        }
    finally:
        conn.close()


def get_evidence_relation_review_states(
    relation_ids: list[str],
    *,
    as_of: str | date | datetime,
) -> dict[str, dict[str, Any]]:
    """Resolve audit-backed relation states at a single historical cutoff."""

    init_db()
    conn = get_conn()
    try:
        return _latest_review_events(conn, relation_ids, as_of=as_of)
    finally:
        conn.close()


def get_evidence_relation_context(
    relation_id: str,
    *,
    as_of: str | date | datetime | None = None,
) -> dict[str, Any] | None:
    """Return one relation with its normalized evidence and source article."""

    init_db()
    conn = get_conn()
    try:
        relation_row = conn.execute(
            "SELECT * FROM evidence_relation_v2 WHERE relation_id=?",
            (str(relation_id),),
        ).fetchone()
        if relation_row is None:
            return None
        relation = _relation_row(relation_row)
        if as_of is not None:
            review_event = _latest_review_events(conn, [str(relation_id)], as_of=as_of).get(str(relation_id))
            if review_event is None:
                relation["review_status"] = "history_missing"
                relation["review_history_available"] = False
            else:
                relation["review_status"] = review_event["review_status"]
                relation["review_history_available"] = True
                relation["review_effective_at"] = review_event["effective_at"]
                relation["review_event_id"] = review_event["review_event_id"]
        evidence_row = conn.execute(
            "SELECT * FROM raw_evidence_v2 WHERE evidence_id=?",
            (str(relation_row["evidence_id"]),),
        ).fetchone()
        if evidence_row is None:
            return {
                "relation": relation,
                "evidence": None,
                "source_article": None,
            }
        evidence = _raw_evidence_row(evidence_row)
        extract = evidence.get("llm_extract") if isinstance(evidence.get("llm_extract"), dict) else {}
        news_id = str(extract.get("source_news_id") or "").strip()
        source_article = None
        if news_id:
            article_row = conn.execute(
                "SELECT n.news_id, n.published_at, n.event_date, n.title, n.summary, n.content, n.url, "
                "n.source, n.source_id, n.fetched_at, s.first_seen_at "
                "FROM news_policy_raw_v2 n JOIN news_intake_state_v2 s USING(news_id) WHERE n.news_id=?",
                (news_id,),
            ).fetchone()
            if article_row is not None:
                source_article = dict(article_row)
                if str(source_article.get("source_id") or "").startswith("qdc/"):
                    version = conn.execute(
                        "SELECT metadata_json,input_fingerprint FROM qdc_news_version "
                        "WHERE news_id=? ORDER BY julianday(observed_at) DESC,metadata_version DESC LIMIT 1",
                        (news_id,),
                    ).fetchone()
                    if version is None:
                        raise ValueError("QDC material metadata unavailable for this version")
                    source_article["source_metadata"] = json.loads(version["metadata_json"])
                    source_article["input_fingerprint"] = version["input_fingerprint"]
        text_quality = assess_text_quality(
            evidence.get("evidence_type"),
            evidence_summary=evidence.get("summary"),
            source_article=source_article,
        )
        source_metadata = (source_article or {}).get("source_metadata")
        if source_metadata and source_metadata.get("body_completeness") != "complete":
            available = bool((source_article or {}).get("content"))
            text_quality = {**text_quality, "level": "body_available" if available else "metadata_only",
                            "label": "已存正文，完整性未确认" if available else "仅有元数据",
                            "body_available": available, "citation_ready": available,
                            "reason": "来源未声明正文完整性，引用限于实际保存的文本。"}
        relevance = _relation_relevance(conn, str(relation_id))
        relation["relevance"] = relevance
        relation["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
        return {
            "relation": relation,
            "evidence": evidence,
            "source_article": source_article,
            "text_quality": text_quality,
        }
    finally:
        conn.close()


def get_evidence_text_quality_summary(*, as_of: str | date | datetime | None = None) -> dict[str, Any]:
    """Summarize text availability from the existing evidence and news facts."""

    init_db()
    cutoff = _relation_date(as_of, "as_of") if as_of else None
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if cutoff:
            clauses.append("(published_at IS NULL OR substr(published_at, 1, 10) <= ?)")
            params.append(cutoff)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        evidence_rows = conn.execute(
            f"SELECT evidence_id, evidence_type, source_provider, source_name, summary, llm_extract_json "
            f"FROM raw_evidence_v2{where}",
            params,
        ).fetchall()
        news_ids: set[str] = set()
        for row in evidence_rows:
            try:
                extract = json.loads(row["llm_extract_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                extract = {}
            if isinstance(extract, dict) and extract.get("source_news_id"):
                news_ids.add(str(extract["source_news_id"]))

        articles_by_id: dict[str, dict[str, Any]] = {}
        if news_ids and _table_exists(conn, "news_policy_raw_v2"):
            placeholders = ",".join("?" for _ in news_ids)
            rows = conn.execute(
                f"SELECT news_id, summary, content FROM news_policy_raw_v2 WHERE news_id IN ({placeholders})",
                sorted(news_ids),
            ).fetchall()
            articles_by_id = {str(row["news_id"]): dict(row) for row in rows}
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    by_source: dict[str, list[dict[str, Any]]] = {}
    by_type: dict[str, list[dict[str, Any]]] = {}
    for row in evidence_rows:
        try:
            extract = json.loads(row["llm_extract_json"] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            extract = {}
        source_article = articles_by_id.get(str(extract.get("source_news_id"))) if isinstance(extract, dict) else None
        quality = assess_text_quality(
            row["evidence_type"],
            evidence_summary=row["summary"],
            source_article=source_article,
        )
        item = {
            "evidence_id": row["evidence_id"],
            "source_provider": row["source_provider"],
            "source_name": row["source_name"],
            "evidence_type": row["evidence_type"],
            **quality,
        }
        items.append(item)
        by_source.setdefault(str(row["source_provider"] or "unknown"), []).append(item)
        by_type.setdefault(str(row["evidence_type"] or "unknown"), []).append(item)

    return {
        "as_of": cutoff,
        "summary": summarize_text_quality(items),
        "by_source": {
            key: summarize_text_quality(value)
            for key, value in sorted(by_source.items())
        },
        "by_evidence_type": {
            key: summarize_text_quality(value)
            for key, value in sorted(by_type.items())
        },
    }


def list_evidence_relations(
    *,
    evidence_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    review_status: str | None = None,
    match_method: str | None = None,
    confidence_lt: float | None = None,
    as_of: str | date | datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    init_db()
    if target_type and target_type not in EVIDENCE_RELATION_TARGET_TYPES:
        raise ValueError(f"target_type must be one of {sorted(EVIDENCE_RELATION_TARGET_TYPES)}")
    if review_status and review_status not in EVIDENCE_RELATION_REVIEW_STATUSES:
        raise ValueError(f"review_status must be one of {sorted(EVIDENCE_RELATION_REVIEW_STATUSES)}")
    if match_method and match_method not in EVIDENCE_RELATION_MATCH_METHODS:
        raise ValueError(f"match_method must be one of {sorted(EVIDENCE_RELATION_MATCH_METHODS)}")
    if confidence_lt is not None:
        try:
            confidence_lt = float(confidence_lt)
        except (TypeError, ValueError) as exc:
            raise ValueError("confidence_lt must be between 0 and 1") from exc
        if not 0 <= confidence_lt <= 1:
            raise ValueError("confidence_lt must be between 0 and 1")
    as_of_date = _relation_date(as_of, "as_of") if as_of else None
    clauses: list[str] = []
    params: list[Any] = []
    if evidence_id:
        clauses.append("evidence_id=?")
        params.append(str(evidence_id).strip())
    if target_type:
        clauses.append("target_type=?")
        params.append(target_type)
    if target_id:
        clauses.append("target_id=?")
        params.append(str(target_id).strip())
    if review_status and not as_of_date:
        clauses.append("review_status=?")
        params.append(review_status)
    if match_method:
        clauses.append("match_method=?")
        params.append(match_method)
    if confidence_lt is not None:
        clauses.append("confidence < ?")
        params.append(confidence_lt)
    if as_of_date:
        clauses.extend(
            [
                "date(created_at) <= date(?)",
                "(valid_from IS NULL OR valid_from <= ?)",
                "(valid_to IS NULL OR valid_to >= ?)",
            ]
        )
        params.extend([as_of_date, as_of_date, as_of_date])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    safe_limit = max(1, min(int(limit), 5000))
    safe_offset = max(0, min(int(offset), 100000))
    conn = get_conn()
    try:
        if not as_of_date:
            total = int(conn.execute(f"SELECT COUNT(*) FROM evidence_relation_v2{where}", params).fetchone()[0])
            rows = conn.execute(
                f"SELECT * FROM evidence_relation_v2{where} ORDER BY created_at DESC, relation_id LIMIT ? OFFSET ?",
                [*params, safe_limit, safe_offset],
            ).fetchall()
            records = [_relation_row(row) for row in rows]
            history_missing_count = 0
        else:
            # Strict historical reads never infer a past review state from the
            # mutable current projection. Old rows without an audit event stay
            # outside the historical result until they are reviewed again.
            rows = conn.execute(
                f"SELECT * FROM evidence_relation_v2{where} ORDER BY created_at DESC, relation_id",
                params,
            ).fetchall()
            states = _latest_review_events(
                conn,
                [str(row["relation_id"]) for row in rows],
                as_of=as_of,
            )
            history_missing_count = sum(1 for row in rows if str(row["relation_id"]) not in states)
            strict_records: list[dict[str, Any]] = []
            for row in rows:
                relation_id = str(row["relation_id"])
                state = states.get(relation_id)
                if state is None:
                    continue
                if review_status and str(state["review_status"]) != review_status:
                    continue
                item = _relation_row(row)
                item["review_status"] = state["review_status"]
                item["review_history_available"] = True
                item["review_effective_at"] = state["effective_at"]
                item["review_event_id"] = state["review_event_id"]
                strict_records.append(item)
            total = len(strict_records)
            records = strict_records[safe_offset : safe_offset + safe_limit]
    finally:
        conn.close()
    relevance_by_id: dict[str, dict[str, Any] | None] = {}
    conn = get_conn()
    try:
        for item in records:
            relation_id = str(item.get("relation_id") or "")
            relevance_by_id[relation_id] = _relation_relevance(conn, relation_id) if relation_id else None
    finally:
        conn.close()
    for item in records:
        relevance = relevance_by_id.get(str(item.get("relation_id") or ""))
        item["relevance"] = relevance
        item["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
    return {
        "relations": records,
        "record_count": len(records),
        "total_count": total,
        "limit": safe_limit,
        "offset": safe_offset,
        "filters": {
            "evidence_id": evidence_id,
            "target_type": target_type,
            "target_id": target_id,
            "review_status": review_status,
            "match_method": match_method,
            "confidence_lt": confidence_lt,
            "as_of": as_of_date,
        },
        "history_missing_count": history_missing_count,
        "temporal_policy": "audit_event_strict" if as_of_date else "current_projection",
    }


def list_formal_evidence_relations(**kwargs: Any) -> dict[str, Any]:
    """List only reviewed relations with direct, target-specific source support."""

    requested_status = kwargs.pop("review_status", None)
    if requested_status not in (None, "confirmed"):
        raise ValueError("formal relation reads require review_status=confirmed")
    requested_limit = int(kwargs.get("limit", 100))
    requested_offset = int(kwargs.get("offset", 0))
    direct: list[dict[str, Any]] = []
    scan_offset = 0
    result: dict[str, Any] | None = None
    while True:
        page = list_evidence_relations(
            review_status="confirmed",
            **{**kwargs, "limit": 5000, "offset": scan_offset},
        )
        result = result or page
        rows = page["relations"]
        direct.extend(item for item in rows if item.get("formal_eligible"))
        if len(rows) < 5000:
            break
        scan_offset += len(rows)
    result = result or {"filters": {}, "history_missing_count": 0, "temporal_policy": "current_projection"}
    result["relations"] = direct[requested_offset : requested_offset + requested_limit]
    result["record_count"] = len(result["relations"])
    result["total_count"] = len(direct)
    result["limit"] = requested_limit
    result["offset"] = requested_offset
    result["formal_relation_policy"] = "confirmed_and_direct_relation_relevance_v1"
    return result


def list_evidence_graph(
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    review_status: str | None = None,
    match_method: str | None = None,
    as_of: str | date | datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    """Return a lightweight, time-bounded view of the evidence relation graph.

    The graph is a read model over the existing relation and evidence tables. It
    deliberately omits raw payloads, LLM extracts, and article bodies; callers
    use ``get_evidence_relation_context`` when they need the full source text.
    """

    listed = list_evidence_relations(
        target_type=target_type,
        target_id=target_id,
        review_status=review_status,
        match_method=match_method,
        as_of=as_of,
        limit=limit,
        offset=offset,
    )
    relations = listed["relations"]
    if not relations:
        return {
            "nodes": [],
            "edges": [],
            "records": [],
            "edge_count": 0,
            "total_count": listed["total_count"],
            "truncated": False,
            "filters": listed["filters"],
            "temporal_policy": "as_of_strict" if as_of else "current_scope",
        }

    evidence_ids = sorted({str(row["evidence_id"]) for row in relations})
    placeholders = ",".join("?" for _ in evidence_ids)
    conn = get_conn()
    try:
        evidence_rows = conn.execute(
            f"SELECT * FROM raw_evidence_v2 WHERE evidence_id IN ({placeholders})",
            evidence_ids,
        ).fetchall()
        evidence_by_id = {str(row["evidence_id"]): row for row in evidence_rows}
        news_ids: set[str] = set()
        for row in evidence_rows:
            try:
                extract = json.loads(row["llm_extract_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                extract = {}
            if isinstance(extract, dict) and extract.get("source_news_id"):
                news_ids.add(str(extract["source_news_id"]))

        articles_by_id: dict[str, dict[str, Any]] = {}
        if news_ids and _table_exists(conn, "news_policy_raw_v2"):
            news_placeholders = ",".join("?" for _ in news_ids)
            article_rows = conn.execute(
                "SELECT news_id, published_at, event_date, title, summary, content, url, source, source_id, fetched_at "
                f"FROM news_policy_raw_v2 WHERE news_id IN ({news_placeholders})",
                sorted(news_ids),
            ).fetchall()
            articles_by_id = {str(row["news_id"]): dict(row) for row in article_rows}
    finally:
        conn.close()

    nodes: dict[str, dict[str, Any]] = {}
    records: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for relation in relations:
        evidence_id = str(relation["evidence_id"])
        evidence_row = evidence_by_id.get(evidence_id)
        evidence_summary: dict[str, Any] | None = None
        source_article: dict[str, Any] | None = None
        text_quality: dict[str, Any]
        if evidence_row is not None:
            evidence_summary = {
                "evidence_id": evidence_id,
                "evidence_type": evidence_row["evidence_type"],
                "source_provider": evidence_row["source_provider"],
                "source_name": evidence_row["source_name"],
                "url": evidence_row["url"],
                "title": evidence_row["title"],
                "summary": evidence_row["summary"],
                "published_at": evidence_row["published_at"],
                "reliability_score": evidence_row["reliability_score"],
                "created_at": evidence_row["created_at"],
            }
            try:
                extract = json.loads(evidence_row["llm_extract_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                extract = {}
            source_news_id = extract.get("source_news_id") if isinstance(extract, dict) else None
            if source_news_id:
                source_article = articles_by_id.get(str(source_news_id))
            text_quality = assess_text_quality(
                evidence_row["evidence_type"],
                evidence_summary=evidence_row["summary"],
                source_article=source_article,
            )
        else:
            text_quality = assess_text_quality(None)
        if source_article is not None:
            source_article = {
                key: value
                for key, value in source_article.items()
                if key != "content"
            }
            source_article["text_quality"] = text_quality
        if evidence_summary is not None:
            evidence_summary["text_quality"] = text_quality

        evidence_node_id = f"evidence:{evidence_id}"
        target_node_id = f"{relation['target_type']}:{relation['target_id']}"
        nodes.setdefault(
            evidence_node_id,
            {
                "node_id": evidence_node_id,
                "node_type": "evidence",
                "node_key": evidence_id,
                "label": (evidence_summary or {}).get("title") or evidence_id,
            },
        )
        nodes.setdefault(
            target_node_id,
            {
                "node_id": target_node_id,
                "node_type": relation["target_type"],
                "node_key": relation["target_id"],
                "label": relation["target_id"],
            },
        )
        edge = {
            "edge_id": relation["relation_id"],
            "source": evidence_node_id,
            "target": target_node_id,
            "relation": relation,
        }
        edges.append(edge)
        records.append(
            {
                "relation": relation,
                "evidence": evidence_summary,
                "source_article": source_article,
                "text_quality": text_quality,
                "edge_id": relation["relation_id"],
            }
        )

    return {
        "nodes": list(nodes.values()),
        "edges": edges,
        "records": records,
        "edge_count": len(edges),
        "total_count": listed["total_count"],
        "truncated": int(listed["offset"]) + len(edges) < int(listed["total_count"]),
        "filters": listed["filters"],
        "temporal_policy": "as_of_strict" if as_of else "current_scope",
    }


def get_evidence_relation_stats(
    *,
    target_type: str | None = None,
    match_method: str | None = None,
    as_of: str | date | datetime | None = None,
) -> dict[str, Any]:
    """Return read-only relation counts for the current review scope."""

    init_db()
    if target_type and target_type not in EVIDENCE_RELATION_TARGET_TYPES:
        raise ValueError(f"target_type must be one of {sorted(EVIDENCE_RELATION_TARGET_TYPES)}")
    if match_method and match_method not in EVIDENCE_RELATION_MATCH_METHODS:
        raise ValueError(f"match_method must be one of {sorted(EVIDENCE_RELATION_MATCH_METHODS)}")
    as_of_date = _relation_date(as_of, "as_of") if as_of else None
    if as_of_date:
        report = list_evidence_relations(
            target_type=target_type,
            match_method=match_method,
            as_of=as_of_date,
            limit=5000,
            offset=0,
        )
        items = report["relations"]

        def grouped_items(field: str) -> dict[str, int]:
            counts: dict[str, int] = {}
            for item in items:
                key = str(item.get(field) or "unknown")
                counts[key] = counts.get(key, 0) + 1
            return dict(sorted(counts.items()))

        return {
            "total_count": len(items),
            "low_confidence_threshold": EVIDENCE_RELATION_LOW_CONFIDENCE_THRESHOLD,
            "low_confidence_count": sum(
                1 for item in items if float(item.get("confidence") or 0) < EVIDENCE_RELATION_LOW_CONFIDENCE_THRESHOLD
            ),
            "status_counts": grouped_items("review_status"),
            "match_method_counts": grouped_items("match_method"),
            "target_type_counts": grouped_items("target_type"),
            "relation_type_counts": grouped_items("relation_type"),
            "filters": {
                "target_type": target_type,
                "match_method": match_method,
                "as_of": as_of_date,
            },
            "temporal_policy": "audit_event_strict",
        }
    clauses: list[str] = []
    params: list[Any] = []
    if target_type:
        clauses.append("target_type=?")
        params.append(target_type)
    if match_method:
        clauses.append("match_method=?")
        params.append(match_method)
    if as_of_date:
        clauses.extend(
            [
                "date(created_at) <= date(?)",
                "(valid_from IS NULL OR valid_from <= ?)",
                "(valid_to IS NULL OR valid_to >= ?)",
            ]
        )
        params.extend([as_of_date, as_of_date, as_of_date])
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_conn()
    try:
        total = int(conn.execute(f"SELECT COUNT(*) FROM evidence_relation_v2{where}", params).fetchone()[0])
        low_confidence = int(
            conn.execute(
                f"SELECT COUNT(*) FROM evidence_relation_v2{where}"
                f"{' AND ' if where else ' WHERE '}confidence < ?",
                [*params, EVIDENCE_RELATION_LOW_CONFIDENCE_THRESHOLD],
            ).fetchone()[0]
        )

        def grouped(field: str) -> dict[str, int]:
            rows = conn.execute(
                f"SELECT {field}, COUNT(*) AS count FROM evidence_relation_v2{where} GROUP BY {field} ORDER BY {field}",
                params,
            ).fetchall()
            return {str(row[field]): int(row["count"]) for row in rows}

        return {
            "total_count": total,
            "low_confidence_threshold": EVIDENCE_RELATION_LOW_CONFIDENCE_THRESHOLD,
            "low_confidence_count": low_confidence,
            "status_counts": grouped("review_status"),
            "match_method_counts": grouped("match_method"),
            "target_type_counts": grouped("target_type"),
            "relation_type_counts": grouped("relation_type"),
            "filters": {
                "target_type": target_type,
                "match_method": match_method,
                "as_of": as_of_date,
            },
        }
    finally:
        conn.close()


def review_evidence_relation(
    relation_id: str,
    *,
    review_status: str,
    replacement_relation_id: str | None = None,
    review_reason: str | None = None,
) -> dict[str, Any]:
    init_db()
    review_status = str(review_status or "").strip()
    if review_status not in {"confirmed", "rejected", "superseded"}:
        raise ValueError("review_status must be confirmed, rejected, or superseded")
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (relation_id,)).fetchone()
        if row is None:
            raise ValueError(f"relation_id does not exist: {relation_id}")
        current = str(row["review_status"])
        has_history = bool(
            conn.execute(
                "SELECT 1 FROM evidence_relation_review_event_v2 WHERE relation_id=? LIMIT 1",
                (relation_id,),
            ).fetchone()
        )
        latest_event = (
            _latest_review_events(conn, [relation_id], as_of=datetime.now(timezone.utc)).get(relation_id)
            if has_history
            else None
        )
        if current == review_status and latest_event and str(latest_event["review_status"]) == review_status:
            result = _relation_row(row)
            relevance = _relation_relevance(conn, relation_id)
            result["relevance"] = relevance
            result["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
            return result
        if current in {"rejected", "superseded"}:
            raise ValueError(f"relation cannot transition from {current} to {review_status}")
        if review_status == "superseded":
            if not replacement_relation_id or replacement_relation_id == relation_id:
                raise ValueError("superseded relations require a different replacement_relation_id")
            replacement = conn.execute(
                "SELECT review_status FROM evidence_relation_v2 WHERE relation_id=?",
                (replacement_relation_id,),
            ).fetchone()
            if replacement is None:
                raise ValueError(f"replacement_relation_id does not exist: {replacement_relation_id}")
            replacement_state = _latest_review_events(
                conn,
                [replacement_relation_id],
                as_of=datetime.now(timezone.utc),
            ).get(replacement_relation_id)
            if str(replacement["review_status"]) != "confirmed" or not replacement_state or replacement_state["review_status"] != "confirmed":
                raise ValueError("replacement_relation_id must be historically confirmed")
        relevance = _relation_relevance(conn, relation_id)
        _append_review_event(
            conn,
            relation_id=relation_id,
            review_status=review_status,
            reviewer_kind="human",
            review_reason=review_reason,
            replacement_relation_id=replacement_relation_id if review_status == "superseded" else None,
        )
        conn.execute(
            "UPDATE evidence_relation_v2 SET review_status=? WHERE relation_id=?",
            (review_status, relation_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (relation_id,)).fetchone()
        result = _relation_row(updated)
        result["relevance"] = relevance
        result["formal_eligible"] = bool(relevance and relevance.get("formal_eligible"))
        return result
    finally:
        conn.close()


def auto_confirm_rule_direct_relation(relation_id: str) -> dict[str, Any]:
    """Confirm one exact rule relation through the existing immutable review ledger."""

    init_db()
    relation_id = str(relation_id or "").strip()
    if not relation_id:
        raise ValueError("relation_id is required")
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (relation_id,)).fetchone()
        if row is None:
            raise ValueError(f"relation_id does not exist: {relation_id}")
        relation = _relation_row(row)
        if relation["review_status"] != "candidate":
            return {"relation": relation, "auto_confirmed": False, "reason_code": "review_status_not_candidate"}
        relevance = _relation_relevance(conn, relation_id)
        if relevance is None:
            return {"relation": relation, "auto_confirmed": False, "reason_code": "relation_relevance_missing"}
        evidence_row = conn.execute(
            "SELECT * FROM raw_evidence_v2 WHERE evidence_id=?",
            (relation["evidence_id"],),
        ).fetchone()
        if evidence_row is None:
            return {"relation": relation, "auto_confirmed": False, "reason_code": "source_evidence_missing"}
        evidence = _raw_evidence_row(evidence_row)
        decision = evaluate_rule_auto_confirmation(
            relation=_relation_for_relevance(conn, relation),
            evidence=evidence,
            relevance=relevance,
            source_article=_source_article_for_evidence(conn, evidence),
        )
        if not decision["eligible"]:
            conn.commit()
            return {
                "relation": relation,
                "relevance": relevance,
                "auto_confirmed": False,
                "reason_code": decision["reason_code"],
                "evidence_terms": decision["evidence_terms"],
            }
        _append_review_event(
            conn,
            relation_id=relation_id,
            review_status="confirmed",
            reviewer_kind="system",
            review_reason=decision["reason_code"],
        )
        conn.execute("UPDATE evidence_relation_v2 SET review_status='confirmed' WHERE relation_id=?", (relation_id,))
        conn.commit()
        updated = conn.execute("SELECT * FROM evidence_relation_v2 WHERE relation_id=?", (relation_id,)).fetchone()
        result = _relation_row(updated)
        result["relevance"] = relevance
        result["formal_eligible"] = relevance["relevance_class"] == "direct"
        return {
            "relation": result,
            "relevance": relevance,
            "auto_confirmed": True,
            "reason_code": decision["reason_code"],
            "evidence_terms": decision["evidence_terms"],
        }
    finally:
        conn.close()


def replace_score_links(
    score_table: str,
    score_record_key: str,
    links: list[dict[str, Any]],
    *,
    universe_snapshot_id: str | None = None,
    scope_status: str = "scope_missing",
) -> None:
    init_db()
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            "DELETE FROM score_evidence_link_v2 WHERE score_table=? AND score_record_key=?",
            (score_table, score_record_key),
        )
        for link in links:
            conn.execute(
                """
                INSERT INTO score_evidence_link_v2
                (score_table, score_record_key, evidence_id, contribution_label, contribution_score,
                 universe_snapshot_id, scope_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    score_table,
                    score_record_key,
                    link.get("evidence_id"),
                    link.get("contribution_label"),
                    link.get("contribution_score"),
                    universe_snapshot_id,
                    scope_status or "scope_missing",
                    now,
                ),
            )
        conn.commit()
    finally:
        conn.close()


SCORE_TABLE_LABELS = {
    "stock_score_v2": "个股透明评分",
    "theme_bottleneck_score_v2": "题材瓶颈评分",
    "market_snapshot_v2": "市场快照证据",
    "news_policy_v2": "新闻政策证据",
}


def _explanation_formula(score_table: str) -> str:
    if score_table == "stock_score_v2":
        return "总分 = Σ(因子分 × 权重)；每条证据关联到具体评分因子和原始数据源。"
    if score_table == "theme_bottleneck_score_v2":
        return "瓶颈分 = Σ(产业链瓶颈因子分 × 权重)；因子来自产业链 supply_data 字段。"
    if score_table == "market_snapshot_v2":
        return "市场快照记录数据来源与质量状态；贡献值使用来源质量分，不代表交易评分。"
    if score_table == "news_policy_v2":
        return "新闻相关性按领域关键词、产业链节点和标的匹配生成；贡献值优先使用相关性分。"
    return "根据证据关联表汇总来源、贡献和可审计字段。"


def _numeric(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _summarize_score_evidence(score_table: str, score_record_key: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    published_dates = sorted({str(item.get("published_at")) for item in evidence if item.get("published_at")})
    providers = sorted({str(item.get("source_provider")) for item in evidence if item.get("source_provider")})
    source_names = sorted({str(item.get("source_name")) for item in evidence if item.get("source_name")})

    additive_tables = {"market_snapshot_v2", "news_policy_v2"}
    by_label: dict[str, dict[str, Any]] = {}
    for item in evidence:
        label = str(item.get("contribution_label") or "unknown")
        extract = item.get("llm_extract") if isinstance(item.get("llm_extract"), dict) else {}
        row = by_label.setdefault(
            label,
            {
                "label": label,
                "evidence_count": 0,
                "contribution_score": None,
                "source_names": [],
                "rule": extract.get("rule"),
                "raw_value": extract.get("raw_value"),
                "factor_score": extract.get("factor_score"),
                "weight": extract.get("weight"),
                "matched_terms": extract.get("matched_terms") or [],
            },
        )
        row["evidence_count"] += 1
        score = _numeric(item.get("contribution_score"))
        if score is not None:
            if score_table in additive_tables:
                row["contribution_score"] = round(float(row.get("contribution_score") or 0) + score, 4)
            elif row.get("contribution_score") is None:
                row["contribution_score"] = round(score, 4)
        source_name = item.get("source_name")
        if source_name and source_name not in row["source_names"]:
            row["source_names"].append(source_name)
        for field in ("rule", "raw_value", "factor_score", "weight"):
            if row.get(field) in (None, "") and extract.get(field) not in (None, ""):
                row[field] = extract.get(field)
        terms = extract.get("matched_terms") or []
        if terms:
            row["matched_terms"] = sorted(set(list(row.get("matched_terms") or []) + [str(term) for term in terms]))

    factor_breakdown = sorted(by_label.values(), key=lambda item: abs(float(item.get("contribution_score") or 0)), reverse=True)
    factor_contributions = [_numeric(item.get("contribution_score")) for item in factor_breakdown]
    valid_factor_contributions = [item for item in factor_contributions if item is not None]
    contribution_total = round(sum(valid_factor_contributions), 4) if valid_factor_contributions else None
    return {
        "score_table_label": SCORE_TABLE_LABELS.get(score_table, score_table),
        "score_record_key": score_record_key,
        "formula": _explanation_formula(score_table),
        "evidence_count": len(evidence),
        "source_count": len(source_names),
        "source_providers": providers,
        "contribution_total": contribution_total,
        "latest_published_at": published_dates[-1] if published_dates else None,
        "factor_breakdown": factor_breakdown,
    }


def persist_stock_score_evidence(
    symbol: str,
    profile: dict[str, Any],
    score: dict[str, Any],
    *,
    context: "StockEvaluationContext",
) -> dict[str, Any]:
    context.validate_score(symbol, score)
    if score.get("total_score") is None:
        raise ValueError("unavailable score cannot be persisted as evidence")
    if str(profile.get("symbol") or "").split(".")[0] != context.stock_code:
        raise ValueError("profile symbol does not match evaluation context")
    scope = resolve_universe_scope(context.universe_snapshot_id)
    if scope.get("status") != "resolved" or scope.get("trade_date") != context.trade_date:
        raise ValueError("universe scope must resolve to the evaluation trade_date")
    normalized_symbol = context.stock_code
    resolved_scope_id = context.universe_snapshot_id
    resolved_scope_status = scope["status"]
    score_record_key = context.record_key
    links: list[dict[str, Any]] = []
    evidence_ids: list[str] = []

    for factor in score.get("factors") or []:
        factor_id = str(factor.get("factor_id") or "unknown_factor")
        factor_label = str(factor.get("label") or factor_id)
        for evidence in factor.get("evidence") or []:
            source_id = evidence.get("source_id")
            evidence_id = upsert_raw_evidence(
                evidence_type=str(evidence.get("evidence_type") or "routed_data_source"),
                source_id=source_id,
                source_name=str(evidence.get("source_label") or source_id or "unknown"),
                title=f"{normalized_symbol} {factor_label} 数据来源",
                summary=f"因子 {factor_label} 使用 {source_id or 'unknown'}，最新日期 {evidence.get('latest_date') or '-'}。",
                published_at=evidence.get("latest_date"),
                related_stocks=[normalized_symbol] if normalized_symbol else [],
                llm_extract={
                    "evaluation_context": context.to_dict(),
                    "factor_id": factor_id,
                    "factor_label": factor_label,
                    "raw_value": factor.get("raw_value"),
                    "factor_score": factor.get("score"),
                    "rule": factor.get("rule"),
                    "evidence_detail": evidence.get("detail") or {},
                    "quality_flags": evidence.get("quality_flags") or [],
                },
                reliability_score=((evidence.get("detail") or {}).get("source_score") or None),
                raw_payload={"factor": factor, "evidence": evidence},
            )
            evidence_ids.append(evidence_id)
            links.append(
                {
                    "evidence_id": evidence_id,
                    "contribution_label": factor_id,
                    "contribution_score": factor.get("contribution"),
                }
            )

    replace_score_links(
        "stock_score_v2",
        score_record_key,
        links,
        universe_snapshot_id=resolved_scope_id,
        scope_status=resolved_scope_status,
    )
    return {
        "score_record_key": score_record_key,
        "evidence_count": len(set(evidence_ids)),
        "link_count": len(links),
        "evidence_ids": sorted(set(evidence_ids)),
        "universe_snapshot_id": resolved_scope_id,
        "scope_status": resolved_scope_status,
    }


def get_score_evidence(score_table: str, score_record_key: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT l.score_table, l.score_record_key, l.contribution_label, l.contribution_score,
                   l.universe_snapshot_id, l.scope_status,
                   e.evidence_id, e.evidence_type, e.source_provider, e.source_name, e.title,
                   e.summary, e.published_at, e.fetched_at, e.related_domain_ids_json,
                   e.related_themes_json, e.related_chain_nodes_json, e.related_stocks_json,
                   e.llm_extract_json, e.reliability_score
            FROM score_evidence_link_v2 l
            JOIN raw_evidence_v2 e ON e.evidence_id = l.evidence_id
            WHERE l.score_table=? AND l.score_record_key=?
            ORDER BY l.id ASC
            """,
            (score_table, score_record_key),
        ).fetchall()
        if not rows:
            return None
        evidence = []
        for row in rows:
            item = dict(row)
            for key, default in [("related_domain_ids_json", []), ("related_themes_json", []), ("related_chain_nodes_json", []), ("related_stocks_json", []), ("llm_extract_json", {})]:
                try:
                    item[key.replace("_json", "")] = json.loads(item.pop(key) or json.dumps(default, ensure_ascii=False))
                except json.JSONDecodeError:
                    item[key.replace("_json", "")] = None
            evidence.append(item)
        scope_id = evidence[0].get("universe_snapshot_id") if evidence else None
        scope = resolve_universe_scope(scope_id) if scope_id else {
            "status": "scope_missing",
            "universe_snapshot_id": None,
            "snapshot": None,
            "is_strict": False,
        }
        return {
            "score_table": score_table,
            "score_record_key": score_record_key,
            "universe_snapshot_id": scope_id,
            "scope_status": evidence[0].get("scope_status") or scope.get("status") if evidence else scope.get("status"),
            "universe_scope": scope,
            "explanation": _summarize_score_evidence(score_table, score_record_key, evidence),
            "evidence": evidence,
        }
    finally:
        conn.close()


def get_stock_score_evidence(context: "StockEvaluationContext") -> dict[str, Any] | None:
    return get_score_evidence("stock_score_v2", context.record_key)



def _theme_stock_codes(theme: dict[str, Any]) -> list[str]:
    codes = []
    for stock in theme.get("stocks") or []:
        code = str((stock or {}).get("stock_code") or "").strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def persist_theme_bottleneck_evidence(domain_id: str, theme: dict[str, Any]) -> dict[str, Any]:
    theme_id = str(theme.get("theme_id") or "").strip()
    theme_name = str(theme.get("theme_name") or theme_id or "未命名题材")
    score = theme.get("bottleneck_score") or {}
    score_version = str(score.get("score_version") or "unknown_score")
    score_date = datetime.now(timezone.utc).date().isoformat()
    score_record_key = f"{score_version}:{domain_id}:{theme_id}:{score_date}"
    stock_codes = _theme_stock_codes(theme)
    links: list[dict[str, Any]] = []
    evidence_ids: list[str] = []
    supply_data = theme.get("supply_data") or {}

    for factor in score.get("factors") or []:
        factor_id = str(factor.get("factor_id") or "unknown_factor")
        factor_label = str(factor.get("label") or factor_id)
        source_field = str(factor.get("source_field") or factor_id)
        evidence_id = upsert_raw_evidence(
            evidence_type="chain_supply_data",
            source_id=f"domain_chain/{domain_id}",
            source_name="产业链配置",
            title=f"{theme_name} {factor_label} 证据",
            summary=f"题材 {theme_name} 的瓶颈因子 {factor_label} 使用字段 {source_field}，原始值 {factor.get('raw_value')}。",
            published_at=score_date,
            related_domain_ids=[domain_id],
            related_themes=[theme_id],
            related_chain_nodes=[theme_id],
            related_stocks=stock_codes,
            llm_extract={
                "domain_id": domain_id,
                "theme_id": theme_id,
                "theme_name": theme_name,
                "factor_id": factor_id,
                "factor_label": factor_label,
                "source_field": source_field,
                "raw_value": factor.get("raw_value"),
                "factor_score": factor.get("score"),
                "weight": factor.get("weight"),
                "contribution": factor.get("contribution"),
                "rule": factor.get("rule"),
                "supply_data_snapshot": supply_data,
            },
            reliability_score=80,
            raw_payload={"theme": theme, "factor": factor},
        )
        evidence_ids.append(evidence_id)
        links.append(
            {
                "evidence_id": evidence_id,
                "contribution_label": factor_id,
                "contribution_score": factor.get("contribution"),
            }
        )

    replace_score_links("theme_bottleneck_score_v2", score_record_key, links)
    return {
        "score_record_key": score_record_key,
        "evidence_count": len(set(evidence_ids)),
        "link_count": len(links),
        "evidence_ids": sorted(set(evidence_ids)),
    }


def latest_theme_bottleneck_evidence(domain_id: str, theme_id: str, score_version: str = "bottleneck_rule_score_v0") -> dict[str, Any] | None:
    init_db()
    prefix = f"{score_version}:{domain_id}:{theme_id}:"
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT score_record_key
            FROM score_evidence_link_v2
            WHERE score_table='theme_bottleneck_score_v2' AND score_record_key LIKE ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (prefix + "%",),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return get_score_evidence("theme_bottleneck_score_v2", str(row["score_record_key"]))



def _market_snapshot_stock_codes(snapshot: dict[str, Any]) -> list[str]:
    codes = []
    for quote in snapshot.get("watch_quotes") or []:
        code = str((quote or {}).get("stock_code") or "").strip()
        if code and code not in codes:
            codes.append(code)
    return codes


def _market_snapshot_record_key(snapshot: dict[str, Any]) -> str:
    raw_time = str(snapshot.get("snapshot_at") or datetime.now(timezone.utc).isoformat())
    safe_time = raw_time.replace(":", "").replace("-", "").replace(".", "").replace("+", "Z")[:20]
    return f"market_snapshot_v0:{safe_time}"


def persist_market_snapshot_evidence(snapshot: dict[str, Any]) -> dict[str, Any]:
    score_record_key = _market_snapshot_record_key(snapshot)
    snapshot_at = str(snapshot.get("snapshot_at") or datetime.now(timezone.utc).isoformat())
    stock_codes = _market_snapshot_stock_codes(snapshot)
    links: list[dict[str, Any]] = []
    evidence_ids: list[str] = []
    payload_by_label = {
        "market_breadth": snapshot.get("market_breadth"),
        "sector_daily": snapshot.get("sector_leaders") or [],
        "realtime_quote": snapshot.get("watch_quotes") or [],
    }
    source_labels = {
        "market_breadth": "市场宽度",
        "sector_daily": "强势板块",
        "realtime_quote": "关注标的行情",
    }

    for source in snapshot.get("source_summary") or []:
        label = str(source.get("label") or "unknown")
        source_id = source.get("source_id")
        display_label = source_labels.get(label, label)
        source_score = source.get("source_score")
        evidence_id = upsert_raw_evidence(
            evidence_type="market_snapshot_source",
            source_id=source_id,
            source_name=display_label,
            title=f"{display_label} 快照来源",
            summary=f"市场快照模块使用 {source_id or 'unknown'} 获取 {display_label}，最新日期 {source.get('latest_date') or '-'}，状态 {'可用' if source.get('ok') else '失败'}。",
            published_at=source.get("latest_date") or snapshot_at[:10],
            related_stocks=stock_codes if label == "realtime_quote" else [],
            llm_extract={
                "snapshot_at": snapshot_at,
                "label": label,
                "display_label": display_label,
                "source_id": source_id,
                "ok": bool(source.get("ok")),
                "is_fallback": bool(source.get("is_fallback")),
                "source_score": source_score,
                "quality_flags": source.get("quality_flags") or [],
                "error": source.get("error"),
                "payload_summary": payload_by_label.get(label),
            },
            reliability_score=source_score,
            raw_payload={"snapshot": snapshot, "source": source, "payload": payload_by_label.get(label)},
        )
        evidence_ids.append(evidence_id)
        links.append(
            {
                "evidence_id": evidence_id,
                "contribution_label": label,
                "contribution_score": source_score,
            }
        )

    replace_score_links("market_snapshot_v2", score_record_key, links)
    return {
        "score_record_key": score_record_key,
        "evidence_count": len(set(evidence_ids)),
        "link_count": len(links),
        "evidence_ids": sorted(set(evidence_ids)),
    }


def latest_market_snapshot_evidence() -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='score_evidence_link_v2'"
        ).fetchone():
            return None
        row = conn.execute(
            """
            SELECT score_record_key
            FROM score_evidence_link_v2
            WHERE score_table='market_snapshot_v2'
            ORDER BY created_at DESC
            LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return get_score_evidence("market_snapshot_v2", str(row["score_record_key"]))



def persist_news_policy_evidence(feed: dict[str, Any]) -> dict[str, Any]:
    feed_at = str(feed.get("feed_at") or datetime.now(timezone.utc).isoformat())
    domain_id = str(feed.get("domain_id") or "all")
    symbol = str(feed.get("symbol") or "all")
    safe_time = feed_at.replace(":", "").replace("-", "").replace(".", "").replace("+", "Z")[:20]
    score_record_key = f"news_policy_v0:{domain_id}:{symbol}:{safe_time}"
    source_summary = (feed.get("source_summary") or [{}])[0]
    source_id = source_summary.get("source_id")
    source_score = source_summary.get("source_score")
    links: list[dict[str, Any]] = []
    evidence_ids: list[str] = []

    for article in feed.get("articles") or []:
        title = str(article.get("title") or "未命名新闻")
        related_stocks = [article.get("stock_code")] if article.get("stock_code") else []
        related_domain_ids = list(article.get("related_domain_ids") or ([] if domain_id == "all" else [domain_id]))
        related_themes = list(article.get("related_themes") or [])
        relevance_score = article.get("relevance_score")
        evidence_id = upsert_raw_evidence(
            evidence_type="news_policy_article",
            source_id=source_id,
            source_name=str(article.get("source") or source_summary.get("label") or "新闻政策"),
            title=title,
            summary=str(article.get("summary") or title),
            published_at=article.get("published_at") or feed_at[:10],
            url=article.get("url"),
            related_domain_ids=related_domain_ids,
            related_themes=related_themes,
            related_chain_nodes=related_themes,
            related_stocks=[str(item) for item in related_stocks if item],
            llm_extract={
                "feed_at": feed_at,
                "domain_id": feed.get("domain_id"),
                "symbol": feed.get("symbol"),
                "title": article.get("title"),
                "source": article.get("source"),
                "matched_terms": article.get("matched_terms") or [],
                "relevance_score": relevance_score,
                "source_summary": source_summary,
            },
            reliability_score=source_score,
            raw_payload={"feed": feed, "article": article},
        )
        evidence_ids.append(evidence_id)
        links.append(
            {
                "evidence_id": evidence_id,
                "contribution_label": "news_policy",
                "contribution_score": relevance_score if relevance_score not in (None, "") else source_score,
            }
        )

    replace_score_links("news_policy_v2", score_record_key, links)
    return {
        "score_record_key": score_record_key,
        "evidence_count": len(set(evidence_ids)),
        "link_count": len(links),
        "evidence_ids": sorted(set(evidence_ids)),
    }


def latest_news_policy_evidence(domain_id: str | None = None, symbol: str | None = None) -> dict[str, Any] | None:
    init_db()
    domain_part = str(domain_id or "all")
    symbol_part = str(symbol or "all")
    prefix = f"news_policy_v0:{domain_part}:{symbol_part}:"
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='score_evidence_link_v2'"
        ).fetchone():
            return None
        row = conn.execute(
            """
            SELECT score_record_key
            FROM score_evidence_link_v2
            WHERE score_table='news_policy_v2' AND score_record_key LIKE ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (prefix + "%",),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return get_score_evidence("news_policy_v2", str(row["score_record_key"]))
