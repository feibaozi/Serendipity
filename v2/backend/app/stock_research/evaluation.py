"""One local, date-bounded stock evaluation; no router, model or backfill calls."""
from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime, time, timezone, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.db.connection import get_conn, get_market_db_path
from app.data_sources.published_daily import routed_daily_reader
from app.data_history.stock_daily import ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES, select_stock_daily_facts
from app.evidence.facts import get_fact_evidence
from app.market_universe.scope import resolve_universe_scope, resolve_universe_scope_for_trade_date
from app.themes.configuration import (
    QDC_NATIVE_SCOPE_STATUS,
    QDC_NATIVE_UNIVERSE_SNAPSHOT_ID,
    _legacy_universe_table_is_empty,
    resolve_domain_universe_scope,
)
from app.object_graph.service import domain_context
from app.scoring.context import StockEvaluationContext
from app.scoring.explainable import (
    STOCK_ALPHA_SCORE_VERSION, STOCK_FACT_SCORE_VERSION, compute_stock_alpha_score, compute_stock_fact_score,
)
from app.scoring.market_environment import MARKET_ENVIRONMENT_SCORE_VERSION
from app.signals.constraints import evaluate_trade_constraints
from app.signals.trade_execution import compute_trade_signal_score, derive_crowding_control_context
from app.stock_research.profile import build_stock_profile
from app.themes.opportunities import CHAIN_OPPORTUNITY_SCORE_VERSION
from app.themes.stages import THEME_STAGE_VERSION
from app.themes.service import THEME_MAINLINE_DYNAMIC_SCORE_VERSION


MARKET_TZ = ZoneInfo("Asia/Shanghai")


def observation_cutoff(as_of: str) -> str:
    try:
        cutoff = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("as_of requires an ISO timestamp with timezone") from exc
    if cutoff.tzinfo is None:
        raise ValueError("as_of requires an explicit timezone")
    if cutoff > datetime.now(timezone.utc):
        raise ValueError("as_of cannot be in the future")
    return cutoff.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _trade_date_at(cutoff: str) -> str:
    local = datetime.fromisoformat(cutoff).astimezone(MARKET_TZ)
    # Daily close facts must not be used before the exchange's closing time.
    inclusive = local.time() >= time(15)
    conn = get_conn()
    try:
        if not conn.execute(
            "SELECT 1 FROM trade_calendar_v2 WHERE market='CN_A_SHARE' AND trade_date=? LIMIT 1",
            (local.date().isoformat(),),
        ).fetchone():
            raise ValueError("official_trade_calendar_missing_for_observation_date")
        row = conn.execute(
            "SELECT max(trade_date) FROM trade_calendar_v2 WHERE market='CN_A_SHARE' AND is_open=1 "
            + ("AND trade_date<=?" if inclusive else "AND trade_date<?"),
            (local.date().isoformat(),),
        ).fetchone()
    finally:
        conn.close()
    if not row or not row[0]:
        raise ValueError("official_trade_calendar_missing")
    return str(row[0])


def _route(rows: list[dict], source: str) -> dict:
    latest = (rows[0].get("trade_date") or rows[0].get("publish_date")) if rows else None
    return {"ok": bool(rows), "data": {"records": rows, "latest_date": latest,
            "source": {"source_id": source, "latest_date": latest, "is_fallback": False}}}


def _local_profile(code: str, cutoff: str, trade_date: str, lookback_days: int, published_daily_reader=None) -> dict:
    observation_day = datetime.fromisoformat(cutoff).astimezone(MARKET_TZ).date().isoformat()
    conn = get_conn()
    try:
        basic = conn.execute("SELECT * FROM stock_basic_v2 WHERE stock_code=? ORDER BY source_id LIMIT 1", (code,)).fetchone()
        history = conn.execute(
            "SELECT * FROM stock_master_history_v2 WHERE stock_code=? AND as_of_date<=? "
            "ORDER BY as_of_date DESC, CASE LOWER(quality_status) "
            "WHEN 'verified' THEN 5 WHEN 'passed' THEN 5 WHEN 'ok' THEN 4 "
            "WHEN 'warning' THEN 3 WHEN 'degraded' THEN 2 WHEN 'unknown' THEN 1 ELSE 0 END DESC, "
            "fetched_at DESC, source_id DESC LIMIT 1", (code, trade_date)).fetchone()
        if basic is None or (basic["list_date"] and str(basic["list_date"]) > trade_date):
            return {"ok": False, "data": None, "error": "stock_not_found"}
        identity = dict(basic)
        identity["stock_name"] = history["canonical_name"] if history else None
        daily = [] if published_daily_reader else [dict(row) for row in conn.execute(
            "SELECT * FROM stock_daily_v2 WHERE stock_code=? AND trade_date<=? "
            f"AND source_id IN ({','.join('?' for _ in ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES)}) "
            "AND quality_status IN ('passed','verified','ready') ORDER BY trade_date DESC, source_id LIMIT 2000",
            (code, trade_date, *ACCEPTED_HISTORICAL_STOCK_DAILY_SOURCES))]
        financial = [dict(row) for row in conn.execute(
            "SELECT * FROM stock_financial_v2 WHERE stock_code=? AND report_period<=? "
            "AND announce_date IS NOT NULL AND announce_date<=? "
            "AND julianday(announce_date || 'T23:59:59+08:00')<=julianday(?) "
            "AND quality_status IN ('passed','verified','ready') "
            "ORDER BY announce_date DESC,report_period DESC,source_id LIMIT 100",
            (code, observation_day, observation_day, cutoff))]
    finally:
        conn.close()
    daily = select_stock_daily_facts(daily)
    for row in financial:
        row["publish_date"] = row["announce_date"]
        row["or_yoy"] = row["revenue_yoy"]
    def no_live_quote(**kwargs):
        raise RuntimeError("stock evaluation must not request live quotes")
    def daily_reader(*, start_date, end_date, limit, **kwargs):
        start = datetime.fromisoformat(start_date).date().isoformat()
        end = datetime.fromisoformat(end_date).date().isoformat()
        return _route([row for row in daily if start <= row["trade_date"] <= end][:limit], "v2/stock_daily_v2")
    result = build_stock_profile(
        code, lookback_days=lookback_days, as_of_date=observation_day,
        basic_reader=lambda **_: _route([identity], "v2/stock_basic_v2"),
        daily_reader=published_daily_reader or daily_reader,
        financial_reader=lambda **_: _route(financial, "v2/stock_financial_v2"),
        quote_reader=no_live_quote,
    )
    profile = result.get("data") or {}
    profile["profile_at"] = cutoff
    if history:
        profile["identity"].update({key: history[key] for key in ("is_st", "is_suspended", "list_status")})
        if profile.get("quote"):
            profile["quote"].update({key: history[key] for key in ("is_st", "is_suspended")})
    else:
        profile["quality_flags"].append("historical_identity_missing")
    return result


def _research_view(code: str, domain_id: str | None, node_id: str | None) -> dict:
    if not domain_id:
        if node_id:
            raise ValueError("chain_node_id requires domain_id")
        return {"research_status": "not_applicable", "node_options": []}
    nodes, fingerprint = domain_context(domain_id)
    candidates = [node for node in nodes if code in {
        str(value).upper().split(".")[0] for value in node.get("a_share_tickers") or []}]
    options = [{"node_id": node["node_id"], "name": node["name"]} for node in candidates]
    if node_id:
        candidates = [node for node in candidates if node["node_id"] == node_id]
        if not candidates:
            raise ValueError("stock_not_mapped_to_selected_node")
    if len(candidates) != 1:
        return {"domain_id": domain_id, "config_hash": fingerprint, "node_options": options,
                "research_status": "selection_required" if candidates else "not_mapped"}
    node = candidates[0]
    raw = node.get("raw_node") or {}
    leaders = {str(value).split(".")[0] for value in raw.get("leader_stock_codes") or []}
    if raw.get("leader_stock_code"):
        leaders.add(str(raw["leader_stock_code"]).split(".")[0])
    return {"research_status": "ready", "node_options": options, "domain_id": domain_id,
            "chain_node_id": node["node_id"], "chain_node_name": node["name"], "config_hash": fingerprint,
            "mapped_to_chain": True, "theme_purity_score": 90,
            "leader_score": 95 if code in leaders else None,
            "source_id": f"domain_chain:{domain_id}", "source_label": "domain_chain"}


def _signal_inputs(context: StockEvaluationContext) -> dict:
    conn = get_conn()
    try:
        specs = (
            ("market_environment", "market_environment_snapshot_v2", "trade_date=? AND score_version=?",
             (context.trade_date, MARKET_ENVIRONMENT_SCORE_VERSION)),
            ("theme_stage", "theme_stage_snapshot_v2", "domain_id=? AND theme_id=? AND universe_snapshot_id=? AND stage_version=? AND score_version=? AND json_extract(source_quality_json,'$.config_hash')=?",
             (context.domain_id, context.chain_node_id, context.universe_snapshot_id, THEME_STAGE_VERSION, THEME_MAINLINE_DYNAMIC_SCORE_VERSION, context.config_hash)),
            ("chain_opportunity", "chain_opportunity_snapshot_v2", "domain_id=? AND node_id=? AND universe_snapshot_id=? AND score_version=? AND json_extract(source_quality_json,'$.config_hash')=?",
             (context.domain_id, context.chain_node_id, context.universe_snapshot_id, CHAIN_OPPORTUNITY_SCORE_VERSION, context.config_hash)),
        )
        result = {}
        for key, table, where, args in specs:
            date_col = "trade_date" if key == "market_environment" else "snapshot_date"
            row = conn.execute(
                f"SELECT * FROM {table} WHERE {where} AND {date_col}=? "
                "AND julianday(as_of)<=julianday(?) ORDER BY julianday(as_of) DESC LIMIT 1",
                (*args, context.trade_date, context.analysis_cutoff)).fetchone()
            if row:
                item = dict(row)
                for column in list(item):
                    if column.endswith("_json"):
                        item[column[:-5]] = json.loads(item.pop(column) or "{}")
                if key == "market_environment" or (item.get("source_quality") or {}).get("config_hash") == context.config_hash:
                    result[key] = item
        return result
    finally:
        conn.close()


def _evaluate_stock_qdc_v3(
    symbol: str,
    *,
    cutoff: str,
    domain_id: str | None,
    chain_node_id: str | None,
    lookback_days: int,
) -> dict[str, Any]:
    """Evaluate one stock directly from qdc_market.sqlite via stock_fact_rule_v3.

    Decoupled from legacy market_universe_snapshot_v2, trade_calendar_v2, and
    stock_daily_v2; strictly read-only with zero external market API calls.
    """
    from app.platform_data.query_facade import get_latest_open_trade_day
    from app.scoring.stock_fact_v3 import STOCK_FACT_V3_VERSION, compute_stock_fact_v3

    local = datetime.fromisoformat(cutoff).astimezone(MARKET_TZ)
    trade_date = get_latest_open_trade_day(
        local.date().isoformat(),
        inclusive=local.time() >= time(15),
    )
    if not trade_date:
        raise ValueError("qdc_trade_calendar_missing")

    try:
        v3 = compute_stock_fact_v3(symbol, trade_date, lookback_days=lookback_days)
    except ValueError as exc:
        if "Unknown instrument" in str(exc):
            return {"ok": False, "data": None, "error": "stock_not_found"}
        raise

    if v3.get("listing_date") and str(v3["listing_date"]) > trade_date:
        return {"ok": False, "data": None, "error": "stock_not_found"}

    code = v3["stock_code"]
    domains = v3["qdc_five_domains"]
    d_price = domains["price_liquidity"]
    d_val = domains["valuation"]
    d_mf = domains["mainflow"]
    d_fin = domains["financial_current"]
    d_risk = domains["trading_risk"]
    bars = v3.pop("daily_bars", [])
    recent_rows = [
        {
            "date": b["trade_day"],
            "open": b["open"],
            "high": b["high"],
            "low": b["low"],
            "close": b["close"],
            "volume": b["volume_shares"],
            "amount": b["amount_yuan"],
            "hfq_factor": b["hfq_factor"],
            "close_hfq": b["close_hfq"],
        }
        for b in reversed(bars[-130:])
    ]

    profile = {
        "symbol": v3["instrument_id"],
        "stock_code": code,
        "profile_at": cutoff,
        "identity": {
            "stock_code": code,
            "instrument_id": v3["instrument_id"],
            "stock_name": v3["stock_name"],
            "market": v3["market"],
            "list_date": v3["listing_date"],
            "industry": (v3.get("industry") or {}).get("l2_name") or (v3.get("industry") or {}).get("l1_name"),
            "industry_detail": v3.get("industry"),
            "is_st": d_risk["is_st"],
            "is_suspended": d_risk["is_suspended"],
        },
        "quote": {
            "stock_name": v3["stock_name"],
            "price": d_price["close"],
            "pct_change": d_risk["pct_chg"],
            "amount": d_price["amount_yuan"],
            "volume": d_price["volume_shares"],
            "turnover_rate": d_val["circulating_turnover_pct"],
            "pe_ttm": d_val["pe_ttm"],
            "pb": d_val["pb"],
            "circulating_market_cap": d_val["circulating_market_cap"],
            "is_st": d_risk["is_st"],
            "is_suspended": d_risk["is_suspended"],
            "trade_date": trade_date,
        },
        "daily_summary": {
            "latest_date": d_price["latest_bar_day"],
            "latest_close": d_price["close"],
            "latest_volume": d_price["volume_shares"],
            "latest_volume_unit": "shares",
            "latest_amount": d_price["amount_yuan"],
            "latest_amount_unit": "yuan",
            "return_5d": d_price["return_5d_hfq_pct"],
            "return_20d": d_price["return_20d_hfq_pct"],
            "return_60d": d_price["return_60d_hfq_pct"],
            "return_adj_mode": "hfq",
            "volatility_20d": d_price["volatility_20d_pct"],
            "observation_coverage": v3["observation_coverage"],
            "recent_rows": recent_rows,
        },
        "financial_summary": {
            "time_mode": "current_revision",
            "report_period": d_fin["report_period"],
            "report_type": d_fin["report_type"],
            "notice_date": d_fin["notice_date"],
            "update_date": d_fin["update_date"],
            "currency": d_fin["currency"],
            "listed_at_report_date": d_fin["listed_at_report_date"],
            "weighted_roe_pct": d_fin["weighted_roe_pct"],
            "sales_gross_margin_pct": d_fin["sales_gross_margin_pct"],
            "sales_net_margin_pct": d_fin["sales_net_margin_pct"],
            "debt_to_assets_pct": d_fin["debt_to_assets_pct"],
            "total_operating_revenue_yoy_pct": d_fin["total_operating_revenue_yoy_pct"],
            "parent_netprofit_yoy_pct": d_fin["parent_netprofit_yoy_pct"],
            # Keep compatibility keys null-safe without stuffing misleading aliases:
            "roe": d_fin["weighted_roe_pct"],
            "gross_margin": d_fin["sales_gross_margin_pct"],
            "revenue_yoy": d_fin["total_operating_revenue_yoy_pct"],
            "net_profit_yoy": d_fin["parent_netprofit_yoy_pct"],
        },
        "qdc_five_domains": domains,
        "qdc_watermarks": v3["watermarks"],
        "quality_flags": list(d_risk["risk_flags"]),
        "source_summary": [
            {
                "ok": True,
                "source_id": "qdc/qdc_market.sqlite",
                "latest_date": trade_date,
                "is_fallback": False,
                "detail": {"score_version": STOCK_FACT_V3_VERSION, "time_mode": "current_revision"},
            }
        ],
    }

    view = _research_view(code, domain_id, chain_node_id)
    universe_id = QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
    eval_context = StockEvaluationContext(
        code, "fact", STOCK_FACT_V3_VERSION, cutoff, trade_date, universe_id
    )
    fact_score = {
        **v3,
        "evaluation_context": eval_context.to_dict(),
    }

    research_fit = None
    if view["research_status"] == "ready":
        fit_context = replace(
            eval_context,
            score_kind="research_fit",
            score_version=STOCK_ALPHA_SCORE_VERSION,
            domain_id=domain_id,
            chain_node_id=view["chain_node_id"],
            config_hash=view["config_hash"],
        )
        fit = compute_stock_alpha_score(profile, context=view)
        fit["evaluation_context"] = fit_context.to_dict()
        research_fit = fit

    return {
        "ok": True,
        "data": {
            "context": {
                "stock_code": code,
                "instrument_id": v3["instrument_id"],
                "analysis_cutoff": cutoff,
                "trade_date": trade_date,
                "universe_snapshot_id": universe_id,
                "scope_status": QDC_NATIVE_SCOPE_STATUS,
                **view,
            },
            "profile": profile,
            "fact_score": fact_score,
            "research_fit": research_fit,
            "signal": None,
            "fact_evidence": None,
            "quality": {
                "status": v3["quality_status"],
                "missing_inputs": list(v3["missing_dimensions"]),
            },
            "provenance": {
                "read_only": True,
                "llm_calls": 0,
                "external_market_api_calls": 0,
                "source_mode": "qdc_market_v3",
                "daily_source_mode": "qdc_market_sqlite",
                "daily_publication_id": d_price.get("publication_id"),
                "platform_updated_at": v3.get("platform_updated_at"),
            },
        },
        "error": None,
    }


def evaluate_stock(symbol: str, *, as_of: str, universe_snapshot_id: str | None = None,
                   domain_id: str | None = None, chain_node_id: str | None = None,
                   lookback_days: int = 180, published_daily_reader=None) -> dict[str, Any]:
    if not re.fullmatch(r"\d{6}(?:\.(SH|SZ|BJ|XSHG|XSHE|XBSE))?", symbol.strip().upper()):
        raise ValueError("stock_code must be an explicit security code")
    code = symbol.strip().split(".")[0]
    cutoff = observation_cutoff(as_of)
    if (
        published_daily_reader is None
        and get_market_db_path(configured_only=True) is not None
        and (
            not universe_snapshot_id
            or str(universe_snapshot_id).strip() == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
            or _legacy_universe_table_is_empty()
        )
    ):
        return _evaluate_stock_qdc_v3(
            symbol,
            cutoff=cutoff,
            domain_id=domain_id,
            chain_node_id=chain_node_id,
            lookback_days=lookback_days,
        )
    local = datetime.fromisoformat(cutoff).astimezone(MARKET_TZ)
    day = local.date()
    if published_daily_reader is None:
        published_daily_reader = routed_daily_reader(symbol,
            (day-timedelta(days=max(30, min(lookback_days, 1000)))).isoformat(), day.isoformat())
    observed_result = None
    last_close_day = day if local.time() >= time(15) else day-timedelta(days=1)
    if published_daily_reader is not None:
        observed_result = published_daily_reader(symbol=symbol,
            start_date=(day-timedelta(days=max(30, min(lookback_days, 1000)))).isoformat(),
            end_date=last_close_day.isoformat(),limit=500)
        published_daily_reader = lambda **kwargs: observed_result
    coverage = ((observed_result or {}).get('data') or {}).get('observation_coverage') or {}
    if coverage.get('reference_publication_id') is not None:
        trade_date = coverage['latest_confirmed_open_day']
        if not trade_date:
            raise ValueError('published_trade_calendar_missing')
        if any(unknown > trade_date for unknown in coverage['unknown_calendar_days']):
            raise ValueError('published_trade_calendar_missing_for_observation_date')
    else:
        trade_date = _trade_date_at(cutoff)
    if (
        not universe_snapshot_id
        or str(universe_snapshot_id).strip() == QDC_NATIVE_UNIVERSE_SNAPSHOT_ID
        or _legacy_universe_table_is_empty()
    ):
        scope = resolve_domain_universe_scope(universe_snapshot_id)
    else:
        scope = resolve_universe_scope(universe_snapshot_id)
    scope_ready = (
        scope.get("status") == QDC_NATIVE_SCOPE_STATUS
        or (scope.get("status") == "resolved" and scope.get("trade_date") == trade_date)
    )
    if universe_snapshot_id and not scope_ready:
        raise ValueError("universe scope must resolve to the evaluation trade_date")
    profile_result = _local_profile(code, cutoff, trade_date, lookback_days, published_daily_reader)
    if not profile_result.get("ok"):
        return profile_result
    profile = profile_result["data"]
    view = _research_view(code, domain_id, chain_node_id)
    data = {"context": {"stock_code": code, "analysis_cutoff": cutoff, "trade_date": trade_date,
                         "universe_snapshot_id": scope['universe_snapshot_id'] if scope_ready else '', **view}, "profile": profile, "fact_score": None,
            "research_fit": None, "signal": None, "fact_evidence": None,
            "quality": {"status": "partial", "missing_inputs": []},
            "provenance": {"read_only": True, "llm_calls": 0, "source_mode": "local_facts"}}
    if (profile.get("daily_summary") or {}).get("latest_date") != trade_date:
        data["quality"] = {"status": "blocked", "missing_inputs": ["stock_daily_expected_date_missing"]}
        return {"ok": True, "data": data, "error": None}
    daily_result = None
    if published_daily_reader is not None:
        recent = (profile.get('daily_summary') or {}).get('recent_rows') or []
        daily_result = {'data': {'records': [row['raw_row'] for row in recent
                        if row.get('date') == trade_date and isinstance(row.get('raw_row'), dict)]}}
    facts = get_fact_evidence(trade_date=trade_date, stock_code=code, stock_limit=1,
                              published_daily_result=daily_result, resolve_daily_route=False)
    profile["fact_evidence"] = facts
    data["fact_evidence"] = facts
    if published_daily_reader is not None:
        data['provenance']['daily_publication_id'] = facts['facts']['stock_daily']['publication_id']
        data['provenance']['daily_source_mode'] = 'published_local_facts'
    if not scope_ready:
        data['quality'] = dict(status='blocked',missing_inputs=['market_universe_scope_missing'])
        return dict(ok=True,data=data,error=None)
    context = StockEvaluationContext(code, 'fact', STOCK_FACT_SCORE_VERSION, cutoff, trade_date, scope['universe_snapshot_id'])
    data["fact_score"] = {**compute_stock_fact_score(profile, facts), "evaluation_context": context.to_dict()}
    data["quality"]["status"] = data["fact_score"].get("quality_status") or "partial"
    if view["research_status"] == "ready":
        fit_context = replace(context, score_kind="research_fit", score_version=STOCK_ALPHA_SCORE_VERSION,
                              domain_id=domain_id, chain_node_id=view["chain_node_id"], config_hash=view["config_hash"])
        fit = compute_stock_alpha_score(profile, context=view)
        fit["evaluation_context"] = fit_context.to_dict()
        data["research_fit"] = fit
        data["quality"]["status"] = fit.get("quality_status") or "partial"
        inputs = _signal_inputs(fit_context) if fit.get("input_status") != "individual_boundary" else {}
        if set(inputs) == {"market_environment", "theme_stage", "chain_opportunity"}:
            signal_view = {**view, **derive_crowding_control_context(profile)}
            signal = compute_trade_signal_score(alpha_score=fit, context=signal_view, **inputs)
            signal["constraints"] = evaluate_trade_constraints(profile, context=signal_view)
            signal["execution_status"] = signal["constraints"]["status"]
            if signal["execution_status"] == "blocked":
                signal["action_label"] = "avoid"
                signal["action_reason"] = "trade_constraint_blocked"
                signal["quality_status"] = "partial"
            signal["as_of"] = cutoff
            signal["evaluation_context"] = fit_context.to_dict()
            data["signal"] = signal
        elif fit.get("input_status") == "individual_boundary":
            data["quality"]["status"] = "individual_boundary"
        else:
            data["quality"]["status"] = "partial"
            data["quality"]["missing_inputs"].append("signal_inputs_missing")
    return {"ok": True, "data": data, "error": None}
