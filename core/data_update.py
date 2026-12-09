"""Manual data refresh orchestration and market snapshot normalization."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Callable
import json
import uuid


StepCallable = Callable[[], Any]


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fnum(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _i(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _parse_date(value: Any) -> date | None:
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _freshness_quality(latest_date: str, *, stale_days: int = 2) -> tuple[str, list[str]]:
    parsed = _parse_date(latest_date)
    if parsed is None:
        return "warning", ["missing_latest_date"]
    days = (date.today() - parsed).days
    if days < 0:
        return "warning", ["future_latest_date"]
    if days > stale_days:
        return "warning", ["stale_latest_date"]
    return "ok", []


def _latest_table_date(conn: Any, table: str, date_column: str = "date") -> str:
    try:
        row = conn.execute(f"SELECT MAX({date_column}) FROM {table}").fetchone()
    except Exception:
        return ""
    return str(row[0] or "")[:10] if row else ""


def _table_row_count(conn: Any, table: str) -> int:
    try:
        row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        return int(row[0] or 0) if row else 0
    except Exception:
        return 0


def normalize_market_snapshot_row(row: dict[str, Any], *, target_date: date | None = None) -> dict[str, Any]:
    """Normalize fetcher output to the DB display contract.

    The dashboard displays A-share turnover in yi-yuan. Fetchers may return
    yuan, ten-thousand-yuan, or already-normalized yi-yuan values, so the
    normalizer infers the unit from magnitude and records quality flags for
    values that are not credible for an all-market A-share snapshot.
    """

    snapshot_date = str(row.get("date") or (target_date or date.today()).isoformat())[:10]
    parsed_snapshot_date = _parse_date(snapshot_date)
    raw_total_volume = _fnum(row.get("total_volume"))
    volume_unit = str(row.get("total_volume_unit") or "auto").strip().lower()
    if volume_unit in {"yuan", "cny", "rmb"}:
        total_volume = raw_total_volume / 1e8
    elif volume_unit in {"wan", "10k", "ten_thousand_yuan"}:
        total_volume = raw_total_volume / 1e4
    elif volume_unit in {"yi", "100m", "hundred_million_yuan"}:
        total_volume = raw_total_volume
    elif raw_total_volume > 1_000_000_000:
        total_volume = raw_total_volume / 1e8
        volume_unit = "yuan_inferred"
    elif raw_total_volume > 100_000:
        total_volume = raw_total_volume / 1e4
        volume_unit = "wan_yuan_inferred"
    else:
        total_volume = raw_total_volume
        volume_unit = "yi_yuan_inferred"

    broken_rate = _fnum(row.get("limit_up_broken_rate"))
    north_raw = row.get("north_net_flow")
    north_missing = north_raw is None or str(north_raw).strip() == ""
    if 0 < broken_rate < 1:
        broken_rate *= 100

    total_limit_up = _i(row.get("total_limit_up"))
    total_limit_down = _i(row.get("total_limit_down"))
    quality_flags: list[str] = []
    if total_volume <= 0:
        quality_flags.append("missing_total_volume")
    elif total_volume < 500:
        quality_flags.append("suspicious_low_total_volume")
    elif total_volume > 50_000:
        quality_flags.append("suspicious_high_total_volume")
    if total_limit_up < 0 or total_limit_down < 0:
        quality_flags.append("invalid_limit_count")
    if total_limit_up > 6_000 or total_limit_down > 6_000:
        quality_flags.append("suspicious_limit_count")
    if broken_rate < 0 or broken_rate > 100:
        quality_flags.append("invalid_broken_rate")
    if north_missing:
        quality_flags.append("missing_north_net_flow")
    if parsed_snapshot_date and parsed_snapshot_date > date.today():
        quality_flags.append("future_snapshot_date")
    source_tier = str(row.get("source_tier") or "unclassified")
    if source_tier == "fallback_cached":
        quality_flags.append("cached_fallback_source")
    if target_date and parsed_snapshot_date and parsed_snapshot_date != target_date:
        day_gap = (target_date - parsed_snapshot_date).days
        if day_gap < 0:
            quality_flags.append("snapshot_date_differs_from_requested_date")
        elif day_gap > 4:
            quality_flags.append("stale_snapshot_date")

    return {
        "date": snapshot_date,
        "total_volume": round(total_volume, 1),
        "total_volume_unit": volume_unit,
        "total_limit_up": max(0, total_limit_up),
        "total_limit_down": max(0, total_limit_down),
        "limit_up_broken_rate": round(min(100.0, max(0.0, broken_rate)), 1),
        "north_net_flow": None if north_missing else round(_fnum(north_raw), 2),
        "source": str(row.get("source") or "unknown"),
        "source_tier": source_tier,
        "quality_status": "ok" if not quality_flags else "warning",
        "quality_flags": quality_flags,
    }


def market_snapshot_quality_summary(row: dict[str, Any]) -> str:
    flags = row.get("quality_flags") or []
    if isinstance(flags, str):
        try:
            parsed = json.loads(flags)
            flags = parsed if isinstance(parsed, list) else [flags]
        except Exception:
            flags = [flags] if flags else []
    if not flags:
        return "ok"
    labels = {
        "missing_total_volume": "missing total turnover",
        "suspicious_low_total_volume": "total turnover is unusually low",
        "suspicious_high_total_volume": "total turnover is unusually high",
        "invalid_limit_count": "limit-up/down count is invalid",
        "suspicious_limit_count": "limit-up/down count is unusually high",
        "invalid_broken_rate": "broken limit-up rate is out of range",
        "future_snapshot_date": "snapshot date is in the future",
        "snapshot_date_differs_from_requested_date": "snapshot date differs from requested date",
        "stale_snapshot_date": "snapshot date is stale",
        "missing_north_net_flow": "northbound net flow is missing",
        "cached_fallback_source": "live sources failed; cached snapshot was used",
        "cross_source_total_volume_disagreement": "market sources disagree on total turnover",
        "cross_source_limit_count_disagreement": "market sources disagree on limit-up/down count",
        "cross_source_broken_rate_disagreement": "market sources disagree on broken limit-up rate",
        "cross_source_north_flow_disagreement": "market sources disagree on northbound net flow",
    }
    return "; ".join(labels.get(str(flag), str(flag)) for flag in flags)


def market_snapshot_credibility_status(row: dict[str, Any]) -> str:
    """Return a user-facing credibility class for a market snapshot row."""

    if not row:
        return "missing"
    flags = _market_snapshot_flags(row)
    source_tier = str(row.get("source_tier") or "")
    if "cached_fallback_source" in flags or source_tier == "fallback_cached":
        return "cached_fallback"
    if "stale_snapshot_date" in flags:
        return "delayed_trusted"
    blocking_flags = {
        "missing_total_volume",
        "suspicious_low_total_volume",
        "suspicious_high_total_volume",
        "invalid_limit_count",
        "suspicious_limit_count",
        "invalid_broken_rate",
        "future_snapshot_date",
        "snapshot_date_differs_from_requested_date",
    }
    if any(flag in blocking_flags for flag in flags):
        return "abnormal"
    if flags:
        return "partial"
    return "trusted"


def _market_snapshot_flags(row: dict[str, Any]) -> list[str]:
    flags = row.get("quality_flags") or []
    if isinstance(flags, str):
        try:
            parsed = json.loads(flags)
            flags = parsed if isinstance(parsed, list) else [flags]
        except Exception:
            flags = [flags] if flags else []
    return [str(flag) for flag in flags if str(flag)]


def market_snapshot_field_credibility_rows(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Build field-level credibility rows for UI and reports."""

    if not row:
        return []
    flags = set(_market_snapshot_flags(row))
    source_tier = str(row.get("source_tier") or "-")
    date_value = row.get("date") or "-"
    source = row.get("source") or "-"

    def field_status(field_flags: set[str], *, fallback_ok: bool = False) -> tuple[str, str]:
        hit = sorted(flags & field_flags)
        if hit:
            if fallback_ok and hit == ["cached_fallback_source"]:
                return "\u7f13\u5b58\u56de\u9000", "; ".join(hit)
            credibility = "\u5f02\u5e38" if any(flag.startswith(("invalid", "suspicious", "missing_total")) for flag in hit) else "\u7f3a\u5931"
            return credibility, "; ".join(hit)
        if "cached_fallback_source" in flags:
            return "\u7f13\u5b58\u56de\u9000", "cached_fallback_source"
        if "stale_snapshot_date" in flags:
            return "\u5ef6\u8fdf\u53ef\u4fe1", "stale_snapshot_date"
        return "\u5b9e\u65f6\u53ef\u4fe1", "ok"

    specs = [
        ("\u4ea4\u6613\u65e5", date_value, {"future_snapshot_date", "snapshot_date_differs_from_requested_date", "stale_snapshot_date"}),
        ("\u5168\u5e02\u573a\u6210\u4ea4\u989d", row.get("total_volume"), {"missing_total_volume", "suspicious_low_total_volume", "suspicious_high_total_volume", "cross_source_total_volume_disagreement"}),
        ("\u6da8\u505c\u5bb6\u6570", row.get("total_limit_up"), {"invalid_limit_count", "suspicious_limit_count", "cross_source_limit_count_disagreement"}),
        ("\u8dcc\u505c\u5bb6\u6570", row.get("total_limit_down"), {"invalid_limit_count", "suspicious_limit_count", "cross_source_limit_count_disagreement"}),
        ("\u70b8\u677f\u7387", row.get("limit_up_broken_rate"), {"invalid_broken_rate", "cross_source_broken_rate_disagreement"}),
        ("\u5317\u5411\u51c0\u6d41\u5165", row.get("north_net_flow"), {"missing_north_net_flow", "cross_source_north_flow_disagreement"}),
        ("\u6570\u636e\u6765\u6e90", source, {"cached_fallback_source"}),
    ]
    rows: list[dict[str, Any]] = []
    for field, value, field_flags in specs:
        credibility, reason = field_status(field_flags, fallback_ok=field == "\u6570\u636e\u6765\u6e90")
        rows.append({
            "field": field,
            "value": "-" if value is None or value == "" else value,
            "credibility": credibility,
            "reason": reason,
            "source": source,
            "source_tier": source_tier,
            "date": date_value,
        })
    return rows


def get_latest_market_snapshot() -> dict[str, Any]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        _ensure_market_snapshot_quality_columns(conn)
        row = conn.execute(
            """SELECT date, total_volume, total_limit_up, total_limit_down, limit_up_broken_rate,
                      north_net_flow, source, source_tier, quality_status, quality_flags, updated_at
               FROM market_snapshot
               ORDER BY date DESC
               LIMIT 1"""
        ).fetchone()
        if not row:
            return {}
        result = dict(row)
        if not result.get("source_tier"):
            parsed = _parse_date(result.get("date"))
            result["source_tier"] = "stale_fallback" if parsed and parsed < date.today() else "legacy_snapshot"
        result["quality_detail"] = market_snapshot_quality_summary(result)
        result["credibility_status"] = market_snapshot_credibility_status(result)
        result["field_credibility"] = market_snapshot_field_credibility_rows(result)
        return result
    finally:
        conn.close()

def _ensure_market_snapshot_quality_columns(conn: Any) -> None:
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(market_snapshot)").fetchall()}
    if "source" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN source VARCHAR(50)")
    if "source_tier" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN source_tier VARCHAR(40)")
    if "total_volume_unit" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN total_volume_unit VARCHAR(40)")
    if "quality_status" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN quality_status VARCHAR(20)")
    if "quality_flags" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN quality_flags TEXT")
    if "updated_at" not in columns:
        conn.execute("ALTER TABLE market_snapshot ADD COLUMN updated_at TIMESTAMP")


def _ensure_theme_hot_score_quality_columns(conn: Any) -> None:
    columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(theme_hot_score)").fetchall()}
    if "source_quality" not in columns:
        conn.execute("ALTER TABLE theme_hot_score ADD COLUMN source_quality VARCHAR(80)")


def ensure_runtime_schema() -> dict[str, Any]:
    """Ensure operational tables that may be missing in older local DBs."""

    from db.connection import get_conn, init_db, run_migrations

    conn = get_conn()
    try:
        before = {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()

    init_db()
    run_migrations()

    conn = get_conn()
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS task_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id VARCHAR(36) UNIQUE NOT NULL,
                task_type VARCHAR(50) NOT NULL,
                task_profile VARCHAR(20) NOT NULL,
                priority INT DEFAULT 5,
                status VARCHAR(20) DEFAULT 'pending',
                params JSON,
                worker_id VARCHAR(50),
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                progress_pct REAL DEFAULT 0,
                progress_message TEXT,
                error_message TEXT,
                result_json TEXT DEFAULT '{}',
                max_retries INT DEFAULT 2,
                retry_count INT DEFAULT 0,
                retry_delay_seconds INT DEFAULT 30,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                created_by VARCHAR(50)
            )"""
        )
        task_columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(task_queue)").fetchall()}
        if "result_json" not in task_columns:
            conn.execute("ALTER TABLE task_queue ADD COLUMN result_json TEXT DEFAULT '{}'")
        _ensure_market_snapshot_quality_columns(conn)
        _ensure_theme_hot_score_quality_columns(conn)
        try:
            from core.data_maintenance import run_data_maintenance_repairs

            maintenance_result = run_data_maintenance_repairs(conn)
        except Exception as exc:
            maintenance_result = {"status": "failed", "error": str(exc)}
        conn.execute("CREATE INDEX IF NOT EXISTS idx_task_status ON task_queue(status, priority)")
        conn.commit()
        after = {str(row[0]) for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()

    created = sorted(after - before)
    return {
        "status": "success",
        "step": "ensure_runtime_schema",
        "table": "schema",
        "rows_written": len(created),
        "quality_status": "ok",
        "source": "local_schema",
        "created_tables": created,
        "maintenance": maintenance_result,
    }



def refresh_stock_basic(*, prefer_live: bool = True) -> dict[str, Any]:
    """Refresh canonical stock master data and backfill blank stock names."""

    from db.connection import get_conn
    from core.stock.stock_basic import (
        backfill_stock_names_from_stock_basic,
        bootstrap_stock_basic_from_local,
        refresh_stock_basic_from_tushare,
    )

    conn = get_conn()
    live_error = ""
    try:
        source = "local_bootstrap"
        quality_status = "warning"
        refresh_result: dict[str, Any] = {}
        if prefer_live:
            try:
                refresh_result = refresh_stock_basic_from_tushare(conn=conn)
                if refresh_result.get("status") == "success" and int(refresh_result.get("records_seen") or 0) > 0:
                    source = "tushare_stock_basic"
                    quality_status = "ok"
                else:
                    live_error = str(refresh_result.get("error") or refresh_result.get("status") or "empty live stock_basic")
            except Exception as exc:
                live_error = str(exc)

        if source != "tushare_stock_basic":
            refresh_result = bootstrap_stock_basic_from_local(conn)

        backfill_result = backfill_stock_names_from_stock_basic(conn)
        row = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM stock_basic").fetchone()
        table_rows = int(row[0] or 0) if row else 0
        latest = str(row[1] or "")[:19] if row else ""
        rows_written = int(refresh_result.get("rows_changed") or 0) + int(backfill_result.get("rows_updated") or 0)
        result = {
            "status": "success",
            "step": "stock_basic",
            "table": "stock_basic",
            "latest_date": latest[:10],
            "rows_written": rows_written,
            "fetched_rows": int(refresh_result.get("records_seen") or refresh_result.get("candidate_records") or 0),
            "table_rows": table_rows,
            "source": source,
            "quality_status": quality_status,
            "backfilled_rows": int(backfill_result.get("rows_updated") or 0),
            "detail": "live stock_basic refreshed" if source == "tushare_stock_basic" else "live stock_basic unavailable; used local resolver/bootstrap",
        }
        if live_error and source != "tushare_stock_basic":
            result["live_error"] = live_error[:300]
        return result
    finally:
        conn.close()

def refresh_news_flash(limit: int = 200) -> dict[str, Any]:
    from db.connection import get_conn
    from data.fetchers.news_fetcher import NewsFetcher

    fetcher = NewsFetcher()
    df = fetcher.fetch_news_flash(limit=limit)
    attempts = list(getattr(fetcher, "last_attempts", None) or getattr(df, "attrs", {}).get("source_attempts", []) or [])
    if df is None or getattr(df, "empty", True):
        conn = get_conn()
        try:
            db_latest_date = _latest_table_date(conn, "news_flash")
            cached_rows = _table_row_count(conn, "news_flash")
        finally:
            conn.close()
        quality_status, quality_flags = _freshness_quality(db_latest_date, stale_days=2)
        quality_flags = list(quality_flags)
        quality_flags.append("live_news_sources_empty")
        if db_latest_date:
            return {
                "status": "success",
                "step": "news_flash",
                "table": "news_flash",
                "latest_date": db_latest_date,
                "fetched_rows": 0,
                "rows_written": 0,
                "source": "news_fetcher_cache",
                "quality_status": "warning",
                "quality_flags": quality_flags,
                "detail": f"live news sources returned empty; using cached news_flash latest_date={db_latest_date}",
                "attempts": attempts,
                "cached_rows": cached_rows,
            }
        raise RuntimeError("news fetch returned empty data; attempts=" + json.dumps(attempts, ensure_ascii=False))

    conn = get_conn()
    count = 0
    latest_date = ""
    fetched_rows = int(len(df))
    try:
        for _, row in df.iterrows():
            news_id = str(row.get("id") or row.get("news_id") or "")
            if not news_id:
                title = str(row.get("title") or "")
                ctime = str(row.get("ctime") or "")
                news_id = uuid.uuid5(uuid.NAMESPACE_URL, title + ctime).hex[:16]
            date_text = str(row.get("date") or "")[:10] or date.today().isoformat()
            latest_date = max(latest_date, date_text)
            before = conn.total_changes
            conn.execute(
                """INSERT OR IGNORE INTO news_flash
                   (news_id, title, content, ctime, date, source, url, importance)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    news_id,
                    str(row.get("title") or ""),
                    str(row.get("content") or "")[:500],
                    str(row.get("ctime") or ""),
                    date_text,
                    str(row.get("source") or "news"),
                    str(row.get("url") or ""),
                    str(row.get("importance") or "normal"),
                ),
            )
            count += max(0, conn.total_changes - before)
        conn.commit()
        db_latest_date = _latest_table_date(conn, "news_flash") or latest_date
    finally:
        conn.close()

    quality_status, quality_flags = _freshness_quality(db_latest_date, stale_days=2)
    detail_parts: list[str] = []
    if count == 0:
        detail_parts.append("fetched rows were already present; no new rows inserted")
    detail_parts.extend(quality_flags)
    detail = "; ".join(detail_parts) if detail_parts else "ok"
    return {
        "status": "success",
        "step": "news_flash",
        "table": "news_flash",
        "latest_date": db_latest_date,
        "fetched_rows": fetched_rows,
        "rows_written": count,
        "source": "news_fetcher",
        "quality_status": quality_status,
        "quality_flags": quality_flags,
        "detail": detail,
        "attempts": attempts,
    }

def refresh_block_trade(days: int = 10) -> dict[str, Any]:
    from db.connection import get_conn
    from data.fetchers.blocktrade_fetcher import BlockTradeFetcher

    end_date = date.today()
    start_date = end_date - timedelta(days=days)
    df = BlockTradeFetcher().fetch_block_trade(start_date=start_date, end_date=end_date)
    if df is None or getattr(df, "empty", True):
        conn = get_conn()
        try:
            db_latest_date = _latest_table_date(conn, "block_trade")
            cached_rows = _table_row_count(conn, "block_trade")
        finally:
            conn.close()
        if db_latest_date:
            quality_status, quality_flags = _freshness_quality(db_latest_date, stale_days=7)
            quality_flags = list(quality_flags)
            quality_flags.append("live_block_trade_source_empty")
            return {
                "status": "success",
                "step": "block_trade",
                "table": "block_trade",
                "latest_date": db_latest_date,
                "fetched_rows": 0,
                "rows_written": 0,
                "source": "blocktrade_fetcher_cache",
                "quality_status": "warning" if quality_status == "ok" else quality_status,
                "quality_flags": quality_flags,
                "detail": f"live block trade source returned empty; using cached block_trade latest_date={db_latest_date}",
                "cached_rows": cached_rows,
            }
        raise RuntimeError("block trade fetch returned empty data")

    conn = get_conn()
    count = 0
    latest_date = ""
    fetched_rows = int(len(df))
    try:
        for _, row in df.iterrows():
            date_text = str(row.get("date") or "")[:10]
            latest_date = max(latest_date, date_text)
            before = conn.total_changes
            conn.execute(
                """INSERT OR IGNORE INTO block_trade
                   (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat, source)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    date_text,
                    str(row.get("stock_code") or ""),
                    str(row.get("stock_name") or ""),
                    _fnum(row.get("price")),
                    _fnum(row.get("volume")),
                    _fnum(row.get("premium_pct")),
                    str(row.get("buyer_seat") or ""),
                    str(row.get("seller_seat") or ""),
                    str(row.get("source") or "blocktrade"),
                ),
            )
            count += max(0, conn.total_changes - before)
        conn.commit()
        db_latest_date = _latest_table_date(conn, "block_trade") or latest_date
    finally:
        conn.close()

    quality_status, quality_flags = _freshness_quality(db_latest_date, stale_days=7)
    detail_parts: list[str] = []
    if count == 0:
        detail_parts.append("fetched rows were already present; no new rows inserted")
    detail_parts.extend(quality_flags)
    detail = "; ".join(detail_parts) if detail_parts else "ok"
    return {
        "status": "success",
        "step": "block_trade",
        "table": "block_trade",
        "latest_date": db_latest_date,
        "fetched_rows": fetched_rows,
        "rows_written": count,
        "source": "blocktrade_fetcher",
        "quality_status": quality_status,
        "quality_flags": quality_flags,
        "detail": detail,
    }


def _insert_international_source_health_signal(signal_date: date, detail: str) -> int:
    from db.connection import get_conn

    conn = get_conn()
    try:
        conn.execute(
            """INSERT OR REPLACE INTO international_signal
               (timestamp, date, signal_type, source_ticker, change_pct,
                mapped_domains, mapped_themes, confidence, severity, narrative)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                f"{signal_date.isoformat()}T23:00:00",
                signal_date.isoformat(),
                "source_health",
                "GLOBAL_FEED",
                0.0,
                json.dumps(["__system__"], ensure_ascii=False),
                json.dumps(["international_data_quality"], ensure_ascii=False),
                0.2,
                "P3",
                detail[:240],
            ),
        )
        changed = conn.total_changes
        conn.commit()
        return int(changed or 0)
    finally:
        conn.close()


def refresh_international_signals(*, allow_health_fallback: bool = True) -> dict[str, Any]:
    from db.connection import get_conn
    from core.scheduler.jobs import us_market_close_scan

    run_date = date.today()
    conn = get_conn()
    try:
        before_count = _table_row_count(conn, "international_signal")
        before_latest = _latest_table_date(conn, "international_signal")
    finally:
        conn.close()

    source_error = ""
    source_result: dict[str, Any] = {}
    source_attempts: list[dict[str, Any]] = []
    try:
        payload = us_market_close_scan()
        if isinstance(payload, dict):
            source_result = payload
            source_attempts = [item for item in payload.get("attempts") or [] if isinstance(item, dict)]
            if payload.get("status") == "failed":
                source_error = str(payload.get("error") or "international scan failed")
    except Exception as exc:
        source_error = str(exc)

    conn = get_conn()
    try:
        after_count = _table_row_count(conn, "international_signal")
        latest_date = _latest_table_date(conn, "international_signal")
    finally:
        conn.close()

    generated_rows = int(source_result.get("rows_written") or 0) if isinstance(source_result, dict) else 0
    rows_written = max(0, after_count - before_count, generated_rows)
    fallback_rows = 0
    detail = "ok"
    source_success = any(str(item.get("status") or "") == "success" for item in source_attempts)
    if before_latest == latest_date and rows_written == 0:
        if source_success:
            detail = "international sources available but no actionable signal crossed thresholds"
        else:
            detail = "source ran but latest signal date did not advance"
            if source_error:
                detail += f"; source_error={source_error[:120]}"
            if allow_health_fallback:
                fallback_detail = "International market data source unavailable or rate-limited; no actionable external signal generated."
                if source_error:
                    fallback_detail += f" Error: {source_error[:120]}"
                fallback_rows = _insert_international_source_health_signal(run_date, fallback_detail)
                conn = get_conn()
                try:
                    after_count = _table_row_count(conn, "international_signal")
                    latest_date = _latest_table_date(conn, "international_signal")
                finally:
                    conn.close()
                rows_written = max(0, after_count - before_count)
                detail += "; inserted source health fallback"

    quality_status, quality_flags = _freshness_quality(latest_date, stale_days=2)
    if fallback_rows:
        quality_status = "warning"
        quality_flags = [*quality_flags, "source_health_fallback_only"]
    elif source_attempts and not any(str(item.get("status") or "") == "success" for item in source_attempts):
        quality_status = "warning"
        quality_flags = [*quality_flags, "international_sources_all_failed_or_empty"]
    if generated_rows > 0 and detail == "ok":
        detail = "refreshed actionable international signals"
    elif rows_written == 0 and detail == "ok":
        detail = "no new international signals inserted"
    if quality_flags:
        detail = detail + "; " + "; ".join(quality_flags)
    return {
        "status": "success",
        "step": "international_signal",
        "table": "international_signal",
        "latest_date": latest_date,
        "rows_written": rows_written,
        "fallback_rows": fallback_rows,
        "source": "us_market_close_scan+source_health_fallback" if fallback_rows else "us_market_close_scan",
        "quality_status": quality_status,
        "quality_flags": quality_flags,
        "detail": detail,
        "attempts": source_attempts,
        "source_result": source_result,
    }

def ensure_data_update_run_tables(conn: Any | None = None) -> None:
    owns_conn = conn is None
    if conn is None:
        from db.connection import get_conn

        conn = get_conn()
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS data_update_run (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id VARCHAR(40) UNIQUE NOT NULL,
                run_date DATE NOT NULL,
                status VARCHAR(20) NOT NULL,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                failed_count INT DEFAULT 0,
                summary_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_data_update_run_date ON data_update_run(run_date, started_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_data_update_run_status ON data_update_run(status, updated_at)")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS data_update_step (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id VARCHAR(40) NOT NULL,
                step_name VARCHAR(80) NOT NULL,
                status VARCHAR(20) NOT NULL,
                started_at TIMESTAMP,
                completed_at TIMESTAMP,
                latest_date DATE,
                rows_written INT,
                source VARCHAR(80),
                quality_status VARCHAR(30),
                error_text TEXT DEFAULT '',
                result_json TEXT DEFAULT '{}',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(run_id, step_name)
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_data_update_step_run ON data_update_step(run_id, status)")
        if owns_conn:
            conn.commit()
    finally:
        if owns_conn:
            conn.close()


def _market_snapshot_fetcher_name(fetcher: Any) -> str:
    return str(getattr(fetcher, "source_name", None) or fetcher.__class__.__name__)


def _market_snapshot_source_tier(index: int, *, explicit_fetcher: bool = False) -> str:
    if explicit_fetcher:
        return "verified"
    return "primary_verified" if index == 0 else "fallback_verified"


def _fetch_normalized_market_snapshot(fetcher: Any, target_date: date, *, source_tier: str) -> dict[str, Any]:
    import pandas as pd

    df = fetcher.fetch_market_snapshot()
    if df is None or getattr(df, "empty", True):
        raise RuntimeError("market_snapshot fetch returned empty data")
    raw_row = dict(pd.DataFrame(df).iloc[0])
    raw_row["source_tier"] = source_tier
    normalized = normalize_market_snapshot_row(raw_row, target_date=target_date)
    if not normalized.get("date"):
        normalized["date"] = target_date.isoformat()
    if "missing_total_volume" in normalized.get("quality_flags", []):
        raise RuntimeError("market_snapshot fetch returned no usable total turnover")
    return normalized


def _ratio_diff(left: Any, right: Any) -> float:
    left_num = abs(_fnum(left))
    right_num = abs(_fnum(right))
    base = max(left_num, right_num, 1.0)
    return abs(left_num - right_num) / base


def _market_snapshot_cross_source_flags(selected: dict[str, Any], peers: list[dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    comparable = [row for row in peers if row and row is not selected and row.get("date") == selected.get("date")]
    if not comparable:
        return flags
    if any(_ratio_diff(selected.get("total_volume"), row.get("total_volume")) > 0.08 for row in comparable):
        flags.append("cross_source_total_volume_disagreement")
    if any(
        abs(_i(selected.get("total_limit_up")) - _i(row.get("total_limit_up"))) > 20
        or abs(_i(selected.get("total_limit_down")) - _i(row.get("total_limit_down"))) > 20
        for row in comparable
    ):
        flags.append("cross_source_limit_count_disagreement")
    if any(abs(_fnum(selected.get("limit_up_broken_rate")) - _fnum(row.get("limit_up_broken_rate"))) > 15 for row in comparable):
        flags.append("cross_source_broken_rate_disagreement")
    north_values = [row.get("north_net_flow") for row in comparable if row.get("north_net_flow") is not None]
    if selected.get("north_net_flow") is not None and any(abs(_fnum(selected.get("north_net_flow")) - _fnum(value)) > 20 for value in north_values):
        flags.append("cross_source_north_flow_disagreement")
    return flags


def _apply_market_snapshot_cross_source_quality(selected: dict[str, Any], successful_rows: list[dict[str, Any]]) -> dict[str, Any]:
    flags = list(selected.get("quality_flags") or [])
    for flag in _market_snapshot_cross_source_flags(selected, successful_rows):
        if flag not in flags:
            flags.append(flag)
    selected["quality_flags"] = flags
    selected["quality_status"] = "ok" if not flags else "warning"
    return selected


def _persist_market_snapshot(normalized: dict[str, Any]) -> None:
    from db.connection import get_conn

    conn = get_conn()
    try:
        _ensure_market_snapshot_quality_columns(conn)
        conn.execute(
            """INSERT INTO market_snapshot
               (date, total_volume, total_volume_unit, total_limit_up, total_limit_down, limit_up_broken_rate,
                north_net_flow, source, source_tier, quality_status, quality_flags, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
               ON CONFLICT(date) DO UPDATE SET
                   total_volume=excluded.total_volume,
                   total_volume_unit=excluded.total_volume_unit,
                   total_limit_up=excluded.total_limit_up,
                   total_limit_down=excluded.total_limit_down,
                   limit_up_broken_rate=excluded.limit_up_broken_rate,
                   north_net_flow=excluded.north_net_flow,
                   source=excluded.source,
                   source_tier=excluded.source_tier,
                   quality_status=excluded.quality_status,
                   quality_flags=excluded.quality_flags,
                   updated_at=CURRENT_TIMESTAMP""",
            (
                normalized["date"],
                normalized["total_volume"],
                normalized["total_volume_unit"],
                normalized["total_limit_up"],
                normalized["total_limit_down"],
                normalized["limit_up_broken_rate"],
                normalized["north_net_flow"],
                normalized["source"],
                normalized["source_tier"],
                normalized["quality_status"],
                json.dumps(normalized["quality_flags"], ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _default_market_snapshot_fetchers() -> list[Any]:
    from data.fetchers.eastmoney_fetcher import EastMoneyFetcher

    # Keep the default refresh path lightweight enough for one-click updates.
    # Slower AkShare/Tushare full-market probes remain available through
    # diagnostics and explicit tests, but should not block daily UI refresh.
    return [EastMoneyFetcher()]


def refresh_market_snapshot(target_date: date | None = None, *, fetcher: Any | None = None) -> dict[str, Any]:
    """Fetch and persist today's market snapshot using primary/fallback sources."""

    if target_date is None:
        target_date = date.today()

    explicit_fetcher = fetcher is not None
    fetchers = [fetcher] if explicit_fetcher else _default_market_snapshot_fetchers()
    attempts: list[dict[str, Any]] = []
    successful_rows: list[dict[str, Any]] = []
    selected: dict[str, Any] | None = None
    last_error = ""
    for idx, candidate in enumerate(fetchers):
        name = _market_snapshot_fetcher_name(candidate)
        source_tier = _market_snapshot_source_tier(idx, explicit_fetcher=explicit_fetcher)
        try:
            normalized = _fetch_normalized_market_snapshot(candidate, target_date, source_tier=source_tier)
            successful_rows.append(normalized)
            attempts.append({"source": name, "source_tier": source_tier, "status": "success"})
            if selected is None:
                selected = normalized
        except Exception as exc:
            last_error = str(exc)
            attempts.append({"source": name, "source_tier": source_tier, "status": "failed", "error": last_error[:240]})

    if selected is not None:
        normalized = _apply_market_snapshot_cross_source_quality(selected, successful_rows)
        _persist_market_snapshot(normalized)
        result = {
            "status": "success",
            "table": "market_snapshot",
            "latest_date": normalized["date"],
            "rows_written": 1,
            "source": normalized["source"],
            "source_tier": normalized["source_tier"],
            "quality_status": normalized["quality_status"],
            "quality_detail": market_snapshot_quality_summary(normalized),
            "quality_flags": normalized["quality_flags"],
            "credibility_status": market_snapshot_credibility_status(normalized),
            "field_credibility": market_snapshot_field_credibility_rows(normalized),
            "attempts": attempts,
            "cross_source_count": len(successful_rows),
        }
        try:
            from core.market_source_history import record_market_source_log

            record_market_source_log("refresh", result, status="success")
        except Exception:
            pass
        return result

    error_text = (
        "market_snapshot refresh failed; existing snapshot was not overwritten; "
        + "; ".join(f"{item['source']}={item.get('error', item['status'])}" for item in attempts)
    )
    if not explicit_fetcher:
        cached = get_latest_market_snapshot()
        cached_date = _parse_date(cached.get("date"))
        if cached and cached_date and 0 <= (target_date - cached_date).days <= 4:
            cache_attempt = {
                "source": cached.get("source") or "market_snapshot_cache",
                "source_tier": "fallback_cached",
                "status": "success",
                "detail": f"used cached snapshot after live sources failed: {cached.get('date')}",
            }
            cached_flags = _market_snapshot_flags(cached)
            if "cached_fallback_source" not in cached_flags:
                cached_flags.append("cached_fallback_source")
            cached_for_quality = dict(cached)
            cached_for_quality["source_tier"] = "fallback_cached"
            cached_for_quality["quality_flags"] = cached_flags
            result = {
                "status": "success",
                "table": "market_snapshot",
                "latest_date": cached.get("date") or "",
                "rows_written": 0,
                "source": cached.get("source") or "market_snapshot_cache",
                "source_tier": "fallback_cached",
                "quality_status": "warning",
                "quality_detail": f"fallback_cached; {error_text[:220]}",
                "quality_flags": cached_flags,
                "credibility_status": market_snapshot_credibility_status(cached_for_quality),
                "field_credibility": market_snapshot_field_credibility_rows(cached_for_quality),
                "attempts": attempts + [cache_attempt],
            }
            try:
                from core.market_source_history import record_market_source_log

                record_market_source_log("refresh", result, status="success")
            except Exception:
                pass
            return result
    try:
        from core.market_source_history import record_market_source_log

        record_market_source_log("refresh", {"status": "failed", "attempts": attempts}, status="failed", error_text=error_text)
    except Exception:
        pass
    raise RuntimeError(error_text)

def refresh_sector_universe(run_date: date | None = None, *, fetchers: list[Any] | None = None) -> dict[str, Any]:
    """Refresh sector_daily and the canonical sector universe from all usable sources."""

    if run_date is None:
        run_date = date.today()
    ds = run_date.isoformat()
    attempts: list[dict[str, Any]] = []
    if fetchers is None:
        fetchers = []
        for cls_path in (
            ("data.fetchers.eastmoney_fetcher", "EastMoneyFetcher"),
            ("data.fetchers.akshare_fetcher", "AkshareFetcher"),
        ):
            try:
                module = __import__(cls_path[0], fromlist=[cls_path[1]])
                fetchers.append(getattr(module, cls_path[1])())
            except Exception as exc:
                attempts.append({"source": cls_path[1], "status": "unavailable", "error": str(exc)[:180]})

    from db.connection import get_conn
    from core.theme.sector_universe import ensure_sector_universe_schema, is_actionable_sector_name, upsert_sector_universe_from_alias_config, upsert_sector_universe_from_dataframe

    conn = get_conn()
    try:
        ensure_sector_universe_schema(conn)
        total_rows_written = 0
        total_universe_written = 0
        success_sources: list[str] = []
        for fetcher in fetchers:
            source_name = str(getattr(fetcher, "source_name", fetcher.__class__.__name__))
            if not hasattr(fetcher, "fetch_sector_snapshot"):
                attempts.append({"source": source_name, "status": "skipped", "error": "fetch_sector_snapshot not supported"})
                continue
            try:
                df = fetcher.fetch_sector_snapshot(run_date)
                if df is None or df.empty:
                    attempts.append({"source": source_name, "status": "empty"})
                    continue
                if "sector_name" in df.columns:
                    df = df[df["sector_name"].astype(str).apply(is_actionable_sector_name)].copy()
                if df.empty:
                    attempts.append({"source": source_name, "status": "empty_after_filter"})
                    continue
                rows_written = 0
                for _, row in df.iterrows():
                    sector_name = str(row.get("sector_name") or "").strip()
                    if not sector_name:
                        continue
                    sector_code = str(row.get("sector_code") or sector_name).strip()
                    sector_type = str(row.get("sector_type") or "concept").strip()
                    before = conn.total_changes
                    conn.execute(
                        """INSERT OR REPLACE INTO sector_daily
                           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio,
                            limit_up_count, leading_stock, leading_pct, capital_net_flow)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            ds,
                            sector_code,
                            sector_name,
                            sector_type,
                            _fnum(row.get("pct_change")),
                            _fnum(row.get("volume")),
                            _fnum(row.get("volume_ratio")),
                            _i(row.get("limit_up_count")),
                            str(row.get("leading_stock") or ""),
                            _fnum(row.get("leading_pct")),
                            _fnum(row.get("capital_net_flow")),
                        ),
                    )
                    rows_written += max(0, conn.total_changes - before)
                universe_written = upsert_sector_universe_from_dataframe(conn, df, seen_date=ds, source=source_name)
                conn.commit()
                total_rows_written += rows_written
                total_universe_written += universe_written
                success_sources.append(source_name)
                attempts.append({"source": source_name, "status": "success", "rows": int(len(df)), "rows_written": rows_written})
            except Exception as exc:
                attempts.append({"source": source_name, "status": "failed", "error": str(exc)[:220]})

        alias_universe_written = upsert_sector_universe_from_alias_config(conn, seen_date=ds)
        conn.commit()
        if total_rows_written > 0 or alias_universe_written > 0:
            return {
                "status": "success",
                "step": "sector_universe",
                "table": "sector_daily",
                "latest_date": ds,
                "rows_written": total_rows_written,
                "sector_universe_written": total_universe_written,
                "alias_sector_universe_written": alias_universe_written,
                "source": "+".join(success_sources) or "theme_sector_aliases",
                "quality_status": "ok" if total_rows_written > 0 else "warning",
                "attempts": attempts,
            }
        return {
            "status": "failed",
            "step": "sector_universe",
            "table": "sector_daily",
            "latest_date": "",
            "rows_written": 0,
            "sector_universe_written": 0,
            "alias_sector_universe_written": alias_universe_written,
            "source": "",
            "quality_status": "warning",
            "error": "no sector source returned usable rows",
            "attempts": attempts,
        }
    finally:
        conn.close()


def _build_update_steps(run_date: date) -> dict[str, StepCallable]:
    from core.scheduler.jobs import (
        commodity_price_update,
        daily_after_market_scan,
    )

    return {
        "ensure_runtime_schema": ensure_runtime_schema,
        "stock_basic": refresh_stock_basic,
        "market_snapshot": lambda: refresh_market_snapshot(run_date),
        "sector_universe": lambda: refresh_sector_universe(run_date),
        "news_flash": refresh_news_flash,
        "block_trade": refresh_block_trade,
        "daily_after_market_scan": lambda: daily_after_market_scan(run_date, refresh_market=False, refresh_governance=False, generate_llm=False),
        "daily_data_sync_deferred": enqueue_daily_data_sync_task,
        "commodity_price_update": commodity_price_update,
        "international_signal": refresh_international_signals,
        "stock_quality_gate_deferred": lambda: {
            "status": "skipped",
            "step": "stock_quality_gate_deferred",
            "quality_status": "deferred",
            "detail": "Skipped in one-click foreground update because it can run for several minutes; use the stock quality gate button/scheduler for deep repair.",
        },
    }


def _insert_run(conn: Any, run_id: str, run_date: date) -> None:
    ensure_data_update_run_tables(conn)
    conn.execute(
        """INSERT INTO data_update_run
           (run_id, run_date, status, started_at, summary_json, updated_at)
           VALUES (?,?,?,?,?,CURRENT_TIMESTAMP)""",
        (run_id, run_date.isoformat(), "running", _now_text(), "{}"),
    )
    conn.commit()


def _record_step(conn: Any, run_id: str, step_name: str, result: dict[str, Any]) -> None:
    conn.execute(
        """INSERT INTO data_update_step
           (run_id, step_name, status, started_at, completed_at, latest_date, rows_written,
            source, quality_status, error_text, result_json, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
           ON CONFLICT(run_id, step_name) DO UPDATE SET
               status=excluded.status,
               started_at=excluded.started_at,
               completed_at=excluded.completed_at,
               latest_date=excluded.latest_date,
               rows_written=excluded.rows_written,
               source=excluded.source,
               quality_status=excluded.quality_status,
               error_text=excluded.error_text,
               result_json=excluded.result_json,
               updated_at=CURRENT_TIMESTAMP""",
        (
            run_id,
            step_name,
            str(result.get("status") or "unknown"),
            result.get("started_at") or "",
            result.get("completed_at") or "",
            result.get("latest_date") or "",
            result.get("rows_written") if isinstance(result.get("rows_written"), int) else None,
            result.get("source") or "",
            result.get("quality_status") or "",
            result.get("error") or result.get("error_text") or "",
            json.dumps(result, ensure_ascii=False, default=str),
        ),
    )
    conn.commit()


def _finalize_run(conn: Any, run_id: str, status: str, failed_count: int, summary: dict[str, Any]) -> None:
    conn.execute(
        """UPDATE data_update_run
           SET status=?, completed_at=?, failed_count=?, summary_json=?, updated_at=CURRENT_TIMESTAMP
           WHERE run_id=?""",
        (status, _now_text(), failed_count, json.dumps(summary, ensure_ascii=False, default=str), run_id),
    )
    conn.commit()


def _mark_stale_running_update_runs(conn: Any, *, max_age_minutes: int = 10) -> int:
    cutoff = datetime.now() - timedelta(minutes=max(1, int(max_age_minutes)))
    rows = conn.execute(
        """SELECT run_id, started_at, updated_at, summary_json
           FROM data_update_run
           WHERE status='running'"""
    ).fetchall()
    interrupted = 0
    for row in rows:
        raw_ts = row["updated_at"] or row["started_at"]
        try:
            last_seen = datetime.fromisoformat(str(raw_ts).replace("Z", "").strip())
        except Exception:
            last_seen = cutoff - timedelta(seconds=1)
        if last_seen > cutoff:
            continue
        try:
            summary = json.loads(row["summary_json"] or "{}")
            if not isinstance(summary, dict):
                summary = {}
        except Exception:
            summary = {}
        summary.update({
            "interrupted_reason": "No step heartbeat or completion was recorded before the stale-running timeout.",
            "interrupted_at": _now_text(),
            "stale_after_minutes": max(1, int(max_age_minutes)),
        })
        conn.execute(
            """UPDATE data_update_run
               SET status='interrupted', completed_at=?, summary_json=?, updated_at=CURRENT_TIMESTAMP
               WHERE run_id=? AND status='running'""",
            (_now_text(), json.dumps(summary, ensure_ascii=False, default=str), row["run_id"]),
        )
        interrupted += 1
    if interrupted:
        conn.commit()
    return interrupted


def _run_step(name: str, fn: StepCallable) -> dict[str, Any]:
    started_at = _now_text()
    try:
        payload = fn()
        if isinstance(payload, dict):
            result = dict(payload)
        else:
            result = {"payload": payload}
        result.setdefault("status", "success")
        result.setdefault("step", name)
    except Exception as exc:
        result = {"step": name, "status": "failed", "error": str(exc)}
    result["started_at"] = started_at
    result["completed_at"] = _now_text()
    result.setdefault("step", name)
    return result


def _run_update_steps(run_date: date, step_names: list[str] | None = None) -> dict[str, Any]:
    from db.connection import get_conn
    from core.runtime_status import get_runtime_status

    available_steps = _build_update_steps(run_date)
    selected_names = step_names or list(available_steps.keys())
    run_id = uuid.uuid4().hex[:12]
    conn = get_conn()
    try:
        _insert_run(conn, run_id, run_date)
        results: list[dict[str, Any]] = []
        for name in selected_names:
            fn = available_steps.get(name)
            if fn is None:
                result = {"step": name, "status": "failed", "error": "unknown update step", "started_at": _now_text(), "completed_at": _now_text()}
            else:
                result = _run_step(name, fn)
            results.append(result)
            _record_step(conn, run_id, name, result)
        runtime = get_runtime_status()
        failed = [item for item in results if item.get("status") == "failed"]
        status = "failed" if failed else "success"
        summary = ((runtime.get("quality_panel") or {}).get("summary") or {})
        _finalize_run(conn, run_id, status, len(failed), summary)
    finally:
        conn.close()

    return {
        "run_id": run_id,
        "status": status,
        "run_date": run_date.isoformat(),
        "steps": results,
        "failed_count": len(failed),
        "runtime_summary": summary,
    }


def run_one_click_data_update(*, run_date: date | None = None) -> dict[str, Any]:
    """Run the user-facing manual refresh chain and persist step-level logs."""

    if run_date is None:
        run_date = date.today()
    return _run_update_steps(run_date)


def _enqueue_runtime_task(
    task_type: str,
    *,
    priority: int,
    params: dict[str, Any] | None = None,
    created_by: str = "system_management",
) -> dict[str, Any]:
    from db.connection import get_conn

    ensure_runtime_schema()
    task_id = uuid.uuid4().hex
    payload = {"source": created_by, "submitted_at": _now_text()}
    if params:
        payload.update(params)
    conn = get_conn()
    try:
        existing = conn.execute(
            """SELECT task_id, status FROM task_queue
               WHERE task_type=? AND status IN ('pending', 'running')
               ORDER BY created_at ASC, id ASC LIMIT 1""",
            (task_type,),
        ).fetchone()
        if existing:
            return {
                "status": "submitted",
                "step": f"{task_type}_deferred",
                "task_id": existing["task_id"],
                "task_type": task_type,
                "quality_status": "deferred",
                "source": "task_queue",
                "rows_written": 0,
                "detail": f"Reused existing {existing['status']} background task.",
            }
        conn.execute(
            """INSERT INTO task_queue
               (task_id, task_type, task_profile, priority, params, created_by)
               VALUES (?,?,?,?,?,?)""",
            (
                task_id,
                task_type,
                "IO_BATCH",
                int(priority),
                json.dumps(payload, ensure_ascii=False, default=str),
                created_by,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "status": "submitted",
        "step": f"{task_type}_deferred",
        "task_id": task_id,
        "task_type": task_type,
        "quality_status": "deferred",
        "source": "task_queue",
        "rows_written": 0,
        "detail": "Submitted to background worker.",
    }


def enqueue_daily_data_sync_task(*, priority: int = 3) -> dict[str, Any]:
    """Submit the heavy daily stock/financial data sync to task_queue."""

    return _enqueue_runtime_task("daily_data_sync", priority=priority)


def enqueue_stock_quality_gate_task(*, priority: int = 4) -> dict[str, Any]:
    """Submit the deep stock quality gate to task_queue for worker execution."""

    return _enqueue_runtime_task("stock_quality_gate", priority=priority)


def list_recent_task_queue(task_type: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
    from db.connection import get_conn

    ensure_runtime_schema()
    conn = get_conn()
    try:
        task_columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(task_queue)").fetchall()}
        if "result_json" not in task_columns:
            conn.execute("ALTER TABLE task_queue ADD COLUMN result_json TEXT DEFAULT '{}'")
            conn.commit()
        params: list[Any] = []
        sql = """SELECT task_id, task_type, status, priority, progress_pct, progress_message,
                        error_message, result_json, created_at, started_at, completed_at
                 FROM task_queue"""
        if task_type:
            sql += " WHERE task_type=?"
            params.append(task_type)
        sql += " ORDER BY COALESCE(created_at, started_at, completed_at) DESC LIMIT ?"
        params.append(int(limit))
        rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
        for row in rows:
            try:
                parsed = json.loads(row.get("result_json") or "{}")
                row["result_json"] = parsed if isinstance(parsed, dict) else {}
            except Exception:
                row["result_json"] = {}
        return rows
    finally:
        conn.close()


def retry_failed_task_queue(task_type: str | None = None) -> dict[str, Any]:
    """Requeue failed task records for a manual retry."""

    from db.connection import get_conn

    ensure_runtime_schema()
    conn = get_conn()
    try:
        params: list[Any] = []
        sql = """UPDATE task_queue
                 SET status='pending',
                     started_at=NULL,
                     completed_at=NULL,
                     worker_id=NULL,
                     progress_pct=0,
                     progress_message='Manual retry requested from system management.',
                     error_message=NULL,
                     retry_count=COALESCE(retry_count, 0) + 1
                 WHERE status='failed'"""
        if task_type:
            sql += " AND task_type=?"
            params.append(task_type)
        cur = conn.execute(sql, params)
        conn.commit()
        return {
            "status": "success",
            "task_type": task_type or "all",
            "requeued_count": int(cur.rowcount or 0),
        }
    finally:
        conn.close()


def recover_running_task_queue(task_type: str | None = None) -> dict[str, Any]:
    """Requeue tasks that are stuck in running state after a worker interruption."""

    from db.connection import get_conn

    ensure_runtime_schema()
    conn = get_conn()
    try:
        params: list[Any] = []
        sql = """UPDATE task_queue
                 SET status='pending',
                     started_at=NULL,
                     worker_id=NULL,
                     progress_pct=0,
                     progress_message='Recovered manually from running state; waiting to run again.'
                 WHERE status='running'"""
        if task_type:
            sql += " AND task_type=?"
            params.append(task_type)
        cur = conn.execute(sql, params)
        conn.commit()
        return {
            "status": "success",
            "task_type": task_type or "all",
            "recovered_count": int(cur.rowcount or 0),
        }
    finally:
        conn.close()


def archive_skipped_task_queue(task_type: str | None = None) -> dict[str, Any]:
    """Archive skipped task queue records without touching active or completed tasks."""

    from db.connection import get_conn

    ensure_runtime_schema()
    conn = get_conn()
    try:
        params: list[Any] = []
        sql = """UPDATE task_queue
                 SET status='archived',
                     completed_at=COALESCE(completed_at, CURRENT_TIMESTAMP),
                     progress_message='Archived skipped task from system management maintenance.'
                 WHERE status='skipped'"""
        if task_type:
            sql += " AND task_type=?"
            params.append(task_type)
        cur = conn.execute(sql, params)
        conn.commit()
        return {
            "status": "success",
            "task_type": task_type or "all",
            "archived_count": int(cur.rowcount or 0),
        }
    finally:
        conn.close()


def list_data_update_runs(limit: int = 10) -> list[dict[str, Any]]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        ensure_data_update_run_tables(conn)
        _mark_stale_running_update_runs(conn)
        rows = conn.execute(
            """SELECT run_id, run_date, status, started_at, completed_at, failed_count, summary_json, updated_at
               FROM data_update_run
               ORDER BY started_at DESC, id DESC
               LIMIT ?""",
            (int(limit),),
        ).fetchall()
        result = [dict(row) for row in rows]
        for item in result:
            steps = conn.execute(
                """SELECT step_name, status, started_at, completed_at, latest_date, rows_written,
                          source, quality_status, error_text, result_json
                   FROM data_update_step
                   WHERE run_id=?
                   ORDER BY id ASC""",
                (item["run_id"],),
            ).fetchall()
            item["steps"] = [dict(row) for row in steps]
        return result
    finally:
        conn.close()


def retry_failed_data_update_steps(run_id: str) -> dict[str, Any]:
    from db.connection import get_conn

    conn = get_conn()
    try:
        ensure_data_update_run_tables(conn)
        run_row = conn.execute("SELECT run_date FROM data_update_run WHERE run_id=?", (run_id,)).fetchone()
        if not run_row:
            raise ValueError(f"data update run not found: {run_id}")
        failed_rows = conn.execute(
            "SELECT step_name FROM data_update_step WHERE run_id=? AND status='failed' ORDER BY id ASC",
            (run_id,),
        ).fetchall()
    finally:
        conn.close()

    step_names = [str(row[0]) for row in failed_rows]
    if not step_names:
        return {"status": "success", "run_date": str(run_row[0]), "steps": [], "failed_count": 0, "message": "no failed steps"}
    return _run_update_steps(date.fromisoformat(str(run_row[0])[:10]), step_names=step_names)

