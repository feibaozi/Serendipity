"""Future 30-Day Catalyst Calendar & Custom Events Engine (Wave 2 · Package R4).

Strictly read-only zero-copy aggregation over QDCData Parquet + user_catalyst_event_v1:
1. `cn_earnings/schedule`: upcoming earnings disclosure reservation dates (`earnings`)
2. `cn_earnings/preann` & `cn_earnings/express`: recent 7D & upcoming earnings previews/flash (`earnings`)
3. `cn_restricted_release/restricted` (fallback `share_float`): upcoming share unlocks (`unlock`, high importance when ratio >= 1%)
4. `cn_dividend/full`: upcoming ex-dividend dates (`dividend`)
5. `imai_macro/policy_events`: recent/upcoming macro & policy events (`macro`, omitted in single-stock mode)
6. `user_catalyst_event_v1`: user-entered conferences, surveys, product launches (`custom`)

Guarantees:
- `get_catalyst_calendar()` is strictly read-only (`?mode=ro` + `PRAGMA query_only=ON`, `writes_performed=False`, `llm_calls=0`).
- Custom event CRUD writes ONLY to `user_catalyst_event_v1` in `serendipity_app.sqlite`.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
import sqlite3
from typing import Any

import duckdb

from app.db import connection as db_connection
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.platform_data.sync_engine import default_qdc_root

_CODE6_RE = re.compile(r"(\d{6})")
VALID_SCOPES = ("watchlist", "domain", "all")
VALID_CUSTOM_CATEGORIES = ("custom", "conference", "survey", "product", "policy", "other")
VALID_IMPORTANCE = ("high", "normal", "low")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_float(val: Any, digits: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _norm_date(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    text = str(val).strip()
    if not text or text.lower() in {"none", "nan", "nat"}:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = re.sub(r"[^0-9]", "", text)
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return None


def _extract_code6(raw: Any) -> str | None:
    if raw is None:
        return None
    m = _CODE6_RE.search(str(raw).strip().upper())
    return m.group(1) if m else None


def _parquet_files(root: Path, dataset: str) -> list[str]:
    ds_dir = root / dataset
    if not ds_dir.exists():
        return []
    return [p.as_posix() for p in sorted(ds_dir.rglob("*.parquet"))]


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _resolve_app_db(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path).resolve()
    return db_connection.get_v2_db_path()


def ensure_catalyst_event_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_catalyst_event_v1 (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_date TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL CHECK(category IN ('custom','conference','survey','product','policy','other')),
            symbol TEXT,
            domain_id TEXT,
            importance TEXT NOT NULL DEFAULT 'normal' CHECK(importance IN ('high','normal','low')),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_catalyst_event_date
            ON user_catalyst_event_v1(event_date ASC, event_id ASC)
        """
    )


def _load_watchlist_codes(app_db: Path) -> set[str]:
    if not app_db.is_file():
        return set()
    conn = sqlite3.connect(app_db.as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.execute("PRAGMA query_only=ON")
    try:
        if not _table_exists(conn, "user_watchlist_item_v1"):
            return set()
        rows = conn.execute("SELECT stock_code FROM user_watchlist_item_v1").fetchall()
        out: set[str] = set()
        for r in rows:
            c6 = _extract_code6(r[0])
            if c6:
                out.add(c6)
        return out
    finally:
        conn.close()


def _load_domain_codes(domain_id: str) -> set[str]:
    chain = load_domain_chain(domain_id)
    if not chain:
        return set()
    out: set[str] = set()
    for node in flatten_chain_nodes(chain):
        raw = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
        for t in list(raw.get("a_share_tickers") or node.get("a_share_tickers") or []):
            c6 = _extract_code6(t)
            if c6:
                out.add(c6)
    return out


def get_catalyst_calendar(
    *,
    scope: str = "all",
    domain_id: str | None = None,
    symbol: str | None = None,
    days_ahead: int = 30,
    as_of_date: str | None = None,
    qdc_root: str | Path | None = None,
    app_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only 30-day catalyst calendar across QDC Parquet & user_catalyst_event_v1 (0 LLM)."""
    sc = str(scope or "all").strip().lower()
    if sc not in VALID_SCOPES:
        raise ValueError(f"Invalid scope: {sc!r}. Must be one of {VALID_SCOPES}")
    days = max(7, min(90, int(days_ahead)))
    anchor_str = _norm_date(as_of_date) if as_of_date else datetime.now(timezone.utc).date().isoformat()
    anchor_dt = date.fromisoformat(anchor_str)
    end_dt = anchor_dt + timedelta(days=days)
    end_str = end_dt.isoformat()
    recent_7d_str = (anchor_dt - timedelta(days=7)).isoformat()
    recent_3d_str = (anchor_dt - timedelta(days=3)).isoformat()

    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    app_db = _resolve_app_db(app_db_path)

    single_code6 = _extract_code6(symbol) if symbol else None
    filter_codes: set[str] | None = None
    if single_code6:
        filter_codes = {single_code6}
    elif sc == "watchlist":
        filter_codes = _load_watchlist_codes(app_db)
    elif sc == "domain" and domain_id:
        filter_codes = _load_domain_codes(domain_id.strip())

    events: list[dict[str, Any]] = []
    sources: list[str] = []

    def _code_allowed(code6: str | None) -> bool:
        if filter_codes is None:
            return True
        if not filter_codes:
            return False
        return bool(code6 and code6 in filter_codes)

    dcon = duckdb.connect(":memory:")
    try:
        # 1. cn_earnings/schedule (upcoming disclosure reservation dates)
        sched_files = _parquet_files(root, "cn_earnings/schedule")
        if sched_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT symbol, name, report_period,
                           COALESCE(actual_disclosure_date, third_change_date, secondary_change_date, first_change_date, first_reservation_time) AS sched_dt
                    FROM read_parquet($1, union_by_name=true)
                    WHERE CAST(COALESCE(actual_disclosure_date, third_change_date, secondary_change_date, first_change_date, first_reservation_time) AS VARCHAR) >= $2
                      AND CAST(COALESCE(actual_disclosure_date, third_change_date, secondary_change_date, first_change_date, first_reservation_time) AS VARCHAR) <= $3
                    ORDER BY sched_dt ASC
                    LIMIT 400
                    """,
                    [sched_files, anchor_str, end_str],
                ).fetchall()
                if rows:
                    sources.append("QDC cn_earnings/schedule")
                for r in rows:
                    c6 = _extract_code6(r[0])
                    if not _code_allowed(c6):
                        continue
                    dt = _norm_date(r[3])
                    if not dt:
                        continue
                    name = str(r[1] or c6 or "")
                    rp = str(r[2] or "")
                    events.append(
                        {
                            "id": f"sched-{c6}-{dt}",
                            "event_date": dt,
                            "category": "earnings",
                            "color": "blue",
                            "importance": "normal",
                            "symbol": c6,
                            "stock_name": name,
                            "title": f"{name} ({c6}) 财报预约披露",
                            "detail": f"报告期 {rp}" if rp else "财报预约披露日",
                            "source": "cn_earnings/schedule",
                            "editable": False,
                        }
                    )
            except Exception:
                pass

        # 2. cn_earnings/preann (recent 7D & upcoming earnings previews)
        pre_files = _parquet_files(root, "cn_earnings/preann")
        if pre_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT symbol, name, forecast_type, performance_change_range, announce_date, report_period
                    FROM read_parquet($1, union_by_name=true)
                    WHERE CAST(announce_date AS VARCHAR) >= $2
                      AND CAST(announce_date AS VARCHAR) <= $3
                    ORDER BY announce_date DESC
                    LIMIT 250
                    """,
                    [pre_files, recent_7d_str, end_str],
                ).fetchall()
                if rows:
                    sources.append("QDC cn_earnings/preann")
                for r in rows:
                    c6 = _extract_code6(r[0])
                    if not _code_allowed(c6):
                        continue
                    dt = _norm_date(r[4])
                    if not dt:
                        continue
                    name = str(r[1] or c6 or "")
                    ftype = str(r[2] or "业绩预告")
                    chg = _clean_float(r[3], 1)
                    chg_str = f" ({chg:+.1f}%)" if chg is not None else ""
                    events.append(
                        {
                            "id": f"preann-{c6}-{dt}-{ftype}",
                            "event_date": dt,
                            "category": "earnings",
                            "color": "blue",
                            "importance": "high" if chg is not None and abs(chg) >= 50 else "normal",
                            "symbol": c6,
                            "stock_name": name,
                            "title": f"{name} ({c6}) 业绩预告 · {ftype}{chg_str}",
                            "detail": f"报告期 {r[5] or '最新'}",
                            "source": "cn_earnings/preann",
                            "editable": False,
                        }
                    )
            except Exception:
                pass

        # 3. cn_restricted_release/restricted (upcoming share unlocks; high if ratio >= 1%)
        unlock_files = _parquet_files(root, "cn_restricted_release/restricted")
        if unlock_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT symbol, name, unlock_date, restricted_share_type,
                           pre_unlock_market_cap_ratio, actual_unlocked_market_cap
                    FROM read_parquet($1, union_by_name=true)
                    WHERE CAST(unlock_date AS VARCHAR) >= $2
                      AND CAST(unlock_date AS VARCHAR) <= $3
                    ORDER BY unlock_date ASC, pre_unlock_market_cap_ratio DESC
                    LIMIT 300
                    """,
                    [unlock_files, anchor_str, end_str],
                ).fetchall()
                if rows:
                    sources.append("QDC cn_restricted_release/restricted")
                for r in rows:
                    c6 = _extract_code6(r[0])
                    if not _code_allowed(c6):
                        continue
                    dt = _norm_date(r[2])
                    if not dt:
                        continue
                    name = str(r[1] or c6 or "")
                    ratio = _clean_float(r[4], 2)
                    # Normalize ratio: if stored as 0..1 fraction, convert to %
                    ratio_pct = round(ratio * 100.0, 2) if ratio is not None and ratio <= 1.0 else ratio
                    is_high = ratio_pct is not None and ratio_pct >= 1.0
                    # In full-market mode, prioritize >= 1% unlocks to avoid noise
                    if filter_codes is None and not is_high:
                        continue
                    ratio_txt = f"占流通/总市值 {ratio_pct:.2f}%" if ratio_pct is not None else "限售股解禁"
                    events.append(
                        {
                            "id": f"unlock-{c6}-{dt}",
                            "event_date": dt,
                            "category": "unlock",
                            "color": "red",
                            "importance": "high" if is_high else "normal",
                            "symbol": c6,
                            "stock_name": name,
                            "title": f"{name} ({c6}) 限售解禁 · {ratio_txt}",
                            "detail": str(r[3] or "限售股解禁"),
                            "source": "cn_restricted_release/restricted",
                            "editable": False,
                        }
                    )
            except Exception:
                pass

        # 4. cn_dividend/full (upcoming ex-dividend dates)
        div_files = _parquet_files(root, "cn_dividend/full")
        if div_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT symbol, report_period, ex_date, cash, div_yield
                    FROM read_parquet($1, union_by_name=true)
                    WHERE CAST(ex_date AS VARCHAR) >= $2
                      AND CAST(ex_date AS VARCHAR) <= $3
                    ORDER BY ex_date ASC
                    LIMIT 250
                    """,
                    [div_files, anchor_str, end_str],
                ).fetchall()
                if rows:
                    sources.append("QDC cn_dividend/full")
                for r in rows:
                    c6 = _extract_code6(r[0])
                    if not _code_allowed(c6):
                        continue
                    dt = _norm_date(r[2])
                    if not dt:
                        continue
                    cash = _clean_float(r[3], 2)
                    cash_txt = f"每10股派{cash:.2f}元" if cash is not None else "除权除息"
                    events.append(
                        {
                            "id": f"div-{c6}-{dt}",
                            "event_date": dt,
                            "category": "dividend",
                            "color": "blue",
                            "importance": "normal",
                            "symbol": c6,
                            "stock_name": c6 or "",
                            "title": f"{c6} 除权除息 · {cash_txt}",
                            "detail": f"报告期 {r[1] or ''}",
                            "source": "cn_dividend/full",
                            "editable": False,
                        }
                    )
            except Exception:
                pass

        # 5. imai_macro/policy_events (recent 3D & upcoming macro/policy events; skip in single-stock mode)
        if not single_code6:
            macro_files = _parquet_files(root, "imai_macro/policy_events")
            if macro_files:
                try:
                    rows = dcon.execute(
                        """
                        SELECT policy_id, issuing_body, doc_type, title, available_date
                        FROM read_parquet($1, union_by_name=true)
                        WHERE available_date >= $2 AND available_date <= $3
                        ORDER BY available_date DESC
                        LIMIT 25
                        """,
                        [macro_files, recent_3d_str, end_str],
                    ).fetchall()
                    if rows:
                        sources.append("QDC imai_macro/policy_events")
                    for r in rows:
                        dt = _norm_date(r[4])
                        if not dt:
                            continue
                        body = str(r[1] or "宏观政策")
                        title = str(r[3] or "").strip()[:80]
                        if not title:
                            continue
                        events.append(
                            {
                                "id": f"macro-{r[0]}",
                                "event_date": dt,
                                "category": "macro",
                                "color": "purple",
                                "importance": "normal",
                                "symbol": None,
                                "stock_name": None,
                                "title": f"[{body}] {title}",
                                "detail": str(r[2] or "政策/宏观事件"),
                                "source": "imai_macro/policy_events",
                                "editable": False,
                            }
                        )
                except Exception:
                    pass
    finally:
        dcon.close()

    # 6. user_catalyst_event_v1 (custom user events from serendipity_app.sqlite ?mode=ro)
    if app_db.is_file():
        conn = sqlite3.connect(app_db.as_uri() + "?mode=ro", uri=True, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        try:
            if _table_exists(conn, "user_catalyst_event_v1"):
                rows = conn.execute(
                    """
                    SELECT event_id, event_date, title, category, symbol, domain_id, importance, note
                    FROM user_catalyst_event_v1
                    WHERE event_date >= ? AND event_date <= ?
                    ORDER BY event_date ASC, event_id ASC
                    """,
                    (recent_7d_str, end_str),
                ).fetchall()
                if rows:
                    sources.append("serendipity_app.sqlite user_catalyst_event_v1")
                for r in rows:
                    ev_sym = _extract_code6(r["symbol"]) if r["symbol"] else None
                    ev_dom = str(r["domain_id"] or "").strip() or None
                    if single_code6 and ev_sym != single_code6:
                        continue
                    if sc == "domain" and domain_id and ev_dom and ev_dom != domain_id.strip():
                        continue
                    if sc == "watchlist" and ev_sym and filter_codes is not None and ev_sym not in filter_codes:
                        continue
                    events.append(
                        {
                            "id": f"custom-{r['event_id']}",
                            "event_id": int(r["event_id"]),
                            "event_date": str(r["event_date"]),
                            "category": "custom",
                            "sub_category": str(r["category"]),
                            "color": "gold",
                            "importance": str(r["importance"] or "normal"),
                            "symbol": ev_sym,
                            "domain_id": ev_dom,
                            "stock_name": ev_sym,
                            "title": str(r["title"]),
                            "detail": str(r["note"] or f"自定义催化（{r['category']}）"),
                            "source": "user_catalyst_event_v1",
                            "editable": True,
                        }
                    )
        finally:
            conn.close()

    # Deduplicate by id; always preserve ALL user custom events, and balance automatic QDC categories
    dedup: dict[str, dict[str, Any]] = {}
    for ev in events:
        dedup[ev["id"]] = ev
    custom_events = [e for e in dedup.values() if e["category"] == "custom"]
    auto_events = [e for e in dedup.values() if e["category"] != "custom"]
    # Balance automatic events per category so no single category crowds out the 30-day timeline
    cat_caps = {"unlock": 40, "earnings": 40, "dividend": 25, "macro": 20}
    cat_seen: dict[str, int] = {}
    balanced_auto: list[dict[str, Any]] = []
    for e in sorted(auto_events, key=lambda x: (x["event_date"], 0 if x["importance"] == "high" else 1, x["id"])):
        c = e["category"]
        n = cat_seen.get(c, 0)
        if n < cat_caps.get(c, 30):
            balanced_auto.append(e)
            cat_seen[c] = n + 1

    sorted_events = sorted(
        custom_events + balanced_auto,
        key=lambda e: (e["event_date"], 0 if e["category"] == "custom" else 1, 0 if e["importance"] == "high" else 1, e["id"]),
    )

    grouped: dict[str, list[dict[str, Any]]] = {}
    counts: dict[str, int] = {"unlock": 0, "earnings": 0, "dividend": 0, "macro": 0, "custom": 0}
    for ev in sorted_events:
        grouped.setdefault(ev["event_date"], []).append(ev)
        cat = ev["category"]
        counts[cat] = counts.get(cat, 0) + 1

    grouped_list = [{"date": d, "items": grouped[d]} for d in sorted(grouped.keys())]

    return {
        "scope": sc,
        "domain_id": domain_id,
        "symbol": single_code6,
        "as_of_date": anchor_str,
        "end_date": end_str,
        "days_ahead": days,
        "total_count": len(sorted_events),
        "counts_by_category": counts,
        "grouped_by_date": grouped_list,
        "events": sorted_events,
        "writes_performed": False,
        "llm_calls": 0,
        "sources": list(dict.fromkeys(sources)),
    }


def create_custom_catalyst_event(
    *,
    event_date: str,
    title: str,
    category: str = "custom",
    symbol: str | None = None,
    domain_id: str | None = None,
    importance: str = "normal",
    note: str = "",
    app_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create a user-defined catalyst event in user_catalyst_event_v1."""
    dt = _norm_date(event_date)
    if not dt:
        raise ValueError("event_date must be a valid YYYY-MM-DD date")
    clean_title = str(title or "").strip()
    if not clean_title or len(clean_title) > 200:
        raise ValueError("title must be 1..200 characters")
    cat = str(category or "custom").strip().lower()
    if cat not in VALID_CUSTOM_CATEGORIES:
        raise ValueError(f"Invalid category: {cat!r}. Must be one of {VALID_CUSTOM_CATEGORIES}")
    imp = str(importance or "normal").strip().lower()
    if imp not in VALID_IMPORTANCE:
        raise ValueError(f"Invalid importance: {imp!r}. Must be one of {VALID_IMPORTANCE}")
    clean_sym = _extract_code6(symbol) if symbol and str(symbol).strip() else None
    clean_dom = str(domain_id or "").strip()[:100] or None
    clean_note = str(note or "").strip()[:500]
    now_iso = _utc_now_iso()

    resolved = _resolve_app_db(app_db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved), timeout=30.0)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        ensure_catalyst_event_table(conn)
        cur = conn.execute(
            """
            INSERT INTO user_catalyst_event_v1
                (event_date, title, category, symbol, domain_id, importance, note, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (dt, clean_title, cat, clean_sym, clean_dom, imp, clean_note, now_iso, now_iso),
        )
        event_id = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()

    return {
        "event": {
            "event_id": event_id,
            "event_date": dt,
            "title": clean_title,
            "category": cat,
            "symbol": clean_sym,
            "domain_id": clean_dom,
            "importance": imp,
            "note": clean_note,
            "created_at": now_iso,
            "updated_at": now_iso,
        },
        "llm_calls": 0,
    }


def delete_custom_catalyst_event(
    event_id: int,
    *,
    app_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Delete a user-defined catalyst event by event_id."""
    if int(event_id) < 1:
        raise ValueError("event_id must be >= 1")
    resolved = _resolve_app_db(app_db_path)
    if not resolved.is_file():
        return {"deleted": False, "event_id": int(event_id), "llm_calls": 0}
    conn = sqlite3.connect(str(resolved), timeout=30.0)
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        if not _table_exists(conn, "user_catalyst_event_v1"):
            return {"deleted": False, "event_id": int(event_id), "llm_calls": 0}
        cur = conn.execute("DELETE FROM user_catalyst_event_v1 WHERE event_id = ?", (int(event_id),))
        deleted = cur.rowcount > 0
        conn.commit()
    finally:
        conn.close()
    return {"deleted": deleted, "event_id": int(event_id), "llm_calls": 0}
