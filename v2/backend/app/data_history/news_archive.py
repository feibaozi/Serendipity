from __future__ import annotations

import gzip
import hashlib
import json
import os
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.connection import get_conn, get_project_root, init_db


def _content_hash(row: dict[str, Any]) -> str:
    payload = {
        "title": row.get("title") or "",
        "summary": row.get("summary") or "",
        "content": row.get("content") or "",
        "url": row.get("url"),
        "source": row.get("source"),
        "published_at": row.get("published_at"),
        "event_date": row.get("event_date"),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _archive_date(row: dict[str, Any]) -> str:
    value = str(row.get("event_date") or row.get("published_at") or "").strip()
    if len(value) >= 10 and value[4] == "-" and value[7] == "-":
        return value[:10]
    return "undated"


def _archive_path(archive_root: Path, archive_date: str) -> tuple[Path, str]:
    if archive_date == "undated":
        return archive_root / "news" / "undated.jsonl.gz", "archive://news/undated.jsonl.gz"
    year, month = archive_date[:4], archive_date[5:7]
    relative = Path("news") / year / month / f"{archive_date}.jsonl.gz"
    return archive_root / relative, "archive://" + relative.as_posix()


def _select_news_rows(
    conn: Any,
    *,
    news_ids: list[str] | None,
    start_date: str | None,
    end_date: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    clauses: list[str] = [
        "(EXISTS ("
        " SELECT 1 FROM raw_evidence_v2 e"
        " JOIN evidence_relation_v2 r ON r.evidence_id=e.evidence_id"
        " WHERE e.evidence_type='news_policy_article'"
        " AND json_extract(CASE WHEN json_valid(e.llm_extract_json) THEN e.llm_extract_json ELSE '{}' END, '$.source_news_id')=news_policy_raw_v2.news_id"
        " AND r.review_status IN ('candidate', 'confirmed')"
        ") OR EXISTS (SELECT 1 FROM market_driver_reading_v2 d"
        " WHERE d.news_id=news_policy_raw_v2.news_id AND d.status='succeeded'"
        " AND json_array_length(d.answer_json,'$.impacts')>0)"
        " OR EXISTS (SELECT 1 FROM standard_text_relation_v2 r"
        " JOIN news_standard_reading_v2 n USING(reading_id)"
        " WHERE n.news_id=news_policy_raw_v2.news_id)"
        " OR EXISTS (SELECT 1 FROM news_navigation_job_v2 j"
        " JOIN news_navigation_pair_v2 p USING(job_id)"
        " WHERE j.news_id=news_policy_raw_v2.news_id AND j.status='succeeded'"
        " AND json_array_length(j.raw_answer,'$.groups')>0))"
    ]
    params: list[Any] = []
    if news_ids:
        placeholders = ",".join("?" for _ in news_ids)
        clauses.append(f"news_id IN ({placeholders})")
        params.extend(news_ids)
    if start_date:
        clauses.append("event_date>=?")
        params.append(start_date)
    if end_date:
        clauses.append("event_date<=?")
        params.append(end_date)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    rows = conn.execute(
        "SELECT * FROM news_policy_raw_v2" + where + " ORDER BY event_date DESC, published_at DESC, news_id LIMIT ?",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def list_news_archive_index(
    *,
    news_id: str | None = None,
    content_hash: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if news_id:
        clauses.append("news_id=?")
        params.append(news_id)
    if content_hash:
        clauses.append("content_hash=?")
        params.append(content_hash)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM news_archive_index_v2" + where + " ORDER BY archived_at DESC, archive_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _archive_file_path(archive_root: Path, archive_uri: str) -> Path | None:
    prefix = "archive://"
    if not str(archive_uri or "").startswith(prefix):
        return None
    relative = Path(str(archive_uri)[len(prefix) :])
    if relative.is_absolute() or ".." in relative.parts:
        return None
    return archive_root / relative


def read_archived_news(
    *,
    news_id: str | None = None,
    content_hash: str | None = None,
    limit: int = 100,
    archive_root: Path | None = None,
) -> dict[str, Any]:
    """Read and verify archived news payloads through the archive index."""

    root = Path(archive_root) if archive_root is not None else get_project_root() / "data" / "archive"
    index_rows = list_news_archive_index(news_id=news_id, content_hash=content_hash, limit=limit)
    if not index_rows:
        return {
            "status": "empty",
            "records": [],
            "index": [],
            "missing_files": [],
            "verification_errors": [],
        }

    wanted = {(str(row["news_id"]), str(row["content_hash"])) for row in index_rows}
    index_by_key = {(str(row["news_id"]), str(row["content_hash"])): row for row in index_rows}
    records: list[dict[str, Any]] = []
    missing_files: list[str] = []
    verification_errors: list[str] = []
    seen_files: set[Path] = set()
    seen_keys: set[tuple[str, str]] = set()
    for index_row in index_rows:
        path = _archive_file_path(root, str(index_row.get("archive_uri") or ""))
        if path is None or not path.exists():
            missing_files.append(str(index_row.get("archive_uri") or ""))
            continue
        if path in seen_files:
            continue
        seen_files.add(path)
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                for line in handle:
                    payload = json.loads(line)
                    key = (str(payload.get("news_id") or ""), str(payload.get("content_hash") or ""))
                    if key not in wanted or key in seen_keys:
                        continue
                    record = payload.get("record")
                    if not isinstance(record, dict):
                        verification_errors.append(f"{key[0]}:record_invalid")
                        continue
                    indexed = index_by_key[key]
                    if _content_hash(record) != key[1]:
                        verification_errors.append(f"{key[0]}:content_hash_mismatch")
                        continue
                    records.append(
                        {
                            "archive_id": indexed.get("archive_id"),
                            "news_id": key[0],
                            "content_hash": key[1],
                            "archive_uri": indexed.get("archive_uri"),
                            "record": record,
                        }
                    )
                    seen_keys.add(key)
        except (OSError, json.JSONDecodeError) as exc:
            verification_errors.append(f"{path.name}:{exc.__class__.__name__}")

    status = "ready" if records and not missing_files and not verification_errors else "partial"
    if not records and (missing_files or verification_errors):
        status = "failed"
    return {
        "status": status,
        "records": records[: max(1, min(int(limit), 5000))],
        "index": index_rows,
        "missing_files": sorted(set(missing_files)),
        "verification_errors": verification_errors,
        "verified_count": len(records),
    }


def archive_news_records(
    *,
    news_ids: list[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
    archive_root: Path | None = None,
    conn: Any = None,
) -> dict[str, Any]:
    """Append normalized news rows to immutable gzip JSONL and index them.

    Existing SQLite rows remain untouched. The unique `(news_id, content_hash)`
    index makes repeated archive runs no-ops for unchanged text.
    """

    owned = conn is None
    if owned:
        init_db()
        conn = get_conn()
    elif conn.in_transaction:
        raise ValueError('archive_requires_idle_connection')
    root = Path(archive_root) if archive_root is not None else get_project_root() / "data" / "archive"
    try:
        rows = _select_news_rows(
            conn,
            news_ids=list(dict.fromkeys(news_ids or [])) or None,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
        if not rows:
            return {
                "status": "empty",
                "selected_count": 0,
                "archived_count": 0,
                "skipped_count": 0,
                "bytes_written": 0,
                "files": [],
            }
        existing = {
            (str(row["news_id"]), str(row["content_hash"]))
            for row in conn.execute("SELECT news_id, content_hash FROM news_archive_index_v2").fetchall()
        }
        pending: list[tuple[dict[str, Any], str, str, Path]] = []
        skipped_count = 0
        for row in rows:
            digest = _content_hash(row)
            key = (str(row["news_id"]), digest)
            if key in existing:
                skipped_count += 1
                continue
            archive_date = _archive_date(row)
            path, uri = _archive_path(root, archive_date)
            pending.append((row, digest, uri, path))

        grouped: dict[Path, list[tuple[dict[str, Any], str, str]]] = defaultdict(list)
        for row, digest, uri, path in pending:
            grouped[path].append((row, digest, uri))
        bytes_written = 0
        file_uris: set[str] = set()
        now = datetime.now(timezone.utc).isoformat()
        index_rows: list[tuple[Any, ...]] = []
        for path, entries in grouped.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(path, "at", encoding="utf-8") as handle:
                for row, digest, uri in entries:
                    payload = {
                        "news_id": row["news_id"],
                        "content_hash": digest,
                        "record": row,
                    }
                    line = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str) + "\n"
                    handle.write(line)
                    bytes_written += len(line.encode("utf-8"))
                    file_uris.add(uri)
                    archive_id = hashlib.sha256(f"{row['news_id']}|{digest}".encode("utf-8")).hexdigest()
                    index_rows.append(
                        (
                            archive_id,
                            row["news_id"],
                            digest,
                            uri,
                            "jsonl.gz",
                            "archived",
                            path.stat().st_size,
                            now,
                        )
                    )
        conn.executemany(
            """
            INSERT OR IGNORE INTO news_archive_index_v2
            (archive_id, news_id, content_hash, archive_uri, archive_format,
             archive_status, byte_size, archived_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            index_rows,
        )
        conn.commit()
        return {
            "status": "succeeded" if index_rows else "unchanged",
            "selected_count": len(rows),
            "archived_count": len(index_rows),
            "skipped_count": skipped_count,
            "bytes_written": bytes_written,
            "files": sorted(file_uris),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        if owned:
            conn.close()


def remove_archived_news_records(
    *,
    news_ids: list[str],
    archive_root: Path | None = None,
) -> dict[str, Any]:
    """Remove selected article payloads while preserving other archive rows."""

    unique_ids = list(dict.fromkeys(str(value).strip() for value in news_ids if str(value).strip()))
    if not unique_ids:
        return {"status": "empty", "removed_count": 0, "files": []}
    init_db()
    root = Path(archive_root) if archive_root is not None else get_project_root() / "data" / "archive"
    conn = get_conn()
    try:
        index_rows: list[dict[str, Any]] = []
        for offset in range(0, len(unique_ids), 500):
            batch = unique_ids[offset : offset + 500]
            placeholders = ",".join("?" for _ in batch)
            index_rows.extend(
                dict(row)
                for row in conn.execute(
                    f"SELECT archive_id, news_id, archive_uri FROM news_archive_index_v2 "
                    f"WHERE news_id IN ({placeholders})",
                    batch,
                ).fetchall()
            )
        by_uri: dict[str, set[str]] = defaultdict(set)
        for row in index_rows:
            by_uri[str(row["archive_uri"])].add(str(row["news_id"]))

        temp_root = get_project_root() / "_tmp"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="news_archive_cleanup_", dir=temp_root) as temp_dir:
            staged: list[tuple[Path, Path | None]] = []
            try:
                for archive_uri, remove_ids in by_uri.items():
                    path = _archive_file_path(root, archive_uri)
                    if path is None or not path.exists():
                        continue
                    staged_path = Path(temp_dir) / f"{len(staged)}.jsonl.gz"
                    remaining = 0
                    with gzip.open(path, "rt", encoding="utf-8") as source, gzip.open(
                        staged_path, "wt", encoding="utf-8"
                    ) as target:
                        for line in source:
                            try:
                                payload = json.loads(line)
                            except json.JSONDecodeError as exc:
                                raise ValueError(f"invalid archive row in {archive_uri}") from exc
                            if str(payload.get("news_id") or "") in remove_ids:
                                continue
                            target.write(line if line.endswith("\n") else line + "\n")
                            remaining += 1
                    staged.append((path, staged_path if remaining else None))

                for path, staged_path in staged:
                    if staged_path is None:
                        path.unlink(missing_ok=True)
                    else:
                        os.replace(staged_path, path)
            except Exception:
                raise

        conn.execute("BEGIN")
        for offset in range(0, len(unique_ids), 500):
            batch = unique_ids[offset : offset + 500]
            placeholders = ",".join("?" for _ in batch)
            conn.execute(
                f"DELETE FROM news_archive_index_v2 WHERE news_id IN ({placeholders})",
                batch,
            )
        conn.commit()
        return {
            "status": "succeeded" if index_rows else "unchanged",
            "removed_count": len(unique_ids),
            "index_row_count": len(index_rows),
            "files": sorted(by_uri),
        }
    except Exception as exc:
        conn.rollback()
        return {
            "status": "failed",
            "removed_count": 0,
            "error": str(exc),
        }
    finally:
        conn.close()
