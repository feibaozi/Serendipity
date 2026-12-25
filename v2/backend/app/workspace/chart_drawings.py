"""Personal Chart Drawings & Annotations CRUD Service (SOP Package V1).

Persists user-drawn horizontal lines, trendlines, and price notes in
``user_chart_drawing_v1`` inside ``serendipity_app.sqlite``.

Invariants:
- Strictly parameterized SQL.
- ``list_chart_drawings()`` is strictly read-only (``?mode=ro``,
  ``writes_performed=False``, ``llm_calls=0``).
- Graceful degradation when ``user_chart_drawing_v1`` has not yet been migrated.
- Uses ``datetime.now(timezone.utc)`` exclusively.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, Sequence

from app.db import connection as db_connection
from app.market_cockpit.queries import normalize_qdc_symbol

VALID_DRAWING_TYPES: tuple[str, ...] = ("hline", "trendline", "price_note")
VALID_LINE_STYLES: tuple[str, ...] = ("solid", "dashed", "dotted")
VALID_PERIODS: tuple[str, ...] = ("1d", "1w", "1M", "1m", "5m", "15m", "30m", "60m")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path).resolve()
    return db_connection.get_v2_db_path().resolve()


def _table_exists(conn: sqlite3.Connection, table_name: str = "user_chart_drawing_v1") -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _norm_symbol(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        raise ValueError("symbol must be nonempty")
    sym, _ = normalize_qdc_symbol(s, asset_type="auto")
    return sym


def _validate_period(period: str | None) -> str:
    p = str(period or "1d").strip()
    if p not in VALID_PERIODS:
        raise ValueError(f"period must be one of {VALID_PERIODS}")
    return p


def _validate_drawing_type(drawing_type: str) -> str:
    dt = str(drawing_type or "").strip().lower()
    if dt not in VALID_DRAWING_TYPES:
        raise ValueError(f"drawing_type must be one of {VALID_DRAWING_TYPES}")
    return dt


def _validate_line_style(line_style: str | None) -> str:
    ls = str(line_style or "solid").strip().lower()
    if ls not in VALID_LINE_STYLES:
        raise ValueError(f"line_style must be one of {VALID_LINE_STYLES}")
    return ls


def _validate_label(label: str | None) -> str:
    cleaned = str(label or "").strip()
    if len(cleaned) > 120:
        raise ValueError("label length must be <= 120")
    return cleaned


def _validate_color(color: str | None) -> str:
    cleaned = str(color or "#f59e0b").strip()
    if not cleaned or len(cleaned) > 32:
        raise ValueError("color length must be 1..32")
    return cleaned


def _validate_points(points: Sequence[Any], drawing_type: str) -> list[dict[str, Any]]:
    if not isinstance(points, (list, tuple)) or len(points) < 1:
        raise ValueError("points must be a non-empty list")
    if drawing_type == "trendline" and len(points) < 2:
        raise ValueError("trendline requires at least 2 points")
    if len(points) > 16:
        raise ValueError("points count must be <= 16")

    cleaned: list[dict[str, Any]] = []
    for pt in points:
        if not isinstance(pt, dict):
            raise ValueError("each point must be a JSON object")
        raw_price = pt.get("price")
        if raw_price is None or isinstance(raw_price, bool):
            raise ValueError("each point requires a numeric price")
        try:
            price = float(raw_price)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid point price: {raw_price!r}") from exc
        if not math.isfinite(price):
            raise ValueError("point price must be finite")
        item: dict[str, Any] = {"price": round(price, 4)}
        if pt.get("time") is not None:
            t_str = str(pt["time"]).strip()
            if t_str:
                item["time"] = t_str[:32]
        cleaned.append(item)
    return cleaned


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        points = json.loads(row["points_json"] or "[]")
    except Exception:
        points = []
    return {
        "drawing_id": int(row["drawing_id"]),
        "symbol": str(row["symbol"]),
        "period": str(row["period"]),
        "drawing_type": str(row["drawing_type"]),
        "label": str(row["label"] or ""),
        "color": str(row["color"] or "#f59e0b"),
        "line_style": str(row["line_style"] or "solid"),
        "points": points,
        "visible": bool(int(row["visible"])),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_chart_drawings(
    symbol: str,
    *,
    period: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only listing of saved chart drawings for a symbol (0 LLM, 0 writes)."""
    sym = _norm_symbol(symbol)
    clean_period = _validate_period(period) if period and str(period).strip() else None

    target = _resolve_db_path(db_path)
    if not target.exists():
        return {
            "symbol": sym,
            "period": clean_period,
            "items": [],
            "count": 0,
            "table_ready": False,
            "writes_performed": False,
            "llm_calls": 0,
        }

    conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            return {
                "symbol": sym,
                "period": clean_period,
                "items": [],
                "count": 0,
                "table_ready": False,
                "writes_performed": False,
                "llm_calls": 0,
            }
        if clean_period:
            rows = conn.execute(
                """
                SELECT drawing_id, symbol, period, drawing_type, label, color, line_style,
                       points_json, visible, created_at, updated_at
                FROM user_chart_drawing_v1
                WHERE symbol = ? AND period = ?
                ORDER BY drawing_id ASC
                """,
                (sym, clean_period),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT drawing_id, symbol, period, drawing_type, label, color, line_style,
                       points_json, visible, created_at, updated_at
                FROM user_chart_drawing_v1
                WHERE symbol = ?
                ORDER BY drawing_id ASC
                """,
                (sym,),
            ).fetchall()
        items = [_row_to_dict(r) for r in rows]
        return {
            "symbol": sym,
            "period": clean_period,
            "items": items,
            "count": len(items),
            "table_ready": True,
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()


def create_chart_drawing(
    symbol: str,
    *,
    period: str = "1d",
    drawing_type: str,
    label: str = "",
    color: str = "#f59e0b",
    line_style: str = "solid",
    points: Sequence[Any],
    visible: bool = True,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a chart drawing record in ``user_chart_drawing_v1``."""
    sym = _norm_symbol(symbol)
    clean_period = _validate_period(period)
    clean_type = _validate_drawing_type(drawing_type)
    clean_label = _validate_label(label)
    clean_color = _validate_color(color)
    clean_style = _validate_line_style(line_style)
    clean_points = _validate_points(points, clean_type)
    now = _utc_now_iso()

    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_chart_drawing_v1' does not exist yet. "
                "Please run migrate_chart_drawings_table.py first."
            )
        cur = conn.execute(
            """
            INSERT INTO user_chart_drawing_v1
                (symbol, period, drawing_type, label, color, line_style, points_json, visible, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                sym,
                clean_period,
                clean_type,
                clean_label,
                clean_color,
                clean_style,
                json.dumps(clean_points, ensure_ascii=False),
                1 if visible else 0,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT drawing_id, symbol, period, drawing_type, label, color, line_style,
                   points_json, visible, created_at, updated_at
            FROM user_chart_drawing_v1
            WHERE drawing_id = ?
            """,
            (cur.lastrowid,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def update_chart_drawing(
    drawing_id: int,
    *,
    period: str | None = None,
    label: str | None = None,
    color: str | None = None,
    line_style: str | None = None,
    points: Sequence[Any] | None = None,
    visible: bool | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Update an existing chart drawing by ``drawing_id``."""
    did = int(drawing_id)
    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_chart_drawing_v1' does not exist yet. "
                "Please run migrate_chart_drawings_table.py first."
            )
        existing = conn.execute(
            """
            SELECT drawing_id, symbol, period, drawing_type, label, color, line_style,
                   points_json, visible, created_at, updated_at
            FROM user_chart_drawing_v1
            WHERE drawing_id = ?
            """,
            (did,),
        ).fetchone()
        if existing is None:
            raise ValueError(f"Chart drawing not found: drawing_id={did}")

        dtype = str(existing["drawing_type"])
        new_period = _validate_period(period) if period is not None else str(existing["period"])
        new_label = _validate_label(label) if label is not None else str(existing["label"] or "")
        new_color = _validate_color(color) if color is not None else str(existing["color"] or "#f59e0b")
        new_style = _validate_line_style(line_style) if line_style is not None else str(existing["line_style"] or "solid")
        new_points_json = (
            json.dumps(_validate_points(points, dtype), ensure_ascii=False)
            if points is not None
            else str(existing["points_json"])
        )
        new_visible = (1 if visible else 0) if visible is not None else int(existing["visible"])
        now = _utc_now_iso()

        conn.execute(
            """
            UPDATE user_chart_drawing_v1
            SET period = ?, label = ?, color = ?, line_style = ?, points_json = ?, visible = ?, updated_at = ?
            WHERE drawing_id = ?
            """,
            (new_period, new_label, new_color, new_style, new_points_json, new_visible, now, did),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT drawing_id, symbol, period, drawing_type, label, color, line_style,
                   points_json, visible, created_at, updated_at
            FROM user_chart_drawing_v1
            WHERE drawing_id = ?
            """,
            (did,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def delete_chart_drawing(drawing_id: int, *, db_path: str | Path | None = None) -> dict[str, Any]:
    """Delete a chart drawing by ``drawing_id``."""
    did = int(drawing_id)
    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_chart_drawing_v1' does not exist yet. "
                "Please run migrate_chart_drawings_table.py first."
            )
        cur = conn.execute("DELETE FROM user_chart_drawing_v1 WHERE drawing_id = ?", (did,))
        conn.commit()
        if cur.rowcount == 0:
            raise ValueError(f"Chart drawing not found: drawing_id={did}")
        return {"deleted": True, "drawing_id": did, "llm_calls": 0}
    finally:
        conn.close()
