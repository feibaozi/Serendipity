from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.db.connection import get_conn, get_market_db_path, init_db
from app.domains.catalog import list_domains
from app.signals.action_review import (
    DEFAULT_REVIEW_HORIZONS,
    _date10,
    _persist_review,
    _review_horizon,
    _select_benchmark_rows,
    _select_daily_rows,
)


HISTORICAL_SIGNAL_REPLAY_VERSION = "historical_signal_replay_v1"
DEFAULT_REPLAY_BENCHMARK_CODE = "000300.XSHG"
REPLAY_MODES = {"strict", "partial"}


def _parse_date(value: str, field_name: str) -> date:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback
    return parsed


def _normalized_domains(domain_ids: list[str] | None) -> list[str]:
    requested = list(dict.fromkeys(
        str(item).strip() for item in (domain_ids or []) if str(item).strip()
    ))
    if requested:
        return requested
    domains = [
        str(row.get("domain_id") or "").strip()
        for row in list_domains()
        if str(row.get("domain_id") or "").strip()
    ]
    return list(dict.fromkeys(domains))


def _load_signal_snapshots(
    start_date: str,
    end_date: str,
    domain_ids: list[str],
    universe_snapshot_id: str | None,
) -> list[dict[str, Any]]:
    clauses = ["snapshot_date>=?", "snapshot_date<=?"]
    params: list[Any] = [start_date, end_date]
    if domain_ids:
        placeholders = ",".join("?" for _ in domain_ids)
        clauses.append(f"COALESCE(domain_id, 'unassigned') IN ({placeholders})")
        params.extend(domain_ids)
    if universe_snapshot_id:
        clauses.append("universe_snapshot_id=?")
        params.append(universe_snapshot_id)
    else:
        clauses.append("universe_snapshot_id IS NULL")

    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM trade_signal_snapshot_v2 WHERE {' AND '.join(clauses)} "
            "ORDER BY snapshot_date, domain_id, stock_code",
            params,
        ).fetchall()
    finally:
        conn.close()

    snapshots: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["domain_id"] = str(item.get("domain_id") or "unassigned")
        item["score"] = _json_load(item.pop("score_json", "{}"), {})
        item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
        snapshots.append(item)
    return snapshots


def _persist_date_result(
    *,
    run_id: str,
    replay_date: str,
    domain_id: str,
    mode: str,
    signal_count: int,
    review_count: int,
    settled_count: int,
    partial_count: int,
    missing_input_count: int,
    status: str,
    quality_status: str,
    detail: dict[str, Any],
) -> dict[str, Any]:
    replay_key = f"historical_signal_replay:{replay_date}:{domain_id}:{mode}"
    now = _now()
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO historical_signal_replay_v2
            (replay_key, run_id, replay_date, domain_id, mode, signal_count,
             review_count, settled_count, partial_count, missing_input_count,
             status, quality_status, detail_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(replay_date, domain_id, mode) DO UPDATE SET
                run_id=excluded.run_id,
                signal_count=excluded.signal_count,
                review_count=excluded.review_count,
                settled_count=excluded.settled_count,
                partial_count=excluded.partial_count,
                missing_input_count=excluded.missing_input_count,
                status=excluded.status,
                quality_status=excluded.quality_status,
                detail_json=excluded.detail_json,
                updated_at=excluded.updated_at
            """,
            (
                replay_key,
                run_id,
                replay_date,
                domain_id,
                mode,
                signal_count,
                review_count,
                settled_count,
                partial_count,
                missing_input_count,
                status,
                quality_status,
                json.dumps(detail, ensure_ascii=False, sort_keys=True, default=str),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM historical_signal_replay_v2 WHERE replay_key=?",
            (replay_key,),
        ).fetchone()
    finally:
        conn.close()
    result = dict(row)
    result["detail"] = _json_load(result.pop("detail_json", "{}"), {})
    return result


def list_historical_signal_replay_results(run_id: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
    init_db()
    clauses: list[str] = []
    params: list[Any] = []
    if run_id:
        clauses.append("run_id=?")
        params.append(str(run_id).strip())
    params.append(max(1, min(int(limit), 20000)))
    conn = get_conn()
    try:
        rows = conn.execute(
            f"SELECT * FROM historical_signal_replay_v2 "
            f"{'WHERE ' + ' AND '.join(clauses) if clauses else ''} "
            "ORDER BY replay_date DESC, domain_id LIMIT ?",
            params,
        ).fetchall()
    finally:
        conn.close()
    results = []
    for row in rows:
        item = dict(row)
        item["detail"] = _json_load(item.pop("detail_json", "{}"), {})
        results.append(item)
    return results


def run_historical_signal_replay(
    *,
    run_id: str,
    start_date: str,
    end_date: str,
    domain_ids: list[str] | None = None,
    mode: str = "strict",
    horizons: list[int] | tuple[int, ...] = DEFAULT_REVIEW_HORIZONS,
    universe_snapshot_id: str | None = None,
    benchmark_code: str | None = None,
    pricing_mode: str = "hfq",
) -> dict[str, Any]:
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    normalized_mode = str(mode or "strict").strip().lower()
    if normalized_mode not in REPLAY_MODES:
        raise ValueError(f"Unsupported replay mode: {normalized_mode}")
    active_horizons = tuple(sorted({int(item) for item in horizons if int(item) > 0}))
    if not active_horizons:
        active_horizons = DEFAULT_REVIEW_HORIZONS
    if len(active_horizons) > 5:
        raise ValueError("horizons supports at most five values")

    normalized_domains = _normalized_domains(domain_ids)
    if not normalized_domains:
        raise ValueError("historical signal replay requires at least one domain")

    use_qdc = get_market_db_path(configured_only=True) is not None
    effective_benchmark = str(benchmark_code or DEFAULT_REPLAY_BENCHMARK_CODE).strip().upper()
    if use_qdc:
        from app.platform_data.query_facade import (
            get_index_daily as qdc_get_index_daily,
            get_latest_market_trade_day,
            get_open_trade_days as qdc_get_open_trade_days,
            get_stock_daily as qdc_get_stock_daily,
            normalize_qdc_index_code,
        )

        effective_benchmark = normalize_qdc_index_code(effective_benchmark)
        open_dates = qdc_get_open_trade_days(start.isoformat(), end.isoformat())
        qdc_max_day = get_latest_market_trade_day() or end.isoformat()
    else:
        open_dates = [
            str(item)[:10]
            for item in get_open_trade_dates(start.isoformat(), end.isoformat(), market="CN_A_SHARE")
        ]
        qdc_max_day = end.isoformat()
    if not open_dates:
        raise ValueError("trade calendar has no open dates in the requested range")

    snapshots = _load_signal_snapshots(
        start.isoformat(),
        end.isoformat(),
        normalized_domains,
        universe_snapshot_id,
    )
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for snapshot in snapshots:
        snapshot_date = _date10(snapshot.get("snapshot_date"))
        domain_id = str(snapshot.get("domain_id") or "unassigned")
        if snapshot_date:
            grouped.setdefault((snapshot_date, domain_id), []).append(snapshot)

    daily_cache: dict[str, list[dict[str, Any]]] = {}
    if use_qdc:
        idx_rows = qdc_get_index_daily(effective_benchmark, start.isoformat(), qdc_max_day)
        benchmark_rows = [
            {"trade_date": str(r["trade_day"]), "close": r["close"], "source_id": "qdc/qdc_market.sqlite"}
            for r in idx_rows
            if r.get("close") is not None
        ]
    else:
        benchmark_rows = _select_benchmark_rows(effective_benchmark, start.isoformat())
    date_results: list[dict[str, Any]] = []
    for replay_date in open_dates:
        for domain_id in normalized_domains:
            current_snapshots = grouped.get((replay_date, domain_id), [])
            if not current_snapshots:
                detail = {
                    "replay_version": HISTORICAL_SIGNAL_REPLAY_VERSION,
                    "source": "trade_signal_snapshot_v2",
                    "horizons": list(active_horizons),
                    "benchmark": {"code": effective_benchmark, "available": bool(benchmark_rows)},
                    "missing_reasons": ["trade_signal_snapshot_missing"],
                    "note": "未使用当前数据补造历史信号。",
                }
                saved = _persist_date_result(
                    run_id=run_id,
                    replay_date=replay_date,
                    domain_id=domain_id,
                    mode=normalized_mode,
                    signal_count=0,
                    review_count=0,
                    settled_count=0,
                    partial_count=0,
                    missing_input_count=1,
                    status="blocked" if normalized_mode == "strict" else "partial",
                    quality_status="blocked",
                    detail=detail,
                )
                date_results.append(saved)
                continue

            review_count = settled_count = partial_count = missing_input_count = 0
            missing_reasons: set[str] = set()
            for snapshot in current_snapshots:
                stock_code = str(snapshot.get("stock_code") or "").strip()
                if not stock_code:
                    missing_input_count += len(active_horizons)
                    missing_reasons.add("stock_code_missing")
                    continue
                if stock_code not in daily_cache:
                    if use_qdc:
                        try:
                            bars = qdc_get_stock_daily(stock_code, start.isoformat(), qdc_max_day, adj_mode=pricing_mode)
                        except ValueError:
                            bars = []
                        daily_cache[stock_code] = [
                            {
                                "trade_date": str(b["trade_day"]),
                                "close": b["close_hfq"] if (pricing_mode == "hfq" and b.get("close_hfq") is not None) else b["close"],
                                "source_id": "qdc/qdc_market.sqlite",
                            }
                            for b in bars
                            if b.get("close") is not None
                        ]
                    else:
                        daily_cache[stock_code] = _select_daily_rows(stock_code, replay_date)
                daily_rows = daily_cache[stock_code]
                for horizon in active_horizons:
                    review = _review_horizon(snapshot, daily_rows, horizon, benchmark_rows)
                    _persist_review(
                        snapshot,
                        review,
                        universe_snapshot_id or snapshot.get("universe_snapshot_id"),
                    )
                    review_count += 1
                    if review.get("status") == "settled":
                        settled_count += 1
                    if review.get("quality_status") != "passed":
                        partial_count += 1
                    if review.get("status") == "insufficient_data":
                        missing_input_count += 1
                    reason = str((review.get("detail") or {}).get("reason") or "").strip()
                    if reason:
                        missing_reasons.add(reason)

            status = "succeeded" if partial_count == 0 else "partial"
            quality_status = "passed" if partial_count == 0 else "partial"
            saved = _persist_date_result(
                run_id=run_id,
                replay_date=replay_date,
                domain_id=domain_id,
                mode=normalized_mode,
                signal_count=len(current_snapshots),
                review_count=review_count,
                settled_count=settled_count,
                partial_count=partial_count,
                missing_input_count=missing_input_count,
                status=status,
                quality_status=quality_status,
                detail={
                    "replay_version": HISTORICAL_SIGNAL_REPLAY_VERSION,
                    "source": "trade_signal_snapshot_v2",
                    "horizons": list(active_horizons),
                    "signal_snapshot_ids": [str(item.get("snapshot_id")) for item in current_snapshots],
                    "benchmark": {"code": effective_benchmark, "available": bool(benchmark_rows)},
                    "pricing_mode": pricing_mode if use_qdc else "raw",
                    "missing_reasons": sorted(missing_reasons),
                    "note": "仅使用信号日之后的本地有效日线计算后续收益。",
                },
            )
            date_results.append(saved)

    blocked_count = sum(item.get("status") == "blocked" for item in date_results)
    partial_date_count = sum(item.get("status") == "partial" for item in date_results)
    succeeded_count = sum(item.get("status") == "succeeded" for item in date_results)
    overall_status = "succeeded"
    if blocked_count or partial_date_count:
        overall_status = "partial"
    return {
        "status": overall_status,
        "replay_version": HISTORICAL_SIGNAL_REPLAY_VERSION,
        "mode": normalized_mode,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "open_date_count": len(open_dates),
        "domain_ids": normalized_domains,
        "horizons": list(active_horizons),
        "signal_snapshot_count": len(snapshots),
        "date_result_count": len(date_results),
        "succeeded_date_count": succeeded_count,
        "partial_date_count": partial_date_count,
        "blocked_date_count": blocked_count,
        "results": date_results,
    }


__all__ = [
    "HISTORICAL_SIGNAL_REPLAY_VERSION",
    "REPLAY_MODES",
    "list_historical_signal_replay_results",
    "run_historical_signal_replay",
]
