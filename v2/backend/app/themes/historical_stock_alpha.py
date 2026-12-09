"""Historical, date-bounded stock Alpha snapshot preparation and backfill."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.data_history.stock_daily import (
    ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES,
    STOCK_DAILY_SOURCE_SUSPENSION_CARRY_FORWARD,
    select_stock_daily_facts,
)
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, get_domain_history_metadata, load_domain_chain
from app.evidence.repository import persist_stock_score_evidence
from app.market_universe.scope import resolve_universe_scope
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.scoring.snapshots import persist_stock_score_snapshot
from app.scoring.context import StockEvaluationContext
from app.object_graph.service import domain_context
from app.stock_research.evaluation import evaluate_stock


HISTORICAL_STOCK_ALPHA_BACKFILL_VERSION = "historical_stock_alpha_backfill_v1"
PRIMARY_STOCK_DAILY_SOURCE = "v2/stock_daily_v2"
PRIMARY_FINANCIAL_SOURCE = "tushare/fina_indicator"
QUALITY_STATUSES = ("passed", "verified", "ready")
REQUIRED_FINANCIAL_FIELDS = ("netprofit_yoy", "debt_to_assets")


def _parse_date(value: str, field_name: str) -> str:
    try:
        return date.fromisoformat(str(value or "")[:10]).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _target_history_dates(trade_date: str, lookback_sessions: int) -> list[str]:
    target = date.fromisoformat(trade_date)
    calendar_start = (target - timedelta(days=max(90, lookback_sessions * 4))).isoformat()
    values = get_open_trade_dates(calendar_start, trade_date, market="CN_A_SHARE")
    return [str(value)[:10] for value in values][-lookback_sessions:]


def _placeholders(values: list[str]) -> str:
    return ",".join("?" for _ in values)


def _load_mapping(domain_id: str) -> dict[str, dict[str, Any]]:
    nodes = [
        node
        for node in flatten_chain_nodes(load_domain_chain(domain_id))
        if int(node.get("layer") or 0) >= 2 and node.get("a_share_tickers")
    ]
    mapping: dict[str, dict[str, Any]] = {}
    for node in nodes:
        tickers = list(node.get("a_share_tickers") or [])
        names = list(node.get("a_share_names") or [])
        for index, raw_code in enumerate(tickers):
            code = str(raw_code or "").strip()
            if code and code not in mapping:
                mapped_node = dict(node)
                mapped_node["mapped_stock_name"] = names[index] if index < len(names) else None
                mapping[code] = mapped_node
    return mapping


def _load_executable_codes(
    conn: sqlite3.Connection,
    stock_codes: list[str],
    universe_snapshot_id: str,
) -> set[str]:
    if not stock_codes:
        return set()
    rows = conn.execute(
        f"""
        SELECT DISTINCT stock_code
        FROM market_universe_member_v2
        WHERE snapshot_id=?
          AND is_included=1
          AND is_tradable=1
          AND stock_code IN ({_placeholders(stock_codes)})
        """,
        [universe_snapshot_id, *stock_codes],
    ).fetchall()
    return {str(row["stock_code"]) for row in rows}


def _load_daily_rows(
    conn: sqlite3.Connection,
    stock_codes: list[str],
    history_dates: list[str],
) -> dict[str, list[dict[str, Any]]]:
    if not stock_codes or not history_dates:
        return {}
    rows = conn.execute(
        f"""
        SELECT * FROM stock_daily_v2
        WHERE source_id IN ({_placeholders(list(ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES))})
          AND quality_status IN ({_placeholders(list(QUALITY_STATUSES))})
          AND stock_code IN ({_placeholders(stock_codes)})
          AND trade_date IN ({_placeholders(history_dates)})
        ORDER BY stock_code, trade_date DESC
        """,
        [*ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES, *QUALITY_STATUSES, *stock_codes, *history_dates],
    ).fetchall()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in select_stock_daily_facts(rows):
        item = dict(row)
        grouped.setdefault(str(item["stock_code"]), []).append(item)
    return grouped


def _load_financial_rows(
    conn: sqlite3.Connection,
    stock_codes: list[str],
    trade_date: str,
) -> dict[str, dict[str, Any]]:
    if not stock_codes:
        return {}
    rows = conn.execute(
        f"""
        SELECT * FROM stock_financial_v2
        WHERE source_id=?
          AND quality_status IN ({_placeholders(list(QUALITY_STATUSES))})
          AND stock_code IN ({_placeholders(stock_codes)})
          AND announce_date IS NOT NULL
          AND announce_date<=?
        ORDER BY stock_code, announce_date DESC, report_period DESC
        """,
        [PRIMARY_FINANCIAL_SOURCE, *QUALITY_STATUSES, *stock_codes, trade_date],
    ).fetchall()
    selected: dict[str, dict[str, Any]] = {}
    for row in rows:
        item = dict(row)
        selected.setdefault(str(item["stock_code"]), item)
    return selected


def _load_confirmed_financial_cells() -> set[tuple[str, str, str]]:
    return {
        (
            str(item.get("stock_code") or "").strip(),
            str(item.get("report_period") or "").strip(),
            str(item.get("field") or "").strip(),
        )
        for item in list_confirmed_financial_exemption_cells()
        if item.get("stock_code") and item.get("report_period") and item.get("field")
    }


def _load_existing_codes(
    conn: sqlite3.Connection,
    stock_codes: list[str],
    trade_date: str,
    universe_snapshot_id: str,
    domain_id: str,
) -> set[str]:
    if not stock_codes:
        return set()
    nodes, fingerprint = domain_context(domain_id)
    rows = conn.execute(
        f"""
        SELECT stock_code, chain_node_id FROM stock_score_snapshot_v2
        WHERE snapshot_date=?
          AND score_version=? AND score_kind='research_fit'
          AND domain_id=? AND config_hash=? AND analysis_cutoff<=?
          AND universe_snapshot_id=?
          AND scope_status IN ('resolved', 'verified', 'ready')
          AND stock_code IN ({_placeholders(stock_codes)})
        """,
        [trade_date, STOCK_ALPHA_SCORE_VERSION, domain_id, fingerprint, f"{trade_date}T15:59:59+00:00", universe_snapshot_id, *stock_codes],
    ).fetchall()
    existing = {(row["stock_code"], row["chain_node_id"]) for row in rows}
    return {code for code in stock_codes if all((code, node["node_id"]) in existing for node in nodes if int(node.get("layer") or 0) >= 2 and not node.get("children")
            if code in {str(value).split(".")[0] for value in node.get("a_share_tickers") or []})}


def _return_between(latest: float | None, older: float | None) -> float | None:
    if latest is None or older in (None, 0):
        return None
    return round((latest - older) / older * 100, 4)


def _as_float(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _build_profile(
    stock_code: str,
    daily_rows: list[dict[str, Any]],
    financial_row: dict[str, Any],
    trade_date: str,
) -> dict[str, Any]:
    latest = daily_rows[0]
    daily_source_ids = sorted({str(row.get("source_id") or "") for row in daily_rows if row.get("source_id")})
    daily_quality_flags = ["historical_local", "target_date_bounded"]
    if STOCK_DAILY_SOURCE_SUSPENSION_CARRY_FORWARD in daily_source_ids:
        daily_quality_flags.append("suspension_carry_forward")
    closes = [_as_float(row.get("close")) for row in daily_rows]
    closes = [value for value in closes if value is not None]
    latest_close = _as_float(latest.get("close"))
    daily_summary = {
        "latest_date": str(latest.get("trade_date") or "")[:10],
        "latest_close": latest_close,
        "latest_pct_change": _as_float(latest.get("pct_change")),
        "return_20d": _return_between(latest_close, _as_float(daily_rows[19].get("close"))),
        "return_60d": None,
        "high_in_window": max(closes) if closes else None,
        "low_in_window": min(closes) if closes else None,
        "recent_rows": daily_rows[:10],
    }
    financial_summary = {
        "report_period": financial_row.get("report_period"),
        "publish_date": financial_row.get("announce_date"),
        "roe": _as_float(financial_row.get("roe")),
        "grossprofit_margin": _as_float(financial_row.get("grossprofit_margin")),
        "netprofit_margin": _as_float(financial_row.get("netprofit_margin")),
        "debt_to_assets": _as_float(financial_row.get("debt_to_assets")),
        "or_yoy": _as_float(financial_row.get("revenue_yoy")),
        "netprofit_yoy": _as_float(financial_row.get("netprofit_yoy")),
    }
    return {
        "symbol": stock_code,
        "profile_at": f"{trade_date}T16:00:00+08:00",
        "status": "passed",
        "identity": {"stock_code": stock_code, "stock_name": latest.get("stock_name")},
        "quote": {
            "stock_code": stock_code,
            "stock_name": latest.get("stock_name"),
            "price": latest_close,
            "pct_change": _as_float(latest.get("pct_change")),
            "amount": _as_float(latest.get("amount")),
            "raw_row": latest,
        },
        "daily_summary": daily_summary,
        "financial_summary": financial_summary,
        "source_summary": [
            {
                "label": "stock_daily",
                "ok": True,
                "source_id": daily_source_ids[0] if len(daily_source_ids) == 1 else "multiple",
                "source_ids": daily_source_ids,
                "latest_date": trade_date,
                "is_fallback": False,
                "quality_flags": daily_quality_flags,
            },
            {
                "label": "financial",
                "ok": True,
                "source_id": PRIMARY_FINANCIAL_SOURCE,
                "latest_date": financial_row.get("announce_date"),
                "is_fallback": False,
                "quality_flags": ["historical_local", "announce_date_bounded"],
            },
        ],
        "quality_flags": daily_quality_flags,
    }


def _prepare(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    if lookback_sessions < 20 or lookback_sessions > 120:
        raise ValueError("lookback_sessions must be between 20 and 120")
    init_db()
    history = get_domain_history_metadata(domain_id)
    history_reasons = list(history.get("blocking_reasons") or [])
    if history.get("effective_from") and trade_date < str(history["effective_from"]):
        history_reasons.append("domain_config_not_effective_on_target")

    scope = resolve_universe_scope(universe_snapshot_id)
    mapping_all = _load_mapping(domain_id)
    mapped_stock_codes = sorted(mapping_all)
    history_dates = _target_history_dates(trade_date, lookback_sessions)

    conn = get_conn()
    try:
        executable_codes = _load_executable_codes(conn, mapped_stock_codes, universe_snapshot_id)
        mapping = {code: mapping_all[code] for code in sorted(executable_codes)}
        stock_codes = sorted(mapping)
        daily_by_stock = _load_daily_rows(conn, stock_codes, history_dates)
        financial_by_stock = _load_financial_rows(conn, stock_codes, trade_date)
        confirmed_financial_cells = _load_confirmed_financial_cells()
        existing_codes = _load_existing_codes(conn, stock_codes, trade_date, universe_snapshot_id, domain_id)
    finally:
        conn.close()

    daily_missing: list[str] = []
    financial_missing: list[str] = []
    incomplete_financial: list[str] = []
    financial_boundary: dict[str, dict[str, Any]] = {}
    profiles: dict[str, dict[str, Any]] = {}
    for code in stock_codes:
        rows = daily_by_stock.get(code) or []
        observed_dates = {str(row.get("trade_date") or "")[:10] for row in rows}
        daily_missing.extend(f"{trade_date}:{code}" for trade_date in history_dates if trade_date not in observed_dates)
        financial = financial_by_stock.get(code)
        if not financial:
            financial_missing.append(code)
            continue
        missing_fields = [field for field in REQUIRED_FINANCIAL_FIELDS if financial.get(field) is None]
        if missing_fields:
            report_period = str(financial.get("report_period") or "")
            boundary_fields = [
                field
                for field in missing_fields
                if (code, report_period, field) in confirmed_financial_cells
            ]
            unresolved_fields = [field for field in missing_fields if field not in boundary_fields]
            if boundary_fields:
                financial_boundary[code] = {
                    "report_period": report_period,
                    "fields": boundary_fields,
                }
            if unresolved_fields:
                incomplete_financial.append(f"{code}:{','.join(unresolved_fields)}")
                continue
            if boundary_fields:
                continue
        if len(rows) >= lookback_sessions and not any(item.startswith(f"{trade_date}:") for item in daily_missing):
            profile = _build_profile(code, rows[:lookback_sessions], financial, trade_date)
            mapped_name = mapping[code].get("mapped_stock_name")
            if mapped_name:
                profile["identity"]["stock_name"] = mapped_name
                profile["quote"]["stock_name"] = mapped_name
            profiles[code] = profile

    blocking_reasons: list[str] = []
    if history_reasons:
        blocking_reasons.append("domain_config_history_incomplete")
    if not scope.get("is_strict"):
        blocking_reasons.append("universe_scope_not_strict")
    if daily_missing:
        blocking_reasons.append("stock_daily_lookback_incomplete")
    if financial_missing or incomplete_financial:
        blocking_reasons.append("financial_asof_coverage_incomplete")

    scoring_stock_codes = [code for code in stock_codes if code not in financial_boundary]
    existing_codes = existing_codes.intersection(scoring_stock_codes)

    layers = [
        {
            "key": "domain_config_history",
            "label": "domain config history",
            "status": "passed" if not history_reasons else "blocked",
            "expected_count": 1,
            "covered_count": 1 if not history_reasons else 0,
            "missing_items": history_reasons,
            "effective_from": history.get("effective_from"),
            "config_version": history.get("config_version"),
            "chain_version": history.get("chain_version"),
        },
        {
            "key": "universe_scope",
            "label": "strict universe scope",
            "status": "passed" if scope.get("is_strict") else "blocked",
            "expected_count": 1,
            "covered_count": 1 if scope.get("is_strict") else 0,
            "missing_items": [] if scope.get("is_strict") else [str(scope.get("status") or "scope_not_strict")],
            "scope": scope.get("snapshot"),
        },
        {
            "key": "stock_daily_lookback",
            "label": "historical stock daily lookback",
            "status": "passed" if not daily_missing else ("partial" if len(daily_missing) < len(stock_codes) * len(history_dates) else "blocked"),
            "expected_count": len(stock_codes) * len(history_dates),
            "covered_count": len(stock_codes) * len(history_dates) - len(daily_missing),
            "missing_items": daily_missing[:200],
            "source_id": PRIMARY_STOCK_DAILY_SOURCE,
            "lookback_dates": history_dates,
        },
        {
            "key": "financial_asof",
            "label": "financial facts known by target date",
            "status": "passed" if not financial_missing and not incomplete_financial else ("partial" if len(financial_by_stock) else "blocked"),
            "expected_count": len(stock_codes),
            "covered_count": len(stock_codes) - len(financial_missing) - len(incomplete_financial),
            "missing_items": financial_missing + incomplete_financial,
            "excluded_boundary_stock_codes": sorted(financial_boundary),
            "excluded_boundary_fields": financial_boundary,
            "source_id": PRIMARY_FINANCIAL_SOURCE,
            "required_fields": list(REQUIRED_FINANCIAL_FIELDS),
        },
        {
            "key": "stock_score_snapshot",
            "label": "existing historical stock Alpha snapshot",
            "status": "passed" if len(existing_codes) == len(scoring_stock_codes) else ("partial" if existing_codes else "blocked"),
            "required_for_strict": False,
            "expected_count": len(scoring_stock_codes),
            "covered_count": len(existing_codes),
            "missing_items": sorted(set(scoring_stock_codes) - existing_codes),
            "score_version": STOCK_ALPHA_SCORE_VERSION,
            "universe_snapshot_id": universe_snapshot_id,
        },
    ]
    status = "strict_ready" if not blocking_reasons else ("partial" if any(item["status"] == "partial" for item in layers) else "blocked")
    plan = {
        "backfill_version": HISTORICAL_STOCK_ALPHA_BACKFILL_VERSION,
        "trade_date": trade_date,
        "domain_id": domain_id,
        "universe_snapshot_id": universe_snapshot_id,
        "lookback_sessions": lookback_sessions,
        "status": status,
        "strict_ready": not blocking_reasons,
        "blocking_reasons": list(dict.fromkeys(blocking_reasons)),
        "stock_count": len(stock_codes),
        "score_stock_count": len(scoring_stock_codes),
        "mapped_stock_count": len(mapped_stock_codes),
        "excluded_stock_codes": sorted(set(mapped_stock_codes) - set(stock_codes)),
        "excluded_boundary_stock_codes": sorted(financial_boundary),
        "excluded_boundary_fields": financial_boundary,
        "stock_codes": stock_codes,
        "layers": layers,
        "writes_performed": False,
        "future_data_used": False,
        "idempotent": True,
    }
    return plan, profiles, mapping


def inspect_historical_stock_alpha_backfill(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
) -> dict[str, Any]:
    """Return a read-only, strict historical input and existing-row audit."""
    target = _parse_date(trade_date, "trade_date")
    domain = str(domain_id or "").strip()
    scope = str(universe_snapshot_id or "").strip()
    if not domain:
        raise ValueError("domain_id is required")
    if not scope:
        raise ValueError("universe_snapshot_id is required")
    plan, _, _ = _prepare(
        trade_date=target,
        domain_id=domain,
        universe_snapshot_id=scope,
        lookback_sessions=lookback_sessions,
    )
    return plan


def run_historical_stock_alpha_backfill(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
    persist: bool = False,
) -> dict[str, Any]:
    """Prepare or persist historical Alpha snapshots with an explicit write switch."""
    target = _parse_date(trade_date, "trade_date")
    domain = str(domain_id or "").strip()
    scope = str(universe_snapshot_id or "").strip()
    if not domain:
        raise ValueError("domain_id is required")
    if not scope:
        raise ValueError("universe_snapshot_id is required")
    plan, profiles, mapping = _prepare(
        trade_date=target,
        domain_id=domain,
        universe_snapshot_id=scope,
        lookback_sessions=lookback_sessions,
    )
    if not persist or not plan["strict_ready"]:
        return plan

    nodes, _ = domain_context(domain)
    results: list[dict[str, Any]] = []
    for stock_code in plan["stock_codes"]:
        for node in nodes:
            if int(node.get("layer") or 0) < 2 or node.get("children"):
                continue
            if stock_code not in {str(value).split(".")[0] for value in node.get("a_share_tickers") or []}:
                continue
            evaluated = evaluate_stock(stock_code, as_of=f"{target}T23:59:59+08:00",
                universe_snapshot_id=scope, domain_id=domain, chain_node_id=node["node_id"])
            if not evaluated.get("ok"):
                raise ValueError(evaluated.get("error") or "historical evaluation unavailable")
            data = evaluated["data"]
            profile = data["profile"]
            score = data.get("research_fit")
            if not score or score.get("total_score") is None:
                raise ValueError("historical research-fit score unavailable")
            context = StockEvaluationContext(**score["evaluation_context"])
            evidence = persist_stock_score_evidence(stock_code, profile, score, context=context)
            snapshot = persist_stock_score_snapshot(stock_code, score, context=context,
                stock_name=(profile.get("identity") or {}).get("stock_name"),
                evidence_record_key=evidence["score_record_key"])
            results.append({"stock_code": stock_code, "stock_name": snapshot.get("stock_name"),
                "snapshot_id": snapshot["snapshot_id"], "evidence_record_key": evidence["score_record_key"],
                "total_score": snapshot["total_score"], "quality_status": score.get("quality_status"),
                "chain_node_id": node["node_id"]})
    plan["writes_performed"] = True
    plan["written_count"] = len(results)
    plan["results"] = results
    return plan


__all__ = [
    "HISTORICAL_STOCK_ALPHA_BACKFILL_VERSION",
    "inspect_historical_stock_alpha_backfill",
    "run_historical_stock_alpha_backfill",
]
