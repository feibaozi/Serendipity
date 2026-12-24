"""Personal research notes & external influence signal links CRUD (Package E0).

Strict invariants:
- Persists ONLY to ``user_research_note_v1`` and ``user_external_signal_link_v1``
  in ``serendipity_app.sqlite`` (zero writes to QDCData or qdc_market.sqlite).
- ``get_subject_research_notes()`` is strictly read-only (``?mode=ro`` +
  ``PRAGMA query_only=ON``, ``writes_performed=False``, ``llm_calls=0``).
- Enforces strict enum validation for ``subject_type`` and ``source_category``.
- Uses ``datetime.now(timezone.utc)`` exclusively (zero ``datetime.utcnow()``).
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.db import connection as db_connection

VALID_SUBJECT_TYPES: tuple[str, ...] = (
    "domain",
    "chain_node",
    "standard_object",
    "stock",
    "research_event",
)
VALID_SOURCE_CATEGORIES: tuple[str, ...] = (
    "commodity",
    "shipping_energy",
    "us_equity",
    "hk_ccass",
    "tariff_sanction",
    "macro_rate",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_subject(subject_type: str, subject_key: str) -> tuple[str, str]:
    st = str(subject_type or "").strip()
    sk = str(subject_key or "").strip()
    if st not in VALID_SUBJECT_TYPES:
        raise ValueError(f"Invalid subject_type: {st!r}. Must be one of {VALID_SUBJECT_TYPES}")
    if not sk or len(sk) > 200:
        raise ValueError("subject_key must be non-empty and <= 200 characters")
    return st, sk


def _validate_source_category(source_category: str) -> str:
    sc = str(source_category or "").strip()
    if sc not in VALID_SOURCE_CATEGORIES:
        raise ValueError(
            f"Invalid source_category: {sc!r}. Must be one of {VALID_SOURCE_CATEGORIES}"
        )
    return sc


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


VALID_THESIS_STATUSES: tuple[str, ...] = ("tracking", "validated", "invalidated")
_UNSET = object()


def _column_exists(conn: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(str(r[1]) == column_name for r in rows)


def _normalize_thesis(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, dict):
        raise ValueError("thesis must be an object or null")

    def _clean_str_list(val: Any) -> list[str]:
        if not isinstance(val, list):
            return []
        out: list[str] = []
        for item in val[:20]:
            s = str(item or "").strip()
            if s:
                out.append(s[:400])
        return out

    status = str(raw.get("status") or "tracking").strip().lower()
    if status not in VALID_THESIS_STATUSES:
        raise ValueError(f"Invalid thesis.status: {status!r}. Must be one of {VALID_THESIS_STATUSES}")

    target_val = str(raw.get("target_valuation") or "").strip()[:300]
    core_thesis = _clean_str_list(raw.get("core_thesis"))
    tracking_metrics = _clean_str_list(raw.get("tracking_metrics"))
    kill_criteria = _clean_str_list(raw.get("kill_criteria"))
    return {
        "core_thesis": core_thesis,
        "tracking_metrics": tracking_metrics,
        "target_valuation": target_val,
        "kill_criteria": kill_criteria,
        "status": status,
    }


def ensure_research_notes_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_research_note_v1 (
            subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
            subject_key TEXT NOT NULL,
            note_markdown TEXT NOT NULL DEFAULT '',
            thesis_json TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (subject_type, subject_key)
        )
        """
    )
    if not _column_exists(conn, "user_research_note_v1", "thesis_json"):
        conn.execute("ALTER TABLE user_research_note_v1 ADD COLUMN thesis_json TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_external_signal_link_v1 (
            link_id INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_type TEXT NOT NULL CHECK(subject_type IN ('domain','chain_node','standard_object','stock','research_event')),
            subject_key TEXT NOT NULL,
            source_category TEXT NOT NULL CHECK(source_category IN ('commodity','shipping_energy','us_equity','hk_ccass','tariff_sanction','macro_rate')),
            source_key TEXT NOT NULL,
            display_label TEXT NOT NULL,
            rationale_note TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (subject_type, subject_key, source_category, source_key)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_external_signal_subject
            ON user_external_signal_link_v1(subject_type, subject_key, sort_order ASC, link_id ASC)
        """
    )


def _resolve_app_db(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path).resolve()
    return db_connection.get_v2_db_path()


def _row_to_signal(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "link_id": int(row["link_id"]),
        "subject_type": str(row["subject_type"]),
        "subject_key": str(row["subject_key"]),
        "source_category": str(row["source_category"]),
        "source_key": str(row["source_key"]),
        "display_label": str(row["display_label"]),
        "rationale_note": str(row["rationale_note"] or ""),
        "sort_order": int(row["sort_order"] or 0),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def get_subject_research_notes(
    subject_type: str,
    subject_key: str,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Strictly read-only fetch of a subject's markdown note and external signal bubbles."""
    st, sk = _validate_subject(subject_type, subject_key)
    resolved = _resolve_app_db(db_path)
    empty_payload: dict[str, Any] = {
        "subject_type": st,
        "subject_key": sk,
        "note_markdown": "",
        "thesis": None,
        "updated_at": None,
        "signals": [],
        "writes_performed": False,
        "llm_calls": 0,
    }
    if not resolved.is_file():
        return empty_payload

    conn = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    try:
        note_markdown = ""
        thesis: dict[str, Any] | None = None
        updated_at: str | None = None
        if _table_exists(conn, "user_research_note_v1"):
            has_thesis_col = _column_exists(conn, "user_research_note_v1", "thesis_json")
            if has_thesis_col:
                row = conn.execute(
                    """
                    SELECT note_markdown, thesis_json, updated_at
                    FROM user_research_note_v1
                    WHERE subject_type = ? AND subject_key = ?
                    """,
                    (st, sk),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT note_markdown, updated_at
                    FROM user_research_note_v1
                    WHERE subject_type = ? AND subject_key = ?
                    """,
                    (st, sk),
                ).fetchone()
            if row is not None:
                note_markdown = str(row["note_markdown"] or "")
                updated_at = str(row["updated_at"])
                if has_thesis_col and row["thesis_json"]:
                    thesis = _normalize_thesis(row["thesis_json"])

        signals: list[dict[str, Any]] = []
        if _table_exists(conn, "user_external_signal_link_v1"):
            rows = conn.execute(
                """
                SELECT link_id, subject_type, subject_key, source_category, source_key,
                       display_label, rationale_note, sort_order, created_at, updated_at
                FROM user_external_signal_link_v1
                WHERE subject_type = ? AND subject_key = ?
                ORDER BY sort_order ASC, link_id ASC
                """,
                (st, sk),
            ).fetchall()
            signals = [_row_to_signal(r) for r in rows]

        return {
            "subject_type": st,
            "subject_key": sk,
            "note_markdown": note_markdown,
            "thesis": thesis,
            "updated_at": updated_at,
            "signals": signals,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def upsert_subject_note(
    subject_type: str,
    subject_key: str,
    note_markdown: str | None = None,
    *,
    thesis: Any = _UNSET,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotently save a subject's personal Markdown note and/or structured thesis."""
    st, sk = _validate_subject(subject_type, subject_key)
    if note_markdown is not None:
        text = str(note_markdown)
        if len(text) > 50000:
            raise ValueError("note_markdown exceeds 50000 characters")
    else:
        text = None

    normalized_thesis = _UNSET if thesis is _UNSET else _normalize_thesis(thesis)
    now_iso = _utc_now_iso()
    resolved = _resolve_app_db(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        ensure_research_notes_tables(conn)
        existing = conn.execute(
            "SELECT note_markdown, thesis_json FROM user_research_note_v1 WHERE subject_type = ? AND subject_key = ?",
            (st, sk),
        ).fetchone()
        final_markdown = text if text is not None else (str(existing["note_markdown"] or "") if existing else "")
        if normalized_thesis is _UNSET:
            final_thesis_json = existing["thesis_json"] if existing else None
            final_thesis = _normalize_thesis(final_thesis_json) if final_thesis_json else None
        elif normalized_thesis is None:
            final_thesis_json = None
            final_thesis = None
        else:
            final_thesis_json = json.dumps(normalized_thesis, ensure_ascii=False)
            final_thesis = normalized_thesis

        conn.execute(
            """
            INSERT INTO user_research_note_v1 (subject_type, subject_key, note_markdown, thesis_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(subject_type, subject_key)
            DO UPDATE SET note_markdown = excluded.note_markdown,
                          thesis_json = excluded.thesis_json,
                          updated_at = excluded.updated_at
            """,
            (st, sk, final_markdown, final_thesis_json, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "subject_type": st,
        "subject_key": sk,
        "note_markdown": final_markdown,
        "thesis": final_thesis,
        "updated_at": now_iso,
        "llm_calls": 0,
    }


def upsert_external_signal_link(
    subject_type: str,
    subject_key: str,
    *,
    source_category: str,
    source_key: str,
    display_label: str,
    rationale_note: str = "",
    sort_order: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotently create or update an external influence signal link for a subject."""
    st, sk = _validate_subject(subject_type, subject_key)
    sc = _validate_source_category(source_category)
    skey = str(source_key or "").strip()
    label = str(display_label or "").strip()
    rationale = str(rationale_note or "").strip()
    if not skey or len(skey) > 120:
        raise ValueError("source_key must be non-empty and <= 120 characters")
    if not label or len(label) > 120:
        raise ValueError("display_label must be non-empty and <= 120 characters")
    if len(rationale) > 500:
        raise ValueError("rationale_note must be <= 500 characters")

    now_iso = _utc_now_iso()
    resolved = _resolve_app_db(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        ensure_research_notes_tables(conn)
        conn.execute(
            """
            INSERT INTO user_external_signal_link_v1 (
                subject_type, subject_key, source_category, source_key,
                display_label, rationale_note, sort_order, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(subject_type, subject_key, source_category, source_key)
            DO UPDATE SET
                display_label = excluded.display_label,
                rationale_note = excluded.rationale_note,
                sort_order = excluded.sort_order,
                updated_at = excluded.updated_at
            """,
            (st, sk, sc, skey, label, rationale, int(sort_order), now_iso, now_iso),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT link_id, subject_type, subject_key, source_category, source_key,
                   display_label, rationale_note, sort_order, created_at, updated_at
            FROM user_external_signal_link_v1
            WHERE subject_type = ? AND subject_key = ?
              AND source_category = ? AND source_key = ?
            """,
            (st, sk, sc, skey),
        ).fetchone()
        assert row is not None
        signal = _row_to_signal(row)
    finally:
        conn.close()

    return {
        "signal": signal,
        "llm_calls": 0,
    }


def delete_external_signal_link(
    subject_type: str,
    subject_key: str,
    link_id: int,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Delete an external influence signal link scoped to (subject_type, subject_key)."""
    st, sk = _validate_subject(subject_type, subject_key)
    resolved = _resolve_app_db(db_path)
    if not resolved.is_file():
        return {"deleted": False, "link_id": int(link_id), "llm_calls": 0}

    conn = sqlite3.connect(str(resolved), timeout=30.0)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        if not _table_exists(conn, "user_external_signal_link_v1"):
            return {"deleted": False, "link_id": int(link_id), "llm_calls": 0}
        cur = conn.execute(
            """
            DELETE FROM user_external_signal_link_v1
            WHERE link_id = ? AND subject_type = ? AND subject_key = ?
            """,
            (int(link_id), st, sk),
        )
        conn.commit()
        deleted = cur.rowcount > 0
    finally:
        conn.close()

    return {
        "deleted": deleted,
        "link_id": int(link_id),
        "llm_calls": 0,
    }
