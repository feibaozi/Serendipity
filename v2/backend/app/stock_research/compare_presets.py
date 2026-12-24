"""Personal Compare Preset CRUD Service (SOP Wave 1 · Package C2).

Persists user-saved multi-asset comparison presets in ``user_compare_preset_v1``
inside ``serendipity_app.sqlite``.

Invariants:
- Strictly parameterized SQL.
- ``list_compare_presets()`` is strictly read-only (``?mode=ro``,
  ``writes_performed=False``, ``llm_calls=0``).
- Graceful handling if ``user_compare_preset_v1`` has not yet been migrated.
- Uses ``datetime.now(timezone.utc)`` exclusively.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Sequence

from app.db import connection as db_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path).resolve()
    return db_connection.get_v2_db_path().resolve()


def _table_exists(conn: sqlite3.Connection, table_name: str = "user_compare_preset_v1") -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _validate_name(name: str) -> str:
    cleaned = str(name or "").strip()
    if not cleaned:
        raise ValueError("Preset name must be nonempty")
    if len(cleaned) > 80:
        raise ValueError("Preset name length must be <= 80")
    return cleaned


def _validate_description(description: str | None) -> str:
    cleaned = str(description or "").strip()
    if len(cleaned) > 400:
        raise ValueError("Preset description length must be <= 400")
    return cleaned


def _validate_symbols(symbols: Sequence[Any]) -> list[Any]:
    if not isinstance(symbols, (list, tuple)) or len(symbols) < 1:
        raise ValueError("Preset symbols must be a non-empty list")
    if len(symbols) > 200:
        raise ValueError("Preset symbols count must be <= 200")
    cleaned: list[Any] = []
    for item in symbols:
        if isinstance(item, str):
            s = item.strip()
            if s:
                cleaned.append(s)
        elif isinstance(item, dict) and str(item.get("symbol") or "").strip():
            cleaned.append(
                {
                    "symbol": str(item["symbol"]).strip(),
                    "asset_type": str(item.get("asset_type") or "auto").strip().lower(),
                }
            )
    if not cleaned:
        raise ValueError("Preset symbols must contain at least 1 valid entry")
    return cleaned


def _validate_metrics(metrics: Sequence[str] | None) -> list[str]:
    if metrics is None:
        return []
    if not isinstance(metrics, (list, tuple)):
        raise ValueError("Preset metrics must be a list of strings")
    if len(metrics) > 100:
        raise ValueError("Preset metrics count must be <= 100")
    return [str(m).strip() for m in metrics if str(m).strip()]


def _validate_config(config: dict[str, Any] | None) -> dict[str, Any]:
    if config is None:
        return {}
    if not isinstance(config, dict):
        raise ValueError("Preset config must be a JSON object")
    return config


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        symbols = json.loads(row["symbols_json"] or "[]")
    except Exception:
        symbols = []
    try:
        metrics = json.loads(row["metrics_json"] or "[]")
    except Exception:
        metrics = []
    try:
        config = json.loads(row["config_json"] or "{}")
    except Exception:
        config = {}
    return {
        "preset_id": int(row["preset_id"]),
        "name": str(row["name"]),
        "description": str(row["description"] or ""),
        "symbols": symbols,
        "metrics": metrics,
        "config": config,
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def list_compare_presets(*, db_path: str | Path | None = None) -> dict[str, Any]:
    """Read-only listing of saved user compare presets (0 LLM, 0 writes)."""
    target = _resolve_db_path(db_path)
    if not target.exists():
        return {
            "items": [],
            "count": 0,
            "table_ready": False,
            "contract": {"writes_performed": False, "llm_calls": 0},
        }
    conn = sqlite3.connect(f"file:{target.as_posix()}?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            return {
                "items": [],
                "count": 0,
                "table_ready": False,
                "contract": {"writes_performed": False, "llm_calls": 0},
            }
        rows = conn.execute(
            """
            SELECT preset_id, name, description, symbols_json, metrics_json, config_json, created_at, updated_at
            FROM user_compare_preset_v1
            ORDER BY updated_at DESC, preset_id DESC
            """
        ).fetchall()
        items = [_row_to_dict(r) for r in rows]
        return {
            "items": items,
            "count": len(items),
            "table_ready": True,
            "contract": {"writes_performed": False, "llm_calls": 0},
        }
    finally:
        conn.close()


def create_compare_preset(
    name: str,
    *,
    description: str = "",
    symbols: Sequence[Any],
    metrics: Sequence[str] | None = None,
    config: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a new personal compare preset in ``user_compare_preset_v1``."""
    clean_name = _validate_name(name)
    clean_desc = _validate_description(description)
    clean_syms = _validate_symbols(symbols)
    clean_metrics = _validate_metrics(metrics)
    clean_cfg = _validate_config(config)
    now = _utc_now_iso()

    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_compare_preset_v1' does not exist yet. "
                "Please run migrate_compare_presets_table.py first."
            )
        try:
            cur = conn.execute(
                """
                INSERT INTO user_compare_preset_v1
                    (name, description, symbols_json, metrics_json, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_name,
                    clean_desc,
                    json.dumps(clean_syms, ensure_ascii=False),
                    json.dumps(clean_metrics, ensure_ascii=False),
                    json.dumps(clean_cfg, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Preset name already exists: {clean_name!r}") from exc

        row = conn.execute(
            """
            SELECT preset_id, name, description, symbols_json, metrics_json, config_json, created_at, updated_at
            FROM user_compare_preset_v1
            WHERE preset_id = ?
            """,
            (cur.lastrowid,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def update_compare_preset(
    preset_id: int,
    *,
    name: str | None = None,
    description: str | None = None,
    symbols: Sequence[Any] | None = None,
    metrics: Sequence[str] | None = None,
    config: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Update an existing personal compare preset by ``preset_id``."""
    pid = int(preset_id)
    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_compare_preset_v1' does not exist yet. "
                "Please run migrate_compare_presets_table.py first."
            )
        existing = conn.execute(
            """
            SELECT preset_id, name, description, symbols_json, metrics_json, config_json, created_at, updated_at
            FROM user_compare_preset_v1
            WHERE preset_id = ?
            """,
            (pid,),
        ).fetchone()
        if existing is None:
            raise ValueError(f"Compare preset not found: preset_id={pid}")

        new_name = _validate_name(name) if name is not None else str(existing["name"])
        new_desc = _validate_description(description) if description is not None else str(existing["description"] or "")
        new_syms_json = (
            json.dumps(_validate_symbols(symbols), ensure_ascii=False)
            if symbols is not None
            else str(existing["symbols_json"])
        )
        new_metrics_json = (
            json.dumps(_validate_metrics(metrics), ensure_ascii=False)
            if metrics is not None
            else str(existing["metrics_json"])
        )
        new_cfg_json = (
            json.dumps(_validate_config(config), ensure_ascii=False)
            if config is not None
            else str(existing["config_json"])
        )
        now = _utc_now_iso()

        try:
            conn.execute(
                """
                UPDATE user_compare_preset_v1
                SET name = ?, description = ?, symbols_json = ?, metrics_json = ?, config_json = ?, updated_at = ?
                WHERE preset_id = ?
                """,
                (new_name, new_desc, new_syms_json, new_metrics_json, new_cfg_json, now, pid),
            )
            conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Preset name already exists: {new_name!r}") from exc

        row = conn.execute(
            """
            SELECT preset_id, name, description, symbols_json, metrics_json, config_json, created_at, updated_at
            FROM user_compare_preset_v1
            WHERE preset_id = ?
            """,
            (pid,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def delete_compare_preset(preset_id: int, *, db_path: str | Path | None = None) -> dict[str, Any]:
    """Delete a personal compare preset by ``preset_id``."""
    pid = int(preset_id)
    target = _resolve_db_path(db_path)
    if not target.exists():
        raise ValueError(f"App database not found: {target}")

    conn = sqlite3.connect(str(target), timeout=30.0)
    try:
        if not _table_exists(conn):
            raise ValueError(
                "Table 'user_compare_preset_v1' does not exist yet. "
                "Please run migrate_compare_presets_table.py first."
            )
        cur = conn.execute("DELETE FROM user_compare_preset_v1 WHERE preset_id = ?", (pid,))
        conn.commit()
        if cur.rowcount == 0:
            raise ValueError(f"Compare preset not found: preset_id={pid}")
        return {"deleted": True, "preset_id": pid, "llm_calls": 0}
    finally:
        conn.close()
