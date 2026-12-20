from __future__ import annotations

from datetime import date
from typing import Any

from app.db.connection import get_conn, get_market_db_path, init_db
from app.market_universe.scope import resolve_universe_scope
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    _legacy_universe_table_is_empty,
)


_STRICT_DAILY_QUALITIES = ("verified", "passed")
_STRICT_STATE_QUALITIES = ("verified", "passed")
_CALENDAR_MARKET_BY_UNIVERSE_MARKET = {"A_SHARE": "CN_A_SHARE"}
_VALUATION_POLICIES = {"strict_range", "carry_forward_last_close"}


def _parse_date(value: str | None, *, field_name: str) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}: {value!r}") from exc


def _check(
    check_id: str,
    label: str,
    passed: bool,
    *,
    observed: Any = None,
    expected: Any = None,
    detail: str,
    blocking_reason: str | None = None,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "label": label,
        "status": "passed" if passed else "blocked",
        "observed": observed,
        "expected": expected,
        "detail": detail,
        "blocking_reason": None if passed else blocking_reason or check_id,
    }


def _state_coverage(snapshot_id: str, as_of_date: str) -> dict[str, int]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            WITH included AS (
                SELECT stock_code
                FROM market_universe_member_v2
                WHERE snapshot_id=? AND is_included=1 AND is_tradable=1
            ), ranked_history AS (
                SELECT h.stock_code, h.canonical_name, h.list_status, h.is_st,
                       h.is_suspended, h.quality_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY h.stock_code
                           ORDER BY CASE LOWER(COALESCE(h.quality_status, 'unknown'))
                               WHEN 'verified' THEN 0
                               WHEN 'passed' THEN 1
                               WHEN 'ok' THEN 2
                               WHEN 'warning' THEN 3
                               WHEN 'degraded' THEN 4
                               ELSE 5 END,
                               h.fetched_at DESC, h.source_id ASC
                       ) AS row_rank
                FROM stock_master_history_v2 h
                JOIN included i ON i.stock_code=h.stock_code
                WHERE h.as_of_date=?
            )
            SELECT
                (SELECT COUNT(*) FROM included) AS member_count,
                COUNT(r.stock_code) AS observed_count,
                SUM(CASE WHEN LOWER(COALESCE(r.quality_status, 'unknown')) IN ('verified', 'passed')
                              AND r.list_status IS NOT NULL AND r.list_status<>''
                              AND r.is_st IS NOT NULL AND r.is_suspended IS NOT NULL
                         THEN 1 ELSE 0 END) AS strict_count
            FROM ranked_history r
            WHERE r.row_rank=1
            """,
            (snapshot_id, as_of_date),
        ).fetchone()
    finally:
        conn.close()
    return {
        "member_count": int(row["member_count"] or 0) if row else 0,
        "observed_count": int(row["observed_count"] or 0) if row else 0,
        "strict_count": int(row["strict_count"] or 0) if row else 0,
    }


def _daily_coverage(
    snapshot_id: str,
    *,
    start_date: str,
    end_date: str,
    calendar_market: str,
) -> dict[str, int]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            WITH included AS (
                SELECT stock_code
                FROM market_universe_member_v2
                WHERE snapshot_id=? AND is_included=1 AND is_tradable=1
            ), open_dates AS (
                SELECT DISTINCT trade_date
                FROM trade_calendar_v2
                WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=?
            ), ranked_daily AS (
                SELECT d.stock_code, d.trade_date, d.close, d.quality_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY d.stock_code, d.trade_date
                           ORDER BY CASE LOWER(COALESCE(d.quality_status, 'unknown'))
                               WHEN 'verified' THEN 0
                               WHEN 'passed' THEN 1
                               WHEN 'ok' THEN 2
                               WHEN 'warning' THEN 3
                               WHEN 'degraded' THEN 4
                               ELSE 5 END,
                               d.fetched_at DESC, d.source_id ASC
                       ) AS row_rank
                FROM stock_daily_v2 d
                JOIN included i ON i.stock_code=d.stock_code
                JOIN open_dates o ON o.trade_date=d.trade_date
            ), chosen AS (
                SELECT stock_code, trade_date, close, quality_status
                FROM ranked_daily
                WHERE row_rank=1
            )
            SELECT
                (SELECT COUNT(*) FROM included) AS member_count,
                (SELECT COUNT(*) FROM open_dates) AS open_date_count,
                COUNT(*) AS observed_pair_count,
                SUM(CASE WHEN close IS NOT NULL
                              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
                         THEN 1 ELSE 0 END) AS strict_pair_count,
                SUM(CASE WHEN trade_date=? AND close IS NOT NULL
                              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('verified', 'passed')
                         THEN 1 ELSE 0 END) AS strict_entry_count
            FROM chosen
            """,
            (snapshot_id, calendar_market, start_date, end_date, start_date),
        ).fetchone()
    finally:
        conn.close()
    return {
        "member_count": int(row["member_count"] or 0) if row else 0,
        "open_date_count": int(row["open_date_count"] or 0) if row else 0,
        "observed_pair_count": int(row["observed_pair_count"] or 0) if row else 0,
        "strict_pair_count": int(row["strict_pair_count"] or 0) if row else 0,
        "strict_entry_count": int(row["strict_entry_count"] or 0) if row else 0,
    }


def _carry_forward_coverage(
    snapshot_id: str,
    *,
    start_date: str,
    end_date: str,
    calendar_market: str,
) -> dict[str, int]:
    """Check that every executable member has at least one real close to mark.

    Daily gaps are expected under V1 when a member is suspended. The executor
    carries the last observed close in the valuation layer and keeps the gap
    visible; this check only blocks a member with no real close anywhere in the
    requested window.
    """

    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            WITH included AS (
                SELECT stock_code
                FROM market_universe_member_v2
                WHERE snapshot_id=? AND is_included=1 AND is_tradable=1
            ), open_dates AS (
                SELECT DISTINCT trade_date
                FROM trade_calendar_v2
                WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=?
            ), priced AS (
                SELECT DISTINCT d.stock_code
                FROM stock_daily_v2 d
                JOIN included i ON i.stock_code=d.stock_code
                JOIN open_dates o ON o.trade_date=d.trade_date
                WHERE d.close IS NOT NULL
                  AND LOWER(COALESCE(d.quality_status, 'unknown')) IN ('verified', 'passed')
            )
            SELECT
                (SELECT COUNT(*) FROM included) AS member_count,
                (SELECT COUNT(*) FROM open_dates) AS open_date_count,
                COUNT(*) AS priced_member_count
            FROM priced
            """,
            (snapshot_id, calendar_market, start_date, end_date),
        ).fetchone()
    finally:
        conn.close()
    return {
        "member_count": int(row["member_count"] or 0) if row else 0,
        "open_date_count": int(row["open_date_count"] or 0) if row else 0,
        "priced_member_count": int(row["priced_member_count"] or 0) if row else 0,
    }


def _source_date_coverage(
    *,
    start_date: str,
    end_date: str,
    calendar_market: str,
) -> dict[str, int]:
    """Ensure the requested interval has source observations on every day.

    V1 may carry a mark for an individual suspended member, but it must not
    carry the whole basket across a period where the daily source stopped
    publishing. This separates a member-level suspension gap from a stale
    dataset or an accidentally overlong end date.
    """

    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            WITH open_dates AS (
                SELECT DISTINCT trade_date
                FROM trade_calendar_v2
                WHERE market=? AND is_open=1 AND trade_date>=? AND trade_date<=?
            ), source_dates AS (
                SELECT DISTINCT d.trade_date
                FROM stock_daily_v2 d
                JOIN open_dates o ON o.trade_date=d.trade_date
                WHERE d.close IS NOT NULL
                  AND LOWER(COALESCE(d.quality_status, 'unknown')) IN ('verified', 'passed')
            )
            SELECT
                (SELECT COUNT(*) FROM open_dates) AS open_date_count,
                (SELECT COUNT(*) FROM source_dates) AS source_date_count,
                (SELECT MIN(trade_date) FROM source_dates) AS first_source_date,
                (SELECT MAX(trade_date) FROM source_dates) AS last_source_date
            """,
            (calendar_market, start_date, end_date),
        ).fetchone()
    finally:
        conn.close()
    return {
        "open_date_count": int(row["open_date_count"] or 0) if row else 0,
        "source_date_count": int(row["source_date_count"] or 0) if row else 0,
        "first_source_date": str(row["first_source_date"] or "") if row else "",
        "last_source_date": str(row["last_source_date"] or "") if row else "",
    }


def _get_qdc_backtest_readiness(
    universe_snapshot_id: str | None,
    *,
    entry_date: str | None = None,
    end_date: str | None = None,
    valuation_policy: str = "carry_forward_last_close",
    symbols: list[str] | None = None,
) -> dict[str, Any]:
    from app.platform_data.query_facade import (
        get_latest_market_trade_day,
        get_open_trade_days,
        get_source_observed_days,
        get_tradable_universe,
        resolve_instrument,
    )

    snap_date = None
    if universe_snapshot_id and str(universe_snapshot_id).startswith("qdc_universe:"):
        snap_date = str(universe_snapshot_id).split(":", 1)[1].strip()[:10]
    latest_day = get_latest_market_trade_day()
    start = _parse_date(entry_date or snap_date or latest_day, field_name="entry_date") if (entry_date or snap_date or latest_day) else None
    finish = _parse_date(end_date or latest_day or start, field_name="end_date") if (end_date or latest_day or start) else None
    if not start or not finish:
        return {"ok": False, "data": None, "error": "QDC market store has no available trading dates"}
    if finish < start:
        return {"ok": False, "data": None, "error": "end_date must be on or after entry_date"}

    effective_snap_id = (
        str(universe_snapshot_id).strip()
        if universe_snapshot_id and str(universe_snapshot_id).startswith("qdc_universe:")
        else QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    )
    open_dates = get_open_trade_days(start, finish)
    source_dates = get_source_observed_days(start, finish)
    source_set = set(source_dates)
    missing_source_dates = [d for d in open_dates if d not in source_set]

    if symbols:
        valid_members = []
        for sym in symbols:
            try:
                inst = resolve_instrument(sym)
            except ValueError:
                continue
            if not inst.get("listing_date") or str(inst["listing_date"]) <= start:
                valid_members.append(inst)
        member_count = len(valid_members)
        universe_mode = "custom_qdc_basket"
    else:
        tradable = get_tradable_universe(start)
        member_count = len(tradable)
        universe_mode = "qdc_tradable_universe"

    checks: list[dict[str, Any]] = [
        _check(
            "qdc_trading_calendar_coverage",
            "QDC trading calendar coverage",
            len(open_dates) > 0,
            observed={"open_date_count": len(open_dates), "first_open_date": open_dates[0] if open_dates else None, "last_open_date": open_dates[-1] if open_dates else None},
            expected="at least one confirmed SSE open trading date",
            detail="Trading calendar is read strictly from qdc_market.sqlite trade_calendar.",
            blocking_reason="trading_calendar_coverage_missing",
        ),
        _check(
            "qdc_tradable_universe",
            "QDC tradable basket / universe at entry_date",
            member_count > 0,
            observed={"mode": universe_mode, "member_count": member_count, "entry_date": start},
            expected="at least one listed A-share instrument with listing_date <= entry_date",
            detail="Instruments are validated against qdc_market.sqlite instrument_identity without relying on legacy market_universe_snapshot_v2.",
            blocking_reason="qdc_tradable_universe_empty",
        ),
        _check(
            "valuation_source_date_coverage",
            "QDC daily bar observations cover every requested open date",
            len(open_dates) > 0 and len(missing_source_dates) == 0,
            observed={"open_date_count": len(open_dates), "source_date_count": len(source_dates), "missing_dates": missing_source_dates[:10]},
            expected={"source_date_count": len(open_dates)},
            detail="Every open trading day in the requested window must have observed stock_daily rows in qdc_market.sqlite (no whole-market forward-fill).",
            blocking_reason="valuation_source_date_coverage_incomplete",
        ),
    ]
    blocking_reasons = [str(item["blocking_reason"]) for item in checks if item["status"] != "passed"]
    scope = {
        "status": QDC_NATIVE_SCOPE_STATUS,
        "universe_snapshot_id": effective_snap_id,
        "is_strict": True,
        "resolution_mode": "qdc_native",
        "snapshot": {
            "snapshot_id": effective_snap_id,
            "as_of_date": start,
            "rule_id": "QDC_TRADABLE_A",
            "rule_version": "qdc_v1",
            "market": "A_SHARE",
            "quality_status": "verified",
            "state_quality_status": "verified",
            "member_count": member_count,
        },
    }
    return {
        "ok": True,
        "data": {
            "status": "ready" if not blocking_reasons else "blocked",
            "strict_ready": not blocking_reasons,
            "universe_scope": scope,
            "entry_date": start,
            "end_date": finish,
            "calendar_market": "CN_A_SHARE",
            "valuation_policy": valuation_policy,
            "source_mode": "qdc_market",
            "checks": checks,
            "blocking_reasons": blocking_reasons,
            "execution_policy": "allow_static_backtest_qdc" if not blocking_reasons else "no_run_created",
        },
        "error": None,
    }


def get_backtest_readiness(
    universe_snapshot_id: str | None,
    *,
    entry_date: str | None = None,
    end_date: str | None = None,
    valuation_policy: str = "strict_range",
    symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Audit whether a static, point-in-time V2 backtest may begin.

    This is a hard preflight only. It neither creates a backtest run nor reads a
    live/legacy market-data fallback. The future executor must refuse to run
    whenever ``strict_ready`` is false.
    """
    if valuation_policy not in _VALUATION_POLICIES:
        return {"ok": False, "data": None, "error": f"Unsupported valuation_policy: {valuation_policy}"}
    if get_market_db_path(configured_only=True) is not None and (
        not universe_snapshot_id
        or str(universe_snapshot_id).startswith("qdc_universe:")
        or str(universe_snapshot_id).strip() == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
        or _legacy_universe_table_is_empty()
    ):
        return _get_qdc_backtest_readiness(
            universe_snapshot_id,
            entry_date=entry_date,
            end_date=end_date,
            valuation_policy=valuation_policy,
            symbols=symbols,
        )
    scope = resolve_universe_scope(universe_snapshot_id)
    snapshot = scope.get("snapshot") or {}
    checks: list[dict[str, Any]] = []

    if scope.get("status") != "resolved":
        checks.append(
            _check(
                "explicit_scope",
                "Explicit completed universe snapshot",
                False,
                observed=scope.get("status"),
                expected="resolved BACKTEST_A snapshot",
                detail="Backtests never select the latest universe implicitly.",
                blocking_reason=f"universe_scope_{scope.get('status')}",
            )
        )
        return {
            "ok": True,
            "data": {
                "status": "blocked",
                "strict_ready": False,
                "universe_scope": scope,
                "checks": checks,
                "blocking_reasons": [checks[0]["blocking_reason"]],
                "execution_policy": "no_run_created",
            },
            "error": None,
        }

    snapshot_date = str(snapshot.get("as_of_date") or "")
    start = _parse_date(entry_date, field_name="entry_date") if entry_date else snapshot_date
    finish = _parse_date(end_date, field_name="end_date") if end_date else start
    if not snapshot_date:
        return {"ok": False, "data": {"universe_scope": scope}, "error": "Universe snapshot is missing as_of_date"}
    if finish < start:
        return {"ok": False, "data": {"universe_scope": scope}, "error": "end_date must be on or after entry_date"}

    checks.append(
        _check(
            "backtest_rule",
            "Backtest universe rule",
            str(snapshot.get("rule_id") or "") == "BACKTEST_A",
            observed=snapshot.get("rule_id"),
            expected="BACKTEST_A",
            detail="The first executor only accepts a point-in-time BACKTEST_A member set.",
            blocking_reason="universe_rule_not_backtest_a",
        )
    )
    checks.append(
        _check(
            "strict_universe_state",
            "Strict historical universe state",
            bool(scope.get("is_strict")),
            observed={
                "snapshot_quality_status": snapshot.get("quality_status"),
                "state_quality_status": snapshot.get("state_quality_status"),
            },
            expected={"snapshot_quality_status": "verified", "state_quality_status": "verified"},
            detail="A completed structural snapshot is insufficient without verified point-in-time state evidence.",
            blocking_reason="universe_scope_not_strict",
        )
    )
    checks.append(
        _check(
            "entry_date_alignment",
            "Entry date equals universe business date",
            start == snapshot_date,
            observed=start,
            expected=snapshot_date,
            detail="The baseline executor is a static basket replay and may only use information known on the snapshot date.",
            blocking_reason="entry_date_not_equal_universe_as_of_date",
        )
    )

    snapshot_id = str(scope.get("universe_snapshot_id") or "")
    state = _state_coverage(snapshot_id, snapshot_date)
    state_expected = state["member_count"]
    checks.append(
        _check(
            "historical_state_coverage",
            "Verified historical state coverage for executable members",
            state_expected > 0 and state["strict_count"] == state_expected,
            observed=state,
            expected={"strict_count": state_expected},
            detail="Each entry-executable member requires a same-date, passed/verified state record with list, ST and suspension fields. Non-executable historical members remain visible in the raw universe but do not enter the executable price grid.",
            blocking_reason="historical_state_coverage_incomplete",
        )
    )

    universe_market = str(snapshot.get("market") or "A_SHARE")
    calendar_market = _CALENDAR_MARKET_BY_UNIVERSE_MARKET.get(universe_market, universe_market)
    daily = _daily_coverage(snapshot_id, start_date=start, end_date=finish, calendar_market=calendar_market)
    expected_pairs = daily["member_count"] * daily["open_date_count"]
    checks.append(
        _check(
            "trading_calendar_coverage",
            "Trading calendar coverage",
            daily["open_date_count"] > 0,
            observed={"market": calendar_market, "open_date_count": daily["open_date_count"]},
            expected="at least one open trading date in requested range",
            detail="Price coverage is evaluated only against V2 open trading days.",
            blocking_reason="trading_calendar_coverage_missing",
        )
    )
    checks.append(
        _check(
            "entry_price_coverage",
            "Strict entry-price coverage for executable members",
            daily["member_count"] > 0 and daily["strict_entry_count"] == daily["member_count"],
            observed={"strict_entry_count": daily["strict_entry_count"], "member_count": daily["member_count"]},
            expected={"strict_entry_count": daily["member_count"]},
            detail="Every entry-executable member needs one passed/verified V2 close on the entry date.",
            blocking_reason="entry_price_coverage_incomplete",
        )
    )
    if valuation_policy == "strict_range":
        checks.append(
            _check(
                "range_price_coverage",
                "Strict range-price coverage for executable members",
                expected_pairs > 0 and daily["strict_pair_count"] == expected_pairs,
                observed={"strict_pair_count": daily["strict_pair_count"], "expected_pair_count": expected_pairs},
                expected={"strict_pair_count": expected_pairs},
                detail="Strict mode requires complete passed/verified executable-member-day prices for every V2 open day in range.",
                blocking_reason="range_price_coverage_incomplete",
            )
        )
    else:
        source_dates = _source_date_coverage(
            start_date=start,
            end_date=finish,
            calendar_market=calendar_market,
        )
        checks.append(
            _check(
                "valuation_source_date_coverage",
                "Source observations cover every requested trading date",
                source_dates["open_date_count"] > 0
                and source_dates["source_date_count"] == source_dates["open_date_count"],
                observed=source_dates,
                expected={"source_date_count": source_dates["open_date_count"]},
                detail="V1 carries a mark only for an individual suspension gap; it never carries the entire basket across dates where the daily source has no observation.",
                blocking_reason="valuation_source_date_coverage_incomplete",
            )
        )
        valuation = _carry_forward_coverage(
            snapshot_id,
            start_date=start,
            end_date=finish,
            calendar_market=calendar_market,
        )
        checks.append(
            _check(
                "valuation_price_coverage",
                "Real price anchor for every executable member",
                valuation["member_count"] > 0
                and valuation["priced_member_count"] == valuation["member_count"],
                observed=valuation,
                expected={"priced_member_count": valuation["member_count"]},
                detail="V1 permits suspension gaps only when each member has at least one real close to anchor the valuation layer.",
                blocking_reason="valuation_anchor_coverage_incomplete",
            )
        )

    blocking_reasons = [str(item["blocking_reason"]) for item in checks if item["status"] != "passed"]
    return {
        "ok": True,
        "data": {
            "status": "ready" if not blocking_reasons else "blocked",
            "strict_ready": not blocking_reasons,
            "universe_scope": scope,
            "entry_date": start,
            "end_date": finish,
            "calendar_market": calendar_market,
            "valuation_policy": valuation_policy,
            "checks": checks,
            "blocking_reasons": blocking_reasons,
            "execution_policy": (
                "allow_static_backtest" if not blocking_reasons and valuation_policy == "strict_range"
                else "allow_static_backtest_with_valuation" if not blocking_reasons
                else "no_run_created"
            ),
        },
        "error": None,
    }
