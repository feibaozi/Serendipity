"""Read-only global entity search & post-market 4-step daily ritual status (SOP 23 Package O0).

Strict invariants:
- 100% read-only (``?mode=ro`` + ``PRAGMA query_only=ON``, ``writes_performed=False``).
- Strictly zero LLM calls (``llm_calls=0``).
- Independent fault isolation across every data source (missing DB/table degrades cleanly).
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
from pathlib import Path
import sqlite3
import time
from typing import Any, Iterator
from urllib.parse import quote
from zoneinfo import ZoneInfo

from app.db import connection as db_connection
from app.domains.catalog import list_domains
from app.platform_data.market_store import connect_ro
from app.workspace.cockpit_service import (
    _load_navigated_news_ids,
    _pulse_qdc_watermark,
    _pulse_quant_paper,
    _pulse_research_settlement,
    _resolve_anchor_trade_date,
    _resolve_market_db_path,
    _resolve_qdc_root,
    _table_exists,
)

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def _open_sqlite_ro(path: Path | None) -> Iterator[sqlite3.Connection | None]:
    if path is None or not path.is_file():
        yield None
        return
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    try:
        yield conn
    finally:
        conn.close()


def _resolve_app_db_path(app_db_path: str | Path | None = None) -> Path:
    if app_db_path is not None:
        return Path(app_db_path).resolve()
    return db_connection.get_v2_db_path().resolve()


def _score_match(query_lower: str, *fields: str | None) -> float:
    """Simple deterministic relevance score for fast fuzzy ranking."""
    best = 0.0
    for idx, raw in enumerate(fields):
        text = str(raw or "").strip().lower()
        if not text:
            continue
        weight = 1.0 if idx == 0 else (0.9 if idx == 1 else 0.75)
        if text == query_lower:
            best = max(best, 100.0 * weight)
        elif text.startswith(query_lower):
            best = max(best, 80.0 * weight)
        elif query_lower in text:
            best = max(best, 60.0 * weight)
    return round(best, 2)


def _search_watchlist(
    conn: sqlite3.Connection | None,
    query: str,
    query_lower: str,
    per_group_limit: int,
) -> list[dict[str, Any]]:
    if conn is None or not _table_exists(conn, "user_watchlist_item_v1"):
        return []
    like_pat = f"%{query}%"
    rows = conn.execute(
        """
        SELECT item_id, group_name, stock_code, stock_name, note, pinned
        FROM user_watchlist_item_v1
        WHERE stock_code LIKE ? COLLATE NOCASE
           OR COALESCE(stock_name, '') LIKE ? COLLATE NOCASE
           OR COALESCE(group_name, '') LIKE ? COLLATE NOCASE
           OR COALESCE(note, '') LIKE ? COLLATE NOCASE
        ORDER BY pinned DESC, sort_order ASC, updated_at DESC
        LIMIT ?
        """,
        (like_pat, like_pat, like_pat, like_pat, per_group_limit * 2),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for r in rows:
        code = str(r["stock_code"] or "").strip()
        name = str(r["stock_name"] or "").strip()
        group_name = str(r["group_name"] or "核心关注")
        score = _score_match(query_lower, code, name, group_name, r["note"]) + (5.0 if r["pinned"] else 0.0)
        items.append(
            {
                "entity_type": "watchlist",
                "id": str(r["item_id"]),
                "title": f"{name} ({code})" if name else code,
                "subtitle": f"自选分组 · {group_name}" + (f" · {r['note']}" if r["note"] else ""),
                "badge": "自选",
                "url": f"/?view=stock&symbol={quote(code)}",
                "target_view": "stock",
                "target_params": {"symbol": code},
                "score": round(score, 2),
            }
        )
    items.sort(key=lambda x: (-float(x["score"]), x["title"]))
    return items[:per_group_limit]


def _search_stocks(
    market_path: Path | None,
    query: str,
    query_lower: str,
    per_group_limit: int,
) -> list[dict[str, Any]]:
    if market_path is None or not market_path.is_file():
        return []
    conn = connect_ro(market_path)
    try:
        if not _table_exists(conn, "instrument_identity"):
            return []
        like_pat = f"%{query}%"
        rows = conn.execute(
            """
            WITH latest_id AS (
                SELECT instrument_id, code6, market, name, status,
                       ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn
                FROM instrument_identity
                WHERE is_a_share = 1
            )
            SELECT instrument_id, code6, market, name, status
            FROM latest_id
            WHERE rn = 1
              AND (
                  code6 LIKE ? COLLATE NOCASE
                  OR instrument_id LIKE ? COLLATE NOCASE
                  OR COALESCE(name, '') LIKE ? COLLATE NOCASE
              )
            LIMIT ?
            """,
            (like_pat, like_pat, like_pat, per_group_limit * 3),
        ).fetchall()
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    for r in rows:
        code6 = str(r["code6"] or "").strip()
        inst_id = str(r["instrument_id"] or "").strip()
        name = str(r["name"] or "").strip()
        market = str(r["market"] or "").strip()
        score = _score_match(query_lower, code6, name, inst_id)
        items.append(
            {
                "entity_type": "stock",
                "id": inst_id or code6,
                "title": f"{name} ({code6})" if name else code6,
                "subtitle": f"A股 · {inst_id or market}",
                "badge": "A股",
                "url": f"/?view=stock&symbol={quote(code6)}",
                "target_view": "stock",
                "target_params": {"symbol": code6},
                "score": score,
            }
        )
    items.sort(key=lambda x: (-float(x["score"]), x["id"]))
    return items[:per_group_limit]


def _search_standard_objects(
    conn: sqlite3.Connection | None,
    query: str,
    query_lower: str,
    per_group_limit: int,
) -> list[dict[str, Any]]:
    if conn is None or not _table_exists(conn, "standard_object_v2"):
        return []
    like_pat = f"%{query}%"
    rows = conn.execute(
        """
        SELECT object_id, kind, name, definition, aliases_json
        FROM standard_object_v2
        WHERE name LIKE ? COLLATE NOCASE
           OR object_id LIKE ? COLLATE NOCASE
           OR aliases_json LIKE ? COLLATE NOCASE
           OR definition LIKE ? COLLATE NOCASE
        LIMIT ?
        """,
        (like_pat, like_pat, like_pat, like_pat, per_group_limit * 3),
    ).fetchall()
    items: list[dict[str, Any]] = []
    for r in rows:
        oid = str(r["object_id"])
        name = str(r["name"] or oid)
        kind = str(r["kind"] or "object")
        try:
            aliases = json.loads(r["aliases_json"] or "[]")
            alias_str = " / ".join(str(a) for a in aliases[:4]) if isinstance(aliases, list) else ""
        except json.JSONDecodeError:
            alias_str = ""
        score = _score_match(query_lower, name, alias_str, oid, r["definition"])
        subtitle = f"{kind}" + (f" · 别名: {alias_str}" if alias_str else "")
        items.append(
            {
                "entity_type": "object",
                "id": oid,
                "title": name,
                "subtitle": subtitle,
                "badge": "对象",
                "url": f"/?view=domain&section=objects&object_id={quote(oid)}",
                "target_view": "domain",
                "target_params": {"section": "objects", "object_id": oid},
                "score": score,
            }
        )
    items.sort(key=lambda x: (-float(x["score"]), x["title"]))
    return items[:per_group_limit]


def _search_domains(query_lower: str, per_group_limit: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        domains = list_domains()
    except Exception:
        return []
    for d in domains:
        did = str(d.get("domain_id") or "").strip()
        name = str(d.get("name") or did).strip()
        desc = str(d.get("description") or "").strip()
        score = _score_match(query_lower, name, did, desc)
        if score <= 0:
            continue
        items.append(
            {
                "entity_type": "domain",
                "id": did,
                "title": name,
                "subtitle": desc[:60] if desc else f"产业链领域 · {did}",
                "badge": "领域",
                "url": f"/?view=domain&domain_id={quote(did)}",
                "target_view": "domain",
                "target_params": {"domain_id": did},
                "score": score,
            }
        )
    items.sort(key=lambda x: (-float(x["score"]), x["title"]))
    return items[:per_group_limit]


def _search_boards(
    market_path: Path | None,
    query: str,
    query_lower: str,
    per_group_limit: int,
) -> list[dict[str, Any]]:
    if market_path is None or not market_path.is_file():
        return []
    conn = connect_ro(market_path)
    try:
        if not _table_exists(conn, "board_directory"):
            return []
        day_row = conn.execute(
            "SELECT MAX(trade_day) FROM board_directory WHERE system = 'eastmoney'"
        ).fetchone()
        latest_day = str(day_row[0]) if day_row and day_row[0] else None
        if not latest_day:
            return []
        like_pat = f"%{query}%"
        rows = conn.execute(
            """
            WITH latest_bd AS (
                SELECT board_code, name, classification,
                       ROW_NUMBER() OVER (PARTITION BY board_code ORDER BY publication_id DESC) AS rn
                FROM board_directory
                WHERE system = 'eastmoney' AND trade_day = ?
            )
            SELECT board_code, name, classification
            FROM latest_bd
            WHERE rn = 1
              AND (
                  board_code LIKE ? COLLATE NOCASE
                  OR COALESCE(name, '') LIKE ? COLLATE NOCASE
              )
            LIMIT ?
            """,
            (latest_day, like_pat, like_pat, per_group_limit * 3),
        ).fetchall()
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    for r in rows:
        bcode = str(r["board_code"] or "").strip()
        bname = str(r["name"] or bcode).strip()
        cls_name = str(r["classification"] or "东财板块").strip()
        score = _score_match(query_lower, bname, bcode)
        items.append(
            {
                "entity_type": "board",
                "id": bcode,
                "title": bname,
                "subtitle": f"东财{cls_name} · {bcode}",
                "badge": "板块",
                "url": f"/?view=discovery&board_code={quote(bcode)}",
                "target_view": "discovery",
                "target_params": {"board_code": bcode},
                "score": score,
            }
        )
    items.sort(key=lambda x: (-float(x["score"]), x["title"]))
    return items[:per_group_limit]


def search_global_entities(
    q: str,
    *,
    limit: int = 20,
    market_db_path: str | Path | None = None,
    app_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Cross-DB read-only fuzzy search across stocks, objects, domains, boards, and watchlist."""
    t0 = time.perf_counter()
    cleaned = str(q or "").strip()
    max_total = max(1, min(int(limit), 100))
    empty_groups: dict[str, list[dict[str, Any]]] = {
        "watchlist": [],
        "stocks": [],
        "objects": [],
        "domains": [],
        "boards": [],
    }
    if not cleaned:
        return {
            "query": "",
            "total": 0,
            "groups": empty_groups,
            "items": [],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "writes_performed": False,
            "llm_calls": 0,
        }

    q_lower = cleaned.lower()
    per_group = max(4, min(max_total, 12))
    m_path = _resolve_market_db_path(market_db_path)
    a_path = _resolve_app_db_path(app_db_path)

    watchlist_items: list[dict[str, Any]] = []
    object_items: list[dict[str, Any]] = []
    with _open_sqlite_ro(a_path) as app_conn:
        try:
            watchlist_items = _search_watchlist(app_conn, cleaned, q_lower, per_group)
        except Exception:
            watchlist_items = []
        try:
            object_items = _search_standard_objects(app_conn, cleaned, q_lower, per_group)
        except Exception:
            object_items = []

    try:
        stock_items = _search_stocks(m_path, cleaned, q_lower, per_group)
    except Exception:
        stock_items = []

    domain_items = _search_domains(q_lower, per_group)

    try:
        board_items = _search_boards(m_path, cleaned, q_lower, per_group)
    except Exception:
        board_items = []

    groups = {
        "watchlist": watchlist_items,
        "stocks": stock_items,
        "objects": object_items,
        "domains": domain_items,
        "boards": board_items,
    }
    merged: list[dict[str, Any]] = []
    for bucket in (watchlist_items, stock_items, object_items, domain_items, board_items):
        merged.extend(bucket)
    merged.sort(key=lambda x: (-float(x["score"]), x["entity_type"], x["title"]))
    merged = merged[:max_total]

    return {
        "query": cleaned,
        "total": len(merged),
        "groups": groups,
        "items": merged,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "writes_performed": False,
        "llm_calls": 0,
    }


def get_daily_ritual_status(
    *,
    trade_date: str | None = None,
    market_db_path: str | Path | None = None,
    app_db_path: str | Path | None = None,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only objective watermark status for the 4-step post-market daily ritual (0 LLM)."""
    m_path = _resolve_market_db_path(market_db_path)
    a_path = _resolve_app_db_path(app_db_path)
    resolved_qdc = _resolve_qdc_root(qdc_root)
    anchor_day = _resolve_anchor_trade_date(trade_date, m_path)

    # Step 1: QDC watermark & latest qdc_eod_update run
    qdc_pulse = _pulse_qdc_watermark(m_path, resolved_qdc)
    qdc_details = qdc_pulse.get("details") or {}
    db_latest_day = qdc_details.get("db_latest_day")
    source_latest_day = qdc_details.get("source_latest_day")
    needs_sync = bool(qdc_details.get("needs_sync"))
    ready_domains = int(qdc_details.get("ready_domains") or 0)
    total_domains = int(qdc_details.get("total_domains") or 9)

    latest_eod_run_date: str | None = None
    latest_eod_status: str | None = None
    watchlist_count = 0
    imported_today_count = 0
    navigated_today_count = 0
    pending_today_count = 0
    latest_domain_snapshot_date: str | None = None
    created_today_events = 0

    with _open_sqlite_ro(a_path) as app_conn:
        if app_conn is not None:
            # Latest qdc_eod_update run
            if _table_exists(app_conn, "pipeline_run_v2"):
                row = app_conn.execute(
                    """
                    SELECT status, COALESCE(finished_at, started_at, requested_at) AS run_ts
                    FROM pipeline_run_v2
                    WHERE run_type = 'qdc_eod_update'
                    ORDER BY requested_at DESC
                    LIMIT 1
                    """
                ).fetchone()
                if row:
                    latest_eod_status = str(row["status"] or "")
                    run_ts = str(row["run_ts"] or "")
                    latest_eod_run_date = run_ts[:10] if len(run_ts) >= 10 else None

            # Watchlist count
            if _table_exists(app_conn, "user_watchlist_item_v1"):
                row = app_conn.execute("SELECT COUNT(*) FROM user_watchlist_item_v1").fetchone()
                watchlist_count = int(row[0] or 0) if row else 0

            # News imported / navigated on anchor_day
            if _table_exists(app_conn, "news_policy_raw_v2"):
                navigated_ids = _load_navigated_news_ids(app_conn)
                news_rows = app_conn.execute(
                    """
                    SELECT news_id
                    FROM news_policy_raw_v2
                    WHERE COALESCE(NULLIF(event_date, ''), substr(COALESCE(published_at, fetched_at), 1, 10)) = ?
                    """,
                    (anchor_day,),
                ).fetchall()
                imported_today_count = len(news_rows)
                navigated_today_count = sum(1 for r in news_rows if str(r["news_id"]) in navigated_ids)
                pending_today_count = max(0, imported_today_count - navigated_today_count)

            # Latest domain snapshot date
            if _table_exists(app_conn, "theme_score_snapshot_v2"):
                row = app_conn.execute("SELECT MAX(snapshot_date) FROM theme_score_snapshot_v2").fetchone()
                if row and row[0]:
                    latest_domain_snapshot_date = str(row[0])[:10]

            # Today's newly created research hypotheses
            if _table_exists(app_conn, "research_event_v2"):
                row = app_conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM research_event_v2
                    WHERE substr(COALESCE(created_at, ''), 1, 10) = ?
                       OR substr(COALESCE(event_time, ''), 1, 10) = ?
                    """,
                    (anchor_day, anchor_day),
                ).fetchone()
                created_today_events = int(row[0] or 0) if row else 0

    # Reuse read-only cockpit pulses for paper portfolio & research settlement
    # Note: temporarily align env only if custom app_db_path is passed? Better: query directly if custom path.
    if app_db_path is None:
        paper_pulse = _pulse_quant_paper(anchor_day)
        paper_details = paper_pulse.get("details") or {}
        active_paper_count = int(paper_details.get("active_count") or 0)
        pending_eod_paper_count = int(paper_details.get("pending_eod_count") or 0)

        research_pulse = _pulse_research_settlement(anchor_day, m_path)
        research_details = research_pulse.get("details") or {}
        due_unsettled_count = int(research_details.get("due_unsettled_count") or 0)
        active_event_count = int(research_details.get("active_event_count") or 0)
    else:
        active_paper_count = 0
        pending_eod_paper_count = 0
        due_unsettled_count = 0
        active_event_count = 0
        with _open_sqlite_ro(a_path) as app_conn:
            if app_conn is not None:
                if _table_exists(app_conn, "quant_paper_portfolio_v1"):
                    rows = app_conn.execute(
                        "SELECT latest_trade_day FROM quant_paper_portfolio_v1 WHERE status = 'active'"
                    ).fetchall()
                    active_paper_count = len(rows)
                    pending_eod_paper_count = sum(
                        1 for r in rows if not r["latest_trade_day"] or str(r["latest_trade_day"])[:10] < anchor_day
                    )
                if _table_exists(app_conn, "research_event_v2"):
                    row = app_conn.execute(
                        "SELECT COUNT(*) FROM research_event_v2 WHERE COALESCE(status, 'active') NOT IN ('archived', 'closed', 'cancelled')"
                    ).fetchone()
                    active_event_count = int(row[0] or 0) if row else 0

    step1_done = (ready_domains > 0 and not needs_sync) or (
        latest_eod_run_date == anchor_day and latest_eod_status in ("completed", "succeeded", "ok")
    )
    step2_done = (watchlist_count > 0 or active_paper_count > 0) and pending_eod_paper_count == 0
    step3_done = (imported_today_count > 0 and pending_today_count == 0) or (
        latest_domain_snapshot_date == anchor_day
    )
    step4_done = due_unsettled_count == 0 and (created_today_events > 0 or active_event_count > 0)

    steps = [
        {
            "step": 1,
            "id": "eod_sync",
            "title": "盘后一键更新",
            "completed": step1_done,
            "status": "done" if step1_done else "pending",
            "summary": f"QDC {ready_domains}/{total_domains} 域 · 水位 {db_latest_day or '未就绪'}"
            + (f"（源 {source_latest_day} 待同步）" if needs_sync else ""),
            "target_view": "admin",
            "url": "/?view=admin",
            "metrics": {
                "ready_domains": ready_domains,
                "total_domains": total_domains,
                "db_latest_day": db_latest_day,
                "source_latest_day": source_latest_day,
                "needs_sync": needs_sync,
                "latest_eod_run_date": latest_eod_run_date,
                "latest_eod_status": latest_eod_status,
            },
        },
        {
            "step": 2,
            "id": "market_and_watchlist",
            "title": "盘面总控与自选",
            "completed": step2_done,
            "status": "done" if step2_done else "pending",
            "summary": f"自选池 {watchlist_count} 只 · 活跃模拟盘 {active_paper_count} 个（待记账 {pending_eod_paper_count}）",
            "target_view": "workspace",
            "url": "/?view=workspace",
            "metrics": {
                "watchlist_count": watchlist_count,
                "active_paper_count": active_paper_count,
                "pending_eod_paper_count": pending_eod_paper_count,
            },
        },
        {
            "step": 3,
            "id": "news_and_domain",
            "title": "新闻四桶与领域热力",
            "completed": step3_done,
            "status": "done" if step3_done else "pending",
            "summary": f"当日新闻 {imported_today_count} 篇（待导航 {pending_today_count}）· 领域快照 {latest_domain_snapshot_date or '无'}",
            "target_view": "news",
            "url": "/?view=news",
            "metrics": {
                "imported_today_count": imported_today_count,
                "navigated_today_count": navigated_today_count,
                "pending_today_count": pending_today_count,
                "latest_domain_snapshot_date": latest_domain_snapshot_date,
            },
        },
        {
            "step": 4,
            "id": "stock_and_hypothesis",
            "title": "个股验证与假设账本",
            "completed": step4_done,
            "status": "done" if step4_done else "pending",
            "summary": f"待结算假设 {due_unsettled_count} 个 · 今日新建 {created_today_events} 个（活跃 {active_event_count}）",
            "target_view": "stock",
            "url": "/?view=stock",
            "metrics": {
                "due_unsettled_count": due_unsettled_count,
                "active_event_count": active_event_count,
                "created_today_count": created_today_events,
            },
        },
    ]

    completed_steps = sum(1 for s in steps if s["completed"])
    return {
        "trade_date": anchor_day,
        "completed_steps": completed_steps,
        "total_steps": len(steps),
        "steps": steps,
        "writes_performed": False,
        "llm_calls": 0,
        "as_of": _utc_now_iso(),
    }


__all__ = [
    "get_daily_ritual_status",
    "search_global_entities",
]
