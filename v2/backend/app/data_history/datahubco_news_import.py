from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from app.data_history.news import upsert_news_records
from app.data_history.news_lifecycle import advance_news_source_checkpoint, get_news_source_checkpoint
from app.data_sources.datahubco_news_client import DatahubcoNewsError
from app.data_sources.news_window import NewsWindowResult, read_news_window
from app.data_sources.tushare_relay_client import TushareRelayError


DATAHUBCO_NEWS_SOURCE_ID = "datahubco/news"
DEFAULT_PAGE_SIZE = 100
DEFAULT_MAX_PAGES_PER_DATE = 100
MAX_IMPORT_DAYS = 31


def _normalize_date(value: str) -> date:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    return date.fromisoformat(raw)


def _cutoff_datetime(value: str) -> datetime:
    raw = str(value).strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return parsed.astimezone(timezone.utc)


def _published_datetime(record: dict[str, Any]) -> datetime | None:
    value = next(
        (
            record.get(key)
            for key in ("published_at", "publish_time", "发布时间", "date", "日期")
            if record.get(key) not in (None, "")
        ),
        None,
    )
    if value is None:
        return None
    raw = str(value).strip().replace("Z", "+00:00").replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}T00:00:00"
    elif len(raw) == 10:
        raw = f"{raw}T00:00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"invalid published_at value: {raw!r}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
    return parsed.astimezone(timezone.utc)


def _within_cutoff(record: dict[str, Any], cutoff: datetime) -> bool:
    try:
        published = _published_datetime(record)
    except ValueError:
        return False
    return published is None or published <= cutoff


def _error_details(exc: Exception) -> dict[str, Any]:
    details: dict[str, Any] = {
        "type": exc.__class__.__name__,
        "message": str(exc),
    }
    if isinstance(exc, (DatahubcoNewsError, TushareRelayError)):
        details["kind"] = exc.kind
        if exc.retry_after is not None:
            details["retry_after"] = exc.retry_after
    return details


def _page_audit(
    *,
    target_date: str,
    page_number: int,
    cursor: str | None,
    result: NewsWindowResult,
) -> dict[str, Any]:
    return {
        "date": target_date,
        "page": page_number,
        "cursor": cursor,
        "request_id": result.source_request_id,
        "status": result.source_status,
        "row_count": len(result.records),
        "next_cursor": result.next_cursor,
        "truncated": result.truncated,
        "quality_flags": list(result.quality_flags),
        "excluded_future_count": result.excluded_future_count,
        "excluded_undated_count": result.excluded_undated_count,
    }


def import_datahubco_news(
    *,
    start_date: str,
    end_date: str | None = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages_per_date: int = DEFAULT_MAX_PAGES_PER_DATE,
    cutoff_at: str | None = None,
    source_id: str = DATAHUBCO_NEWS_SOURCE_ID,
) -> dict[str, Any]:
    """Import one source's bounded news pages into the existing V2 fact layer.

    The task deliberately selects one source and disables local-history reads.
    It stores facts only; the daily lifecycle stage archives after linkage.
    """

    start = _normalize_date(start_date)
    end = _normalize_date(end_date or start_date)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    requested_days = (end - start).days + 1
    if requested_days > MAX_IMPORT_DAYS:
        raise ValueError(f"news import cannot exceed {MAX_IMPORT_DAYS} calendar days")

    safe_page_size = max(1, min(int(page_size), 100))
    safe_max_pages = max(1, min(int(max_pages_per_date), 200))
    all_records: list[dict[str, Any]] = []
    source_received_count = 0
    cutoff_excluded_count = 0
    cutoff_utc = _cutoff_datetime(cutoff_at) if cutoff_at else None
    page_audit: list[dict[str, Any]] = []
    day_audit: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    current = start
    while current <= end:
        target = current.isoformat()
        cursor: str | None = None
        page_number = 0
        date_rows = 0
        date_cutoff_excluded = 0
        date_admitted = 0
        date_status = "empty"
        date_error: dict[str, Any] | None = None
        resolution_flags: list[str] = []

        while True:
            if page_number >= safe_max_pages:
                date_status = "partial"
                date_error = {
                    "type": "PaginationLimitExceeded",
                    "message": f"exceeded {safe_max_pages} pages for {target}",
                }
                errors.append({"date": target, "page": page_number, **date_error})
                break

            page_number += 1
            try:
                result = read_news_window(
                    target,
                    target,
                    source_id=source_id,
                    cursor=cursor,
                    page_size=safe_page_size,
                    prefer_history=False,
                )
            except Exception as exc:
                date_status = "failed"
                date_error = _error_details(exc)
                errors.append({"date": target, "page": page_number, **date_error})
                break

            page_audit.append(
                _page_audit(
                    target_date=target,
                    page_number=page_number,
                    cursor=cursor,
                    result=result,
                )
            )
            date_rows += len(result.records)
            source_received_count += len(result.records)
            page_records = result.records
            if cutoff_utc:
                page_records = [row for row in result.records if _within_cutoff(row, cutoff_utc)]
                excluded = len(result.records) - len(page_records)
                cutoff_excluded_count += excluded
                date_cutoff_excluded += excluded
            date_admitted += len(page_records)
            all_records.extend(page_records)

            if result.source_status in {"failed", "unsupported"}:
                date_status = result.source_status
                date_error = {
                    "type": "ProviderReadFailed",
                    "message": ",".join(result.quality_flags) or result.source_status,
                }
                errors.append({"date": target, "page": page_number, **date_error})
                break

            next_cursor = result.next_cursor
            if result.truncated and not next_cursor:
                date_status = "partial"
                date_error = {
                    "type": "PaginationCursorMissing",
                    "message": f"provider marked {target} page {page_number} truncated without a continuation cursor",
                }
                errors.append({"date": target, "page": page_number, **date_error})
                break

            if result.source_status == "partial" or next_cursor:
                date_status = "partial"
            elif cursor and date_status == "partial":
                date_status = "ready"
                resolution_flags.append("pagination_exhausted_empty_tail")
            elif date_rows:
                date_status = "ready"
            else:
                date_status = "empty"

            if not next_cursor:
                break
            if next_cursor == cursor:
                date_status = "failed"
                date_error = {
                    "type": "PaginationCursorStalled",
                    "message": f"cursor did not advance for {target}",
                }
                errors.append({"date": target, "page": page_number, **date_error})
                break
            cursor = next_cursor

        day_audit.append(
            {
                "date": target,
                "status": date_status,
                "pages": page_number,
                "row_count": date_rows,
                "admitted_count": date_admitted,
                "cutoff_excluded_count": date_cutoff_excluded,
                "error": date_error,
                "resolution_flags": resolution_flags,
            }
        )
        current += timedelta(days=1)

    # Provider pages can overlap. Keep the first normalized row for a stable
    # import summary; the database upsert remains the final idempotency guard.
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for row in all_records:
        identity = (
            str(row.get("title") or ""),
            str(row.get("published_at") or ""),
            str(row.get("url") or ""),
            str(row.get("source") or ""),
        )
        if identity in seen:
            continue
        seen.add(identity)
        deduped.append(row)

    write_result = upsert_news_records(
        deduped,
        source_id=source_id,
        data_version="news_source_import_v1",
        quality_status="passed",
    )
    normalization_skips = list(write_result.get("skipped") or [])
    errors.extend(
        {
            "type": "NewsNormalizationSkipped",
            "record_index": str(item.get("index") or ""),
            "message": str(item.get("reason") or "record normalization failed"),
        }
        for item in normalization_skips
    )
    archive_result: dict[str, Any] = {
        "status": "deferred_until_linkage",
        "selected_count": 0,
        "archived_count": 0,
    }

    failed_days = sum(1 for item in day_audit if item["status"] in {"failed", "unsupported"})
    partial_days = sum(1 for item in day_audit if item["status"] == "partial")
    if failed_days or partial_days:
        status = "partial" if source_received_count else "failed"
    elif normalization_skips:
        status = "partial"
    elif all_records:
        status = "succeeded"
    else:
        status = "empty"

    return {
        "status": status,
        "quality_status": "passed" if status == "succeeded" else status,
        "source_id": source_id,
        "requested_window": {"start_date": start.isoformat(), "end_date": end.isoformat()},
        "cutoff_at": cutoff_utc.isoformat() if cutoff_utc else None,
        "requested_days": requested_days,
        "page_size": safe_page_size,
        "max_pages_per_date": safe_max_pages,
        "day_audit": day_audit,
        "page_audit": page_audit,
        "errors": errors,
        "page_count": len(page_audit),
        "source_received_count": source_received_count,
        "cutoff_excluded_count": cutoff_excluded_count,
        "received_count": len(all_records),
        "deduped_count": len(deduped),
        "write": write_result,
        "archive": archive_result,
    }


def import_datahubco_news_incremental(
    *, cutoff_at: str | None = None, source_id: str = DATAHUBCO_NEWS_SOURCE_ID,
    on_news_ids: Callable[[list[str]], None] | None = None,
) -> dict[str, Any]:
    """Collect the target day only; historical gaps require a separate explicit import."""

    zone = ZoneInfo("Asia/Shanghai")
    cutoff = datetime.now(zone) if cutoff_at is None else datetime.fromisoformat(
        str(cutoff_at).strip().replace("Z", "+00:00")
    )
    if cutoff.tzinfo is None:
        cutoff = cutoff.replace(tzinfo=zone)
    cutoff_local = cutoff.astimezone(zone)
    normalized_cutoff = cutoff.astimezone(timezone.utc).isoformat()
    start_day = cutoff_local.date()
    day_start = datetime.combine(start_day, datetime.min.time(), tzinfo=zone).astimezone(timezone.utc)
    checkpoint = get_news_source_checkpoint(source_id)
    window_scope = {"collection_scope": "target_day_only", "deferred_history": None}
    if checkpoint:
        checkpoint_dt = datetime.fromisoformat(checkpoint.replace("Z", "+00:00"))
        if checkpoint_dt < day_start:
            window_scope["deferred_history"] = {
                "from_exclusive": checkpoint, "to_exclusive": day_start.isoformat(),
                "status": "not_collected",
            }
        if checkpoint_dt >= cutoff:
            return {
                **window_scope,
                "status": "empty", "quality_status": "passed",
                "quality_state": "already_collected", "source_id": source_id,
                "cutoff_at": normalized_cutoff, "checkpoint_before": checkpoint,
                "checkpoint_after": checkpoint, "checkpoint_advanced": False,
                "received_count": 0, "written_count": 0, "news_ids": [],
                "errors": [], "writes_performed": False,
            }
    end_day = cutoff_local.date()

    chunks: list[dict[str, Any]] = []
    current = start_day
    while current <= end_day:
        chunk_end = min(current + timedelta(days=MAX_IMPORT_DAYS - 1), end_day)
        result = import_datahubco_news(
            start_date=current.isoformat(),
            end_date=chunk_end.isoformat(),
            cutoff_at=normalized_cutoff,
            source_id=source_id,
        )
        chunks.append(result)
        if on_news_ids is not None:
            # Persist downstream ownership before this source can advance its watermark.
            on_news_ids(list(dict.fromkeys(result.get("write", {}).get("news_ids", []))))
        if str(result.get("status") or "") not in {"succeeded", "empty"}:
            has_any_rows = any(
                int(item.get("source_received_count") or 0)
                or int(item.get("write", {}).get("written_count") or 0)
                for item in chunks
            )
            return {
                **window_scope,
                "status": "partial" if has_any_rows else "failed",
                "quality_status": "partial",
                "source_id": source_id,
                "requested_window": {"start_date": start_day.isoformat(), "end_date": end_day.isoformat()},
                "cutoff_at": normalized_cutoff,
                "checkpoint_before": checkpoint,
                "checkpoint_advanced": False,
                "chunks": chunks,
                "written_count": sum(int(item.get("write", {}).get("written_count") or 0) for item in chunks),
                "received_count": sum(int(item.get("received_count") or 0) for item in chunks),
                "news_ids": list(dict.fromkeys(
                    news_id for item in chunks for news_id in item.get("write", {}).get("news_ids", [])
                )),
                "errors": [error for item in chunks for error in item.get("errors", [])],
            }
        current = chunk_end + timedelta(days=1)

    advanced_to = advance_news_source_checkpoint(source_id, normalized_cutoff)
    news_ids = list(dict.fromkeys(
        str(news_id)
        for item in chunks
        for news_id in (item.get("write", {}).get("news_ids") or [])
        if str(news_id).strip()
    ))
    written_count = sum(int(item.get("write", {}).get("written_count") or 0) for item in chunks)
    received_count = sum(int(item.get("received_count") or 0) for item in chunks)
    status = "succeeded" if received_count else "empty"
    return {
        **window_scope,
        "status": status,
        "quality_status": "passed",
        "quality_state": "passed" if received_count else "normal_empty",
        "source_id": source_id,
        "requested_window": {"start_date": start_day.isoformat(), "end_date": end_day.isoformat()},
        "cutoff_at": normalized_cutoff,
        "checkpoint_before": checkpoint,
        "checkpoint_after": advanced_to,
        "checkpoint_advanced": advanced_to == normalized_cutoff,
        "chunk_count": len(chunks),
        "page_count": sum(int(item.get("page_count") or 0) for item in chunks),
        "source_received_count": sum(int(item.get("source_received_count") or 0) for item in chunks),
        "cutoff_excluded_count": sum(int(item.get("cutoff_excluded_count") or 0) for item in chunks),
        "written_count": written_count,
        "received_count": received_count,
        "news_ids": news_ids,
        "day_audit": [day for item in chunks for day in item.get("day_audit", [])],
        "errors": [error for item in chunks for error in item.get("errors", [])],
        "archive": {"status": "deferred_until_linkage"},
    }
