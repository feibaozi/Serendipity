"""Read-only Workbench Command Center aggregation services (SOP 17 Package W0).

Strict invariants:
- 100% read-only (`writes_performed=False`), zero paid LLM calls (`llm_calls=0`).
- Independent fault isolation across every sub-block (one missing DB/lake never breaks peers).
- Strict compliance with ADR-01 (three-time separation), ADR-02 (null on missing, never 0-fill),
  ADR-05 (frozen text never alters numeric scores), ADR-16 (unidirectional read-only quant bridge),
  ADR-19 (sample adequacy badge), and ADR-20 (strictly causal forward-filtered HMM, never Viterbi/Smoother).
- Never spawns `.venv` subprocesses or Docker containers.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import sqlite3
from threading import Lock
import time
from typing import Any, Iterator
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pyarrow.parquet as pq

from app.db import connection as db_connection
from app.domains.catalog import list_domains
from app.object_graph.service import domain_context
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.watermarks import get_qdc_watermarks_overview
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.factor_catalog_qdc import LITE_BARRA_STYLE_SPECS
from app.quant_studio.regime_hmm import HmmFitRequest, fit_causal_regime_hmm

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
STANDARD_SETTLEMENT_HORIZONS: tuple[int, ...] = (5, 10, 20)

STYLE_SHORT_LABELS: dict[str, str] = {
    "style_size": "市值",
    "style_beta": "贝塔",
    "style_momentum": "动量",
    "style_resvol": "残差波动",
    "style_value_bp": "估值BP",
    "style_liquidity": "流动性",
    "style_growth": "成长",
    "style_earnings_yield": "盈利收益",
}

HEATING_STAGE_LABELS: frozenset[str] = frozenset(
    {"启动", "主升", "加速", "发酵", "强势", "heating", "rising", "accelerating", "breakout"}
)
COOLING_STAGE_LABELS: frozenset[str] = frozenset(
    {"退潮", "分歧", "衰退", "降温", "弱势", "cooling", "fading", "declining", "weakening"}
)

_cache_lock = Lock()
_qdc_source_day_cache: dict[tuple[str, int, int], str | None] = {}
_style_pulse_cache: dict[tuple[Any, ...], dict[str, Any]] = {}
_hmm_pulse_cache: dict[tuple[Any, ...], dict[str, Any]] = {}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(str(raw))
    except (TypeError, json.JSONDecodeError):
        return default


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


@contextmanager
def _open_app_db_ro() -> Iterator[sqlite3.Connection | None]:
    db_path = db_connection.get_v2_db_path()
    if not db_path.is_file():
        yield None
        return
    conn = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    try:
        yield conn
    finally:
        conn.close()


def _resolve_market_db_path(market_db_path: str | Path | None = None) -> Path | None:
    if market_db_path is not None:
        return Path(market_db_path).resolve()
    return db_connection.get_market_db_path(configured_only=False)


def _resolve_qdc_root(qdc_root: str | Path | None = None) -> Path:
    if qdc_root is not None:
        return Path(qdc_root).resolve()
    configured = (os.environ.get("SERENDIPITY_QDC_ROOT") or "").strip()
    return Path(configured or "D:/数据/QDCData").resolve()


def _probe_qdc_source_latest_day(qdc_root: Path) -> tuple[str | None, str | None, bool, float]:
    """Read-only lightweight Parquet footer probe for latest cn_daily_full trade_day (<50ms cached)."""
    t0 = time.perf_counter()
    daily_dir = qdc_root / "cn_daily_full" / "full"
    if not daily_dir.is_dir():
        return None, None, False, round((time.perf_counter() - t0) * 1000.0, 2)

    parquets = sorted(daily_dir.glob("*.parquet"))
    if not parquets:
        return None, None, False, round((time.perf_counter() - t0) * 1000.0, 2)

    latest_file = parquets[-1]
    try:
        st = latest_file.stat()
    except OSError:
        return None, latest_file.name, False, round((time.perf_counter() - t0) * 1000.0, 2)

    cache_key = (str(latest_file), st.st_mtime_ns, st.st_size)
    with _cache_lock:
        if cache_key in _qdc_source_day_cache:
            return (
                _qdc_source_day_cache[cache_key],
                latest_file.name,
                True,
                round((time.perf_counter() - t0) * 1000.0, 2),
            )

    latest_day: str | None = None
    try:
        pf = pq.ParquetFile(latest_file)
        md = pf.metadata
        ts_idx = pf.schema_arrow.get_field_index("ts")
        max_ts: int | None = None
        if ts_idx >= 0 and md is not None:
            for rg in range(md.num_row_groups):
                col_stat = md.row_group(rg).column(ts_idx).statistics
                if col_stat is not None and col_stat.has_min_max and col_stat.max is not None:
                    val = int(col_stat.max)
                    if max_ts is None or val > max_ts:
                        max_ts = val
        if max_ts is not None:
            latest_day = (
                datetime.fromtimestamp(max_ts / 1000.0, tz=timezone.utc)
                .astimezone(SHANGHAI_TZ)
                .date()
                .isoformat()
            )
    except Exception:
        latest_day = None

    with _cache_lock:
        if len(_qdc_source_day_cache) > 32:
            _qdc_source_day_cache.clear()
        _qdc_source_day_cache[cache_key] = latest_day

    return latest_day, latest_file.name, True, round((time.perf_counter() - t0) * 1000.0, 2)


def _resolve_anchor_trade_date(
    trade_date: str | None,
    market_path: Path | None,
) -> str:
    if trade_date is not None and str(trade_date).strip():
        cleaned = str(trade_date).strip()[:10]
        date.fromisoformat(cleaned)
        return cleaned
    if market_path is not None and market_path.is_file():
        try:
            conn = connect_ro(market_path)
            try:
                row = conn.execute("SELECT MAX(trade_day) FROM stock_daily").fetchone()
                if row and row[0]:
                    return str(row[0])[:10]
            finally:
                conn.close()
        except Exception:
            pass
    return datetime.now(timezone.utc).astimezone(SHANGHAI_TZ).date().isoformat()


def _pulse_qdc_watermark(market_path: Path | None, qdc_root: Path) -> dict[str, Any]:
    try:
        wm = get_qdc_watermarks_overview(market_path) if (market_path and market_path.is_file()) else None
        db_latest_day = (wm or {}).get("latest_trade_day")
        ready_count = int((wm or {}).get("ready_count") or 0)
        domain_count = int((wm or {}).get("domain_count") or 9)
        stock_dom = ((wm or {}).get("domains") or {}).get("stock_daily") or {}
        platform_updated_at = stock_dom.get("platform_updated_at")

        source_latest_day, latest_partition, source_available, probe_ms = _probe_qdc_source_latest_day(qdc_root)

        behind = bool(source_latest_day and db_latest_day and source_latest_day > db_latest_day)
        needs_sync = behind or (source_latest_day is not None and db_latest_day is None)

        if wm is None:
            status = "unavailable"
            level = "warn"
            summary_text = "市场库未就绪"
        elif needs_sync:
            status = "behind"
            level = "warn"
            summary_text = f"待同步（库 {db_latest_day or '空'} → 源 {source_latest_day}）"
        elif not source_available:
            status = "synced_source_offline"
            level = "ok"
            summary_text = f"库水位 {db_latest_day or '空'}（源盘未挂载）"
        else:
            status = "synced"
            level = "ok"
            summary_text = f"已同步至 {db_latest_day}"

        return {
            "id": "qdc_watermark",
            "label": "QDC 水位",
            "status": status,
            "level": level,
            "count": 1 if needs_sync else 0,
            "badge_text": "有新日线" if needs_sync else (db_latest_day or "未就绪"),
            "summary": summary_text,
            "target_view": "admin",
            "target_tool": None,
            "details": {
                "db_latest_day": db_latest_day,
                "source_latest_day": source_latest_day,
                "latest_partition": latest_partition,
                "source_available": source_available,
                "needs_sync": needs_sync,
                "ready_domains": ready_count,
                "total_domains": domain_count,
                "platform_updated_at": platform_updated_at,
                "probe_ms": probe_ms,
            },
        }
    except Exception as exc:
        return {
            "id": "qdc_watermark",
            "label": "QDC 水位",
            "status": "degraded",
            "level": "muted",
            "count": 0,
            "badge_text": "探测降级",
            "summary": "水位探测异常",
            "target_view": "admin",
            "target_tool": None,
            "error": str(exc),
            "details": {},
        }


def _load_navigated_news_ids(conn: sqlite3.Connection) -> set[str]:
    navigated: set[str] = set()
    if _table_exists(conn, "news_screening_run_v2"):
        for r in conn.execute(
            "SELECT news_id FROM news_screening_run_v2 WHERE status IN ('complete', 'no_entry')"
        ).fetchall():
            navigated.add(str(r[0]))
    if _table_exists(conn, "news_navigation_job_v2"):
        for r in conn.execute(
            "SELECT DISTINCT news_id FROM news_navigation_job_v2 WHERE status IN ('succeeded', 'complete')"
        ).fetchall():
            navigated.add(str(r[0]))
    if _table_exists(conn, "news_navigation_pair_v2"):
        for r in conn.execute("SELECT DISTINCT news_id FROM news_navigation_pair_v2").fetchall():
            navigated.add(str(r[0]))
    return navigated


def _pulse_news_inbox(anchor_day: str) -> dict[str, Any]:
    try:
        window_start = (date.fromisoformat(anchor_day) - timedelta(days=6)).isoformat()
        with _open_app_db_ro() as conn:
            if conn is None or not _table_exists(conn, "news_policy_raw_v2"):
                return {
                    "id": "news_inbox",
                    "label": "新闻待导航",
                    "status": "unavailable",
                    "level": "muted",
                    "count": 0,
                    "badge_text": "0 篇",
                    "summary": "暂无新闻收件箱记录",
                    "target_view": "news",
                    "target_tool": None,
                    "details": {
                        "window_start": window_start,
                        "window_end": anchor_day,
                        "total_7d": 0,
                        "navigated_7d": 0,
                        "pending_7d": 0,
                    },
                }

            navigated_ids = _load_navigated_news_ids(conn)
            rows = conn.execute(
                """
                SELECT news_id, event_date, published_at, fetched_at
                FROM news_policy_raw_v2
                WHERE COALESCE(NULLIF(event_date, ''), substr(COALESCE(published_at, fetched_at), 1, 10))
                      BETWEEN ? AND ?
                """,
                (window_start, anchor_day),
            ).fetchall()

            total_7d = len(rows)
            navigated_7d = sum(1 for r in rows if str(r["news_id"]) in navigated_ids)
            pending_7d = max(0, total_7d - navigated_7d)
            level = "warn" if pending_7d > 0 else "ok"
            return {
                "id": "news_inbox",
                "label": "新闻待导航",
                "status": "ready",
                "level": level,
                "count": pending_7d,
                "badge_text": f"{pending_7d} 篇待审",
                "summary": f"近 7 日共 {total_7d} 篇（已冻结 {navigated_7d} / 待轻导航 {pending_7d}）",
                "target_view": "news",
                "target_tool": None,
                "details": {
                    "window_start": window_start,
                    "window_end": anchor_day,
                    "total_7d": total_7d,
                    "navigated_7d": navigated_7d,
                    "pending_7d": pending_7d,
                },
            }
    except Exception as exc:
        return {
            "id": "news_inbox",
            "label": "新闻待导航",
            "status": "degraded",
            "level": "muted",
            "count": 0,
            "badge_text": "不可用",
            "summary": "新闻收件箱读取异常",
            "target_view": "news",
            "target_tool": None,
            "error": str(exc),
            "details": {},
        }


def _load_observed_market_days(market_path: Path | None, up_to_day: str) -> list[str]:
    if market_path is None or not market_path.is_file():
        return []
    try:
        conn = connect_ro(market_path)
        try:
            rows = conn.execute(
                "SELECT DISTINCT trade_day FROM stock_daily WHERE trade_day <= ? ORDER BY trade_day ASC",
                (up_to_day,),
            ).fetchall()
            return [str(r[0]) for r in rows]
        finally:
            conn.close()
    except Exception:
        return []


def _pulse_research_settlement(anchor_day: str, market_path: Path | None) -> dict[str, Any]:
    try:
        with _open_app_db_ro() as conn:
            if conn is None or not _table_exists(conn, "research_event_v2"):
                return {
                    "id": "research_settlement",
                    "label": "研究待结算",
                    "status": "unavailable",
                    "level": "muted",
                    "count": 0,
                    "badge_text": "0 篮子",
                    "summary": "暂无研究跟踪篮子",
                    "target_view": "research",
                    "target_tool": None,
                    "details": {
                        "active_event_count": 0,
                        "due_unsettled_count": 0,
                        "due_horizon_slots": 0,
                    },
                }

            events = conn.execute(
                """
                SELECT e.research_event_id,
                       e.event_time,
                       e.status,
                       MIN(b.entry_trade_date) AS entry_trade_date,
                       COUNT(b.stock_code) AS basket_size
                FROM research_event_v2 e
                LEFT JOIN research_basket_v2 b ON b.research_event_id = e.research_event_id
                WHERE COALESCE(e.status, 'active') NOT IN ('archived', 'closed', 'cancelled')
                GROUP BY e.research_event_id
                """
            ).fetchall()

            settled_map: dict[str, set[int]] = {}
            if _table_exists(conn, "research_basket_return_v2"):
                for r in conn.execute(
                    """
                    SELECT research_event_id, horizon_days
                    FROM research_basket_return_v2
                    WHERE status = 'settled'
                    """
                ).fetchall():
                    settled_map.setdefault(str(r["research_event_id"]), set()).add(int(r["horizon_days"]))

            observed_days = _load_observed_market_days(market_path, anchor_day)
            anchor_dt = date.fromisoformat(anchor_day)
            due_unsettled_events = 0
            due_horizon_slots = 0

            for ev in events:
                eid = str(ev["research_event_id"])
                entry_day = str(ev["entry_trade_date"] or ev["event_time"] or "").strip()[:10]
                if len(entry_day) != 10:
                    continue
                if entry_day > anchor_day:
                    continue
                if observed_days:
                    sessions_after = sum(1 for d in observed_days if d > entry_day)
                else:
                    try:
                        cal_days = max(0, (anchor_dt - date.fromisoformat(entry_day)).days)
                        sessions_after = int(cal_days * 5 // 7)
                    except ValueError:
                        sessions_after = 0

                settled_horizons = settled_map.get(eid, set())
                missing_due = [
                    h
                    for h in STANDARD_SETTLEMENT_HORIZONS
                    if sessions_after >= h and h not in settled_horizons
                ]
                if missing_due:
                    due_unsettled_events += 1
                    due_horizon_slots += len(missing_due)

            level = "warn" if due_unsettled_events > 0 else "ok"
            return {
                "id": "research_settlement",
                "label": "研究待结算",
                "status": "ready",
                "level": level,
                "count": due_unsettled_events,
                "badge_text": f"{due_unsettled_events} 篮子到期",
                "summary": f"活跃事件 {len(events)} 个，到期未结算 {due_unsettled_events} 个（{due_horizon_slots} 窗口）",
                "target_view": "research",
                "target_tool": None,
                "details": {
                    "active_event_count": len(events),
                    "due_unsettled_count": due_unsettled_events,
                    "due_horizon_slots": due_horizon_slots,
                    "horizons": list(STANDARD_SETTLEMENT_HORIZONS),
                },
            }
    except Exception as exc:
        return {
            "id": "research_settlement",
            "label": "研究待结算",
            "status": "degraded",
            "level": "muted",
            "count": 0,
            "badge_text": "不可用",
            "summary": "研究篮子状态读取异常",
            "target_view": "research",
            "target_tool": None,
            "error": str(exc),
            "details": {},
        }


def _pulse_quant_paper(anchor_day: str) -> dict[str, Any]:
    try:
        with _open_app_db_ro() as conn:
            if conn is None or not _table_exists(conn, "quant_paper_portfolio_v1"):
                return {
                    "id": "quant_paper",
                    "label": "模拟盘待记账",
                    "status": "unavailable",
                    "level": "muted",
                    "count": 0,
                    "badge_text": "0 活跃",
                    "summary": "尚未部署盘后模拟盘",
                    "target_view": "quant",
                    "target_tool": None,
                    "details": {
                        "active_count": 0,
                        "pending_eod_count": 0,
                        "pending_orders_count": 0,
                    },
                }

            active_rows = conn.execute(
                """
                SELECT portfolio_id, name, latest_trade_day
                FROM quant_paper_portfolio_v1
                WHERE status = 'active'
                """
            ).fetchall()
            active_count = len(active_rows)
            pending_eod_count = sum(
                1
                for r in active_rows
                if not r["latest_trade_day"] or str(r["latest_trade_day"])[:10] < anchor_day
            )

            pending_orders_count = 0
            if active_rows and _table_exists(conn, "quant_paper_order_v1"):
                pids = [str(r["portfolio_id"]) for r in active_rows]
                ph = ",".join("?" for _ in pids)
                row = conn.execute(
                    f"""
                    SELECT COUNT(*) FROM quant_paper_order_v1
                    WHERE portfolio_id IN ({ph}) AND status = 'pending_next_day'
                    """,
                    pids,
                ).fetchone()
                pending_orders_count = int(row[0] or 0) if row else 0

            level = "warn" if pending_eod_count > 0 else ("ok" if active_count > 0 else "muted")
            badge = f"{pending_eod_count} 盘待记账" if pending_eod_count > 0 else f"{active_count} 盘已对齐"
            return {
                "id": "quant_paper",
                "label": "模拟盘待记账",
                "status": "ready",
                "level": level,
                "count": pending_eod_count,
                "badge_text": badge,
                "summary": f"活跃 {active_count} 个，待推进 EOD {pending_eod_count} 个，次日建议单 {pending_orders_count} 笔",
                "target_view": "quant",
                "target_tool": None,
                "details": {
                    "active_count": active_count,
                    "pending_eod_count": pending_eod_count,
                    "pending_orders_count": pending_orders_count,
                    "anchor_trade_day": anchor_day,
                },
            }
    except Exception as exc:
        return {
            "id": "quant_paper",
            "label": "模拟盘待记账",
            "status": "degraded",
            "level": "muted",
            "count": 0,
            "badge_text": "不可用",
            "summary": "模拟盘状态读取异常",
            "target_view": "quant",
            "target_tool": None,
            "error": str(exc),
            "details": {},
        }


def _pulse_single_agent_lab(single_agent_root: str | Path | None = None) -> dict[str, Any]:
    """Pure read-only metadata scan of single-agent sessions (NEVER spawns .venv subprocess)."""
    try:
        from app.api.single_agent import _SESSION_RE, _read_session_state, get_single_agent_root

        root = Path(single_agent_root).resolve() if single_agent_root is not None else get_single_agent_root()
        if not root.is_dir():
            return {
                "id": "single_agent_lab",
                "label": "实验室待审批",
                "status": "ready",
                "level": "ok",
                "count": 0,
                "badge_text": "0 待审",
                "summary": "暂无活跃单 Agent 研究会话",
                "target_view": None,
                "target_tool": "research-lab",
                "details": {
                    "total_sessions": 0,
                    "open_count": 0,
                    "awaiting_approval_count": 0,
                    "awaiting_review_count": 0,
                    "awaiting_delivery_count": 0,
                },
            }

        total_sessions = 0
        open_count = 0
        awaiting_approval = 0
        awaiting_review = 0
        awaiting_delivery = 0

        for entry in sorted(root.iterdir()):
            if not entry.is_dir() or entry.name == "shared" or not _SESSION_RE.fullmatch(entry.name):
                continue
            total_sessions += 1
            state = _read_session_state(entry)
            if not bool(state.get("closed")):
                open_count += 1
                phase = str(state.get("phase") or "research")
                if phase == "awaiting_approval":
                    awaiting_approval += 1
                elif phase == "awaiting_review":
                    awaiting_review += 1
                elif phase == "awaiting_delivery":
                    awaiting_delivery += 1

        level = "warn" if awaiting_approval > 0 else ("info" if open_count > 0 else "ok")
        badge = f"{awaiting_approval} 待批 · {open_count} 未结" if awaiting_approval > 0 else f"{open_count} 未结项"
        return {
            "id": "single_agent_lab",
            "label": "实验室待审批",
            "status": "ready",
            "level": level,
            "count": awaiting_approval,
            "badge_text": badge,
            "summary": f"待审批 {awaiting_approval} 个，未结项 {open_count} 个（共 {total_sessions} 会话）",
            "target_view": None,
            "target_tool": "research-lab",
            "details": {
                "total_sessions": total_sessions,
                "open_count": open_count,
                "awaiting_approval_count": awaiting_approval,
                "awaiting_review_count": awaiting_review,
                "awaiting_delivery_count": awaiting_delivery,
            },
        }
    except Exception as exc:
        return {
            "id": "single_agent_lab",
            "label": "实验室待审批",
            "status": "degraded",
            "level": "muted",
            "count": 0,
            "badge_text": "不可用",
            "summary": "研究实验室目录读取异常",
            "target_view": None,
            "target_tool": "research-lab",
            "error": str(exc),
            "details": {},
        }


def get_command_strip(
    *,
    trade_date: str | None = None,
    market_db_path: str | Path | None = None,
    qdc_root: str | Path | None = None,
    single_agent_root: str | Path | None = None,
) -> dict[str, Any]:
    """Return 5 read-only daily command-strip pulse capsules (0 writes, 0 LLM calls)."""
    market_path = _resolve_market_db_path(market_db_path)
    resolved_qdc = _resolve_qdc_root(qdc_root)
    anchor_day = _resolve_anchor_trade_date(trade_date, market_path)

    items = [
        _pulse_qdc_watermark(market_path, resolved_qdc),
        _pulse_news_inbox(anchor_day),
        _pulse_research_settlement(anchor_day, market_path),
        _pulse_quant_paper(anchor_day),
        _pulse_single_agent_lab(single_agent_root),
    ]
    attention_count = sum(1 for item in items if item.get("level") == "warn")
    return {
        "status": "ready",
        "as_of": _utc_now_iso(),
        "trade_date": anchor_day,
        "attention_count": attention_count,
        "items": items,
        "writes_performed": False,
        "llm_calls": 0,
    }


def _row_config_hash(row: sqlite3.Row) -> str | None:
    cols = row.keys()
    if "chain_node_id" in cols:
        score = _safe_json_loads(row["score_json"], {})
        if isinstance(score, dict):
            ctx = score.get("evaluation_context") or {}
            if isinstance(ctx, dict) and ctx.get("config_hash"):
                return str(ctx["config_hash"])
    quality = _safe_json_loads(row["source_quality_json"], {}) if "source_quality_json" in cols else {}
    if isinstance(quality, dict) and quality.get("config_hash"):
        return str(quality["config_hash"])
    return None


def get_cross_domain_pulse(
    *,
    trade_date: str | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Aggregate read-only cross-domain pulse under each domain's current active config_hash."""
    market_path = _resolve_market_db_path(market_db_path)
    anchor_day = _resolve_anchor_trade_date(trade_date, market_path)
    window_start = (date.fromisoformat(anchor_day) - timedelta(days=6)).isoformat()

    configured_domains = list_domains()
    domain_entries: list[dict[str, Any]] = []

    with _open_app_db_ro() as conn:
        has_theme_score = bool(conn is not None and _table_exists(conn, "theme_score_snapshot_v2"))
        has_theme_stage = bool(conn is not None and _table_exists(conn, "theme_stage_snapshot_v2"))
        has_trade_signal = bool(conn is not None and _table_exists(conn, "trade_signal_snapshot_v2"))
        has_bindings = bool(conn is not None and _table_exists(conn, "domain_node_binding_v2"))
        has_nav_pairs = bool(
            conn is not None
            and _table_exists(conn, "news_navigation_pair_v2")
            and _table_exists(conn, "news_policy_raw_v2")
        )

        for dom in configured_domains:
            domain_id = str(dom.get("domain_id") or "").strip()
            if not domain_id:
                continue
            domain_name = str(dom.get("name") or domain_id)

            active_config_hash: str | None = None
            node_count = 0
            try:
                nodes, fingerprint = domain_context(domain_id)
                active_config_hash = fingerprint
                node_count = len(nodes)
            except Exception:
                active_config_hash = None

            top_theme: dict[str, Any] | None = None
            theme_count = 0
            heating_count = 0
            cooling_count = 0
            priority_action_count = 0
            candidate_count = 0
            research_count = 0
            frozen_citations_7d = 0
            latest_snapshot_date: str | None = None

            if conn is not None and active_config_hash:
                # 1. Theme score snapshots under active config_hash
                latest_scores_by_theme: dict[str, dict[str, Any]] = {}
                prev_scores_by_theme: dict[str, float] = {}
                if has_theme_score:
                    score_rows = conn.execute(
                        """
                        SELECT theme_id, theme_name, snapshot_date, total_score, rating,
                               source_quality_json, updated_at
                        FROM theme_score_snapshot_v2
                        WHERE domain_id = ? AND snapshot_date <= ?
                        ORDER BY snapshot_date DESC, updated_at DESC
                        """,
                        (domain_id, anchor_day),
                    ).fetchall()
                    filtered_scores = [
                        r for r in score_rows if _row_config_hash(r) == active_config_hash
                    ]
                    if filtered_scores:
                        latest_snapshot_date = str(filtered_scores[0]["snapshot_date"])
                        for r in filtered_scores:
                            tid = str(r["theme_id"])
                            sdate = str(r["snapshot_date"])
                            if sdate == latest_snapshot_date and tid not in latest_scores_by_theme:
                                latest_scores_by_theme[tid] = {
                                    "theme_id": tid,
                                    "theme_name": str(r["theme_name"] or tid),
                                    "total_score": round(float(r["total_score"]), 2)
                                    if r["total_score"] is not None
                                    else None,
                                    "rating": r["rating"],
                                    "snapshot_date": sdate,
                                }
                            elif sdate < latest_snapshot_date and tid not in prev_scores_by_theme:
                                if r["total_score"] is not None:
                                    prev_scores_by_theme[tid] = float(r["total_score"])

                theme_items = list(latest_scores_by_theme.values())
                theme_items.sort(
                    key=lambda item: float(item["total_score"]) if item["total_score"] is not None else -1.0,
                    reverse=True,
                )
                theme_count = len(theme_items)
                if theme_items:
                    top_theme = theme_items[0]

                # 2. Heating / cooling counts via stage labels or score delta
                stage_by_theme: dict[str, str] = {}
                if has_theme_stage and latest_snapshot_date:
                    stage_rows = conn.execute(
                        """
                        SELECT theme_id, snapshot_date, stage_label, source_quality_json, updated_at
                        FROM theme_stage_snapshot_v2
                        WHERE domain_id = ? AND snapshot_date = ?
                        ORDER BY updated_at DESC
                        """,
                        (domain_id, latest_snapshot_date),
                    ).fetchall()
                    for r in stage_rows:
                        if _row_config_hash(r) != active_config_hash:
                            continue
                        tid = str(r["theme_id"])
                        if tid not in stage_by_theme:
                            stage_by_theme[tid] = str(r["stage_label"] or "").strip()

                for item in theme_items:
                    tid = item["theme_id"]
                    st_label = stage_by_theme.get(tid, "")
                    st_lower = st_label.lower()
                    cur_sc = item.get("total_score")
                    prev_sc = prev_scores_by_theme.get(tid)
                    delta = (float(cur_sc) - float(prev_sc)) if (cur_sc is not None and prev_sc is not None) else None

                    if st_label in HEATING_STAGE_LABELS or st_lower in HEATING_STAGE_LABELS or (delta is not None and delta >= 2.0):
                        heating_count += 1
                    elif st_label in COOLING_STAGE_LABELS or st_lower in COOLING_STAGE_LABELS or (delta is not None and delta <= -2.0):
                        cooling_count += 1

                # 3. Priority actions under active config_hash
                if has_trade_signal:
                    sig_rows = conn.execute(
                        """
                        SELECT stock_code, theme_id, chain_node_id, snapshot_date, action_label,
                               score_json, source_quality_json, updated_at
                        FROM trade_signal_snapshot_v2
                        WHERE domain_id = ? AND snapshot_date <= ?
                        ORDER BY snapshot_date DESC, updated_at DESC
                        """,
                        (domain_id, anchor_day),
                    ).fetchall()
                    filtered_sigs = [
                        r for r in sig_rows if _row_config_hash(r) == active_config_hash
                    ]
                    if filtered_sigs:
                        sig_day = str(filtered_sigs[0]["snapshot_date"])
                        if latest_snapshot_date is None:
                            latest_snapshot_date = sig_day
                        seen_keys: set[tuple[str, str, str]] = set()
                        for r in filtered_sigs:
                            if str(r["snapshot_date"]) != sig_day:
                                continue
                            k = (str(r["stock_code"]), str(r["theme_id"] or ""), str(r["chain_node_id"] or ""))
                            if k in seen_keys:
                                continue
                            seen_keys.add(k)
                            lbl = str(r["action_label"] or "").strip().lower()
                            if lbl == "candidate":
                                candidate_count += 1
                                priority_action_count += 1
                            elif lbl == "research":
                                research_count += 1
                                priority_action_count += 1
                            elif lbl == "track":
                                priority_action_count += 1

                # 4. Recent 7-day frozen text citations for active bindings (ADR-05: 0 score impact)
                if has_bindings and has_nav_pairs:
                    bound_rows = conn.execute(
                        """
                        SELECT DISTINCT object_id
                        FROM domain_node_binding_v2
                        WHERE domain_id = ? AND config_hash = ? AND ended_at IS NULL
                        """,
                        (domain_id, active_config_hash),
                    ).fetchall()
                    obj_ids = [str(r["object_id"]) for r in bound_rows]
                    if obj_ids:
                        ph = ",".join("?" for _ in obj_ids)
                        cit_row = conn.execute(
                            f"""
                            SELECT COUNT(DISTINCT p.news_id) AS cnt
                            FROM news_navigation_pair_v2 p
                            JOIN news_policy_raw_v2 n ON n.news_id = p.news_id
                            WHERE p.object_id IN ({ph})
                              AND COALESCE(NULLIF(n.event_date, ''), substr(COALESCE(n.published_at, n.fetched_at), 1, 10))
                                  BETWEEN ? AND ?
                            """,
                            (*obj_ids, window_start, anchor_day),
                        ).fetchone()
                        frozen_citations_7d = int(cit_row["cnt"] or 0) if cit_row else 0

            status = "ready" if (active_config_hash and (theme_count > 0 or priority_action_count > 0)) else (
                "no_snapshot" if active_config_hash else "config_unavailable"
            )
            domain_entries.append(
                {
                    "domain_id": domain_id,
                    "name": domain_name,
                    "description": str(dom.get("description") or ""),
                    "status": status,
                    "config_hash": active_config_hash,
                    "node_count": node_count,
                    "snapshot_date": latest_snapshot_date,
                    "theme_count": theme_count,
                    "top_theme": top_theme,
                    "top_theme_score": top_theme["total_score"] if top_theme else None,
                    "heating_count": heating_count,
                    "cooling_count": cooling_count,
                    "priority_action_count": priority_action_count,
                    "candidate_count": candidate_count,
                    "research_count": research_count,
                    "frozen_text_citations_7d": frozen_citations_7d,
                    "formal_score_impact": False,
                }
            )

    domain_entries.sort(
        key=lambda item: (
            item["top_theme_score"] if item["top_theme_score"] is not None else -1.0,
            item["frozen_text_citations_7d"],
            item["domain_id"],
        ),
        reverse=True,
    )

    return {
        "status": "ready" if domain_entries else "empty",
        "as_of": _utc_now_iso(),
        "trade_date": anchor_day,
        "window_start": window_start,
        "domain_count": len(domain_entries),
        "domains": domain_entries,
        "formal_score_impact": False,
        "writes_performed": False,
        "llm_calls": 0,
    }


def _file_mtime_sig(paths: list[Path]) -> tuple[tuple[str, int, int], ...]:
    sig: list[tuple[str, int, int]] = []
    for p in sorted(paths):
        try:
            st = p.stat()
            sig.append((p.name, st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    return tuple(sig)


def _compute_style_quantile_spreads(
    qcfg: QuantStudioConfig,
    trade_date: str | None,
) -> dict[str, Any]:
    """Compute Top-20% minus Bottom-20% 1D & 5D spreads for 8 Lite-Barra styles (in-process mtime cache)."""
    pit_dir = qcfg.pit_panels_dir
    factors_dir = qcfg.factors_dir
    if not pit_dir.is_dir() or not factors_dir.is_dir():
        return {
            "status": "unavailable",
            "reason": "quant_lake_missing",
            "as_of_trade_day": None,
            "items": [],
        }

    pit_files = sorted(pit_dir.glob("*.parquet"))
    style_files: dict[str, Path] = {}
    for spec in LITE_BARRA_STYLE_SPECS:
        fid = str(spec["factor_id"])
        p = factors_dir / fid / "v1.parquet"
        if p.is_file():
            style_files[fid] = p

    if not pit_files or not style_files:
        return {
            "status": "unavailable",
            "reason": "style_or_pit_parquet_missing",
            "as_of_trade_day": None,
            "items": [],
        }

    cache_key = (
        str(qcfg.quant_lake_root),
        trade_date or "",
        _file_mtime_sig(pit_files),
        _file_mtime_sig(list(style_files.values())),
    )
    with _cache_lock:
        cached = _style_pulse_cache.get(cache_key)
        if cached is not None:
            return cached

    try:
        pit_lf = pl.scan_parquet([str(p) for p in pit_files]).select(
            ["trade_day", "instrument_id", "ret_1d"]
        )
        if trade_date:
            pit_lf = pit_lf.filter(pl.col("trade_day") <= trade_date)
        pit_max_df = pit_lf.select(pl.col("trade_day").max().alias("max_day")).collect()
        pit_latest_day = str(pit_max_df["max_day"][0]) if pit_max_df.height and pit_max_df["max_day"][0] else None
        if not pit_latest_day:
            return {
                "status": "unavailable",
                "reason": "no_pit_trade_days",
                "as_of_trade_day": None,
                "items": [],
            }

        # Find latest overlapping trade_day across cached style parquets so a lagging
        # style cache still degrades gracefully with an explicit date disclosure (ADR-02).
        style_max_days: list[str] = []
        for sp in style_files.values():
            s_lf = pl.scan_parquet(str(sp)).select("trade_day")
            if trade_date:
                s_lf = s_lf.filter(pl.col("trade_day") <= trade_date)
            s_max_df = s_lf.select(pl.col("trade_day").max().alias("max_day")).collect()
            if s_max_df.height and s_max_df["max_day"][0]:
                style_max_days.append(str(s_max_df["max_day"][0]))
        style_latest_day = max(style_max_days) if style_max_days else None
        effective_upper = min(pit_latest_day, style_latest_day) if style_latest_day else pit_latest_day

        pit_days_df = (
            pit_lf.filter(pl.col("trade_day") <= effective_upper)
            .select("trade_day")
            .unique()
            .sort("trade_day", descending=True)
            .head(5)
            .collect()
        )
        recent_days = sorted(str(d) for d in pit_days_df["trade_day"].to_list())
        if not recent_days:
            return {
                "status": "unavailable",
                "reason": "no_pit_trade_days",
                "as_of_trade_day": None,
                "items": [],
            }

        latest_day = recent_days[-1]
        min_day = recent_days[0]
        stale_vs_pit = bool(pit_latest_day and latest_day < pit_latest_day)
        ret_df = (
            pit_lf.filter((pl.col("trade_day") >= min_day) & (pl.col("trade_day") <= latest_day))
            .filter(pl.col("ret_1d").is_not_null() & pl.col("ret_1d").is_finite())
            .collect()
        )

        items: list[dict[str, Any]] = []
        for spec in LITE_BARRA_STYLE_SPECS:
            fid = str(spec["factor_id"])
            style_path = style_files.get(fid)
            if style_path is None:
                items.append(
                    {
                        "factor_id": fid,
                        "name": str(spec["name"]),
                        "short_label": STYLE_SHORT_LABELS.get(fid, fid),
                        "direction": int(spec.get("direction", 1)),
                        "spread_1d_pct": None,
                        "spread_5d_pct": None,
                        "top_ret_1d_pct": None,
                        "bottom_ret_1d_pct": None,
                        "sample_count": 0,
                        "valid_days_5d": 0,
                        "status": "missing",
                    }
                )
                continue

            sf_df = (
                pl.scan_parquet(str(style_path))
                .select(["trade_day", "instrument_id", "raw_value"])
                .filter((pl.col("trade_day") >= min_day) & (pl.col("trade_day") <= latest_day))
                .filter(pl.col("raw_value").is_not_null() & pl.col("raw_value").is_finite())
                .collect()
            )
            joined = sf_df.join(ret_df, on=["trade_day", "instrument_id"], how="inner")

            daily_spreads: dict[str, float] = {}
            latest_top: float | None = None
            latest_bot: float | None = None
            latest_sample = 0

            for td in recent_days:
                sub = joined.filter(pl.col("trade_day") == td)
                n = sub.height
                if n < 10:
                    continue
                vals = sub["raw_value"].to_numpy().astype(np.float64)
                rets = sub["ret_1d"].to_numpy().astype(np.float64)
                q20 = float(np.quantile(vals, 0.20))
                q80 = float(np.quantile(vals, 0.80))
                top_mask = vals >= q80
                bot_mask = vals <= q20
                if not np.any(top_mask) or not np.any(bot_mask):
                    continue
                top_mean = float(np.mean(rets[top_mask]))
                bot_mean = float(np.mean(rets[bot_mask]))
                spread = top_mean - bot_mean
                if math.isfinite(spread):
                    daily_spreads[td] = spread
                    if td == latest_day:
                        latest_top = round(top_mean * 100.0, 2)
                        latest_bot = round(bot_mean * 100.0, 2)
                        latest_sample = n

            spread_1d_val = daily_spreads.get(latest_day)
            spread_1d_pct = round(spread_1d_val * 100.0, 2) if spread_1d_val is not None else None
            if len(daily_spreads) >= 2:
                arr = np.array([daily_spreads[d] for d in recent_days if d in daily_spreads], dtype=np.float64)
                spread_5d_pct = round(float(np.prod(1.0 + arr) - 1.0) * 100.0, 2)
            elif len(daily_spreads) == 1:
                spread_5d_pct = None
            else:
                spread_5d_pct = None

            items.append(
                {
                    "factor_id": fid,
                    "name": str(spec["name"]),
                    "short_label": STYLE_SHORT_LABELS.get(fid, fid),
                    "direction": int(spec.get("direction", 1)),
                    "spread_1d_pct": spread_1d_pct,
                    "spread_5d_pct": spread_5d_pct,
                    "top_ret_1d_pct": latest_top,
                    "bottom_ret_1d_pct": latest_bot,
                    "sample_count": latest_sample,
                    "valid_days_5d": len(daily_spreads),
                    "status": "available" if spread_1d_pct is not None else "missing",
                }
            )

        avail = sum(1 for item in items if item["status"] == "available")
        result = {
            "status": "ready" if avail == len(LITE_BARRA_STYLE_SPECS) else ("partial" if avail > 0 else "unavailable"),
            "as_of_trade_day": latest_day,
            "pit_latest_day": pit_latest_day,
            "stale_vs_pit": stale_vs_pit,
            "window_days": recent_days,
            "methodology": "Top-20% 减 Bottom-20% 等权日收益差（近5日按日度多空复利合成），缺失不填0",
            "items": items,
        }
        with _cache_lock:
            if len(_style_pulse_cache) > 16:
                _style_pulse_cache.clear()
            _style_pulse_cache[cache_key] = result
        return result
    except Exception as exc:
        return {
            "status": "unavailable",
            "reason": str(exc),
            "as_of_trade_day": None,
            "items": [],
        }


def _compute_cached_causal_hmm(
    qcfg: QuantStudioConfig,
    trade_date: str | None,
) -> dict[str, Any]:
    """Cached strictly causal forward-filtered HMM regime pulse (ADR-19 & ADR-20)."""
    pit_dir = qcfg.pit_panels_dir
    if not pit_dir.is_dir():
        return {
            "status": "unavailable",
            "reason": "pit_panels_missing",
            "causal_mode": "forward_filter_only_no_viterbi_no_smoother",
        }

    pit_files = sorted(pit_dir.glob("*.parquet"))
    if not pit_files:
        return {
            "status": "unavailable",
            "reason": "pit_panels_empty",
            "causal_mode": "forward_filter_only_no_viterbi_no_smoother",
        }

    cache_key = (
        str(qcfg.quant_lake_root),
        trade_date or "",
        _file_mtime_sig(pit_files),
    )
    with _cache_lock:
        cached = _hmm_pulse_cache.get(cache_key)
        if cached is not None:
            return cached

    try:
        res = fit_causal_regime_hmm(
            HmmFitRequest(n_states=3, end_date=trade_date, latest_only=True),
            quant_config=qcfg,
        )
        labels: list[str] = list(res.get("state_labels") or [])
        latest = res.get("latest_state") or {}
        probs_list: list[float] = list(latest.get("probs") or [])
        prob_map = {
            labels[i]: round(float(probs_list[i]), 4)
            for i in range(min(len(labels), len(probs_list)))
        }
        payload = {
            "status": "ready",
            "trade_day": latest.get("trade_day"),
            "n_states": int(res.get("n_states") or 3),
            "state_labels": labels,
            "dominant_state": latest.get("dominant_state"),
            "dominant_label": latest.get("dominant_label"),
            "probabilities": prob_map,
            "trading_days": int(res.get("trading_days") or 0),
            "causal_mode": str(res.get("causal_mode") or "forward_filter_only_no_viterbi_no_smoother"),
            "sample_adequacy": res.get("sample_adequacy"),
            "not_for_live_paper": bool(res.get("not_for_live_paper", True)),
            "adr_note": res.get("adr_note"),
        }
        with _cache_lock:
            if len(_hmm_pulse_cache) > 16:
                _hmm_pulse_cache.clear()
            _hmm_pulse_cache[cache_key] = payload
        return payload
    except Exception as exc:
        return {
            "status": "unavailable",
            "reason": str(exc),
            "causal_mode": "forward_filter_only_no_viterbi_no_smoother",
        }


def _compute_paper_portfolios_pulse(anchor_day: str) -> dict[str, Any]:
    """Read-only summary of active quant paper portfolios, latest NAV/returns/DD and pending orders."""
    try:
        with _open_app_db_ro() as conn:
            if conn is None or not _table_exists(conn, "quant_paper_portfolio_v1"):
                return {
                    "status": "empty",
                    "active_count": 0,
                    "pending_eod_count": 0,
                    "total_pending_orders": 0,
                    "items": [],
                }

            ports = conn.execute(
                """
                SELECT portfolio_id, name, strategy_id, strategy_version, universe_id,
                       benchmark_code, initial_capital, cash, latest_equity, latest_nav,
                       latest_trade_day, execution_price_mode, status, updated_at
                FROM quant_paper_portfolio_v1
                WHERE status = 'active'
                ORDER BY updated_at DESC
                """
            ).fetchall()

            has_nav = _table_exists(conn, "quant_paper_nav_v1")
            has_orders = _table_exists(conn, "quant_paper_order_v1")

            items: list[dict[str, Any]] = []
            pending_eod_total = 0
            pending_orders_total = 0

            for p in ports:
                pid = str(p["portfolio_id"])
                latest_td = str(p["latest_trade_day"])[:10] if p["latest_trade_day"] else None
                pending_eod = bool(anchor_day and (latest_td is None or latest_td < anchor_day))
                if pending_eod:
                    pending_eod_total += 1

                nav_rows = (
                    conn.execute(
                        """
                        SELECT trade_day, nav, daily_return, benchmark_nav,
                               implementation_shortfall_bps, holding_count
                        FROM quant_paper_nav_v1
                        WHERE portfolio_id = ?
                        ORDER BY trade_day ASC
                        """,
                        (pid,),
                    ).fetchall()
                    if has_nav
                    else []
                )

                latest_nav = float(p["latest_nav"]) if p["latest_nav"] is not None else 1.0
                daily_return_pct: float | None = None
                daily_excess_pct: float | None = None
                cum_return_pct: float | None = None
                cum_excess_pct: float | None = None
                max_drawdown_pct: float | None = None
                holding_count = 0
                is_bps: float | None = None

                if nav_rows:
                    last = nav_rows[-1]
                    latest_nav = float(last["nav"])
                    daily_ret = float(last["daily_return"] or 0.0)
                    daily_return_pct = round(daily_ret * 100.0, 2)
                    cum_return_pct = round((latest_nav - 1.0) * 100.0, 2)
                    holding_count = int(last["holding_count"] or 0)
                    is_bps = round(float(last["implementation_shortfall_bps"] or 0.0), 2)

                    bench_last = float(last["benchmark_nav"] or 1.0)
                    cum_excess_pct = round((latest_nav - bench_last) * 100.0, 2)
                    if len(nav_rows) >= 2:
                        bench_prev = float(nav_rows[-2]["benchmark_nav"] or 0.0)
                        if bench_prev > 0:
                            bench_ret = bench_last / bench_prev - 1.0
                            daily_excess_pct = round((daily_ret - bench_ret) * 100.0, 2)
                    else:
                        bench_ret = bench_last - 1.0
                        daily_excess_pct = round((daily_ret - bench_ret) * 100.0, 2)

                    peak = 0.0
                    worst_dd = 0.0
                    for nr in nav_rows:
                        v = float(nr["nav"])
                        if v > peak:
                            peak = v
                        if peak > 0:
                            dd = (v - peak) / peak
                            if dd < worst_dd:
                                worst_dd = dd
                    max_drawdown_pct = round(worst_dd * 100.0, 2)

                pending_orders_cnt = 0
                if has_orders:
                    orow = conn.execute(
                        """
                        SELECT COUNT(*) FROM quant_paper_order_v1
                        WHERE portfolio_id = ? AND status = 'pending_next_day'
                        """,
                        (pid,),
                    ).fetchone()
                    pending_orders_cnt = int(orow[0] or 0) if orow else 0
                pending_orders_total += pending_orders_cnt

                items.append(
                    {
                        "portfolio_id": pid,
                        "name": str(p["name"]),
                        "strategy_id": str(p["strategy_id"]),
                        "strategy_version": str(p["strategy_version"]),
                        "universe_id": str(p["universe_id"]),
                        "benchmark_code": str(p["benchmark_code"]),
                        "latest_trade_day": latest_td,
                        "latest_nav": round(latest_nav, 4),
                        "latest_equity": round(float(p["latest_equity"]), 2)
                        if p["latest_equity"] is not None
                        else None,
                        "daily_return_pct": daily_return_pct,
                        "daily_excess_pct": daily_excess_pct,
                        "cum_return_pct": cum_return_pct,
                        "cum_excess_pct": cum_excess_pct,
                        "max_drawdown_pct": max_drawdown_pct,
                        "holding_count": holding_count,
                        "implementation_shortfall_bps": is_bps,
                        "pending_eod": pending_eod,
                        "pending_orders_count": pending_orders_cnt,
                    }
                )

            return {
                "status": "ready" if items else "empty",
                "active_count": len(items),
                "pending_eod_count": pending_eod_total,
                "total_pending_orders": pending_orders_total,
                "items": items,
            }
    except Exception as exc:
        return {
            "status": "degraded",
            "error": str(exc),
            "active_count": 0,
            "pending_eod_count": 0,
            "total_pending_orders": 0,
            "items": [],
        }


def get_quant_pulse(
    *,
    trade_date: str | None = None,
    quant_config: QuantStudioConfig | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Unidirectional read-only quant pulse: Lite-Barra 8 styles, causal HMM, and active paper portfolios."""
    cleaned_date: str | None = None
    if trade_date is not None and str(trade_date).strip():
        cleaned_date = str(trade_date).strip()[:10]
        date.fromisoformat(cleaned_date)

    qcfg = quant_config or get_quant_config()
    market_path = _resolve_market_db_path(market_db_path or qcfg.market_db_path)
    anchor_day = _resolve_anchor_trade_date(cleaned_date, market_path)

    styles = _compute_style_quantile_spreads(qcfg, cleaned_date)
    regime_hmm = _compute_cached_causal_hmm(qcfg, cleaned_date)
    paper_portfolios = _compute_paper_portfolios_pulse(anchor_day)

    statuses = {styles.get("status"), regime_hmm.get("status"), paper_portfolios.get("status")}
    if "ready" in statuses or "partial" in statuses:
        overall = "ready" if styles.get("status") == "ready" and regime_hmm.get("status") == "ready" else "partial"
    else:
        overall = "unavailable"

    return {
        "status": overall,
        "as_of": _utc_now_iso(),
        "trade_date": anchor_day,
        "styles": styles,
        "regime_hmm": regime_hmm,
        "paper_portfolios": paper_portfolios,
        "formal_score_impact": False,
        "writes_performed": False,
        "llm_calls": 0,
        "adr_note": "单向只读量化印证（ADR-05/16/19/20），绝不加减主观总分，HMM 仅用因果前向滤波。",
    }
