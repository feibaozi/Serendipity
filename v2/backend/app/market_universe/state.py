from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from typing import Any

from app.db.connection import get_conn, init_db


_FAILED_QUALITY = {"fail", "failed", "invalid", "rejected", "error"}
_QUALITY_ORDER = {
    "verified": 5,
    "passed": 5,
    "ok": 4,
    "warning": 3,
    "degraded": 2,
    "unknown": 1,
}


def _pick(record: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = record.get(key)
        if value not in (None, ""):
            return value
    return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_date(value: str | date | datetime, *, field_name: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    elif "/" in raw:
        parts = raw.split("/")
        if len(parts) == 3:
            raw = "-".join(part.zfill(2) for part in parts)
    if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
        raw = raw[:10]
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _optional_date(value: Any, *, field_name: str) -> str | None:
    if value in (None, ""):
        return None
    return _as_date(value, field_name=field_name).isoformat()


def _normalize_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _normalize_status(value: Any) -> str | None:
    raw = str(value or "").strip().lower()
    if not raw:
        return None
    if raw in {"l", "listed", "list"}:
        return "L"
    if raw in {"d", "delisted", "delist"}:
        return "D"
    if raw in {"p", "paused", "suspended", "suspend"}:
        return "P"
    return raw.upper()


def _coerce_flag(value: Any) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(bool(value))
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "y", "st"}:
        return 1
    if raw in {"0", "false", "no", "n"}:
        return 0
    return None


def _is_st_name(value: Any) -> bool:
    raw = str(value or "").strip().upper().replace(" ", "")
    return raw.startswith("ST") or raw.startswith("*ST")


def _json(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
    )


def _entity_id(stock_code: str, record: dict[str, Any]) -> str:
    explicit = str(_pick(record, "entity_id") or "").strip()
    if explicit:
        return explicit
    ts_code = str(_pick(record, "ts_code") or "").strip().upper()
    if re.fullmatch(r"\d{6}\.[A-Z]+", ts_code):
        return f"stock:{ts_code}"
    exchange = str(_pick(record, "exchange", "market") or "").strip().upper()
    suffix = {"SSE": "SH", "SH": "SH", "SZSE": "SZ", "SZ": "SZ", "BSE": "BJ", "BJ": "BJ"}.get(
        exchange, "CN"
    )
    return f"stock:{stock_code}.{suffix}"


def normalize_stock_master_history_record(
    record: dict[str, Any],
    *,
    as_of_date: str | date | datetime | None,
    source_id: str,
    source_run_id: str | None = None,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    """Normalize one source observation without inventing missing historical state."""
    if not isinstance(record, dict):
        raise ValueError("stock master history record must be an object")
    if not str(source_id or "").strip():
        raise ValueError("source_id is required")
    stock_code = _normalize_code(
        _pick(record, "stock_code", "stock_symbol", "ts_code", "symbol", "code")
    )
    if not re.fullmatch(r"\d{6}", stock_code):
        raise ValueError("stock master history record needs a valid six-digit stock_code")

    record_as_of_date = _pick(record, "as_of_date") or as_of_date
    if record_as_of_date is None:
        raise ValueError("as_of_date is required")
    observed_date = _as_date(record_as_of_date, field_name="as_of_date").isoformat()
    name = _pick(record, "canonical_name", "stock_name", "name", "name_cn")
    canonical_name = str(name).strip() if name is not None else None

    is_st = _coerce_flag(_pick(record, "is_st", "st_flag", "is_st_stock"))
    if is_st is None and canonical_name:
        is_st = int(_is_st_name(canonical_name))
    list_status = _normalize_status(_pick(record, "list_status", "status"))
    is_suspended = _coerce_flag(
        _pick(record, "is_suspended", "suspended", "suspend_flag", "suspend_status")
    )
    if is_suspended is None and list_status == "P":
        is_suspended = 1

    return {
        "stock_code": stock_code,
        "entity_id": _entity_id(stock_code, record),
        "as_of_date": observed_date,
        "canonical_name": canonical_name or None,
        "list_status": list_status,
        "is_st": is_st,
        "is_suspended": is_suspended,
        "list_date": _optional_date(
            _pick(record, "list_date", "ipo_date"), field_name="list_date"
        ),
        "delist_date": _optional_date(
            _pick(record, "delist_date", "delisting_date"), field_name="delist_date"
        ),
        "source_id": str(source_id).strip(),
        "source_run_id": source_run_id,
        "fetched_at": fetched_at or _now(),
        "data_version": str(data_version or "v0"),
        "quality_status": str(quality_status or "unknown").strip().lower() or "unknown",
        "raw_json": _json(record),
    }


def upsert_stock_master_history_records(
    records: list[dict[str, Any]],
    *,
    as_of_date: str | date | datetime | None = None,
    source_id: str,
    source_run_id: str | None = None,
    fetched_at: str | None = None,
    data_version: str = "v0",
    quality_status: str = "unknown",
) -> dict[str, Any]:
    normalized: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, record in enumerate(records or []):
        try:
            normalized.append(
                normalize_stock_master_history_record(
                    record,
                    as_of_date=as_of_date,
                    source_id=source_id,
                    source_run_id=source_run_id,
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
        conn.executemany(
            """
            INSERT INTO stock_master_history_v2
            (stock_code, entity_id, as_of_date, canonical_name, list_status,
             is_st, is_suspended, list_date, delist_date, source_id, source_run_id,
             fetched_at, data_version, quality_status, raw_json)
            VALUES
            (:stock_code, :entity_id, :as_of_date, :canonical_name, :list_status,
             :is_st, :is_suspended, :list_date, :delist_date, :source_id, :source_run_id,
             :fetched_at, :data_version, :quality_status, :raw_json)
            ON CONFLICT(stock_code, as_of_date, source_id) DO UPDATE SET
                entity_id=excluded.entity_id,
                canonical_name=excluded.canonical_name,
                list_status=excluded.list_status,
                is_st=excluded.is_st,
                is_suspended=excluded.is_suspended,
                list_date=excluded.list_date,
                delist_date=excluded.delist_date,
                source_run_id=excluded.source_run_id,
                fetched_at=excluded.fetched_at,
                data_version=excluded.data_version,
                quality_status=excluded.quality_status,
                raw_json=excluded.raw_json
            """,
            normalized,
        )
        conn.commit()
    finally:
        conn.close()

    observed_dates = sorted({row["as_of_date"] for row in normalized})
    return {
        "source_id": source_id,
        "as_of_date": (
            _as_date(as_of_date, field_name="as_of_date").isoformat()
            if as_of_date is not None
            else (observed_dates[0] if len(observed_dates) == 1 else None)
        ),
        "as_of_dates": observed_dates,
        "received_count": len(records or []),
        "written_count": len(normalized),
        "skipped_count": len(skipped),
        "skipped": skipped,
        "stock_count": len({row["stock_code"] for row in normalized}),
    }


def _history_row_is_listed(row: dict[str, Any]) -> bool:
    """Return whether the row's listing boundary includes its observation date."""

    observed = _as_date(row.get("as_of_date"), field_name="as_of_date")
    list_date = _optional_date(row.get("list_date"), field_name="list_date")
    delist_date = _optional_date(row.get("delist_date"), field_name="delist_date")
    status = _normalize_status(row.get("list_status"))
    if list_date and list_date > observed.isoformat():
        return False
    if delist_date and delist_date < observed.isoformat():
        return False
    return status not in {"D", "DELISTED", "DELIST"}


def verify_stock_master_history_records(
    *,
    source_id: str,
    source_run_id: str | None = None,
    as_of_dates: list[str | date | datetime] | None = None,
    write: bool = False,
) -> dict[str, Any]:
    """Verify materialized state evidence before promoting it to strict quality.

    Active historical members need ST and suspension facts plus the evidence
    captured by the materializer. Names are display labels. Symbols outside
    the listing boundary are verified from listing dates only because active
    state fields do not apply to them on the requested date.
    """

    init_db()
    date_values = sorted(
        {
            _as_date(value, field_name="as_of_date").isoformat()
            for value in as_of_dates or []
        }
    )
    clauses = ["source_id=?"]
    params: list[Any] = [str(source_id).strip()]
    if source_run_id:
        clauses.append("source_run_id=?")
        params.append(source_run_id)
    if date_values:
        placeholders = ",".join("?" for _ in date_values)
        clauses.append(f"as_of_date IN ({placeholders})")
        params.extend(date_values)

    conn = get_conn()
    try:
        rows = [dict(row) for row in conn.execute(
            f"SELECT * FROM stock_master_history_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY as_of_date, stock_code",
            params,
        ).fetchall()]
    finally:
        conn.close()

    checked_at = _now()
    results: list[dict[str, Any]] = []
    for row in rows:
        reasons: list[str] = []
        listed = _history_row_is_listed(row)
        try:
            evidence = json.loads(row.get("raw_json") or "{}")
        except (TypeError, json.JSONDecodeError):
            evidence = {}
            reasons.append("raw_evidence_invalid")
        if not isinstance(evidence, dict):
            evidence = {}
        raw_evidence = evidence.get("raw_evidence")
        if not isinstance(raw_evidence, dict):
            raw_evidence = {}

        if listed:
            if not raw_evidence:
                reasons.append("raw_evidence_missing")
            if row.get("is_st") not in (0, 1):
                reasons.append("st_state_unknown")
            if row.get("is_suspended") not in (0, 1):
                reasons.append("suspension_state_unknown")
            if not isinstance(raw_evidence.get("st_membership_on_date"), bool):
                reasons.append("st_evidence_missing")
            suspension_source = str(raw_evidence.get("suspension_source") or "")
            if suspension_source in {
                "suspend_d_daily_conflict",
                "suspend_d_conflict",
                "no_daily_quote_or_suspend_event",
                "not_listed_or_delisted",
            }:
                reasons.append("suspension_evidence_unresolved")
            if row.get("is_suspended") == 1 and suspension_source not in {
                "suspend_d_plus_daily_absence",
                "suspend_d_conflict_no_daily_reference",
            }:
                reasons.append("suspension_event_mismatch")
            if row.get("is_suspended") == 0 and suspension_source not in {
                "daily_quote_reference",
                "suspend_d_intraday_plus_daily_reference",
                "suspend_d_conflict_plus_daily_reference",
                "historical_code_alias_plus_daily_reference",
            }:
                reasons.append("daily_quote_evidence_missing")
            if row.get("is_st") != int(bool(raw_evidence.get("st_membership_on_date"))):
                reasons.append("st_state_evidence_mismatch")
        elif not (
            row.get("list_date")
            or row.get("delist_date")
            or _normalize_status(row.get("list_status")) in {"D", "DELISTED", "DELIST"}
        ):
            reasons.append("listing_boundary_missing")

        status = "verified" if not reasons else "partial"
        evidence["verification"] = {
            "verification_version": "history_state_verification_v1",
            "status": status,
            "checked_at": checked_at,
            "listed_on_as_of_date": listed,
            "blocking_reasons": reasons,
        }
        results.append({
            "stock_code": row["stock_code"],
            "as_of_date": row["as_of_date"],
            "status": status,
            "blocking_reasons": reasons,
            "raw_json": _json(evidence),
        })

    if write and results:
        conn = get_conn()
        try:
            conn.executemany(
                "UPDATE stock_master_history_v2 SET quality_status=?, raw_json=? "
                "WHERE stock_code=? AND as_of_date=? AND source_id=?",
                [
                    (item["status"], item["raw_json"], item["stock_code"], item["as_of_date"], source_id)
                    for item in results
                ],
            )
            conn.commit()
        finally:
            conn.close()

    by_date: dict[str, dict[str, int]] = {}
    for item in results:
        summary = by_date.setdefault(item["as_of_date"], {"total": 0, "verified": 0, "partial": 0})
        summary["total"] += 1
        summary[item["status"]] += 1
    failures = [item for item in results if item["status"] != "verified"]
    return {
        "source_id": source_id,
        "source_run_id": source_run_id,
        "requested_dates": date_values,
        "write": bool(write),
        "row_count": len(results),
        "verified_count": len(results) - len(failures),
        "partial_count": len(failures),
        "strict_ready": bool(results) and not failures,
        "blocking_reasons": sorted({reason for item in failures for reason in item["blocking_reasons"]}),
        "by_date": by_date,
    }


def list_stock_master_history(
    *,
    stock_code: str | None = None,
    as_of_date: str | date | datetime | None = None,
    source_id: str | None = None,
    start_date: str | date | datetime | None = None,
    end_date: str | date | datetime | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if stock_code:
        clauses.append("stock_code=?")
        params.append(_normalize_code(stock_code))
    if as_of_date is not None:
        clauses.append("as_of_date=?")
        params.append(_as_date(as_of_date, field_name="as_of_date").isoformat())
    if source_id:
        clauses.append("source_id=?")
        params.append(source_id)
    if start_date is not None:
        clauses.append("as_of_date>=?")
        params.append(_as_date(start_date, field_name="start_date").isoformat())
    if end_date is not None:
        clauses.append("as_of_date<=?")
        params.append(_as_date(end_date, field_name="end_date").isoformat())

    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM stock_master_history_v2
            {where}
            ORDER BY as_of_date DESC, stock_code, fetched_at DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_preferred_stock_master_history(
    stock_code: str,
    as_of_date: str | date | datetime,
) -> dict[str, Any] | None:
    init_db()
    observed_date = _as_date(as_of_date, field_name="as_of_date").isoformat()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM stock_master_history_v2
            WHERE stock_code=? AND as_of_date=?
            ORDER BY CASE LOWER(quality_status)
                WHEN 'verified' THEN 5
                WHEN 'passed' THEN 5
                WHEN 'ok' THEN 4
                WHEN 'warning' THEN 3
                WHEN 'degraded' THEN 2
                WHEN 'unknown' THEN 1
                ELSE 0 END DESC,
                fetched_at DESC, source_id
            LIMIT 1
            """,
            (_normalize_code(stock_code), observed_date),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_preferred_stock_master_history_map(
    stock_codes: list[str],
    as_of_date: str | date | datetime,
) -> dict[str, dict[str, Any]]:
    """Load the best source observation for many stocks with one database session."""
    codes = sorted({_normalize_code(code) for code in stock_codes if re.fullmatch(r"\d{6}", _normalize_code(code))})
    if not codes:
        return {}
    init_db()
    observed_date = _as_date(as_of_date, field_name="as_of_date").isoformat()
    preferred: dict[str, tuple[tuple[int, str, str], dict[str, Any]]] = {}
    conn = get_conn()
    try:
        for offset in range(0, len(codes), 800):
            chunk = codes[offset:offset + 800]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT * FROM stock_master_history_v2
                WHERE as_of_date=? AND stock_code IN ({placeholders})
                """,
                [observed_date, *chunk],
            ).fetchall()
            for row in rows:
                item = dict(row)
                key = (
                    _QUALITY_ORDER.get(str(item.get("quality_status") or "unknown").lower(), 0),
                    str(item.get("fetched_at") or ""),
                    str(item.get("source_id") or ""),
                )
                current = preferred.get(item["stock_code"])
                if current is None or key > current[0]:
                    preferred[item["stock_code"]] = (key, item)
    finally:
        conn.close()
    return {stock_code: item for stock_code, (_, item) in preferred.items()}


def get_stock_master_history_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT as_of_date) AS date_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(as_of_date) AS min_as_of_date,
                   MAX(as_of_date) AS max_as_of_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   SUM(CASE WHEN canonical_name IS NULL OR canonical_name='' THEN 1 ELSE 0 END) AS missing_name_count,
                   SUM(CASE WHEN list_status IS NULL OR list_status='' THEN 1 ELSE 0 END) AS missing_list_status_count,
                   SUM(CASE WHEN is_st IS NULL THEN 1 ELSE 0 END) AS unknown_st_count,
                   SUM(CASE WHEN is_suspended IS NULL THEN 1 ELSE 0 END) AS unknown_suspended_count
            FROM stock_master_history_v2
            """
        ).fetchone()
        quality_rows = conn.execute(
            """
            SELECT quality_status, COUNT(*) AS row_count
            FROM stock_master_history_v2
            GROUP BY quality_status ORDER BY quality_status
            """
        ).fetchall()
    finally:
        conn.close()

    result = dict(summary)
    row_count = result.get("row_count") or 0
    for field in (
        "missing_name_count",
        "missing_list_status_count",
        "unknown_st_count",
        "unknown_suspended_count",
    ):
        result[field] = result.get(field) or 0
        result[field.replace("_count", "_rate")] = (
            round(result[field] / row_count * 100, 4) if row_count else 0
        )
    result["quality_counts"] = [dict(row) for row in quality_rows]
    result["failed_quality_count"] = sum(
        int(row["row_count"] or 0)
        for row in result["quality_counts"]
        if str(row["quality_status"] or "").lower() in _FAILED_QUALITY
    )
    result["strict_quality_count"] = sum(
        int(row["row_count"] or 0)
        for row in result["quality_counts"]
        if str(row["quality_status"] or "").lower() in {"passed", "verified"}
    )
    result["non_strict_quality_count"] = max(
        0,
        int(row_count) - int(result["strict_quality_count"] or 0),
    )
    result["coverage_status"] = (
        "ready"
        if row_count
        and not result["failed_quality_count"]
        and result["strict_quality_count"] == row_count
        and not result["unknown_st_count"]
        and not result["unknown_suspended_count"]
        else "warning"
    )
    return result
