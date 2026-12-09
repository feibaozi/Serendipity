"""Single-day, read-only linkage preview for historical scoring layers."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from app.data_history.exceptions import list_confirmed_financial_exemption_cells
from app.scoring.snapshots import current_research_rows
from app.db.connection import get_conn, init_db
from app.domains.catalog import flatten_chain_nodes, load_domain_chain, load_domain_config
from app.market_universe.scope import resolve_universe_scope
from app.scoring.explainable import STOCK_ALPHA_SCORE_VERSION
from app.signals.trade_execution import compute_trade_signal_score
from app.themes.historical_theme_score import recompute_historical_theme_score
from app.themes.opportunities import compute_chain_opportunity_score
from app.themes.stages import compute_theme_stage


HISTORICAL_SCORING_LINKAGE_RECOMPUTE_VERSION = "historical_scoring_linkage_recompute_v1"


def _date_text(value: Any, field_name: str = "trade_date") -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _load_json(value: Any, default: Any) -> Any:
    if isinstance(value, type(default)):
        return value
    try:
        parsed = json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _row_with_json(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    item = dict(row)
    for field in fields:
        default = [] if field.endswith("_json") and field in {"factor_breakdown_json", "evidence_refs_json"} else {}
        item[field.removesuffix("_json")] = _load_json(item.pop(field, ""), default)
    return item


def _strict_scope(scope: dict[str, Any]) -> bool:
    snapshot = scope.get("snapshot") or {}
    return (
        str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
        and str(snapshot.get("quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
        and str(snapshot.get("state_quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    )


def _visible_event(event: dict[str, Any], target_date: str) -> bool:
    event_date = str(event.get("event_date") or "")[:10]
    published_date = str(event.get("published_at") or "")[:10]
    as_of_date = str(event.get("as_of") or "")[:10]
    return bool(
        event_date
        and event_date <= target_date
        and (not published_date or published_date <= target_date)
        and (not as_of_date or as_of_date <= target_date)
    )


def _theme_nodes(domain_id: str) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in flatten_chain_nodes(load_domain_chain(domain_id)):
        node_id = str(node.get("node_id") or "").strip()
        if not node_id or node_id in seen:
            continue
        if int(node.get("layer") or 0) < 2 or not node.get("a_share_tickers"):
            continue
        seen.add(node_id)
        nodes.append(node)
    return nodes


def _load_inputs(
    *,
    domain_id: str,
    target_date: str,
    universe_snapshot_id: str,
    nodes: list[dict[str, Any]],
) -> dict[str, Any]:
    codes = sorted({str(code).strip() for node in nodes for code in node.get("a_share_tickers") or [] if str(code).strip()})
    theme_ids = sorted({str(node.get("node_id") or "").strip() for node in nodes if node.get("node_id")})
    init_db()
    conn = get_conn()
    try:
        environment_row = conn.execute(
            "SELECT * FROM market_environment_snapshot_v2 WHERE trade_date=? ORDER BY updated_at DESC LIMIT 1",
            (target_date,),
        ).fetchone()

        stock_rows: list[dict[str, Any]] = []
        if codes:
            placeholders = ",".join("?" for _ in codes)
            rows = conn.execute(
                f"""
                SELECT * FROM stock_score_snapshot_v2
                WHERE stock_code IN ({placeholders})
                  AND score_version=?
                  AND snapshot_date=?
                  AND universe_snapshot_id=?
                ORDER BY updated_at DESC, snapshot_id ASC
                """,
                [*codes, STOCK_ALPHA_SCORE_VERSION, target_date, universe_snapshot_id],
            ).fetchall()
            stock_rows = [
                _row_with_json(row, ("score_json", "source_quality_json"))
                for row in rows
            ]

        history_rows: list[dict[str, Any]] = []
        if theme_ids:
            placeholders = ",".join("?" for _ in theme_ids)
            rows = conn.execute(
                f"""
                SELECT * FROM theme_score_snapshot_v2
                WHERE domain_id=?
                  AND theme_id IN ({placeholders})
                  AND snapshot_date<?
                  AND universe_snapshot_id=?
                ORDER BY theme_id, snapshot_date ASC, updated_at ASC, snapshot_id ASC
                """,
                [domain_id, *theme_ids, target_date, universe_snapshot_id],
            ).fetchall()
            history_rows = [
                _row_with_json(row, ("score_json", "source_quality_json"))
                for row in rows
            ]
    finally:
        conn.close()

    stock_by_code: dict[str, dict[str, Any]] = {}
    for row in current_research_rows(stock_rows, domain_id, f"{target_date}T23:59:59+08:00"):
        stock_by_code.setdefault((str(row.get("stock_code") or "").strip(), row["chain_node_id"]), row)

    history_by_theme: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in history_rows:
        history_by_theme[str(row.get("theme_id") or "").strip()].append(row)

    boundary_by_stock: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen_boundary_cells: set[tuple[str, str, str]] = set()
    for cell in list_confirmed_financial_exemption_cells():
        stock_code = str(cell.get("stock_code") or "").strip()
        report_period = str(cell.get("report_period") or "").strip()
        field = str(cell.get("field") or "").strip()
        if not stock_code or not report_period or not field:
            continue
        fingerprint = (stock_code, report_period, field)
        if fingerprint in seen_boundary_cells:
            continue
        seen_boundary_cells.add(fingerprint)
        boundary_by_stock[stock_code].append(
            {
                "case_id": cell.get("case_id"),
                "report_period": report_period,
                "field": field,
                "evidence": cell.get("evidence") or {},
            }
        )

    environment = None
    if environment_row is not None:
        environment = _row_with_json(
            environment_row,
            ("features_json", "weights_json", "factor_breakdown_json", "source_quality_json", "evidence_refs_json"),
        )
        environment["factors"] = environment.get("factor_breakdown") or []

    return {
        "environment": environment,
        "stock_by_code": stock_by_code,
        "financial_boundary_by_stock": dict(boundary_by_stock),
        "history_by_theme": history_by_theme,
    }


def _status_from_quality(quality_status: Any) -> str:
    return "succeeded" if str(quality_status or "").lower() == "passed" else "partial"


def _theme_history(
    previous_rows: list[dict[str, Any]],
    *,
    theme_id: str,
    target_date: str,
    recomputed: dict[str, Any],
) -> list[dict[str, Any]]:
    score_version = str(recomputed.get("score_version") or "").strip()
    rows = [
        row
        for row in previous_rows
        if str(row.get("score_version") or "").strip() == score_version
        and str(row.get("snapshot_date") or "")[:10] < target_date
        and (row.get("source_quality") or {}).get("config_hash") == (recomputed.get("source_quality") or {}).get("config_hash")
    ]
    rows.append(
        {
            "snapshot_id": f"historical-recomputed:{theme_id}:{target_date}",
            "theme_id": theme_id,
            "snapshot_date": target_date,
            "as_of": recomputed.get("as_of") or f"{target_date}T23:59:59+08:00",
            "score_version": score_version,
            "total_score": recomputed.get("total_score"),
            "source_quality": recomputed.get("source_quality") or {},
        }
    )
    return rows


def _blocked_signal(*, stock_code: str, stock_name: Any, theme_id: str, node_id: str, missing: list[str]) -> dict[str, Any]:
    return {
        "stock_code": stock_code,
        "stock_name": stock_name,
        "theme_id": theme_id,
        "chain_node_id": node_id,
        "status": "blocked",
        "missing_components": missing,
        "total_score": None,
        "action_label": None,
        "quality_status": "blocked",
        "proxy_factor_ids": [],
        "factors": [],
        "calculation_explanation": _calculation_explanation(
            {},
            missing_components=missing,
            disclaimer="缺少上游输入，本次不形成动作信号。",
        ),
    }


def _excluded_boundary_signal(
    *,
    stock_code: str,
    stock_name: Any,
    theme_id: str,
    node_id: str,
    boundary_cells: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "stock_code": stock_code,
        "stock_name": stock_name,
        "theme_id": theme_id,
        "chain_node_id": node_id,
        "status": "excluded",
        "quality_status": "individual_boundary",
        "excluded": True,
        "exclusion_reason": "individual_financial_boundary",
        "boundary_cells": boundary_cells,
        "missing_components": [],
        "total_score": None,
        "action_label": None,
        "factors": [],
        "calculation_explanation": {
            "score_version": None,
            "formula": None,
            "methodology": "个股财务字段命中已确认边界，本次不参与题材动作信号聚合。",
            "disclaimer": "个股边界不代表交易结论；新数据源接入后可按精确单元重新核验。",
            "weights": {},
            "factor_count": 0,
            "missing_components": [],
            "proxy_factor_ids": [],
            "rule_checks": [],
            "features": {"excluded": True, "boundary_cells": boundary_cells},
            "source_quality": {"quality_status": "individual_boundary"},
            "evidence_refs": [],
        },
    }


def _signal_preview(
    *,
    stock_code: str,
    stock: dict[str, Any],
    domain_id: str,
    theme_id: str,
    node_id: str,
    stage: dict[str, Any],
    chain: dict[str, Any],
    environment: dict[str, Any] | None,
    theme_score_version: str,
) -> dict[str, Any]:
    score = stock.get("score") if isinstance(stock.get("score"), dict) else {}
    context = {
        "domain_id": domain_id,
        "theme_id": theme_id,
        "chain_node_id": node_id,
        "historical_linkage_preview": True,
        "theme_score_version": theme_score_version,
        "theme_stage_version": stage.get("stage_version"),
    }
    signal = compute_trade_signal_score(
        alpha_score=score,
        market_environment=environment or {},
        theme_stage=stage,
        chain_opportunity=chain,
        context=context,
    )
    return {
        "stock_code": stock_code,
        "stock_name": stock.get("stock_name"),
        "theme_id": theme_id,
        "chain_node_id": node_id,
        "status": _status_from_quality(signal.get("quality_status")),
        "missing_components": list(signal.get("missing_items") or []),
        "total_score": signal.get("total_score"),
        "action_label": signal.get("action_label"),
        "action_reason": signal.get("action_reason"),
        "action_rules": signal.get("action_rules") or [],
        "quality_status": signal.get("quality_status"),
        "proxy_factor_ids": list(signal.get("proxy_factor_ids") or []),
        "factors": signal.get("factors") or [],
        "score_type": signal.get("score_type"),
        "score_name": signal.get("score_name"),
        "score_version": signal.get("score_version"),
        "score_schema_version": signal.get("score_schema_version"),
        "weights": signal.get("weights") or {},
        "formula": signal.get("formula"),
        "methodology": signal.get("methodology"),
        "disclaimer": signal.get("disclaimer"),
        "as_of": signal.get("as_of"),
        "evaluation_context": score.get("evaluation_context"),
        "source_quality": signal.get("source_quality") or {},
        "calculation_explanation": _calculation_explanation(
            signal,
            missing_components=list(signal.get("missing_items") or []),
            proxy_factor_ids=list(signal.get("proxy_factor_ids") or []),
            rule_checks=list(signal.get("action_rules") or []),
        ),
    }


def _layer_status(*statuses: str) -> str:
    normalized = {str(status or "blocked") for status in statuses}
    if "blocked" in normalized:
        return "blocked"
    if "partial" in normalized:
        return "partial"
    return "succeeded"


def _unique_strings(*groups: Any) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for group in groups:
        if isinstance(group, str):
            group = [group]
        for value in group or []:
            text = str(value or "").strip()
            if text and text not in seen:
                seen.add(text)
                values.append(text)
    return values


def _factor_evidence(score: dict[str, Any] | None) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    seen: set[str] = set()
    for factor in (score or {}).get("factors") or []:
        if not isinstance(factor, dict):
            continue
        for item in factor.get("evidence") or []:
            if not isinstance(item, dict):
                continue
            identity = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
            if identity not in seen:
                seen.add(identity)
                evidence.append(item)
    return evidence


def _calculation_explanation(
    score: dict[str, Any] | None,
    *,
    missing_components: list[str] | None = None,
    proxy_factor_ids: list[str] | None = None,
    rule_checks: list[dict[str, Any]] | None = None,
    features: dict[str, Any] | None = None,
    evidence_refs: list[dict[str, Any]] | None = None,
    formula: str | None = None,
    methodology: str | None = None,
    disclaimer: str | None = None,
    weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    score = score or {}
    source_quality = score.get("source_quality") or {}
    factor_rows = [item for item in score.get("factors") or [] if isinstance(item, dict)]
    factor_missing = [item.get("factor_id") for item in factor_rows if item.get("missing")]
    factor_proxies = [item.get("factor_id") for item in factor_rows if "proxy" in str(item.get("source_field") or "")]
    refs = list(score.get("evidence_refs") or [])
    refs.extend(_factor_evidence(score))
    refs.extend(evidence_refs or [])
    unique_refs: list[dict[str, Any]] = []
    seen_refs: set[str] = set()
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        identity = json.dumps(ref, ensure_ascii=False, sort_keys=True, default=str)
        if identity not in seen_refs:
            seen_refs.add(identity)
            unique_refs.append(ref)
    return {
        "score_version": score.get("score_version"),
        "formula": formula if formula is not None else score.get("formula"),
        "methodology": methodology if methodology is not None else score.get("methodology"),
        "disclaimer": disclaimer if disclaimer is not None else score.get("disclaimer"),
        "weights": weights if weights is not None else score.get("weights") or {},
        "factor_count": len(factor_rows),
        "missing_components": _unique_strings(score.get("missing_items") or [], factor_missing, missing_components or []),
        "proxy_factor_ids": _unique_strings(source_quality.get("proxy_factor_ids") or [], factor_proxies, proxy_factor_ids or []),
        "rule_checks": rule_checks or [],
        "features": features or {},
        "source_quality": source_quality,
        "evidence_refs": unique_refs,
    }


def _theme_explanation_summary(components: list[dict[str, Any] | None]) -> dict[str, Any]:
    explanations = [item.get("calculation_explanation") or {} for item in components if isinstance(item, dict)]
    source_ids = _unique_strings(
        *[
            (item.get("source_quality") or {}).get("source_ids") or []
            for item in explanations
            if isinstance(item.get("source_quality"), dict)
        ]
    )
    evidence_count = sum(len(item.get("evidence_refs") or []) for item in explanations)
    return {
        "missing_components": _unique_strings(*(item.get("missing_components") or [] for item in explanations)),
        "proxy_factor_ids": _unique_strings(*(item.get("proxy_factor_ids") or [] for item in explanations)),
        "source_ids": source_ids,
        "evidence_count": evidence_count,
        "component_count": len(explanations),
    }


def recompute_historical_scoring_linkage(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str,
    lookback_sessions: int = 20,
) -> dict[str, Any]:
    target_date = _date_text(trade_date)
    normalized_domain = str(domain_id or "").strip()
    scope_id = str(universe_snapshot_id or "").strip()
    if not normalized_domain:
        raise ValueError("historical scoring linkage requires domain_id")
    if not scope_id:
        raise ValueError("historical scoring linkage requires universe_snapshot_id")

    scope = resolve_universe_scope(scope_id)
    try:
        scoring_overrides = load_domain_config(normalized_domain).get("scoring_overrides_v2") or {}
    except FileNotFoundError:
        scoring_overrides = {}
    theme_score = recompute_historical_theme_score(
        trade_date=target_date,
        domain_id=normalized_domain,
        universe_snapshot_id=scope_id,
        lookback_sessions=lookback_sessions,
    )
    hard_blocking_reasons = list(theme_score.get("gate", {}).get("blocking_reasons") or [])
    if not _strict_scope(scope):
        hard_blocking_reasons.append("universe_snapshot_not_strict")
    hard_blocking_reasons = list(dict.fromkeys(hard_blocking_reasons))
    base = {
        "recompute_version": HISTORICAL_SCORING_LINKAGE_RECOMPUTE_VERSION,
        "mode": "read_only",
        "trade_date": target_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "writes_performed": False,
        "future_data_used": False,
        "gate": {
            "strict_ready": not hard_blocking_reasons,
            "blocking_reasons": hard_blocking_reasons,
            "universe_scope": scope,
        },
        "rules": {
            "source_policy": "current-version theme score, target-date market environment, stock Alpha and effective chain quantitative inputs",
            "future_data_policy": "all snapshot dates and event visibility are bounded by trade_date",
            "formal_snapshot_write": "disabled",
            "chain_config_policy": "use the effective domain chain after the declared history boundary; payload-level chain revisions are not persisted yet",
            "pipeline": "theme_score -> theme_stage -> chain_opportunity -> trade_signal",
        },
        "explanation_policy": {
            "contract_version": "historical_scoring_explanation_v1",
            "display_fields": [
                "formula",
                "weights",
                "factors",
                "rule_checks",
                "proxy_factor_ids",
                "missing_components",
                "source_quality",
                "evidence_refs",
            ],
            "as_of_policy": "每个证据必须不晚于 trade_date；被排除的未来记录只计入质量说明，不进入评分。",
        },
    }
    if hard_blocking_reasons:
        return {
            **base,
            "status": "blocked",
            "layers": {},
            "theme_count": 0,
            "signal_count": 0,
            "partial_count": 0,
            "blocked_count": 0,
            "themes": [],
            "quality_summary": {
                "missing_components": list(hard_blocking_reasons),
                "proxy_factor_ids": [],
                "source_ids": [],
                "evidence_count": 0,
            },
        }

    nodes = _theme_nodes(normalized_domain)
    from app.object_graph.service import domain_context
    _, config_hash = domain_context(normalized_domain)
    node_by_id = {str(node.get("node_id")): node for node in nodes}
    inputs = _load_inputs(
        domain_id=normalized_domain,
        target_date=target_date,
        universe_snapshot_id=scope_id,
        nodes=nodes,
    )
    environment = inputs["environment"]
    theme_results = {str(item.get("theme_id")): item for item in theme_score.get("results") or []}
    theme_outputs: list[dict[str, Any]] = []
    signal_count = 0
    excluded_signal_count = 0
    partial_count = 0
    blocked_count = 0
    stage_statuses: list[str] = []
    chain_statuses: list[str] = []
    signal_statuses: list[str] = []

    for theme_id, score_item in theme_results.items():
        node = node_by_id.get(theme_id)
        score = score_item.get("recomputed") if isinstance(score_item.get("recomputed"), dict) else {}
        score_status = str(score_item.get("status") or "blocked")
        if score:
            score["calculation_explanation"] = _calculation_explanation(
                score,
                missing_components=list(score_item.get("missing_inputs") or []),
            )
        if node is None or not score:
            blocked_explanation = _calculation_explanation(
                {},
                missing_components=["theme_mapping" if node is None else "theme_score"],
                disclaimer="题材评分或产业链节点映射缺失，本次不继续计算下游层级。",
            )
            theme_outputs.append({
                "theme_id": theme_id,
                "theme_name": score_item.get("theme_name") or theme_id,
                "status": "blocked",
                "missing_components": ["theme_mapping" if node is None else "theme_score"],
                "theme_score": score_item,
                "theme_stage": None,
                "chain_opportunity": None,
                "signals": [],
                "explanation": blocked_explanation,
            })
            blocked_count += 1
            continue

        history = _theme_history(
            inputs["history_by_theme"].get(theme_id) or [],
            theme_id=theme_id,
            target_date=target_date,
            recomputed=score,
        )
        try:
            stage = compute_theme_stage(history, as_of=target_date)
            stage_status = _status_from_quality(stage.get("quality_status"))
            stage_result = {
                "as_of": stage.get("as_of"),
                "stage_version": stage.get("stage_version"),
                "status": stage_status,
                "stage_label": stage.get("stage_label"),
                "stage_score": stage.get("stage_score"),
                "confidence": stage.get("confidence"),
                "quality_status": stage.get("quality_status"),
                "features": stage.get("features") or {},
                "weights": stage.get("weights") or {},
                "source_quality": stage.get("source_quality") or {},
                "evidence_refs": stage.get("evidence_refs") or [],
                "calculation_explanation": _calculation_explanation(
                    stage,
                    missing_components=list((stage.get("source_quality") or {}).get("missing_items") or []),
                    rule_checks=list((stage.get("features") or {}).get("rules") or []),
                    features=stage.get("features") or {},
                    formula="(current_score*0.60 + momentum_score*0.25)/0.85",
                    methodology="仅使用目标日题材评分与动量计算阶段分，并依据原阶段阈值生成标签；文本影响独立展示。",
                    disclaimer="该阶段判断用于历史研究复盘，不构成买卖指令。",
                ),
            }
        except (TypeError, ValueError) as exc:
            stage_status = "blocked"
            stage_result = {
                "status": "blocked",
                "quality_status": "blocked",
                "missing_components": ["theme_stage_calculation"],
                "error": f"{exc.__class__.__name__}: {exc}",
                "calculation_explanation": _calculation_explanation(
                    {},
                    missing_components=["theme_stage_calculation"],
                    disclaimer="阶段计算失败，本次不使用阶段结果向下游传递。",
                ),
            }
        stage_statuses.append(stage_status)

        try:
            chain = compute_chain_opportunity_score(
                node,
                as_of=target_date,
                scoring_overrides=scoring_overrides,
            )
            chain["source_quality"]["config_hash"] = config_hash
            chain["as_of"] = score.get("as_of") or f"{target_date}T23:59:59+08:00"
            chain_status = _status_from_quality(chain.get("quality_status"))
            chain_result = {
                "as_of": chain.get("as_of"),
                "score_version": chain.get("score_version"),
                "status": chain_status,
                "node_id": chain.get("node_id") or theme_id,
                "node_name": chain.get("node_name") or node.get("name") or theme_id,
                "total_score": chain.get("total_score"),
                "rating": chain.get("rating"),
                "quality_status": chain.get("quality_status"),
                "factors": chain.get("factors") or [],
                "source_quality": chain.get("source_quality") or {},
                "evidence_refs": chain.get("evidence_refs") or [],
                "calculation_explanation": _calculation_explanation(
                    chain,
                    missing_components=list(chain.get("missing_items") or []),
                    proxy_factor_ids=list((chain.get("source_quality") or {}).get("proxy_factor_ids") or []),
                ),
            }
        except (TypeError, ValueError) as exc:
            chain_status = "blocked"
            chain_result = {
                "status": "blocked",
                "quality_status": "blocked",
                "missing_components": ["chain_opportunity_calculation"],
                "error": f"{exc.__class__.__name__}: {exc}",
                "calculation_explanation": _calculation_explanation(
                    {},
                    missing_components=["chain_opportunity_calculation"],
                    disclaimer="产业链机会计算失败，本次不使用产业链结果向下游传递。",
                ),
            }
        chain_statuses.append(chain_status)

        signals: list[dict[str, Any]] = []
        for stock_code in node.get("a_share_tickers") or []:
            code = str(stock_code or "").strip()
            if not code:
                continue
            boundary_cells = inputs["financial_boundary_by_stock"].get(code) or []
            if boundary_cells:
                signal = _excluded_boundary_signal(
                    stock_code=code,
                    stock_name=(inputs["stock_by_code"].get((code, theme_id)) or {}).get("stock_name"),
                    theme_id=theme_id,
                    node_id=theme_id,
                    boundary_cells=boundary_cells,
                )
                signals.append(signal)
                signal_count += 1
                excluded_signal_count += 1
                signal_statuses.append("excluded")
                continue
            stock = inputs["stock_by_code"].get((code, theme_id))
            if stock is None:
                signal = _blocked_signal(
                    stock_code=code,
                    stock_name=None,
                    theme_id=theme_id,
                    node_id=theme_id,
                    missing=["stock_score"],
                )
            elif stage_status == "blocked" or chain_status == "blocked":
                missing = []
                if stage_status == "blocked":
                    missing.append("theme_stage")
                if chain_status == "blocked":
                    missing.append("chain_opportunity")
                signal = _blocked_signal(
                    stock_code=code,
                    stock_name=stock.get("stock_name"),
                    theme_id=theme_id,
                    node_id=theme_id,
                    missing=missing,
                )
            else:
                signal = _signal_preview(
                    stock_code=code,
                    stock=stock,
                    domain_id=normalized_domain,
                    theme_id=theme_id,
                    node_id=theme_id,
                    stage=stage,
                    chain=chain,
                    environment=environment,
                    theme_score_version=str(score.get("score_version") or ""),
                )
            signals.append(signal)
            signal_count += 1
            signal_statuses.append(str(signal.get("status") or "blocked"))

        theme_status = _layer_status(score_status, stage_status, chain_status, *(str(item.get("status")) for item in signals))
        theme_outputs.append({
            "theme_id": theme_id,
            "theme_name": score_item.get("theme_name") or node.get("name") or theme_id,
            "status": theme_status,
            "theme_score": score_item,
            "theme_stage": stage_result,
            "chain_opportunity": chain_result,
            "signals": signals,
            "explanation": _theme_explanation_summary([score, stage_result, chain_result, *signals]),
            "source_summary": {
                "historical_score_rows": len(history),
                "stock_alpha_count": sum(
                    1
                    for code in node.get("a_share_tickers") or []
                    if (str(code).strip(), theme_id) in inputs["stock_by_code"]
                    and not inputs["financial_boundary_by_stock"].get(str(code).strip())
                ),
                "excluded_boundary_stock_count": sum(
                    1
                    for code in node.get("a_share_tickers") or []
                    if inputs["financial_boundary_by_stock"].get(str(code).strip())
                ),
            },
        })
        if theme_status == "partial":
            partial_count += 1
        elif theme_status == "blocked":
            blocked_count += 1

    layers = {
        "theme_score": {
            "status": str(theme_score.get("status") or "blocked"),
            "result_count": int(theme_score.get("result_count") or 0),
            "partial_count": int(theme_score.get("partial_count") or 0),
            "blocked_count": int(theme_score.get("blocked_count") or 0),
        },
        "theme_stage": {
            "status": _layer_status(*stage_statuses) if stage_statuses else "blocked",
            "result_count": len(stage_statuses),
            "partial_count": sum(status == "partial" for status in stage_statuses),
            "blocked_count": sum(status == "blocked" for status in stage_statuses),
        },
        "chain_opportunity": {
            "status": _layer_status(*chain_statuses) if chain_statuses else "blocked",
            "result_count": len(chain_statuses),
            "partial_count": sum(status == "partial" for status in chain_statuses),
            "blocked_count": sum(status == "blocked" for status in chain_statuses),
        },
        "trade_signal": {
            "status": _layer_status(*signal_statuses) if signal_statuses else "blocked",
            "result_count": signal_count,
            "excluded_count": excluded_signal_count,
            "partial_count": sum(status == "partial" for status in signal_statuses),
            "blocked_count": sum(status == "blocked" for status in signal_statuses),
        },
        "market_environment": {
            "status": "succeeded" if environment else "partial",
            "result_count": 1 if environment else 0,
            "missing_components": [] if environment else ["market_environment_snapshot"],
        },
    }
    status = "blocked" if blocked_count and not theme_outputs else "partial" if partial_count or blocked_count or any(layer["status"] == "partial" for layer in layers.values()) else "succeeded"
    quality_summary = {
        "missing_components": _unique_strings(
            *(item.get("explanation", {}).get("missing_components") or [] for item in theme_outputs)
        ),
        "proxy_factor_ids": _unique_strings(
            *(item.get("explanation", {}).get("proxy_factor_ids") or [] for item in theme_outputs)
        ),
        "source_ids": _unique_strings(
            *(item.get("explanation", {}).get("source_ids") or [] for item in theme_outputs)
        ),
        "evidence_count": sum(int(item.get("explanation", {}).get("evidence_count") or 0) for item in theme_outputs),
    }
    return {
        **base,
        "status": status,
        "layers": layers,
        "theme_count": len(theme_outputs),
        "signal_count": signal_count,
        "excluded_signal_count": excluded_signal_count,
        "excluded_boundary_stock_codes": sorted(inputs["financial_boundary_by_stock"]),
        "partial_count": partial_count,
        "blocked_count": blocked_count,
        "themes": theme_outputs,
        "quality_summary": quality_summary,
    }


__all__ = [
    "HISTORICAL_SCORING_LINKAGE_RECOMPUTE_VERSION",
    "recompute_historical_scoring_linkage",
]
