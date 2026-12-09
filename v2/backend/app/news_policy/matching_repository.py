"""Object-level first decisions and explicit matching coverage, without text copies."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.connection import get_conn, init_db


TARGET_TYPES = {"domain", "theme", "chain_node", "stock", "market"}
MATCH_RESULTS = {"direct", "indirect", "background", "no_relation", "insufficient_text"}
CLAIM_LEASE_SECONDS = 900


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _target(target_type: str, target_id: str) -> tuple[str, str]:
    if target_type not in TARGET_TYPES or not target_id.strip():
        raise ValueError("A registered target type and nonempty target_id are required")
    return target_type, target_id.strip()


def get_match(news_id: str, target_type: str, target_id: str) -> dict[str, Any] | None:
    kind, identity = _target(target_type, target_id)
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=?",
            (news_id, kind, identity),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def claim_match(
    *, news_id: str, target_type: str, target_id: str, owner: str,
    input_hash: str, text_level: str, prompt_version: str, schema_version: str,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Atomically reserve a single request, without holding a DB lock during I/O."""
    kind, identity = _target(target_type, target_id)
    if not owner or not input_hash or text_level not in {"title", "summary", "full_text"}:
        raise ValueError("Valid owner, input hash and text level are required")
    if not isinstance(max_attempts, int) or isinstance(max_attempts, bool) or max_attempts < 1:
        raise ValueError("max_attempts must be positive")
    now = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?", (news_id,)).fetchone():
            raise ValueError("Source article is not retained")
        row = conn.execute(
            "SELECT * FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=?",
            (news_id, kind, identity),
        ).fetchone()
        if row:
            if row["processing_status"] == "succeeded":
                reason = "already_succeeded"
            elif row["processing_status"] == "running" and datetime.fromisoformat(row["updated_at"]) > now - timedelta(seconds=CLAIM_LEASE_SECONDS):
                reason = "in_progress"
            elif int(row["attempt_count"]) >= max_attempts:
                reason = "retry_exhausted"
            else:
                reason = ""
            if reason:
                changed = False
                if reason == "retry_exhausted" and row["processing_status"] == "running":
                    conn.execute(
                        "UPDATE news_object_match_v2 SET processing_status='failed',task_id=NULL,"
                        "last_error='interrupted_worker_retry_exhausted',updated_at=? "
                        "WHERE news_id=? AND target_type=? AND target_id=?",
                        (now.isoformat(), news_id, kind, identity),
                    )
                    row = conn.execute(
                        "SELECT * FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=?",
                        (news_id, kind, identity),
                    ).fetchone()
                    changed = True
                conn.commit()
                return {"claimed": False, "changed": changed, "reason": reason, "match": dict(row)}
        conn.execute(
            """INSERT INTO news_object_match_v2
            (news_id,target_type,target_id,processing_status,input_hash,text_level,model,
             prompt_version,schema_version,task_id,updated_at)
            VALUES (?,?,?,'running',?,?,'',?,?,?,?)
            ON CONFLICT(news_id,target_type,target_id) DO UPDATE SET
              processing_status='running',match_result=NULL,relation_id=NULL,decided_at=NULL,
              input_hash=excluded.input_hash,text_level=excluded.text_level,
              model='',prompt_version=excluded.prompt_version,schema_version=excluded.schema_version,
              last_error=NULL,task_id=excluded.task_id,updated_at=excluded.updated_at,
              attempt_count=news_object_match_v2.attempt_count+1""",
            (news_id, kind, identity, input_hash, text_level, prompt_version, schema_version, owner, now.isoformat()),
        )
        claimed = conn.execute(
            "SELECT * FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=?",
            (news_id, kind, identity),
        ).fetchone()
        conn.commit()
        return {"claimed": True, "changed": True, "reason": "", "match": dict(claimed)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_match(
    *, news_id: str, target_type: str, target_id: str, input_hash: str,
    text_level: str, model: str, prompt_version: str, schema_version: str,
    match_result: str | None = None, relation_id: str | None = None,
    decided_at: str | None = None, error: str | None = None,
    task_id: str | None = None,
    claim_owner: str | None = None,
    relation_data: dict[str, Any] | None = None,
    confirmation_reason: str | None = None,
) -> dict[str, Any]:
    """Persist an already validated decision; failed calls never freeze a result."""
    kind, identity = _target(target_type, target_id)
    if not news_id.strip() or not input_hash.strip():
        raise ValueError("news_id and input_hash are required")
    if text_level not in {"title", "summary", "full_text"}:
        raise ValueError("Invalid text_level")
    if error:
        if match_result is not None or decided_at is not None or relation_id is not None:
            raise ValueError("Failures cannot contain a decision")
    elif match_result not in MATCH_RESULTS or not decided_at:
        raise ValueError("A successful match requires a validated result and decided_at")
    if match_result in {"no_relation", "insufficient_text"} and (relation_id or relation_data):
        raise ValueError("Unrelated or insufficient text cannot reference a relation")
    if match_result in {"direct", "indirect", "background"} and not (relation_id or relation_data):
        raise ValueError("Related decisions require a persisted relation")
    if relation_data and (not claim_owner or error or relation_id):
        raise ValueError("New relations require an owned successful claim")
    if confirmation_reason and (not claim_owner or not relation_data or match_result not in {"direct", "indirect"}):
        raise ValueError("Automatic confirmation requires an owned impact decision")
    if decided_at and datetime.fromisoformat(decided_at).tzinfo is None:
        raise ValueError("decided_at must include a timezone")
    now = _now().isoformat(timespec="seconds")
    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?", (news_id,)).fetchone():
            raise ValueError("Source article is not retained")
        if claim_owner:
            claim = conn.execute(
                "SELECT processing_status,task_id FROM news_object_match_v2 "
                "WHERE news_id=? AND target_type=? AND target_id=?", (news_id, kind, identity),
            ).fetchone()
            if not claim or claim["processing_status"] != "running" or claim["task_id"] != claim_owner:
                raise ValueError("Matching claim is no longer owned")
        elif conn.execute(
            "SELECT 1 FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=? "
            "AND processing_status='running'", (news_id, kind, identity),
        ).fetchone():
            raise ValueError("An active matching claim requires its owner")
        if relation_data:
            from app.evidence.repository import create_evidence_relation

            if relation_data.get("target_type") != kind or relation_data.get("target_id") != identity:
                raise ValueError("Relation target does not match the claimed object")
            relation_id = create_evidence_relation(conn=conn, **relation_data)["relation_id"]
        if relation_id and not conn.execute(
            "SELECT 1 FROM evidence_relation_v2 r JOIN raw_evidence_v2 e ON e.evidence_id=r.evidence_id "
            "WHERE r.relation_id=? AND r.target_type=? AND r.target_id=? "
            "AND json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json "
            "ELSE '{}' END, '$.source_news_id')=?", (relation_id, kind, identity, news_id),
        ).fetchone():
            raise ValueError("Relation does not belong to this article and target")
        if claim_owner:
            conn.execute(
                """UPDATE news_object_match_v2 SET processing_status=?,match_result=?,relation_id=?,
                input_hash=?,text_level=?,decided_at=?,model=?,prompt_version=?,schema_version=?,
                last_error=?,task_id=?,updated_at=? WHERE news_id=? AND target_type=? AND target_id=?""",
                ("failed" if error else "succeeded", match_result, relation_id, input_hash, text_level,
                 decided_at, model, prompt_version, schema_version, error, task_id, now, news_id, kind, identity),
            )
        else:
            conn.execute(
                """INSERT INTO news_object_match_v2
                (news_id,target_type,target_id,processing_status,match_result,relation_id,input_hash,
                 text_level,decided_at,model,prompt_version,schema_version,last_error,task_id,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(news_id,target_type,target_id) DO UPDATE SET
                  processing_status=excluded.processing_status, match_result=excluded.match_result,
                  relation_id=excluded.relation_id, input_hash=excluded.input_hash,
                  text_level=excluded.text_level, decided_at=excluded.decided_at, model=excluded.model,
                  prompt_version=excluded.prompt_version, schema_version=excluded.schema_version,
                  last_error=excluded.last_error, task_id=excluded.task_id, updated_at=excluded.updated_at,
                  attempt_count=news_object_match_v2.attempt_count+1
                WHERE news_object_match_v2.processing_status NOT IN ('succeeded','running')""",
                (news_id, kind, identity, "failed" if error else "succeeded", match_result, relation_id,
                 input_hash, text_level, decided_at, model, prompt_version, schema_version, error, task_id, now),
            )
        row = conn.execute(
            "SELECT * FROM news_object_match_v2 WHERE news_id=? AND target_type=? AND target_id=?",
            (news_id, kind, identity),
        ).fetchone()
        auto_confirmed = False
        if confirmation_reason:
            from app.evidence.repository import _append_review_event

            changed = conn.execute(
                "UPDATE evidence_relation_v2 SET review_status='confirmed' "
                "WHERE relation_id=? AND review_status='candidate'", (relation_id,),
            ).rowcount
            if changed:
                _append_review_event(conn, relation_id=relation_id, review_status="confirmed",
                                     reviewer_kind="system", review_reason=confirmation_reason,
                                     effective_at=_now().isoformat())
                auto_confirmed = True
        conn.commit()
        return {**dict(row), "auto_confirmed": auto_confirmed}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def complete_scope(
    *, news_id: str, scope_id: str, targets: list[tuple[str, str]],
    screening_method: str, screening_version: str, task_id: str | None = None,
) -> dict[str, Any]:
    """Mark only explicitly completed targets; omitted model results are not coverage."""
    identities = sorted({_target(kind, identity) for kind, identity in targets})
    if not identities or not scope_id.strip() or not screening_method or not screening_version:
        raise ValueError("Nonempty scope, targets and screening provenance are required")
    encoded = json.dumps(identities, ensure_ascii=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            "SELECT target_type,target_id FROM news_object_match_v2 "
            "WHERE news_id=? AND processing_status='succeeded'", (news_id,),
        ).fetchall()
        completed = {(row[0], row[1]) for row in rows}
        if not set(identities).issubset(completed):
            raise ValueError("Scope contains targets without a successful decision")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            """INSERT INTO news_match_scope_v2
            (news_id,scope_id,catalog_fingerprint,covered_target_ids_json,screening_status,
             screening_method,screening_version,completed_at,task_id)
            VALUES (?,?,?,?,'completed',?,?,?,?)
            ON CONFLICT(news_id,scope_id) DO UPDATE SET
              catalog_fingerprint=excluded.catalog_fingerprint,
              covered_target_ids_json=excluded.covered_target_ids_json,
              screening_status='completed',screening_method=excluded.screening_method,
              screening_version=excluded.screening_version,
              completed_at=excluded.completed_at,task_id=excluded.task_id""",
            (news_id, scope_id, fingerprint, encoded, screening_method, screening_version, now, task_id),
        )
        row = conn.execute(
            "SELECT * FROM news_match_scope_v2 WHERE news_id=? AND scope_id=?", (news_id, scope_id),
        ).fetchone()
        conn.commit()
        return dict(row)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
