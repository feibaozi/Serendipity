"""Auditable one-day incremental refresh for the market universe.

The daily flow coordinates the facts needed by a new market day without
changing the historical backfill contract.  Each stage keeps its own result so
that a partial update can be retried without presenting an apparently healthy
day to downstream backtests.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.data_history.stock_basic import upsert_stock_basic_records
from app.data_history.stock_daily import STOCK_DAILY_MARKET_SOURCES
from app.data_history.trade_calendar import (
    get_open_trade_dates,
    list_trade_calendar_records,
    refresh_trade_calendar,
)
from app.data_sources.tushare_quant import query_quant_df, quant_records
from app.db.connection import get_conn, init_db
from app.market_universe.price_backfill import materialize_daily_price_snapshot
from app.market_universe.service import refresh_stock_master, _state_quality
from app.market_universe.state_backfill_jobs import (
    create_state_backfill_job,
    execute_state_backfill_job,
    get_state_backfill_job,
)
from app.market_universe.state_backfill import (
    SOURCE_ID, _default_reader, _date_or_none, _is_explicit_intraday_suspension, _ts_code,
)
from app.market_universe.state import get_preferred_stock_master_history_map


JOB_STATUSES = {"queued", "running", "partial", "succeeded", "failed", "skipped_no_trade"}
TERMINAL_STATUSES = {"partial", "succeeded", "failed", "skipped_no_trade"}
DEFAULT_RULE_IDS = ["BACKTEST_A"]
DAILY_FIELDS = "ts_code,trade_date,open,high,low,pre_close,close,pct_chg,vol,amount"
MAX_TARGETED_DAILY_READS = 20
# FastAPI BackgroundTasks should start immediately after the response. A queued
# job older than this window is therefore an orphan left by a process restart or
# worker interruption, rather than a legitimately waiting job.
STALE_QUEUED_JOB_SECONDS = 10 * 60


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _parse_date(value: Any, *, field_name: str) -> str:
    raw = str(value or "").strip().replace("/", "-")
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be YYYY-MM-DD") from exc


def _parse_utc_timestamp(value: Any) -> datetime | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["rule_ids"] = _json_load(payload.pop("rule_ids_json", "[]"), [])
    payload["summary"] = _json_load(payload.pop("summary_json", "{}"), {})
    for field in (
        "dry_run",
        "refresh_trade_calendar",
        "refresh_stock_basic",
        "materialize_prices",
        "rebuild_snapshots",
    ):
        payload[field] = bool(payload.get(field))
    return payload


def _update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments: list[str] = []
    values: list[Any] = []
    for key, value in fields.items():
        if key == "summary_json" and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{key}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_universe_daily_update_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def recover_stale_queued_jobs(
    *,
    max_age_seconds: int = STALE_QUEUED_JOB_SECONDS,
) -> list[str]:
    """Close queued jobs orphaned by a process restart.

    A queued row is only recoverable when it has never acquired a start time.
    Running jobs are deliberately left untouched because a real source request
    can take longer than the queue hand-off window.
    """

    init_db()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(1, int(max_age_seconds)))
    recovered_at = _utc_now()
    recovered: list[str] = []
    conn = get_conn()
    try:
        # A queued job can legitimately be waiting behind a running member of
        # the same retry batch. Only recover queued rows when no worker is
        # currently active; this still cleans up process-restart orphans.
        running = conn.execute(
            "SELECT 1 FROM market_universe_daily_update_job_v2 "
            "WHERE status='running' LIMIT 1"
        ).fetchone()
        if running is not None:
            return recovered
        rows = conn.execute(
            """
            SELECT job_id, requested_at, summary_json
            FROM market_universe_daily_update_job_v2
            WHERE status='queued' AND started_at IS NULL
            """
        ).fetchall()
        for row in rows:
            requested_at = _parse_utc_timestamp(row[1])
            if requested_at is None or requested_at >= cutoff:
                continue
            summary = _json_load(row[2], {})
            summary["quality_status"] = "failed"
            summary["recovery"] = {
                "reason": "stale_queued_job",
                "recovered_at": recovered_at,
                "max_age_seconds": int(max_age_seconds),
            }
            conn.execute(
                """
                UPDATE market_universe_daily_update_job_v2
                SET status='failed', finished_at=?, summary_json=?, error_message=?
                WHERE job_id=? AND status='queued' AND started_at IS NULL
                """,
                (
                    recovered_at,
                    json.dumps(summary, ensure_ascii=False),
                    "任务在进入执行器前中断，已自动回收，可点击重试",
                    str(row[0]),
                ),
            )
            if conn.execute("SELECT changes()").fetchone()[0]:
                recovered.append(str(row[0]))
        conn.commit()
    finally:
        conn.close()
    return recovered


def _calendar_rows(as_of_date: str, market: str) -> list[dict[str, Any]]:
    calendar_market = "CN_A_SHARE" if market == "A_SHARE" else market
    return list_trade_calendar_records(
        start_date=as_of_date,
        end_date=as_of_date,
        market=calendar_market,
        open_only=False,
        limit=100,
    )


def _resolve_as_of_date(
    requested: str | None,
    *,
    market: str,
    refresh_calendar: bool,
) -> tuple[str | None, dict[str, Any]]:
    """Resolve a date without guessing when the calendar is unavailable."""

    target = _parse_date(requested, field_name="as_of_date") if requested else None
    if target is None:
        target = datetime.now().date().isoformat()

    rows = _calendar_rows(target, market)
    refresh_result: dict[str, Any] | None = None
    if not rows and refresh_calendar:
        calendar_market = "CN_A_SHARE" if market == "A_SHARE" else market
        refresh_result = refresh_trade_calendar(
            start_date=target,
            end_date=target,
            market=calendar_market,
        )
        rows = _calendar_rows(target, market)

    if not rows:
        return None, {
            "calendar_status": "unavailable",
            "calendar_refresh": refresh_result,
        }
    if not any(int(row.get("is_open") or 0) == 1 for row in rows):
        return None, {
            "calendar_status": "closed",
            "calendar_date": target,
            "calendar_rows": len(rows),
            "calendar_refresh": refresh_result,
        }
    return target, {
        "calendar_status": "open",
        "calendar_date": target,
        "calendar_rows": len(rows),
        "calendar_refresh": refresh_result,
    }


def create_daily_update_job(
    *,
    as_of_date: str | None = None,
    market: str = "A_SHARE",
    rule_ids: list[str] | None = None,
    rule_version: str | None = None,
    dry_run: bool = True,
    refresh_calendar: bool = True,
    refresh_basic: bool = True,
    materialize_prices: bool = True,
    rebuild_snapshots: bool = True,
    allow_queue: bool = False,
) -> dict[str, Any]:
    """Create a local-only daily task; external sources are read on execute."""

    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    normalized_date = _parse_date(as_of_date, field_name="as_of_date") if as_of_date else None
    normalized_rules = list(dict.fromkeys(str(item).strip() for item in (rule_ids or DEFAULT_RULE_IDS) if str(item).strip()))
    if not normalized_rules:
        raise ValueError("rule_ids must contain at least one rule")

    init_db()
    recover_stale_queued_jobs()
    job_id = str(uuid.uuid4())
    summary = {
        "job_type": "market_universe_daily_update",
        "stages": {},
        "target_resolution": {"requested_as_of_date": normalized_date},
        "quality_status": "queued",
    }
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if allow_queue:
            active = conn.execute(
                "SELECT job_id FROM market_universe_daily_update_job_v2 "
                "WHERE market=? AND as_of_date=? AND status IN ('queued', 'running') LIMIT 1",
                (effective_market, normalized_date),
            ).fetchone()
        else:
            active = conn.execute(
                "SELECT job_id FROM market_universe_daily_update_job_v2 "
                "WHERE market=? AND status IN ('queued', 'running') LIMIT 1",
                (effective_market,),
            ).fetchone()
        if active is not None:
            raise ValueError(f"Another daily universe update is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_universe_daily_update_job_v2
                (job_id, status, requested_at, market, as_of_date,
                 rule_ids_json, rule_version, dry_run, refresh_trade_calendar,
                 refresh_stock_basic, materialize_prices, rebuild_snapshots,
                 summary_json)
            VALUES (?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                _utc_now(),
                effective_market,
                normalized_date,
                json.dumps(normalized_rules, ensure_ascii=False),
                rule_version,
                int(bool(dry_run)),
                int(bool(refresh_calendar)),
                int(bool(refresh_basic)),
                int(bool(materialize_prices)),
                int(bool(rebuild_snapshots)),
                json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    job = get_daily_update_job(job_id)
    if job is None:
        raise RuntimeError("Created daily universe update cannot be loaded")
    return job


def get_daily_update_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_daily_update_job_v2 WHERE job_id=?",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_daily_update_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    recover_stale_queued_jobs()
    safe_limit = max(1, min(int(limit), 100))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM market_universe_daily_update_job_v2 "
            "ORDER BY requested_at DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]


def _refresh_basic(*, source_run_id: str) -> dict[str, Any]:
    records = []
    for status in ("L", "D", "P"):
        frame = query_quant_df(
            "stock_basic", params={"list_status": status},
            fields="ts_code,symbol,name,area,industry,market,exchange,list_status,list_date,delist_date",
            identity_fields=("ts_code",),
        )
        batch = quant_records(frame)
        if any(row.get("list_status") != status for row in batch):
            raise ValueError("stock_basic returned a different listing status")
        if status == "L" and not batch:
            raise ValueError("stock_basic returned an empty listed universe")
        records.extend(batch)
    if not records:
        raise RuntimeError("stock_basic source returned no records")
    if len({row["ts_code"] for row in records}) != len(records):
        raise ValueError("stock_basic returned conflicting listing states")
    batches = {}
    for row in records:
        receipt = row.get('_source', {})
        key = (receipt.get('source_id', 'tushare/stock_basic'), receipt.get('transport', 'market_quant_v1'))
        batches.setdefault(key, []).append(row)
    writes = [upsert_stock_basic_records(batch, source_id=source_id, quality_status='passed',
        data_version=version) for (source_id, version), batch in batches.items()]
    source_ids = sorted({key[0] for key in batches})
    source_id = source_ids[0] if len(source_ids) == 1 else 'tushare/stock_basic'
    write_result = {'source_ids': source_ids, 'written_count': sum(item['written_count'] for item in writes),
                    'skipped_count': sum(item['skipped_count'] for item in writes)}
    master_result = refresh_stock_master(source_run_id=source_run_id)
    return {
        "status": "succeeded",
        "source_id": source_id,
        "source_ids": source_ids,
        "source_row_count": len(records),
        "quality_flags": [],
        "write": write_result,
        "master_refresh": master_result,
    }


def _reconcile_daily_rows(rows, *, target, market, reader):
    """Review a small residual gap without turning an outage into a stock scan."""
    compact = target.replace("-", "")
    observed = date.fromisoformat(target)
    codes = [str(row.get("ts_code") or "") for row in rows]
    if not rows or len(set(codes)) != len(codes) or any(
        not row.get("ts_code") or str(row.get("trade_date") or "").replace("-", "") != compact
        for row in rows
    ):
        raise ValueError("daily bulk response is empty, duplicated or outside target date")
    suspensions = reader(
        "suspend_d", {"start_date": compact, "end_date": compact},
        "ts_code,trade_date,suspend_timing,suspend_type",
    )
    events = {}
    for event in suspensions:
        if str(event.get("trade_date") or "").replace("-", "") == compact:
            events.setdefault(event.get("ts_code"), []).append(event)
    conn = get_conn()
    try:
        masters = [dict(row) for row in conn.execute(
            "SELECT * FROM stock_master_v2 WHERE market=? ORDER BY stock_code", (market,)
        )]
    finally:
        conn.close()
    pending = []
    halted = []
    outside = []
    for master in masters:
        code = _ts_code(master)
        if code in codes:
            continue
        listed = _date_or_none(master.get("list_date"))
        delisted = _date_or_none(master.get("delist_date"))
        if (listed and listed > observed) or (delisted and delisted < observed):
            outside.append(code)
            continue
        items = events.get(code, [])
        if items and all(
            item.get("suspend_type") == "S"
            and not _is_explicit_intraday_suspension(item.get("suspend_timing"))
            for item in items
        ):
            halted.append(code)
            continue
        pending.append(code)
    report = {"requested": [], "recovered": [], "unresolved": [], "errors": [],
              "not_applicable": outside, "suspended": halted, "deferred": []}
    result = list(rows)
    for code in pending[:MAX_TARGETED_DAILY_READS]:
        report["requested"].append(code)
        try:
            extra = _default_reader("daily", {"ts_code": code, "trade_date": compact}, DAILY_FIELDS)
            if len(extra) > 1 or any(
                row.get("ts_code") != code
                or str(row.get("trade_date") or "").replace("-", "") != compact
                for row in extra
            ):
                raise ValueError("targeted daily returned wrong identity/date or duplicate rows")
            if extra:
                result.extend(extra)
                report["recovered"].append(code)
            else:
                report["unresolved"].append(code)
        except Exception as exc:
            report["unresolved"].append(code)
            report["errors"].append({"ts_code": code, "kind": getattr(exc, "kind", type(exc).__name__),
                                     "retry_after": getattr(exc, "retry_after", None)})
            # A channel failure is not a reason to repeat it against every stock.
            break
    report["deferred"] = pending[len(report["requested"]):]
    return result, report


def _state_result_summary(state_job: dict[str, Any]) -> dict[str, Any]:
    summary = state_job.get("summary") or {}
    date_results = list(summary.get("date_results") or [])
    snapshots: list[dict[str, Any]] = []
    for item in date_results:
        snapshots.extend(item.get("snapshots") or [])
    snapshot_id = next(
        (
            str(item.get("snapshot_id"))
            for item in snapshots
            if item.get("snapshot_id") and str(item.get("rule_id") or "") == "BACKTEST_A"
        ),
        None,
    )
    return {
        "job_id": state_job.get("job_id"),
        "status": state_job.get("status"),
        "quality_status": summary.get("overall_quality_status") or (
            "verified" if int(state_job.get("strict_date_count") or 0) else "partial"
        ),
        "strict_date_count": state_job.get("strict_date_count", 0),
        "partial_date_count": state_job.get("partial_date_count", 0),
        "failed_date_count": state_job.get("failed_date_count", 0),
        "snapshot_id": snapshot_id,
        "snapshots": snapshots,
        "failed_dates": summary.get("failed_dates") or [],
    }


def execute_daily_update_job(job_id: str) -> dict[str, Any]:
    init_db()
    job = get_daily_update_job(job_id)
    if job is None:
        raise ValueError(f"Unknown daily universe update: {job_id}")
    if job["status"] == "running":
        raise ValueError(f"Daily universe update is already running: {job_id}")
    if job["status"] == "succeeded":
        return job

    source_run_id = f"daily-universe-update:{job_id}"
    summary = dict(job.get("summary") or {})
    _update_job(
        job_id,
        status="running",
        started_at=job.get("started_at") or _utc_now(),
        finished_at=None,
        error_message=None,
    )
    try:
        target, calendar_result = _resolve_as_of_date(
            job.get("as_of_date"),
            market=str(job.get("market") or "A_SHARE"),
            refresh_calendar=job.get("refresh_trade_calendar", True),
        )
        summary["target_resolution"] = calendar_result
        if target is None:
            status = "skipped_no_trade" if calendar_result.get("calendar_status") == "closed" else "failed"
            summary["quality_status"] = "not_run"
            _update_job(
                job_id,
                status=status,
                finished_at=_utc_now(),
                summary_json=summary,
                error_message=None if status == "skipped_no_trade" else "trade calendar unavailable",
            )
            return get_daily_update_job(job_id) or {}
        _update_job(job_id, as_of_date=target, summary_json=summary)

        if job.get("refresh_stock_basic", True):
            summary["stages"]["stock_basic"] = (
                {"status": "dry_run_skipped"}
                if job.get("dry_run")
                else _refresh_basic(source_run_id=source_run_id)
            )

        source_cache = {}
        source_failures = {}
        def day_reader(endpoint, params, fields):
            # Names are display labels; daily state validation uses security identity.
            if endpoint == "namechange":
                return []
            key = json.dumps([endpoint, params, fields], sort_keys=True)
            if endpoint == "daily" and not params.get("ts_code"):
                key = "daily:" + target
            if key in source_failures:
                raise source_failures[key]
            if key not in source_cache:
                requested_fields = DAILY_FIELDS if endpoint == "daily" else fields
                try:
                    rows = _default_reader(endpoint, params, requested_fields)
                    if endpoint == "daily" and not params.get("ts_code"):
                        rows, report = _reconcile_daily_rows(
                            rows, target=target, market=job.get("market") or "A_SHARE", reader=day_reader,
                        )
                        summary["stages"]["daily_gap_review"] = report
                except Exception as exc:
                    source_failures[key] = exc
                    raise
                source_cache[key] = rows
            return source_cache[key]

        state_job = create_state_backfill_job(
            as_of_dates=[target],
            rule_ids=list(job.get("rule_ids") or DEFAULT_RULE_IDS),
            rule_version=job.get("rule_version"),
            market=str(job.get("market") or "A_SHARE"),
            max_dates=1,
            dry_run=bool(job.get("dry_run")),
            rebuild_snapshots=bool(job.get("rebuild_snapshots")),
            history_window_start=target,
            history_window_end=target,
            source_run_id=source_run_id,
        )
        state_result = execute_state_backfill_job(state_job["job_id"], reader=day_reader)
        state_summary = _state_result_summary(state_result)
        summary["stages"]["history_state"] = state_summary
        _update_job(job_id, state_job_id=state_result.get("job_id"), summary_json=summary)

        snapshot_id = state_summary.get("snapshot_id")
        price_result: dict[str, Any] | None = None
        if job.get("materialize_prices", True):
            price_result = materialize_daily_price_snapshot(
                as_of_date=target,
                universe_snapshot_id=snapshot_id,
                write=not bool(job.get("dry_run")),
                reader=day_reader,
            )
            summary["stages"]["daily_price"] = price_result
        if snapshot_id:
            _update_job(job_id, snapshot_id=snapshot_id)

        state_failed = int(state_result.get("failed_date_count") or 0) > 0
        state_partial = state_summary.get("quality_status") != "verified"
        price_failed = bool(price_result and price_result.get("source_error"))
        price_partial = bool(price_result and price_result.get("quality_status") != "passed")
        if state_failed or price_failed:
            final_status = "failed" if not state_result.get("success_date_count") else "partial"
        elif state_partial or price_partial:
            final_status = "partial"
        else:
            final_status = "succeeded"
        summary["quality_status"] = "verified" if final_status == "succeeded" else "partial"
        summary["target_date"] = target
        _update_job(
            job_id,
            status=final_status,
            finished_at=_utc_now(),
            summary_json=summary,
            error_message=None,
        )
    except Exception as exc:
        summary["quality_status"] = "failed"
        summary["error_type"] = exc.__class__.__name__
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            summary_json=summary,
            error_message=f"{exc.__class__.__name__}: {exc}",
        )
    return get_daily_update_job(job_id) or {}


def resume_daily_update_job(job_id: str) -> dict[str, Any]:
    return execute_daily_update_job(job_id)


def _latest_local_open_date(market: str) -> str | None:
    calendar_market = "CN_A_SHARE" if market == "A_SHARE" else market
    rows = list_trade_calendar_records(
        market=calendar_market,
        open_only=True,
        limit=10000,
    )
    today = date.today().isoformat()
    dates = [str(row.get("trade_date")) for row in rows if str(row.get("trade_date") or "") <= today]
    return max(dates) if dates else None


def get_daily_update_quality(
    *,
    as_of_date: str | None = None,
    market: str = "A_SHARE",
) -> dict[str, Any]:
    """Return a read-only quality report for one local open date."""

    effective_market = str(market or "A_SHARE").strip() or "A_SHARE"
    target = _parse_date(as_of_date, field_name="as_of_date") if as_of_date else _latest_local_open_date(effective_market)
    if not target:
        return {
            "market": effective_market,
            "as_of_date": None,
            "quality_status": "blocked",
            "strict_ready": False,
            "blocking_reasons": ["trade_calendar_unavailable"],
        }

    init_db()
    conn = get_conn()
    try:
        expected = int(
            conn.execute(
                "SELECT COUNT(*) FROM stock_master_v2 WHERE market=?",
                (effective_market,),
            ).fetchone()[0]
            or 0
        )
        master_codes = [row["stock_code"] for row in conn.execute(
            "SELECT stock_code FROM stock_master_v2 WHERE market=?", (effective_market,)
        )]
        snapshot = conn.execute(
            """
            SELECT snapshot_id, status, state_quality_status,
                   state_observed_count, state_missing_count, state_degraded_count,
                   built_at
            FROM market_universe_snapshot_v2
            WHERE rule_id='BACKTEST_A' AND market=? AND as_of_date=?
            ORDER BY built_at DESC LIMIT 1
            """,
            (effective_market, target),
        ).fetchone()
        # The price materializer measures coverage against the tradable
        # members of the snapshot. Keep the read-only quality report on the
        # same scope; a BACKTEST_A snapshot can include suspended/listed
        # members that do not have a same-day quote by design.
        if snapshot:
            price_scope_count = int(
                conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM market_universe_member_v2
                    WHERE snapshot_id=? AND is_included=1 AND is_tradable=1
                    """,
                    (snapshot["snapshot_id"],),
                ).fetchone()[0]
                or 0
            )
            price_sources = ','.join('?' for _ in STOCK_DAILY_MARKET_SOURCES)
            price_rows = conn.execute(
                f"""
                SELECT COUNT(DISTINCT d.stock_code) AS stock_count,
                       COUNT(DISTINCT d.stock_code) - COUNT(DISTINCT CASE WHEN d.close IS NOT NULL THEN d.stock_code END) AS missing_close_count,
                       MAX(d.fetched_at) AS latest_fetched_at
                FROM stock_daily_v2 d
                JOIN market_universe_member_v2 m
                  ON m.snapshot_id=?
                 AND m.stock_code=d.stock_code
                 AND m.is_included=1
                 AND m.is_tradable=1
                WHERE d.trade_date=? AND d.source_id IN ({price_sources})
                """,
                (snapshot["snapshot_id"], target, *STOCK_DAILY_MARKET_SOURCES),
            ).fetchone()
        else:
            price_scope_count = 0
            price_sources = ','.join('?' for _ in STOCK_DAILY_MARKET_SOURCES)
            price_rows = conn.execute(
                f"""
                SELECT COUNT(DISTINCT stock_code) AS stock_count,
                       COUNT(DISTINCT stock_code) - COUNT(DISTINCT CASE WHEN close IS NOT NULL THEN stock_code END) AS missing_close_count,
                       MAX(fetched_at) AS latest_fetched_at
                FROM stock_daily_v2
                WHERE trade_date=? AND source_id IN ({price_sources})
                """,
                (target, *STOCK_DAILY_MARKET_SOURCES),
            ).fetchone()
        latest_job = conn.execute(
            "SELECT job_id, status, dry_run, summary_json, error_message "
            "FROM market_universe_daily_update_job_v2 "
            "WHERE market=? AND as_of_date=? ORDER BY requested_at DESC LIMIT 1",
            (effective_market, target),
        ).fetchone()
    finally:
        conn.close()

    preferred_states = list(get_preferred_stock_master_history_map(master_codes, target).values())
    state_row_count = len(preferred_states)
    verified_count = sum(_state_quality(row, as_of=date.fromisoformat(target)) == "verified" for row in preferred_states)
    partial_count = state_row_count - verified_count
    price_stock_count = int(price_rows["stock_count"] or 0)
    expected_price_count = price_scope_count if snapshot else expected
    blocking_reasons: list[str] = []
    if expected <= 0:
        blocking_reasons.append("stock_master_empty")
    if state_row_count == 0:
        blocking_reasons.append("history_state_missing")
    elif verified_count < expected:
        blocking_reasons.append("history_state_not_strict")
    if not snapshot:
        blocking_reasons.append("universe_snapshot_missing")
    if price_stock_count == 0:
        blocking_reasons.append("daily_price_missing")
    elif expected_price_count and price_stock_count < expected_price_count:
        blocking_reasons.append("daily_price_scope_incomplete")
    if int(price_rows["missing_close_count"] or 0) > 0:
        blocking_reasons.append("daily_price_close_missing")

    strict_ready = not blocking_reasons
    return {
        "market": effective_market,
        "as_of_date": target,
        "quality_status": "passed" if strict_ready else "partial",
        "strict_ready": strict_ready,
        "blocking_reasons": blocking_reasons,
        "stock_master_count": expected,
        "history_state": {
            "row_count": state_row_count,
            "verified_count": verified_count,
            "partial_count": partial_count,
            "coverage_pct": round(verified_count / expected * 100, 2) if expected else None,
            "latest_fetched_at": max((row.get("fetched_at") or "" for row in preferred_states), default=None),
        },
        "universe_snapshot": dict(snapshot) if snapshot else None,
        "daily_price": {
            "stock_count": price_stock_count,
            "expected_stock_count": expected_price_count,
            "missing_stock_count": max(0, expected_price_count - price_stock_count),
            "coverage_pct": round(price_stock_count / expected_price_count * 100, 2) if expected_price_count else None,
            "missing_close_count": int(price_rows["missing_close_count"] or 0),
            "latest_fetched_at": price_rows["latest_fetched_at"],
        },
        "latest_job": dict(latest_job) if latest_job else None,
    }
