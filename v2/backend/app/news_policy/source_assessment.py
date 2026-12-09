"""Read-only quality comparison for candidate text sources."""

from __future__ import annotations

import hashlib
import re
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

from app.data_sources.router import read_source


SOURCE_IDS = (
    "tushare_relay/news",
    "tushare_relay/cctv_news",
    "datahubco/news",
    "akshare_news/news_cctv",
)
MAX_ASSESSMENT_DAYS = 3


def _normalize_date(value: str) -> date:
    raw = str(value or "").strip()[:10]
    return date.fromisoformat(raw)


def _identity(record: dict[str, Any]) -> str:
    url = str(record.get("url") or "").strip().lower()
    if url:
        return f"url:{url}"
    title = re.sub(r"\s+", "", str(record.get("title") or "").lower())
    published = str(record.get("published_at") or record.get("event_date") or "")[:16]
    return "fallback:" + hashlib.sha256(f"{title}|{published}".encode("utf-8")).hexdigest()


def _source_summary(source_id: str, result: dict[str, Any]) -> dict[str, Any]:
    data = result.get("data") or {}
    records = [row for row in (data.get("records") or []) if isinstance(row, dict)]
    texts = [str(row.get("content") or row.get("summary") or "").strip() for row in records]
    identities = [_identity(row) for row in records]
    dates = sorted({str(row.get("event_date") or row.get("published_at") or "")[:10] for row in records if str(row.get("event_date") or row.get("published_at") or "")[:10]})
    return {
        "source_id": source_id,
        "status": "passed" if result.get("ok") and records else ("empty" if result.get("ok") else "failed"),
        "error": None if result.get("ok") else str(result.get("error") or "source read failed"),
        "record_count": len(records),
        "dated_record_count": len(dates),
        "date_coverage": dates,
        "url_count": sum(1 for row in records if str(row.get("url") or "").strip()),
        "content_count": sum(1 for row in records if str(row.get("content") or "").strip()),
        "text_min_length": min((len(text) for text in texts if text), default=0),
        "text_max_length": max((len(text) for text in texts if text), default=0),
        "text_average_length": round(sum(len(text) for text in texts) / len(texts), 1) if texts else 0.0,
        "unique_identity_count": len(set(identities)),
        "duplicate_within_source_count": len(identities) - len(set(identities)),
        "identities": identities,
        "quality_flags": list(data.get("quality_flags") or []),
    }


def assess_candidate_text_sources(*, end_date: str, start_date: str | None = None) -> dict[str, Any]:
    """Compare candidate sources over at most three calendar days without writing facts."""

    end = _normalize_date(end_date)
    start = _normalize_date(start_date) if start_date else end - timedelta(days=MAX_ASSESSMENT_DAYS - 1)
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    if (end - start).days + 1 > MAX_ASSESSMENT_DAYS:
        raise ValueError(f"source assessment cannot exceed {MAX_ASSESSMENT_DAYS} calendar days")
    def read_one(source_id: str) -> tuple[dict[str, Any], list[str]]:
        started_at = time.monotonic()
        try:
            result = read_source(
                source_id,
                "news_policy",
                start_date=start.isoformat(),
                end_date=end.isoformat(),
                limit=500,
            )
        except Exception as exc:
            result = {"ok": False, "error": exc.__class__.__name__, "data": {"records": []}}
        summary = _source_summary(source_id, result)
        summary["elapsed_ms"] = round((time.monotonic() - started_at) * 1000, 1)
        identities = list(summary.pop("identities"))
        return summary, identities

    with ThreadPoolExecutor(max_workers=len(SOURCE_IDS)) as executor:
        assessed = list(executor.map(read_one, SOURCE_IDS))
    owners_by_identity: dict[str, set[str]] = defaultdict(set)
    for summary, identities in assessed:
        for identity in set(identities):
            owners_by_identity[identity].add(str(summary["source_id"]))
    summaries = []
    for summary, identities in assessed:
        summary["cross_source_duplicate_count"] = sum(
            1 for identity in identities if len(owners_by_identity[identity]) > 1
        )
        summaries.append(summary)
    return {
        "status": "passed" if any(item["status"] == "passed" for item in summaries) else "failed",
        "window": {"start_date": start.isoformat(), "end_date": end.isoformat()},
        "write_performed": False,
        "sources": summaries,
    }


__all__ = ["SOURCE_IDS", "assess_candidate_text_sources"]
