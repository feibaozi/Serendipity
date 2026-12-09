"""Unified read-only query facade over qdc_market.sqlite.

All business consumers read market/reference facts through this facade, which
always opens the database strictly read-only (?mode=ro + PRAGMA query_only=ON).
"""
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


def get_tradable_universe(
    trade_day: str,
    *,
    exchange: str = "SSE",
    exclude_suspended: bool = True,
    exclude_st: bool = False,
    a_share_only: bool = True,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        cal = conn.execute(
            """
            SELECT is_open, confirmed FROM trade_calendar
            WHERE exchange=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (exchange.upper(), trade_day),
        ).fetchone()
        cal_open = bool(cal["is_open"]) if cal and cal["is_open"] is not None else None
        cal_confirmed = bool(cal["confirmed"]) if cal and cal["confirmed"] is not None else None

        # Latest instrument_identity rows
        inst_rows = conn.execute(
            """
            SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
            ) WHERE rn = 1
            ORDER BY instrument_id
            """
        ).fetchall()

        # Active suspensions on trade_day (half-open [start_day, resume_day))
        susp_rows = conn.execute(
            """
            SELECT instrument_id, start_day, resume_day
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                ) AS rn
                FROM stock_suspend
                WHERE start_day <= ?
            ) WHERE rn = 1 AND (resume_day IS NULL OR resume_day > ?)
            """,
            (trade_day, trade_day),
        ).fetchall()
        suspended_ids = {r["instrument_id"] for r in susp_rows}

        # Active ST intervals on trade_day (half-open [start_day, end_day))
        st_rows = conn.execute(
            """
            SELECT instrument_id, start_day, end_day
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                ) AS rn
                FROM stock_st
                WHERE start_day <= ?
            ) WHERE rn = 1 AND (end_day IS NULL OR end_day > ?)
            """,
            (trade_day, trade_day),
        ).fetchall()
        st_ids = {r["instrument_id"] for r in st_rows}

        instruments: list[dict[str, Any]] = []
        suspended_filtered = 0
        st_filtered = 0
        for r in inst_rows:
            if a_share_only and not r["is_a_share"]:
                continue
            listing = r["listing_date"]
            if listing and listing > trade_day:
                continue
            iid = r["instrument_id"]
            is_susp = iid in suspended_ids
            is_st = iid in st_ids
            if exclude_suspended and is_susp:
                suspended_filtered += 1
                continue
            if exclude_st and is_st:
                st_filtered += 1
                continue
            instruments.append(
                {
                    "instrument_id": iid,
                    "code6": r["code6"],
                    "market": r["market"],
                    "name": r["name"],
                    "listing_date": listing,
                    "is_suspended": is_susp,
                    "is_st": is_st,
                }
            )
        return {
            "trade_day": trade_day,
            "exchange": exchange.upper(),
            "calendar_open": cal_open,
            "calendar_confirmed": cal_confirmed,
            "count": len(instruments),
            "suspended_count": len(suspended_ids),
            "suspended_filtered": suspended_filtered,
            "st_count": len(st_ids),
            "st_filtered": st_filtered,
            "instruments": instruments,
        }
    finally:
        conn.close()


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


def get_stock_daily(
    symbol: str,
    start: str,
    end: str,
    *,
    adj_mode: str = "raw",
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")
    if adj_mode not in {"raw", "hfq", "qfq"}:
        raise ValueError("adj_mode must be one of 'raw', 'hfq', 'qfq'")
    conn = connect_ro(_resolve_store(store_path))
    try:
        try:
            inst = _resolve_instrument_conn(conn, symbol)
            instrument_id = inst["instrument_id"]
        except ValueError:
            instrument_id = symbol.strip().upper()

        pub_cap = _latest_pub_id(conn, "stock_daily", publication_id)
        if pub_cap is None:
            return []

        rows = conn.execute(
            """
            SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                   volume_shares, amount_yuan
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM stock_daily
                WHERE instrument_id=? AND trade_day BETWEEN ? AND ? AND publication_id<=?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (instrument_id, start, end, pub_cap),
        ).fetchall()

        factors: list[tuple[str, float]] = []
        qfq_anchor: float | None = None
        if adj_mode in {"hfq", "qfq"}:
            ref_pub = _latest_pub_id(conn, "reference_events", None)
            factors = _effective_factors_for_instrument(conn, instrument_id, end, ref_pub)
            if adj_mode == "qfq" and factors:
                qfq_anchor = _lookup_factor(factors, end)

        result: list[dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            item["adj_mode"] = adj_mode
            if adj_mode == "raw":
                item["adj_factor"] = None
                result.append(item)
                continue
            factor = _lookup_factor(factors, item["trade_day"])
            if adj_mode == "hfq":
                mult = factor
            else:
                mult = (factor / qfq_anchor) if (factor is not None and qfq_anchor) else None
            item["adj_factor"] = mult
            for col in ("open", "high", "low", "close"):
                val = item[col]
                item[col] = (val * mult) if (val is not None and mult is not None) else None
            result.append(item)
        return result
    finally:
        conn.close()


def _dedup_latest_by_first_col(rows: list[sqlite3.Row]) -> dict[str, dict[str, Any]]:
    """Input rows must be ordered by (key, publication_id DESC)."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = r[0]
        if key not in out:
            out[key] = dict(r)
    return out


def get_market_cross_section(
    trade_day: str,
    *,
    store_path: str | Path | None = None,
    include_valuation: bool = True,
    include_mainflow: bool = True,
) -> list[dict[str, Any]]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        daily_rows = conn.execute(
            """
            SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                   volume_shares, amount_yuan
            FROM stock_daily
            WHERE trade_day=?
            ORDER BY instrument_id ASC, publication_id DESC
            """,
            (trade_day,),
        ).fetchall()
        daily_map = _dedup_latest_by_first_col(daily_rows)

        limit_rows = conn.execute(
            """
            SELECT instrument_id, trading_state, close_limit_up, close_limit_down,
                   touched_up, touched_down, pct_chg, limit_up_time, board_start_time,
                   limit_up_streak, tag, sector
            FROM stock_limit_status
            WHERE trade_day=?
            ORDER BY instrument_id ASC, publication_id DESC
            """,
            (trade_day,),
        ).fetchall()
        limit_map = _dedup_latest_by_first_col(limit_rows)

        val_map: dict[str, dict[str, Any]] = {}
        if include_valuation:
            val_rows = conn.execute(
                """
                SELECT instrument_id, pe_ttm, pb, ps_ttm, market_cap,
                       circulating_market_cap, total_shares, circulating_shares
                FROM stock_valuation_daily
                WHERE trade_day=?
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                (trade_day,),
            ).fetchall()
            val_map = _dedup_latest_by_first_col(val_rows)

        mf_map: dict[str, dict[str, Any]] = {}
        if include_mainflow:
            mf_rows = conn.execute(
                """
                SELECT instrument_id, main_net_amount, main_net_ratio,
                       mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio
                FROM stock_mainflow_daily
                WHERE trade_day=?
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                (trade_day,),
            ).fetchall()
            mf_map = _dedup_latest_by_first_col(mf_rows)

        all_ids = sorted(daily_map.keys())
        result: list[dict[str, Any]] = []
        for iid in all_ids:
            row = dict(daily_map[iid])
            lim = limit_map.get(iid)
            if lim:
                for k, v in lim.items():
                    if k != "instrument_id":
                        row[k] = v
            if include_valuation:
                val = val_map.get(iid)
                if val:
                    for k, v in val.items():
                        if k != "instrument_id":
                            row[k] = v
            if include_mainflow:
                mf = mf_map.get(iid)
                if mf:
                    for k, v in mf.items():
                        if k != "instrument_id":
                            row[k] = v
            result.append(row)
        return result
    finally:
        conn.close()


def get_index_daily(
    index_code: str,
    start: str,
    end: str,
    *,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")
    conn = connect_ro(_resolve_store(store_path))
    try:
        pub_cap = _latest_pub_id(conn, "index_daily", publication_id)
        if pub_cap is None:
            return []
        rows = conn.execute(
            """
            SELECT index_code, trade_day, publication_id, open, high, low, close, volume, amount
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY index_code, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM index_daily
                WHERE index_code=? AND trade_day BETWEEN ? AND ? AND publication_id<=?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (index_code.strip().upper(), start, end, pub_cap),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_board_observations(
    trade_day: str,
    *,
    system: str = "eastmoney",
    board_code: str | None = None,
    include_members: bool = False,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(trade_day)
    conn = connect_ro(_resolve_store(store_path))
    try:
        params_dir: list[Any] = [system, trade_day]
        board_filter = ""
        if board_code:
            board_filter = " AND board_code=?"
            params_dir.append(board_code.strip().upper())

        dir_rows = conn.execute(
            f"""
            SELECT board_code, name, classification, directory_pct, publication_id
            FROM board_directory
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        dir_map = _dedup_latest_by_first_col(dir_rows)

        daily_rows = conn.execute(
            f"""
            SELECT board_code, open, high, low, close, price_pct, volume, amount, publication_id
            FROM board_daily
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        daily_map = _dedup_latest_by_first_col(daily_rows)

        mset_rows = conn.execute(
            f"""
            SELECT board_code, member_set_hash, observed_member_count, expected_member_count, publication_id
            FROM board_member_set
            WHERE system=? AND trade_day=? {board_filter}
            ORDER BY board_code ASC, publication_id DESC
            """,
            params_dir,
        ).fetchall()
        mset_map = _dedup_latest_by_first_col(mset_rows)

        all_codes = sorted(set(dir_map) | set(daily_map) | set(mset_map))
        result: list[dict[str, Any]] = []
        for code in all_codes:
            drow = dir_map.get(code)
            prow = daily_map.get(code)
            mrow = mset_map.get(code)
            entry: dict[str, Any] = {
                "system": system,
                "board_code": code,
                "trade_day": trade_day,
                "name": drow["name"] if drow else None,
                "classification": drow["classification"] if drow else None,
                "directory_pct": drow["directory_pct"] if drow else None,
                "open": prow["open"] if prow else None,
                "high": prow["high"] if prow else None,
                "low": prow["low"] if prow else None,
                "close": prow["close"] if prow else None,
                "price_pct": prow["price_pct"] if prow else None,
                "volume": prow["volume"] if prow else None,
                "amount": prow["amount"] if prow else None,
                "observed_member_count": mrow["observed_member_count"] if mrow else None,
                "expected_member_count": mrow["expected_member_count"] if mrow else None,
                "member_status": "observed_incomplete" if mrow else "unknown",
            }
            if include_members:
                if mrow:
                    members = [
                        r[0]
                        for r in conn.execute(
                            "SELECT member_code FROM board_member WHERE member_set_hash=? ORDER BY member_code",
                            (mrow["member_set_hash"],),
                        ).fetchall()
                    ]
                    entry["members"] = members
                else:
                    entry["members"] = []
            result.append(entry)
        return result
    finally:
        conn.close()


def get_financial_current(
    symbol: str,
    *,
    report_period: str | None = None,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    if report_period:
        date.fromisoformat(report_period)
    conn = connect_ro(_resolve_store(store_path))
    try:
        try:
            inst = _resolve_instrument_conn(conn, symbol)
            instrument_id = inst["instrument_id"]
        except ValueError:
            instrument_id = symbol.strip().upper()

        pub_cap = _latest_pub_id(conn, "financial_current", publication_id)
        if pub_cap is None:
            return []

        where = ["instrument_id=?", "publication_id<=?"]
        params: list[Any] = [instrument_id, pub_cap]
        if report_period:
            where.append("report_period=?")
            params.append(report_period)
        rows = conn.execute(
            f"""
            SELECT instrument_id, report_period, publication_id, report_type, notice_date,
                   update_date, currency, listed_at_report_date, sales_gross_margin_pct,
                   sales_net_margin_pct, debt_to_assets_pct, total_operating_revenue_yoy_pct,
                   parent_netprofit_yoy_pct, weighted_roe_pct
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, report_period ORDER BY publication_id DESC
                ) AS rn
                FROM stock_financial_current
                WHERE {' AND '.join(where)}
            ) WHERE rn = 1
            ORDER BY report_period ASC
            """,
            params,
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["time_mode"] = "current_revision"
            out.append(item)
        return out
    finally:
        conn.close()


def get_overseas_daily(
    *,
    category: str | None = None,
    symbol: str | None = None,
    start: str | None = None,
    end: str | None = None,
    store_path: str | Path | None = None,
    publication_id: int | None = None,
) -> list[dict[str, Any]]:
    if start:
        date.fromisoformat(start)
    if end:
        date.fromisoformat(end)
    conn = connect_ro(_resolve_store(store_path))
    try:
        pub_cap = _latest_pub_id(conn, "overseas_macro", publication_id)
        if pub_cap is None:
            return []
        where = ["publication_id<=?"]
        params: list[Any] = [pub_cap]
        if category:
            where.append("category=?")
            params.append(category)
        if symbol:
            where.append("symbol=?")
            params.append(symbol)
        if start:
            where.append("trade_day>=?")
            params.append(start)
        if end:
            where.append("trade_day<=?")
            params.append(end)
        rows = conn.execute(
            f"""
            SELECT category, symbol, trade_day, publication_id, name, close, value, unit
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY category, symbol, trade_day ORDER BY publication_id DESC
                ) AS rn
                FROM overseas_market_daily
                WHERE {' AND '.join(where)}
            ) WHERE rn = 1
            ORDER BY category, symbol, trade_day ASC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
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


def get_board_date_range(
    *,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> tuple[str | None, str | None]:
    conn = connect_ro(_resolve_store(store_path))
    try:
        row = conn.execute(
            "SELECT MIN(trade_day), MAX(trade_day) FROM board_daily WHERE system=?",
            (system,),
        ).fetchone()
        if not row or not row[0]:
            return None, None
        return str(row[0]), str(row[1])
    finally:
        conn.close()


def get_market_breadth_series(
    end_date: str,
    *,
    lookback_days: int = 25,
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Compute real market breadth (up/down, real limit up/down, real broken board, yuan amount)
    directly from qdc_market.sqlite for up to ``lookback_days`` trading days <= ``end_date``.

    Returns rows sorted descending by ``trade_date``.
    """
    date.fromisoformat(end_date)
    limit = max(1, min(int(lookback_days), 500))
    conn = connect_ro(_resolve_store(store_path))
    try:
        day_rows = conn.execute(
            """
            SELECT DISTINCT trade_day
            FROM stock_daily
            WHERE trade_day <= ?
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (end_date, limit),
        ).fetchall()
        days = [str(r[0]) for r in day_rows]
        if not days:
            return []
        min_day = days[-1]
        max_day = days[0]

        pub_row = conn.execute(
            "SELECT id, published_at FROM dataset_publication WHERE domain='stock_daily' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        lim_pub_row = conn.execute(
            "SELECT id, published_at FROM dataset_publication WHERE domain='limit_status' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        daily_pub_id = int(pub_row["id"]) if pub_row else None
        limit_pub_id = int(lim_pub_row["id"]) if lim_pub_row else None
        platform_updated_at = str(pub_row["published_at"]) if pub_row else None

        # Aggregate stock_daily latest revisions per (trade_day, instrument_id)
        daily_agg: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """
            WITH latest AS (
                SELECT trade_day, instrument_id, amount_yuan,
                       ROW_NUMBER() OVER (PARTITION BY trade_day, instrument_id ORDER BY publication_id DESC) AS rn
                FROM stock_daily
                WHERE trade_day BETWEEN ? AND ?
            )
            SELECT trade_day,
                   COUNT(*) AS total_stock_count,
                   SUM(CASE WHEN amount_yuan IS NOT NULL THEN amount_yuan ELSE 0.0 END) AS amount_sum,
                   SUM(CASE WHEN amount_yuan IS NULL THEN 1 ELSE 0 END) AS missing_amount_count
            FROM latest
            WHERE rn = 1
            GROUP BY trade_day
            """,
            (min_day, max_day),
        ).fetchall():
            daily_agg[str(r["trade_day"])] = dict(r)

        # Aggregate stock_limit_status latest revisions per (trade_day, instrument_id)
        limit_agg: dict[str, dict[str, Any]] = {}
        for r in conn.execute(
            """
            WITH latest AS (
                SELECT trade_day, instrument_id, pct_chg, close_limit_up, close_limit_down,
                       touched_up, touched_down,
                       ROW_NUMBER() OVER (PARTITION BY trade_day, instrument_id ORDER BY publication_id DESC) AS rn
                FROM stock_limit_status
                WHERE trade_day BETWEEN ? AND ?
            )
            SELECT trade_day,
                   COUNT(*) AS limit_row_count,
                   SUM(CASE WHEN pct_chg > 0 THEN 1 ELSE 0 END) AS up_count,
                   SUM(CASE WHEN pct_chg < 0 THEN 1 ELSE 0 END) AS down_count,
                   SUM(CASE WHEN pct_chg = 0 THEN 1 ELSE 0 END) AS flat_count,
                   SUM(CASE WHEN pct_chg IS NULL THEN 1 ELSE 0 END) AS missing_pct_count,
                   SUM(CASE WHEN close_limit_up = 1 THEN 1 ELSE 0 END) AS limit_up_count,
                   SUM(CASE WHEN close_limit_down = 1 THEN 1 ELSE 0 END) AS limit_down_count,
                   SUM(CASE WHEN touched_up = 1 AND COALESCE(close_limit_up, 0) = 0 THEN 1 ELSE 0 END) AS broken_board_count
            FROM latest
            WHERE rn = 1
            GROUP BY trade_day
            """,
            (min_day, max_day),
        ).fetchall():
            limit_agg[str(r["trade_day"])] = dict(r)

        result: list[dict[str, Any]] = []
        for day in days:
            d = daily_agg.get(day)
            if not d:
                continue
            lim = limit_agg.get(day)
            total_stocks = int(d["total_stock_count"] or 0)
            missing_amount = int(d["missing_amount_count"] or 0)
            has_amount = total_stocks > 0 and missing_amount < total_stocks
            amount_val = round(float(d["amount_sum"]), 2) if has_amount else None

            if lim is not None:
                up_count = int(lim["up_count"] or 0)
                down_count = int(lim["down_count"] or 0)
                flat_count = int(lim["flat_count"] or 0)
                limit_up = int(lim["limit_up_count"] or 0)
                limit_down = int(lim["limit_down_count"] or 0)
                broken_board = int(lim["broken_board_count"] or 0)
                missing_pct = int(lim["missing_pct_count"] or 0)
            else:
                up_count = down_count = flat_count = limit_up = limit_down = broken_board = None
                missing_pct = total_stocks

            quality_status = (
                "passed"
                if (lim is not None and missing_amount == 0 and missing_pct == 0)
                else "partial"
            )
            result.append(
                {
                    "trade_date": day,
                    "amount": amount_val,
                    "amount_unit": "CNY",
                    "up_count": up_count,
                    "down_count": down_count,
                    "flat_count": flat_count,
                    "limit_up_count": limit_up,
                    "limit_down_count": limit_down,
                    "broken_board_count": broken_board,
                    "total_stock_count": total_stocks,
                    "source_id": "qdc/qdc_market.sqlite",
                    "fetched_at": platform_updated_at,
                    "quality_status": quality_status,
                    "derivation": {
                        "formula_version": "market_breadth_qdc_v1",
                        "source": "qdc_market.sqlite",
                        "daily_publication_id": daily_pub_id,
                        "limit_publication_id": limit_pub_id,
                        "platform_updated_at": platform_updated_at,
                        "up_count": "stock_limit_status.pct_chg > 0",
                        "down_count": "stock_limit_status.pct_chg < 0",
                        "limit_up_count": "stock_limit_status.close_limit_up = 1",
                        "limit_down_count": "stock_limit_status.close_limit_down = 1",
                        "broken_board_count": "stock_limit_status.touched_up = 1 AND close_limit_up = 0",
                        "amount": "sum(stock_daily.amount_yuan) in CNY (verified 15/15 yuan)",
                        "missing_amount_count": missing_amount,
                        "missing_pct_count": missing_pct,
                    },
                }
            )
        return result
    finally:
        conn.close()


def get_board_daily_history(
    board_code: str,
    end_date: str,
    *,
    lookback_days: int = 25,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    date.fromisoformat(end_date)
    limit = max(1, min(int(lookback_days), 500))
    conn = connect_ro(_resolve_store(store_path))
    try:
        rows = conn.execute(
            """
            SELECT system, board_code, trade_day, open, high, low, close, price_pct, volume, amount, publication_id
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY system, board_code, trade_day ORDER BY publication_id DESC) AS rn
                FROM board_daily
                WHERE system=? AND board_code=? AND trade_day<=?
            ) WHERE rn = 1
            ORDER BY trade_day DESC
            LIMIT ?
            """,
            (system, board_code.strip().upper(), end_date, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]
    finally:
        conn.close()


def get_board_member_observations(
    trade_day: str,
    board_code: str,
    *,
    system: str = "eastmoney",
    store_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return one board's day observation joined with its observed members' stock_daily + mainflow."""
    date.fromisoformat(trade_day)
    boards = get_board_observations(
        trade_day,
        system=system,
        board_code=board_code,
        include_members=True,
        store_path=store_path,
    )
    if not boards:
        return None
    board = boards[0]
    members = list(board.get("members") or [])
    conn = connect_ro(_resolve_store(store_path))
    try:
        daily_by_id: dict[str, dict[str, Any]] = {}
        limit_by_id: dict[str, dict[str, Any]] = {}
        mf_by_id: dict[str, dict[str, Any]] = {}
        name_by_id: dict[str, str | None] = {}
        for offset in range(0, len(members), 400):
            batch = members[offset : offset + 400]
            if not batch:
                continue
            placeholders = ",".join("?" for _ in batch)
            for r in conn.execute(
                f"""
                SELECT instrument_id, open, high, low, close, volume_shares, amount_yuan, publication_id
                FROM stock_daily
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in daily_by_id:
                    daily_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, pct_chg, trading_state, close_limit_up, close_limit_down, publication_id
                FROM stock_limit_status
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in limit_by_id:
                    limit_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, main_net_amount, main_net_ratio, mega_net_amount, large_net_amount, publication_id
                FROM stock_mainflow_daily
                WHERE trade_day=? AND instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                [trade_day, *batch],
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in mf_by_id:
                    mf_by_id[iid] = dict(r)
            for r in conn.execute(
                f"""
                SELECT instrument_id, name, publication_id
                FROM instrument_identity
                WHERE instrument_id IN ({placeholders})
                ORDER BY instrument_id ASC, publication_id DESC
                """,
                batch,
            ).fetchall():
                iid = str(r["instrument_id"])
                if iid not in name_by_id:
                    name_by_id[iid] = r["name"]
    finally:
        conn.close()

    member_observations: list[dict[str, Any]] = []
    matched = 0
    mainflow_matched = 0
    mainflow_sum = 0.0
    for symbol in members:
        d = daily_by_id.get(symbol)
        lim = limit_by_id.get(symbol)
        mf = mf_by_id.get(symbol)
        if d is not None:
            matched += 1
        if mf is not None and mf.get("main_net_amount") is not None:
            mainflow_matched += 1
            mainflow_sum += float(mf["main_net_amount"])
        missing_fields = (
            ["daily_record"]
            if d is None
            else [
                field
                for field, col in (
                    ("open", "open"),
                    ("high", "high"),
                    ("low", "low"),
                    ("close", "close"),
                    ("volume", "volume_shares"),
                    ("amount", "amount_yuan"),
                )
                if d.get(col) is None
            ]
        )
        member_observations.append(
            {
                "symbol": symbol,
                "name": name_by_id.get(symbol),
                "trade_date": trade_day,
                "status": "observed" if d is not None else "unmatched",
                "missing_fields": missing_fields,
                "daily": (
                    {
                        "open": d.get("open"),
                        "high": d.get("high"),
                        "low": d.get("low"),
                        "close": d.get("close"),
                        "volume": d.get("volume_shares"),
                        "amount": d.get("amount_yuan"),
                        "pct_chg": lim.get("pct_chg") if lim else None,
                    }
                    if d is not None
                    else None
                ),
                "mainflow": (
                    {
                        "main_net_amount": mf.get("main_net_amount"),
                        "main_net_ratio": mf.get("main_net_ratio"),
                        "mega_net_amount": mf.get("mega_net_amount"),
                        "large_net_amount": mf.get("large_net_amount"),
                    }
                    if mf is not None
                    else None
                ),
            }
        )
    board["matched_member_count"] = matched
    board["unmatched_member_count"] = len(members) - matched
    board["mainflow_observed_count"] = mainflow_matched
    board["mainflow_net_amount_sum"] = round(mainflow_sum, 2) if mainflow_matched > 0 else None
    board["member_observations"] = member_observations
    return board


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


def get_stock_qdc_five_domains(
    symbol: str,
    trade_day: str,
    *,
    lookback_days: int = 180,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read all 5 QDC native domains for one stock on ``trade_day`` strictly read-only.

    Returns identity, 180-day raw+hfq daily bars & coverage, valuation, mainflow
    (latest + 5-day window), current financial indicators, and trading risk
    (ST / suspend / limit status) plus per-domain watermarks.
    """
    from datetime import timedelta

    parsed_day = date.fromisoformat(trade_day)
    win_days = max(30, min(int(lookback_days), 1000))
    start_day = (parsed_day - timedelta(days=win_days)).isoformat()
    resolved_path = _resolve_store(store_path)

    conn = connect_ro(resolved_path)
    try:
        inst = _resolve_instrument_conn(conn, symbol)
        iid = inst["instrument_id"]
        exchange = {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}.get(inst["market"], "SSE")

        # Industry
        ind_row = conn.execute(
            """
            SELECT l1_name, l2_name, l3_name, sw_code, snapshot_date
            FROM stock_industry
            WHERE instrument_id=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid,),
        ).fetchone()
        industry = dict(ind_row) if ind_row else None

        # Raw daily bars in [start_day, trade_day]
        daily_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT instrument_id, trade_day, publication_id, open, high, low, close,
                       volume_shares, amount_yuan
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_daily
                    WHERE instrument_id=? AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (iid, start_day, trade_day),
            ).fetchall()
        ]

        # Adjustment factors up to trade_day
        ref_pub = _latest_pub_id(conn, "reference_events", None)
        factors = _effective_factors_for_instrument(conn, iid, trade_day, ref_pub)
        for bar in daily_rows:
            fac = _lookup_factor(factors, bar["trade_day"])
            bar["hfq_factor"] = fac
            bar["close_hfq"] = (bar["close"] * fac) if (bar["close"] is not None and fac is not None) else None

        # Calendar coverage within [max(start_day, listing_date, stock_daily_min), trade_day]
        daily_min_row = conn.execute("SELECT MIN(trade_day) FROM stock_daily").fetchone()
        global_min_day = str(daily_min_row[0]) if daily_min_row and daily_min_row[0] else start_day
        eff_start = max(start_day, global_min_day)
        if inst.get("listing_date") and str(inst["listing_date"]) > eff_start:
            eff_start = str(inst["listing_date"])

        cal_rows = conn.execute(
            """
            SELECT trade_day, is_open, confirmed
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                FROM trade_calendar
                WHERE exchange=? AND trade_day BETWEEN ? AND ?
            ) WHERE rn = 1
            ORDER BY trade_day ASC
            """,
            (exchange, eff_start, trade_day),
        ).fetchall()
        # Fallback to SSE calendar if BSE calendar absent
        if not cal_rows and exchange != "SSE":
            cal_rows = conn.execute(
                """
                SELECT trade_day, is_open, confirmed
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                    FROM trade_calendar
                    WHERE exchange='SSE' AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (eff_start, trade_day),
            ).fetchall()

        open_days = [str(r["trade_day"]) for r in cal_rows if r["is_open"] == 1]
        unknown_cal_days = [str(r["trade_day"]) for r in cal_rows if r["is_open"] is None or not r["confirmed"]]
        observed_days = {bar["trade_day"] for bar in daily_rows if bar["trade_day"] >= eff_start}
        missing_obs_days = [d for d in open_days if d not in observed_days]
        continuous_through = None
        for d in open_days:
            if d in observed_days:
                continuous_through = d
            else:
                break
        coverage_status = (
            "no_confirmed_open_days"
            if not open_days
            else "calendar_unknown"
            if unknown_cal_days
            else "observed_complete"
            if not missing_obs_days
            else "partial"
        )
        observation_coverage = {
            "status": coverage_status,
            "window_start": eff_start,
            "window_end": trade_day,
            "confirmed_open_day_count": len(open_days),
            "observed_day_count": len(observed_days),
            "continuous_observed_through": continuous_through,
            "missing_observation_days": missing_obs_days[:20],
            "missing_observation_count": len(missing_obs_days),
            "unknown_calendar_days": unknown_cal_days[:20],
        }

        # Domain 2: Valuation on trade_day
        val_row = conn.execute(
            """
            SELECT trade_day, publication_id, close, pe_ttm, pb, ps_ttm,
                   market_cap, circulating_market_cap, total_shares, circulating_shares
            FROM stock_valuation_daily
            WHERE instrument_id=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid, trade_day),
        ).fetchone()
        valuation = dict(val_row) if val_row else None

        # Domain 3: Mainflow (last 5 observed days <= trade_day)
        mf_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT trade_day, publication_id, main_net_amount, main_net_ratio,
                       mega_net_amount, mega_net_ratio, large_net_amount, large_net_ratio
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC) AS rn
                    FROM stock_mainflow_daily
                    WHERE instrument_id=? AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day DESC
                LIMIT 5
                """,
                (iid, (parsed_day - timedelta(days=20)).isoformat(), trade_day),
            ).fetchall()
        ]
        mf_today = next((r for r in mf_rows if r["trade_day"] == trade_day), None)

        # Domain 4: Current financial indicators (latest report_period <= trade_day; prefer notice_date <= trade_day)
        fin_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT report_period, publication_id, report_type, notice_date, update_date,
                       currency, listed_at_report_date, sales_gross_margin_pct,
                       sales_net_margin_pct, debt_to_assets_pct,
                       total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct, weighted_roe_pct
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, report_period ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_financial_current
                    WHERE instrument_id=? AND report_period<=?
                ) WHERE rn = 1
                ORDER BY report_period DESC
                """,
                (iid, trade_day),
            ).fetchall()
        ]
        eligible_fin = [
            r for r in fin_rows if not r.get("notice_date") or str(r["notice_date"]) <= trade_day
        ]
        latest_fin = eligible_fin[0] if eligible_fin else None

        # Domain 5: Trading risk (ST, suspend, limit status on trade_day)
        susp_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT start_day, resume_day, origin
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_suspend
                    WHERE instrument_id=? AND start_day<=?
                ) WHERE rn = 1 AND (resume_day IS NULL OR resume_day>?)
                """,
                (iid, trade_day, trade_day),
            ).fetchall()
        ]
        st_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT start_day, end_day, origin
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_st
                    WHERE instrument_id=? AND start_day<=?
                ) WHERE rn = 1 AND (end_day IS NULL OR end_day>?)
                """,
                (iid, trade_day, trade_day),
            ).fetchall()
        ]
        lim_row = conn.execute(
            """
            SELECT trade_day, publication_id, trading_state, close_limit_up, close_limit_down,
                   touched_up, touched_down, pct_chg, limit_up_time, board_start_time,
                   limit_up_streak, tag, sector
            FROM stock_limit_status
            WHERE instrument_id=? AND trade_day=?
            ORDER BY publication_id DESC LIMIT 1
            """,
            (iid, trade_day),
        ).fetchone()
        limit_status = dict(lim_row) if lim_row else None

        # Domain watermarks
        wm_rows = conn.execute(
            """
            SELECT domain, id, source_min_day, source_max_day, published_at
            FROM (
                SELECT *, ROW_NUMBER() OVER (PARTITION BY domain ORDER BY id DESC) AS rn
                FROM dataset_publication
            ) WHERE rn = 1
            """
        ).fetchall()
        watermarks = {
            str(r["domain"]): {
                "publication_id": int(r["id"]),
                "source_min_day": r["source_min_day"],
                "source_max_day": r["source_max_day"],
                "platform_updated_at": r["published_at"],
            }
            for r in wm_rows
        }

        return {
            "instrument": inst,
            "industry": industry,
            "trade_day": trade_day,
            "daily_bars": daily_rows,
            "observation_coverage": observation_coverage,
            "valuation": valuation,
            "mainflow_today": mf_today,
            "mainflow_recent": mf_rows,
            "financial_latest": latest_fin,
            "financial_history": eligible_fin[:4],
            "suspensions": susp_rows,
            "st_intervals": st_rows,
            "limit_status": limit_status,
            "watermarks": watermarks,
        }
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


def get_backtest_price_grid(
    symbols: list[str] | None,
    start: str,
    end: str,
    *,
    pricing_mode: str = "hfq",
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Load point-in-time QDC price grid, limit status, suspensions, ST flags and industries.

    Strictly uses stock_adj_factor with effective_day <= trade_day (zero future leakage)
    and never forward-fills missing non-suspended bars inside the price grid itself.
    """
    if pricing_mode not in {"hfq", "raw"}:
        raise ValueError(f"Unsupported pricing_mode: {pricing_mode!r}")
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError("start must be <= end")

    conn = connect_ro(_resolve_store(store_path))
    try:
        open_dates = [
            str(r["trade_day"])
            for r in conn.execute(
                """
                SELECT trade_day FROM (
                    SELECT trade_day, is_open,
                           ROW_NUMBER() OVER (PARTITION BY exchange, trade_day ORDER BY publication_id DESC) AS rn
                    FROM trade_calendar
                    WHERE exchange='SSE' AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1 AND is_open = 1
                ORDER BY trade_day ASC
                """,
                (start, end),
            ).fetchall()
        ]

        # Resolve member instruments
        members: list[dict[str, Any]] = []
        id_to_code6: dict[str, str] = {}
        if symbols:
            seen_ids: set[str] = set()
            for sym in symbols:
                try:
                    inst = _resolve_instrument_conn(conn, sym)
                except ValueError:
                    continue
                iid = inst["instrument_id"]
                if iid in seen_ids:
                    continue
                if inst.get("listing_date") and str(inst["listing_date"]) > start:
                    continue
                seen_ids.add(iid)
                id_to_code6[iid] = inst["code6"]
                members.append(
                    {
                        "stock_code": inst["code6"],
                        "instrument_id": iid,
                        "canonical_name": inst.get("name"),
                        "market": inst["market"],
                        "listing_date": inst.get("listing_date"),
                    }
                )
        else:
            pub_cap = _latest_pub_id(conn, "identity_calendar", None)
            if pub_cap is not None:
                rows = conn.execute(
                    """
                    SELECT instrument_id, code6, market, name, listing_date, status, is_a_share
                    FROM (
                        SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                        FROM instrument_identity
                        WHERE publication_id<=?
                    ) WHERE rn = 1 AND is_a_share = 1
                      AND (listing_date IS NULL OR listing_date <= ?)
                    ORDER BY code6 ASC
                    """,
                    (pub_cap, start),
                ).fetchall()
                for r in rows:
                    iid = str(r["instrument_id"])
                    code6 = str(r["code6"])
                    id_to_code6[iid] = code6
                    members.append(
                        {
                            "stock_code": code6,
                            "instrument_id": iid,
                            "canonical_name": r["name"],
                            "market": r["market"],
                            "listing_date": r["listing_date"],
                        }
                    )

        if not members or not open_dates:
            return {
                "open_dates": open_dates,
                "members": members,
                "prices": {},
                "limit_status": {},
                "suspensions": {},
                "st_flags": {},
                "industries": {},
                "pricing_mode": pricing_mode,
                "publication_ids": {},
            }

        iids = list(id_to_code6.keys())
        prices: dict[tuple[str, str], dict[str, Any]] = {}
        limit_status: dict[tuple[str, str], dict[str, Any]] = {}
        suspensions: dict[tuple[str, str], bool] = {}
        st_flags: dict[tuple[str, str], bool] = {}
        industries: dict[str, dict[str, Any]] = {}

        # Load adjustment factors strictly <= end (and match effective_day <= trade_day per bar)
        adj_by_iid: dict[str, list[tuple[str, float]]] = {}
        CHUNK = 400
        for i in range(0, len(iids), CHUNK):
            chunk = iids[i : i + CHUNK]
            ph = ",".join("?" for _ in chunk)

            for r in conn.execute(
                f"""
                SELECT instrument_id, effective_day, hfq_factor FROM (
                    SELECT instrument_id, effective_day, hfq_factor,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, effective_day ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_adj_factor
                    WHERE instrument_id IN ({ph}) AND effective_day <= ?
                ) WHERE rn = 1
                ORDER BY instrument_id, effective_day ASC
                """,
                (*chunk, end),
            ).fetchall():
                adj_by_iid.setdefault(str(r["instrument_id"]), []).append(
                    (str(r["effective_day"]), float(r["hfq_factor"]))
                )

            # Daily bars
            for r in conn.execute(
                f"""
                SELECT instrument_id, trade_day, publication_id, open, high, low, close, volume_shares, amount_yuan
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_daily
                    WHERE instrument_id IN ({ph}) AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                ORDER BY trade_day ASC
                """,
                (*chunk, start, end),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                td = str(r["trade_day"])
                raw_o = float(r["open"]) if r["open"] is not None else None
                raw_h = float(r["high"]) if r["high"] is not None else None
                raw_l = float(r["low"]) if r["low"] is not None else None
                raw_c = float(r["close"]) if r["close"] is not None else None
                fac = _lookup_factor(adj_by_iid.get(iid, []), td) if pricing_mode == "hfq" else 1.0
                if pricing_mode == "hfq" and fac is None:
                    fac = 1.0
                mult = float(fac) if (pricing_mode == "hfq" and fac is not None) else 1.0
                prices[(code6, td)] = {
                    "stock_code": code6,
                    "instrument_id": iid,
                    "trade_date": td,
                    "open": round(raw_o * mult, 6) if raw_o is not None else None,
                    "high": round(raw_h * mult, 6) if raw_h is not None else None,
                    "low": round(raw_l * mult, 6) if raw_l is not None else None,
                    "close": round(raw_c * mult, 6) if raw_c is not None else None,
                    "raw_open": raw_o,
                    "raw_close": raw_c,
                    "hfq_factor": float(fac) if fac is not None else 1.0,
                    "volume_shares": r["volume_shares"],
                    "amount_yuan": r["amount_yuan"],
                    "source_id": "qdc/qdc_market.sqlite",
                    "quality_status": "passed",
                    "publication_id": int(r["publication_id"]),
                }

            # Real limit status
            for r in conn.execute(
                f"""
                SELECT instrument_id, trade_day, trading_state, close_limit_up, close_limit_down,
                       touched_up, touched_down, pct_chg, limit_up_time, limit_up_streak, tag, sector
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC
                    ) AS rn
                    FROM stock_limit_status
                    WHERE instrument_id IN ({ph}) AND trade_day BETWEEN ? AND ?
                ) WHERE rn = 1
                """,
                (*chunk, start, end),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                td = str(r["trade_day"])
                rec = dict(r)
                limit_status[(code6, td)] = rec
                if (code6, td) in prices and rec.get("pct_chg") is not None:
                    prices[(code6, td)]["pct_change"] = float(rec["pct_chg"])

            # Real suspension intervals overlapping [start, end]
            for r in conn.execute(
                f"""
                SELECT instrument_id, start_day, resume_day FROM (
                    SELECT instrument_id, start_day, resume_day,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_suspend
                    WHERE instrument_id IN ({ph}) AND start_day <= ? AND (resume_day IS NULL OR resume_day >= ?)
                ) WHERE rn = 1
                """,
                (*chunk, end, start),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                s0 = str(r["start_day"])
                s1 = str(r["resume_day"]) if r["resume_day"] else "9999-12-31"
                for td in open_dates:
                    if s0 <= td <= s1:
                        suspensions[(code6, td)] = True

            # Real ST intervals overlapping [start, end]
            for r in conn.execute(
                f"""
                SELECT instrument_id, start_day, end_day FROM (
                    SELECT instrument_id, start_day, end_day,
                           ROW_NUMBER() OVER (
                               PARTITION BY instrument_id, start_day, origin ORDER BY publication_id DESC
                           ) AS rn
                    FROM stock_st
                    WHERE instrument_id IN ({ph}) AND start_day <= ? AND (end_day IS NULL OR end_day >= ?)
                ) WHERE rn = 1
                """,
                (*chunk, end, start),
            ).fetchall():
                iid = str(r["instrument_id"])
                code6 = id_to_code6[iid]
                s0 = str(r["start_day"])
                s1 = str(r["end_day"]) if r["end_day"] else "9999-12-31"
                for td in open_dates:
                    if s0 <= td <= s1:
                        st_flags[(code6, td)] = True

            # Shenwan industry (current_revision)
            for r in conn.execute(
                f"""
                SELECT instrument_id, l1_name, l2_name, l3_name, sw_code, snapshot_date
                FROM (
                    SELECT *, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                    FROM stock_industry
                    WHERE instrument_id IN ({ph})
                ) WHERE rn = 1
                """,
                chunk,
            ).fetchall():
                iid = str(r["instrument_id"])
                industries[id_to_code6[iid]] = dict(r)

        wm_rows = conn.execute(
            """
            SELECT domain, MAX(id) AS pub_id FROM dataset_publication GROUP BY domain
            """
        ).fetchall()
        pub_ids = {str(r["domain"]): int(r["pub_id"]) for r in wm_rows}

        return {
            "open_dates": open_dates,
            "members": members,
            "prices": prices,
            "limit_status": limit_status,
            "suspensions": suspensions,
            "st_flags": st_flags,
            "industries": industries,
            "pricing_mode": pricing_mode,
            "publication_ids": pub_ids,
        }
    finally:
        conn.close()



