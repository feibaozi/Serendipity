"""Targeted official-announcement full-text import through the Promax Relay.

The Relay's ``anns_d`` endpoint supplies announcement metadata and an official
CNInfo PDF URL.  This module retrieves a bounded PDF only after that metadata
selection, extracts readable text, and stores it in the existing news fact
table.  It is deliberately not a bulk web crawler or a daily scheduler input.
"""

from __future__ import annotations

import io
import re
from typing import Any
from urllib.parse import urlparse

import requests
from pypdf import PdfReader

from app.data_history.news import upsert_news_records
from app.data_sources.tushare_relay_client import fetch_tushare_relay_page


MAX_PDF_BYTES = 25 * 1024 * 1024
OFFICIAL_CNINFO_HOSTS = frozenset({"static.cninfo.com.cn", "www.cninfo.com.cn"})
FULL_TEXT_SOURCE_ID = "tushare_relay/anns_d_pdf"


class RelayAnnouncementTextError(ValueError):
    """A selected official announcement could not be safely imported."""


def _validate_cninfo_url(value: str) -> str:
    url = str(value or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in OFFICIAL_CNINFO_HOSTS:
        raise RelayAnnouncementTextError("announcement URL is not an official CNInfo PDF")
    if parsed.scheme == "http":
        return parsed._replace(scheme="https").geturl()
    return url


def fetch_cninfo_pdf_text(url: str, *, timeout_seconds: int = 30) -> dict[str, Any]:
    """Download one official PDF and return its searchable text in memory."""

    source_url = _validate_cninfo_url(url)
    response = requests.get(
        source_url,
        headers={"User-Agent": "SerendipityV2/1.0"},
        timeout=max(1, int(timeout_seconds)),
        stream=True,
    )
    response.raise_for_status()

    content_length = response.headers.get("Content-Length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_PDF_BYTES:
        raise RelayAnnouncementTextError("announcement PDF exceeds the configured size limit")

    payload = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        payload.extend(chunk)
        if len(payload) > MAX_PDF_BYTES:
            raise RelayAnnouncementTextError("announcement PDF exceeds the configured size limit")
    if not payload.startswith(b"%PDF"):
        raise RelayAnnouncementTextError("official announcement URL did not return a PDF")

    try:
        reader = PdfReader(io.BytesIO(payload))
        pages = [str(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:  # PDF parsing errors are a source-level condition.
        raise RelayAnnouncementTextError(f"announcement PDF text extraction failed: {exc.__class__.__name__}") from exc

    content = "\n\n".join(page for page in pages if page).strip()
    if not content:
        raise RelayAnnouncementTextError("announcement PDF has no extractable text")
    return {
        "source_url": source_url,
        "content": content,
        "page_count": len(pages),
        "content_chars": len(content),
    }


def _compact_date(value: str) -> str:
    date_text = str(value or "").strip().replace("-", "")
    if not re.fullmatch(r"\d{8}", date_text):
        raise ValueError("ann_date must use YYYYMMDD")
    return date_text


def import_relay_announcement_full_text(
    *,
    ann_date: str,
    ts_code: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Import a bounded, selected day's official announcement PDFs as full text."""

    day = _compact_date(ann_date)
    safe_limit = max(1, min(int(limit), 50))
    params: dict[str, Any] = {"ann_date": day, "limit": safe_limit, "offset": 0}
    if str(ts_code or "").strip():
        params["ts_code"] = str(ts_code).strip().upper()
    page = fetch_tushare_relay_page("anns_d", params=params)

    records: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    for row in page.records():
        source_url = str(row.get("url") or "").strip()
        title = str(row.get("title") or "").strip()
        if not source_url:
            failures.append({"title": title, "reason": "announcement_url_missing"})
            continue
        try:
            document = fetch_cninfo_pdf_text(source_url)
        except (RelayAnnouncementTextError, requests.RequestException) as exc:
            failures.append({"title": title, "reason": str(exc)[:180]})
            continue
        records.append(
            {
                "title": title,
                "content": document["content"],
                "url": document["source_url"],
                "published_at": row.get("ann_date") or day,
                "event_date": row.get("ann_date") or day,
                "stock_code": row.get("ts_code") or row.get("stock_code"),
                "stock_name": row.get("name") or row.get("stock_name"),
                "source": "CNInfo 官方公告",
                "relay_metadata": row,
            }
        )

    write_result = (
        upsert_news_records(
            records,
            source_id=FULL_TEXT_SOURCE_ID,
            data_version="announcement_full_text_v1",
            quality_status="full_text",
        )
        if records
        else {"written_count": 0, "news_ids": []}
    )
    return {
        "ann_date": day,
        "relay_row_count": len(page.items),
        "full_text_count": len(records),
        "failed_count": len(failures),
        "failures": failures,
        "write": write_result,
    }


__all__ = [
    "FULL_TEXT_SOURCE_ID",
    "RelayAnnouncementTextError",
    "fetch_cninfo_pdf_text",
    "import_relay_announcement_full_text",
]
