from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.db.connection import get_market_db_path
from app.platform_data.market_store import DOMAINS, connect_ro
from app.platform_data.queries.common import (
    DOMAIN_LABELS,
    _dedup_latest_by_first_col,
    _effective_factors_for_instrument,
    _latest_pub_id,
    _lookup_factor,
    _resolve_instrument_conn,
    _resolve_store,
    normalize_qdc_index_code,
    resolve_instrument,
    search_instruments,
)


def get_watermarks(store_path: str | Path | None = None) -> dict[str, Any]:
    path = _resolve_store(store_path)
    conn = connect_ro(path)
    try:
        agg_rows = conn.execute(
            """
            SELECT domain,
                   COUNT(*) AS publication_count,
                   COALESCE(SUM(inserted), 0) AS row_count,
                   COALESCE(SUM(revised), 0) AS revision_count,
                   MIN(source_min_day) AS min_day,
                   MAX(source_max_day) AS max_day
            FROM dataset_publication
            GROUP BY domain
            """
        ).fetchall()
        agg_map = {str(r["domain"]): dict(r) for r in agg_rows}

        domains_out: dict[str, Any] = {}
        domain_list: list[dict[str, Any]] = []
        ready_count = 0
        paused_count = 0
        total_row_count = 0

        for domain in DOMAINS:
            pub = conn.execute(
                """
                SELECT id, batch_key, source_min_day, source_max_day, published_at,
                       inserted, revised, unchanged, manifest_json
                FROM dataset_publication
                WHERE domain=?
                ORDER BY id DESC LIMIT 1
                """,
                (domain,),
            ).fetchone()
            ptr = conn.execute(
                """
                SELECT product_id, publication_id, pause_reason, enabled
                FROM product_pointer
                WHERE domain=?
                ORDER BY product_id
                """,
                (domain,),
            ).fetchall()
            products = [dict(r) for r in ptr]
            pause_reasons = [
                str(p["pause_reason"]).strip()
                for p in products
                if p.get("pause_reason") and str(p["pause_reason"]).strip()
            ]
            disabled_products = [p for p in products if int(p.get("enabled", 1) or 0) == 0]
            paused = bool(pause_reasons or disabled_products)
            pause_reason = "; ".join(dict.fromkeys(pause_reasons)) or (
                "产品指针已停用" if disabled_products else None
            )
            enabled = not paused
            if paused:
                paused_count += 1

            agg = agg_map.get(domain) or {}
            row_count = int(agg.get("row_count") or 0)
            revision_count = int(agg.get("revision_count") or 0)
            publication_count = int(agg.get("publication_count") or 0)
            total_row_count += row_count

            if pub is None:
                entry = {
                    "domain": domain,
                    "label": DOMAIN_LABELS.get(domain, domain),
                    "status": "empty",
                    "publication_id": None,
                    "publication_count": 0,
                    "platform_updated_at": None,
                    "source_min_day": None,
                    "source_max_day": None,
                    "row_count": 0,
                    "revision_count": 0,
                    "inserted": 0,
                    "revised": 0,
                    "unchanged": 0,
                    "missing_files": [],
                    "paused": paused,
                    "pause_reason": pause_reason,
                    "enabled": enabled,
                    "gap_summary": f"已暂停：{pause_reason}" if paused else "尚未同步",
                    "products": products,
                }
            else:
                ready_count += 1
                manifest = json.loads(pub["manifest_json"])
                missing_files = list(manifest.get("missing_files") or [])
                min_day = agg.get("min_day") or pub["source_min_day"]
                max_day = agg.get("max_day") or pub["source_max_day"]
                gap_parts: list[str] = []
                if paused:
                    gap_parts.append(f"已暂停：{pause_reason}")
                if missing_files:
                    gap_parts.append(f"缺失 {len(missing_files)} 个源文件")
                if domain == "board_industry":
                    gap_parts.append("成分属观测快照（历史完整分母未知）")
                elif domain == "financial_current":
                    gap_parts.append("仅当前版财报摘要（非 PIT 历史）")
                gap_summary = "；".join(gap_parts) if gap_parts else "无缺项"
                entry = {
                    "domain": domain,
                    "label": DOMAIN_LABELS.get(domain, domain),
                    "status": "paused" if paused else "ready",
                    "publication_id": pub["id"],
                    "publication_count": publication_count,
                    "batch_key": pub["batch_key"],
                    "platform_updated_at": pub["published_at"],
                    "source_min_day": min_day,
                    "source_max_day": max_day,
                    "row_count": row_count,
                    "revision_count": revision_count,
                    "inserted": pub["inserted"],
                    "revised": pub["revised"],
                    "unchanged": pub["unchanged"],
                    "missing_files": missing_files,
                    "paused": paused,
                    "pause_reason": pause_reason,
                    "enabled": enabled,
                    "gap_summary": gap_summary,
                    "products": products,
                }
            domains_out[domain] = entry
            domain_list.append(entry)

        latest_trade_day = (domains_out.get("stock_daily") or {}).get("source_max_day")
        return {
            "configured": True,
            "store_exists": True,
            "writes_performed": False,
            "store_path": str(path),
            "domain_count": len(DOMAINS),
            "ready_count": ready_count,
            "empty_count": len(DOMAINS) - ready_count,
            "paused_count": paused_count,
            "total_row_count": total_row_count,
            "latest_trade_day": latest_trade_day,
            "domains": domains_out,
            "domain_list": domain_list,
        }
    finally:
        conn.close()



def get_qdc_watermarks_overview(store_path: str | Path | None = None) -> dict[str, Any]:
    """Read-only QDC 9-domain watermark summary that degrades cleanly when unconfigured."""
    resolved = Path(store_path).resolve() if store_path is not None else get_market_db_path(configured_only=True)
    if resolved is None or not resolved.exists():
        empty_domains: dict[str, Any] = {}
        domain_list: list[dict[str, Any]] = []
        reason = "未配置 SERENDIPITY_MARKET_DB" if resolved is None else f"市场库文件不存在：{resolved}"
        for domain in DOMAINS:
            entry = {
                "domain": domain,
                "label": DOMAIN_LABELS.get(domain, domain),
                "status": "unconfigured" if resolved is None else "missing",
                "publication_id": None,
                "publication_count": 0,
                "platform_updated_at": None,
                "source_min_day": None,
                "source_max_day": None,
                "row_count": 0,
                "revision_count": 0,
                "inserted": 0,
                "revised": 0,
                "unchanged": 0,
                "missing_files": [],
                "paused": False,
                "pause_reason": None,
                "enabled": False,
                "gap_summary": reason,
                "products": [],
            }
            empty_domains[domain] = entry
            domain_list.append(entry)
        return {
            "configured": resolved is not None,
            "store_exists": False,
            "writes_performed": False,
            "store_path": str(resolved) if resolved is not None else None,
            "domain_count": len(DOMAINS),
            "ready_count": 0,
            "empty_count": len(DOMAINS),
            "paused_count": 0,
            "total_row_count": 0,
            "latest_trade_day": None,
            "domains": empty_domains,
            "domain_list": domain_list,
        }
    return get_watermarks(resolved)



def get_trading_calendar(
    *,
    exchange: str = "SSE",
    start_date: str | None = None,
    end_date: str | None = None,
    open_only: bool = False,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    if start_date:
        date.fromisoformat(start_date)
    if end_date:
        date.fromisoformat(end_date)
    conn = connect_ro(_resolve_store(store_path))
    try:
        pub_cap = _latest_pub_id(conn, "identity_calendar", publication_id)
        if pub_cap is None:
            return []
        where = ["exchange=?", "publication_id<=?"]
        params: list[Any] = [exchange.upper(), pub_cap]
        if start_date:
            where.append("trade_day>=?")
            params.append(start_date)
        if end_date:
            where.append("trade_day<=?")
            params.append(end_date)
        sql = (
            "SELECT exchange, trade_day, publication_id, is_open, pretrade_day, nexttrade_day, confirmed "
            "FROM ("
            "  SELECT *, ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn "
            f" FROM trade_calendar WHERE {' AND '.join(where)}"
            ") WHERE rn = 1 ORDER BY trade_day"
        )
        rows = [dict(r) for r in conn.execute(sql, params)]
        if open_only:
            rows = [r for r in rows if r["is_open"] == 1]
        return rows
    finally:
        conn.close()



def get_latest_market_trade_day(store_path: str | Path | None = None) -> str | None:
    """Return the latest observed stock_daily trade_day in qdc_market.sqlite."""
    conn = connect_ro(_resolve_store(store_path))
    try:
        row = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
        return str(row[0]) if row and row[0] else None
    finally:
        conn.close()



def get_latest_open_trade_day(
    on_or_before: str,
    *,
    exchange: str = "SSE",
    inclusive: bool = True,
    store_path: str | Path | None = None,
) -> str | None:
    """Return latest open trade_day from trade_calendar (bounded by observed stock_daily max day)."""
    date.fromisoformat(on_or_before)
    conn = connect_ro(_resolve_store(store_path))
    try:
        op = "<=" if inclusive else "<"
        row = conn.execute(
            f"""
            SELECT MAX(trade_day) FROM (
                SELECT trade_day, is_open,
                       ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                FROM trade_calendar
                WHERE exchange=? AND trade_day {op} ?
            ) WHERE rn = 1 AND is_open = 1
            """,
            (exchange.upper(), on_or_before),
        ).fetchone()
        cal_day = str(row[0]) if row and row[0] else None
        max_daily = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
        max_daily_str = str(max_daily[0]) if max_daily and max_daily[0] else None
        if cal_day and max_daily_str:
            return min(cal_day, max_daily_str)
        return cal_day or max_daily_str
    finally:
        conn.close()



def get_open_trade_days(
    start: str,
    end: str,
    *,
    exchange: str = "SSE",
    store_path: str | Path | None = None,
) -> list[str]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        return []
    conn = connect_ro(_resolve_store(store_path))
    try:
        rows = conn.execute(
            """
            SELECT trade_day FROM (
                SELECT trade_day, is_open,
                       ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                FROM trade_calendar
                WHERE exchange=? AND trade_day BETWEEN ? AND ?
            ) WHERE rn = 1 AND is_open = 1
            ORDER BY trade_day ASC
            """,
            (exchange.upper(), start, end),
        ).fetchall()
        return [str(r["trade_day"]) for r in rows]
    finally:
        conn.close()



def get_source_observed_days(
    start: str,
    end: str,
    *,
    store_path: str | Path | None = None,
) -> list[str]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        return []
    conn = connect_ro(_resolve_store(store_path))
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT trade_day
            FROM stock_daily
            WHERE trade_day BETWEEN ? AND ? AND close IS NOT NULL
            ORDER BY trade_day ASC
            """,
            (start, end),
        ).fetchall()
        return [str(r["trade_day"]) for r in rows]
    finally:
        conn.close()

