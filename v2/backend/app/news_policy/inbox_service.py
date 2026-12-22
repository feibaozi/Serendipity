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
MAX_MANUAL_NAVIGATE_BATCH = 50


class ManualNavigateBusyError(RuntimeError):
    """Raised when another manual light-navigation run is already executing."""


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _load_navigation_index(conn: sqlite3.Connection) -> tuple[set[str], dict[str, int], dict[str, str]]:
    """Return (navigated_news_ids, hit_object_counts_by_news_id, failed_summary_by_news_id)."""
    navigated: set[str] = set()
    hit_counts: dict[str, int] = {}
    nav_succeeded: set[str] = set()
    failed_summaries: dict[str, str] = {}

    if _table_exists(conn, "news_navigation_job_v2"):
        for r in conn.execute(
            "SELECT news_id, status, attempts_json FROM news_navigation_job_v2 ORDER BY created_at DESC"
        ).fetchall():
            nid = str(r["news_id"])
            st = str(r["status"] or "")
            if st in {"succeeded", "complete"}:
                nav_succeeded.add(nid)
                navigated.add(nid)
            elif st == "failed" and nid not in nav_succeeded and nid not in failed_summaries:
                failed_summaries[nid] = _extract_failure_summary_from_attempts(r["attempts_json"]) or "navigation_failed"

    if _table_exists(conn, "news_navigation_pair_v2"):
        for r in conn.execute(
            "SELECT news_id, COUNT(DISTINCT object_id) AS cnt FROM news_navigation_pair_v2 GROUP BY news_id"
        ).fetchall():
            nid = str(r["news_id"])
            cnt = int(r["cnt"] or 0)
            if cnt > 0:
                nav_succeeded.add(nid)
                navigated.add(nid)
                failed_summaries.pop(nid, None)
                hit_counts[nid] = max(hit_counts.get(nid, 0), cnt)

    if _table_exists(conn, "news_event_profile_v2"):
        for r in conn.execute(
            "SELECT news_id, status, error FROM news_event_profile_v2 WHERE status = 'failed'"
        ).fetchall():
            nid = str(r["news_id"])
            if nid not in nav_succeeded:
                failed_summaries.setdefault(nid, str(r["error"] or "source_low_failed")[:240])

    if _table_exists(conn, "news_screening_run_v2"):
        for r in conn.execute(
            "SELECT news_id, status, result_json FROM news_screening_run_v2 WHERE status IN ('complete', 'no_entry')"
        ).fetchall():
            nid = str(r["news_id"])
            if nid not in failed_summaries:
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

    return navigated, hit_counts, failed_summaries


def list_news_inbox(
    conn: sqlite3.Connection,
    *,
    available_date: str | None = None,
    source_id: str | None = None,
    keyword: str | None = None,
    status: str = "all",
    bucket: str = "all",
    limit: int = 30,
    offset: int = 0,
    source_root: Any = None,
) -> dict[str, Any]:
    """Read-only paginated query of ingested news with ADR-14 time metadata, four-bucket triage, and failure diagnostics."""
    empty_buckets = {"all": 0, "direct": 0, "graph": 0, "macro": 0, "rest": 0}
    if not _table_exists(conn, "news_policy_raw_v2"):
        return {
            "items": [],
            "total": 0,
            "limit": limit,
            "offset": offset,
            "sources": [],
            "available_dates": [],
            "bucket_counts": empty_buckets,
            "degraded_security_links": False,
            "time_scope_notice": EOD_RESEARCH_NOTICE,
            "llm_calls": 0,
            "writes_performed": False,
        }

    from app.news_policy.qdc_triage import triage_inbox_records

    navigated_set, hit_counts, failed_summaries = _load_navigation_index(conn)
    rows = conn.execute(
        """
        SELECT news_id, title, summary, content, source_id, source, published_at, event_date, fetched_at, raw_json
        FROM news_policy_raw_v2
        ORDER BY COALESCE(NULLIF(event_date, ''), substr(COALESCE(published_at, fetched_at), 1, 10)) DESC,
                 fetched_at DESC
        LIMIT 2000
        """
    ).fetchall()

    kw = (keyword or "").strip().lower()
    req_date = (available_date or "").strip()[:10]
    req_source = (source_id or "").strip()
    req_status = (status if isinstance(status, str) else "all").strip().lower()
    req_bucket = (bucket if isinstance(bucket, str) else "all").strip().lower()

    all_sources: set[str] = set()
    all_dates: set[str] = set()
    pre_bucket_rows: list[dict[str, Any]] = []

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

        failure_summary = failed_summaries.get(nid)
        if failure_summary:
            nav_status = "failed"
        elif nid in navigated_set:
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

        pre_bucket_rows.append(
            {
                "news_id": nid,
                "title": title or nid,
                "summary": summary[:240],
                "content": str(r["content"] or ""),
                "raw_json": r["raw_json"],
                "source_id": src_id,
                "source": str(r["source"] or src_id),
                "published_at": pub_at,
                "available_date": avail_date,
                "event_date": evt_date,
                "fetched_at": str(r["fetched_at"] or ""),
                "intraday_usable": intraday_usable,
                "time_scope": "intraday_exact" if intraday_usable else "eod_research_only",
                "time_scope_notice": None if intraday_usable else EOD_RESEARCH_NOTICE,
                "nav_status": nav_status,
                "hit_object_count": hit_counts.get(nid, 0),
                "failure_summary": failure_summary,
            }
        )

    triage_map, degraded_links = triage_inbox_records(conn, pre_bucket_rows, source_root=source_root)
    bucket_counts: dict[str, int] = {"all": len(pre_bucket_rows), "direct": 0, "graph": 0, "macro": 0, "rest": 0}
    filtered: list[dict[str, Any]] = []

    for item in pre_bucket_rows:
        nid = item["news_id"]
        tinfo = triage_map.get(
            nid,
            {
                "bucket": "rest",
                "repost_count": 0,
                "direct_linked_stocks": [],
                "predicted_objects": [],
                "macro_tags": [],
            },
        )
        b = str(tinfo.get("bucket") or "rest")
        bucket_counts[b] = bucket_counts.get(b, 0) + 1
        if req_bucket != "all" and b != req_bucket:
            continue
        enriched = {k: v for k, v in item.items() if k not in {"content", "raw_json", "event_date"}}
        enriched.update(
            {
                "bucket": b,
                "repost_count": int(tinfo.get("repost_count") or 0),
                "direct_linked_stocks": tinfo.get("direct_linked_stocks") or [],
                "predicted_objects": tinfo.get("predicted_objects") or [],
                "macro_tags": tinfo.get("macro_tags") or [],
            }
        )
        filtered.append(enriched)

    total = len(filtered)
    page = filtered[offset : offset + limit]
    return {
        "items": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "sources": sorted(all_sources),
        "available_dates": sorted(all_dates, reverse=True)[:30],
        "bucket_counts": bucket_counts,
        "degraded_security_links": degraded_links,
        "time_scope_notice": EOD_RESEARCH_NOTICE,
        "llm_calls": 0,
        "writes_performed": False,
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
        navigated_set, _, _ = _load_navigation_index(conn)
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


def get_news_inbox_detail(
    conn: sqlite3.Connection,
    news_id: str,
    *,
    source_root: Any = None,
) -> dict[str, Any]:
    """Read-only 0-LLM aggregation for the right-side deep-read drawer (SOP 20 Package N1)."""
    nid = str(news_id or "").strip()
    if not nid or not _table_exists(conn, "news_policy_raw_v2"):
        raise LookupError(f"news_not_found:{nid}")

    row = conn.execute(
        """
        SELECT news_id, title, summary, content, url, source_id, source,
               published_at, event_date, fetched_at, raw_json
        FROM news_policy_raw_v2
        WHERE news_id = ?
        """,
        (nid,),
    ).fetchone()
    if row is None:
        raise LookupError(f"news_not_found:{nid}")

    pub_at = str(row["published_at"] or "").strip() or None
    evt_date = str(row["event_date"] or "").strip()[:10] or None
    qdc_meta = news_qdc_time_metadata(conn, nid)
    if qdc_meta is not None:
        avail_date = str(qdc_meta.get("available_date") or "").strip()[:10] or evt_date
        intraday_usable = bool(qdc_meta.get("intraday_usable"))
    else:
        avail_date = evt_date or (pub_at[:10] if pub_at and len(pub_at) >= 10 else None)
        intraday_usable = bool(pub_at and ("T" in pub_at or " " in pub_at) and ("+" in pub_at or "Z" in pub_at))

    raw_meta: dict[str, Any] = {}
    if row["raw_json"]:
        try:
            parsed = json.loads(str(row["raw_json"]))
            if isinstance(parsed, dict):
                raw_meta = parsed
        except (ValueError, TypeError):
            pass

    from app.news_policy.projections import _item_edge_roles, _load_latest_edge_roles
    from app.news_policy.qdc_triage import triage_inbox_records

    triage_map, degraded_links = triage_inbox_records(
        conn,
        [
            {
                "news_id": nid,
                "title": str(row["title"] or ""),
                "summary": str(row["summary"] or ""),
                "content": str(row["content"] or ""),
                "raw_json": row["raw_json"],
                "available_date": avail_date,
                "event_date": evt_date,
            }
        ],
        source_root=source_root,
    )
    triage_info = triage_map.get(
        nid,
        {
            "bucket": "rest",
            "repost_count": 0,
            "direct_linked_stocks": [],
            "predicted_objects": [],
            "macro_tags": [],
        },
    )

    ckpt = inspect_news_checkpoint(conn, nid)
    if ckpt["has_failure"]:
        nav_status = "failed"
    elif ckpt["is_complete"]:
        nav_status = "navigated"
    elif not avail_date and not pub_at:
        nav_status = "blocked"
    else:
        nav_status = "pending"

    # Frozen light-navigation groups + rev=4 edge roles
    names: dict[str, str] = {}
    if _table_exists(conn, "standard_object_v2"):
        names = {
            str(r["object_id"]): str(r["name"])
            for r in conn.execute("SELECT object_id, name FROM standard_object_v2").fetchall()
        }

    edges_by_object, edges_by_pair = _load_latest_edge_roles(conn)
    nav_groups: list[dict[str, Any]] = []
    nav_unknown: list[dict[str, str]] = []
    nav_excluded_count = 0
    nav_job_ids: list[str] = []

    if _table_exists(conn, "news_navigation_job_v2"):
        job_rows = conn.execute(
            """
            SELECT job_id, raw_answer, bindings_json, decided_at, status
            FROM news_navigation_job_v2
            WHERE news_id = ? AND status = 'succeeded'
            ORDER BY decided_at DESC, created_at DESC
            """,
            (nid,),
        ).fetchall()
        seen_group_keys: set[str] = set()
        seen_unknown_oids: set[str] = set()
        for jr in job_rows:
            nav_job_ids.append(str(jr["job_id"]))
            try:
                ans = json.loads(str(jr["raw_answer"] or "{}"))
                bindings = json.loads(str(jr["bindings_json"] or "{}"))
            except (ValueError, TypeError):
                continue
            for g in (ans.get("groups") or []):
                if not isinstance(g, dict):
                    continue
                oids = [
                    str(bindings[lbl]["object_id"])
                    for lbl in (g.get("objects") or [])
                    if isinstance(bindings.get(lbl), dict) and bindings[lbl].get("object_id")
                ]
                if not oids:
                    continue
                gkey = f"{g.get('direction')}|{g.get('path')}|{','.join(sorted(oids))}"
                if gkey in seen_group_keys:
                    continue
                seen_group_keys.add(gkey)
                # Collect rev=4 edge roles among objects in this group or incident to them
                group_edges: list[dict[str, Any]] = []
                seen_eids: set[str] = set()
                fake_item = {"groups": [{"objects": oids}]}
                for oid in oids:
                    for edge in _item_edge_roles(oid, fake_item, edges_by_object, edges_by_pair):
                        eid = str(edge.get("edge_id") or "")
                        if eid and eid not in seen_eids:
                            seen_eids.add(eid)
                            group_edges.append(edge)
                nav_groups.append(
                    {
                        "direction": str(g.get("direction") or "uncertain"),
                        "path": str(g.get("path") or ""),
                        "condition": str(g.get("condition") or ""),
                        "objects": [
                            {"object_id": oid, "object_name": names.get(oid, oid)}
                            for oid in oids
                        ],
                        "edge_roles": group_edges,
                    }
                )
            for lbl in (ans.get("unknown") or []):
                oid = (bindings.get(lbl) or {}).get("object_id") if isinstance(bindings.get(lbl), dict) else None
                if oid and str(oid) not in seen_unknown_oids:
                    seen_unknown_oids.add(str(oid))
                    nav_unknown.append({"object_id": str(oid), "object_name": names.get(str(oid), str(oid))})
            nav_excluded_count += len(ans.get("excluded") or [])

    # Shared macro driver explanations
    shared_list: list[dict[str, Any]] = []
    if _table_exists(conn, "market_driver_reading_v2"):
        for mr in conn.execute(
            """
            SELECT reading_id, driver_object_id, driver_key, answer_json, input_json, decided_at
            FROM market_driver_reading_v2
            WHERE news_id = ? AND status = 'succeeded'
            ORDER BY decided_at DESC
            """,
            (nid,),
        ).fetchall():
            try:
                ans = json.loads(str(mr["answer_json"] or "{}"))
                pkt = json.loads(str(mr["input_json"] or "{}"))
            except (ValueError, TypeError):
                continue
            driver_name = (((pkt.get("driver") or {}).get("profile") or {}).get("object") or {}).get("name") or mr["driver_key"]
            for idx, imp in enumerate(ans.get("impacts") or []):
                if isinstance(imp, dict):
                    shared_list.append(
                        {
                            "impact_id": f"{mr['reading_id']}:{idx}",
                            "driver_object_id": str(mr["driver_object_id"]),
                            "driver_key": str(mr["driver_key"]),
                            "driver_name": str(driver_name),
                            "markets": imp.get("markets") or [],
                            "direction": imp.get("direction"),
                            "channel": imp.get("channel") or imp.get("mechanism") or "",
                            "summary": imp.get("summary") or imp.get("explanation") or "",
                            "limitations": ans.get("limitations") or [],
                        }
                    )

    # Existing on-demand research answers
    research_answers: list[dict[str, Any]] = []
    if _table_exists(conn, "news_navigation_research_v2"):
        for rr in conn.execute(
            """
            SELECT research_id, object_id, input_json, status, answer, attempts_json, decided_at
            FROM news_navigation_research_v2
            WHERE news_id = ? AND status = 'succeeded'
            ORDER BY decided_at ASC, research_id ASC
            """,
            (nid,),
        ).fetchall():
            try:
                inp = json.loads(str(rr["input_json"] or "{}"))
                atts = json.loads(str(rr["attempts_json"] or "[]"))
            except (ValueError, TypeError):
                inp, atts = {}, []
            execution = next((a for a in reversed(atts) if isinstance(a, dict) and a.get("model")), {})
            oid = str(rr["object_id"] or "")
            research_answers.append(
                {
                    "research_id": str(rr["research_id"]),
                    "object_id": oid,
                    "object_name": names.get(oid, oid),
                    "question": str(inp.get("question") or ""),
                    "parent_id": inp.get("parent_id"),
                    "route": inp.get("route"),
                    "model": execution.get("model"),
                    "answer": str(rr["answer"] or ""),
                    "decided_at": rr["decided_at"],
                }
            )

    return {
        "news": {
            "news_id": nid,
            "title": str(row["title"] or "") or nid,
            "summary": str(row["summary"] or ""),
            "content": str(row["content"] or ""),
            "url": row["url"],
            "source_id": str(row["source_id"] or ""),
            "source": str(row["source"] or row["source_id"] or ""),
            "published_at": pub_at,
            "available_date": avail_date,
            "fetched_at": str(row["fetched_at"] or ""),
            "intraday_usable": intraday_usable,
            "time_scope": "intraday_exact" if intraday_usable else "eod_research_only",
            "time_scope_notice": None if intraday_usable else EOD_RESEARCH_NOTICE,
            "is_repost": bool(raw_meta.get("is_repost")),
            "origin_news_id": raw_meta.get("origin_news_id"),
            "repost_count": int(triage_info.get("repost_count") or 0),
        },
        "triage": {
            "bucket": str(triage_info.get("bucket") or "rest"),
            "direct_linked_stocks": triage_info.get("direct_linked_stocks") or [],
            "predicted_objects": triage_info.get("predicted_objects") or [],
            "macro_tags": triage_info.get("macro_tags") or [],
            "degraded_security_links": degraded_links,
        },
        "checkpoint": {
            **ckpt,
            "nav_status": nav_status,
        },
        "navigation": {
            "job_ids": nav_job_ids,
            "groups": nav_groups,
            "unknown": nav_unknown,
            "excluded_count": nav_excluded_count,
        },
        "shared_impacts": shared_list,
        "research_answers": research_answers,
        "llm_calls": 0,
        "writes_performed": False,
    }
