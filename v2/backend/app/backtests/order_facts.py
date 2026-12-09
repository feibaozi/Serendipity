"""Explicit order-level facts attached to one persisted backtest run."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_sources.router import normalize_stock_code
from app.db.connection import get_conn, init_db


DATA_VERSION = "order_fact_v1"
ORDER_SIDES = {"entry", "exit"}
ORDER_STATUSES = {"filled", "partial", "rejected", "unknown"}
_STATUS_ALIASES = {
    "filled": "filled",
    "fill": "filled",
    "complete": "filled",
    "completed": "filled",
    "成交": "filled",
    "partial": "partial",
    "partially_filled": "partial",
    "部分成交": "partial",
    "rejected": "rejected",
    "reject": "rejected",
    "拒单": "rejected",
    "unknown": "unknown",
    "pending": "unknown",
    "open": "unknown",
}


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    elif len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _number(value: Any, field: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if number < 0:
        raise ValueError(f"{field} must be non-negative")
    return number


def _normalize_status(value: Any) -> str:
    raw = str(value or "").strip().lower()
    status = _STATUS_ALIASES.get(raw)
    if status is None:
        raise ValueError(f"Unsupported order_status: {value!r}")
    return status


def normalize_order_fact(
    record: dict[str, Any],
    *,
    source_id: str,
    data_version: str = DATA_VERSION,
    quality_status: str = "observed",
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("order fact record must be an object")
    order_id = str(record.get("order_id") or record.get("id") or "").strip()
    if not order_id:
        raise ValueError("order_id is required")
    stock_code = normalize_stock_code(record.get("stock_code") or record.get("ts_code"))
    if len(stock_code) != 6 or not stock_code.isdigit():
        raise ValueError(f"Invalid stock_code: {stock_code!r}")
    order_side = str(record.get("order_side") or record.get("side") or "").strip().lower()
    if order_side not in ORDER_SIDES:
        raise ValueError(f"Unsupported order_side: {order_side!r}")
    order_quantity = _number(record.get("order_quantity"), "order_quantity")
    filled_quantity = _number(record.get("filled_quantity"), "filled_quantity")
    if order_quantity is not None and filled_quantity is not None and filled_quantity > order_quantity:
        raise ValueError("filled_quantity cannot exceed order_quantity")
    raw_json = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return {
        "order_id": order_id,
        "stock_code": stock_code,
        "order_side": order_side,
        "trade_date": _normalize_date(record.get("trade_date") or record.get("order_date")),
        "order_timestamp": str(record.get("order_timestamp") or "") or None,
        "order_status": _normalize_status(record.get("order_status")),
        "order_quantity": order_quantity,
        "filled_quantity": filled_quantity,
        "average_fill_price": _number(record.get("average_fill_price"), "average_fill_price"),
        "queue_position": _number(record.get("queue_position"), "queue_position"),
        "matched_volume": _number(record.get("matched_volume"), "matched_volume"),
        "partial_fill_rule": str(record.get("partial_fill_rule") or "") or None,
        "source_id": str(source_id or "").strip(),
        "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(),
        "data_version": str(data_version or DATA_VERSION),
        "quality_status": str(quality_status or "unknown"),
        "raw_json": raw_json,
    }


def _ensure_run(run_id: str) -> None:
    conn = get_conn()
    try:
        row = conn.execute("SELECT 1 FROM backtest_run_v2 WHERE run_id=?", (run_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError("Backtest run not found")


def persist_order_facts(
    run_id: str,
    records: list[dict[str, Any]],
    *,
    source_id: str,
    data_version: str = DATA_VERSION,
    quality_status: str = "observed",
    fetched_at: str | None = None,
) -> dict[str, Any]:
    if not str(source_id or "").strip():
        raise ValueError("source_id is required")
    init_db()
    _ensure_run(run_id)
    normalized: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_order_fact(
                    record,
                    source_id=source_id,
                    data_version=data_version,
                    quality_status=quality_status,
                    fetched_at=fetched_at,
                )
            )
        except ValueError as exc:
            errors.append({"index": index, "error": str(exc)})

    missing_fields: set[str] = set()
    for row in normalized:
        if not row.get("order_timestamp"):
            missing_fields.add("order_timestamp")
        if row.get("order_quantity") is None:
            missing_fields.add("order_quantity")
        if row.get("filled_quantity") is None:
            missing_fields.add("filled_quantity")
        if row.get("queue_position") is None and row.get("matched_volume") is None:
            missing_fields.add("queue_evidence")
        if not row.get("partial_fill_rule"):
            missing_fields.add("partial_fill_rule")
    missing_fields = sorted(missing_fields)
    fetch_status = "passed" if not errors else ("partial" if normalized else "failed")
    effective_fetched_at = fetched_at or datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO backtest_order_fact_v2
            (run_id, order_id, stock_code, order_side, trade_date, order_timestamp,
             order_status, order_quantity, filled_quantity, average_fill_price,
             queue_position, matched_volume, partial_fill_rule, source_id, fetched_at,
             data_version, quality_status, raw_json)
            VALUES
            (:run_id, :order_id, :stock_code, :order_side, :trade_date, :order_timestamp,
             :order_status, :order_quantity, :filled_quantity, :average_fill_price,
             :queue_position, :matched_volume, :partial_fill_rule, :source_id, :fetched_at,
             :data_version, :quality_status, :raw_json)
            ON CONFLICT(run_id, order_id, source_id) DO UPDATE SET
                stock_code=excluded.stock_code,
                order_side=excluded.order_side,
                trade_date=excluded.trade_date,
                order_timestamp=excluded.order_timestamp,
                order_status=excluded.order_status,
                order_quantity=excluded.order_quantity,
                filled_quantity=excluded.filled_quantity,
                average_fill_price=excluded.average_fill_price,
                queue_position=excluded.queue_position,
                matched_volume=excluded.matched_volume,
                partial_fill_rule=excluded.partial_fill_rule,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            [{**row, "run_id": run_id, "fetched_at": effective_fetched_at} for row in normalized],
        )
        conn.execute(
            """
            INSERT INTO backtest_order_fact_coverage_v2
            (run_id, source_id, fetch_status, row_count, fetched_at,
             quality_status, missing_fields_json, error_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, source_id) DO UPDATE SET
                fetch_status=excluded.fetch_status,
                row_count=excluded.row_count,
                fetched_at=excluded.fetched_at,
                quality_status=excluded.quality_status,
                missing_fields_json=excluded.missing_fields_json,
                error_message=excluded.error_message
            """,
            (
                run_id,
                source_id,
                fetch_status,
                len(normalized),
                effective_fetched_at,
                quality_status if fetch_status == "passed" else fetch_status,
                json.dumps(missing_fields, ensure_ascii=False),
                json.dumps(errors, ensure_ascii=False) if errors else None,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "run_id": run_id,
        "source_id": source_id,
        "fetch_status": fetch_status,
        "written_count": len(normalized),
        "error_count": len(errors),
        "missing_fields": missing_fields,
        "errors": errors,
        "writes_performed": True,
    }


def list_order_facts(run_id: str) -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM backtest_order_fact_v2 WHERE run_id=? ORDER BY trade_date, stock_code, order_side, order_id",
            (run_id,),
        ).fetchall()
        coverage = conn.execute(
            "SELECT * FROM backtest_order_fact_coverage_v2 WHERE run_id=? ORDER BY source_id",
            (run_id,),
        ).fetchall()
    finally:
        conn.close()
    return {
        "run_id": run_id,
        "facts": [dict(row) for row in rows],
        "coverage": [dict(row) for row in coverage],
        "fact_count": len(rows),
        "coverage_count": len(coverage),
    }
