from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from app.scoring.snapshots import current_research_rows
from app.db.connection import get_conn, init_db
from app.signals.historical_replay_readiness import inspect_historical_replay_readiness
from app.signals.trade_execution import compute_trade_signal_score


HISTORICAL_DECISION_RECOMPUTE_VERSION = "historical_decision_recompute_v1"


def _load_json(value: Any, default: Any) -> Any:
    try:
        parsed = json.loads(value or "") if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _date_text(value: Any, field_name: str = "trade_date") -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _scope_clause(universe_snapshot_id: str) -> tuple[str, list[Any]]:
    return "universe_snapshot_id=?", [universe_snapshot_id]


def _row_with_json(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    item = dict(row)
    for field in fields:
        default = [] if field in {"factor_breakdown_json", "evidence_refs_json"} else {}
        item[field.removesuffix("_json")] = _load_json(item.pop(field), default)
    return item


def _load_inputs(
    *,
    domain_id: str,
    trade_date: str,
    universe_snapshot_id: str,
) -> dict[str, Any]:
    init_db()
    scope_sql, scope_params = _scope_clause(universe_snapshot_id)
    conn = get_conn()
    try:
        def query(sql: str, params: list[Any]) -> list[dict[str, Any]]:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

        env_rows = query(
            "SELECT * FROM market_environment_snapshot_v2 WHERE trade_date=? ORDER BY updated_at DESC LIMIT 1",
            [trade_date],
        )
        theme_rows = query(
            f"SELECT * FROM theme_score_snapshot_v2 WHERE domain_id=? AND snapshot_date=? AND {scope_sql} ORDER BY updated_at DESC",
            [domain_id, trade_date, *scope_params],
        )
        stage_rows = query(
            f"SELECT * FROM theme_stage_snapshot_v2 WHERE domain_id=? AND snapshot_date=? AND {scope_sql} ORDER BY updated_at DESC",
            [domain_id, trade_date, *scope_params],
        )
        chain_rows = query(
            f"SELECT * FROM chain_opportunity_snapshot_v2 WHERE domain_id=? AND snapshot_date=? AND {scope_sql} ORDER BY updated_at DESC",
            [domain_id, trade_date, *scope_params],
        )
        stock_rows = query(
            f"SELECT * FROM stock_score_snapshot_v2 WHERE snapshot_date=? AND {scope_sql} ORDER BY updated_at DESC",
            [trade_date, *scope_params],
        )
        signal_rows = query(
            f"SELECT * FROM trade_signal_snapshot_v2 WHERE domain_id=? AND snapshot_date=? AND {scope_sql} ORDER BY updated_at DESC",
            [domain_id, trade_date, *scope_params],
        )
    finally:
        conn.close()

    def parse_rows(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> list[dict[str, Any]]:
        return [_row_with_json(row, fields) for row in rows]

    parsed_env = parse_rows(
        env_rows,
        ("features_json", "weights_json", "factor_breakdown_json", "source_quality_json", "evidence_refs_json"),
    )
    parsed_theme = parse_rows(theme_rows, ("score_json", "source_quality_json"))
    parsed_stage = parse_rows(stage_rows, ("features_json", "weights_json", "source_quality_json", "evidence_refs_json"))
    parsed_chain = parse_rows(chain_rows, ("score_json", "source_quality_json", "evidence_refs_json"))
    parsed_stock = parse_rows(current_research_rows(stock_rows, domain_id, f"{trade_date}T23:59:59+08:00"), ("score_json", "source_quality_json"))
    parsed_signal = parse_rows(signal_rows, ("score_json", "source_quality_json"))

    def latest_by(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for row in rows:
            value = str(row.get(key) or "").strip()
            if value and value not in result:
                result[value] = row
        return result

    stock_by_code = {}
    for row in parsed_stock:
        stock_by_code.setdefault((row["stock_code"], row["chain_node_id"]), row)
    stage_by_theme = latest_by(parsed_stage, "theme_id")
    chain_by_node = latest_by(parsed_chain, "node_id")
    signal_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in parsed_signal:
        key = (
            str(row.get("stock_code") or "").strip(),
            str(row.get("theme_id") or "").strip(),
            str(row.get("chain_node_id") or "").strip(),
        )
        if key[0] and key not in signal_by_key:
            signal_by_key[key] = row

    return {
        "market_environment": parsed_env[0] if parsed_env else None,
        "theme_scores": parsed_theme,
        "theme_stages": parsed_stage,
        "chain_opportunities": parsed_chain,
        "stock_scores": parsed_stock,
        "trade_signals": list(signal_by_key.values()),
        "stock_by_code": stock_by_code,
        "stage_by_theme": stage_by_theme,
        "chain_by_node": chain_by_node,
    }


def _factor_deltas(old_score: dict[str, Any], new_score: dict[str, Any]) -> list[dict[str, Any]]:
    old_factors = {
        str(item.get("factor_id")): item
        for item in old_score.get("factors") or []
        if isinstance(item, dict) and item.get("factor_id")
    }
    new_factors = {
        str(item.get("factor_id")): item
        for item in new_score.get("factors") or []
        if isinstance(item, dict) and item.get("factor_id")
    }
    deltas: list[dict[str, Any]] = []
    for factor_id in sorted(set(old_factors) | set(new_factors)):
        old = old_factors.get(factor_id) or {}
        new = new_factors.get(factor_id) or {}
        old_value = old.get("score")
        new_value = new.get("score")
        delta = None
        if old_value is not None and new_value is not None:
            delta = round(float(new_value) - float(old_value), 4)
        deltas.append({
            "factor_id": factor_id,
            "label": new.get("label") or old.get("label") or factor_id,
            "old_score": old_value,
            "recomputed_score": new_value,
            "delta": delta,
            "old_missing": bool(old.get("missing")),
            "recomputed_missing": bool(new.get("missing")),
        })
    return deltas


def _recompute_one(
    signal: dict[str, Any],
    *,
    market_environment: dict[str, Any],
    stock_by_code: dict[str, dict[str, Any]],
    stage_by_theme: dict[str, dict[str, Any]],
    chain_by_node: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    stock_code = str(signal.get("stock_code") or "").strip()
    theme_id = str(signal.get("theme_id") or "").strip()
    chain_node_id = str(signal.get("chain_node_id") or "").strip()
    old_score = signal.get("score") if isinstance(signal.get("score"), dict) else {}
    stock = stock_by_code.get((stock_code, chain_node_id))
    if stock and datetime.fromisoformat(stock["analysis_cutoff"]) > datetime.fromisoformat(signal["as_of"]):
        stock = None
    stage = stage_by_theme.get(theme_id)
    chain = chain_by_node.get(chain_node_id)
    missing_components = [
        label
        for label, value in (
            ("stock_score", stock),
            ("theme_stage", stage),
            ("chain_opportunity", chain),
        )
        if value is None
    ]
    if missing_components:
        return {
            "stock_code": stock_code,
            "stock_name": signal.get("stock_name"),
            "theme_id": theme_id,
            "chain_node_id": chain_node_id,
            "status": "blocked",
            "missing_components": missing_components,
            "original": {
                "snapshot_id": signal.get("snapshot_id"),
                "total_score": signal.get("total_score"),
                "action_label": signal.get("action_label"),
                "quality_status": old_score.get("quality_status"),
            },
        }

    context = dict(old_score.get("context") or {})
    context.update({
        "domain_id": signal.get("domain_id"),
        "theme_id": theme_id,
        "chain_node_id": chain_node_id,
    })
    recomputed = compute_trade_signal_score(
        alpha_score=stock.get("score") or {},
        market_environment=market_environment,
        theme_stage=stage,
        chain_opportunity=chain.get("score") or {},
        context=context,
    )
    old_total = old_score.get("total_score", signal.get("total_score"))
    new_total = recomputed.get("total_score")
    score_delta = round(float(new_total) - float(old_total), 4) if old_total is not None and new_total is not None else None
    action_changed = str(signal.get("action_label") or "") != str(recomputed.get("action_label") or "")
    quality_changed = str(old_score.get("quality_status") or "") != str(recomputed.get("quality_status") or "")
    return {
        "stock_code": stock_code,
        "stock_name": signal.get("stock_name") or stock.get("stock_name"),
        "theme_id": theme_id,
        "chain_node_id": chain_node_id,
        "status": "changed" if action_changed or score_delta not in (None, 0) or quality_changed else "unchanged",
        "missing_components": [],
        "original": {
            "snapshot_id": signal.get("snapshot_id"),
            "score_version": signal.get("score_version"),
            "total_score": old_total,
            "action_label": signal.get("action_label"),
            "quality_status": old_score.get("quality_status"),
        },
        "recomputed": {
            "score_version": recomputed.get("score_version"),
            "total_score": new_total,
            "action_label": recomputed.get("action_label"),
            "quality_status": recomputed.get("quality_status"),
            "proxy_factor_ids": recomputed.get("proxy_factor_ids") or [],
        },
        "score_delta": score_delta,
        "action_changed": action_changed,
        "quality_changed": quality_changed,
        "factor_deltas": _factor_deltas(old_score, recomputed),
        "evidence": [
            {"source": "market_environment_snapshot_v2", "trade_date": market_environment.get("trade_date")},
            {"source": "stock_score_snapshot_v2", "snapshot_id": stock.get("snapshot_id")},
            {"source": "theme_stage_snapshot_v2", "stage_snapshot_id": stage.get("stage_snapshot_id")},
            {"source": "chain_opportunity_snapshot_v2", "snapshot_id": chain.get("snapshot_id")},
        ],
    }


def recompute_historical_decision(
    *,
    trade_date: str,
    domain_id: str,
    universe_snapshot_id: str | None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    target_date = _date_text(trade_date)
    normalized_domain = str(domain_id or "").strip()
    if not normalized_domain:
        raise ValueError("historical decision recompute requires domain_id")
    scope_id = str(universe_snapshot_id or "").strip()
    if not scope_id:
        raise ValueError("historical decision recompute requires universe_snapshot_id")

    readiness = inspect_historical_replay_readiness(
        start_date=target_date,
        end_date=target_date,
        domain_ids=[normalized_domain],
        universe_snapshot_id=scope_id,
        market=market,
    )
    base = {
        "recompute_version": HISTORICAL_DECISION_RECOMPUTE_VERSION,
        "mode": "read_only",
        "trade_date": target_date,
        "domain_id": normalized_domain,
        "universe_snapshot_id": scope_id,
        "strict_ready": bool(readiness.get("strict_ready")),
        "readiness": readiness,
        "writes_performed": False,
        "rules": {
            "source_policy": "只读指定交易日和指定宇宙作用域的已落库快照",
            "recomputed_component": "trade_signal_snapshot_v2 -> compute_trade_signal_score",
            "future_data_used": False,
        },
    }
    if not readiness.get("strict_ready"):
        return {**base, "status": "blocked", "result_count": 0, "changed_count": 0, "unchanged_count": 0, "blocked_count": 0, "results": []}

    inputs = _load_inputs(
        domain_id=normalized_domain,
        trade_date=target_date,
        universe_snapshot_id=scope_id,
    )
    signals = inputs["trade_signals"]
    if not signals:
        return {
            **base,
            "status": "no_signal",
            "result_count": 0,
            "changed_count": 0,
            "unchanged_count": 0,
            "blocked_count": 0,
            "results": [],
            "input_summary": {
                "market_environment_count": 1 if inputs["market_environment"] else 0,
                "theme_score_count": len(inputs["theme_scores"]),
                "theme_stage_count": len(inputs["theme_stages"]),
                "chain_opportunity_count": len(inputs["chain_opportunities"]),
                "stock_score_count": len(inputs["stock_scores"]),
                "trade_signal_count": 0,
            },
        }

    results = [
        _recompute_one(
            signal,
            market_environment=inputs["market_environment"] or {},
            stock_by_code=inputs["stock_by_code"],
            stage_by_theme=inputs["stage_by_theme"],
            chain_by_node=inputs["chain_by_node"],
        )
        for signal in signals
    ]
    changed_count = sum(item.get("status") == "changed" for item in results)
    unchanged_count = sum(item.get("status") == "unchanged" for item in results)
    blocked_count = sum(item.get("status") == "blocked" for item in results)
    return {
        **base,
        "status": "partial" if blocked_count else "succeeded",
        "result_count": len(results),
        "changed_count": changed_count,
        "unchanged_count": unchanged_count,
        "blocked_count": blocked_count,
        "input_summary": {
            "market_environment_count": 1 if inputs["market_environment"] else 0,
            "theme_score_count": len(inputs["theme_scores"]),
            "theme_stage_count": len(inputs["theme_stages"]),
            "chain_opportunity_count": len(inputs["chain_opportunities"]),
            "stock_score_count": len(inputs["stock_scores"]),
            "trade_signal_count": len(signals),
        },
        "results": results,
    }


__all__ = [
    "HISTORICAL_DECISION_RECOMPUTE_VERSION",
    "recompute_historical_decision",
]
