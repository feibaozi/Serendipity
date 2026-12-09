from __future__ import annotations

from typing import Any

from app.evidence.models import evidence_from_source_summary
from app.scoring.protocol import ScoreFactor, build_score_result, normalize_weights


STOCK_ALPHA_SCORE_VERSION = "stock_alpha_rule_v1"
STOCK_ALPHA_WEIGHTS = normalize_weights(
    {
        "theme_purity": 0.20,
        "leader_score": 0.15,
        "earnings_elasticity": 0.15,
        "capital_behavior": 0.15,
        "technical_structure": 0.15,
        "valuation": 0.10,
        "risk_penalty": 0.10,
    }
)

STOCK_FACT_SCORE_VERSION = "stock_fact_rule_v2"
STOCK_FACT_WEIGHTS = normalize_weights(
    {
        "trend_momentum": 0.20,
        "capital_flow_balance": 0.20,
        "valuation": 0.15,
        "liquidity": 0.10,
        "financial_quality": 0.20,
        "risk_control": 0.10,
        "fact_quality": 0.05,
    }
)


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, value)), 4)


def _score_return(value: float | None, strong: float, weak: float) -> float:
    if value is None:
        return 50
    if value >= strong:
        return 90
    if value >= weak:
        return 70
    if value >= 0:
        return 55
    if value >= -weak:
        return 40
    return 20


def _score_liquidity(amount: float | None) -> float:
    if amount is None:
        return 50
    if amount >= 2_000_000:
        return 90
    if amount >= 500_000:
        return 75
    if amount >= 100_000:
        return 60
    return 35


def _score_roe(roe: float | None) -> float:
    if roe is None:
        return 50
    if roe >= 15:
        return 90
    if roe >= 8:
        return 70
    if roe >= 3:
        return 55
    if roe >= 0:
        return 40
    return 20


def _score_growth(growth: float | None) -> float:
    if growth is None:
        return 50
    if growth >= 30:
        return 90
    if growth >= 10:
        return 70
    if growth >= 0:
        return 55
    if growth >= -10:
        return 40
    return 20


def _source_refs(sources: list[dict[str, Any]], labels: list[str] | None) -> list[str]:
    evidence_rows = evidence_from_source_summary(sources, labels)
    refs = []
    for row in evidence_rows:
        source_id = row.get("source_id")
        if source_id and source_id not in refs:
            refs.append(str(source_id))
    return refs


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _context_evidence(context: dict[str, Any], source_field: str) -> list[dict[str, Any]]:
    if not context:
        return []
    source_id = str(context.get("source_id") or "domain_chain")
    return [{
        "evidence_type": "domain_context",
        "source_id": source_id,
        "source_label": str(context.get("source_label") or "domain_chain"),
        "latest_date": context.get("as_of"),
        "quality_flags": list(context.get("quality_flags") or []),
        "detail": {
            "ok": True,
            "source_field": source_field,
            "domain_id": context.get("domain_id"),
            "chain_node_id": context.get("chain_node_id"),
        },
    }]


def _role_score(role: Any) -> float | None:
    role_scores = {
        "leader": 95,
        "core_mid": 82,
        "elastic": 75,
        "trend": 68,
        "catchup": 60,
        "watch": 50,
        "avoid": 25,
    }
    return role_scores.get(str(role or "").strip().lower())


def _individual_boundary_score(
    profile: dict[str, Any],
    *,
    score_type: str,
    score_name: str,
    score_version: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    boundary = profile.get("financial_boundary") or {}
    cells = list(boundary.get("cells") or [])
    return {
        "score_type": score_type,
        "score_name": score_name,
        "score_version": score_version,
        "score_schema_version": "score_v2_protocol_v1",
        "as_of": profile.get("profile_at"),
        "total_score": None,
        "rating": None,
        "formula": None,
        "methodology": "个股财务字段命中已确认边界，本次不生成伪造分数，也不将缺失字段当作中性输入。",
        "weights": {},
        "factors": [],
        "source_quality": {
            "quality_status": "individual_boundary",
            "input_status": "individual_boundary",
            "boundary_cells": cells,
        },
        "missing_items": [],
        "disclaimer": "个股边界不代表交易结论；新数据源接入后按报告期和字段重新核验。",
        "input_status": "individual_boundary",
        "boundary_cells": cells,
        "context": context or {},
    }


def compute_stock_alpha_score(
    profile: dict[str, Any],
    *,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute the domain-aware L4 stock Alpha score."""
    context = context or {}
    if (profile.get("financial_boundary") or {}).get("is_boundary"):
        return _individual_boundary_score(
            profile,
            score_type="stock_alpha",
            score_name="研究适配分（规则）",
            score_version=STOCK_ALPHA_SCORE_VERSION,
            context={
                "domain_id": context.get("domain_id"),
                "chain_node_id": context.get("chain_node_id"),
                "chain_node_name": context.get("chain_node_name"),
                "mapped_to_chain": bool(context.get("mapped_to_chain")),
                "role": context.get("role"),
            },
        )
    daily = profile.get("daily_summary") or {}
    financial = profile.get("financial_summary") or {}
    quote = profile.get("quote") or {}
    sources = profile.get("source_summary") or []
    fact_evidence = profile.get("fact_evidence") or {}
    latest_amount = _number(quote.get("amount"))
    latest_pct_change = _number(quote.get("pct_change"))

    mapped = bool(context.get("mapped_to_chain"))
    theme_purity = _number(context.get("theme_purity_score"))
    if theme_purity is None and mapped:
        theme_purity = 90.0
    leader_score = _number(context.get("leader_score"))
    if leader_score is None:
        leader_score = _role_score(context.get("role"))
    leader_proxy = False
    if leader_score is None and mapped:
        leader_score = 50.0
        leader_proxy = True

    earnings_raw = _number(
        context.get("earnings_elasticity_score")
        if context.get("earnings_elasticity_score") is not None
        else financial.get("netprofit_yoy")
    )
    earnings_score = _clip(earnings_raw) if context.get("earnings_elasticity_score") is not None else _score_growth(earnings_raw)

    capital_scores = []
    if latest_amount is not None:
        capital_scores.append(_score_liquidity(latest_amount))
    if latest_pct_change is not None:
        capital_scores.append(_score_return(latest_pct_change, strong=5, weak=2))
    capital_score = round(sum(capital_scores) / len(capital_scores), 4) if capital_scores else 50.0

    technical_scores = []
    for value, strong, weak in ((daily.get("return_20d"), 20, 8), (daily.get("return_60d"), 35, 12)):
        numeric = _number(value)
        if numeric is not None:
            technical_scores.append(_score_return(numeric, strong=strong, weak=weak))
    technical_score = round(sum(technical_scores) / len(technical_scores), 4) if technical_scores else 50.0

    valuation_override = _number(context.get("valuation_score"))
    valuation_layer = _fact_layer(fact_evidence, "valuation") if fact_evidence else {}
    valuation_fact_raw, valuation_fact_score, valuation_fact_missing = _score_valuation(valuation_layer)
    if valuation_override is not None:
        valuation_raw = valuation_override
        valuation_score = _clip(valuation_override)
        valuation_missing = False
        valuation_evidence = _context_evidence(context, "valuation_score")
        valuation_source_field = "context.valuation_score"
    elif fact_evidence:
        valuation_raw = valuation_fact_raw
        valuation_score = valuation_fact_score
        valuation_missing = valuation_fact_missing
        valuation_evidence = _fact_refs(valuation_layer, "pe_ttm / pb")
        valuation_source_field = "fact_evidence.valuation.pe_ttm / pb"
    else:
        valuation_raw = None
        valuation_score = 50.0
        valuation_missing = True
        valuation_evidence = _context_evidence(context, "valuation_score")
        valuation_source_field = "context.valuation_score / fact_evidence.valuation.pe_ttm / pb"
    debt_to_assets = _number(financial.get("debt_to_assets"))
    risk_flags = list(context.get("risk_flags") or [])
    risk_penalty = 0.0
    if debt_to_assets is not None:
        risk_penalty += 25 if debt_to_assets >= 70 else 10 if debt_to_assets >= 50 else 0
    if risk_flags:
        risk_penalty += min(50, len(risk_flags) * 10)
    risk_score = _clip(100 - risk_penalty)

    specs = [
        ("theme_purity", "题材纯度", {"mapped_to_chain": mapped, "explicit_score": theme_purity}, theme_purity if theme_purity is not None else 50.0, "优先使用明确的题材/产业链映射分；已映射到选中节点时使用可追溯代理值 90。", "context.theme_purity_score / context.mapped_to_chain", _context_evidence(context, "theme_purity_score"), theme_purity is None, theme_purity is not None and context.get("theme_purity_score") is None),
        ("leader_score", "龙头与角色地位", {"role": context.get("role"), "explicit_score": leader_score, "proxy": leader_proxy}, leader_score if leader_score is not None else 50.0, "优先使用候选角色或人工审核的龙头分；已映射但未形成角色证据时使用中性 50 分代理，并明确标记为代理可用。", "context.leader_score / context.role", _context_evidence(context, "leader_score"), leader_score is None, leader_proxy),
        ("earnings_elasticity", "业绩弹性", earnings_raw, earnings_score, "优先使用明确的业绩弹性分；缺少专用字段时使用最新财务净利润同比代理。", "financial_summary.netprofit_yoy / context.earnings_elasticity_score", evidence_from_source_summary(sources, ["financial"]), earnings_raw is None, context.get("earnings_elasticity_score") is None and earnings_raw is not None),
        ("capital_behavior", "资金行为", {"amount": latest_amount, "pct_change": latest_pct_change}, capital_score, "使用成交额和最新涨跌幅识别资金活跃度；没有资金专用字段时标记为行情代理。", "quote.amount / quote.pct_change", evidence_from_source_summary(sources, ["realtime_quote", "stock_daily"]), not capital_scores, bool(capital_scores)),
        ("technical_structure", "技术结构", {"return_20d": daily.get("return_20d"), "return_60d": daily.get("return_60d")}, technical_score, "使用 20 日和 60 日收益代理趋势结构；正式版本再补突破、回踩和过热识别。", "daily_summary.return_20d / daily_summary.return_60d", evidence_from_source_summary(sources, ["stock_daily"]), not technical_scores, bool(technical_scores)),
        ("valuation", "估值位置", valuation_raw, valuation_score, "优先使用明确的估值分；否则读取指定交易日事实层的正 PE-TTM 或 PB；两者均缺失时保留中性分并标记缺失。", valuation_source_field, valuation_evidence, valuation_missing, False),
        ("risk_penalty", "风险修正分", {"debt_to_assets": debt_to_assets, "risk_flags": risk_flags, "penalty": risk_penalty}, risk_score, "风险修正分 = 100 - 风险扣分；资产负债率和已确认风险标记会降低分数。", "financial_summary.debt_to_assets / context.risk_flags", evidence_from_source_summary(sources, ["financial"]) + _context_evidence(context, "risk_flags"), debt_to_assets is None and not risk_flags, False),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=raw_value,
            score=round(float(score), 4),
            weight=STOCK_ALPHA_WEIGHTS[factor_id],
            rule=rule,
            evidence=evidence,
            source_field=source_field,
            direction="positive",
            missing=missing,
            source_refs=[str(item.get("source_id")) for item in evidence if item.get("source_id")],
        )
        for factor_id, label, raw_value, score, rule, source_field, evidence, missing, _ in specs
    ]
    result = build_score_result(
        score_type="stock_alpha",
        score_name="研究适配分（规则）",
        score_version=STOCK_ALPHA_SCORE_VERSION,
        factors=factors,
        weights=STOCK_ALPHA_WEIGHTS,
        formula="题材纯度×20% + 龙头地位×15% + 业绩弹性×15% + 资金行为×15% + 技术结构×15% + 估值位置×10% + 风险修正分×10%",
        methodology="研究适配规则：使用当前节点映射、行情和财务事实；缺少估值或专用资金字段时标记 partial，映射已确认但缺少角色证据时使用中性代理并标注 usable_with_proxy，不表示统计 Alpha，也不替代交易可执行性判断。",
        disclaimer="该评分用于研究排序和风险提示，不构成投资建议。",
        as_of=profile.get("profile_at"),
    )
    proxy_factor_ids = [spec[0] for spec in specs if spec[8]]
    result["quality_status"] = (
        "partial"
        if result["missing_items"]
        else "usable_with_proxy"
        if proxy_factor_ids
        else "passed"
    )
    result["source_quality"]["quality_status"] = result["quality_status"]
    result["source_quality"]["proxy_factor_ids"] = proxy_factor_ids
    result["source_quality"]["fact_trade_date"] = fact_evidence.get("trade_date") if fact_evidence else None
    result["context"] = {
        "domain_id": context.get("domain_id"),
        "chain_node_id": context.get("chain_node_id"),
        "chain_node_name": context.get("chain_node_name"),
        "mapped_to_chain": mapped,
        "role": context.get("role"),
    }
    return result


def _fact_layer(fact_evidence: dict[str, Any], key: str) -> dict[str, Any]:
    facts = fact_evidence.get("facts") if isinstance(fact_evidence, dict) else {}
    layer = facts.get(key) if isinstance(facts, dict) else None
    return layer if isinstance(layer, dict) else {"key": key, "status": "missing", "rows": [], "source_ids": []}


def _fact_row(layer: dict[str, Any]) -> dict[str, Any]:
    rows = layer.get("rows")
    return rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}


def _fact_refs(layer: dict[str, Any], field: str) -> list[dict[str, Any]]:
    status = str(layer.get("status") or "missing")
    source_ids = [str(item) for item in layer.get("source_ids") or [] if item]
    if not source_ids:
        source_ids = [f"fact/{layer.get('key') or 'unknown'}"]
    return [
        {
            "evidence_type": "historical_fact",
            "source_id": source_id,
            "source_label": str(layer.get("label") or layer.get("key") or "事实层"),
            "latest_date": layer.get("latest_date"),
            "quality_flags": [status] if status not in {"passed", "not_applicable"} else [],
            "detail": {
                "fact_layer": layer.get("key"),
                "source_field": field,
                "status": status,
                "row_count": layer.get("row_count") or 0,
                "missing_fields": list(layer.get("missing_fields") or []),
            },
        }
        for source_id in source_ids
    ]


def _fact_score_coverage(fact_evidence: dict[str, Any]) -> dict[str, Any]:
    definitions = {
        "stock_daily": ("个股日行情", ["close"]),
        "capital_flow": ("个股资金流", ["net_mf_amount"]),
        "valuation": ("每日估值与流动性", ["close", "turnover_rate", "total_mv", "circ_mv"]),
        "adjustment_factor": ("复权因子", ["adj_factor"]),
    }
    facts = fact_evidence.get("facts") if isinstance(fact_evidence, dict) else {}
    layers: list[dict[str, Any]] = []
    complete = 0
    for key, (label, required_fields) in definitions.items():
        layer = facts.get(key) if isinstance(facts, dict) else {}
        layer = layer if isinstance(layer, dict) else {}
        status = str(layer.get("status") or "missing")
        covered = 1 if status == "passed" and not layer.get("missing_fields") else 0
        complete += covered
        layers.append(
            {
                "key": key,
                "label": label,
                "status": "passed" if covered else status,
                "required_fields": required_fields,
                "stock_count": 1,
                "observed_stock_count": 1 if (layer.get("row_count") or 0) > 0 else 0,
                "covered_stock_count": covered,
                "coverage_pct": 100.0 if covered else 0.0,
                "missing_stock_codes": [str(fact_evidence.get("stock_code") or "current_stock")] if not covered else [],
                "partial_stock_codes": [str(fact_evidence.get("stock_code") or "current_stock")] if status == "partial" else [],
                "source_ids": list(layer.get("source_ids") or []),
            }
        )
    status = "passed" if complete == len(definitions) else "partial" if complete else "missing"
    return {
        "trade_date": fact_evidence.get("trade_date"),
        "status": status,
        "stock_count": 1,
        "total_mapped_count": 1,
        "complete_stock_count": complete // len(definitions) if complete == len(definitions) else 0,
        "coverage_pct": round(complete / len(definitions) * 100, 2),
        "truncated": False,
        "layers": layers,
        "incomplete_layers": [item["key"] for item in layers if item["status"] != "passed"],
        "source_policy": "只统计本次事实融合评分使用的四层个股事实；不包含市场公共层和未评分上下文。",
    }


def _score_capital_flow(layer: dict[str, Any]) -> tuple[Any, float | None, bool]:
    row = _fact_row(layer)
    net = _number(row.get("net_mf_amount"))
    gross = sum(abs(_number(row.get(field)) or 0) for field in ("buy_sm_amount", "buy_md_amount", "buy_lg_amount", "buy_elg_amount"))
    if net is None or gross <= 0:
        return {"net_mf_amount": net, "gross_amount": gross or None}, 50.0, True
    balance = _clip(net / gross, -1, 1)
    return {"net_mf_amount": net, "gross_amount": gross, "balance_ratio": balance}, _clip(50 + balance * 50), False


def _score_valuation(layer: dict[str, Any]) -> tuple[Any, float, bool]:
    row = _fact_row(layer)
    pe_ttm = _number(row.get("pe_ttm"))
    pb = _number(row.get("pb"))
    if pe_ttm is not None and pe_ttm > 0:
        score = 90 if pe_ttm <= 10 else 75 if pe_ttm <= 20 else 55 if pe_ttm <= 40 else 35
        return {"pe_ttm": pe_ttm, "pb": pb}, float(score), False
    if pb is not None and pb > 0:
        score = 90 if pb <= 1 else 75 if pb <= 2 else 55 if pb <= 4 else 35
        return {"pe_ttm": pe_ttm, "pb": pb}, float(score), False
    return {"pe_ttm": pe_ttm, "pb": pb}, 50.0, True


def _score_turnover(layer: dict[str, Any]) -> tuple[Any, float, bool]:
    turnover = _number(_fact_row(layer).get("turnover_rate"))
    if turnover is None:
        return None, 50.0, True
    score = 90 if turnover >= 5 else 75 if turnover >= 2 else 60 if turnover >= 0.8 else 35
    return turnover, float(score), False


def _score_momentum(daily: dict[str, Any]) -> tuple[dict[str, Any], float, bool]:
    raw = {
        "return_20d": _number(daily.get("return_20d")),
        "return_60d": _number(daily.get("return_60d")),
    }
    scores = []
    if raw["return_20d"] is not None:
        scores.append(_score_return(raw["return_20d"], strong=20, weak=8))
    if raw["return_60d"] is not None:
        scores.append(_score_return(raw["return_60d"], strong=35, weak=12))
    if not scores:
        return {**raw, "sub_scores": []}, 50.0, True
    return {**raw, "sub_scores": [round(item, 4) for item in scores]}, round(sum(scores) / len(scores), 4), len(scores) < 2


def _score_gross_margin(value: float | None) -> float | None:
    if value is None:
        return None
    if value >= 40:
        return 90.0
    if value >= 20:
        return 75.0
    if value >= 10:
        return 60.0
    if value >= 0:
        return 45.0
    return 25.0


def _score_financial_quality(financial: dict[str, Any]) -> tuple[dict[str, Any], float, bool]:
    raw = {
        "roe": _number(financial.get("roe")),
        "revenue_yoy": _number(financial.get("or_yoy")),
        "netprofit_yoy": _number(financial.get("netprofit_yoy")),
        "grossprofit_margin": _number(financial.get("grossprofit_margin")),
    }
    components = [
        _score_roe(raw["roe"]),
        _score_growth(raw["revenue_yoy"]),
        _score_growth(raw["netprofit_yoy"]),
        _score_gross_margin(raw["grossprofit_margin"]),
    ]
    available = [item for item in components if item is not None]
    if not available:
        return {**raw, "sub_scores": []}, 50.0, True
    return (
        {**raw, "sub_scores": [round(item, 4) for item in available]},
        round(sum(available) / len(available), 4),
        len(available) < len(components),
    )


def _score_risk_control(financial: dict[str, Any]) -> tuple[Any, float, bool]:
    debt_to_assets = _number(financial.get("debt_to_assets"))
    if debt_to_assets is None:
        return {"debt_to_assets": None}, 50.0, True
    if debt_to_assets <= 30:
        score = 90
    elif debt_to_assets <= 50:
        score = 75
    elif debt_to_assets <= 65:
        score = 55
    elif debt_to_assets <= 75:
        score = 35
    else:
        score = 20
    return {"debt_to_assets": debt_to_assets}, float(score), False


def compute_stock_fact_score(profile: dict[str, Any], fact_evidence: dict[str, Any]) -> dict[str, Any]:
    """Compute the explainable stock score from persisted historical facts."""
    if (profile.get("financial_boundary") or {}).get("is_boundary"):
        return _individual_boundary_score(
            profile,
            score_type="stock_fact",
            score_name="事实融合个股评分",
            score_version=STOCK_FACT_SCORE_VERSION,
        )
    daily = profile.get("daily_summary") or {}
    financial = profile.get("financial_summary") or {}
    sources = profile.get("source_summary") or []
    capital_layer = _fact_layer(fact_evidence, "capital_flow")
    valuation_layer = _fact_layer(fact_evidence, "valuation")
    adjustment_layer = _fact_layer(fact_evidence, "adjustment_factor")
    corporate_layer = _fact_layer(fact_evidence, "corporate_actions")
    overseas_layer = _fact_layer(fact_evidence, "overseas_commodity")
    macro_layer = _fact_layer(fact_evidence, "macro_series")

    capital_raw, capital_score, capital_missing = _score_capital_flow(capital_layer)
    valuation_raw, valuation_score, valuation_missing = _score_valuation(valuation_layer)
    liquidity_raw, liquidity_score, liquidity_missing = _score_turnover(valuation_layer)
    momentum_raw, momentum_score, momentum_missing = _score_momentum(daily)
    financial_raw, financial_score, financial_missing = _score_financial_quality(financial)
    risk_raw, risk_score, risk_missing = _score_risk_control(financial)
    stock_layers = [
        _fact_layer(fact_evidence, key)
        for key in ("stock_daily", "capital_flow", "valuation", "adjustment_factor")
    ]
    quality_statuses = [str(layer.get("status") or "missing") for layer in stock_layers]
    quality_score = round(sum(status == "passed" for status in quality_statuses) / len(quality_statuses) * 100, 4)
    quality_missing = any(status in {"missing", "failed", "unknown"} for status in quality_statuses)
    fact_quality_evidence = [item for layer in stock_layers for item in _fact_refs(layer, "layer_status")]

    specs = [
        ("trend_momentum", "趋势与动量", momentum_raw, momentum_score, "daily_summary.return_20d / daily_summary.return_60d", evidence_from_source_summary(sources, ["stock_daily"]), momentum_missing, "20 日与 60 日收益分别标准化后取均值；缺少任一周期会标记部分覆盖。"),
        ("capital_flow_balance", "资金流净额占比", capital_raw, capital_score, "capital_flow.net_mf_amount / gross_amount", _fact_refs(capital_layer, "net_mf_amount"), capital_missing, "资金流分 = 50 + 净额/买入金额绝对值之比 × 50，并限制在 0-100。"),
        ("valuation", "估值位置", valuation_raw, valuation_score, "valuation.pe_ttm / valuation.pb", _fact_refs(valuation_layer, "pe_ttm / pb"), valuation_missing, "优先使用正 PE-TTM，缺失时使用 PB；负 PE 不作为估值结论。"),
        ("liquidity", "换手与流动性", liquidity_raw, liquidity_score, "valuation.turnover_rate", _fact_refs(valuation_layer, "turnover_rate"), liquidity_missing, "换手率 >= 5、2、0.8 分别对应高、中高、中等流动性分。"),
        ("financial_quality", "财务质量", financial_raw, financial_score, "financial_summary.roe / or_yoy / netprofit_yoy / grossprofit_margin", evidence_from_source_summary(sources, ["financial"]), financial_missing, "ROE、营收同比、净利润同比和毛利率分别标准化后取可用均值；缺少字段明确标记。"),
        ("risk_control", "风险控制", risk_raw, risk_score, "financial_summary.debt_to_assets", evidence_from_source_summary(sources, ["financial"]), risk_missing, "资产负债率 <= 30、50、65、75 分层；越高风险分越低。"),
        ("fact_quality", "事实覆盖质量", quality_statuses, quality_score, "fact_evidence.stock_layers.status", fact_quality_evidence, quality_missing, "按行情、资金流、估值、复权因子四类事实通过比例计分。"),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=raw_value,
            score=round(float(score), 4),
            weight=STOCK_FACT_WEIGHTS[factor_id],
            rule=rule,
            evidence=evidence,
            source_field=source_field,
            missing=missing,
            source_refs=[str(item.get("source_id")) for item in evidence if item.get("source_id")],
        )
        for factor_id, label, raw_value, score, source_field, evidence, missing, rule in specs
    ]
    result = build_score_result(
        score_type="stock_fact",
        score_name="事实融合个股评分",
        score_version=STOCK_FACT_SCORE_VERSION,
        factors=factors,
        weights=STOCK_FACT_WEIGHTS,
        formula="趋势动量×20% + 资金流×20% + 估值×15% + 流动性×10% + 财务质量×20% + 风险控制×10% + 事实质量×5%",
        methodology="事实融合评分 V2：只使用指定交易日已落库的可审计事实；财务质量和风险控制独立计算，缺失字段保留中性分并在质量状态中明确提示。公司行动、海外商品和宏观序列继续作为未评分上下文保留。",
        disclaimer="该评分用于研究排序和证据核验，不构成投资建议，也不代表可执行交易信号。",
        as_of=fact_evidence.get("trade_date") or profile.get("profile_at"),
    )
    coverage = _fact_score_coverage(fact_evidence)
    result["quality_status"] = "partial" if result["missing_items"] or coverage["status"] != "passed" else "passed"
    result["source_quality"]["quality_status"] = result["quality_status"]
    result["source_quality"]["fact_trade_date"] = fact_evidence.get("trade_date")
    result["source_quality"]["fact_layers"] = {
        key: {"status": value.get("status"), "row_count": value.get("row_count"), "source_ids": value.get("source_ids") or []}
        for key, value in (fact_evidence.get("facts") or {}).items()
        if isinstance(value, dict)
    }
    result["source_quality"]["fact_coverage"] = coverage
    result["unscored_context"] = {
        "corporate_actions": {"status": corporate_layer.get("status"), "row_count": corporate_layer.get("row_count") or 0},
        "international": {
            "overseas_commodity": {"status": overseas_layer.get("status"), "row_count": overseas_layer.get("row_count") or 0},
            "macro_series": {"status": macro_layer.get("status"), "row_count": macro_layer.get("row_count") or 0},
        },
        "reason": "缺少稳定的历史变化窗口或个股/领域映射，当前只展示上下文，不改变总分。",
    }
    result["adjustment_factor_status"] = adjustment_layer.get("status")
    return result
