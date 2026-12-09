from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.data_history.news_archive import archive_news_records
from app.db.connection import get_conn, init_db
from app.evidence.eligibility import evidence_cutoffs, evidence_timestamp
from app.news_policy.driver_repository import protected_news_ids, referenced_news_ids
from app.news_policy.event_profile_store import pending_news_ids
from app.news_policy.consumption import protected_news_ids as screening_protected_news_ids
from app.news_policy.driver_eligibility import protected_news_ids as eligibility_protected_news_ids
from app.news_policy.driver_eligibility import negative_news_ids
from app.news_policy.standard_readings import protected_news_ids as standard_reading_protected_news_ids
from app.object_graph.market_drivers import load_required_driver_ids


RETENTION_DAYS = 14
ACTIVE_RELATION_STATUSES = ("candidate", "confirmed")


def _as_of_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of must be YYYY-MM-DD") from exc
    if parsed > datetime.now(ZoneInfo("Asia/Shanghai")).date():
        raise ValueError("as_of cannot be in the future")
    return parsed


def _local_datetime(value: str | None = None) -> datetime:
    zone = ZoneInfo("Asia/Shanghai")
    if not value:
        return datetime.now(zone)
    raw = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    return parsed.astimezone(zone)


def _utc_cutoff(value: str | None) -> datetime:
    if not value:
        return datetime.now(ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)
    raw = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return parsed.astimezone(timezone.utc)


def get_news_source_checkpoint(source_id: str) -> str | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT successful_cutoff_at FROM news_source_checkpoint_v2 WHERE source_id=?",
            (source_id,),
        ).fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def advance_news_source_checkpoint(source_id: str, cutoff_at: str) -> str:
    normalized = _utc_cutoff(cutoff_at).isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO news_source_checkpoint_v2(source_id, successful_cutoff_at, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(source_id) DO UPDATE SET
                successful_cutoff_at=excluded.successful_cutoff_at,
                updated_at=excluded.updated_at
            WHERE excluded.successful_cutoff_at > news_source_checkpoint_v2.successful_cutoff_at
            """,
            (source_id, normalized, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT successful_cutoff_at FROM news_source_checkpoint_v2 WHERE source_id=?",
            (source_id,),
        ).fetchone()
        return str(row[0])
    finally:
        conn.close()


def list_recent_unmatched_news_records(
    *,
    as_of: str,
    source_id: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    effective_date = _as_of_date(as_of)
    as_of_cutoff = datetime.combine(
        effective_date,
        time.max,
        tzinfo=ZoneInfo("Asia/Shanghai"),
    ).replace(microsecond=0)
    first_seen_from = (as_of_cutoff - timedelta(days=RETENTION_DAYS)).isoformat(timespec="seconds")
    as_of_cutoff_text = as_of_cutoff.isoformat(timespec="seconds")
    clauses = [
        "s.lifecycle_status='active'",
        "datetime(s.first_seen_at)>=datetime(?)",
        "datetime(s.first_seen_at)<=datetime(?)",
        "(n.published_at IS NULL OR substr(n.published_at, 1, 10)<=?)",
        "NOT EXISTS ("
        " SELECT 1 FROM raw_evidence_v2 e"
        " JOIN evidence_relation_v2 r ON r.evidence_id=e.evidence_id"
        " WHERE e.evidence_type='news_policy_article'"
        " AND json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{}' END, '$.source_news_id')=n.news_id"
        " AND r.review_status IN ('candidate', 'confirmed')"
        ")",
    ]
    params: list[Any] = [first_seen_from, as_of_cutoff_text, effective_date.isoformat()]
    if source_id:
        clauses.append("n.source_id=?")
        params.append(source_id)
    params.append(max(1, min(int(limit), 5000)))
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT n.*, s.first_seen_at FROM news_policy_raw_v2 n "
            "JOIN news_intake_state_v2 s ON s.news_id=n.news_id "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY s.first_seen_at, n.published_at, n.news_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _active_relation_news_ids(conn: Any) -> set[str]:
    rows = conn.execute(
        """
        SELECT e.llm_extract_json
        FROM raw_evidence_v2 e
        JOIN evidence_relation_v2 r ON r.evidence_id=e.evidence_id
        WHERE e.evidence_type='news_policy_article'
          AND r.review_status IN ('candidate', 'confirmed')
        """
    ).fetchall()
    result: set[str] = set()
    for row in rows:
        try:
            payload = json.loads(row[0] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        news_id = str(payload.get("source_news_id") or "").strip()
        if news_id:
            result.add(news_id)
    return result


def _expire_unmatched_news(*, scopes: dict[str, list[dict[str, Any]]], cutoff: datetime,
                           source_cutoff: datetime, driver_object_ids: list[str]) -> dict[str, int]:
    targets = sorted({(obj["target_type"], obj["target_id"])
                      for objects in scopes.values() for obj in objects})
    if not targets and not driver_object_ids:
        raise ValueError("News cleanup requires a nonempty current matching scope")
    required = json.dumps(targets, separators=(",", ":"))
    oldest = (cutoff - timedelta(days=RETENTION_DAYS)).isoformat()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        protected = (protected_news_ids(conn, as_of=cutoff) | pending_news_ids(conn, as_of=cutoff)
                     | screening_protected_news_ids(conn, as_of=cutoff)
                     | eligibility_protected_news_ids(conn, as_of=cutoff)
                     | standard_reading_protected_news_ids(conn, as_of=cutoff))
        # Historical cleanup tools must not delete new navigation research sources.
        protected.update(row[0] for row in conn.execute('''SELECT DISTINCT news_id FROM news_navigation_job_v2
            WHERE status='succeeded' AND (json_array_length(raw_answer,'$.groups')>0
                OR json_array_length(raw_answer,'$.unknown')>0)'''))
        driver_negatives = negative_news_ids(conn, driver_object_ids=driver_object_ids,
            as_of=cutoff) if driver_object_ids else None
        candidate_rows = conn.execute(
            "SELECT s.first_seen_at,n.published_at FROM news_intake_state_v2 s "
            "JOIN news_policy_raw_v2 n USING(news_id) "
            "WHERE s.lifecycle_status='active' AND julianday(s.first_seen_at)<=julianday(?)",
            (oldest,),
        ).fetchall()
        candidates = sum(
            evidence_timestamp(row["first_seen_at"]) <= cutoff - timedelta(days=RETENTION_DAYS)
            and (not row["published_at"] or evidence_timestamp(row["published_at"], source_time=True) <= source_cutoff)
            for row in candidate_rows
        )
        rows = conn.execute(
            """
            SELECT s.news_id, s.first_seen_at, n.published_at FROM news_intake_state_v2 s
            JOIN news_policy_raw_v2 n USING(news_id)
            WHERE s.lifecycle_status='active'
              AND julianday(s.first_seen_at)<=julianday(?)
              AND NOT EXISTS (
                SELECT 1 FROM json_each(?) wanted
                LEFT JOIN news_object_match_v2 m ON m.news_id=s.news_id
                  AND m.target_type=json_extract(wanted.value,'$[0]')
                  AND m.target_id=json_extract(wanted.value,'$[1]')
                  AND m.processing_status='succeeded' AND m.match_result='no_relation'
                  AND julianday(m.decided_at)<=julianday(?)
                WHERE m.news_id IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM news_object_match_v2 m WHERE m.news_id=s.news_id
                  AND (m.processing_status<>'succeeded' OR m.match_result<>'no_relation'
                       OR m.relation_id IS NOT NULL)
              )
              AND NOT EXISTS (
                SELECT 1 FROM raw_evidence_v2 e
                WHERE json_extract(CASE WHEN json_valid(e.llm_extract_json)
                    THEN e.llm_extract_json ELSE '{}' END,'$.source_news_id')=s.news_id
              )
              AND NOT EXISTS (SELECT 1 FROM catalyst_event_v2 c WHERE c.news_id=s.news_id)
              AND NOT EXISTS (SELECT 1 FROM news_archive_index_v2 a WHERE a.news_id=s.news_id)
              AND NOT EXISTS (
                SELECT 1 FROM news_object_reading_v2 r
                WHERE r.news_id=s.news_id AND r.relation_level<>'unrelated'
              )
            ORDER BY s.news_id
            """,
            (oldest, required, cutoff.isoformat()),
        ).fetchall()
        ids = []
        for row in rows:
            if row['news_id'] in protected:
                continue
            if driver_negatives is not None and row['news_id'] not in driver_negatives:
                continue
            if evidence_timestamp(row["first_seen_at"]) > cutoff - timedelta(days=RETENTION_DAYS):
                continue
            if row["published_at"] and evidence_timestamp(row["published_at"], source_time=True) > source_cutoff:
                continue
            decisions = conn.execute(
                "SELECT decided_at FROM news_object_match_v2 WHERE news_id=?", (row["news_id"],),
            ).fetchall()
            if any(not decision[0] or evidence_timestamp(decision[0]) > cutoff for decision in decisions):
                continue
            ids.append(row["news_id"])
        for offset in range(0, len(ids), 500):
            batch = ids[offset:offset + 500]
            placeholders = ",".join("?" for _ in batch)
            conn.execute(f"DELETE FROM news_policy_raw_v2 WHERE news_id IN ({placeholders})", batch)
            conn.execute(
                f"UPDATE news_intake_state_v2 SET lifecycle_status='expired',expired_at=? "
                f"WHERE news_id IN ({placeholders})", [cutoff.isoformat(), *batch],
            )
        conn.commit()
        return {"expired_candidate_count": candidates, "expired_count": len(ids),
                "retained_due_to_gate_count": candidates - len(ids)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def finalize_news_intake_lifecycle(
    *,
    as_of: str,
    archive_root: Path | None = None,
    cutoff_at: str | None = None,
    source_cutoff_at: str | None = None,
    scopes: dict[str, list[dict[str, Any]]] | None = None,
    driver_object_ids: list[str] | None = None,
) -> dict[str, Any]:
    from app.news_policy.matching_queue import load_matching_scopes

    effective_date = _as_of_date(as_of)
    processing_cutoff, source_cutoff = evidence_cutoffs(effective_date, cutoff_at, source_cutoff_at)
    scopes = load_matching_scopes() if scopes is None else scopes
    init_db()
    conn = get_conn()
    driver_scope_error = None
    try:
        if driver_object_ids is None:
            try:
                driver_object_ids = load_required_driver_ids(conn)
            except ValueError as exc:
                driver_scope_error = str(exc)
                driver_object_ids = []
        else:
            driver_object_ids = list(driver_object_ids)
            try:
                required_driver_ids = load_required_driver_ids(conn)
                if len(driver_object_ids) != len(required_driver_ids) or set(driver_object_ids) != set(required_driver_ids):
                    driver_scope_error = 'complete_current_driver_scope_required'
            except ValueError as exc:
                driver_scope_error = str(exc)
        if not any(scopes.values()) and not driver_object_ids and not driver_scope_error:
            raise ValueError("News cleanup requires a nonempty current matching scope")
        for object_id in driver_object_ids:
            if not conn.execute('SELECT 1 FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone():
                raise ValueError('unregistered_driver_object: ' + object_id)
        active_news_ids = _active_relation_news_ids(conn)
        shared_ids = referenced_news_ids(conn, as_of=processing_cutoff)
        matched_ids = sorted(active_news_ids | shared_ids)
    finally:
        conn.close()

    archive_results: list[dict[str, Any]] = []
    archive_errors: list[str] = []
    for offset in range(0, len(matched_ids), 5000):
        batch = matched_ids[offset : offset + 5000]
        try:
            archive_results.append(
                archive_news_records(news_ids=batch, limit=len(batch), archive_root=archive_root)
            )
        except Exception as exc:
            archive_errors.append(str(exc))

    cleanup_errors: list[str] = []
    cleanup = {"expired_candidate_count": 0, "expired_count": 0, "retained_due_to_gate_count": 0}
    try:
        if driver_scope_error:
            raise ValueError(driver_scope_error)
        cleanup = _expire_unmatched_news(scopes=scopes, cutoff=processing_cutoff,
            source_cutoff=source_cutoff, driver_object_ids=driver_object_ids)
    except Exception as exc:
        cleanup_errors.append(str(exc))
    return {
        "status": "partial" if archive_errors or cleanup_errors else "succeeded",
        "as_of": effective_date.isoformat(),
        "cutoff_at": processing_cutoff.isoformat(),
        "source_cutoff_at": source_cutoff.isoformat(),
        "retention_days": RETENTION_DAYS,
        "matched_archived_count": sum(int(item.get("archived_count") or 0) for item in archive_results),
        "matched_article_count": len(matched_ids),
        "shared_article_count": len(shared_ids),
        "required_driver_count": len(driver_object_ids),
        "archive_error_count": len(archive_errors),
        **cleanup,
        "cleanup_error_count": len(cleanup_errors),
        "cleanup_status": "failed" if cleanup_errors else "succeeded",
        "cleanup_reason": "all_required_channels_negative_and_no_references",
        "errors": [*archive_errors, *cleanup_errors],
    }


__all__ = [
    "RETENTION_DAYS",
    "advance_news_source_checkpoint",
    "finalize_news_intake_lifecycle",
    "get_news_source_checkpoint",
    "list_recent_unmatched_news_records",
]
