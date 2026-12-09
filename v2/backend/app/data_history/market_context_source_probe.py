from __future__ import annotations

import json
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable

from app.data_history.sector_daily import list_sector_daily_records
from app.data_history.market_breadth import derive_market_breadth_from_stock_daily
from app.data_history.trade_calendar import get_open_trade_dates
from app.data_sources.router import normalize_stock_code
from app.data_sources import published_daily
from app.data_sources.tushare_client import query_tushare_df, redact_tushare_error
from app.db.connection import get_conn, init_db


JOB_TYPE = "market_context_source_probe"
ACTIVE_STATUSES = {"queued", "running"}
TERMINAL_STATUSES = {"succeeded", "partial", "failed"}
MAX_DATES = 31
MAX_SYMBOLS = 10
MAX_SECTORS = 3
STALE_AFTER_SECONDS = 15 * 60
# A provider may block inside an SDK/network call without raising. Keep the
# whole read-only probe moving even when one candidate source is unavailable.
SOURCE_HANDLER_TIMEOUT_SECONDS = 45

PROBE_CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "candidate_id": "tushare/limit_list_d",
        "category": "broken_board",
        "provider": "tushare",
        "endpoint": "limit_list_d",
        "label": "Tushare 每日涨跌停/炸板列表",
        "required_fields": ["trade_date", "limit"],
    },
    {
        "candidate_id": "akshare_eastmoney/stock_zt_pool_zbgc_em",
        "category": "broken_board",
        "provider": "akshare_eastmoney",
        "endpoint": "stock_zt_pool_zbgc_em",
        "label": "AkShare 东方财富历史炸板池",
        "required_fields": ["date", "stock_code", "stock_name"],
    },
    {
        "candidate_id": "derived/stock_daily_v2",
        "category": "market_breadth",
        "provider": "v2",
        "endpoint": "stock_daily_v2_aggregate",
        "label": "V2 个股日线聚合市场宽度",
        "required_fields": [
            "trade_date",
            "amount",
            "up_count",
            "down_count",
            "limit_up_count",
            "limit_down_count",
            "total_stock_count",
        ],
    },
    {
        "candidate_id": "akshare_eastmoney/stock_board_concept_hist_em",
        "category": "sector_daily",
        "provider": "akshare_eastmoney",
        "endpoint": "stock_board_concept_hist_em",
        "label": "AkShare 东方财富概念板块历史",
        "required_fields": ["date", "pct_change", "amount"],
    },
    {
        "candidate_id": "akshare_eastmoney/stock_board_industry_hist_em",
        "category": "sector_daily",
        "provider": "akshare_eastmoney",
        "endpoint": "stock_board_industry_hist_em",
        "label": "AkShare 东方财富行业板块历史",
        "required_fields": ["date", "pct_change", "amount"],
    },
    {
        "candidate_id": "tushare/ths_daily",
        "category": "sector_daily",
        "provider": "tushare",
        "endpoint": "ths_daily",
        "label": "Tushare 同花顺板块指数历史",
        "required_fields": ["ts_code", "trade_date", "pct_change"],
    },
    {
        "candidate_id": "tushare/daily",
        "category": "watch_quotes",
        "provider": "tushare",
        "endpoint": "daily",
        "label": "Tushare 个股日线",
        "required_fields": ["ts_code", "trade_date", "open", "close"],
    },
    {
        "candidate_id": "akshare_eastmoney/stock_zh_a_hist",
        "category": "watch_quotes",
        "provider": "akshare_eastmoney",
        "endpoint": "stock_zh_a_hist",
        "label": "AkShare 东方财富个股历史",
        "required_fields": ["date", "open", "close"],
    },
)

_CANDIDATES_BY_ID = {item["candidate_id"]: item for item in PROBE_CANDIDATES}
_DATE_ALIASES = ("trade_date", "date", "日期", "交易日期", "时间")
_CODE_ALIASES = ("ts_code", "stock_code", "代码", "股票代码", "symbol")
_OPEN_ALIASES = ("open", "开盘", "开盘价")
_CLOSE_ALIASES = ("close", "收盘", "收盘价")
_PCT_ALIASES = ("pct_change", "pct_chg", "涨跌幅", "涨幅")
_AMOUNT_ALIASES = ("amount", "成交额", "成交金额")


def available_probe_candidates() -> list[dict[str, Any]]:
    return [dict(item) for item in PROBE_CANDIDATES]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback


def _is_stale(value: str | None) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return False
    try:
        started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - started.astimezone(timezone.utc)).total_seconds() > STALE_AFTER_SECONDS
    except ValueError:
        return False


def recover_stale_market_context_source_probe_jobs() -> int:
    """Release probe locks left by a process restart or worker failure."""

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT job_id, status, started_at, requested_at
            FROM market_context_source_probe_job_v2
            WHERE status IN ('queued', 'running')
            """
        ).fetchall()
        stale_ids = [
            str(row["job_id"])
            for row in rows
            if _is_stale(row["started_at"] or row["requested_at"])
        ]
        if stale_ids:
            conn.executemany(
                """
                UPDATE market_context_source_probe_job_v2
                SET status='failed', finished_at=?, active_candidate_id=NULL,
                    active_candidate_label=NULL, error_message=?
                WHERE job_id=? AND status IN ('queued', 'running')
                """,
                [
                    (
                        _utc_now(),
                        "source probe became stale; no fact table was written, retry requires explicit user action",
                        job_id,
                    )
                    for job_id in stale_ids
                ],
            )
            conn.commit()
        return len(stale_ids)
    finally:
        conn.close()


def _row_to_job(row: Any) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    for field in ("candidate_ids", "symbols", "sector_names"):
        payload[field] = _json_load(payload.pop(f"{field}_json", "[]"), [])
    summary = _json_load(payload.pop("summary_json", "{}"), {})
    if isinstance(summary, dict):
        results = summary.get("results")
        requested_dates = summary.get("requested_dates")
        if isinstance(results, list) and isinstance(requested_dates, list):
            # Rebuild the derived report on read so jobs created before the
            # single-source policy rollout also expose the current semantics.
            summary = dict(summary)
            summary["cross_source_report"] = _build_cross_source_report(
                results,
                [str(item) for item in requested_dates],
            )
    payload["summary"] = summary
    return payload


def _update_job(job_id: str, **changes: Any) -> None:
    if not changes:
        return
    assignments: list[str] = []
    values: list[Any] = []
    json_fields = {"candidate_ids", "symbols", "sector_names", "summary"}
    for key, value in changes.items():
        column = f"{key}_json" if key in json_fields else key
        if key in json_fields:
            value = json.dumps(value or ([] if key != "summary" else {}), ensure_ascii=False, default=str)
        assignments.append(f"{column}=?")
        values.append(value)
    values.append(job_id)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE market_context_source_probe_job_v2 SET {', '.join(assignments)} WHERE job_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


def _run_probe_handler_with_timeout(
    handler: Callable[..., dict[str, Any]],
    candidate: dict[str, Any],
    dates: list[str],
    symbols: list[str],
    sectors: list[str],
) -> dict[str, Any]:
    """Run one provider handler without allowing a blocked SDK call to stall the job.

    A daemon thread is intentional here. Python cannot forcibly interrupt an
    arbitrary SDK call, but the probe worker can stop waiting, record the
    source as failed, and continue. Probe handlers only build in-memory
    evidence and never write fact tables, so a late return cannot commit data.
    """

    holder: dict[str, Any] = {}

    def run() -> None:
        try:
            holder["result"] = handler(candidate, dates, symbols, sectors)
        except Exception as exc:  # propagate on the caller thread
            holder["error"] = exc

    started = time.perf_counter()
    worker = threading.Thread(
        target=run,
        name=f"source-probe-{candidate['candidate_id']}",
        daemon=True,
    )
    worker.start()
    worker.join(SOURCE_HANDLER_TIMEOUT_SECONDS)
    if worker.is_alive():
        result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
        result.update(
            {
                "status": "failed",
                "failed_call_count": 1,
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                "errors": [
                    {
                        "type": "source_timeout",
                        "message": (
                            f"source probe handler timed out after "
                            f"{SOURCE_HANDLER_TIMEOUT_SECONDS} seconds"
                        ),
                    }
                ],
            }
        )
        return result
    if "error" in holder:
        raise holder["error"]
    result = holder.get("result")
    if not isinstance(result, dict):
        raise TypeError(f"Probe handler returned invalid result for {candidate['candidate_id']}")
    return result


def _parse_date(value: str | None) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return datetime.fromisoformat(raw[:10]).date().isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid date: {value!r}") from exc


def _ymd(value: str) -> str:
    return value.replace("-", "")


def _pick(record: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    for key in aliases:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _date_value(value: Any) -> str | None:
    if value in (None, ""):
        return None
    raw = str(value).strip()
    if re.fullmatch(r"\d{8}", raw):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if len(raw) >= 10 and re.match(r"\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    return None


def _records_from_frame(frame: Any) -> list[dict[str, Any]]:
    if frame is None or getattr(frame, "empty", True):
        return []
    try:
        return [dict(row) for row in frame.to_dict("records")]
    except Exception:
        return []


def _fields_from_frame(frame: Any) -> list[str]:
    columns = getattr(frame, "columns", None)
    if columns is None:
        return []
    return [str(value) for value in list(columns)]


def _safe_sample(records: list[dict[str, Any]], limit: int = 3) -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    for row in records[:limit]:
        samples.append({str(key): str(value)[:120] for key, value in row.items()})
    return samples


def _new_result(candidate: dict[str, Any], *, dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    return {
        "candidate_id": candidate["candidate_id"],
        "category": candidate["category"],
        "provider": candidate["provider"],
        "endpoint": candidate["endpoint"],
        "label": candidate["label"],
        "status": "failed",
        "read_only": True,
        "writes_performed": False,
        "requested_date_count": len(dates),
        "requested_dates": dates,
        "requested_symbol_count": len(symbols),
        "requested_sector_count": len(sectors),
        "successful_call_count": 0,
        "failed_call_count": 0,
        "row_count": 0,
        "observed_date_count": 0,
        "request_coverage_pct": 0.0,
        "event_date_coverage_pct": 0.0,
        "observed_fields": [],
        "required_fields": list(candidate.get("required_fields") or []),
        "missing_required_fields": list(candidate.get("required_fields") or []),
        "latest_date": None,
        "errors": [],
        "capability_warnings": [],
        "field_capabilities": {},
        "samples": [],
        "comparison": {
            "identity_basis": None,
            "date_counts": {},
            "observations": [],
        },
        "capabilities": {"historical": True, "fact_write": False},
        "checked_at": _utc_now(),
    }


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed else None


def _comparison_observation(
    *,
    key: str,
    identity: str | None,
    trade_date: str | None,
    open_value: Any = None,
    close_value: Any = None,
    pct_change: Any = None,
    amount: Any = None,
) -> dict[str, Any]:
    observation: dict[str, Any] = {
        "key": key,
        "identity": identity,
        "trade_date": trade_date,
    }
    for field, value in (
        ("open", open_value),
        ("close", close_value),
        ("pct_change", pct_change),
        ("amount", amount),
    ):
        numeric = _number(value)
        if numeric is not None:
            observation[field] = numeric
    return observation


def _comparison_date_counts(
    observations: list[dict[str, Any]],
    dates: list[str],
) -> dict[str, int]:
    counts = {trade_date: 0 for trade_date in dates}
    for observation in observations:
        trade_date = str(observation.get("trade_date") or "")
        if trade_date in counts:
            counts[trade_date] += 1
    return counts


def _failure_kind(result: dict[str, Any]) -> str | None:
    messages: list[str] = []
    for error in result.get("errors") or []:
        if isinstance(error, dict):
            messages.append(str(error.get("type") or ""))
            messages.append(str(error.get("message") or ""))
    text = " ".join(messages).lower()
    if not text:
        return None
    network_markers = (
        "sslerror",
        "ssl",
        "tls",
        "proxy",
        "connection",
        "timeout",
        "bad record mac",
        "bad_record_mac",
        "decryption_failed",
        "blacklist",
        "黑名单",
        "代理",
    )
    if any(marker in text for marker in network_markers):
        return "network_blocked"
    return "provider_error"


def _source_blockers(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for result in results:
        kind = _failure_kind(result)
        if not kind:
            continue
        first_error = (result.get("errors") or [{}])[0]
        blockers.append({
            "source_id": result.get("candidate_id"),
            "provider": result.get("provider"),
            "failure_kind": kind,
            "status": result.get("status"),
            "message": str((first_error or {}).get("message") or "")[:240],
        })
    return blockers


def _apply_single_source_policy(report: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    usable_source_ids = [
        str(result.get("candidate_id"))
        for result in results
        if result.get("status") == "passed"
    ]
    blockers = list(report.get("source_blockers") or [])
    report["single_source_allowed"] = True
    report["usable_source_ids"] = usable_source_ids
    report["operational_status"] = (
        "blocked"
        if not usable_source_ids
        else "ready_with_warnings"
        if blockers
        else "ready"
    )
    report["operational_note"] = (
        "至少一个来源可用；其他来源仅作为增强校验，当前异常已标记为告警。"
        if usable_source_ids and blockers
        else "当前业务域存在可用来源。"
        if usable_source_ids
        else "当前业务域没有可用来源，不能进入正式数据链路。"
    )
    return report


def _finish_result(
    result: dict[str, Any],
    *,
    fields: set[str],
    observed_dates: set[str],
    successful_calls: int,
    failed_calls: int,
    row_count: int,
    samples: list[dict[str, Any]],
    request_units: int,
    observed_date_units: int | None = None,
) -> dict[str, Any]:
    result["successful_call_count"] = successful_calls
    result["failed_call_count"] = failed_calls
    result["row_count"] = row_count
    result["observed_date_count"] = len(observed_dates)
    result["request_coverage_pct"] = round((successful_calls / request_units) * 100, 2) if request_units else 0.0
    date_denominator = request_units if observed_date_units is None else observed_date_units
    result["event_date_coverage_pct"] = round((len(observed_dates) / date_denominator) * 100, 2) if date_denominator else 0.0
    result["observed_fields"] = sorted(fields)
    required = set(result["required_fields"])
    result["missing_required_fields"] = sorted(required - fields)
    result["latest_date"] = max(observed_dates) if observed_dates else None
    result["samples"] = samples[:3]
    if failed_calls == 0 and not result["missing_required_fields"] and successful_calls == request_units:
        result["status"] = "passed"
    elif successful_calls > 0:
        result["status"] = "partial"
    else:
        result["status"] = "failed"
    return result


def _akshare_module() -> Any:
    import akshare as ak

    return ak


def _probe_tushare_limit_list(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    started = time.perf_counter()
    try:
        frame = query_tushare_df(
            "limit_list_d",
            params={"start_date": _ymd(dates[0]), "end_date": _ymd(dates[-1])},
            fields="ts_code,trade_date,close,pct_chg,first_time,last_time,open_times,up_stat,limit",
        )
        records = _records_from_frame(frame)
        fields = set(_fields_from_frame(frame))
        observed_dates = {_date_value(_pick(row, _DATE_ALIASES)) for row in records}
        observed_dates.discard(None)
        event_types: dict[str, int] = {}
        broken_observations: list[dict[str, Any]] = []
        for row in records:
            limit_type = str(row.get("limit") or "").strip().upper()
            event_types[limit_type or "unknown"] = event_types.get(limit_type or "unknown", 0) + 1
            trade_date = _date_value(_pick(row, _DATE_ALIASES))
            if limit_type in {"Z", "炸板"} and trade_date in dates:
                broken_observations.append(
                    _comparison_observation(
                        key=str(trade_date),
                        identity="broken_board",
                        trade_date=trade_date,
                    )
                )
        result["event_type_counts"] = event_types
        result["broken_board_row_count"] = sum(1 for row in records if str(row.get("limit") or "").strip().upper() in {"Z", "炸板"})
        result["comparison"] = {
            "identity_basis": "trade_date",
            "value_basis": "broken_board_event_count",
            "date_counts": _comparison_date_counts(broken_observations, dates),
            "observations": broken_observations[:500],
        }
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return _finish_result(
            result,
            fields=fields,
            observed_dates=set(observed_dates),
            successful_calls=1,
            failed_calls=0,
            row_count=len(records),
            samples=_safe_sample(records),
            request_units=1,
            observed_date_units=len(dates),
        )
    except Exception as exc:
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["failed_call_count"] = 1
        result["errors"] = [{"type": exc.__class__.__name__, "message": redact_tushare_error(exc)}]
        return result


def _probe_market_breadth_from_stock_daily(
    candidate: dict[str, Any],
    dates: list[str],
    symbols: list[str],
    sectors: list[str],
) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    started = time.perf_counter()
    observed_dates: set[str] = set()
    fields: set[str] = set()
    records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    missing_fields_by_date: dict[str, list[str]] = {}
    for trade_date in dates:
        try:
            record = derive_market_breadth_from_stock_daily(
                trade_date,
                input_source_id="tushare/daily",
            )
            if not record:
                errors.append({"trade_date": trade_date, "type": "missing_input", "message": "stock_daily_v2 has no rows"})
                continue
            observed_dates.add(trade_date)
            records.append(record)
            fields.update(key for key, value in record.items() if not key.startswith("_") and value is not None)
            missing = [
                field
                for field in candidate["required_fields"]
                if record.get(field) in (None, "")
            ]
            if missing:
                missing_fields_by_date[trade_date] = missing
        except Exception as exc:
            errors.append({"trade_date": trade_date, "type": exc.__class__.__name__, "message": str(exc)[:300]})

    result["errors"] = errors[:10]
    result["missing_fields_by_date"] = missing_fields_by_date
    result["capability_warnings"] = [
        {
            "type": "source_capability_gap",
            "field": "broken_board_count",
            "message": "Daily OHLC data cannot prove intraday broken-board events",
        }
    ]
    observations = [
        _comparison_observation(
            key=str(record["trade_date"]),
            identity="market_breadth",
            trade_date=str(record["trade_date"]),
            amount=record.get("amount"),
            pct_change=record.get("up_count"),
        )
        for record in records
    ]
    result["comparison"] = {
        "identity_basis": "trade_date",
        "value_basis": "aggregated market breadth fields",
        "date_counts": _comparison_date_counts(observations, dates),
        "observations": observations,
    }
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    result = _finish_result(
        result,
        fields=fields,
        observed_dates=observed_dates,
        successful_calls=len(observed_dates),
        failed_calls=len(dates) - len(observed_dates),
        row_count=len(records),
        samples=_safe_sample(records),
        request_units=len(dates),
        observed_date_units=len(dates),
    )
    if missing_fields_by_date and result["status"] == "passed":
        result["status"] = "partial"
    return result


def _probe_akshare_broken_board(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    started = time.perf_counter()
    successful = 0
    failed = 0
    records: list[dict[str, Any]] = []
    fields: set[str] = set()
    observed_dates: set[str] = set()
    rows_by_date: dict[str, int] = {}
    errors: list[dict[str, str]] = []
    try:
        function = getattr(_akshare_module(), "stock_zt_pool_zbgc_em", None)
        if function is None:
            result.update({"status": "not_configured", "errors": [{"type": "not_configured", "message": "AkShare function stock_zt_pool_zbgc_em is unavailable"}]})
            return result
        for trade_date in dates:
            try:
                frame = function(date=_ymd(trade_date))
                rows = _records_from_frame(frame)
                fields.update(_fields_from_frame(frame))
                records.extend(rows)
                # An empty event pool is a valid zero-event observation when
                # the provider call itself succeeded.
                successful += 1
                observed_dates.add(trade_date)
                rows_by_date[trade_date] = len(rows)
            except Exception as exc:
                failed += 1
                errors.append({"date": trade_date, "type": exc.__class__.__name__, "message": str(exc)[:300]})
        result["errors"] = errors[:10]
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["empty_event_date_count"] = sum(1 for trade_date in dates if rows_by_date.get(trade_date, 0) == 0)
        broken_observations = [
            _comparison_observation(
                key=str(trade_date),
                identity="broken_board",
                trade_date=trade_date,
            )
            for trade_date in sorted(observed_dates)
            for _ in range(rows_by_date.get(trade_date, 0))
        ]
        result["comparison"] = {
            "identity_basis": "trade_date",
            "value_basis": "broken_board_event_count",
            "date_counts": _comparison_date_counts(broken_observations, dates),
            "observations": broken_observations[:500],
        }
        canonical_fields = set(fields)
        if any(field in fields for field in _CODE_ALIASES):
            canonical_fields.add("stock_code")
        if any(field in fields for field in ("名称", "name", "stock_name")):
            canonical_fields.add("stock_name")
        if successful:
            canonical_fields.add("date")
        return _finish_result(
            result,
            fields=canonical_fields,
            observed_dates=observed_dates,
            successful_calls=successful,
            failed_calls=failed,
            row_count=len(records),
            samples=_safe_sample(records),
            request_units=len(dates),
        )
    except Exception as exc:
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["errors"] = [{"type": exc.__class__.__name__, "message": str(exc)[:300]}]
        return result


def _probe_sector_hist(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    started = time.perf_counter()
    if not sectors:
        result.update({"status": "not_configured", "errors": [{"type": "sector_sample_missing", "message": "No representative sector names are available in local sector history"}]})
        return result
    function_name = candidate["endpoint"]
    try:
        function = getattr(_akshare_module(), function_name, None)
        if function is None:
            result.update({"status": "not_configured", "errors": [{"type": "not_configured", "message": f"AkShare function {function_name} is unavailable"}]})
            return result
        successful = 0
        failed = 0
        records: list[dict[str, Any]] = []
        fields: set[str] = set()
        observed_dates: set[str] = set()
        comparison_observations: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        for sector_name in sectors:
            try:
                frame = function(symbol=sector_name, period="日", start_date=_ymd(dates[0]), end_date=_ymd(dates[-1]), adjust="")
                rows = _records_from_frame(frame)
                fields.update(_fields_from_frame(frame))
                records.extend(rows)
                successful += 1
                for row in rows:
                    trade_date = _date_value(_pick(row, _DATE_ALIASES))
                    if trade_date not in dates:
                        continue
                    observed_dates.add(trade_date)
                    comparison_observations.append(
                        _comparison_observation(
                            key=f"{sector_name}|{trade_date}",
                            identity=sector_name,
                            trade_date=trade_date,
                            pct_change=_pick(row, _PCT_ALIASES),
                            amount=_pick(row, _AMOUNT_ALIASES),
                        )
                    )
            except Exception as exc:
                failed += 1
                errors.append({"sector_name": sector_name, "type": exc.__class__.__name__, "message": str(exc)[:300]})
        canonical_fields = set(fields)
        if any(field in fields for field in _DATE_ALIASES):
            canonical_fields.add("date")
        if any(field in fields for field in _PCT_ALIASES):
            canonical_fields.add("pct_change")
        if any(field in fields for field in _AMOUNT_ALIASES):
            canonical_fields.add("amount")
        amount_available = any(field in fields for field in _AMOUNT_ALIASES)
        result["field_capabilities"] = {
            "amount": {
                "status": "available" if amount_available else "not_provided_by_source",
                "source_field": next((field for field in _AMOUNT_ALIASES if field in fields), None),
                "note": (
                    "sector history returned a usable amount field"
                    if amount_available
                    else "sector history response does not provide amount"
                ),
            }
        }
        if not amount_available:
            result["capability_warnings"] = [{
                "type": "field_not_provided_by_source",
                "field": "amount",
                "message": f"{candidate['candidate_id']} does not provide sector amount in the requested response",
            }]
        result["errors"] = errors[:10]
        result["sector_names"] = sectors
        result["comparison"] = {
            "identity_basis": "sector_name+trade_date",
            "value_basis": "coverage_only_without_cross_source_sector_mapping",
            "date_counts": _comparison_date_counts(comparison_observations, dates),
            "observations": comparison_observations[:500],
        }
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        return _finish_result(
            result,
            fields=canonical_fields,
            observed_dates=observed_dates,
            successful_calls=successful,
            failed_calls=failed,
            row_count=len(records),
            samples=_safe_sample(records),
            request_units=len(sectors),
            observed_date_units=len(dates),
        )
    except Exception as exc:
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["errors"] = [{"type": exc.__class__.__name__, "message": str(exc)[:300]}]
        return result


def _tushare_code(symbol: str) -> str:
    code = normalize_stock_code(symbol)
    if code.startswith(("6", "5", "9")):
        return f"{code}.SH"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return f"{code}.SZ"


def _uncut_daily_probe_symbols(result: dict[str, Any], dates: list[str], symbols: list[str]) -> list[str]:
    active: list[str] = []
    skipped: list[dict[str, Any]] = []
    for symbol in symbols:
        scope = published_daily.shared_daily_scope(symbol, dates[0], dates[-1])
        if scope is None:
            active.append(symbol)
        else:
            skipped.append({"symbol": symbol, "reason": scope.get("reason") or "old_daily_scope_requires_split",
                            "route": scope, "requires_split": True})
    if skipped:
        result.update(status="partial", skipped_symbols=skipped, requires_split=True)
    return active


def _probe_tushare_daily(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    active_symbols = _uncut_daily_probe_symbols(result, dates, symbols)
    if not active_symbols:
        return result
    started = time.perf_counter()
    successful = 0
    failed = 0
    records: list[dict[str, Any]] = []
    fields: set[str] = set()
    observed_dates: set[str] = set()
    observed_pairs: set[tuple[str, str]] = set()
    comparison_observations: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for symbol in active_symbols:
        try:
            frame = query_tushare_df(
                "daily",
                params={"ts_code": _tushare_code(symbol), "start_date": _ymd(dates[0]), "end_date": _ymd(dates[-1])},
                fields="ts_code,trade_date,open,high,low,close,vol,amount,pct_chg",
            )
            rows = _records_from_frame(frame)
            fields.update(_fields_from_frame(frame))
            records.extend(rows)
            successful += 1
            for row in rows:
                trade_date = _date_value(_pick(row, _DATE_ALIASES))
                if trade_date in dates:
                    observed_dates.add(trade_date)
                    normalized_symbol = normalize_stock_code(str(_pick(row, _CODE_ALIASES) or symbol))
                    observed_pairs.add((normalized_symbol, trade_date))
                    comparison_observations.append(
                        _comparison_observation(
                            key=f"{normalized_symbol}|{trade_date}",
                            identity=normalized_symbol,
                            trade_date=trade_date,
                            open_value=_pick(row, _OPEN_ALIASES),
                            close_value=_pick(row, _CLOSE_ALIASES),
                        )
                    )
        except Exception as exc:
            failed += 1
            errors.append({"symbol": symbol, "type": exc.__class__.__name__, "message": redact_tushare_error(exc)})
    canonical_fields = set(fields)
    for name, aliases in (("ts_code", _CODE_ALIASES), ("trade_date", _DATE_ALIASES), ("open", _OPEN_ALIASES), ("close", _CLOSE_ALIASES)):
        if any(field in fields for field in aliases):
            canonical_fields.add(name)
    result["errors"] = errors[:10]
    result["comparison"] = {
        "identity_basis": "symbol+trade_date",
        "value_basis": "open_close",
        "date_counts": _comparison_date_counts(comparison_observations, dates),
        "observations": comparison_observations[:500],
    }
    result["symbol_date_pair_count"] = len(observed_pairs)
    result["expected_symbol_date_pair_count"] = len(symbols) * len(dates)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    result = _finish_result(
        result,
        fields=canonical_fields,
        observed_dates=observed_dates,
        successful_calls=successful,
        failed_calls=failed,
        row_count=len(records),
        samples=_safe_sample(records),
        request_units=len(active_symbols),
        observed_date_units=len(dates),
    )
    result["pair_coverage_pct"] = round((len(observed_pairs) / (len(symbols) * len(dates))) * 100, 2) if symbols and dates else 0.0
    if successful == len(symbols) and result["pair_coverage_pct"] >= 80 and not result["missing_required_fields"]:
        result["status"] = "passed"
    elif successful:
        result["status"] = "partial"
    return result


def _probe_tushare_sector_daily(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    started = time.perf_counter()
    try:
        index_frame = query_tushare_df(
            "ths_index",
            params={"type": "N", "limit": 10, "offset": 0},
            fields="ts_code,name,type",
        )
        index_rows = _records_from_frame(index_frame)
        codes = [str(_pick(row, ("ts_code",)) or "").strip() for row in index_rows]
        codes = [code for code in codes if code][:2]
        if not codes:
            result.update({"status": "failed", "errors": [{"type": "empty_sector_index", "message": "ths_index returned no sector codes"}]})
            return result
        successful = 0
        failed = 0
        records: list[dict[str, Any]] = []
        fields: set[str] = set()
        observed_dates: set[str] = set()
        comparison_observations: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        # The configured proxy truncates interval queries and does not expose
        # usable pagination. A single trade_date query returns all sector
        # codes for that day, so use one request per day and filter locally.
        # Five workers keep a 21-day probe below the source-level timeout while
        # remaining well below the user's 100 calls/minute allowance.
        request_units = len(dates)
        request_windows = [
            {"start_date": trade_date, "end_date": trade_date, "trade_date_count": 1}
            for trade_date in dates
        ]

        def fetch_trade_date(trade_date: str) -> tuple[str, Any]:
            return trade_date, query_tushare_df(
                "ths_daily",
                params={"trade_date": _ymd(trade_date)},
                fields="ts_code,trade_date,open,high,low,close,pre_close,pct_change,vol,turnover_rate,turnover,total_mv,float_mv",
            )

        executor = ThreadPoolExecutor(max_workers=min(5, max(1, len(dates))))
        futures = {executor.submit(fetch_trade_date, trade_date): trade_date for trade_date in dates}
        try:
            for future in as_completed(futures):
                trade_date = futures[future]
                try:
                    _, frame = future.result()
                    rows = _records_from_frame(frame)
                    fields.update(_fields_from_frame(frame))
                    successful += 1
                    for row in rows:
                        observed_trade_date = _date_value(_pick(row, _DATE_ALIASES))
                        if observed_trade_date != trade_date:
                            continue
                        observed_code = str(_pick(row, ("ts_code",)) or "").strip()
                        if observed_code not in codes:
                            continue
                        records.append(row)
                        observed_dates.add(observed_trade_date)
                        comparison_observations.append(
                            _comparison_observation(
                                key=f"{observed_code}|{observed_trade_date}",
                                identity=observed_code,
                                trade_date=observed_trade_date,
                                pct_change=_pick(row, _PCT_ALIASES),
                            )
                        )
                except Exception as exc:
                    failed += 1
                    errors.append(
                        {
                            "trade_date": trade_date,
                            "type": exc.__class__.__name__,
                            "message": redact_tushare_error(exc),
                        }
                    )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        canonical_fields = set(fields)
        for name, aliases in (("ts_code", ("ts_code",)), ("trade_date", _DATE_ALIASES), ("pct_change", _PCT_ALIASES)):
            if any(field in fields for field in aliases):
                canonical_fields.add(name)
        amount_available = any(field in fields for field in ("amount", "成交额", "成交金额"))
        result["field_capabilities"] = {
            "amount": {
                "status": "available" if amount_available else "not_provided_by_source",
                "source_field": "amount" if amount_available else None,
                "note": (
                    "ths_daily returned a usable amount field"
                    if amount_available
                    else "tushare/ths_daily does not provide sector amount in the requested response"
                ),
            }
        }
        if not amount_available:
            result["capability_warnings"] = [{
                "type": "field_not_provided_by_source",
                "field": "amount",
                "message": "tushare/ths_daily does not provide sector amount; volume, turnover_rate and market value remain separately observable",
            }]
        result["sector_codes"] = codes
        result["request_strategy"] = "single_trade_date_all_sector_codes_parallel"
        result["request_unit_count"] = request_units
        result["request_parallelism"] = min(5, max(1, len(dates)))
        result["request_windows"] = request_windows
        sector_date_counts = {
            code: sum(
                1
                for observation in comparison_observations
                if observation.get("identity") == code
            )
            for code in codes
        }
        result["sector_date_coverage"] = {
            code: round((count / len(dates)) * 100, 2) if dates else 0.0
            for code, count in sector_date_counts.items()
        }
        result["missing_dates_by_sector"] = {
            code: [
                trade_date
                for trade_date in dates
                if not any(
                    observation.get("identity") == code
                    and observation.get("trade_date") == trade_date
                    for observation in comparison_observations
                )
            ]
            for code in codes
        }
        result["errors"] = errors[:10]
        result["comparison"] = {
            "identity_basis": "sector_code+trade_date",
            "value_basis": "coverage_only_without_cross_source_sector_mapping",
            "date_counts": _comparison_date_counts(comparison_observations, dates),
            "observations": comparison_observations[:500],
        }
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result = _finish_result(
            result,
            fields=canonical_fields,
            observed_dates=observed_dates,
            successful_calls=successful,
            failed_calls=failed,
            row_count=len(records),
            samples=_safe_sample(records),
            request_units=request_units,
            observed_date_units=len(dates),
        )
        full_sector_coverage = bool(codes) and all(
            sector_date_counts.get(code, 0) == len(dates)
            for code in codes
        )
        if result["status"] == "passed" and not full_sector_coverage:
            result["status"] = "partial" if successful else "failed"
            result["errors"] = [
                *result.get("errors", []),
                {
                    "type": "historical_coverage_incomplete",
                    "message": (
                        "Each sampled sector code must cover every requested "
                        f"trading date; observed {result['observed_date_count']}/"
                        f"{len(dates)} unique dates overall"
                    ),
                },
            ][:10]
        return result
    except Exception as exc:
        result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
        result["errors"] = [{"type": exc.__class__.__name__, "message": redact_tushare_error(exc)}]
        return result


def _probe_akshare_stock_hist(candidate: dict[str, Any], dates: list[str], symbols: list[str], sectors: list[str]) -> dict[str, Any]:
    result = _new_result(candidate, dates=dates, symbols=symbols, sectors=sectors)
    active_symbols = _uncut_daily_probe_symbols(result, dates, symbols)
    if not active_symbols:
        return result
    started = time.perf_counter()
    function = getattr(_akshare_module(), "stock_zh_a_hist", None)
    if function is None:
        result.update({"status": "not_configured", "errors": [{"type": "not_configured", "message": "AkShare function stock_zh_a_hist is unavailable"}]})
        return result
    successful = 0
    failed = 0
    records: list[dict[str, Any]] = []
    fields: set[str] = set()
    observed_dates: set[str] = set()
    observed_pairs: set[tuple[str, str]] = set()
    comparison_observations: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for symbol in active_symbols:
        try:
            frame = function(symbol=normalize_stock_code(symbol), period="daily", start_date=_ymd(dates[0]), end_date=_ymd(dates[-1]), adjust="")
            rows = _records_from_frame(frame)
            fields.update(_fields_from_frame(frame))
            records.extend(rows)
            successful += 1
            for row in rows:
                trade_date = _date_value(_pick(row, _DATE_ALIASES))
                if trade_date in dates:
                    observed_dates.add(trade_date)
                    normalized_symbol = normalize_stock_code(str(_pick(row, _CODE_ALIASES) or symbol))
                    observed_pairs.add((normalized_symbol, trade_date))
                    comparison_observations.append(
                        _comparison_observation(
                            key=f"{normalized_symbol}|{trade_date}",
                            identity=normalized_symbol,
                            trade_date=trade_date,
                            open_value=_pick(row, _OPEN_ALIASES),
                            close_value=_pick(row, _CLOSE_ALIASES),
                        )
                    )
        except Exception as exc:
            failed += 1
            errors.append({"symbol": symbol, "type": exc.__class__.__name__, "message": str(exc)[:300]})
    canonical_fields = set(fields)
    for name, aliases in (("date", _DATE_ALIASES), ("open", _OPEN_ALIASES), ("close", _CLOSE_ALIASES)):
        if any(field in fields for field in aliases):
            canonical_fields.add(name)
    result["errors"] = errors[:10]
    result["comparison"] = {
        "identity_basis": "symbol+trade_date",
        "value_basis": "open_close",
        "date_counts": _comparison_date_counts(comparison_observations, dates),
        "observations": comparison_observations[:500],
    }
    result["symbol_date_pair_count"] = len(observed_pairs)
    result["expected_symbol_date_pair_count"] = len(symbols) * len(dates)
    result["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
    result = _finish_result(
        result,
        fields=canonical_fields,
        observed_dates=observed_dates,
        successful_calls=successful,
        failed_calls=failed,
        row_count=len(records),
        samples=_safe_sample(records),
        request_units=len(active_symbols),
        observed_date_units=len(dates),
    )
    result["pair_coverage_pct"] = round((len(observed_pairs) / (len(symbols) * len(dates))) * 100, 2) if symbols and dates else 0.0
    if successful == len(symbols) and result["pair_coverage_pct"] >= 80 and not result["missing_required_fields"]:
        result["status"] = "passed"
    elif successful:
        result["status"] = "partial"
    return result


def _numeric_close(left: float, right: float) -> bool:
    tolerance = max(0.01, max(abs(left), abs(right)) * 0.0005)
    return abs(left - right) <= tolerance


def _comparison_observations(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    comparison = result.get("comparison") or {}
    observations = comparison.get("observations") or []
    return {
        str(item.get("key")): dict(item)
        for item in observations
        if isinstance(item, dict) and item.get("key")
    }


def _coverage_row(result: dict[str, Any], dates: list[str]) -> dict[str, Any]:
    comparison = result.get("comparison") or {}
    date_counts = comparison.get("date_counts") or {}
    observed_dates = [trade_date for trade_date in dates if int(date_counts.get(trade_date, 0) or 0) > 0]
    return {
        "source_id": result.get("candidate_id"),
        "provider": result.get("provider"),
        "status": result.get("status"),
        "observed_date_count": len(observed_dates),
        "expected_date_count": len(dates),
        "coverage_pct": round((len(observed_dates) / len(dates)) * 100, 2) if dates else 0.0,
        "missing_dates": [trade_date for trade_date in dates if trade_date not in observed_dates],
    }


def _build_broken_board_report(results: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    mismatch_count = 0
    for trade_date in dates:
        counts: dict[str, int] = {}
        for result in results:
            comparison = result.get("comparison") or {}
            date_counts = comparison.get("date_counts") or {}
            if result.get("candidate_id") and trade_date in date_counts:
                counts[str(result["candidate_id"])] = int(date_counts.get(trade_date) or 0)
        values = list(counts.values())
        row_status = "match" if len(values) >= 2 and len(set(values)) == 1 else (
            "mismatch" if len(values) >= 2 else ("single_source" if values else "no_data")
        )
        if row_status == "mismatch":
            mismatch_count += 1
        rows.append({
            "trade_date": trade_date,
            "source_counts": counts,
            "status": row_status,
            "max_abs_diff": (max(values) - min(values)) if len(values) >= 2 else None,
        })
    comparable = len(results) >= 2 and any(row["status"] in {"match", "mismatch"} for row in rows)
    return _apply_single_source_policy({
        "category": "broken_board",
        "comparability_status": "comparable" if comparable else "not_comparable",
        "comparison_basis": "trade_date / broken_board_event_count",
        "source_ids": [str(item.get("candidate_id")) for item in results],
        "source_blockers": _source_blockers(results),
        "coverage_by_source": [_coverage_row(item, dates) for item in results],
        "rows": rows,
        "mismatch_count": mismatch_count,
        "status": "passed" if comparable and mismatch_count == 0 else ("warning" if mismatch_count else "not_comparable"),
    }, results)


def _build_watch_quotes_report(results: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    by_source = {str(result.get("candidate_id")): _comparison_observations(result) for result in results}
    common_keys: set[str] | None = None
    for observations in by_source.values():
        common_keys = set(observations) if common_keys is None else common_keys & set(observations)
    common_keys = common_keys or set()
    rows: list[dict[str, Any]] = []
    mismatch_count = 0
    max_abs_diff = 0.0
    for key in sorted(common_keys):
        source_values: dict[str, dict[str, Any]] = {}
        field_mismatches: list[str] = []
        for source_id, observations in by_source.items():
            observation = observations[key]
            source_values[source_id] = {
                field: observation.get(field)
                for field in ("open", "close")
                if observation.get(field) is not None
            }
        for field in ("open", "close"):
            values = [float(value[field]) for value in source_values.values() if value.get(field) is not None]
            if len(values) >= 2:
                field_diff = max(values) - min(values)
                max_abs_diff = max(max_abs_diff, abs(field_diff))
                if not all(_numeric_close(values[0], value) for value in values[1:]):
                    field_mismatches.append(field)
        row_status = "mismatch" if field_mismatches else "match"
        if row_status == "mismatch":
            mismatch_count += 1
        rows.append({
            "key": key,
            "trade_date": key.split("|", 1)[1] if "|" in key else None,
            "source_values": source_values,
            "mismatched_fields": field_mismatches,
            "status": row_status,
        })
    comparable = len(results) >= 2 and bool(common_keys)
    blockers = _source_blockers(results)
    blocked_without_common_sample = bool(blockers) and not common_keys
    return _apply_single_source_policy({
        "category": "watch_quotes",
        "comparability_status": "comparable" if comparable else "not_comparable",
        "comparison_basis": "symbol+trade_date / open_close",
        "source_ids": list(by_source),
        "source_blockers": blockers,
        "coverage_by_source": [_coverage_row(item, dates) for item in results],
        "common_pair_count": len(common_keys),
        "rows": rows[:500],
        "mismatch_count": mismatch_count,
        "max_abs_diff": round(max_abs_diff, 6),
        "status": "passed" if comparable and mismatch_count == 0 else ("warning" if mismatch_count else ("network_blocked" if blocked_without_common_sample else "not_comparable")),
    }, results)


def _build_sector_daily_report(results: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    amount_unavailable = any(
        isinstance(result.get("field_capabilities"), dict)
        and isinstance(result.get("field_capabilities", {}).get("amount"), dict)
        and result["field_capabilities"]["amount"].get("status") == "not_provided_by_source"
        for result in results
    )
    value_note = (
        "板块成交额字段由候选来源明确标记为源端未提供；未建立跨源板块身份映射前只比较覆盖，"
        "不写入或估算成交额。"
        if amount_unavailable
        else
        "不同数据源当前使用行业名称或同花顺指数代码，尚未建立跨源行业身份映射；本阶段不比较涨跌幅数值。"
    )
    return _apply_single_source_policy({
        "category": "sector_daily",
        "comparability_status": "coverage_only",
        "comparison_basis": "trade_date coverage",
        "value_comparison_note": value_note,
        "source_ids": [str(item.get("candidate_id")) for item in results],
        "source_blockers": _source_blockers(results),
        "coverage_by_source": [_coverage_row(item, dates) for item in results],
        "mismatch_count": 0,
        "status": "coverage_only",
    }, results)


def _build_market_breadth_report(results: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    """Build the operational report for a market-wide aggregate source."""

    source_warnings: list[dict[str, Any]] = []
    for result in results:
        for warning in result.get("capability_warnings") or []:
            source_warnings.append(
                {
                    "source_id": result.get("candidate_id"),
                    "provider": result.get("provider"),
                    "failure_kind": str(warning.get("type") or "source_capability_gap"),
                    "status": "warning",
                    "message": str(warning.get("message") or "")[:240],
                }
            )
    return _apply_single_source_policy(
        {
            "category": "market_breadth",
            "comparability_status": "not_comparable",
            "comparison_basis": "trade_date / aggregated market breadth fields",
            "source_ids": [str(item.get("candidate_id")) for item in results],
            "source_blockers": [*_source_blockers(results), *source_warnings],
            "coverage_by_source": [_coverage_row(item, dates) for item in results],
            "mismatch_count": 0,
            "status": "not_comparable",
        },
        results,
    )


def _build_cross_source_report(results: list[dict[str, Any]], dates: list[str]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        category = str(result.get("category") or "unknown")
        grouped.setdefault(category, []).append(result)
    category_reports: list[dict[str, Any]] = []
    for category, category_results in grouped.items():
        if category == "broken_board":
            category_reports.append(_build_broken_board_report(category_results, dates))
        elif category == "market_breadth":
            category_reports.append(_build_market_breadth_report(category_results, dates))
        elif category == "watch_quotes":
            category_reports.append(_build_watch_quotes_report(category_results, dates))
        elif category == "sector_daily":
            category_reports.append(_build_sector_daily_report(category_results, dates))
        else:
            category_reports.append(_apply_single_source_policy({
                "category": category,
                "comparability_status": "not_comparable",
                "comparison_basis": "not_defined",
                "source_ids": [str(item.get("candidate_id")) for item in category_results],
                "coverage_by_source": [_coverage_row(item, dates) for item in category_results],
                "status": "not_comparable",
            }, category_results))
    mismatch_count = sum(int(item.get("mismatch_count") or 0) for item in category_reports)
    blocked_categories = [item["category"] for item in category_reports if item.get("operational_status") == "blocked"]
    warning_categories = [item["category"] for item in category_reports if item.get("operational_status") == "ready_with_warnings"]
    return {
        "read_only": True,
        "writes_performed": False,
        "expected_dates": dates,
        "generated_at": _utc_now(),
        "categories": category_reports,
        "mismatch_count": mismatch_count,
        "blocked_categories": blocked_categories,
        "warning_categories": warning_categories,
        "status": "blocked" if blocked_categories else (
            "warning" if mismatch_count else
            "ready_with_warnings" if warning_categories else
            "ready" if category_reports else "pending"
        ),
    }


_PROBE_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "tushare/limit_list_d": _probe_tushare_limit_list,
    "derived/stock_daily_v2": _probe_market_breadth_from_stock_daily,
    "akshare_eastmoney/stock_zt_pool_zbgc_em": _probe_akshare_broken_board,
    "akshare_eastmoney/stock_board_concept_hist_em": _probe_sector_hist,
    "akshare_eastmoney/stock_board_industry_hist_em": _probe_sector_hist,
    "tushare/ths_daily": _probe_tushare_sector_daily,
    "tushare/daily": _probe_tushare_daily,
    "akshare_eastmoney/stock_zh_a_hist": _probe_akshare_stock_hist,
}


def _representative_sectors(start_date: str, end_date: str) -> list[str]:
    rows = list_sector_daily_records(start_date=start_date, end_date=end_date, limit=50)
    names: list[str] = []
    for row in rows:
        name = str(row.get("sector_name") or "").strip()
        if name and name not in names:
            names.append(name)
        if len(names) >= MAX_SECTORS:
            break
    # A source probe must still be useful before the local sector fact table
    # has been backfilled.  This is only a probe sample, never a fact write or
    # a claim that the sample represents the user's configured domains.
    return names or ["半导体"]


def _normalize_symbols(symbols: list[str] | None) -> list[str]:
    values = symbols or ["000001", "600519", "300750"]
    normalized: list[str] = []
    for value in values:
        code = normalize_stock_code(str(value))
        if re.fullmatch(r"\d{6}", code) and code not in normalized:
            normalized.append(code)
        if len(normalized) >= MAX_SYMBOLS:
            break
    return normalized


def _resolve_scope(start_date: str, end_date: str, market: str, max_dates: int) -> list[str]:
    start = _parse_date(start_date)
    end = _parse_date(end_date)
    if start > end:
        raise ValueError("start_date must not be after end_date")
    dates = get_open_trade_dates(start, end, market=market)
    if not dates:
        raise ValueError("requested range contains no open trade date")
    if len(dates) > max_dates:
        raise ValueError(f"requested range contains more than {max_dates} open trade dates")
    return dates


def create_market_context_source_probe_job(
    *,
    start_date: str,
    end_date: str,
    market: str = "CN_A_SHARE",
    candidate_ids: list[str] | None = None,
    symbols: list[str] | None = None,
    max_dates: int = MAX_DATES,
) -> dict[str, Any]:
    safe_max_dates = max(1, min(int(max_dates or MAX_DATES), MAX_DATES))
    dates = _resolve_scope(start_date, end_date, market, safe_max_dates)
    selected = candidate_ids or [item["candidate_id"] for item in PROBE_CANDIDATES]
    selected = list(dict.fromkeys(str(item).strip() for item in selected if str(item).strip()))
    unknown = [item for item in selected if item not in _CANDIDATES_BY_ID]
    if unknown:
        raise ValueError(f"unknown source probe candidate: {unknown[0]}")
    if not selected:
        raise ValueError("at least one source probe candidate is required")
    safe_symbols = _normalize_symbols(symbols)
    sectors = _representative_sectors(dates[0], dates[-1])
    init_db()
    recover_stale_market_context_source_probe_jobs()
    now = _utc_now()
    job_id = str(uuid.uuid4())
    summary = {
        "job_type": JOB_TYPE,
        "read_only": True,
        "writes_performed": False,
        "candidate_ids": selected,
        "requested_dates": dates,
        "symbols": safe_symbols,
        "sector_names": sectors,
        "results": [],
    }
    conn = get_conn()
    try:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            "SELECT job_id FROM market_context_source_probe_job_v2 WHERE market=? AND status IN ('queued','running') LIMIT 1",
            (market,),
        ).fetchone()
        if active is not None:
            raise ValueError(f"Another historical source probe is active: {active[0]}")
        conn.execute(
            """
            INSERT INTO market_context_source_probe_job_v2
            (job_id, job_type, status, requested_at, market, start_date, end_date,
             max_dates, candidate_ids_json, symbols_json, sector_names_json,
             total_probe_count, summary_json)
            VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id, JOB_TYPE, now, market, dates[0], dates[-1], safe_max_dates,
                json.dumps(selected, ensure_ascii=False), json.dumps(safe_symbols, ensure_ascii=False),
                json.dumps(sectors, ensure_ascii=False), len(selected), json.dumps(summary, ensure_ascii=False),
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise RuntimeError("Created source probe job cannot be loaded")
    return job


def get_market_context_source_probe_job(job_id: str) -> dict[str, Any] | None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM market_context_source_probe_job_v2 WHERE job_id=?", (job_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_job(row)


def list_market_context_source_probe_jobs(limit: int = 20) -> list[dict[str, Any]]:
    init_db()
    recover_stale_market_context_source_probe_jobs()
    safe_limit = max(1, min(int(limit or 20), 100))
    conn = get_conn()
    try:
        rows = conn.execute("SELECT * FROM market_context_source_probe_job_v2 ORDER BY requested_at DESC LIMIT ?", (safe_limit,)).fetchall()
    finally:
        conn.close()
    return [item for row in rows if (item := _row_to_job(row)) is not None]


def execute_market_context_source_probe_job(job_id: str) -> dict[str, Any] | None:
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise ValueError("Historical source probe job not found")
    if job.get("status") == "running":
        return job
    if job.get("status") == "succeeded":
        return job
    _update_job(
        job_id,
        status="running",
        started_at=_utc_now(),
        finished_at=None,
        active_candidate_id=None,
        active_candidate_label=None,
        error_message=None,
    )
    results: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "job_type": JOB_TYPE,
        "read_only": True,
        "writes_performed": False,
        "candidate_ids": job.get("candidate_ids") or [],
        "requested_dates": list(job.get("summary", {}).get("requested_dates") or []),
        "symbols": list(job.get("symbols") or []),
        "sector_names": list(job.get("sector_names") or []),
        "results": [],
        "cross_source_report": _build_cross_source_report([], list(job.get("summary", {}).get("requested_dates") or [])),
    }
    try:
        dates = list(job.get("summary", {}).get("requested_dates") or [])
        symbols = list(job.get("symbols") or [])
        sectors = list(job.get("sector_names") or [])
        for index, candidate_id in enumerate(job.get("candidate_ids") or [], start=1):
            candidate = _CANDIDATES_BY_ID[candidate_id]
            handler = _PROBE_HANDLERS[candidate_id]
            _update_job(
                job_id,
                active_candidate_id=candidate_id,
                active_candidate_label=candidate["label"],
            )
            result = _run_probe_handler_with_timeout(handler, candidate, dates, symbols, sectors)
            results.append(result)
            passed = sum(item.get("status") == "passed" for item in results)
            partial = sum(item.get("status") in {"partial", "not_configured"} for item in results)
            failed = sum(item.get("status") == "failed" for item in results)
            summary = {
                "job_type": JOB_TYPE,
                "read_only": True,
                "writes_performed": False,
                "candidate_ids": job.get("candidate_ids") or [],
            "requested_dates": dates,
            "symbols": symbols,
            "sector_names": sectors,
            "results": results,
            "cross_source_report": _build_cross_source_report(results, dates),
        }
            _update_job(
                job_id,
                active_candidate_id=None,
                active_candidate_label=None,
                processed_probe_count=index,
                passed_count=passed,
                partial_count=partial,
                failed_count=failed,
                summary=summary,
            )
        passed = sum(item.get("status") == "passed" for item in results)
        partial = sum(item.get("status") in {"partial", "not_configured"} for item in results)
        failed = sum(item.get("status") == "failed" for item in results)
        status = "succeeded" if passed == len(results) else ("partial" if passed or partial else "failed")
        _update_job(
            job_id,
            status=status,
            finished_at=_utc_now(),
            active_candidate_id=None,
            active_candidate_label=None,
            processed_probe_count=len(results),
            passed_count=passed,
            partial_count=partial,
            failed_count=failed,
            summary=summary,
        )
    except Exception as exc:
        summary["results"] = results
        summary["cross_source_report"] = _build_cross_source_report(results, summary.get("requested_dates") or [])
        _update_job(
            job_id,
            status="failed",
            finished_at=_utc_now(),
            active_candidate_id=None,
            active_candidate_label=None,
            summary=summary,
            error_message=redact_tushare_error(exc),
        )
    return get_market_context_source_probe_job(job_id)


def rerun_market_context_source_probe_job(job_id: str) -> dict[str, Any] | None:
    job = get_market_context_source_probe_job(job_id)
    if job is None:
        raise ValueError("Historical source probe job not found")
    if job.get("status") not in TERMINAL_STATUSES:
        raise ValueError("Only completed, partial, or failed source probes can be rerun")
    previous_summary = job.get("summary") or {}
    _update_job(
        job_id,
        status="queued",
        started_at=None,
        finished_at=None,
        processed_probe_count=0,
        passed_count=0,
        partial_count=0,
        failed_count=0,
        active_candidate_id=None,
        active_candidate_label=None,
        error_message=None,
        summary={
            "job_type": JOB_TYPE,
            "read_only": True,
            "writes_performed": False,
            "candidate_ids": job.get("candidate_ids") or previous_summary.get("candidate_ids") or [],
            "requested_dates": previous_summary.get("requested_dates") or [],
            "symbols": job.get("symbols") or previous_summary.get("symbols") or [],
            "sector_names": job.get("sector_names") or previous_summary.get("sector_names") or [],
            "results": [],
        },
    )
    return get_market_context_source_probe_job(job_id)
