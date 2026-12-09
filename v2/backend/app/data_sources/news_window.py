from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.data_history.news import list_news_records
from app.data_sources.router import read_category, read_source


MAX_NEWS_WINDOW_DAYS = 31


@dataclass(frozen=True)
class NewsWindowResult:
    records: list[dict[str, Any]]
    next_cursor: str | None
    requested_window: dict[str, str]
    returned_window: dict[str, str] | None
    source_status: str
    page_count: int
    truncated: bool
    source_request_id: str
    source_id: str | None = None
    quality_flags: list[str] = field(default_factory=list)
    excluded_future_count: int = 0
    excluded_undated_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _date_value(value: Any) -> str | None:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    if len(raw) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    return None


def _normalize_window(start_date: str, end_date: str | None) -> tuple[str, str]:
    start = _date_value(start_date)
    end = _date_value(end_date) or start
    if not start or not end:
        raise ValueError("start_date and end_date must be YYYY-MM-DD or YYYYMMDD")
    start_value = date.fromisoformat(start)
    end_value = date.fromisoformat(end)
    if start_value > end_value:
        raise ValueError("start_date must be earlier than or equal to end_date")
    if (end_value - start_value).days + 1 > MAX_NEWS_WINDOW_DAYS:
        raise ValueError(f"news window cannot exceed {MAX_NEWS_WINDOW_DAYS} calendar days")
    return start, end


def _offset_from_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    raw = str(cursor).strip()
    match = re.fullmatch(r"(?:offset:|source:.+\|offset:)(\d+)", raw)
    if not match:
        if re.fullmatch(r"source:.+\|token:.+", raw):
            return 0
        raise ValueError("cursor must use offset:<integer> or source:<id>|offset:<integer>")
    return int(match.group(1))


def _cursor_source(cursor: str | None) -> str | None:
    raw = str(cursor or "").strip()
    match = re.fullmatch(r"source:(.+)\|(?:offset:\d+|token:.+)", raw)
    return match.group(1) if match else None


def _row_date(row: dict[str, Any]) -> str | None:
    return _date_value(
        row.get("published_at")
        or row.get("publish_time")
        or row.get("发布时间")
        or row.get("date")
        or row.get("日期")
        or row.get("first_seen_at")
        or row.get("fetched_at")
    )


def _returned_window(records: list[dict[str, Any]]) -> dict[str, str] | None:
    dates = [value for value in (_row_date(row) for row in records) if value]
    if not dates:
        return None
    return {"start_date": min(dates), "end_date": max(dates)}


def _request_id(
    *, start_date: str, end_date: str, source_id: str | None, cursor: str | None, page_size: int, symbol: str | None
) -> str:
    payload = json.dumps(
        {
            "start_date": start_date,
            "end_date": end_date,
            "source_id": source_id,
            "cursor": cursor,
            "page_size": page_size,
            "symbol": symbol,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "nw_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def _result(
    *,
    records: list[dict[str, Any]],
    start_date: str,
    end_date: str,
    source_status: str,
    source_request_id: str,
    source_id: str | None,
    next_cursor: str | None = None,
    truncated: bool = False,
    quality_flags: list[str] | None = None,
    excluded_future_count: int = 0,
    excluded_undated_count: int = 0,
) -> NewsWindowResult:
    return NewsWindowResult(
        records=records,
        next_cursor=next_cursor,
        requested_window={"start_date": start_date, "end_date": end_date},
        returned_window=_returned_window(records),
        source_status=source_status,
        page_count=1,
        truncated=truncated,
        source_request_id=source_request_id,
        source_id=source_id,
        quality_flags=sorted(set(quality_flags or [])),
        excluded_future_count=excluded_future_count,
        excluded_undated_count=excluded_undated_count,
    )


def read_news_window(
    start_date: str,
    end_date: str | None = None,
    *,
    source_id: str | None = None,
    cursor: str | None = None,
    page_size: int = 100,
    prefer_history: bool = True,
    symbol: str | None = None,
) -> NewsWindowResult:
    """Read a bounded, date-safe news window.

    Local normalized facts are authoritative when present. Only an empty local
    window falls through to a provider. Visibility uses publication/first-seen
    time; event_date remains descriptive and cannot create historical availability.
    """

    start, end = _normalize_window(start_date, end_date)
    safe_page_size = max(1, min(int(page_size), 500))
    offset = _offset_from_cursor(cursor)
    request_id = _request_id(
        start_date=start,
        end_date=end,
        source_id=source_id,
        cursor=cursor,
        page_size=safe_page_size,
        symbol=symbol,
    )

    cursor_source = _cursor_source(cursor)
    if prefer_history and not cursor_source:
        local_rows = list_news_records(
            stock_code=symbol,
            available_start_date=start,
            available_end_date=end,
            source_id=source_id,
            limit=safe_page_size + 1,
            offset=offset,
        )
        if local_rows or offset:
            page = local_rows[:safe_page_size]
            has_more = len(local_rows) > safe_page_size
            return _result(
                records=page,
                start_date=start,
                end_date=end,
                source_status="ready" if page else "empty",
                source_request_id=request_id,
                source_id=source_id or "local/news_policy_raw_v2",
                next_cursor=f"offset:{offset + safe_page_size}" if has_more else None,
                truncated=has_more,
                quality_flags=["historical_local"],
            )

    kwargs: dict[str, Any] = {
        "symbol": symbol,
        "start_date": start,
        "end_date": end,
        "limit": safe_page_size,
        "cursor": cursor,
    }
    request_source = source_id or cursor_source
    routed = read_source(request_source, "news_policy", **kwargs) if request_source else read_category("news_policy", **kwargs)
    data = routed.get("data") or {}
    raw_records = [row for row in (data.get("records") or []) if isinstance(row, dict)]
    selected: list[dict[str, Any]] = []
    quality_flags = list(data.get("quality_flags") or [])
    undated_count = 0
    out_of_window_count = 0
    future_count = 0
    for row in raw_records:
        if not any(str(row.get(field) or "").strip() for field in (
            "published_at", "publish_time", "发布时间", "date", "日期", "first_seen_at", "fetched_at"
        )):
            row["first_seen_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
        row_date = _row_date(row)
        if not row_date:
            undated_count += 1
            continue
        if row_date < start or row_date > end:
            out_of_window_count += 1
            if row_date > end:
                future_count += 1
            continue
        selected.append(row)
    if undated_count:
        quality_flags.append("undated_excluded")
    if out_of_window_count:
        quality_flags.append("out_of_window_excluded")
    if not routed.get("ok"):
        attempted = data.get("attempted_sources") or []
        if any(item.get("status") == "skipped" for item in attempted if isinstance(item, dict)):
            status = "unsupported"
        elif any(item.get("error") == "empty_result" for item in attempted if isinstance(item, dict)):
            status = "empty"
        elif "returned no records" in str(routed.get("error") or "").lower():
            status = "empty"
        else:
            status = "failed"
        quality_flags.append("source_empty" if status == "empty" else f"source_{status}")
        return _result(
            records=[],
            start_date=start,
            end_date=end,
            source_status=status,
            source_request_id=request_id,
            source_id=source_id,
            quality_flags=quality_flags,
            excluded_future_count=future_count,
            excluded_undated_count=undated_count,
        )
    next_cursor = data.get("next_cursor")
    truncated = bool(data.get("truncated") or next_cursor)
    returned_count = int(data.get("returned_count") or len(raw_records))
    if not next_cursor and (data.get("truncated") or returned_count >= safe_page_size):
        truncated = True
        quality_flags.append("provider_pagination_unavailable")
    if not selected and (next_cursor or truncated):
        quality_flags.append("page_has_no_in_window_records")
        return _result(
            records=[],
            start_date=start,
            end_date=end,
            source_status="partial",
            source_request_id=request_id,
            source_id=str((data.get("source") or {}).get("source_id") or request_source or "unknown/news_policy"),
            next_cursor=next_cursor,
            truncated=True,
            quality_flags=quality_flags,
            excluded_future_count=future_count,
            excluded_undated_count=undated_count,
        )
    if not selected:
        quality_flags.append("source_empty_for_window")
        return _result(
            records=[],
            start_date=start,
            end_date=end,
            source_status="empty",
            source_request_id=request_id,
            source_id=str((data.get("source") or {}).get("source_id") or source_id or "unknown/news_policy"),
            quality_flags=quality_flags,
            excluded_future_count=future_count,
            excluded_undated_count=undated_count,
        )
    if next_cursor:
        truncated = True
    return _result(
        records=selected,
        start_date=start,
        end_date=end,
        source_status="partial" if truncated else "ready",
        source_request_id=request_id,
        source_id=str((data.get("source") or {}).get("source_id") or request_source or "unknown/news_policy"),
        next_cursor=next_cursor,
        truncated=truncated,
        quality_flags=quality_flags,
        excluded_future_count=future_count,
        excluded_undated_count=undated_count,
    )
