"""Personal Watchlist Pool CRUD and read-only real-time QDC enrichment (SOP 17 Package W0).

Strict invariants:
- Persists ONLY to ``user_watchlist_item_v1`` in ``serendipity_app.sqlite``.
- ``list_watchlist()`` is strictly read-only (`writes_performed=False`, `llm_calls=0`).
- Real-time enrichment reads ``qdc_market.sqlite`` strictly via ``?mode=ro`` + ``PRAGMA query_only=ON``,
  reuses ``compute_stock_fact_v3`` (ADR-02 partial-missing renormalization without 0-fill), and joins
  frozen 7-day news hits with ``formal_score_impact=False`` (ADR-05).
- Uses ``datetime.now(timezone.utc)`` exclusively (zero ``datetime.utcnow()``).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
import uuid

from app.db import connection as db_connection
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_instrument_conn
from app.scoring.stock_fact_v3 import compute_stock_fact_v3

DEFAULT_WATCHLIST_GROUP = "核心关注"
_CODE6_RE = re.compile(r"(\d{6})")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ensure_watchlist_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_watchlist_item_v1 (
            item_id TEXT PRIMARY KEY,
            group_name TEXT NOT NULL DEFAULT '核心关注',
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            note TEXT NOT NULL DEFAULT '',
            pinned INTEGER NOT NULL DEFAULT 0,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(group_name, stock_code)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_watchlist_group_sort
            ON user_watchlist_item_v1(group_name, pinned DESC, sort_order ASC, updated_at DESC)
        """
    )


def normalize_watchlist_stock_code(raw: str) -> str:
    text = str(raw or "").strip().upper()
    if not text:
        raise ValueError("stock_code must be nonempty")
    m = _CODE6_RE.search(text)
    if not m:
        raise ValueError(f"Invalid A-share stock_code: {raw!r}")
    return m.group(1)


def _clean_group_name(raw: str | None) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return DEFAULT_WATCHLIST_GROUP
    if len(cleaned) > 40:
        raise ValueError("group_name length must be <= 40")
    return cleaned


def _resolve_market_path(market_db_path: str | Path | None = None) -> Path | None:
    if market_db_path is not None:
        return Path(market_db_path).resolve()
    return db_connection.get_market_db_path(configured_only=False)


def _lookup_stock_name_ro(stock_code: str, market_path: Path | None) -> str | None:
    if market_path is None or not market_path.is_file():
        return None
    try:
        conn = connect_ro(market_path)
        try:
            inst = _resolve_instrument_conn(conn, stock_code)
            return str(inst["name"]) if inst.get("name") else None
        finally:
            conn.close()
    except Exception:
        return None


def _build_frozen_news_hits_map(
    app_conn: sqlite3.Connection,
    stock_codes: list[str],
    anchor_day: str,
) -> dict[str, dict[str, Any]]:
    """Map 6-digit stock_code -> recent 7d frozen news hit count & latest headline (read-only)."""
    if not stock_codes:
        return {}
    if not (
        _table_exists(app_conn, "standard_object_v2")
        and _table_exists(app_conn, "news_navigation_pair_v2")
        and _table_exists(app_conn, "news_policy_raw_v2")
    ):
        return {}

    target_set = set(stock_codes)
    obj_to_code: dict[str, str] = {}
    for row in app_conn.execute(
        "SELECT object_id, kind, identity_json FROM standard_object_v2 WHERE kind IN ('organization', 'financial_asset')"
    ).fetchall():
        try:
            ident = json.loads(str(row["identity_json"] or "{}"))
        except json.JSONDecodeError:
            continue
        if not isinstance(ident, dict):
            continue
        code = str(
            ident.get("registry_id") if row["kind"] == "organization" else ident.get("instrument_code")
            or ""
        ).strip()
        if code in target_set:
            obj_to_code[str(row["object_id"])] = code

    if not obj_to_code:
        return {}

    window_start = (date.fromisoformat(anchor_day) - timedelta(days=6)).isoformat()
    obj_ids = list(obj_to_code.keys())
    ph = ",".join("?" for _ in obj_ids)
    rows = app_conn.execute(
        f"""
        SELECT p.object_id,
               p.news_id,
               n.title,
               COALESCE(NULLIF(n.event_date, ''), substr(COALESCE(n.published_at, n.fetched_at), 1, 10)) AS news_day,
               n.fetched_at
        FROM news_navigation_pair_v2 p
        JOIN news_policy_raw_v2 n ON n.news_id = p.news_id
        WHERE p.object_id IN ({ph})
          AND COALESCE(NULLIF(n.event_date, ''), substr(COALESCE(n.published_at, n.fetched_at), 1, 10))
              BETWEEN ? AND ?
        ORDER BY news_day DESC, n.fetched_at DESC
        """,
        (*obj_ids, window_start, anchor_day),
    ).fetchall()

    hits_by_code: dict[str, dict[str, Any]] = {}
    seen_news_per_code: dict[str, set[str]] = {}
    for r in rows:
        code = obj_to_code.get(str(r["object_id"]))
        if not code:
            continue
        nid = str(r["news_id"])
        seen = seen_news_per_code.setdefault(code, set())
        if nid in seen:
            continue
        seen.add(nid)
        entry = hits_by_code.get(code)
        if entry is None:
            hits_by_code[code] = {
                "news_hit_count_7d": 1,
                "latest_news_id": nid,
                "latest_news_title": str(r["title"] or nid),
                "latest_news_date": str(r["news_day"] or ""),
            }
        else:
            entry["news_hit_count_7d"] += 1
    return hits_by_code


def _enrich_single_stock_qdc(
    stock_code: str,
    target_day: str | None,
    market_path: Path | None,
) -> dict[str, Any]:
    """Read-only QDC enrichment for one watchlist stock; missing fields stay None (ADR-02)."""
    empty: dict[str, Any] = {
        "instrument_id": None,
        "market": None,
        "resolved_stock_name": None,
        "industry": None,
        "trade_day": target_day,
        "close": None,
        "pct_1d": None,
        "pct_5d": None,
        "amount_yuan": None,
        "main_net_amount": None,
        "main_net_ratio": None,
        "fact_score": None,
        "fact_rating": None,
        "fact_quality_status": None,
        "risk_status": None,
        "enrichment_status": "unavailable",
    }
    if market_path is None or not market_path.is_file() or not target_day:
        return empty

    try:
        fact = compute_stock_fact_v3(
            stock_code,
            target_day,
            lookback_days=120,
            store_path=str(market_path),
        )
    except Exception:
        return empty

    domains = fact.get("qdc_five_domains") or {}
    price_dom = domains.get("price_liquidity") or {}
    mf_dom = domains.get("mainflow") or {}
    risk_dom = domains.get("trading_risk") or {}
    bars: list[dict[str, Any]] = fact.get("daily_bars") or []

    # Compute 1D return: prefer QDC limit_status pct_chg on target_day, else last 2 bars close_hfq/close
    pct_1d: float | None = None
    if risk_dom.get("pct_chg") is not None:
        pct_1d = round(float(risk_dom["pct_chg"]), 2)
    elif price_dom.get("trade_day_observed") and len(bars) >= 2:
        c1 = bars[-1].get("close_hfq") if bars[-1].get("close_hfq") is not None else bars[-1].get("close")
        c0 = bars[-2].get("close_hfq") if bars[-2].get("close_hfq") is not None else bars[-2].get("close")
        if c1 is not None and c0 is not None and float(c0) > 0:
            pct_1d = round((float(c1) / float(c0) - 1.0) * 100.0, 2)

    pct_5d = price_dom.get("return_5d_hfq_pct")
    if pct_5d is not None:
        pct_5d = round(float(pct_5d), 2)

    ind = fact.get("industry") or {}
    industry_label = ind.get("l2_name") or ind.get("l1_name")

    return {
        "instrument_id": fact.get("instrument_id"),
        "market": fact.get("market"),
        "resolved_stock_name": fact.get("stock_name"),
        "industry": industry_label,
        "trade_day": price_dom.get("latest_bar_day") if price_dom.get("trade_day_observed") else target_day,
        "close": round(float(price_dom["close"]), 4) if (price_dom.get("trade_day_observed") and price_dom.get("close") is not None) else None,
        "pct_1d": pct_1d,
        "pct_5d": pct_5d,
        "amount_yuan": round(float(price_dom["amount_yuan"]), 2) if price_dom.get("amount_yuan") is not None else None,
        "main_net_amount": round(float(mf_dom["main_net_amount"]), 2) if mf_dom.get("main_net_amount") is not None else None,
        "main_net_ratio": round(float(mf_dom["main_net_ratio"]), 2) if mf_dom.get("main_net_ratio") is not None else None,
        "fact_score": fact.get("total_score"),
        "fact_rating": fact.get("rating") if fact.get("total_score") is not None else None,
        "fact_quality_status": fact.get("quality_status"),
        "risk_status": risk_dom.get("risk_status"),
        "enrichment_status": "ready" if price_dom.get("trade_day_observed") else "partial",
    }


def list_watchlist(
    *,
    group_name: str | None = None,
    trade_date: str | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Strictly read-only list of personal watchlist groups and enriched items (0 writes, 0 LLM)."""
    cleaned_date: str | None = None
    if trade_date is not None and str(trade_date).strip():
        cleaned_date = str(trade_date).strip()[:10]
        date.fromisoformat(cleaned_date)

    market_path = _resolve_market_path(market_db_path)
    target_day = cleaned_date
    if target_day is None and market_path is not None and market_path.is_file():
        try:
            mconn = connect_ro(market_path)
            try:
                row = mconn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
                target_day = str(row[0])[:10] if row and row[0] else None
            finally:
                mconn.close()
        except Exception:
            target_day = None

    anchor_for_news = target_day or datetime.now(timezone.utc).date().isoformat()
    db_path = db_connection.get_v2_db_path()
    if not db_path.is_file():
        return {
            "status": "empty",
            "as_of": _utc_now_iso(),
            "trade_date": target_day,
            "groups": [],
            "items": [],
            "total_count": 0,
            "formal_score_impact": False,
            "writes_performed": False,
            "llm_calls": 0,
        }

    conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    try:
        if not _table_exists(conn, "user_watchlist_item_v1"):
            return {
                "status": "empty",
                "as_of": _utc_now_iso(),
                "trade_date": target_day,
                "groups": [],
                "items": [],
                "total_count": 0,
                "formal_score_impact": False,
                "writes_performed": False,
                "llm_calls": 0,
            }

        group_rows = conn.execute(
            """
            SELECT group_name, COUNT(*) AS cnt
            FROM user_watchlist_item_v1
            GROUP BY group_name
            ORDER BY CASE WHEN group_name = ? THEN 0 ELSE 1 END, group_name ASC
            """,
            (DEFAULT_WATCHLIST_GROUP,),
        ).fetchall()
        groups = [
            {"group_name": str(r["group_name"]), "count": int(r["cnt"] or 0)}
            for r in group_rows
        ]

        if group_name and str(group_name).strip():
            item_rows = conn.execute(
                """
                SELECT item_id, group_name, stock_code, stock_name, note, pinned,
                       sort_order, created_at, updated_at
                FROM user_watchlist_item_v1
                WHERE group_name = ?
                ORDER BY pinned DESC, sort_order ASC, updated_at DESC
                """,
                (str(group_name).strip(),),
            ).fetchall()
        else:
            item_rows = conn.execute(
                """
                SELECT item_id, group_name, stock_code, stock_name, note, pinned,
                       sort_order, created_at, updated_at
                FROM user_watchlist_item_v1
                ORDER BY pinned DESC, sort_order ASC, updated_at DESC
                """
            ).fetchall()

        stock_codes = [str(r["stock_code"]) for r in item_rows]
        news_hits_map = _build_frozen_news_hits_map(conn, stock_codes, anchor_for_news)
    finally:
        conn.close()

    qdc_cache: dict[str, dict[str, Any]] = {}
    enriched_items: list[dict[str, Any]] = []
    for r in item_rows:
        code = str(r["stock_code"])
        if code not in qdc_cache:
            qdc_cache[code] = _enrich_single_stock_qdc(code, target_day, market_path)
        qdc = qdc_cache[code]
        news_hit = news_hits_map.get(code) or {}
        display_name = (
            str(r["stock_name"]).strip()
            if (r["stock_name"] and str(r["stock_name"]).strip())
            else qdc.get("resolved_stock_name")
        )
        enriched_items.append(
            {
                "item_id": str(r["item_id"]),
                "group_name": str(r["group_name"]),
                "stock_code": code,
                "stock_name": display_name,
                "note": str(r["note"] or ""),
                "pinned": bool(r["pinned"]),
                "sort_order": int(r["sort_order"] or 0),
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
                "instrument_id": qdc["instrument_id"],
                "market": qdc["market"],
                "industry": qdc["industry"],
                "trade_day": qdc["trade_day"],
                "close": qdc["close"],
                "pct_1d": qdc["pct_1d"],
                "pct_5d": qdc["pct_5d"],
                "amount_yuan": qdc["amount_yuan"],
                "main_net_amount": qdc["main_net_amount"],
                "main_net_ratio": qdc["main_net_ratio"],
                "fact_score": qdc["fact_score"],
                "fact_rating": qdc["fact_rating"],
                "fact_quality_status": qdc["fact_quality_status"],
                "risk_status": qdc["risk_status"],
                "enrichment_status": qdc["enrichment_status"],
                "news_hit_count_7d": int(news_hit.get("news_hit_count_7d") or 0),
                "latest_news_id": news_hit.get("latest_news_id"),
                "latest_news_title": news_hit.get("latest_news_title"),
                "latest_news_date": news_hit.get("latest_news_date"),
                "formal_score_impact": False,
            }
        )

    return {
        "status": "ready" if enriched_items else "empty",
        "as_of": _utc_now_iso(),
        "trade_date": target_day,
        "groups": groups,
        "items": enriched_items,
        "total_count": len(enriched_items),
        "formal_score_impact": False,
        "writes_performed": False,
        "llm_calls": 0,
    }


def upsert_watchlist_item(
    *,
    stock_code: str,
    group_name: str | None = None,
    stock_name: str | None = None,
    note: str | None = None,
    pinned: bool | None = None,
    sort_order: int | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Idempotent upsert by (group_name, stock_code) into user_watchlist_item_v1."""
    norm_code = normalize_watchlist_stock_code(stock_code)
    clean_group = _clean_group_name(group_name)
    cleaned_note = str(note).strip() if note is not None else None
    if cleaned_note is not None and len(cleaned_note) > 200:
        raise ValueError("note length must be <= 200")

    cleaned_name = str(stock_name).strip() if (stock_name is not None and str(stock_name).strip()) else None
    if cleaned_name is None:
        cleaned_name = _lookup_stock_name_ro(norm_code, _resolve_market_path(market_db_path))

    now = _utc_now_iso()
    conn = db_connection.get_conn()
    try:
        _ensure_watchlist_table(conn)
        existing = conn.execute(
            """
            SELECT item_id, group_name, stock_code, stock_name, note, pinned,
                   sort_order, created_at, updated_at
            FROM user_watchlist_item_v1
            WHERE group_name = ? AND stock_code = ?
            """,
            (clean_group, norm_code),
        ).fetchone()

        if existing is not None:
            new_name = cleaned_name if cleaned_name is not None else existing["stock_name"]
            new_note = cleaned_note if cleaned_note is not None else str(existing["note"] or "")
            new_pinned = (1 if pinned else 0) if pinned is not None else int(existing["pinned"] or 0)
            new_sort = int(sort_order) if sort_order is not None else int(existing["sort_order"] or 0)
            conn.execute(
                """
                UPDATE user_watchlist_item_v1
                SET stock_name = ?, note = ?, pinned = ?, sort_order = ?, updated_at = ?
                WHERE item_id = ?
                """,
                (new_name, new_note, new_pinned, new_sort, now, existing["item_id"]),
            )
            conn.commit()
            return {
                "created": False,
                "item": {
                    "item_id": str(existing["item_id"]),
                    "group_name": clean_group,
                    "stock_code": norm_code,
                    "stock_name": new_name,
                    "note": new_note,
                    "pinned": bool(new_pinned),
                    "sort_order": new_sort,
                    "created_at": str(existing["created_at"]),
                    "updated_at": now,
                },
                "llm_calls": 0,
            }

        item_id = f"wl_{uuid.uuid4().hex[:12]}"
        init_note = cleaned_note if cleaned_note is not None else ""
        init_pinned = 1 if pinned else 0
        init_sort = int(sort_order) if sort_order is not None else 0
        conn.execute(
            """
            INSERT INTO user_watchlist_item_v1 (
                item_id, group_name, stock_code, stock_name, note, pinned,
                sort_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item_id,
                clean_group,
                norm_code,
                cleaned_name,
                init_note,
                init_pinned,
                init_sort,
                now,
                now,
            ),
        )
        conn.commit()
        return {
            "created": True,
            "item": {
                "item_id": item_id,
                "group_name": clean_group,
                "stock_code": norm_code,
                "stock_name": cleaned_name,
                "note": init_note,
                "pinned": bool(init_pinned),
                "sort_order": init_sort,
                "created_at": now,
                "updated_at": now,
            },
            "llm_calls": 0,
        }
    finally:
        conn.close()


def delete_watchlist_item(item_id: str) -> dict[str, Any]:
    """Delete one personal watchlist item by item_id."""
    cleaned = str(item_id or "").strip()
    if not cleaned:
        raise ValueError("item_id must be nonempty")
    conn = db_connection.get_conn()
    try:
        _ensure_watchlist_table(conn)
        cur = conn.execute(
            "DELETE FROM user_watchlist_item_v1 WHERE item_id = ?",
            (cleaned,),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise KeyError(f"Watchlist item not found: {cleaned}")
        return {"deleted": True, "item_id": cleaned, "llm_calls": 0}
    finally:
        conn.close()
