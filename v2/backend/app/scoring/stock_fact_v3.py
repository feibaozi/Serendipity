"""QDC native 5-domain stock evaluation (stock_fact_rule_v3).

Consumes qdc_market.sqlite strictly read-only via query_facade across 5 native
QDC domains (price/liquidity with hfq returns & yuan amount, valuation,
mainflow, current financial 6 metrics, and real-time ST/suspend/limit risk),
decoupled from legacy market_universe_snapshot_v2 and strictly honoring ADR-01,
ADR-02 (partial-missing weight renormalization without 0-fill), ADR-04, ADR-05.
"""
from __future__ import annotations

import math
from statistics import median, stdev
from typing import Any

from app.platform_data.query_facade import get_stock_qdc_five_domains


STOCK_FACT_V3_VERSION = "stock_fact_rule_v3"

BASE_DIMENSION_WEIGHTS: dict[str, float] = {
    "price_liquidity": 0.30,
    "valuation": 0.25,
    "mainflow": 0.20,
    "financial_current": 0.25,
}


def _clip(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, value)), 4)


def _linear_score(value: float | None, low: float, high: float, *, invert: bool = False) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    if high == low:
        return 50.0
    ratio = (value - low) / (high - low)
    if invert:
        ratio = 1.0 - ratio
    return _clip(ratio * 100.0)


def _rating(total_score: float | None) -> str:
    if total_score is None:
        return "数据不足"
    if total_score >= 75.0:
        return "A"
    if total_score >= 60.0:
        return "B"
    if total_score >= 45.0:
        return "C"
    return "D"


def _hfq_return_pct(bars: list[dict[str, Any]], lookback_sessions: int) -> float | None:
    if len(bars) <= lookback_sessions:
        return None
    cur = bars[-1].get("close_hfq")
    prev = bars[-1 - lookback_sessions].get("close_hfq")
    if cur is None or prev is None or prev <= 0:
        return None
    return round((float(cur) - float(prev)) / float(prev) * 100.0, 4)


def _hfq_volatility_pct(bars: list[dict[str, Any]], window: int = 20) -> float | None:
    recent = bars[-(window + 1) :]
    rets: list[float] = []
    for i in range(1, len(recent)):
        c0 = recent[i - 1].get("close_hfq")
        c1 = recent[i].get("close_hfq")
        if c0 is not None and c1 is not None and c0 > 0:
            rets.append((float(c1) - float(c0)) / float(c0))
    if len(rets) < 5:
        return None
    return round(stdev(rets) * math.sqrt(252.0) * 100.0, 4)


def compute_stock_fact_v3(
    symbol: str,
    trade_day: str,
    *,
    lookback_days: int = 180,
    store_path: str | None = None,
) -> dict[str, Any]:
    """Build native QDC 5-domain facts & stock_fact_rule_v3 evaluation."""
    raw = get_stock_qdc_five_domains(
        symbol,
        trade_day,
        lookback_days=lookback_days,
        store_path=store_path,
    )
    inst = raw["instrument"]
    iid = inst["instrument_id"]
    bars: list[dict[str, Any]] = raw["daily_bars"]
    today_bar = next((b for b in reversed(bars) if b["trade_day"] == trade_day), None)
    latest_bar = bars[-1] if bars else None
    val = raw["valuation"]
    mf_today = raw["mainflow_today"]
    mf_recent = raw["mainflow_recent"]
    fin = raw["financial_latest"]
    suspensions = raw["suspensions"]
    st_intervals = raw["st_intervals"]
    lim = raw["limit_status"]
    watermarks = raw["watermarks"]

    is_suspended = bool(suspensions) or (
        lim is not None and str(lim.get("trading_state") or "").lower() in {"suspended", "halted"}
    )
    is_st = bool(st_intervals) or ("ST" in str(inst.get("name") or "").upper())

    # ── Domain 1: Price, HFQ Returns & Yuan Liquidity ────────────────────────
    ret_5d = _hfq_return_pct(bars, 5)
    ret_20d = _hfq_return_pct(bars, 20)
    ret_60d = _hfq_return_pct(bars, 60)
    vol_20d = _hfq_volatility_pct(bars, 20)
    recent_amounts = [
        float(b["amount_yuan"])
        for b in bars[-20:]
        if b.get("amount_yuan") is not None and float(b["amount_yuan"]) > 0
    ]
    median_amt_20d = round(median(recent_amounts), 2) if recent_amounts else None
    log_amt_score = (
        _linear_score(math.log10(median_amt_20d), 7.0, 10.0)
        if median_amt_20d is not None and median_amt_20d > 0
        else None
    )
    d1_sub = [
        s
        for s in (
            _linear_score(ret_20d, -20.0, 30.0),
            _linear_score(ret_60d, -30.0, 50.0),
            log_amt_score,
            _linear_score(vol_20d, 15.0, 80.0, invert=True),
        )
        if s is not None
    ]
    d1_missing: list[str] = []
    if today_bar is None:
        d1_missing.append("trade_day_daily_bar_missing")
    if ret_20d is None:
        d1_missing.append("return_20d_hfq_insufficient_history")
    if ret_60d is None:
        d1_missing.append("return_60d_hfq_insufficient_history")
    if median_amt_20d is None:
        d1_missing.append("amount_yuan_missing")
    d1_score = round(sum(d1_sub) / len(d1_sub), 2) if (today_bar is not None and d1_sub) else (
        round(sum(d1_sub) / len(d1_sub), 2) if (not is_suspended and d1_sub) else None
    )
    d1_status = (
        "missing"
        if d1_score is None
        else "passed"
        if (today_bar is not None and len(d1_sub) == 4)
        else "partial"
    )
    domain_price_liquidity = {
        "status": d1_status,
        "score": d1_score,
        "trade_day_observed": today_bar is not None,
        "latest_bar_day": latest_bar["trade_day"] if latest_bar else None,
        "close": today_bar["close"] if today_bar else (latest_bar["close"] if latest_bar else None),
        "open": today_bar["open"] if today_bar else None,
        "high": today_bar["high"] if today_bar else None,
        "low": today_bar["low"] if today_bar else None,
        "volume_shares": today_bar["volume_shares"] if today_bar else None,
        "amount_yuan": today_bar["amount_yuan"] if today_bar else None,
        "amount_unit": "yuan",
        "volume_unit": "shares",
        "hfq_factor": today_bar["hfq_factor"] if today_bar else (latest_bar["hfq_factor"] if latest_bar else None),
        "return_adj_mode": "hfq",
        "return_5d_hfq_pct": ret_5d,
        "return_20d_hfq_pct": ret_20d,
        "return_60d_hfq_pct": ret_60d,
        "volatility_20d_pct": vol_20d,
        "median_amount_20d_yuan": median_amt_20d,
        "missing_fields": d1_missing,
        "publication_id": (watermarks.get("stock_daily") or {}).get("publication_id"),
    }

    # ── Domain 2: Valuation & Self-Computed Circulating Turnover ─────────────
    circ_shares = val.get("circulating_shares") if val else None
    vol_shares = today_bar.get("volume_shares") if today_bar else None
    circ_turnover_pct = (
        round(float(vol_shares) / float(circ_shares) * 100.0, 4)
        if (vol_shares is not None and circ_shares is not None and float(circ_shares) > 0)
        else None
    )
    pe_ttm = val.get("pe_ttm") if val else None
    pb = val.get("pb") if val else None
    ps_ttm = val.get("ps_ttm") if val else None
    circ_mv = val.get("circulating_market_cap") if val else None

    d2_missing: list[str] = []
    if val is None:
        d2_missing.append("valuation_row_missing")
    else:
        if pe_ttm is None or pe_ttm <= 0:
            d2_missing.append("pe_ttm_unavailable_or_nonpositive")
        if pb is None or pb <= 0:
            d2_missing.append("pb_unavailable_or_nonpositive")
        if circ_turnover_pct is None:
            d2_missing.append("circulating_turnover_denominator_or_volume_missing")

    pe_score = _linear_score(float(pe_ttm), 8.0, 80.0, invert=True) if (pe_ttm is not None and pe_ttm > 0) else None
    pb_score = _linear_score(float(pb), 0.8, 12.0, invert=True) if (pb is not None and pb > 0) else None
    mv_score = (
        _linear_score(math.log10(float(circ_mv)), 9.3, 11.7)
        if (circ_mv is not None and float(circ_mv) > 0)
        else None
    )
    d2_sub = [s for s in (pe_score, pb_score, mv_score) if s is not None]
    d2_score = round(sum(d2_sub) / len(d2_sub), 2) if d2_sub else None
    d2_status = "missing" if d2_score is None else ("passed" if len(d2_sub) == 3 and circ_turnover_pct is not None else "partial")
    domain_valuation = {
        "status": d2_status,
        "score": d2_score,
        "time_mode": "current_revision",
        "pe_ttm": pe_ttm,
        "pb": pb,
        "ps_ttm": ps_ttm,
        "market_cap": val.get("market_cap") if val else None,
        "circulating_market_cap": circ_mv,
        "total_shares": val.get("total_shares") if val else None,
        "circulating_shares": circ_shares,
        "circulating_turnover_pct": circ_turnover_pct,
        "missing_fields": d2_missing,
        "publication_id": (watermarks.get("valuation_mainflow") or {}).get("publication_id"),
    }

    # ── Domain 3: Main Order Flow (Mega + Large, NOT All-Order Net Flow) ─────
    mf_ratios_5d = [
        float(r["main_net_ratio"])
        for r in mf_recent
        if r.get("main_net_ratio") is not None
    ]
    mf_amounts_5d = [
        float(r["main_net_amount"])
        for r in mf_recent
        if r.get("main_net_amount") is not None
    ]
    mf_ratio_today = mf_today.get("main_net_ratio") if mf_today else None
    mf_ratio_avg_5d = round(sum(mf_ratios_5d) / len(mf_ratios_5d), 4) if mf_ratios_5d else None
    mf_amount_sum_5d = round(sum(mf_amounts_5d), 2) if mf_amounts_5d else None

    d3_sub = [
        s
        for s in (
            _linear_score(float(mf_ratio_today), -15.0, 15.0) if mf_ratio_today is not None else None,
            _linear_score(mf_ratio_avg_5d, -10.0, 10.0) if mf_ratio_avg_5d is not None else None,
        )
        if s is not None
    ]
    d3_missing: list[str] = []
    if mf_today is None:
        d3_missing.append("mainflow_trade_day_missing")
    if len(mf_ratios_5d) < 3:
        d3_missing.append("mainflow_5d_history_partial")
    d3_score = round(sum(d3_sub) / len(d3_sub), 2) if d3_sub else None
    d3_status = "missing" if d3_score is None else ("passed" if mf_today is not None and len(mf_ratios_5d) >= 3 else "partial")
    domain_mainflow = {
        "status": d3_status,
        "score": d3_score,
        "time_mode": "current_revision",
        "definition": "主力净流入 = 超大单 + 大单净流入（非全档净额）",
        "amount_unit": "yuan",
        "ratio_unit": "percent",
        "main_net_amount": mf_today.get("main_net_amount") if mf_today else None,
        "main_net_ratio": mf_ratio_today,
        "mega_net_amount": mf_today.get("mega_net_amount") if mf_today else None,
        "mega_net_ratio": mf_today.get("mega_net_ratio") if mf_today else None,
        "large_net_amount": mf_today.get("large_net_amount") if mf_today else None,
        "large_net_ratio": mf_today.get("large_net_ratio") if mf_today else None,
        "main_net_amount_5d_sum": mf_amount_sum_5d,
        "main_net_ratio_5d_avg": mf_ratio_avg_5d,
        "observed_days_5d": len(mf_recent),
        "missing_fields": d3_missing,
        "publication_id": (watermarks.get("valuation_mainflow") or {}).get("publication_id"),
    }

    # ── Domain 4: Current Financial 6 Native Indicators ────────────────────────
    d4_missing: list[str] = []
    if fin is None:
        d4_missing.append("financial_current_missing")
        d4_sub: list[float] = []
    else:
        fin_metrics = (
            ("sales_gross_margin_pct", 5.0, 70.0, False),
            ("sales_net_margin_pct", 0.0, 40.0, False),
            ("debt_to_assets_pct", 15.0, 85.0, True),
            ("total_operating_revenue_yoy_pct", -20.0, 40.0, False),
            ("parent_netprofit_yoy_pct", -30.0, 50.0, False),
            ("weighted_roe_pct", 0.0, 25.0, False),
        )
        d4_sub = []
        for field, lo, hi, inv in fin_metrics:
            v = fin.get(field)
            if v is None:
                d4_missing.append(field)
            else:
                sc = _linear_score(float(v), lo, hi, invert=inv)
                if sc is not None:
                    d4_sub.append(sc)
    d4_score = round(sum(d4_sub) / len(d4_sub), 2) if d4_sub else None
    d4_status = "missing" if d4_score is None else ("passed" if not d4_missing else "partial")
    domain_financial = {
        "status": d4_status,
        "score": d4_score,
        "time_mode": "current_revision",
        "report_period": fin.get("report_period") if fin else None,
        "report_type": fin.get("report_type") if fin else None,
        "notice_date": fin.get("notice_date") if fin else None,
        "update_date": fin.get("update_date") if fin else None,
        "currency": fin.get("currency") if fin else None,
        "listed_at_report_date": bool(fin["listed_at_report_date"]) if (fin and fin.get("listed_at_report_date") is not None) else None,
        "sales_gross_margin_pct": fin.get("sales_gross_margin_pct") if fin else None,
        "sales_net_margin_pct": fin.get("sales_net_margin_pct") if fin else None,
        "debt_to_assets_pct": fin.get("debt_to_assets_pct") if fin else None,
        "total_operating_revenue_yoy_pct": fin.get("total_operating_revenue_yoy_pct") if fin else None,
        "parent_netprofit_yoy_pct": fin.get("parent_netprofit_yoy_pct") if fin else None,
        "weighted_roe_pct": fin.get("weighted_roe_pct") if fin else None,
        "missing_fields": d4_missing,
        "publication_id": (watermarks.get("financial_current") or {}).get("publication_id"),
    }

    # ── Domain 5: Trading Constraints & Risk State ───────────────────────────
    close_limit_up = bool(lim["close_limit_up"]) if (lim and lim.get("close_limit_up") is not None) else False
    close_limit_down = bool(lim["close_limit_down"]) if (lim and lim.get("close_limit_down") is not None) else False
    touched_up = bool(lim["touched_up"]) if (lim and lim.get("touched_up") is not None) else False
    touched_down = bool(lim["touched_down"]) if (lim and lim.get("touched_down") is not None) else False
    risk_flags: list[str] = []
    if is_suspended:
        risk_flags.append("suspended_on_trade_day")
    if is_st:
        risk_flags.append("st_risk_warning")
    if close_limit_down:
        risk_flags.append("close_limit_down")
    if close_limit_up:
        risk_flags.append("close_limit_up")
    if touched_up and not close_limit_up:
        risk_flags.append("broken_limit_up_board")
    risk_status = (
        "restricted"
        if (is_suspended or close_limit_down)
        else "warning"
        if (is_st or close_limit_up)
        else "normal"
    )
    domain_trading_risk = {
        "status": "observed" if (lim is not None or is_suspended or is_st) else "missing",
        "risk_status": risk_status,
        "is_st": is_st,
        "is_suspended": is_suspended,
        "trading_state": lim.get("trading_state") if lim else ("suspended" if is_suspended else None),
        "close_limit_up": close_limit_up,
        "close_limit_down": close_limit_down,
        "touched_up": touched_up,
        "touched_down": touched_down,
        "pct_chg": lim.get("pct_chg") if lim else None,
        "limit_up_time": lim.get("limit_up_time") if lim else None,
        "limit_up_streak": lim.get("limit_up_streak") if lim else None,
        "tag": lim.get("tag") if lim else None,
        "sector": lim.get("sector") if lim else None,
        "suspensions": suspensions,
        "st_intervals": st_intervals,
        "risk_flags": risk_flags,
        "publication_id": (watermarks.get("limit_status") or {}).get("publication_id"),
    }

    # ── ADR-02 Partial-Missing Weight Renormalization ────────────────────────
    dim_specs = [
        ("price_liquidity", "量价趋势与流动性", domain_price_liquidity, "QDC 日线(元成交额) + 后复权 20/60 日收益与波动"),
        ("valuation", "估值水位", domain_valuation, "QDC 估值 PE_TTM / PB / 流通市值（current_revision）"),
        ("mainflow", "主力资金流向", domain_mainflow, "QDC 主力(超大单+大单)当日及5日净流入占比"),
        ("financial_current", "财务质量(当前修订)", domain_financial, "QDC 当前财务 6 指标（毛利率/净利率/负债率/营收同比/归母净利同比/加权ROE）"),
    ]
    available_weight_sum = sum(
        BASE_DIMENSION_WEIGHTS[dim_id]
        for dim_id, _, dom, _ in dim_specs
        if dom["score"] is not None
    )

    factors: list[dict[str, Any]] = []
    weighted_total = 0.0
    available_dims = 0
    missing_dims: list[str] = []
    for dim_id, label, dom, rule in dim_specs:
        base_w = BASE_DIMENSION_WEIGHTS[dim_id]
        sc = dom["score"]
        if sc is not None and available_weight_sum > 0:
            eff_w = round(base_w / available_weight_sum, 6)
            contrib = round(sc * eff_w, 4)
            weighted_total += sc * eff_w
            available_dims += 1
        else:
            eff_w = 0.0
            contrib = None
            missing_dims.append(dim_id)
        factors.append(
            {
                "factor_id": dim_id,
                "label": label,
                "score": sc,
                "normalized_score": sc,
                "base_weight": base_w,
                "weight": eff_w,
                "contribution": contrib,
                "missing": sc is None,
                "status": dom["status"],
                "rule": rule,
                "source_field": f"qdc_market.{dim_id}",
                "raw_value": dom,
                "source_refs": ["qdc/qdc_market.sqlite"],
            }
        )

    total_score = round(weighted_total, 2) if available_dims > 0 else None
    all_passed = all(dom["status"] == "passed" for _, _, dom, _ in dim_specs)
    quality_status = (
        "missing"
        if total_score is None
        else "passed"
        if (all_passed and not is_suspended)
        else "partial"
    )
    missing_items = list(missing_dims) + [
        f"{dim_id}:{f}"
        for dim_id, _, dom, _ in dim_specs
        if dom["score"] is not None
        for f in dom.get("missing_fields") or []
    ]

    return {
        "score_type": "stock_fact",
        "score_name": "个股事实评价 v3（QDC 5 域原生）",
        "score_version": STOCK_FACT_V3_VERSION,
        "instrument_id": iid,
        "stock_code": inst["code6"],
        "stock_name": inst.get("name"),
        "market": inst["market"],
        "listing_date": inst.get("listing_date"),
        "industry": raw["industry"],
        "trade_date": trade_day,
        "platform_updated_at": (watermarks.get("stock_daily") or {}).get("platform_updated_at"),
        "total_score": total_score,
        "rating": _rating(total_score),
        "quality_status": quality_status,
        "formula": "total_score = Σ (可用维度分 × 重归一化权重)；局部缺失按 ADR-02 重归一化、不填 0",
        "methodology": "QDC 5 域原生（日线元成交额+后复权、估值、主力超大+大单、当前财务 6 指标、ST/停牌/涨跌停）；估值/主力/财务均为 current_revision，非历史时点公告版；新文本影响不改量化总分。",
        "source_quality": {
            "quality_status": quality_status,
            "time_mode": "current_revision",
            "universe_dependency": "qdc_instrument_identity",
            "weights_renormalized": available_dims > 0 and available_dims < len(dim_specs),
            "watermarks": watermarks,
        },
        "missing_items": missing_items,
        "available_dimension_count": available_dims,
        "total_dimension_count": len(dim_specs),
        "missing_dimensions": missing_dims,
        "weights_renormalized": available_dims > 0 and available_dims < len(dim_specs),
        "formal_text_adjustment": False,
        "time_mode": "current_revision",
        "universe_dependency": "qdc_instrument_identity",
        "factors": factors,
        "qdc_five_domains": {
            "price_liquidity": domain_price_liquidity,
            "valuation": domain_valuation,
            "mainflow": domain_mainflow,
            "financial_current": domain_financial,
            "trading_risk": domain_trading_risk,
        },
        "observation_coverage": raw["observation_coverage"],
        "daily_bars": bars,
        "watermarks": watermarks,
    }
