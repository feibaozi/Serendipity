"""News Intelligence Inbox (read-only) and controlled manual EOD light-navigation trigger (SOP 11 Package P3).

Invariants:
- Zero writes on GET /inbox.
- Manual trigger enforces confirm_paid_llm=True (else 403), 1..5 news_ids (else 422),
  mode='eod_research' only (intraday_strict=True remains hard-blocked with 0 leakage),
  idempotent reuse (already-navigated items incur 0 new LLM calls), and process-level mutex.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from threading import Lock
from typing import Any, Callable

from app.platform_data.news_import import EOD_RESEARCH_NOTICE, news_qdc_time_metadata

_manual_nav_lock = Lock()
MAX_MANUAL_NAVIGATE_BATCH = 5


class ManualNavigateBusyError(RuntimeError):
    """Raised when another manual light-navigation run is already executing."""


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _load_navigation_index(conn: sqlite3.Connection) -> tuple[set[str], dict[str, int]]:
    """Return (navigated_news_ids, hit_object_counts_by_news_id) safely across core/legacy schemas."""
    navigated: set[str] = set()
    hit_counts: dict[str, int] = {}

    if _table_exists(conn, "news_screening_run_v2"):
        for r in conn.execute(
            "SELECT news_id, status, result_json FROM news_screening_run_v2 WHERE status IN ('complete', 'no_entry')"
        ).fetchall():
            nid = str(r["news_id"])
            navigated.add(nid)
            if r["result_json"]:
                try:
                    parsed = json.loads(str(r["result_json"]))
                    if isinstance(parsed, dict):
                        related = parsed.get("related_objects") or parsed.get("objects") or []
                        if isinstance(related, list):
                            hit_counts[nid] = max(hit_counts.get(nid, 0), len(related))
                except (json.JSONDecodeError, TypeError):
                    pass

    if _table_exists(conn, "news_navigation_job_v2"):
        for r in conn.execute(
            "SELECT DISTINCT news_id FROM news_navigation_job_v2 WHERE status IN ('succeeded', 'complete')"
        ).fetchall():
            navigated.add(str(r["news_id"]))

    if _table_exists(conn, "news_navigation_pair_v2"):
        for r in conn.execute(
            "SELECT news_id, COUNT(DISTINCT object_id) AS cnt FROM news_navigation_pair_v2 GROUP BY news_id"
        ).fetchall():
            nid = str(r["news_id"])
            cnt = int(r["cnt"] or 0)
            if cnt > 0:
                navigated.add(nid)
                hit_counts[nid] = max(hit_counts.get(nid, 0), cnt)

    return navigated, hit_counts


def list_news_inbox(
    conn: sqlite3.Connection,
    *,
    available_date: str | None = None,
    source_id: str | None = None,
    keyword: str | None = None,
    status: str = "all",
    limit: int = 30,
    offset: int = 0,
) -> dict[str, Any]:
    """Read-only paginated query of ingested news with ADR-14 time metadata and navigation status."""
    if not _table_exists(conn, "news_policy_raw_v2"):
        return {
            "items": [],
            "total": 0,
            "limit": limit,
            "offset": offset,
            "sources": [],
            "available_dates": [],
            "time_scope_notice": EOD_RESEARCH_NOTICE,
        }

    navigated_set, hit_counts = _load_navigation_index(conn)
    rows = conn.execute(
        """
        SELECT news_id, title, summary, source_id, source, published_at, event_date, fetched_at
        FROM news_policy_raw_v2
        ORDER BY COALESCE(NULLIF(event_date, ''), substr(COALESCE(published_at, fetched_at), 1, 10)) DESC,
                 fetched_at DESC
        LIMIT 2000
        """
    ).fetchall()

    kw = (keyword or "").strip().lower()
    req_date = (available_date or "").strip()[:10]
    req_source = (source_id or "").strip()
    req_status = (status or "all").strip().lower()

    all_sources: set[str] = set()
    all_dates: set[str] = set()
    filtered: list[dict[str, Any]] = []

    for r in rows:
        nid = str(r["news_id"])
        src_id = str(r["source_id"] or "")
        pub_at = str(r["published_at"] or "").strip() or None
        evt_date = str(r["event_date"] or "").strip()[:10] or None

        qdc_meta = news_qdc_time_metadata(conn, nid)
        if qdc_meta is not None:
            avail_date = str(qdc_meta.get("available_date") or "").strip()[:10] or evt_date
            intraday_usable = bool(qdc_meta.get("intraday_usable"))
        else:
            avail_date = evt_date or (pub_at[:10] if pub_at and len(pub_at) >= 10 else None)
            intraday_usable = bool(pub_at and ("T" in pub_at or " " in pub_at) and ("+" in pub_at or "Z" in pub_at))

        if src_id:
            all_sources.add(src_id)
        if avail_date:
            all_dates.add(avail_date)

        if nid in navigated_set:
            nav_status = "navigated"
        elif not avail_date and not pub_at:
            nav_status = "blocked"
        else:
            nav_status = "pending"

        if req_date and avail_date != req_date:
            continue
        if req_source and src_id != req_source:
            continue
        if req_status != "all" and nav_status != req_status:
            continue
        title = str(r["title"] or "")
        summary = str(r["summary"] or "")
        if kw and kw not in title.lower() and kw not in summary.lower() and kw not in nid.lower():
            continue

        filtered.append(
            {
                "news_id": nid,
                "title": title or nid,
                "summary": summary[:240],
                "source_id": src_id,
                "source": str(r["source"] or src_id),
                "published_at": pub_at,
                "available_date": avail_date,
                "fetched_at": str(r["fetched_at"] or ""),
                "intraday_usable": intraday_usable,
                "time_scope": "intraday_exact" if intraday_usable else "eod_research_only",
                "time_scope_notice": None if intraday_usable else EOD_RESEARCH_NOTICE,
                "nav_status": nav_status,
                "hit_object_count": hit_counts.get(nid, 0),
            }
        )

    total = len(filtered)
    page = filtered[offset : offset + limit]
    return {
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "sources": sorted(all_sources),
        "available_dates": sorted(all_dates, reverse=True)[:30],
        "time_scope_notice": EOD_RESEARCH_NOTICE,
    }


def _default_eod_executor(
    conn: sqlite3.Connection,
    eligible_ids: list[str],
    *,
    mode: str,
) -> dict[str, Any]:
    """Invoke the existing daily news light-navigation pipeline strictly in mode='eod_research'."""
    from app.db.connection import get_project_root
    from app.news_policy.daily import run_daily_news
    from app.news_policy.executors import default_executors

    archive_root = get_project_root() / "data" / "news_archive"
    executors = default_executors(conn)
    report = run_daily_news(
        conn,
        source_cutoff=datetime.now(timezone.utc),
        archive_root=archive_root,
        executors=executors,
        tagger=None,
        news_ids=eligible_ids,
        mode=mode,
        intraday_strict=False,
    )
    return {
        "report": report,
        "llm_calls": int(report.get("selected_count") or len(eligible_ids)),
    }


def manual_navigate_news(
    conn: sqlite3.Connection,
    *,
    news_ids: list[str],
    mode: str = "eod_research",
    confirm_paid_llm: bool = False,
    executor_runner: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Trigger EOD light-navigation for 1..5 user-selected news items with strict cost & time guards."""
    if confirm_paid_llm is not True:
        raise PermissionError("Explicit confirm_paid_llm=true is required before triggering paid LLM navigation")
    if mode != "eod_research":
        raise ValueError("Manual selective navigation only supports mode='eod_research'")

    unique_ids: list[str] = []
    for raw in news_ids or []:
        cleaned = str(raw or "").strip()
        if cleaned and cleaned not in unique_ids:
            unique_ids.append(cleaned)

    if not unique_ids or len(unique_ids) > MAX_MANUAL_NAVIGATE_BATCH:
        raise ValueError(f"news_ids must contain between 1 and {MAX_MANUAL_NAVIGATE_BATCH} items")

    if not _manual_nav_lock.acquire(blocking=False):
        raise ManualNavigateBusyError("Another manual light-navigation batch is currently running")

    try:
        navigated_set, _ = _load_navigation_index(conn)
        eligible: list[str] = []
        reused: list[str] = []
        skipped: list[dict[str, str]] = []

        for nid in unique_ids:
            row = conn.execute(
                "SELECT news_id, published_at, event_date FROM news_policy_raw_v2 WHERE news_id = ?",
                (nid,),
            ).fetchone()
            if row is None:
                skipped.append({"news_id": nid, "reason": "not_found"})
                continue
            if nid in navigated_set:
                reused.append(nid)
                continue
            qdc_meta = news_qdc_time_metadata(conn, nid)
            avail = (
                (qdc_meta or {}).get("available_date")
                or str(row["event_date"] or "").strip()[:10]
                or (str(row["published_at"] or "").strip()[:10] or None)
            )
            if not avail:
                skipped.append({"news_id": nid, "reason": "missing_available_date"})
                continue
            eligible.append(nid)

        llm_calls = 0
        report: dict[str, Any] | None = None
        if eligible:
            runner = executor_runner or _default_eod_executor
            out = runner(conn, eligible, mode="eod_research")
            llm_calls = int(out.get("llm_calls") or 0)
            report = out.get("report")

        return {
            "mode": "eod_research",
            "intraday_usable": False,
            "time_scope_notice": EOD_RESEARCH_NOTICE,
            "requested_count": len(unique_ids),
            "executed_ids": eligible,
            "reused_ids": reused,
            "skipped": skipped,
            "llm_calls": llm_calls,
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "report": report,
        }
    finally:
        _manual_nav_lock.release()


def _extract_failure_summary_from_attempts(attempts_json: str | None) -> str | None:
    if not attempts_json:
        return None
    try:
        parsed = json.loads(str(attempts_json))
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, list):
        return None
    for entry in reversed(parsed):
        if isinstance(entry, dict):
            err = entry.get("error") or entry.get("error_type")
            if err:
                return str(err)[:240]
    return None


def inspect_news_checkpoint(conn: sqlite3.Connection, news_id: str) -> dict[str, Any]:
    """Read-only inspection of source_low, screening, and navigation checkpoint stages."""
    source_low_succeeded = False
    source_low_failed = False
    source_error: str | None = None
    if _table_exists(conn, "news_event_profile_v2"):
        row = conn.execute(
            "SELECT status, error FROM news_event_profile_v2 WHERE news_id = ?",
            (news_id,),
        ).fetchone()
        if row is not None:
            st = str(row["status"] or "")
            source_low_succeeded = st == "succeeded"
            source_low_failed = st == "failed"
            if source_low_failed and row["error"]:
                source_error = str(row["error"])[:240]

    screening_complete = False
    screening_no_entry = False
    screening_pending = False
    if _table_exists(conn, "news_screening_run_v2"):
        rows = conn.execute(
            "SELECT status FROM news_screening_run_v2 WHERE news_id = ? ORDER BY updated_at DESC",
            (news_id,),
        ).fetchall()
        statuses = [str(r["status"] or "") for r in rows]
        if any(s in {"complete", "no_entry"} for s in statuses):
            screening_complete = True
            screening_no_entry = any(s == "no_entry" for s in statuses) and not any(s == "complete" for s in statuses)
        elif any(s == "pending" for s in statuses):
            screening_pending = True

    navigation_succeeded = False
    navigation_failed = False
    nav_error: str | None = None
    if _table_exists(conn, "news_navigation_job_v2"):
        rows = conn.execute(
            "SELECT status, attempts_json FROM news_navigation_job_v2 WHERE news_id = ? ORDER BY created_at DESC",
            (news_id,),
        ).fetchall()
        for r in rows:
            st = str(r["status"] or "")
            if st in {"succeeded", "complete"}:
                navigation_succeeded = True
                break
        if not navigation_succeeded:
            for r in rows:
                if str(r["status"] or "") == "failed":
                    navigation_failed = True
                    nav_error = _extract_failure_summary_from_attempts(r["attempts_json"]) or "navigation_failed"
                    break

    if not navigation_succeeded and _table_exists(conn, "news_navigation_pair_v2"):
        pair_row = conn.execute(
            "SELECT 1 FROM news_navigation_pair_v2 WHERE news_id = ? LIMIT 1",
            (news_id,),
        ).fetchone()
        if pair_row is not None:
            navigation_succeeded = True
            navigation_failed = False

    has_failure = bool(source_low_failed or navigation_failed or screening_pending)
    is_complete = bool(
        (navigation_succeeded or screening_no_entry or (screening_complete and not has_failure))
        and not source_low_failed
        and not navigation_failed
    )
    failure_summary = nav_error or source_error or ("screening_pending" if screening_pending else None)
    return {
        "source_low_succeeded": source_low_succeeded,
        "source_low_failed": source_low_failed,
        "screening_complete": screening_complete,
        "screening_pending": screening_pending,
        "navigation_succeeded": navigation_succeeded,
        "navigation_failed": navigation_failed,
        "has_failure": has_failure,
        "is_complete": is_complete,
        "failure_summary": failure_summary,
    }


def retry_failed_news(
    conn: sqlite3.Connection,
    *,
    news_id: str,
    confirm_paid_llm: bool = False,
    mode: str = "eod_research",
    executor_runner: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Checkpoint retry for a single failed/incomplete news item, reusing completed stages."""
    if confirm_paid_llm is not True:
        raise PermissionError("Explicit confirm_paid_llm=true is required before retrying failed LLM navigation")
    if mode != "eod_research":
        raise ValueError("Failed-task retry only supports mode='eod_research'")

    nid = str(news_id or "").strip()
    if not nid:
        raise ValueError("news_id is required")

    if not _manual_nav_lock.acquire(blocking=False):
        raise ManualNavigateBusyError("Another manual light-navigation or retry batch is currently running")

    try:
        row = conn.execute(
            "SELECT news_id, published_at, event_date FROM news_policy_raw_v2 WHERE news_id = ?",
            (nid,),
        ).fetchone()
        if row is None:
            raise LookupError(f"news_not_found:{nid}")

        ckpt = inspect_news_checkpoint(conn, nid)
        reused_stages: list[str] = []
        if ckpt["source_low_succeeded"]:
            reused_stages.append("source_low")
        if ckpt["screening_complete"]:
            reused_stages.append("screening")
        if ckpt["navigation_succeeded"]:
            reused_stages.append("navigation")

        if ckpt["is_complete"]:
            return {
                "news_id": nid,
                "mode": "eod_research",
                "intraday_usable": False,
                "time_scope_notice": EOD_RESEARCH_NOTICE,
                "reused": True,
                "retried": False,
                "reused_stages": reused_stages,
                "retried_stages": [],
                "llm_calls": 0,
                "executed_at": datetime.now(timezone.utc).isoformat(),
                "report": None,
            }

        qdc_meta = news_qdc_time_metadata(conn, nid)
        avail = (
            (qdc_meta or {}).get("available_date")
            or str(row["event_date"] or "").strip()[:10]
            or (str(row["published_at"] or "").strip()[:10] or None)
        )
        if not avail:
            raise ValueError("missing_available_date")

        retried_stages: list[str] = []
        if not ckpt["source_low_succeeded"]:
            retried_stages.append("source_low")
        if not ckpt["screening_complete"]:
            retried_stages.append("screening")
        if not ckpt["navigation_succeeded"]:
            retried_stages.append("navigation")

        runner = executor_runner or _default_eod_executor
        out = runner(conn, [nid], mode="eod_research")
        return {
            "news_id": nid,
            "mode": "eod_research",
            "intraday_usable": False,
            "time_scope_notice": EOD_RESEARCH_NOTICE,
            "reused": False,
            "retried": True,
            "reused_stages": reused_stages,
            "retried_stages": retried_stages,
            "llm_calls": int(out.get("llm_calls") or 0),
            "executed_at": datetime.now(timezone.utc).isoformat(),
            "report": out.get("report"),
        }
    finally:
        _manual_nav_lock.release()
