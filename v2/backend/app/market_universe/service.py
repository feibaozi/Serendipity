from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import (
    get_official_history_scope,
    get_open_trade_dates,
    get_trade_calendar_quality,
)
from app.db.connection import get_conn, init_db
from app.market_universe.state import get_preferred_stock_master_history_map


DEFAULT_RULES: tuple[dict[str, Any], ...] = (
    {
        "rule_id": "ALL_A_LISTED",
        "rule_version": "v1.0",
        "rule_name": "All listed A-shares",
        "rule_type": "listed",
        "market": "A_SHARE",
        "definition": {
            "conditions": ["list_date <= as_of_date", "delist_date is null or delist_date >= as_of_date"],
            "include_st": True,
        },
    },
    {
        "rule_id": "TRADABLE_A",
        "rule_version": "v1.0",
        "rule_name": "Tradable A-shares",
        "rule_type": "tradable",
        "market": "A_SHARE",
        "definition": {
            "base_rule": "ALL_A_LISTED",
            "exclude": ["delisted", "suspended", "st_risk", "master_quality_failed"],
        },
    },
    {
        "rule_id": "RESEARCHABLE_A",
        "rule_version": "v1.0",
        "rule_name": "Researchable A-shares",
        "rule_type": "researchable",
        "market": "A_SHARE",
        "definition": {
            "base_rule": "TRADABLE_A",
            "require": ["canonical_name", "master_quality_not_failed"],
        },
    },
    {
        "rule_id": "BACKTEST_A",
        "rule_version": "v1.0",
        "rule_name": "Backtest A-shares",
        "rule_type": "backtest",
        "market": "A_SHARE",
        "definition": {
            "base_rule": "ALL_A_LISTED",
            "point_in_time": True,
            "exclude_future_listings": True,
        },
    },
)

_FAILED_QUALITY = {"fail", "failed", "invalid", "rejected", "error"}
_DELISTED_STATUS = {"d", "delisted", "delist"}
_SUSPENDED_STATUS = {"p", "paused", "suspended"}
_STATE_REQUIRED_FIELDS = ("list_status", "is_st", "is_suspended")
_STATE_FIELDS = (
    "canonical_name",
    "list_status",
    "is_st",
    "is_suspended",
    "list_date",
    "delist_date",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_date(value: str | date | datetime | None, *, field_name: str) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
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


def _normalize_code(value: Any) -> str:
    raw = str(value or "").strip().upper()
    match = re.search(r"(\d{6})", raw)
    return match.group(1) if match else raw


def _normalize_status(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"l", "listed", "list"}:
        return "L"
    if raw in _DELISTED_STATUS:
        return "D"
    if raw in _SUSPENDED_STATUS:
        return "P"
    return raw.upper() if raw else ""


def _normalize_exchange(value: Any, ts_code: Any, stock_code: str) -> str | None:
    raw = str(value or "").strip().upper()
    if raw in {"SSE", "SH", "XSHG"}:
        return "SSE"
    if raw in {"SZSE", "SZ", "XSHE"}:
        return "SZSE"
    if raw in {"BSE", "BJ", "BSEBJ"}:
        return "BSE"
    suffix = str(ts_code or "").strip().upper().split(".")[-1]
    if suffix in {"SH", "SSE"}:
        return "SSE"
    if suffix in {"SZ", "SZSE"}:
        return "SZSE"
    if suffix in {"BJ", "BSE"}:
        return "BSE"
    if stock_code.startswith(("688", "689", "600", "601", "603", "605")):
        return "SSE"
    if stock_code.startswith(("8", "4", "92")):
        return "BSE"
    if stock_code.startswith(("0", "2", "3")):
        return "SZSE"
    return None


def _infer_board(stock_code: str, raw_market: Any) -> str:
    market = str(raw_market or "").strip().lower()
    if "创业" in market or stock_code.startswith(("300", "301")):
        return "GEM"
    if "科创" in market or stock_code.startswith(("688", "689")):
        return "STAR"
    if "北交" in market or stock_code.startswith(("8", "4", "92")):
        return "BSE"
    return "MAIN"


def _entity_id(stock_code: str, ts_code: Any, exchange: str | None) -> str:
    raw = str(ts_code or "").strip().upper()
    if re.fullmatch(r"\d{6}\.[A-Z]+", raw):
        return f"stock:{raw}"
    suffix = {"SSE": "SH", "SZSE": "SZ", "BSE": "BJ"}.get(exchange or "", "CN")
    return f"stock:{stock_code}.{suffix}"


def _quality_rank(value: Any) -> int:
    raw = str(value or "").strip().lower()
    return {"verified": 4, "passed": 4, "ok": 3, "warning": 2, "degraded": 1}.get(raw, 0)


def _source_rank(value: Any) -> int:
    raw = str(value or "").strip().lower()
    if raw in {"tushare/stock_basic", "tushare_relay/stock_basic", "datahubco/stock_basic"}:
        return 5
    if "tushare" in raw:
        return 4
    return 2


def _is_failed_quality(value: Any) -> bool:
    return str(value or "").strip().lower() in _FAILED_QUALITY


def _is_st_name(value: Any) -> bool:
    raw = str(value or "").strip().upper().replace(" ", "")
    return raw.startswith("ST") or raw.startswith("*ST")


def _optional_date(value: Any, field_name: str) -> str | None:
    if value in (None, ""):
        return None
    try:
        return _as_date(value, field_name=field_name).isoformat()
    except ValueError:
        return None


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _snapshot_id(rule_id: str, rule_version: str, market: str, as_of_date: str) -> str:
    key = "|".join((rule_id, rule_version, market, as_of_date))
    return "uv2-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]


def ensure_default_universe_rules() -> dict[str, int]:
    init_db()
    now = _now()
    inserted = 0
    conn = get_conn()
    try:
        for rule in DEFAULT_RULES:
            before = conn.total_changes
            conn.execute(
                """
                INSERT OR IGNORE INTO market_universe_rule_v2
                (rule_id, rule_version, rule_name, rule_type, market,
                 definition_json, source_policy_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
                """,
                (
                    rule["rule_id"],
                    rule["rule_version"],
                    rule["rule_name"],
                    rule["rule_type"],
                    rule["market"],
                    _json(rule["definition"]),
                    _json({"primary": "stock_master_v2", "calendar": "trade_calendar_v2"}),
                    now,
                    now,
                ),
            )
            inserted += conn.total_changes - before
        conn.commit()
    finally:
        conn.close()
    return {"inserted_count": inserted, "rule_count": len(DEFAULT_RULES)}


def refresh_stock_master(*, source_run_id: str | None = None, stock_codes: list[str] | None = None) -> dict[str, Any]:
    codes = None
    if stock_codes is not None:
        codes = sorted({_normalize_code(code) for code in stock_codes})
        if not codes or any(not re.fullmatch(r"\d{6}", code) for code in codes):
            raise ValueError("stock_codes must contain valid stock codes")
    init_db()
    conn = get_conn()
    try:
        if codes is None:
            rows = [dict(row) for row in conn.execute("SELECT * FROM stock_basic_v2").fetchall()]
        else:
            rows = []
            for offset in range(0, len(codes), 800):
                chunk = codes[offset:offset + 800]
                placeholders = ",".join("?" for _ in chunk)
                rows.extend(dict(row) for row in conn.execute(
                    f"SELECT * FROM stock_basic_v2 WHERE stock_code IN ({placeholders})", chunk
                ).fetchall())
    finally:
        conn.close()

    grouped: dict[str, list[dict[str, Any]]] = {}
    skipped = 0
    for row in rows:
        code = _normalize_code(row.get("stock_code") or row.get("ts_code"))
        if not re.fullmatch(r"\d{6}", code):
            skipped += 1
            continue
        grouped.setdefault(code, []).append(row)

    now = _now()
    payload: list[dict[str, Any]] = []
    for stock_code, candidates in grouped.items():
        selected = sorted(
            candidates,
            key=lambda row: (
                bool(str(row.get("stock_name") or "").strip()),
                _source_rank(row.get("source_id")),
                _quality_rank(row.get("quality_status")),
                bool(str(row.get("ts_code") or "").strip()),
                str(row.get("fetched_at") or ""),
                -len(str(row.get("stock_name") or "").strip()),
                str(row.get("stock_name") or "").strip(),
            ),
            reverse=True,
        )[0]
        names = {
            str(row.get("stock_name") or "").strip()
            for row in candidates
            if str(row.get("stock_name") or "").strip()
        }
        canonical_name = str(selected.get("stock_name") or "").strip() or stock_code
        aliases = sorted(name for name in names if name != canonical_name)
        ts_code = str(selected.get("ts_code") or "").strip().upper() or None
        exchange = _normalize_exchange(selected.get("exchange"), ts_code, stock_code)
        list_status = _normalize_status(selected.get("list_status"))
        quality_status = str(selected.get("quality_status") or "unknown").strip().lower() or "unknown"
        payload.append(
            {
                "entity_id": _entity_id(stock_code, ts_code, exchange),
                "stock_code": stock_code,
                "ts_code": ts_code,
                "canonical_name": canonical_name,
                "name_aliases_json": _json(aliases),
                "exchange": exchange,
                "market": "A_SHARE",
                "board": _infer_board(stock_code, selected.get("market")),
                "industry_code": selected.get("industry"),
                "list_status": list_status or None,
                "list_date": _optional_date(selected.get("list_date"), "list_date"),
                "delist_date": _optional_date(selected.get("delist_date"), "delist_date"),
                "is_st": int(_is_st_name(canonical_name)),
                "data_version": str(selected.get("data_version") or "v0"),
                "source_id": str(selected.get("source_id") or "unknown/stock_basic"),
                "fetched_at": str(selected.get("fetched_at") or now),
                "source_run_id": source_run_id,
                "quality_status": quality_status,
                "updated_at": now,
            }
        )

    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_master_v2
            (entity_id, stock_code, ts_code, canonical_name, name_aliases_json,
             exchange, market, board, industry_code, list_status, list_date,
             delist_date, is_st, data_version, source_id, fetched_at,
             source_run_id, quality_status, updated_at)
            VALUES
            (:entity_id, :stock_code, :ts_code, :canonical_name, :name_aliases_json,
             :exchange, :market, :board, :industry_code, :list_status, :list_date,
             :delist_date, :is_st, :data_version, :source_id, :fetched_at,
             :source_run_id, :quality_status, :updated_at)
            ON CONFLICT(entity_id) DO UPDATE SET
                stock_code=excluded.stock_code,
                ts_code=excluded.ts_code,
                canonical_name=excluded.canonical_name,
                name_aliases_json=excluded.name_aliases_json,
                exchange=excluded.exchange,
                market=excluded.market,
                board=excluded.board,
                industry_code=excluded.industry_code,
                list_status=excluded.list_status,
                list_date=excluded.list_date,
                delist_date=excluded.delist_date,
                is_st=excluded.is_st,
                data_version=excluded.data_version,
                source_id=excluded.source_id,
                fetched_at=excluded.fetched_at,
                source_run_id=excluded.source_run_id,
                quality_status=excluded.quality_status,
                updated_at=excluded.updated_at
            """,
            payload,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "source_row_count": len(rows),
        "master_count": len(payload),
        "skipped_count": skipped,
        "written_count": len(payload),
        "source_run_id": source_run_id,
    }


def list_stock_master_records(
    *,
    stock_code: str | None = None,
    name: str | None = None,
    market: str | None = "A_SHARE",
    list_status: str | None = None,
    include_st: bool = True,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if market:
        clauses.append("market=?")
        params.append(market)
    if stock_code:
        clauses.append("stock_code=?")
        params.append(_normalize_code(stock_code))
    if name:
        clauses.append("canonical_name LIKE ?")
        params.append(f"%{name.strip()}%")
    if list_status:
        clauses.append("list_status=?")
        params.append(_normalize_status(list_status))
    if not include_st:
        clauses.append("is_st=0")
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM stock_master_v2{where} ORDER BY stock_code LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_stock_master_quality(*, market: str = "A_SHARE") -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        summary = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT stock_code) AS stock_count,
                   COUNT(DISTINCT source_id) AS source_count,
                   MIN(list_date) AS min_list_date,
                   MAX(list_date) AS max_list_date,
                   MAX(fetched_at) AS latest_fetched_at,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN canonical_name IS NULL OR canonical_name='' THEN 1 ELSE 0 END) AS missing_name_count,
                   SUM(CASE WHEN is_st=1 THEN 1 ELSE 0 END) AS st_count
            FROM stock_master_v2
            WHERE market=?
            """,
            (market,),
        ).fetchone()
        quality_rows = conn.execute(
            """
            SELECT quality_status, COUNT(*) AS row_count
            FROM stock_master_v2 WHERE market=?
            GROUP BY quality_status ORDER BY quality_status
            """,
            (market,),
        ).fetchall()
    finally:
        conn.close()
    result = dict(summary)
    result["missing_name_count"] = result.get("missing_name_count") or 0
    result["st_count"] = result.get("st_count") or 0
    result["missing_name_rate"] = round(
        result["missing_name_count"] / result["row_count"] * 100, 4
    ) if result.get("row_count") else 0
    result["quality_counts"] = [dict(row) for row in quality_rows]
    result["market"] = market
    return result


def get_stock_master_record(stock_code: str) -> dict[str, Any] | None:
    rows = list_stock_master_records(stock_code=stock_code, limit=1)
    return rows[0] if rows else None


def _get_rule(rule_id: str, rule_version: str | None = None) -> dict[str, Any] | None:
    ensure_default_universe_rules()
    init_db()
    conn = get_conn()
    try:
        if rule_version:
            row = conn.execute(
                "SELECT * FROM market_universe_rule_v2 WHERE rule_id=? AND rule_version=?",
                (rule_id, rule_version),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM market_universe_rule_v2 WHERE rule_id=? AND status='active' ORDER BY rule_version DESC LIMIT 1",
                (rule_id,),
            ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    result = dict(row)
    for field, output in (("definition_json", "definition"), ("source_policy_json", "source_policy")):
        try:
            result[output] = json.loads(result.pop(field) or "{}")
        except json.JSONDecodeError:
            result[output] = {}
    return result


def list_universe_rules(*, include_inactive: bool = False) -> list[dict[str, Any]]:
    ensure_default_universe_rules()
    init_db()
    conn = get_conn()
    try:
        where = "" if include_inactive else " WHERE status='active'"
        rows = conn.execute(f"SELECT * FROM market_universe_rule_v2{where} ORDER BY rule_id, rule_version").fetchall()
    finally:
        conn.close()
    result = []
    for row in rows:
        item = dict(row)
        for field, output in (("definition_json", "definition"), ("source_policy_json", "source_policy")):
            try:
                item[output] = json.loads(item.pop(field) or "{}")
            except json.JSONDecodeError:
                item[output] = {}
        result.append(item)
    return result


def _check_calendar(as_of_date: str, market: str) -> None:
    quality = get_trade_calendar_quality(market=market)
    if not quality.get("open_date_count"):
        raise ValueError("trade calendar is missing; load trade_calendar_v2 before building a universe")
    if not get_open_trade_dates(as_of_date, as_of_date, market=market):
        raise ValueError(f"as_of_date is not an open trade date: {as_of_date}")


def _state_quality(history: dict[str, Any] | None, *, as_of: date) -> str:
    if history is None:
        return "unverified"
    source_quality = str(history.get("quality_status") or "unknown").strip().lower()
    if source_quality in _FAILED_QUALITY:
        return "degraded"
    if source_quality not in {"verified", "passed", "ok"}:
        return "partial"
    list_date = _optional_date(history.get("list_date"), "list_date")
    delist_date = _optional_date(history.get("delist_date"), "delist_date")
    status = _normalize_status(history.get("list_status"))
    is_listed = not (
        (list_date and list_date > as_of.isoformat())
        or (delist_date and delist_date < as_of.isoformat())
        or status in _DELISTED_STATUS
        or status == "D"
    )
    if is_listed and any(history.get(field) is None for field in _STATE_REQUIRED_FIELDS):
        return "partial"
    return "verified"


def _apply_point_in_time_state(
    row: dict[str, Any],
    *,
    as_of: date,
    history: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    if history is None:
        return dict(row), "unverified"
    if history is None:
        return dict(row), "unverified"
    merged = dict(row)
    for field in _STATE_FIELDS:
        if field in history:
            merged[field] = history[field]
    return merged, _state_quality(history, as_of=as_of)


def _listing_result(row: dict[str, Any], as_of: date) -> tuple[bool, str]:
    list_date = _optional_date(row.get("list_date"), "list_date")
    delist_date = _optional_date(row.get("delist_date"), "delist_date")
    status = _normalize_status(row.get("list_status"))
    if list_date and list_date > as_of.isoformat():
        return False, "listed_after_as_of_date"
    if delist_date and delist_date < as_of.isoformat():
        return False, "delisted_before_as_of_date"
    if status in _DELISTED_STATUS or status == "D":
        return False, "delisted_status"
    return True, "listed_on_as_of_date"


def _tradable_result(row: dict[str, Any]) -> tuple[bool, str]:
    status = _normalize_status(row.get("list_status"))
    suspended = row.get("is_suspended")
    if suspended in (1, True, "1", "true") or status in _SUSPENDED_STATUS or status == "P":
        return False, "suspended_status"
    if row.get("is_st"):
        return False, "st_risk"
    if _is_failed_quality(row.get("quality_status")):
        return False, "master_quality_failed"
    return True, "tradable_status_and_quality_ok"


def _evaluate_member(
    row: dict[str, Any],
    *,
    rule_type: str,
    as_of: date,
    source_run_id: str | None,
    state_quality_status: str,
) -> dict[str, Any]:
    listed, listed_reason = _listing_result(row, as_of)
    tradable, tradable_reason = _tradable_result(row)
    included = False
    reason = listed_reason
    if listed and rule_type in {"listed", "backtest"}:
        included = True
    elif listed and rule_type in {"tradable", "researchable"} and tradable:
        included = True
        reason = tradable_reason
        if rule_type == "researchable":
            if _is_failed_quality(row.get("quality_status")):
                included = False
                reason = "master_quality_failed"
            else:
                reason = "research_identity_and_quality_ok"
    elif listed and rule_type in {"tradable", "researchable"}:
        reason = tradable_reason
    elif not listed:
        reason = listed_reason
    else:
        raise ValueError(f"Unsupported universe rule type: {rule_type}")
    quality = str(row.get("quality_status") or "unknown").strip().lower() or "unknown"
    eligibility = "eligible" if included else (
        "insufficient_data" if reason == "master_quality_failed" else "not_eligible"
    )
    return {
        "snapshot_id": "",
        "entity_id": row["entity_id"],
        "stock_code": row["stock_code"],
        "canonical_name": row.get("canonical_name"),
        "is_included": int(included),
        "is_tradable": int(tradable and listed),
        "eligibility_status": eligibility,
        "inclusion_reason": reason if included else None,
        "exclusion_reason": (
            tradable_reason if included and not tradable else None if included else reason
        ),
        "quality_status": quality,
        "state_quality_status": state_quality_status,
        "source_run_id": source_run_id or row.get("source_run_id"),
    }


def _fill_carried_names(members: list[dict[str, Any]], *, as_of: str) -> None:
    """Fill display labels after eligibility evaluation, without changing state facts."""
    missing = [row for row in members if not str(row.get("canonical_name") or "").strip()
               or str(row.get("canonical_name") or "").strip().upper()
               in {row["stock_code"], str(row["entity_id"]).removeprefix("stock:").upper()}]
    if not missing:
        return
    names: dict[str, dict[str, Any]] = {}
    conn = get_conn()
    try:
        identities = list(dict.fromkeys(row["entity_id"] for row in missing))
        code_by_identity = {row["entity_id"]: row["stock_code"] for row in missing}
        for offset in range(0, len(identities), 800):
            chunk = identities[offset:offset + 800]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT entity_id, canonical_name, as_of_date FROM (
                    SELECT h.entity_id, TRIM(h.canonical_name) AS canonical_name, h.as_of_date,
                           ROW_NUMBER() OVER (
                               PARTITION BY h.entity_id
                               ORDER BY h.as_of_date DESC, h.fetched_at DESC, h.source_id DESC
                           ) AS rank
                    FROM stock_master_history_v2 h
                    WHERE h.stock_code IN ({placeholders})
                      AND h.entity_id IN ({placeholders}) AND h.as_of_date<?
                      AND TRIM(COALESCE(h.canonical_name,''))!=''
                      AND TRIM(h.canonical_name)!=h.stock_code
                      AND UPPER(TRIM(h.canonical_name))!=UPPER(SUBSTR(h.entity_id,7))
                      AND LOWER(h.quality_status) NOT IN ('fail','failed','invalid','rejected','error')
                      AND EXISTS (
                          SELECT 1 FROM trade_calendar_v2 c
                          WHERE c.trade_date=h.as_of_date AND c.market='CN_A_SHARE' AND c.is_open=1
                      )
                ) WHERE rank=1
                """, [*(code_by_identity[identity] for identity in chunk), *chunk, as_of],
            ).fetchall()
            names.update({row["entity_id"]: dict(row) for row in rows})
    finally:
        conn.close()
    for member in missing:
        previous = names.get(member["entity_id"])
        member["canonical_name"] = (
            f"{previous['canonical_name']}（历史名称，{previous['as_of_date']}）"
            if previous else "名称待补充"
        )


def build_universe_snapshot(
    *,
    rule_id: str,
    as_of_date: str | date,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    source_run_id: str | None = None,
) -> dict[str, Any]:
    effective_date = _as_date(as_of_date, field_name="as_of_date")
    if effective_date is None:
        raise ValueError("as_of_date is required")
    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    _check_calendar(effective_date.isoformat(), "CN_A_SHARE")
    rule = _get_rule(rule_id, rule_version)
    if rule is None:
        raise ValueError(f"Unknown active universe rule: {rule_id}/{rule_version or 'latest'}")
    if rule["market"] != effective_market:
        raise ValueError(f"Rule market mismatch: {rule['market']} != {effective_market}")

    init_db()
    conn = get_conn()
    try:
        master_rows = [dict(row) for row in conn.execute(
            "SELECT * FROM stock_master_v2 WHERE market=? ORDER BY stock_code",
            (effective_market,),
        ).fetchall()]
    finally:
        conn.close()
    if not master_rows:
        raise ValueError("stock master is empty; refresh stock_master_v2 before building a universe")

    snapshot_id = _snapshot_id(rule["rule_id"], rule["rule_version"], effective_market, effective_date.isoformat())
    history_map = get_preferred_stock_master_history_map(
        [row["stock_code"] for row in master_rows],
        effective_date,
    )
    members: list[dict[str, Any]] = []
    for master_row in master_rows:
        state_row, state_quality = _apply_point_in_time_state(
            master_row,
            as_of=effective_date,
            history=history_map.get(master_row["stock_code"]),
        )
        member = _evaluate_member(
            state_row,
            rule_type=rule["rule_type"],
            as_of=effective_date,
            source_run_id=source_run_id,
            state_quality_status=state_quality,
        )
        member["snapshot_id"] = snapshot_id
        members.append(member)

    _fill_carried_names(members, as_of=effective_date.isoformat())
    member_count = sum(item["is_included"] for item in members)
    excluded_count = len(members) - member_count
    insufficient_count = sum(item["eligibility_status"] == "insufficient_data" for item in members)
    state_observed_count = sum(item["state_quality_status"] != "unverified" for item in members)
    state_missing_count = sum(item["state_quality_status"] == "unverified" for item in members)
    state_degraded_count = sum(
        item["state_quality_status"] in {"partial", "degraded"} for item in members
    )
    state_quality_status = (
        "failed"
        if not members
        else "unverified"
        if state_missing_count
        else "warning"
        if state_degraded_count
        else "verified"
    )
    quality_status = (
        "failed"
        if not members or member_count == 0
        else "warning"
        if insufficient_count or any(item["quality_status"] in {"unknown", "warning"} for item in members)
        else "verified"
    )


    now = _now()
    conn = get_conn()
    try:
        existed = conn.execute(
            "SELECT 1 FROM market_universe_snapshot_v2 WHERE snapshot_id=?",
            (snapshot_id,),
        ).fetchone() is not None
        conn.execute(
            """
            INSERT INTO market_universe_snapshot_v2
            (snapshot_id, rule_id, rule_version, market, as_of_date, built_at,
             source_run_id, status, member_count, excluded_count,
             insufficient_data_count, quality_status, state_quality_status,
             state_observed_count, state_missing_count, state_degraded_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                built_at=excluded.built_at,
                source_run_id=excluded.source_run_id,
                status=excluded.status,
                member_count=excluded.member_count,
                excluded_count=excluded.excluded_count,
                insufficient_data_count=excluded.insufficient_data_count,
                quality_status=excluded.quality_status,
                state_quality_status=excluded.state_quality_status,
                state_observed_count=excluded.state_observed_count,
                state_missing_count=excluded.state_missing_count,
                state_degraded_count=excluded.state_degraded_count
            """,
            (
                snapshot_id, rule["rule_id"], rule["rule_version"], effective_market,
                effective_date.isoformat(), now, source_run_id, member_count,
                excluded_count, insufficient_count, quality_status,
                state_quality_status, state_observed_count, state_missing_count,
                state_degraded_count,
            ),
        )
        conn.execute("DELETE FROM market_universe_member_v2 WHERE snapshot_id=?", (snapshot_id,))
        conn.executemany(
            """
            INSERT INTO market_universe_member_v2
            (snapshot_id, entity_id, stock_code, canonical_name, is_included, is_tradable,
             eligibility_status, inclusion_reason, exclusion_reason,
             quality_status, state_quality_status, source_run_id)
            VALUES
            (:snapshot_id, :entity_id, :stock_code, :canonical_name, :is_included, :is_tradable,
             :eligibility_status, :inclusion_reason, :exclusion_reason,
             :quality_status, :state_quality_status, :source_run_id)
            """,
            members,
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "snapshot_id": snapshot_id,
        "rule_id": rule["rule_id"],
        "rule_version": rule["rule_version"],
        "market": effective_market,
        "as_of_date": effective_date.isoformat(),
        "built_at": now,
        "source_run_id": source_run_id,
        "status": "completed",
        "member_count": member_count,
        "excluded_count": excluded_count,
        "insufficient_data_count": insufficient_count,
        "quality_status": quality_status,
        "state_quality_status": state_quality_status,
        "state_observed_count": state_observed_count,
        "state_missing_count": state_missing_count,
        "state_degraded_count": state_degraded_count,
        "replaced_existing": existed,
    }


def get_universe_snapshot(snapshot_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_snapshot_v2 WHERE snapshot_id=?",
            (snapshot_id,),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row else None


def list_universe_snapshots(
    *,
    rule_id: str | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["market=?"]
    params: list[Any] = [market]
    if rule_id:
        clauses.append("rule_id=?")
        params.append(rule_id)
    if rule_version:
        clauses.append("rule_version=?")
        params.append(rule_version)
    if start_date:
        clauses.append("as_of_date>=?")
        params.append(_as_date(start_date, field_name="start_date").isoformat())
    if end_date:
        clauses.append("as_of_date<=?")
        params.append(_as_date(end_date, field_name="end_date").isoformat())
    params.append(max(1, min(int(limit), 5000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM market_universe_snapshot_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY as_of_date DESC, rule_id LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def list_universe_members(
    snapshot_id: str,
    *,
    included_only: bool | None = None,
    stock_code: str | None = None,
    limit: int = 5000,
) -> list[dict[str, Any]]:
    init_db()
    clauses = ["m.snapshot_id=?"]
    params: list[Any] = [snapshot_id]
    if included_only is not None:
        clauses.append("m.is_included=?")
        params.append(int(included_only))
    if stock_code:
        clauses.append("m.stock_code=?")
        params.append(_normalize_code(stock_code))
    params.append(max(1, min(int(limit), 10000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT m.*, "
            "s.exchange, s.board "
            "FROM market_universe_member_v2 m "
            "LEFT JOIN stock_master_v2 s ON s.entity_id=m.entity_id "
            f"WHERE {' AND '.join(clauses)} ORDER BY m.is_included DESC, m.stock_code LIMIT ?",
            params,
        ).fetchall()
        result = [dict(row) for row in rows]
        snapshot_date = conn.execute(
            "SELECT as_of_date FROM market_universe_snapshot_v2 WHERE snapshot_id=?", (snapshot_id,)
        ).fetchone()
    finally:
        conn.close()
    if snapshot_date:
        _fill_carried_names(result, as_of=snapshot_date["as_of_date"])
    return result


def get_universe_coverage(
    *,
    rule_id: str | None = None,
    rule_version: str | None = None,
    market: str = "A_SHARE",
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    ensure_default_universe_rules()
    calendar = get_trade_calendar_quality(market="CN_A_SHARE")
    master = get_stock_master_quality(market=market)
    effective_start = _as_date(start_date, field_name="start_date") if start_date else None
    effective_end = _as_date(end_date, field_name="end_date") if end_date else None
    if effective_start and effective_end and effective_start > effective_end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    # Historical quality callers must share the official two-year scope. Using
    # the raw calendar min/max here would reintroduce pre-scope dates into the
    # universe ledger whenever the calendar retains older observations.
    official_scope = get_official_history_scope(market="CN_A_SHARE")
    if effective_start is None:
        official_start = str(official_scope.get("start_date") or "").strip()
        if official_start:
            effective_start = _as_date(official_start, field_name="official_start")
    if effective_end is None:
        official_end = str(official_scope.get("end_date") or "").strip()
        if official_end:
            effective_end = _as_date(official_end, field_name="official_end")
    expected = (
        get_open_trade_dates(effective_start.isoformat(), effective_end.isoformat(), market="CN_A_SHARE")
        if effective_start and effective_end
        else []
    )
    snapshots = list_universe_snapshots(
        rule_id=rule_id,
        rule_version=rule_version,
        market=market,
        start_date=effective_start.isoformat() if effective_start else None,
        end_date=effective_end.isoformat() if effective_end else None,
        limit=5000,
    )
    # The general coverage payload is capped at 500 rows for dashboard size.
    # Backtest selection needs its own complete, rule-scoped list so an older
    # strict snapshot cannot be hidden behind newer snapshots from four rules.
    backtest_snapshots = list_universe_snapshots(
        rule_id="BACKTEST_A",
        rule_version=rule_version,
        market=market,
        start_date=effective_start.isoformat() if effective_start else None,
        end_date=effective_end.isoformat() if effective_end else None,
        limit=5000,
    )
    covered = sorted({str(row["as_of_date"]) for row in snapshots})
    missing = sorted(set(expected) - set(covered))
    by_rule: list[dict[str, Any]] = []
    rules = list_universe_rules()
    if rule_id:
        rules = [row for row in rules if row["rule_id"] == rule_id]
    for rule in rules:
        rows = [
            row for row in snapshots
            if row["rule_id"] == rule["rule_id"]
            and (not rule_version or row["rule_version"] == rule_version)
        ]
        dates = sorted({str(row["as_of_date"]) for row in rows})
        rule_missing = sorted(set(expected) - set(dates))
        by_rule.append(
            {
                "rule_id": rule["rule_id"],
                "rule_version": rule["rule_version"],
                "snapshot_count": len(rows),
                "covered_date_count": len(set(dates) & set(expected)) if expected else len(dates),
                "missing_date_count": len(rule_missing) if expected else None,
                "missing_dates": rule_missing[:500],
                "latest_as_of_date": dates[-1] if dates else None,
                "latest_built_at": max((str(row["built_at"]) for row in rows), default=None),
                "latest_quality_status": rows[0]["quality_status"] if rows else None,
            }
        )
    if not calendar.get("open_date_count"):
        coverage_status = "calendar_missing"
    elif not snapshots:
        coverage_status = "pending_snapshots"
    elif expected and missing:
        coverage_status = "warning"
    else:
        coverage_status = "ready"
    return {
        "market": market,
        "rule_id": rule_id,
        "rule_version": rule_version,
        "start_date": effective_start.isoformat() if effective_start else None,
        "end_date": effective_end.isoformat() if effective_end else None,
        "calendar": calendar,
        "master": master,
        "snapshot_count": len(snapshots),
        "covered_date_count": len(set(covered) & set(expected)) if expected else len(covered),
        "expected_date_count": len(expected) if expected else None,
        "missing_date_count": len(missing) if expected else None,
        "missing_dates": missing[:500],
        "missing_dates_truncated": len(missing) > 500,
        "latest_as_of_date": covered[-1] if covered else None,
        "latest_built_at": max((str(row["built_at"]) for row in snapshots), default=None),
        "snapshots": snapshots[:500],
        "backtest_snapshots": backtest_snapshots,
        "by_rule": by_rule,
        "coverage_status": coverage_status,
    }
