from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any

from app.db.connection import get_conn, init_db


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _normalize_code(value: Any) -> str | None:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else (raw or None)


def _normalize_date(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return raw
    if len(raw) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", raw):
        return raw[:10]
    return raw[:32]


def _normalize_published(value: Any) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}T00:00:00"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return f"{raw}T00:00:00"
    return raw[:32]


def _fetched_at(value: str | None) -> str:
    return value or datetime.now(timezone.utc).isoformat()


def _first_seen_at(value: str | None) -> str:
    local_zone = ZoneInfo("Asia/Shanghai")
    if value:
        raw = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=local_zone)
        return parsed.astimezone(local_zone).isoformat()
    return datetime.now(local_zone).isoformat()


def _raw_hash(record: dict[str, Any]) -> str:
    payload = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _source_article_id(record: dict[str, Any], source_id: str) -> str:
    url = str(_pick(record, "url", "link", "新闻链接", "公告链接", "网址", "网页链接", "原文链接") or "").strip()
    title = str(_pick(record, "title", "标题", "新闻标题", "公告标题") or "").strip()
    published = str(_pick(record, "published_at", "publish_time", "发布时间", "日期", "date") or "").strip()
    identity_date = published or str(_pick(record, "event_date", "eventDate", "事件日期") or "").strip()
    base = "|".join((source_id, url or title, identity_date))
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def normalize_news_record(
    record: dict[str, Any],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("news record must be an object")
    title = str(_pick(record, "title", "标题", "新闻标题", "公告标题") or "").strip()
    summary = str(_pick(record, "summary", "摘要", "内容", "description", "新闻内容") or "").strip()
    content = str(_pick(record, "content", "body", "正文") or "").strip()
    if not title and not summary and not content:
        raise ValueError("news record is missing title, summary and content")
    published_at = _normalize_published(
        _pick(record, "published_at", "publish_time", "发布时间", "日期", "date")
    )
    event_date = _normalize_date(
        _pick(record, "event_date", "eventDate", "事件日期", "日期", "date")
    ) or (published_at[:10] if published_at else None)
    captured_at = _fetched_at(fetched_at)
    row = {
        "published_at": published_at,
        "event_date": event_date,
        "title": title,
        "summary": summary,
        "content": content,
        "url": _pick(record, "url", "link", "新闻链接", "公告链接", "网址", "网页链接", "原文链接"),
        "source": _pick(record, "source", "来源", "文章来源") or source_id,
        "stock_code": _normalize_code(_pick(record, "stock_code", "代码", "股票代码")),
        "stock_name": _pick(record, "stock_name", "名称", "股票名称"),
        "source_id": source_id,
        "fetched_at": captured_at,
        "first_seen_at": _first_seen_at(fetched_at or captured_at),
        "data_version": data_version,
        "quality_status": quality_status,
        "raw_hash": _raw_hash(record),
        "raw_json": json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    }
    # Merge only complete, exact text at the same publication instant, never similar headlines.
    publication_key = published_at
    try:
        parsed = datetime.fromisoformat(str(published_at).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        publication_key = parsed.astimezone(timezone.utc).isoformat()
    except ValueError:
        publication_key = None
    identity = {key: row[key] for key in ("title", "summary", "content", "event_date", "stock_code")}
    identity["published_at"] = publication_key
    if not publication_key or not title or not (summary or content):
        identity["source_article_id"] = _source_article_id(record, source_id)
    encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    row["news_id"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    row["source_article_id"] = _source_article_id(record, source_id)
    return row


def write_normalized_news_records(conn, normalized):
    """Write validated rows using the caller transaction; never commit here."""
    expired_ids: set[str] = set()
    normalized_ids = list(dict.fromkeys(str(row["news_id"]) for row in normalized))
    for offset in range(0, len(normalized_ids), 500):
        batch = normalized_ids[offset : offset + 500]
        if not batch:
            continue
        placeholders = ",".join("?" for _ in batch)
        expired_ids.update(
            str(row[0])
            for row in conn.execute(
                f"SELECT news_id FROM news_intake_state_v2 "
                f"WHERE lifecycle_status='expired' AND news_id IN ({placeholders})",
                batch,
            ).fetchall()
        )
    active_normalized = [row for row in normalized if row["news_id"] not in expired_ids]
    conn.executemany(
        """
        INSERT INTO news_policy_raw_v2
        (news_id, published_at, event_date, title, summary, content, url, source,
         stock_code, stock_name, source_id, fetched_at, data_version, quality_status,
         raw_hash, raw_json)
        VALUES
        (:news_id, :published_at, :event_date, :title, :summary, :content, :url, :source,
         :stock_code, :stock_name, :source_id, :fetched_at, :data_version, :quality_status,
         :raw_hash, :raw_json)
        ON CONFLICT(news_id) DO NOTHING
        """,
        active_normalized,
    )
    conn.executemany(
        """
        INSERT INTO news_source_observation_v2
            (news_id, source_article_id, source_id, source, url, raw_hash, first_seen_at, last_seen_at)
        VALUES (:news_id, :source_article_id, :source_id, :source, :url, :raw_hash,
                :first_seen_at, :first_seen_at)
        ON CONFLICT(news_id, source_article_id) DO UPDATE SET
            last_seen_at=CASE WHEN julianday(excluded.last_seen_at)>
                julianday(news_source_observation_v2.last_seen_at)
                THEN excluded.last_seen_at ELSE news_source_observation_v2.last_seen_at END
        """,
        active_normalized,
    )
    conn.executemany(
        """
        INSERT OR IGNORE INTO news_intake_state_v2
            (news_id, source_id, first_seen_at, lifecycle_status, content_hash)
        VALUES (:news_id, :source_id, :first_seen_at, 'active', :news_id)
        """,
        active_normalized,
    )
    return active_normalized, expired_ids


def upsert_news_records(
    records: list[dict[str, Any]],
    *,
    source_id: str,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    if not source_id:
        raise ValueError("source_id is required")
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_news_record(
                    record,
                    source_id=source_id,
                    fetched_at=fetched_at,
                    data_version=data_version,
                    quality_status=quality_status,
                )
            )
        except ValueError as exc:
            skipped.append({"index": str(index), "reason": str(exc)})

    init_db()
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active_normalized, expired_ids = write_normalized_news_records(conn, normalized)
        conn.commit()
    finally:
        conn.close()

    dates = [row["event_date"] for row in active_normalized if row.get("event_date")]
    return {
        "source_id": source_id,
        "received_count": len(records or []),
        "written_count": len(active_normalized),
        "news_ids": [row["news_id"] for row in active_normalized],
        "expired_duplicate_count": len(expired_ids),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "min_event_date": min(dates) if dates else None,
        "max_event_date": max(dates) if dates else None,
    }


def list_news_records(
    *,
    stock_code: str | None = None,
    event_date: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    first_seen_start_date: str | None = None,
    first_seen_end_date: str | None = None,
    available_start_date: str | None = None,
    available_end_date: str | None = None,
    source_id: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if stock_code:
        code = _normalize_code(stock_code)
        clauses.append("n.stock_code=?")
        params.append(code)
    if event_date:
        date_value = _normalize_date(event_date)
        clauses.append("n.event_date=?")
        params.append(date_value)
    if start_date:
        clauses.append("n.event_date>=?")
        params.append(_normalize_date(start_date))
    if end_date:
        clauses.append("n.event_date<=?")
        params.append(_normalize_date(end_date))
    if first_seen_start_date:
        clauses.append("substr(s.first_seen_at, 1, 10)>=?")
        params.append(_normalize_date(first_seen_start_date))
    if first_seen_end_date:
        clauses.append("substr(s.first_seen_at, 1, 10)<=?")
        params.append(_normalize_date(first_seen_end_date))
    if available_start_date:
        clauses.append(
            "MAX(COALESCE(substr(n.published_at, 1, 10), substr(s.first_seen_at, 1, 10)), "
            "substr(s.first_seen_at, 1, 10))>=?"
        )
        params.append(_normalize_date(available_start_date))
    if available_end_date:
        clauses.append(
            "MAX(COALESCE(substr(n.published_at, 1, 10), substr(s.first_seen_at, 1, 10)), "
            "substr(s.first_seen_at, 1, 10))<=?"
        )
        params.append(_normalize_date(available_end_date))
    if source_id:
        clauses.append("(n.source_id=? OR EXISTS (SELECT 1 FROM news_source_observation_v2 o "
                       "WHERE o.news_id=n.news_id AND o.source_id=?))")
        params.extend((source_id, source_id))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    params.append(max(0, int(offset)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT n.*, s.first_seen_at FROM news_policy_raw_v2 n "
            "JOIN news_intake_state_v2 s ON s.news_id=n.news_id AND s.lifecycle_status='active'"
            f"{where} "
            "ORDER BY n.published_at DESC, n.event_date DESC, n.news_id LIMIT ? OFFSET ?",
            params,
        ).fetchall()
        result = [dict(row) for row in rows]
        observations: dict[str, list[dict[str, Any]]] = {}
        for item in conn.execute(
            "SELECT * FROM news_source_observation_v2 WHERE news_id IN (SELECT value FROM json_each(?)) "
            "ORDER BY first_seen_at,source_id,source_article_id",
            (json.dumps([row["news_id"] for row in result]),),
        ):
            observations.setdefault(item["news_id"], []).append(dict(item))
        for row in result:
            row["source_observations"] = observations.get(row["news_id"], [])
        return result
    finally:
        conn.close()


def get_news_quality(*, stock_code: str | None = None) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if stock_code:
            clauses.append("stock_code=?")
            params.append(_normalize_code(stock_code))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        summary = conn.execute(
            f"""
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT event_date) AS date_count,
                   MIN(event_date) AS min_event_date,
                   MAX(event_date) AS max_event_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN title='' THEN 1 ELSE 0 END) AS missing_title_count,
                   SUM(CASE WHEN summary='' AND content='' THEN 1 ELSE 0 END) AS missing_text_count,
                   SUM(CASE WHEN url IS NULL OR url='' THEN 1 ELSE 0 END) AS missing_url_count
            FROM news_policy_raw_v2{where}
            """,
            params,
        ).fetchone()
        source_rows = conn.execute(
            f"""
            WITH observations AS (
                SELECT news_id,source_id,fetched_at AS last_seen_at FROM news_policy_raw_v2
                UNION ALL
                SELECT news_id,source_id,last_seen_at FROM news_source_observation_v2
            )
            SELECT o.source_id, COUNT(DISTINCT n.news_id) AS row_count, MIN(n.event_date) AS min_event_date,
                   MAX(n.event_date) AS max_event_date, MAX(o.last_seen_at) AS latest_fetched_at
            FROM observations o JOIN news_policy_raw_v2 n USING(news_id){where}
            GROUP BY o.source_id ORDER BY o.source_id
            """,
            params,
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    result["source_count"] = len(source_rows)
    row_count = result.get("row_count") or 0
    for name in ("title", "text", "url"):
        count = result.get(f"missing_{name}_count") or 0
        result[f"missing_{name}_rate"] = round(count / row_count * 100, 4) if row_count else 0
    result["sources"] = [dict(row) for row in source_rows]
    result["stock_code"] = _normalize_code(stock_code) if stock_code else None
    return result
