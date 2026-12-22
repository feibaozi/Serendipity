from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Any, Callable

from app.data_sources.router import normalize_stock_code
from app.domains.catalog import flatten_chain_nodes, get_chain_summary, list_domains, load_domain_chain, load_domain_config
from app.evidence.facts import get_fact_coverage_summary, get_fact_evidence
from app.scoring.explainable import compute_stock_fact_score
from app.stock_research.profile import build_stock_profile

ScoreReader = Callable[[str], dict[str, Any]]
THEME_INDUSTRIAL_LOGIC_SCORE_VERSION = "theme_industrial_logic_v1"
THEME_MARKET_CONFIRMATION_SCORE_VERSION = "theme_market_confirmation_v2"
THEME_MAINLINE_DYNAMIC_SCORE_VERSION = "theme_mainline_dynamic_v3"


def _to_float(value: Any) -> float | None:
    try:
        if value in (None, "", "-"):
            return None
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _component_score(value: float | None, full_at: float, neutral_at: float = 0, inverse: bool = False) -> float:
    if value is None:
        return 50
    if inverse:
        value = full_at - value
        full_at = full_at - neutral_at
        neutral_at = 0
    if value >= full_at:
        return 90
    if value <= neutral_at:
        return 40
    return round(40 + (value - neutral_at) / max(1, full_at - neutral_at) * 50, 4)


def _factor(
    factor_id: str,
    label: str,
    raw_value: Any,
    score: float,
    weight: float,
    rule: str,
    source_field: str,
    evidence: list[dict[str, Any]] | None = None,
    source_refs: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "factor_id": factor_id,
        "label": label,
        "raw_value": raw_value,
        "score": round(float(score), 4),
        "weight": round(float(weight), 4),
        "contribution": round(float(score) * float(weight), 4),
        "rule": rule,
        "source_field": source_field,
        "direction": "positive",
        "source_refs": source_refs or [f"domain_chain.{source_field}"],
        "missing": raw_value in (None, "", []),
        "evidence": list(evidence or []),
    }


def _resolve_score_weights(
    defaults: dict[str, float],
    scoring_overrides: dict[str, Any] | None,
    section: str,
) -> tuple[dict[str, float], dict[str, Any]]:
    """Resolve canonical domain weights and retain an audit trail for the UI."""
    from app.scoring.protocol import normalize_weights

    overrides = scoring_overrides if isinstance(scoring_overrides, dict) else {}
    configured = overrides.get(section)
    configured = configured if isinstance(configured, dict) else {}
    resolved = dict(defaults)
    applied_keys: list[str] = []
    invalid_keys: list[str] = []
    ignored_keys: list[str] = []
    for key, value in configured.items():
        key = str(key)
        if key not in defaults:
            ignored_keys.append(key)
            continue
        parsed = _to_float(value)
        if parsed is None or parsed < 0:
            invalid_keys.append(key)
            continue
        resolved[key] = parsed
        applied_keys.append(key)
    metadata = {
        "section": section,
        "source": "domain_config" if applied_keys else "rule_default",
        "configured_keys": applied_keys,
        "ignored_keys": ignored_keys,
        "invalid_keys": invalid_keys,
    }
    weights = {key: round(value, 4) for key, value in normalize_weights(resolved).items()}
    # Compute with the published precision so factor rows reproduce the total.
    if weights:
        largest = max(weights, key=weights.get)
        weights[largest] = round(weights[largest] + 1.0 - sum(weights.values()), 4)
    return weights, metadata


def _attach_weight_provenance(result: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    source_quality = result.setdefault("source_quality", {})
    source_quality["weight_source"] = metadata.get("source")
    source_quality["weight_section"] = metadata.get("section")
    source_quality["configured_weight_keys"] = metadata.get("configured_keys") or []
    source_quality["ignored_weight_keys"] = metadata.get("ignored_keys") or []
    source_quality["invalid_weight_keys"] = metadata.get("invalid_keys") or []
    return result


def _weighted_formula(labels: dict[str, str], weights: dict[str, float]) -> str:
    def format_percent(value: float) -> str:
        percent = float(value) * 100
        if percent.is_integer():
            return f"{percent:.0f}"
        return f"{percent:.2f}".rstrip("0").rstrip(".")

    return " + ".join(
        f"{labels[key]}×{format_percent(weights[key])}%"
        for key in weights
        if key in labels
    )


def compute_bottleneck_score(
    supply_data: dict[str, Any],
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from app.scoring.protocol import ScoreFactor, build_score_result

    gap = _to_float(supply_data.get("supply_gap_pct"))
    cycle = _to_float(supply_data.get("expansion_cycle_months"))
    price = _to_float(supply_data.get("price_change_6m"))
    substitution = _to_float(supply_data.get("domestic_substitution_rate"))
    concentration_raw = supply_data.get("supplier_concentration")
    concentration = _to_float(concentration_raw)
    if concentration is None:
        concentration = {"low": 25, "medium": 50, "high": 75}.get(str(concentration_raw or "").lower(), None)
    sanctions = bool(supply_data.get("sanctions_risk"))

    weights, weight_metadata = _resolve_score_weights(
        {
            "supply_gap": 0.25,
            "expansion_cycle": 0.20,
            "price_signal": 0.20,
            "substitution_gap": 0.20,
            "concentration": 0.10,
            "sanctions_risk": 0.05,
        },
        scoring_overrides,
        "bottleneck_v2",
    )
    specs = [
        _factor(
            "supply_gap",
            "供应缺口",
            gap,
            _component_score(gap, full_at=30),
            weights["supply_gap"],
            "供应缺口越高，说明产业链瓶颈越强。",
            "supply_gap_pct",
        ),
        _factor(
            "expansion_cycle",
            "扩产周期",
            cycle,
            _component_score(cycle, full_at=36),
            weights["expansion_cycle"],
            "扩产周期越长，短期供给弹性越低。",
            "expansion_cycle_months",
        ),
        _factor(
            "price_signal",
            "价格信号",
            price,
            _component_score(price, full_at=20),
            weights["price_signal"],
            "价格 6 个月变化越强，说明供需更紧。",
            "price_change_6m",
        ),
        _factor(
            "substitution_gap",
            "国产替代缺口",
            substitution,
            _component_score(substitution, full_at=20, neutral_at=80, inverse=True),
            weights["substitution_gap"],
            "国产替代率越低，卡点属性越强。",
            "domestic_substitution_rate",
        ),
        _factor(
            "concentration",
            "供应商集中度",
            concentration_raw,
            _component_score(concentration, full_at=80),
            weights["concentration"],
            "供应商集中度越高，议价能力和扰动弹性越强。",
            "supplier_concentration",
        ),
        _factor(
            "sanctions_risk",
            "制裁风险",
            sanctions,
            85 if sanctions else 45,
            weights["sanctions_risk"],
            "存在制裁风险时，供应安全溢价更高。",
            "sanctions_risk",
        ),
    ]
    factors = [
        ScoreFactor(
            factor_id=str(item["factor_id"]),
            label=str(item["label"]),
            raw_value=item.get("raw_value"),
            score=float(item.get("score") or 0),
            weight=float(item.get("weight") or 0),
            rule=str(item.get("rule") or ""),
            evidence=[],
            source_field=str(item.get("source_field") or item.get("factor_id")),
            direction="positive",
            missing=bool(item.get("missing")),
            source_refs=list(item.get("source_refs") or []),
        )
        for item in specs
    ]
    result = build_score_result(
        score_type="theme_bottleneck",
        score_name="题材瓶颈评分",
        score_version="bottleneck_rule_score_v0",
        factors=factors,
        weights=weights,
        formula="瓶颈分 = Σ(产业链瓶颈因子标准化分 × 配置权重)",
        methodology="规则型产业链瓶颈评分，综合供应缺口、扩产周期、价格信号、国产替代缺口、供应商集中度和制裁风险。",
        disclaimer="该评分用于题材研究和产业链瓶颈识别，不构成投资建议。",
    )
    return _attach_weight_provenance(result, weight_metadata)


def _score_count(count: int, *, strong: int, medium: int, weak: int = 1) -> float:
    if count >= strong:
        return 90
    if count >= medium:
        return 75
    if count >= weak:
        return 60
    return 35


def _source_evidence(source_summary: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    evidence = []
    for source in source_summary or []:
        if not isinstance(source, dict):
            continue
        evidence.append(
            {
                "ok": bool(source.get("ok")),
                "source_id": source.get("source_id"),
                "latest_date": source.get("latest_date"),
                "is_fallback": bool(source.get("is_fallback")),
                "detail": source,
            }
        )
    return evidence


def _theme_terms(node: dict[str, Any]) -> list[str]:
    raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
    values: list[Any] = [node.get("name")]
    for key in ("alias", "aliases", "keywords", "tags"):
        value = raw_node.get(key)
        values.extend(value if isinstance(value, list) else [value])
    terms = []
    for value in values:
        term = str(value or "").strip()
        if len(term) >= 2 and term not in terms:
            terms.append(term)
    return terms


def build_theme_dynamic_context(
    domain_id: str,
    node: dict[str, Any],
    stock_scores: list[dict[str, Any]] | None = None,
    news_feed_reader: Callable[..., dict[str, Any]] | None = None,
    fact_date: str | None = None,
) -> dict[str, Any]:
    """Collect stock inputs and non-scoring news metadata."""
    if news_feed_reader is None:
        from app.news_policy.service import build_news_policy_feed

        news_feed_reader = build_news_policy_feed

    try:
        news_result = news_feed_reader(domain_id=domain_id, limit=50)
    except Exception as exc:
        news_result = {"ok": False, "error": exc.__class__.__name__, "data": None}
    news_data = (news_result.get("data") or {}) if isinstance(news_result, dict) else {}
    terms = _theme_terms(node)
    theme_id = str(node.get("node_id") or "")
    relevant_articles = []
    for article in news_data.get("articles") or []:
        if not isinstance(article, dict):
            continue
        article_text = f"{article.get('title') or ''} {article.get('summary') or ''}"
        related_themes = [str(item) for item in article.get("related_themes") or []]
        if theme_id in related_themes or any(term in article_text for term in terms):
            relevant_articles.append(article)
    news_sources = news_data.get("source_summary") or []
    news_available = bool(news_result.get("ok")) if isinstance(news_result, dict) else False

    effective_fact_date = str(fact_date or "").strip()[:10] or None
    rows = [row for row in stock_scores or [] if isinstance(row, dict) and row.get("ok")]
    momentum_values: list[float] = []
    score_values: list[float] = []
    capital_flow_scores: list[float] = []
    fact_quality_scores: list[float] = []
    profile_sources: list[dict[str, Any]] = []
    for row in rows:
        score = row.get("score") or {}
        if isinstance(score, dict):
            score_total = _to_float(score.get("total_score"))
            if score_total is not None:
                score_values.append(score_total)
            for factor in score.get("factors") or []:
                if not isinstance(factor, dict):
                    continue
                factor_id = str(factor.get("factor_id") or "")
                raw_value = factor.get("raw_value")
                if factor_id == "trend_momentum":
                    momentum = _to_float((raw_value or {}).get("return_20d")) if isinstance(raw_value, dict) else None
                    if momentum is not None:
                        momentum_values.append(momentum)
                elif factor_id == "capital_flow_balance":
                    score_value = _to_float(factor.get("score"))
                    if score_value is not None:
                        capital_flow_scores.append(score_value)
                elif factor_id == "fact_quality":
                    quality_value = _to_float(factor.get("score"))
                    if quality_value is not None:
                        fact_quality_scores.append(quality_value)
        profile = row.get("profile") or {}
        profile_sources.extend(profile.get("source_summary") or [])
    positive_pct = round(sum(1 for value in momentum_values if value > 0) / len(momentum_values) * 100, 4) if momentum_values else None
    median_score = None
    if score_values:
        ordered = sorted(score_values)
        middle = len(ordered) // 2
        median_score = ordered[middle] if len(ordered) % 2 else round((ordered[middle - 1] + ordered[middle]) / 2, 4)

    return {
        "context_version": "theme_dynamic_context_v2",
        "fact_date": effective_fact_date,
        "as_of": f"{effective_fact_date}T16:00:00+08:00" if effective_fact_date else news_data.get("feed_at") or datetime.now(timezone.utc).isoformat(),
        "news_policy_heat": {
            "available": news_available,
            "relevant_count": len(relevant_articles) if news_available else None,
            "matched_terms": sorted({term for article in relevant_articles for term in article.get("matched_terms") or []}),
            "source_summary": news_sources,
        },
        "stock_momentum_breadth": {
            "available": bool(momentum_values),
            "positive_count": sum(1 for value in momentum_values if value > 0),
            "sample_count": len(momentum_values) if momentum_values else None,
            "positive_pct": positive_pct,
            "source_summary": profile_sources,
        },
        "stock_score_quality": {
            "available": bool(score_values),
            "sample_count": len(score_values) if score_values else None,
            "median_score": median_score,
            "source_summary": profile_sources,
        },
        "stock_capital_flow": {
            "available": bool(capital_flow_scores),
            "sample_count": len(capital_flow_scores) if capital_flow_scores else None,
            "average_score": round(sum(capital_flow_scores) / len(capital_flow_scores), 4) if capital_flow_scores else None,
            "source_summary": profile_sources,
        },
        "fact_quality": {
            "available": bool(fact_quality_scores),
            "sample_count": len(fact_quality_scores) if fact_quality_scores else None,
            "coverage_pct": round(sum(fact_quality_scores) / len(fact_quality_scores), 4) if fact_quality_scores else None,
            "source_summary": profile_sources,
        },
    }


def _score_result_quality(result: dict[str, Any]) -> dict[str, Any]:
    quality_status = "partial" if result.get("missing_items") else "passed"
    result["quality_status"] = quality_status
    result.setdefault("source_quality", {})["quality_status"] = quality_status
    return result


def _build_score_analysis(result: dict[str, Any], *, focus: str) -> str:
    factors = [item for item in result.get("factors") or [] if item.get("score") is not None]
    score = _to_float(result.get("total_score"))
    if not factors or score is None:
        return f"{focus}暂无足够的因子数据，当前不能形成稳定判断。"
    strongest = max(factors, key=lambda item: float(item.get("score") or 0))
    weakest = min(factors, key=lambda item: float(item.get("score") or 0))
    if score >= 80:
        band = "偏强"
    elif score >= 65:
        band = "中上"
    elif score >= 50:
        band = "中性"
    else:
        band = "偏弱"
    message = (
        f"{focus}当前为{band}（{score:.1f}）。最强支撑是“{strongest.get('label') or strongest.get('factor_id')}”"
        f"（{float(strongest.get('score') or 0):.1f}），相对短板是“{weakest.get('label') or weakest.get('factor_id')}”"
        f"（{float(weakest.get('score') or 0):.1f}）。"
    )
    missing = result.get("missing_items") or []
    if missing:
        message += f"当前缺失 {len(missing)} 项证据，结论只能作为部分判断：{'、'.join(str(item) for item in missing)}。"
    else:
        message += "本次纳入的因子均有可用证据。"
    return message


def compute_industrial_logic_score(
    node: dict[str, Any],
    bottleneck_score: dict[str, Any] | None = None,
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Score the slow-moving supply-chain logic independently from market confirmation."""
    from app.scoring.protocol import ScoreFactor, build_score_result

    supply_data = node.get("supply_data") or {}
    supplier_count = len(node.get("key_suppliers") or [])
    stock_count = len(node.get("a_share_tickers") or [])
    mapping_scope = str(node.get("mapping_scope") or "").strip().lower()
    reference_only = mapping_scope in {"overseas_reference", "non_a_share_reference"}
    international_mapping = node.get("international_mapping")
    reference_evidence_count = (
        len(international_mapping)
        if isinstance(international_mapping, dict)
        else len(international_mapping)
        if isinstance(international_mapping, list)
        else 0
    )
    reference_ready = reference_only and (supplier_count > 0 or reference_evidence_count > 0)
    concentration_raw = supply_data.get("supplier_concentration")
    concentration = _to_float(concentration_raw)
    if concentration is None:
        concentration = {"low": 25, "medium": 50, "high": 75}.get(str(concentration_raw or "").lower())
    sanctions_raw = supply_data.get("sanctions_risk")
    sanctions_score = 85 if sanctions_raw is True else 45 if sanctions_raw is False else 50
    weights, weight_metadata = _resolve_score_weights(
        {
            "supply_gap": 0.20,
            "expansion_cycle": 0.15,
            "localization_gap": 0.15,
            "supplier_concentration": 0.15,
            "sanctions_risk": 0.10,
            "supplier_visibility": 0.15,
            "mapping_breadth": 0.10,
        },
        scoring_overrides,
        "industrial_logic_v1",
    )
    mapping_ready = stock_count > 0 or reference_ready
    visibility_count = supplier_count or stock_count or reference_evidence_count
    visibility_score = _score_count(visibility_count, strong=6, medium=3) if visibility_count else 50
    visibility_source = (
        "key_suppliers"
        if supplier_count
        else "a_share_tickers_proxy"
        if stock_count
        else "international_mapping_proxy"
        if reference_evidence_count
        else "key_suppliers"
    )
    specs = [
        ("supply_gap", "供应缺口", supply_data.get("supply_gap_pct"), _component_score(_to_float(supply_data.get("supply_gap_pct")), full_at=30) if supply_data.get("supply_gap_pct") not in (None, "") else 50, weights["supply_gap"], "supply_data.supply_gap_pct", "供需缺口越高，产业约束越强。", supply_data.get("supply_gap_pct") in (None, "") and not reference_ready),
        ("expansion_cycle", "扩产周期", supply_data.get("expansion_cycle_months"), _component_score(_to_float(supply_data.get("expansion_cycle_months")), full_at=36) if supply_data.get("expansion_cycle_months") not in (None, "") else 50, weights["expansion_cycle"], "supply_data.expansion_cycle_months", "扩产周期越长，供给短期越难释放。", supply_data.get("expansion_cycle_months") in (None, "") and not reference_ready),
        ("localization_gap", "国产替代空间", supply_data.get("domestic_substitution_rate"), _component_score(_to_float(supply_data.get("domestic_substitution_rate")), full_at=20, neutral_at=80, inverse=True) if supply_data.get("domestic_substitution_rate") not in (None, "") else 50, weights["localization_gap"], "supply_data.domestic_substitution_rate", "国产替代率越低，结构性替代空间越大。", supply_data.get("domestic_substitution_rate") in (None, "") and not reference_ready),
        ("supplier_concentration", "供应商集中度", concentration_raw, _component_score(concentration, full_at=80) if concentration is not None else 50, weights["supplier_concentration"], "supply_data.supplier_concentration" if concentration is not None else "neutral_default", "供应商越集中，产业链扰动和议价约束越强；未配置时保留中性状态。", concentration is None and not mapping_ready),
        ("sanctions_risk", "制裁与供应安全风险", sanctions_raw, sanctions_score, weights["sanctions_risk"], "supply_data.sanctions_risk" if sanctions_raw in {True, False} else "neutral_default", "存在制裁或供应安全风险时，结构性稀缺溢价更高；未观测到配置时保留中性状态。", sanctions_raw not in {True, False} and not mapping_ready),
        ("supplier_visibility", "关键供应商清晰度", visibility_count, visibility_score, weights["supplier_visibility"], visibility_source, "关键供应商越清晰，产业链验证和个股筛选越可执行；缺少供应商名单时以已映射参与方做代理。", visibility_count == 0),
        ("mapping_breadth", "产业链 A 股映射基础", stock_count, _score_count(stock_count, strong=8, medium=4) if stock_count else 50, weights["mapping_breadth"], "a_share_tickers", "可映射的 A 股参与方越多，产业逻辑越容易落到研究对象。", stock_count == 0 and not reference_ready),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=raw_value,
            score=float(score),
            weight=weight,
            rule=rule,
            source_field=source_field,
            direction="positive",
            missing=missing,
            source_refs=[f"domain_chain.{source_field}"],
        )
        for factor_id, label, raw_value, score, weight, source_field, rule, missing in specs
    ]
    result = build_score_result(
        score_type="theme_industrial_logic",
        score_name="产业链逻辑分",
        score_version=THEME_INDUSTRIAL_LOGIC_SCORE_VERSION,
        factors=factors,
        weights=weights,
        formula=_weighted_formula(
            {
                "supply_gap": "供应缺口",
                "expansion_cycle": "扩产周期",
                "localization_gap": "国产替代空间",
                "supplier_concentration": "供应商集中度",
                "sanctions_risk": "供应安全风险",
                "supplier_visibility": "供应商清晰度",
                "mapping_breadth": "A股映射基础",
            },
            weights,
        ),
        methodology="产业链逻辑分衡量慢变量：供给约束、扩产难度、国产替代空间、供应集中度、供应安全风险、参与方清晰度和可映射研究对象。它不读取短期涨跌，不因为市场暂未启动而自动降低产业逻辑。",
        disclaimer="产业链逻辑分用于识别结构性研究机会，不构成投资建议。",
    )
    result["analysis"] = _build_score_analysis(result, focus="产业链逻辑分")
    result["source_quality"]["bottleneck_score_version"] = (bottleneck_score or {}).get("score_version")
    result["source_quality"]["mapping_scope"] = mapping_scope or None
    result["source_quality"]["reference_only"] = reference_only
    result["source_quality"]["reference_evidence_count"] = reference_evidence_count
    result["source_quality"]["proxy_factor_ids"] = [
        "supplier_visibility"
    ] if supplier_count == 0 and visibility_count else []
    result["source_quality"]["neutral_factor_ids"] = [
        factor[0] for factor in specs
        if factor[0] in {"supplier_concentration", "sanctions_risk"} and factor[2] in (None, "")
    ]
    result["source_quality"]["reference_neutral_factors"] = [
        factor[0]
        for factor in specs
        if factor[-1] is False and (
            factor[2] in (None, "")
            or factor[0] == "mapping_breadth" and factor[2] == 0
        )
    ] if reference_ready else []
    return _score_result_quality(_attach_weight_provenance(result, weight_metadata))


def _compute_theme_market_confirmation_v2(
    node: dict[str, Any],
    dynamic_context: dict[str, Any],
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from app.scoring.protocol import ScoreFactor, build_score_result

    stock_quality = dynamic_context.get("stock_score_quality") or {}
    momentum = dynamic_context.get("stock_momentum_breadth") or {}
    capital = dynamic_context.get("stock_capital_flow") or {}
    fact_quality = dynamic_context.get("fact_quality") or {}
    stock_market_eligibility = dynamic_context.get("stock_market_eligibility") or {}
    stock_market_not_applicable = stock_market_eligibility.get("status") == "not_applicable"
    weights, weight_metadata = _resolve_score_weights(
        {
            "stock_score_quality": 0.30,
            "stock_momentum_breadth": 0.25,
            "capital_flow_confirmation": 0.20,
            "fact_quality": 0.10,
        },
        scoring_overrides,
        "market_confirmation_v2",
    )
    specs = [
        ("stock_score_quality", "关联个股评分分布", stock_quality.get("median_score") if stock_quality.get("available") else None, _component_score(_to_float(stock_quality.get("median_score")), full_at=80, neutral_at=40) if stock_quality.get("available") else 50, weights["stock_score_quality"], "stock_fact_rule_v2.median_total_score", "取关联个股事实评分中位数，避免单只股票主导题材评价。", not stock_quality.get("available") and not stock_market_not_applicable, _source_evidence(stock_quality.get("source_summary"))),
        ("stock_momentum_breadth", "个股上涨广度", momentum.get("positive_pct") if momentum.get("available") else None, _component_score(_to_float(momentum.get("positive_pct")), full_at=70, neutral_at=30) if momentum.get("available") else 50, weights["stock_momentum_breadth"], "stock_fact_rule_v2.trend_momentum.return_20d_positive_pct", "20 日收益为正的关联个股比例越高，题材参与面越一致。", not momentum.get("available") and not stock_market_not_applicable, _source_evidence(momentum.get("source_summary"))),
        ("capital_flow_confirmation", "资金流确认", capital.get("average_score") if capital.get("available") else None, _to_float(capital.get("average_score")) if capital.get("available") else 50, weights["capital_flow_confirmation"], "stock_fact_rule_v2.capital_flow_balance.score", "取关联个股资金流因子平均分，确认上涨是否有资金配合。", not capital.get("available") and not stock_market_not_applicable, _source_evidence(capital.get("source_summary"))),
        ("fact_quality", "事实覆盖质量", fact_quality.get("coverage_pct") if fact_quality.get("available") else None, _component_score(_to_float(fact_quality.get("coverage_pct")), full_at=100, neutral_at=50) if fact_quality.get("available") else 50, weights["fact_quality"], "stock_fact_rule_v2.source_quality.fact_coverage", "按关联个股事实评分中四层输入的平均覆盖质量计分。", not fact_quality.get("available") and not stock_market_not_applicable, _source_evidence(fact_quality.get("source_summary"))),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=raw_value,
            score=float(score),
            weight=weight,
            rule=rule,
            evidence=evidence,
            source_field=source_field,
            direction="positive",
            missing=missing,
            source_refs=[str(item.get("source_id")) for item in evidence if item.get("source_id")] or [source_field],
        )
        for factor_id, label, raw_value, score, weight, source_field, rule, missing, evidence in specs
    ]
    result = build_score_result(
        score_type="theme_market_confirmation",
        score_name="市场验证分",
        score_version=THEME_MARKET_CONFIRMATION_SCORE_VERSION,
        factors=factors,
        weights=weights,
        formula=_weighted_formula(
            {
                "stock_score_quality": "个股评分分布",
                "stock_momentum_breadth": "上涨广度",
                "capital_flow_confirmation": "资金流确认",
                "fact_quality": "事实覆盖质量",
            },
            weights,
        ),
        methodology="市场验证分衡量关联个股是否整体变强、上涨是否具有广度、资金是否确认以及事实是否完整；不计入新闻或催化数值，不替代产业链逻辑分。",
        disclaimer="市场验证分用于识别正在形成的市场主线，不构成投资建议。",
        as_of=dynamic_context.get("as_of"),
    )
    result["analysis"] = _build_score_analysis(result, focus="市场验证分")
    result["source_quality"]["fact_date"] = dynamic_context.get("fact_date")
    result["source_quality"]["news_relevant_count"] = (dynamic_context.get("news_policy_heat") or {}).get("relevant_count")
    if stock_market_not_applicable:
        result["source_quality"]["stock_market_eligibility"] = stock_market_eligibility
        result["source_quality"]["not_applicable_factor_ids"] = [
            "stock_score_quality",
            "stock_momentum_breadth",
            "capital_flow_confirmation",
            "fact_quality",
        ]
        result["analysis"] += " 目标日关联标的均不可交易，四项个股市场验证因子按中性处理，不判定为源数据缺失。"
    return _score_result_quality(_attach_weight_provenance(result, weight_metadata))


def _compute_theme_mainline_dynamic_v3(
    node: dict[str, Any],
    bottleneck_score: dict[str, Any] | None,
    dynamic_context: dict[str, Any],
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from app.scoring.protocol import ScoreFactor, build_score_result

    industrial = compute_industrial_logic_score(node, bottleneck_score, scoring_overrides)
    market = _compute_theme_market_confirmation_v2(node, dynamic_context, scoring_overrides)
    weights, weight_metadata = _resolve_score_weights(
        {"industrial_logic": 0.45, "market_confirmation": 0.55},
        scoring_overrides,
        "mainline_components_v3",
    )
    component_evidence = [
        {
            "ok": item.get("quality_status") == "passed",
            "source_id": item.get("score_version"),
            "latest_date": dynamic_context.get("fact_date"),
            "is_fallback": False,
            "detail": {"total_score": item.get("total_score"), "missing_items": item.get("missing_items") or []},
        }
        for item in (industrial, market)
    ]
    factors = [
        ScoreFactor(
            factor_id="industrial_logic",
            label="产业链逻辑分",
            raw_value={"total_score": industrial.get("total_score"), "score_version": industrial.get("score_version")},
            score=float(industrial.get("total_score") or 50),
            weight=weights["industrial_logic"],
            rule="综合供需缺口、扩产周期、替代空间、供应集中度、供应安全、供应商清晰度和映射基础。",
            evidence=[component_evidence[0]],
            source_field="components.industrial_logic.total_score",
            source_refs=["theme_industrial_logic_v1"],
            missing=industrial.get("quality_status") != "passed",
        ),
        ScoreFactor(
            factor_id="market_confirmation",
            label="市场验证分",
            raw_value={"total_score": market.get("total_score"), "score_version": market.get("score_version")},
            score=float(market.get("total_score") or 50),
            weight=weights["market_confirmation"],
            rule="综合关联个股事实评分、上涨广度、资金流和事实覆盖质量。",
            evidence=[component_evidence[1]],
            source_field="components.market_confirmation.total_score",
            source_refs=[THEME_MARKET_CONFIRMATION_SCORE_VERSION],
            missing=market.get("quality_status") != "passed",
        ),
    ]
    result = build_score_result(
        score_type="theme_mainline",
        score_name="综合主线分",
        score_version=THEME_MAINLINE_DYNAMIC_SCORE_VERSION,
        factors=factors,
        weights=weights,
         formula=_weighted_formula(
             {"industrial_logic": "产业链逻辑分", "market_confirmation": "市场验证分"},
             weights,
         ),
        methodology="综合主线分不替代两个子分：产业链逻辑分回答‘为什么值得研究’，市场验证分回答‘市场是否正在确认’。两者必须同时展示，单一高分不能掩盖另一侧的缺失或偏弱。",
        disclaimer="综合主线分用于研究排序和主线识别，不构成投资建议。",
        as_of=dynamic_context.get("as_of"),
    )
    result["components"] = {
        "industrial_logic": industrial,
        "market_confirmation": market,
    }
    result["source_quality"]["fact_date"] = dynamic_context.get("fact_date")
    result["source_quality"]["component_quality"] = {
        "industrial_logic": industrial.get("quality_status"),
        "market_confirmation": market.get("quality_status"),
    }
    return _score_result_quality(_attach_weight_provenance(result, weight_metadata))


def compute_theme_mainline_score(
    node: dict[str, Any],
    bottleneck_score: dict[str, Any] | None = None,
    dynamic_context: dict[str, Any] | None = None,
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if dynamic_context is None:
        dynamic_context = {"context_version": "theme_dynamic_context_v2"}
    if dynamic_context.get("context_version") != "theme_dynamic_context_v2":
        raise ValueError("theme_dynamic_context_v2_required")
    return _compute_theme_mainline_dynamic_v3(node, bottleneck_score, dynamic_context, scoring_overrides)

def _stock_pairs(node: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    tickers = list(node.get("a_share_tickers") or [])
    names = list(node.get("a_share_names") or [])
    pairs = []
    for index, code in enumerate(tickers[:limit]):
        pairs.append({"stock_code": code, "stock_name": names[index] if index < len(names) else None})
    return pairs


def _node_to_theme(
    node: dict[str, Any],
    stock_limit: int = 8,
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bottleneck = compute_bottleneck_score(node.get("supply_data") or {}, scoring_overrides) if node.get("supply_data") else None
    industrial_logic = compute_industrial_logic_score(node, bottleneck, scoring_overrides)
    mainline = compute_theme_mainline_score(node, bottleneck, scoring_overrides=scoring_overrides)
    return {
        "theme_id": node["node_id"],
        "theme_name": node.get("name") or node["node_id"],
        "parent_node_id": node.get("parent"),
        "layer": node.get("layer"),
        "layer_name": node.get("layer_name"),
        "node_type": node.get("node_type"),
        "description": node.get("description") or "",
        "stock_count": len(node.get("a_share_tickers") or []),
        "stocks": _stock_pairs(node, stock_limit),
        "supply_data": node.get("supply_data") or {},
        "mainline_score": mainline,
        "industrial_logic_score": industrial_logic,
        "bottleneck_score": bottleneck,
    }


def _fact_score_row(stock: dict[str, Any], fact_date: str, *, analysis_cutoff: str | None = None) -> dict[str, Any]:
    code = normalize_stock_code(stock.get("stock_code"))
    try:
        from app.db.connection import get_market_db_path

        if get_market_db_path(configured_only=True) is not None:
            from app.scoring.stock_fact_v3 import compute_stock_fact_v3

            v3 = compute_stock_fact_v3(code, fact_date)
            return {
                "stock_code": code,
                "stock_name": stock.get("stock_name") or v3.get("stock_name"),
                "ok": True,
                "status": "scored" if v3.get("total_score") is not None else "missing",
                "total_score": v3.get("total_score"),
                "rating": v3.get("rating"),
                "quality_status": v3.get("quality_status"),
                "score_version": v3.get("score_version"),
                "fact_coverage": {"status": v3.get("quality_status"), "trade_date": fact_date},
                "missing_items": list(v3.get("missing_dimensions") or []),
            }
        if analysis_cutoff:
            from app.stock_research.evaluation import evaluate_stock
            evaluated = evaluate_stock(code, as_of=analysis_cutoff, universe_snapshot_id=None)
            data = evaluated.get("data") or {}
            if not evaluated.get("ok") or (data.get("context") or {}).get("trade_date") != fact_date:
                return {"stock_code": code, "stock_name": stock.get("stock_name"), "ok": False,
                        "error": evaluated.get("error") or "fact_date_mismatch"}
            profile_result = {"ok": True, "data": data.get("profile") or {}}
            score = data["fact_score"]
        else:
            profile_result = build_stock_profile(symbol=code, lookback_days=180, as_of_date=fact_date)
        if not profile_result.get("ok"):
            return {"stock_code": code, "stock_name": stock.get("stock_name"), "ok": False, "error": profile_result.get("error")}
        if not analysis_cutoff:
            facts = get_fact_evidence(trade_date=fact_date, stock_code=code)
            score = compute_stock_fact_score(profile_result.get("data") or {}, facts)
        if score.get("input_status") == "individual_boundary":
            return {
                "stock_code": code,
                "stock_name": stock.get("stock_name"),
                "ok": True,
                "status": "excluded",
                "quality_status": "individual_boundary",
                "total_score": None,
                "rating": None,
                "fact_coverage": {},
                "missing_items": [],
                "boundary_cells": list(score.get("boundary_cells") or []),
            }
        return {
            "stock_code": code,
            "stock_name": stock.get("stock_name"),
            "ok": True,
            "status": "scored",
            "total_score": score.get("total_score"),
            "rating": score.get("rating"),
            "quality_status": score.get("quality_status"),
            "fact_coverage": (score.get("source_quality") or {}).get("fact_coverage") or {},
            "missing_items": list(score.get("missing_items") or []),
        }
    except Exception as exc:
        return {
            "stock_code": code,
            "stock_name": stock.get("stock_name"),
            "ok": False,
            "error": f"{exc.__class__.__name__}: {exc}"[:240],
        }


def build_fact_score_summary(
    stocks: list[dict[str, Any]],
    *,
    mapped_count: int,
    fact_date: str | None,
    reason: str = "仅展示当前样本的事实评分分布，不参与上层评分。",
    unavailable_reason: str = "没有可用事实日，暂不计算关联个股事实评分。",
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    fact_date = str(fact_date or "")
    if not fact_date:
        return {
            "score_version": "stock_fact_rule_v2",
            "trade_date": None,
            "status": "unavailable",
            "mapped_count": mapped_count,
            "sample_count": len(stocks),
            "sample_limit": len(stocks),
            "scored_count": 0,
            "complete_coverage_count": 0,
            "scores": [],
            "reason": unavailable_reason,
        }
    max_workers = max(1, min(5, len(stocks)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        rows = list(executor.map(
            lambda stock: _fact_score_row(stock, fact_date, analysis_cutoff=analysis_cutoff)
            if analysis_cutoff else _fact_score_row(stock, fact_date), stocks))
    excluded = [row for row in rows if row.get("status") == "excluded"]
    eligible_rows = [row for row in rows if row.get("status") != "excluded"]
    scored = [row for row in eligible_rows if row.get("ok") and row.get("total_score") is not None]
    values = [float(row["total_score"]) for row in scored]
    complete_count = sum(
        (row.get("fact_coverage") or {}).get("status") == "passed"
        for row in scored
    )
    unresolved_count = len(eligible_rows) - len(scored)
    if eligible_rows and scored and unresolved_count == 0 and complete_count == len(scored):
        status = "passed"
    elif scored:
        status = "partial"
    elif excluded and not eligible_rows:
        status = "excluded"
    else:
        status = "missing"
    from app.db.connection import get_market_db_path

    active_version = "stock_fact_rule_v3" if get_market_db_path(configured_only=True) is not None else "stock_fact_rule_v2"
    return {
        "score_version": active_version,
        "trade_date": fact_date,
        "status": status,
        "mapped_count": mapped_count,
        "sample_count": len(stocks),
        "sample_limit": len(stocks),
        "eligible_sample_count": len(eligible_rows),
        "scored_count": len(scored),
        "complete_coverage_count": complete_count,
        "excluded_boundary_count": len(excluded),
        "excluded_boundary_stock_codes": [str(row.get("stock_code") or "") for row in excluded],
        "excluded_boundary_cells": [
            {"stock_code": row.get("stock_code"), "cells": list(row.get("boundary_cells") or [])}
            for row in excluded
        ],
        "unresolved_count": unresolved_count,
        "average_score": round(sum(values) / len(values), 2) if values else None,
        "median_score": round(float(median(values)), 2) if values else None,
        "min_score": round(min(values), 2) if values else None,
        "max_score": round(max(values), 2) if values else None,
        "scores": rows,
        "reason": reason,
    }


def _build_fact_score_summary(theme: dict[str, Any], stocks: list[dict[str, Any]], *, analysis_cutoff=None) -> dict[str, Any]:
    coverage = theme.get("fact_coverage") if isinstance(theme.get("fact_coverage"), dict) else {}
    return build_fact_score_summary(
        stocks,
        mapped_count=int(theme.get("stock_count") or 0),
        fact_date=coverage.get("trade_date"),
        analysis_cutoff=analysis_cutoff,
        reason="仅展示当前题材详情样本的事实评分分布，不参与题材主线评分。",
    )


def list_domain_themes(domain_id: str, stock_limit: int = 8) -> dict[str, Any]:
    from app.object_graph.service import domain_context
    from app.themes.configuration import stamp_score_configuration

    _, config_hash = domain_context(domain_id)
    chain = load_domain_chain(domain_id)
    try:
        scoring_overrides = load_domain_config(domain_id).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    nodes = flatten_chain_nodes(chain)
    candidate_nodes = [
        node for node in nodes
        if int(node.get("layer") or 0) >= 2
    ]
    themes = [
        _node_to_theme(node, stock_limit=stock_limit, scoring_overrides=scoring_overrides)
        for node in candidate_nodes
    ]
    for theme in themes:
        stamp_score_configuration(theme["mainline_score"], config_hash)
    themes.sort(key=lambda item: ((item.get("mainline_score") or {}).get("total_score") or 0, (item.get("bottleneck_score") or {}).get("total_score") or 0, item.get("stock_count") or 0), reverse=True)
    return {
        "ok": True,
        "data": {
            "domain_id": domain_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "theme_count": len(themes),
            "themes": themes,
        },
        "error": None,
    }


def _default_fact_score_reader(symbol: str, fact_date: str | None) -> dict[str, Any]:
    code = normalize_stock_code(symbol)
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import get_latest_market_trade_day
        from app.scoring.stock_fact_v3 import compute_stock_fact_v3

        effective_date = str(fact_date or get_latest_market_trade_day() or "").strip()[:10]
        if effective_date:
            v3 = compute_stock_fact_v3(code, effective_date)
            return {
                "ok": True,
                "data": {
                    "profile": {"identity": {"stock_code": code, "stock_name": v3.get("stock_name")}},
                    "score": v3,
                    "fact_evidence": {"status": v3.get("quality_status"), "trade_date": effective_date},
                },
                "error": None,
            }
    profile_result = build_stock_profile(symbol=code, lookback_days=180, as_of_date=fact_date)
    if not profile_result.get("ok"):
        return {"ok": False, "data": {"profile": profile_result.get("data")}, "error": profile_result.get("error")}
    profile = profile_result.get("data") or {}
    facts = get_fact_evidence(trade_date=fact_date, stock_code=code)
    return {
        "ok": True,
        "data": {
            "profile": profile,
            "score": compute_stock_fact_score(profile, facts),
            "fact_evidence": facts,
        },
        "error": None,
    }


def get_theme_detail(
    domain_id: str,
    theme_id: str,
    stock_limit: int = 5,
    include_stock_scores: bool = False,
    include_dynamic_score: bool = False,
    include_fact_scores: bool = False,
    score_reader: ScoreReader | None = None,
    fact_date: str | None = None,
    review_date: str | None = None,
    include_review_context: bool = True,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    from app.object_graph.service import domain_context
    from app.themes.configuration import stamp_score_configuration

    _, config_hash = domain_context(domain_id)
    chain = load_domain_chain(domain_id)
    try:
        scoring_overrides = load_domain_config(domain_id).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    nodes = flatten_chain_nodes(chain)
    node = next((item for item in nodes if item.get("node_id") == theme_id), None)
    if node is None:
        return {"ok": False, "data": None, "error": f"Theme not found: {theme_id}"}
    theme = _node_to_theme(node, stock_limit=stock_limit, scoring_overrides=scoring_overrides)
    from app.db.connection import get_market_db_path

    if get_market_db_path(configured_only=True) is not None:
        from app.platform_data.query_facade import get_latest_market_trade_day

        qdc_date = fact_date or get_latest_market_trade_day() or ""
        tickers = list(node.get("a_share_tickers") or [])
        theme["fact_coverage"] = {
            "trade_date": qdc_date,
            "status": "passed" if qdc_date else "unavailable",
            "stock_count": len(tickers),
            "total_mapped_count": len(tickers),
            "complete_stock_count": len(tickers) if qdc_date else 0,
            "coverage_pct": 100.0 if (qdc_date and tickers) else 0.0,
            "truncated": False,
            "layers": [],
            "incomplete_layers": [],
            "source_policy": "QDC 5 域事实源（qdc_market.sqlite，stock_fact_rule_v3）。",
        }
    else:
        try:
            theme["fact_coverage"] = get_fact_coverage_summary(
                trade_date=fact_date,
                stock_codes=list(node.get("a_share_tickers") or []),
            )
        except ValueError:
            theme["fact_coverage"] = {
                "trade_date": fact_date or "",
                "status": "unavailable",
                "stock_count": 0,
                "total_mapped_count": len(node.get("a_share_tickers") or []),
                "complete_stock_count": 0,
                "coverage_pct": 0.0,
                "truncated": False,
                "layers": [],
                "incomplete_layers": [],
                "source_policy": "当前应用库无旧版事实日数据。",
            }
    effective_fact_date = str(
        (theme.get("fact_coverage") or {}).get("trade_date") or fact_date or ""
    ).strip()[:10] or None
    score_reader = score_reader or (lambda symbol: _default_fact_score_reader(symbol, effective_fact_date))
    related_scores = []
    stocks = list(theme.get("stocks") or [])
    if include_fact_scores:
        theme["fact_score_summary"] = _build_fact_score_summary(theme, stocks, analysis_cutoff=analysis_cutoff)

    review_context = None
    if include_review_context:
        from app.research.theme_review_context import build_theme_review_context

        review_context_result = build_theme_review_context(
            domain_id=domain_id,
            theme_id=theme_id,
            before_trade_date=review_date or effective_fact_date,
        )
        review_context = review_context_result.get("data") if review_context_result.get("ok") else None

    def score_row(stock: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
        data = result.get("data") or {}
        profile = data.get("profile") or {}
        return {
            "stock_code": stock.get("stock_code"),
            "stock_name": stock.get("stock_name"),
            "ok": bool(result.get("ok")),
            "score": (data.get("score") or {}) if result.get("ok") else None,
            "profile": profile if result.get("ok") else {},
            "error": result.get("error"),
        }

    def safe_score_reader(symbol: str, reader: ScoreReader | None = None) -> dict[str, Any]:
        try:
            return (reader or score_reader)(symbol)
        except Exception as exc:
            return {"ok": False, "data": None, "error": exc.__class__.__name__}

    if include_dynamic_score:
        dynamic_score_reader = score_reader

        def read_news() -> dict[str, Any]:
            if analysis_cutoff:
                return {"ok": False, "data": {"articles": [], "source_summary": []},
                        "error": "standard_text_impacts_are_consumed_separately"}
            from app.news_policy.service import build_news_policy_feed

            try:
                return build_news_policy_feed(domain_id=domain_id, limit=50)
            except Exception as exc:
                return {"ok": False, "data": None, "error": exc.__class__.__name__}

        max_workers = max(1, min(5, len(stocks) + 1))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            score_futures = {
                index: executor.submit(
                    safe_score_reader,
                    str(stock.get("stock_code") or ""),
                    dynamic_score_reader,
                )
                for index, stock in enumerate(stocks)
            }
            news_future = executor.submit(read_news)
            score_results = {
                index: future.result()
                for index, future in score_futures.items()
            }
            news_result = news_future.result()
        related_scores = [score_row(stock, score_results[index]) for index, stock in enumerate(stocks)]
        dynamic_context = build_theme_dynamic_context(
            domain_id,
            node,
            related_scores,
            news_feed_reader=lambda **_: news_result,
            fact_date=effective_fact_date,
        )
        if analysis_cutoff:
            dynamic_context["as_of"] = datetime.fromisoformat(analysis_cutoff).replace(microsecond=0).isoformat()
        theme["mainline_score"] = compute_theme_mainline_score(
            node,
            theme.get("bottleneck_score"),
            dynamic_context=dynamic_context,
            scoring_overrides=scoring_overrides,
        )
        components = theme["mainline_score"].get("components") or {}
        theme["industrial_logic_score"] = components.get("industrial_logic") or theme.get("industrial_logic_score")
        theme["market_confirmation_score"] = components.get("market_confirmation")
    elif include_stock_scores:
        for stock in stocks:
            related_scores.append(score_row(stock, safe_score_reader(str(stock.get("stock_code") or ""))))
    stamp_score_configuration(theme["mainline_score"], config_hash)
    parents = []
    parent_id = node.get("parent")
    while parent_id:
        parent = next((item for item in nodes if item.get("node_id") == parent_id), None)
        if not parent:
            break
        parents.append({"node_id": parent.get("node_id"), "name": parent.get("name"), "layer": parent.get("layer")})
        parent_id = parent.get("parent")
    return {
        "ok": True,
        "data": {
            "domain_id": domain_id,
            "theme": theme,
            "parent_path": list(reversed(parents)),
            "children": [{"node_id": item.get("node_id"), "name": item.get("name")} for item in nodes if item.get("parent") == theme_id],
            "stock_scores": related_scores,
            "review_context": review_context,
            "dynamic_score_requested": include_dynamic_score,
            "fact_scores_requested": include_fact_scores,
        },
        "error": None,
    }


def build_domain_overview(domain_id: str, theme_limit: int = 10) -> dict[str, Any]:
    cfg = load_domain_config(domain_id)
    summary = get_chain_summary(domain_id)
    themes_result = list_domain_themes(domain_id, stock_limit=5)
    themes = ((themes_result.get("data") or {}).get("themes") or [])[:theme_limit]
    return {
        "ok": True,
        "data": {
            "domain": cfg,
            "chain_summary": summary,
            "top_themes": themes,
            "available_domain_count": len(list_domains()),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "error": None,
    }
