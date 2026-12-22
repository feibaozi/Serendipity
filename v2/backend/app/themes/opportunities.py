from __future__ import annotations

from zoneinfo import ZoneInfo

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, list_domains, load_domain_chain, load_domain_config
from app.evidence.facts import get_fact_coverage_summary
from app.themes.configuration import resolve_domain_universe_scope
from app.scoring.protocol import ScoreFactor, build_score_result, normalize_weights
from app.themes.service import (
    _attach_weight_provenance,
    _resolve_score_weights,
    _weighted_formula,
    compute_bottleneck_score,
)


CHAIN_OPPORTUNITY_SCORE_VERSION = "chain_opportunity_rule_v2"
CHAIN_OPPORTUNITY_WEIGHTS = normalize_weights(
    {
        "bottleneck_strength": 0.25,
        "profit_transmission": 0.20,
        "price_elasticity": 0.15,
        "substitution_space": 0.15,
        "a_share_mapping": 0.15,
    }
)
CHAIN_OPPORTUNITY_FACTOR_LABELS = {
    "bottleneck_strength": "瓶颈强度",
    "profit_transmission": "利润传导",
    "price_elasticity": "价格弹性",
    "substitution_space": "替代空间",
    "a_share_mapping": "A股映射",
}


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _date_text(value: Any) -> str:
    text = str(value or "")[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, float(value))), 4)


def _component_score(value: float | None, *, full_at: float, neutral_at: float = 0, inverse: bool = False) -> float:
    if value is None:
        return 50.0
    if inverse:
        value = full_at - value
        full_at = full_at - neutral_at
        neutral_at = 0
    if value >= full_at:
        return 90.0
    if value <= neutral_at:
        return 40.0
    return round(40 + (value - neutral_at) / max(1, full_at - neutral_at) * 50, 4)


def _count_score(count: int) -> float:
    if count >= 5:
        return 90.0
    if count >= 3:
        return 80.0
    if count == 2:
        return 70.0
    if count == 1:
        return 55.0
    return 25.0


def _explicit_score(supply_data: dict[str, Any], keys: tuple[str, ...]) -> tuple[float | None, str | None]:
    for key in keys:
        value = _number(supply_data.get(key))
        if value is not None:
            return _clip(value), key
    return None, None


def _factor(
    factor_id: str,
    label: str,
    raw_value: Any,
    score: float,
    weight: float,
    rule: str,
    source_field: str,
    *,
    missing: bool = False,
    source_refs: list[str] | None = None,
) -> ScoreFactor:
    return ScoreFactor(
        factor_id=factor_id,
        label=label,
        raw_value=raw_value,
        score=score,
        weight=weight,
        rule=rule,
        source_field=source_field,
        direction="positive",
        missing=missing,
        source_refs=source_refs or [f"domain_chain.{source_field}"],
    )


def compute_chain_opportunity_score(
    node: dict[str, Any],
    *,
    as_of: str | None = None,
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    weights, weight_metadata = _resolve_score_weights(
        CHAIN_OPPORTUNITY_WEIGHTS,
        scoring_overrides,
        "chain_opportunity_v2",
    )
    supply_data = node.get("supply_data") if isinstance(node.get("supply_data"), dict) else {}
    tickers = [str(item).strip() for item in node.get("a_share_tickers") or [] if str(item).strip()]
    suppliers = [str(item).strip() for item in node.get("key_suppliers") or [] if str(item).strip()]
    raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
    mapping_scope = str(
        node.get("mapping_scope")
        or raw_node.get("mapping_scope")
        or ""
    ).strip().lower()
    reference_only = mapping_scope in {"overseas_reference", "non_a_share_reference"}
    reference_mapping = node.get("international_mapping") or raw_node.get("international_mapping")
    reference_names = set()
    if isinstance(reference_mapping, (dict, list)):
        reference_names.update(name.strip() for name in reference_mapping
                               if isinstance(name, str) and name.strip())
    stocks = raw_node.get("stocks") if isinstance(raw_node.get("stocks"), dict) else {}
    overseas = stocks.get("overseas")
    if isinstance(overseas, list):
        reference_names.update(name.strip() for name in overseas
                               if isinstance(name, str) and name.strip())
    reference_count = len(reference_names)
    reference_ready = reference_only and (reference_count > 0 or bool(suppliers))
    bottleneck = compute_bottleneck_score(supply_data, scoring_overrides) if supply_data else None
    bottleneck_total = _number((bottleneck or {}).get("total_score"))

    explicit_profit, profit_field = _explicit_score(
        supply_data,
        ("profit_transmission_score", "profit_transmission_pct"),
    )
    profit_score = explicit_profit if explicit_profit is not None else round(
        (_count_score(len(tickers)) * 0.65)
        + (_count_score(len(suppliers)) * 0.35)
        if not reference_only
        else (_count_score(len(tickers)) * 0.45)
        + (_count_score(len(suppliers) + reference_count) * 0.55),
        4,
    )
    profit_source = profit_field or (
        "a_share_tickers/key_suppliers_proxy"
        if not reference_only
        else "international_mapping/stocks.overseas/key_suppliers_reference"
    )
    profit_missing = explicit_profit is None and not tickers and not suppliers and not reference_count

    price_raw = _number(supply_data.get("price_change_6m"))
    explicit_elasticity, elasticity_field = _explicit_score(supply_data, ("price_elasticity_score",))
    price_score = explicit_elasticity if explicit_elasticity is not None else _component_score(price_raw, full_at=30)
    price_source = elasticity_field or "price_change_6m_proxy"
    price_missing = explicit_elasticity is None and price_raw is None and not reference_ready

    substitution_raw = _number(supply_data.get("domestic_substitution_rate"))
    # A lower domestic substitution rate means a larger replacement space.
    substitution_score = round(90 - (_clip(substitution_raw, 0, 100) * 0.5), 4) if substitution_raw is not None else 50.0
    substitution_missing = substitution_raw is None and not reference_ready

    mapping_score = _count_score(len(tickers))
    mapping_missing = not tickers and not reference_only

    snapshot_date = _date_text(as_of) or datetime.now(timezone.utc).date().isoformat()

    factors = [
        _factor(
            "bottleneck_strength",
            "瓶颈强度",
            bottleneck_total,
            bottleneck_total if bottleneck_total is not None else 50,
            weights["bottleneck_strength"],
            "引用节点瓶颈评分，瓶颈越强，产业链机会的供给约束越明显。",
            "reference_scope_neutral" if reference_ready and bottleneck_total is None else "bottleneck_score.total_score",
            missing=bottleneck_total is None and not reference_ready,
        ),
        _factor(
            "profit_transmission",
            "利润传导能力",
            {"stock_count": len(tickers), "supplier_count": len(suppliers), "explicit": explicit_profit},
            profit_score,
            weights["profit_transmission"],
            "优先使用配置中的利润传导分；缺少时以 A 股映射和供应商清晰度作为代理，并标记代理来源。",
            profit_source,
            missing=profit_missing,
        ),
        _factor(
            "price_elasticity",
            "价格弹性",
            price_raw if explicit_elasticity is None else explicit_elasticity,
            price_score,
            weights["price_elasticity"],
            "优先使用配置中的价格弹性分；缺少时以近 6 个月价格变化代理。",
            "reference_scope_neutral" if reference_ready and price_raw is None else price_source,
            missing=price_missing,
        ),
        _factor(
            "substitution_space",
            "国产替代空间",
            substitution_raw,
            substitution_score,
            weights["substitution_space"],
            "国产替代率越低，替代空间越大。",
            "reference_scope_neutral" if reference_ready and substitution_raw is None else "domestic_substitution_rate",
            missing=substitution_missing,
        ),
        _factor(
            "a_share_mapping",
            "A 股映射清晰度",
            len(tickers),
            mapping_score,
            weights["a_share_mapping"],
            "节点对应的规范 A 股代码越多，机会越容易落地为可跟踪标的；参考节点不适用该因子，按中性处理。",
            "mapping_scope/a_share_tickers",
            missing=mapping_missing,
        ),
    ]
    result = build_score_result(
        score_type="chain_opportunity",
        score_name="产业链机会评分",
        score_version=CHAIN_OPPORTUNITY_SCORE_VERSION,
        factors=factors,
        weights=weights,
        formula=f"产业链机会分 = {_weighted_formula(CHAIN_OPPORTUNITY_FACTOR_LABELS, weights)}",
        methodology="节点级产业链机会评分；缺少专用字段时使用配置中可追溯的产业链代理指标，并在数据质量中标注。",
        disclaimer="该评分用于产业链节点研究排序和风险提示，不构成投资建议。",
        as_of=f"{snapshot_date}T00:00:00+08:00",
    )
    proxy_ids = [factor.factor_id for factor in factors if factor.factor_id in {"profit_transmission", "price_elasticity"} and "proxy" in str(factor.source_field)]
    # Proxy inputs are valid, deterministic calculations and remain exposed in
    # source_quality. Only an unavailable factor makes the result partial.
    quality_status = "partial" if result["missing_items"] else "passed"
    _attach_weight_provenance(result, weight_metadata)
    result["quality_status"] = quality_status
    result["source_quality"]["quality_status"] = quality_status
    result["source_quality"]["proxy_factor_ids"] = proxy_ids
    result["source_quality"]["mapping_scope"] = mapping_scope or None
    result["source_quality"]["reference_only"] = reference_only
    result["source_quality"]["reference_evidence_count"] = reference_count
    result["source_quality"]["reference_neutral_factors"] = [
        factor.factor_id for factor in factors if factor.source_field == "reference_scope_neutral"
    ]
    result["node_id"] = str(node.get("node_id") or "")
    result["node_name"] = str(node.get("name") or node.get("node_id") or "")
    result["layer"] = node.get("layer")
    result["layer_name"] = node.get("layer_name")
    result["parent_node_id"] = node.get("parent")
    result["a_share_tickers"] = tickers
    result["a_share_names"] = [str(item) for item in node.get("a_share_names") or []]
    result["evidence_refs"] = [
        {"type": "theme_bottleneck_score", "node_id": node.get("node_id"), "score": bottleneck_total}
    ]
    return result


def _aggregate_chain_opportunity_score(
    node: dict[str, Any],
    descendants: list[dict[str, Any]],
    *,
    as_of: str,
    scoring_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate leaf-node scores for a chain container node."""

    if not descendants:
        return compute_chain_opportunity_score(node, as_of=as_of, scoring_overrides=scoring_overrides)
    resolved_weights, weight_metadata = _resolve_score_weights(
        CHAIN_OPPORTUNITY_WEIGHTS,
        scoring_overrides,
        "chain_opportunity_v2",
    )
    mapping_counts = [len(item.get("a_share_tickers") or []) for item in descendants]
    total_mapping_count = sum(mapping_counts)
    weights = [
        (count / total_mapping_count) if total_mapping_count else (1 / len(descendants))
        for count in mapping_counts
    ]
    factor_rows: list[ScoreFactor] = []
    for factor_id, factor_weight in resolved_weights.items():
        row_pairs = [
            (factor, weight)
            for item, weight in zip(descendants, weights)
            for factor in [next((factor for factor in item.get("factors") or [] if factor.get("factor_id") == factor_id), None)]
            if factor is not None
        ]
        rows = [row for row, _ in row_pairs]
        weight_total = sum(weight for _, weight in row_pairs)
        score = sum(float(row.get("score") or 0) * weight for row, weight in row_pairs) / max(1, weight_total)
        factor_rows.append(
            ScoreFactor(
                factor_id=factor_id,
                label=str((rows[0] if rows else {}).get("label") or factor_id),
                raw_value={"descendant_count": len(rows), "weighted_by": "a_share_tickers"},
                score=round(score, 4),
                weight=factor_weight,
                rule="按末端节点机会分加权聚合；有 A 股映射时按映射数量加权，否则等权。",
                evidence=[
                    {
                        "source_id": "chain_opportunity_aggregate",
                        "ok": True,
                        "detail": {"node_id": node.get("node_id"), "descendant_count": len(rows)},
                    }
                ],
                source_field=f"descendant_opportunity.{factor_id}",
                source_refs=[f"chain_opportunity.{item.get('node_id')}" for item in descendants[:20]],
                missing=not rows or all(bool(row.get("missing")) for row in rows),
            )
        )
    result = build_score_result(
        score_type="chain_opportunity",
        score_name="产业链机会评分",
        score_version=CHAIN_OPPORTUNITY_SCORE_VERSION,
        factors=factor_rows,
        weights=resolved_weights,
        formula=f"末端节点机会分按 A 股映射数量加权聚合；无映射时等权。基础权重：{_weighted_formula(CHAIN_OPPORTUNITY_FACTOR_LABELS, resolved_weights)}",
        methodology="容器节点不使用空字段默认分，改为聚合其末端细分节点，并保留子节点证据引用。",
        disclaimer="该评分用于产业链节点研究排序和风险提示，不构成投资建议。",
        as_of=f"{as_of}T00:00:00+08:00",
    )
    _attach_weight_provenance(result, weight_metadata)
    quality_status = "partial" if any(item.get("quality_status") != "passed" for item in descendants) or result["missing_items"] else "passed"
    proxy_factor_ids = sorted({
        factor_id
        for item in descendants
        for factor_id in (item.get("source_quality") or {}).get("proxy_factor_ids") or []
    })
    result["quality_status"] = quality_status
    result["source_quality"]["quality_status"] = quality_status
    result["source_quality"]["aggregated"] = True
    result["source_quality"]["descendant_count"] = len(descendants)
    result["source_quality"]["proxy_factor_ids"] = proxy_factor_ids
    result["node_id"] = str(node.get("node_id") or "")
    result["node_name"] = str(node.get("name") or node.get("node_id") or "")
    result["layer"] = node.get("layer")
    result["layer_name"] = node.get("layer_name")
    result["parent_node_id"] = node.get("parent")
    result["a_share_tickers"] = list(dict.fromkeys(
        ticker for item in descendants for ticker in item.get("a_share_tickers") or []
    ))
    result["a_share_names"] = list(dict.fromkeys(
        name for item in descendants for name in item.get("a_share_names") or []
    ))
    result["evidence_refs"] = [
        {
            "type": "aggregated_chain_opportunity",
            "node_id": node.get("node_id"),
            "descendant_ids": [item.get("node_id") for item in descendants],
        }
    ]
    return result


def _json_dump(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _json_load(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default


def _snapshot_id(domain_id: str, node_id: str, snapshot_date: str, scope_id: str | None) -> str:
    return f"chain_opportunity:{domain_id}:{node_id}:{CHAIN_OPPORTUNITY_SCORE_VERSION}:{snapshot_date}:{scope_id or 'scope_missing'}"


def persist_chain_opportunity_snapshot(
    domain_id: str,
    opportunity: dict[str, Any],
    *,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    init_db()
    node_id = str(opportunity.get("node_id") or "").strip()
    observed = datetime.fromisoformat(str(opportunity.get("as_of") or "").replace("Z", "+00:00"))
    if observed.tzinfo is None:
        raise ValueError("snapshot as_of requires an explicit timezone")
    snapshot_date = observed.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()
    if not domain_id or not node_id or not snapshot_date:
        raise ValueError("domain_id, node_id and snapshot date are required")
    from app.themes.configuration import validate_score_configuration

    validate_score_configuration(domain_id, node_id, opportunity, version=CHAIN_OPPORTUNITY_SCORE_VERSION)
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    scope_id = scope.get("universe_snapshot_id")
    snapshot_id = _snapshot_id(domain_id, node_id, snapshot_date, scope_id)
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO chain_opportunity_snapshot_v2
            (snapshot_id, domain_id, node_id, node_name, parent_node_id, layer, layer_name,
             score_version, universe_snapshot_id, scope_status, snapshot_date, as_of,
             total_score, rating, quality_status, score_json, source_quality_json,
             evidence_refs_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_id) DO UPDATE SET
                node_name=excluded.node_name,
                parent_node_id=excluded.parent_node_id,
                layer=excluded.layer,
                layer_name=excluded.layer_name,
                universe_snapshot_id=excluded.universe_snapshot_id,
                scope_status=excluded.scope_status,
                as_of=excluded.as_of,
                total_score=excluded.total_score,
                rating=excluded.rating,
                quality_status=excluded.quality_status,
                score_json=excluded.score_json,
                source_quality_json=excluded.source_quality_json,
                evidence_refs_json=excluded.evidence_refs_json,
                updated_at=excluded.updated_at
            """,
            (
                snapshot_id,
                domain_id,
                node_id,
                str(opportunity.get("node_name") or node_id),
                opportunity.get("parent_node_id"),
                opportunity.get("layer"),
                opportunity.get("layer_name"),
                CHAIN_OPPORTUNITY_SCORE_VERSION,
                scope_id,
                scope.get("status") or "scope_missing",
                snapshot_date,
                str(opportunity.get("as_of") or f"{snapshot_date}T00:00:00+08:00"),
                float(opportunity.get("total_score") or 0),
                opportunity.get("rating"),
                str(opportunity.get("quality_status") or "unknown"),
                _json_dump(opportunity),
                _json_dump(opportunity.get("source_quality") or {}),
                _json_dump(opportunity.get("evidence_refs") or []),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM chain_opportunity_snapshot_v2 WHERE snapshot_id=?", (snapshot_id,)).fetchone()
    finally:
        conn.close()
    result = dict(row)
    result["score"] = _json_load(result.pop("score_json", "{}"), {})
    result["source_quality"] = _json_load(result.pop("source_quality_json", "{}"), {})
    result["evidence_refs"] = _json_load(result.pop("evidence_refs_json", "[]"), [])
    result["universe_scope"] = scope
    return result


def list_chain_opportunity_snapshots(
    domain_id: str,
    node_id: str,
    *,
    limit: int = 90,
    universe_snapshot_id: str | None = None,
) -> dict[str, Any]:
    from app.themes.configuration import score_configuration_hash

    config_hash = score_configuration_hash(domain_id, node_id)
    init_db()
    scope = resolve_domain_universe_scope(universe_snapshot_id)
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM (
                SELECT * FROM chain_opportunity_snapshot_v2
                WHERE domain_id=? AND node_id=? AND score_version=?
                  AND json_extract(source_quality_json, '$.config_hash')=?
                  AND ((universe_snapshot_id=? ) OR (universe_snapshot_id IS NULL AND ? IS NULL))
                ORDER BY snapshot_date DESC LIMIT ?
            ) ORDER BY snapshot_date ASC
            """,
            (domain_id, node_id, CHAIN_OPPORTUNITY_SCORE_VERSION, config_hash, scope.get("universe_snapshot_id"), scope.get("universe_snapshot_id"), max(1, min(int(limit), 3650))),
        ).fetchall()
    finally:
        conn.close()
    snapshots = []
    for row in rows:
        item = dict(row)
        item["score"] = _json_load(item.pop("score_json", "{}"), {})
        item["source_quality"] = _json_load(item.pop("source_quality_json", "{}"), {})
        item["evidence_refs"] = _json_load(item.pop("evidence_refs_json", "[]"), [])
        snapshots.append(item)
    return {
        "domain_id": domain_id,
        "node_id": node_id,
        "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
        "universe_snapshot_id": scope.get("universe_snapshot_id"),
        "scope_status": scope.get("status"),
        "snapshot_count": len(snapshots),
        "snapshots": snapshots,
        "latest": snapshots[-1] if snapshots else None,
    }


def get_chain_opportunity_fact_coverage(
    domain_id: str,
    node_id: str,
    *,
    trade_date: str | None = None,
) -> dict[str, Any]:
    current = list_chain_opportunities(domain_id, limit=500, as_of=trade_date)
    opportunity = next(
        (item for item in current.get("opportunities") or [] if str(item.get("node_id") or "") == str(node_id)),
        None,
    )
    if opportunity is None:
        return {"ok": False, "data": None, "error": f"Chain opportunity not found: {node_id}"}
    tickers = list(opportunity.get("a_share_tickers") or [])
    effective_date = str(opportunity.get("snapshot_date") or trade_date or "")[:10]
    from app.platform_data.query_facade import get_domain_qdc_market_coverage, get_latest_market_trade_day

    qdc_cov = get_domain_qdc_market_coverage(tickers)
    if qdc_cov is not None:
        qdc_date = effective_date or get_latest_market_trade_day() or ""
        summary = {
            "trade_date": qdc_date,
            "status": "passed" if (qdc_date and qdc_cov["daily_covered"] == len(tickers)) else ("partial" if qdc_cov["daily_covered"] else "unavailable"),
            "stock_count": len(tickers),
            "total_mapped_count": len(tickers),
            "complete_stock_count": int(qdc_cov["daily_covered"]),
            "coverage_pct": float(qdc_cov["daily_coverage_pct"]),
            "truncated": False,
            "layers": [],
            "incomplete_layers": [],
            "source_policy": "QDC 5 域事实源（qdc_market.sqlite，stock_fact_rule_v3）。",
        }
    else:
        summary = get_fact_coverage_summary(
            trade_date=effective_date,
            stock_codes=tickers,
        )
    return {
        "ok": True,
        "data": {
            "domain_id": domain_id,
            "node_id": node_id,
            "node_name": opportunity.get("node_name"),
            "fact_coverage": summary,
        },
        "error": None,
    }


def get_chain_opportunity_snapshot_quality() -> dict[str, Any]:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS row_count,
                   COUNT(DISTINCT snapshot_date) AS date_count,
                   COUNT(DISTINCT domain_id) AS domain_count,
                   COUNT(DISTINCT node_id) AS node_count,
                   MIN(snapshot_date) AS min_snapshot_date,
                   MAX(snapshot_date) AS max_snapshot_date,
                   MAX(updated_at) AS latest_updated_at,
                   SUM(CASE WHEN quality_status='partial' THEN 1 ELSE 0 END) AS partial_count
            FROM chain_opportunity_snapshot_v2
        """
        ).fetchone()
        detail_rows = conn.execute(
            "SELECT snapshot_date, score_json FROM chain_opportunity_snapshot_v2"
        ).fetchall()
    finally:
        conn.close()
    quality = dict(row)
    valid_json_count = 0
    invalid_json_count = 0
    mapping_present_count = 0
    latest_mapping_present_count = 0
    latest_date = str(quality.get("max_snapshot_date") or "")
    for detail in detail_rows:
        try:
            score = json.loads(detail["score_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            score = {}
        if not isinstance(score, dict) or not score:
            invalid_json_count += 1
            continue
        valid_json_count += 1
        tickers = score.get("a_share_tickers")
        has_mapping = isinstance(tickers, list) and bool(tickers)
        if has_mapping:
            mapping_present_count += 1
            if str(detail["snapshot_date"] or "") == latest_date:
                latest_mapping_present_count += 1
    row_count = int(quality.get("row_count") or 0)
    latest_row_count = sum(
        str(detail["snapshot_date"] or "") == latest_date
        for detail in detail_rows
    )
    quality.update({
        "score_json_valid_count": valid_json_count,
        "score_json_invalid_count": invalid_json_count,
        "mapping_present_count": mapping_present_count,
        "mapping_missing_count": max(0, row_count - mapping_present_count),
        "mapping_coverage_pct": round(mapping_present_count / row_count * 100, 2) if row_count else 0.0,
        "latest_mapping_present_count": latest_mapping_present_count,
        "latest_mapping_missing_count": max(0, latest_row_count - latest_mapping_present_count),
        "latest_mapping_row_count": latest_row_count,
        "latest_mapping_coverage_pct": round(latest_mapping_present_count / latest_row_count * 100, 2) if latest_row_count else 0.0,
        "mapping_quality_status": (
            "passed" if row_count and mapping_present_count == row_count
            else "partial" if mapping_present_count
            else "missing"
        ),
        "latest_mapping_quality_status": (
            "passed" if latest_row_count and latest_mapping_present_count == latest_row_count
            else "partial" if latest_mapping_present_count
            else "missing"
        ),
    })
    return quality


def list_chain_opportunities(
    domain_id: str,
    *,
    limit: int = 200,
    as_of: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    from app.object_graph.service import domain_context
    from app.themes.configuration import stamp_score_configuration

    _, config_hash = domain_context(domain_id)
    if as_of is not None:
        date.fromisoformat(str(as_of)[:10])
    chain = load_domain_chain(domain_id)
    try:
        scoring_overrides = load_domain_config(domain_id).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    nodes = flatten_chain_nodes(chain)
    snapshot_date = _date_text(as_of) or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    from app.scoring.context import analysis_cutoff_for_date
    cutoff = analysis_cutoff_for_date(snapshot_date, analysis_cutoff)
    node_by_id = {str(node.get("node_id")): node for node in nodes if node.get("node_id")}
    children_by_id = {
        node_id: [child_id for child_id in node.get("children") or [] if str(child_id) in node_by_id]
        for node_id, node in node_by_id.items()
    }

    def leaf_ids(node_id: str, seen: set[str] | None = None) -> list[str]:
        seen = seen or set()
        if node_id in seen:
            return []
        seen.add(node_id)
        child_ids = children_by_id.get(node_id) or []
        if not child_ids:
            return [node_id]
        result: list[str] = []
        for child_id in child_ids:
            result.extend(leaf_ids(child_id, seen.copy()))
        return list(dict.fromkeys(result))

    leaf_results = {
        node_id: compute_chain_opportunity_score(
            node_by_id[node_id],
            as_of=snapshot_date,
            scoring_overrides=scoring_overrides,
        )
        for node_id in node_by_id
        if not children_by_id.get(node_id)
    }
    opportunities = []
    for node_id, node in node_by_id.items():
        if node_id in leaf_results:
            opportunities.append(leaf_results[node_id])
            continue
        descendants = [leaf_results[item] for item in leaf_ids(node_id) if item in leaf_results]
        opportunities.append(
            _aggregate_chain_opportunity_score(
                node,
                descendants,
                as_of=snapshot_date,
                scoring_overrides=scoring_overrides,
            )
        )
    for opportunity in opportunities:
        opportunity["as_of"] = datetime.fromisoformat(cutoff).replace(microsecond=0).isoformat()
        stamp_score_configuration(opportunity, config_hash)
    opportunities.sort(key=lambda item: (float(item.get("total_score") or 0), int(item.get("layer") or 0)), reverse=True)
    return {
        "domain_id": domain_id,
        "snapshot_date": snapshot_date,
        "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
        "opportunity_count": len(opportunities),
        "opportunities": opportunities[: max(1, min(int(limit), 500))],
    }


def run_chain_opportunity_snapshot_batch(
    *,
    domain_ids: list[str] | None = None,
    nodes_per_domain: int = 200,
    universe_snapshot_id: str | None = None,
    as_of: str | None = None,
    analysis_cutoff: str | None = None,
) -> dict[str, Any]:
    requested_domains = domain_ids or [str(row.get("domain_id")) for row in list_domains() if row.get("domain_id")]
    results: list[dict[str, Any]] = []
    for domain_id in requested_domains:
        try:
            current = list_chain_opportunities(domain_id, limit=nodes_per_domain, as_of=as_of, analysis_cutoff=analysis_cutoff)
            for opportunity in current.get("opportunities") or []:
                try:
                    saved = persist_chain_opportunity_snapshot(domain_id, opportunity, universe_snapshot_id=universe_snapshot_id)
                    results.append({
                        "domain_id": domain_id,
                        "node_id": opportunity.get("node_id"),
                        "node_name": opportunity.get("node_name"),
                        "status": "partial" if opportunity.get("quality_status") != "passed" else "succeeded",
                        "snapshot_id": saved.get("snapshot_id"),
                        "total_score": saved.get("total_score"),
                        "quality_status": opportunity.get("quality_status"),
                    })
                except Exception as exc:
                    results.append({"domain_id": domain_id, "node_id": opportunity.get("node_id"), "status": "failed", "error": f"{exc.__class__.__name__}: {exc}"[:300]})
        except Exception as exc:
            results.append({"domain_id": domain_id, "status": "failed", "error": f"{exc.__class__.__name__}: {exc}"[:300]})
    return {
        "status": "failed" if any(item.get("status") == "failed" for item in results) and not any(item.get("status") in {"succeeded", "partial"} for item in results) else "partial" if any(item.get("status") in {"failed", "partial"} for item in results) else "succeeded",
        "score_version": CHAIN_OPPORTUNITY_SCORE_VERSION,
        "domain_count": len(requested_domains),
        "candidate_count": len(results),
        "succeeded_count": sum(item.get("status") == "succeeded" for item in results),
        "partial_count": sum(item.get("status") == "partial" for item in results),
        "failed_count": sum(item.get("status") == "failed" for item in results),
        "results": results,
    }


__all__ = [
    "CHAIN_OPPORTUNITY_SCORE_VERSION",
    "CHAIN_OPPORTUNITY_WEIGHTS",
    "compute_chain_opportunity_score",
    "get_chain_opportunity_fact_coverage",
    "get_chain_opportunity_snapshot_quality",
    "list_chain_opportunities",
    "list_chain_opportunity_snapshots",
    "persist_chain_opportunity_snapshot",
    "run_chain_opportunity_snapshot_batch",
]
