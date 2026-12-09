"""Canonical A-share stock master data utilities."""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Iterable

from db.connection import get_conn
from core.stock.stock_resolver import resolve_a_share_name

STOCK_BASIC_TABLE = "stock_basic"
_STOCK_NAME_TABLES = (
    "stock_daily",
    "stock_five_dim_score",
    "financial_data",
    "stock_candidate_pool",
    "user_watchlist",
)

FALLBACK_STOCK_NAMES = {
    "000001": "\u5e73\u5b89\u94f6\u884c",
    "000002": "\u4e07\u79d1A",
    "000333": "\u7f8e\u7684\u96c6\u56e2",
    "000725": "\u4eac\u4e1c\u65b9A",
    "000858": "\u4e94\u7cae\u6db2",
    "000538": "\u4e91\u5357\u767d\u836f",
    "000625": "\u957f\u5b89\u6c7d\u8f66",
    "000651": "\u683c\u529b\u7535\u5668",
    "002007": "\u534e\u5170\u751f\u7269",
    "002049": "\u7d2b\u5149\u56fd\u5fae",
    "002050": "\u4e09\u82b1\u667a\u63a7",
    "002610": "\u7231\u5eb7\u79d1\u6280",
    "300033": "\u540c\u82b1\u987a",
    "300122": "\u667a\u98de\u751f\u7269",
    "300458": "\u5168\u5fd7\u79d1\u6280",
    "300567": "\u7cbe\u6d4b\u7535\u5b50",
    "300604": "\u957f\u5ddd\u79d1\u6280",
    "300693": "\u76db\u5f18\u80a1\u4efd",
    "300760": "\u8fc8\u745e\u533b\u7597",
    "301291": "\u660e\u9633\u7535\u6c14",
    "002230": "\u79d1\u5927\u8baf\u98de",
    "002415": "\u6d77\u5eb7\u5a01\u89c6",
    "002594": "\u6bd4\u4e9a\u8fea",
    "300570": "\u592a\u8fb0\u5149",
    "300750": "\u5b81\u5fb7\u65f6\u4ee3",
    "600028": "\u4e2d\u56fd\u77f3\u5316",
    "600030": "\u4e2d\u4fe1\u8bc1\u5238",
    "600036": "\u62db\u5546\u94f6\u884c",
    "600048": "\u4fdd\u5229\u53d1\u5c55",
    "600104": "\u4e0a\u6c7d\u96c6\u56e2",
    "600276": "\u6052\u745e\u533b\u836f",
    "600570": "\u6052\u751f\u7535\u5b50",
    "600887": "\u4f0a\u5229\u80a1\u4efd",
    "601318": "\u4e2d\u56fd\u5e73\u5b89",
    "601390": "\u4e2d\u56fd\u4e2d\u94c1",
    "601398": "\u5de5\u5546\u94f6\u884c",
    "600405": "\u52a8\u529b\u6e90",
    "600460": "\u58eb\u5170\u5fae",
    "600900": "\u957f\u6c5f\u7535\u529b",
    "601668": "\u4e2d\u56fd\u5efa\u7b51",
    "601857": "\u4e2d\u56fd\u77f3\u6cb9",
    "601899": "\u7d2b\u91d1\u77ff\u4e1a",
    "603063": "\u79be\u671b\u7535\u6c14",
    "603078": "\u6c5f\u5316\u5fae",
    "603893": "\u745e\u82af\u5fae",
    "688072": "\u62d3\u8346\u79d1\u6280",
    "688099": "\u6676\u6668\u80a1\u4efd",
    "688200": "\u534e\u5cf0\u6d4b\u63a7",
    "688396": "\u534e\u6da6\u5fae",
}


def _table_exists(conn: Any, table: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def _column_names(conn: Any, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def is_a_share_code(value: Any) -> bool:
    return bool(re.fullmatch(r"\d{6}", str(value or "").strip()))


def normalize_stock_code(value: Any) -> str:
    text = str(value or "").strip().upper()
    if not text:
        return ""
    if "." in text:
        text = text.split(".", 1)[0]
    digits = re.sub(r"\D", "", text)
    return digits.zfill(6) if 0 < len(digits) <= 6 else digits


def infer_ts_code(stock_code: str) -> str:
    code = normalize_stock_code(stock_code)
    if not is_a_share_code(code):
        return ""
    if code.startswith("6"):
        return f"{code}.SH"
    if code.startswith(("4", "8", "9")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def clean_stock_name(stock_code: str, stock_name: Any) -> str:
    name = str(stock_name or "").strip()
    code = normalize_stock_code(stock_code)
    if not name or name == code or is_a_share_code(name):
        return ""
    return name


def ensure_stock_basic_schema(conn: Any | None = None) -> None:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stock_basic (
                stock_code VARCHAR(20) PRIMARY KEY,
                stock_name VARCHAR(80) NOT NULL,
                ts_code VARCHAR(20),
                exchange VARCHAR(20),
                list_status VARCHAR(10) DEFAULT 'L',
                source VARCHAR(50),
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_stock_basic_name ON stock_basic(stock_name)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_stock_basic_ts_code ON stock_basic(ts_code)")
        conn.commit()
    finally:
        if own_conn:
            conn.close()


def _exchange_from_ts_code(ts_code: str) -> str:
    suffix = str(ts_code or "").strip().upper().split(".")[-1] if "." in str(ts_code or "") else ""
    return suffix


def _normalize_record(record: dict[str, Any], *, default_source: str) -> dict[str, str] | None:
    ts_code = str(record.get("ts_code") or "").strip().upper()
    raw_code = record.get("stock_code") or record.get("symbol") or ts_code
    stock_code = normalize_stock_code(raw_code)
    if not is_a_share_code(stock_code):
        return None
    stock_name = clean_stock_name(stock_code, record.get("stock_name") or record.get("name"))
    if not stock_name:
        return None
    ts_code = ts_code if ts_code else infer_ts_code(stock_code)
    exchange = str(record.get("exchange") or _exchange_from_ts_code(ts_code)).strip().upper()
    list_status = str(record.get("list_status") or "L").strip().upper()[:10]
    source = str(record.get("source") or default_source).strip()[:50]
    return {
        "stock_code": stock_code,
        "stock_name": stock_name,
        "ts_code": ts_code,
        "exchange": exchange,
        "list_status": list_status,
        "source": source,
    }


def upsert_stock_basic_records(records: Iterable[dict[str, Any]], conn: Any | None = None, *, source: str = "manual") -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        ensure_stock_basic_schema(conn)
        normalized = [row for row in (_normalize_record(record, default_source=source) for record in records) if row]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        before = conn.total_changes
        for row in normalized:
            conn.execute(
                """
                INSERT INTO stock_basic (stock_code, stock_name, ts_code, exchange, list_status, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(stock_code) DO UPDATE SET
                    stock_name=excluded.stock_name,
                    ts_code=COALESCE(NULLIF(excluded.ts_code, ''), stock_basic.ts_code),
                    exchange=COALESCE(NULLIF(excluded.exchange, ''), stock_basic.exchange),
                    list_status=COALESCE(NULLIF(excluded.list_status, ''), stock_basic.list_status),
                    source=excluded.source,
                    updated_at=excluded.updated_at
                """,
                (
                    row["stock_code"],
                    row["stock_name"],
                    row["ts_code"],
                    row["exchange"],
                    row["list_status"],
                    row["source"],
                    now,
                ),
            )
        conn.commit()
        return {"status": "success", "records_seen": len(normalized), "rows_changed": conn.total_changes - before}
    finally:
        if own_conn:
            conn.close()


def stock_basic_name_map(conn: Any | None = None) -> dict[str, str]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        if not _table_exists(conn, STOCK_BASIC_TABLE):
            return {}
        rows = conn.execute(
            "SELECT stock_code, stock_name FROM stock_basic WHERE COALESCE(stock_code, '')<>'' AND COALESCE(stock_name, '')<>''"
        ).fetchall()
        mapping: dict[str, str] = {}
        for row in rows:
            code = normalize_stock_code(row[0])
            name = clean_stock_name(code, row[1])
            if is_a_share_code(code) and name:
                mapping.setdefault(code, name)
        return mapping
    finally:
        if own_conn:
            conn.close()


def _collect_existing_records(conn: Any) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    codes: set[str] = set()
    for table in _STOCK_NAME_TABLES:
        if not _table_exists(conn, table):
            continue
        columns = _column_names(conn, table)
        if "stock_code" not in columns:
            continue
        name_expr = "stock_name" if "stock_name" in columns else "''"
        for row in conn.execute(
            f"SELECT DISTINCT stock_code, {name_expr} AS stock_name FROM {table} WHERE COALESCE(stock_code, '')<>''"
        ).fetchall():
            code = normalize_stock_code(row[0])
            if not is_a_share_code(code):
                continue
            codes.add(code)
            name = clean_stock_name(code, row[1])
            if name:
                records.append({"stock_code": code, "stock_name": name, "source": f"local:{table}"})
    for code in sorted(codes):
        fallback = clean_stock_name(code, FALLBACK_STOCK_NAMES.get(code))
        resolved = clean_stock_name(code, resolve_a_share_name(code))
        name = fallback or resolved
        if name:
            records.append({"stock_code": code, "stock_name": name, "source": "resolver" if resolved and not fallback else "fallback"})
    return records


def bootstrap_stock_basic_from_local(conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        ensure_stock_basic_schema(conn)
        records = _collect_existing_records(conn)
        result = upsert_stock_basic_records(records, conn, source="local_bootstrap")
        result["candidate_records"] = len(records)
        result["table_rows"] = conn.execute("SELECT COUNT(*) FROM stock_basic").fetchone()[0]
        return result
    finally:
        if own_conn:
            conn.close()


def backfill_stock_names_from_stock_basic(conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        ensure_stock_basic_schema(conn)
        name_map = stock_basic_name_map(conn)
        result: dict[str, Any] = {"status": "success", "resolved_codes": len(name_map), "tables": {}}
        for table in _STOCK_NAME_TABLES:
            if not _table_exists(conn, table):
                continue
            columns = _column_names(conn, table)
            if not {"stock_code", "stock_name"}.issubset(columns):
                continue
            updated = 0
            for code, name in name_map.items():
                before = conn.total_changes
                conn.execute(
                    f"UPDATE {table} SET stock_name=? WHERE stock_code=? AND COALESCE(stock_name, '')=''",
                    (name, code),
                )
                updated += conn.total_changes - before
            result["tables"][table] = updated
        conn.commit()
        result["rows_updated"] = sum(int(value or 0) for value in result["tables"].values())
        return result
    finally:
        if own_conn:
            conn.close()


def refresh_stock_basic_from_tushare(fetcher: Any | None = None, conn: Any | None = None) -> dict[str, Any]:
    own_conn = conn is None
    if own_conn:
        conn = get_conn()
    assert conn is not None
    try:
        if fetcher is None:
            from data.fetchers.tushare_fetcher import TushareFetcher

            fetcher = TushareFetcher()
        raw = fetcher._post_api("stock_basic", {"exchange": "", "list_status": "L"}, "ts_code,symbol,name,area,industry,list_date")
        if raw is None or raw.empty:
            return {"status": "empty", "records_seen": 0, "rows_changed": 0}
        records = []
        for row in raw.to_dict("records"):
            records.append({
                "ts_code": row.get("ts_code"),
                "stock_code": row.get("symbol") or row.get("ts_code"),
                "stock_name": row.get("name"),
                "exchange": _exchange_from_ts_code(str(row.get("ts_code") or "")),
                "list_status": "L",
                "source": "tushare_stock_basic",
            })
        return upsert_stock_basic_records(records, conn, source="tushare_stock_basic")
    finally:
        if own_conn:
            conn.close()
