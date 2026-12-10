"""Shared read-only store resolution, instrument lookup, and factor helpers."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.db.connection import get_market_db_path
from app.platform_data.market_store import DOMAINS, connect_ro


def _resolve_store(store_path: str | Path | None = None) -> Path:
    if store_path is not None:
        return Path(store_path).resolve()
    resolved = get_market_db_path()
    assert resolved is not None
    return resolved



def _latest_pub_id(conn: sqlite3.Connection, domain: str, publication_id: int | None) -> int | None:
    if publication_id is not None:
        found = conn.execute(
            "SELECT id FROM dataset_publication WHERE id=?", (publication_id,)
        ).fetchone()
        if found is None:
            raise ValueError(f"Unknown publication_id: {publication_id}")
        return int(publication_id)
    row = conn.execute(
        "SELECT MAX(id) FROM dataset_publication WHERE domain=?", (domain,)
    ).fetchone()
    return int(row[0]) if row and row[0] is not None else None



DOMAIN_LABELS: dict[str, str] = {
    "identity_calendar": "证券身份与交易日历",
    "reference_events": "复权/停牌/ST参考事件",
    "stock_daily": "股票日线行情",
    "index_daily": "宽基指数日线",
    "limit_status": "涨跌停与连板状态",
    "board_industry": "板块行业与成分观察",
    "valuation_mainflow": "估值与主力资金",
    "financial_current": "当前财务摘要",
    "overseas_macro": "海外与宏观基准",
}



def _resolve_instrument_conn(
    conn: sqlite3.Connection,
    code_or_symbol: str,
    *,
    publication_id: int | None = None,
) -> dict[str, Any]:
    raw = (code_or_symbol or "").strip().upper()
    if not raw:
        raise ValueError("code_or_symbol must be nonempty")
    pub_cap = _latest_pub_id(conn, "identity_calendar", publication_id)
    if pub_cap is None:
        raise ValueError("instrument_identity has not been published yet")

    # 1. Canonical symbol match (e.g. 600519.XSHG)
    row = conn.execute(
        """
        SELECT instrument_id, publication_id, code6, market, name, listing_date,
               status, is_a_share, predecessor_json
        FROM instrument_identity
        WHERE instrument_id=? AND publication_id<=?
        ORDER BY publication_id DESC LIMIT 1
        """,
        (raw, pub_cap),
    ).fetchone()
    if row is not None:
        return dict(row)

    # 2. Source code6.market format (e.g. 600519.SH / 000001.SZ / 920001.BJ)
    if "." in raw:
        code6, suffix = raw.split(".", 1)
        market_alias = {"XSHG": "SH", "SH": "SH", "SSE": "SH", "XSHE": "SZ", "SZ": "SZ", "SZSE": "SZ", "XBSE": "BJ", "BJ": "BJ", "BSE": "BJ"}.get(suffix)
        if market_alias:
            row = conn.execute(
                """
                SELECT instrument_id, publication_id, code6, market, name, listing_date,
                       status, is_a_share, predecessor_json
                FROM instrument_identity
                WHERE code6=? AND market=? AND publication_id<=?
                ORDER BY publication_id DESC LIMIT 1
                """,
                (code6, market_alias, pub_cap),
            ).fetchone()
            if row is not None:
                return dict(row)
        raise ValueError(f"Unknown instrument: {code_or_symbol}")

    # 3. Bare 6-digit code: only resolve if unambiguous across markets
    rows = conn.execute(
        """
        SELECT instrument_id, publication_id, code6, market, name, listing_date,
               status, is_a_share, predecessor_json
        FROM (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
            FROM instrument_identity
            WHERE code6=? AND publication_id<=?
        ) WHERE rn = 1
        """,
        (raw, pub_cap),
    ).fetchall()
    if len(rows) == 1:
        return dict(rows[0])
    if len(rows) > 1:
        raise ValueError(f"Ambiguous bare code across markets: {code_or_symbol}")
    raise ValueError(f"Unknown instrument: {code_or_symbol}")



def resolve_instrument(
    code_or_symbol: str,
    *,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> dict[str, Any]:
    conn = connect_ro(_resolve_store(store_path))
    try:
        return _resolve_instrument_conn(conn, code_or_symbol, publication_id=publication_id)
    finally:
        conn.close()



def search_instruments(
    query: str,
    *,
    limit: int = 12,
    a_share_only: bool = True,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Search canonical instruments in qdc_market.sqlite by code6, instrument_id, or name."""
    raw = (query or "").strip()
    if not raw:
        return []
    cap = max(1, min(int(limit), 50))
    conn = connect_ro(_resolve_store(store_path))
    try:
        upper = raw.upper()
        like_pat = f"%{raw}%"
        like_upper = f"%{upper}%"
        a_clause = "AND is_a_share = 1" if a_share_only else ""
        rows = conn.execute(
            f"""
            WITH latest AS (
                SELECT instrument_id, code6, market, name, listing_date, status, is_a_share,
                       ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
            )
            SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
            FROM latest
            WHERE rn = 1 {a_clause}
              AND (
                  code6 LIKE ?
                  OR instrument_id LIKE ?
                  OR COALESCE(name, '') LIKE ?
              )
            ORDER BY
                CASE WHEN code6 = ? OR instrument_id = ? THEN 0
                     WHEN code6 LIKE ? THEN 1
                     ELSE 2 END,
                code6 ASC
            LIMIT ?
            """,
            (like_upper, like_upper, like_pat, upper, upper, f"{upper}%", cap),
        ).fetchall()
        ind_map: dict[str, dict[str, Any]] = {}
        ids = [str(r["instrument_id"]) for r in rows]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            for ir in conn.execute(
                f"""
                SELECT instrument_id, l1_name, l2_name, l3_name, publication_id
                FROM stock_industry
                WHERE instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                ids,
            ).fetchall():
                iid = str(ir["instrument_id"])
                if iid not in ind_map:
                    ind_map[iid] = dict(ir)
        items = []
        for r in rows:
            iid = str(r["instrument_id"])
            ind = ind_map.get(iid) or {}
            items.append(
                {
                    "stock_code": str(r["code6"]),
                    "ts_code": f"{r['code6']}.{r['market']}",
                    "instrument_id": iid,
                    "stock_name": r["name"],
                    "market": r["market"],
                    "listing_date": r["listing_date"],
                    "industry": ind.get("l2_name") or ind.get("l1_name"),
                }
            )
        return items
    finally:
        conn.close()



def normalize_qdc_index_code(code: str) -> str:
    raw = str(code or "").strip().upper()
    if not raw:
        return "000300.XSHG"
    if raw.endswith((".XSHG", ".XSHE")):
        return raw
    if "." in raw:
        num, suffix = raw.split(".", 1)
        if suffix in {"SH", "SSE"}:
            return f"{num}.XSHG"
        if suffix in {"SZ", "SZSE"}:
            return f"{num}.XSHE"
        if suffix == "CSI":
            return f"{num}.XSHG" if num.startswith("0") else f"{num}.XSHE"
        return raw
    if raw.startswith("399"):
        return f"{raw}.XSHE"
    return f"{raw}.XSHG"



def _effective_factors_for_instrument(
    conn: sqlite3.Connection,
    instrument_id: str,
    end_day: str,
    pub_cap: int | None,
) -> list[tuple[str, float]]:
    if pub_cap is None:
        return []
    rows = conn.execute(
        """
        SELECT effective_day, hfq_factor
        FROM (
            SELECT effective_day, hfq_factor,
                   ROW_NUMBER() OVER (PARTITION BY instrument_id, effective_day ORDER BY publication_id DESC) AS rn
            FROM stock_adj_factor
            WHERE instrument_id=? AND effective_day<=? AND publication_id<=?
        ) WHERE rn = 1
        ORDER BY effective_day ASC
        """,
        (instrument_id, end_day, pub_cap),
    ).fetchall()
    return [(str(r["effective_day"]), float(r["hfq_factor"])) for r in rows]



def _lookup_factor(factors: list[tuple[str, float]], trade_day: str) -> float | None:
    # factors sorted ascending by effective_day
    selected: float | None = None
    for eff_day, factor in factors:
        if eff_day <= trade_day:
            selected = factor
        else:
            break
    return selected



def _dedup_latest_by_first_col(rows: list[sqlite3.Row]) -> dict[str, dict[str, Any]]:
    """Input rows must be ordered by (key, publication_id DESC)."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = r[0]
        if key not in out:
            out[key] = dict(r)
    return out

