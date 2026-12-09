from __future__ import annotations

from datetime import date
from typing import Any

from app.data_history.trade_calendar import get_open_trade_dates
from app.scoring.snapshots import current_research_rows
from app.db.connection import get_conn, init_db
from app.domains.catalog import get_domain_history_metadata, list_domains


HISTORICAL_REPLAY_READINESS_VERSION = "historical_replay_readiness_v1"
MAX_MISSING_DATES = 500


def _parse_date(value: str, field_name: str) -> str:
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc


def _normalized_domains(domain_ids: list[str] | None) -> list[str]:
    requested = list(dict.fromkeys(
        str(item).strip() for item in (domain_ids or []) if str(item).strip()
    ))
    if requested:
        return requested
    return list(dict.fromkeys(
        str(row.get("domain_id") or "").strip()
        for row in list_domains()
        if str(row.get("domain_id") or "").strip()
    ))


def _date_list(rows: list[Any], key: str) -> set[str]:
    return {
        str(row[key])[:10]
        for row in rows
        if row[key]
    }


def _coverage(
    *,
    key: str,
    label: str,
    expected_dates: list[str],
    observed_dates: set[str],
    required: bool = True,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    expected = set(expected_dates)
    covered = expected & observed_dates
    missing = sorted(expected - observed_dates)
    if not expected_dates:
        status = "pending"
    elif not required and not observed_dates:
        status = "not_applicable"
    elif not missing:
        status = "passed"
    elif covered:
        status = "partial"
    else:
        status = "blocked"
    result = {
        "key": key,
        "label": label,
        "required_for_strict": required,
        "status": status,
        "expected_date_count": len(expected_dates),
        "covered_date_count": len(covered),
        "missing_date_count": len(missing),
        "coverage_pct": round(len(covered) / len(expected_dates) * 100, 2) if expected_dates else None,
        "missing_dates": missing[:MAX_MISSING_DATES],
    }
    if detail:
        result.update(detail)
    return result


def _load_readiness_rows(
    *,
    start_date: str,
    end_date: str,
    domain_ids: list[str],
    universe_snapshot_id: str | None,
) -> dict[str, list[dict[str, Any]]]:
    scope_clause = ""
    scope_params: list[Any] = []
    if universe_snapshot_id:
        scope_clause = " AND universe_snapshot_id=?"
        scope_params.append(universe_snapshot_id)
    else:
        scope_clause = " AND universe_snapshot_id IS NULL"

    domain_placeholders = ",".join("?" for _ in domain_ids)
    domain_params: list[Any] = [*domain_ids]
    conn = get_conn()
    try:
        def query(sql: str, params: list[Any]) -> list[dict[str, Any]]:
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

        rows = {
            "theme_score": query(
                f"SELECT DISTINCT domain_id, snapshot_date FROM theme_score_snapshot_v2 "
                f"WHERE snapshot_date>=? AND snapshot_date<=? AND domain_id IN ({domain_placeholders}){scope_clause}",
                [start_date, end_date, *domain_params, *scope_params],
            ),
            "theme_stage": query(
                f"SELECT DISTINCT domain_id, snapshot_date FROM theme_stage_snapshot_v2 "
                f"WHERE snapshot_date>=? AND snapshot_date<=? AND domain_id IN ({domain_placeholders}){scope_clause}",
                [start_date, end_date, *domain_params, *scope_params],
            ),
            "chain_opportunity": query(
                f"SELECT DISTINCT domain_id, snapshot_date FROM chain_opportunity_snapshot_v2 "
                f"WHERE snapshot_date>=? AND snapshot_date<=? AND domain_id IN ({domain_placeholders}){scope_clause}",
                [start_date, end_date, *domain_params, *scope_params],
            ),
            "trade_signal": query(
                f"SELECT DISTINCT domain_id, snapshot_date, stock_code FROM trade_signal_snapshot_v2 "
                f"WHERE snapshot_date>=? AND snapshot_date<=? AND COALESCE(domain_id, 'unassigned') IN ({domain_placeholders}){scope_clause}",
                [start_date, end_date, *domain_params, *scope_params],
            ),
            "stock_score": query(
                f"SELECT * FROM stock_score_snapshot_v2 "
                f"WHERE snapshot_date>=? AND snapshot_date<=?{scope_clause}",
                [start_date, end_date, *scope_params],
            ),
            "market_snapshot": query(
                "SELECT DISTINCT trade_date FROM market_snapshot_daily_v2 "
                "WHERE trade_date>=? AND trade_date<=?",
                [start_date, end_date],
            ),
            "market_environment": query(
                "SELECT DISTINCT trade_date FROM market_environment_snapshot_v2 "
                "WHERE trade_date>=? AND trade_date<=?",
                [start_date, end_date],
            ),
            "stock_daily": query(
                "SELECT DISTINCT trade_date, stock_code FROM stock_daily_v2 "
                "WHERE trade_date>=? AND trade_date<=?",
                [start_date, end_date],
            ),
        }
    finally:
        conn.close()
    rows["stock_score"] = [row for domain in domain_params for row in current_research_rows(rows["stock_score"], domain, f"{end_date}T23:59:59+08:00")]
    return rows


def _load_universe_scope(universe_snapshot_id: str | None) -> dict[str, Any]:
    if not universe_snapshot_id:
        return {
            "key": "market_universe",
            "label": "市场宇宙快照",
            "required_for_strict": True,
            "status": "blocked",
            "strict_ready": False,
            "reason": "universe_snapshot_id_required",
            "snapshot": None,
        }
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM market_universe_snapshot_v2 WHERE snapshot_id=?",
            (universe_snapshot_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return {
            "key": "market_universe",
            "label": "市场宇宙快照",
            "required_for_strict": True,
            "status": "blocked",
            "strict_ready": False,
            "reason": "universe_snapshot_not_found",
            "snapshot": None,
        }
    snapshot = dict(row)
    valid_status = str(snapshot.get("status") or "").lower() in {"completed", "passed", "ready"}
    valid_quality = str(snapshot.get("quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    valid_state = str(snapshot.get("state_quality_status") or "").lower() in {"passed", "ready", "strict_ready", "verified"}
    strict_ready = valid_status and valid_quality and valid_state
    return {
        "key": "market_universe",
        "label": "市场宇宙快照",
        "required_for_strict": True,
        "status": "passed" if strict_ready else "partial",
        "strict_ready": strict_ready,
        "reason": None if strict_ready else "universe_snapshot_quality_not_strict",
        "snapshot": {
            "snapshot_id": snapshot.get("snapshot_id"),
            "market": snapshot.get("market"),
            "as_of_date": snapshot.get("as_of_date"),
            "status": snapshot.get("status"),
            "quality_status": snapshot.get("quality_status"),
            "state_quality_status": snapshot.get("state_quality_status"),
            "member_count": snapshot.get("member_count"),
        },
    }


def _domain_layer_coverage(
    *,
    domain_id: str,
    expected_dates: list[str],
    rows: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    layers: dict[str, dict[str, Any]] = {}
    for key, label in (
        ("theme_score", "题材评分快照"),
        ("theme_stage", "题材阶段快照"),
        ("chain_opportunity", "产业链机会快照"),
        ("trade_signal", "动作信号快照"),
    ):
        observed = {
            str(row["snapshot_date"])[:10]
            for row in rows[key]
            if str(row.get("domain_id") or "") == domain_id
        }
        layers[key] = _coverage(
            key=key,
            label=label,
            expected_dates=expected_dates,
            observed_dates=observed,
        )
    dates = {
        str(row["snapshot_date"])[:10]
        for row in rows["stock_score"] if row.get("domain_id") == domain_id
    }
    layers["stock_score"] = _coverage(
        key="stock_score",
        label="个股评分快照",
        expected_dates=expected_dates,
        observed_dates=dates,
    )
    required_layers = [item for item in layers.values() if item["required_for_strict"]]
    missing_dates = sorted({date_value for item in required_layers for date_value in item["missing_dates"]})
    blocked = [item["key"] for item in required_layers if item["status"] != "passed"]
    return {
        "domain_id": domain_id,
        "status": "passed" if not blocked else ("partial" if any(item["covered_date_count"] for item in required_layers) else "blocked"),
        "strict_ready": not blocked,
        "expected_date_count": len(expected_dates),
        "covered_date_count": len(expected_dates) - len(missing_dates),
        "coverage_pct": round((len(expected_dates) - len(missing_dates)) / len(expected_dates) * 100, 2) if expected_dates else None,
        "missing_dates": missing_dates[:MAX_MISSING_DATES],
        "blocking_layers": blocked,
        "layers": layers,
    }


def _domain_history_layer(*, domain_id: str, start_date: str) -> dict[str, Any]:
    metadata = get_domain_history_metadata(domain_id)
    effective_from = metadata.get("effective_from")
    reasons = list(metadata.get("blocking_reasons") or [])
    if effective_from and start_date < str(effective_from):
        reasons.append("domain_config_not_effective_on_start")
    reasons = list(dict.fromkeys(reasons))
    passed = not reasons
    return {
        "key": "domain_config_history",
        "label": "领域配置历史边界",
        "required_for_strict": True,
        "status": "passed" if passed else "blocked",
        "expected_date_count": 1,
        "covered_date_count": 1 if passed else 0,
        "missing_date_count": 0 if passed else 1,
        "coverage_pct": 100.0 if passed else 0.0,
        "missing_dates": [] if passed else [start_date],
        "blocking_reasons": reasons,
        "effective_from": effective_from,
        "config_version": metadata.get("config_version"),
        "chain_version": metadata.get("chain_version"),
        "policy_version": metadata.get("policy_version"),
    }


def inspect_historical_replay_readiness(
    *,
    start_date: str,
    end_date: str,
    domain_ids: list[str] | None = None,
    universe_snapshot_id: str | None = None,
    market: str = "CN_A_SHARE",
) -> dict[str, Any]:
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be earlier than or equal to end_date")
    domains = _normalized_domains(domain_ids)
    if not domains:
        raise ValueError("historical replay readiness requires at least one domain")
    init_db()
    expected_dates = [str(item)[:10] for item in get_open_trade_dates(start, end, market=market)]
    if not expected_dates:
        raise ValueError("trade calendar has no open dates in the requested range")
    rows = _load_readiness_rows(
        start_date=start,
        end_date=end,
        domain_ids=domains,
        universe_snapshot_id=universe_snapshot_id,
    )
    universe = _load_universe_scope(universe_snapshot_id)
    market_layers = {
        "market_snapshot": _coverage(
            key="market_snapshot",
            label="市场日快照",
            expected_dates=expected_dates,
            observed_dates=_date_list(rows["market_snapshot"], "trade_date"),
        ),
        "market_environment": _coverage(
            key="market_environment",
            label="市场环境快照",
            expected_dates=expected_dates,
            observed_dates=_date_list(rows["market_environment"], "trade_date"),
        ),
    }
    domain_results = [
        _domain_layer_coverage(domain_id=domain_id, expected_dates=expected_dates, rows=rows)
        for domain_id in domains
    ]
    for domain_result in domain_results:
        history_layer = _domain_history_layer(domain_id=domain_result["domain_id"], start_date=start)
        domain_result["layers"][history_layer["key"]] = history_layer
        if history_layer["status"] != "passed":
            domain_result["blocking_layers"].append(history_layer["key"])
            domain_result["blocking_layers"] = list(dict.fromkeys(domain_result["blocking_layers"]))
            domain_result["strict_ready"] = False
            domain_result["status"] = "partial" if domain_result["status"] == "passed" else domain_result["status"]
            domain_result["missing_dates"] = sorted(set(domain_result["missing_dates"] + history_layer["missing_dates"]))
            domain_result["covered_date_count"] = max(0, len(expected_dates) - len(domain_result["missing_dates"]))
            domain_result["coverage_pct"] = round(domain_result["covered_date_count"] / len(expected_dates) * 100, 2)

    signal_codes = {
        (str(row.get("snapshot_date") or "")[:10], str(row.get("stock_code") or ""))
        for row in rows["trade_signal"]
        if row.get("stock_code")
    }
    stock_daily_keys = {
        (str(row.get("trade_date") or "")[:10], str(row.get("stock_code") or ""))
        for row in rows["stock_daily"]
    }
    outcome_dates = {
        signal_date
        for signal_date, stock_code in signal_codes
        if any(
            (trade_date, stock_code) in stock_daily_keys
            for trade_date in expected_dates
            if trade_date > signal_date
        )
    }
    outcome_layer = _coverage(
        key="stock_daily_outcome",
        label="信号后个股日行情",
        expected_dates=sorted({signal_date for signal_date, _ in signal_codes}),
        observed_dates=outcome_dates,
        required=False,
        detail={"signal_stock_count": len({stock_code for _, stock_code in signal_codes})},
    )

    required_global = [item for item in market_layers.values() if item["required_for_strict"]]
    blocking_reasons: list[str] = []
    if universe["status"] != "passed":
        blocking_reasons.append(str(universe.get("reason") or "market_universe_not_strict"))
    for item in required_global:
        if item["status"] != "passed":
            blocking_reasons.append(f"{item['key']}_coverage_incomplete")
    for domain_result in domain_results:
        for layer in domain_result["blocking_layers"]:
            blocking_reasons.append(f"{domain_result['domain_id']}:{layer}_coverage_incomplete")
    blocking_reasons = list(dict.fromkeys(blocking_reasons))
    strict_ready = bool(expected_dates) and not blocking_reasons
    hard_blocked = (
        universe["status"] != "passed"
        or any(item["status"] == "blocked" for item in required_global)
        or any(item["status"] == "blocked" for item in domain_results)
    )
    status = "strict_ready" if strict_ready else ("blocked" if hard_blocked else "partial")
    return {
        "readiness_version": HISTORICAL_REPLAY_READINESS_VERSION,
        "market": market,
        "start_date": start,
        "end_date": end,
        "domain_ids": domains,
        "universe_snapshot_id": universe_snapshot_id,
        "expected_trade_dates": expected_dates,
        "expected_date_count": len(expected_dates),
        "strict_ready": strict_ready,
        "status": status,
        "blocking_reasons": blocking_reasons,
        "market_layers": list(market_layers.values()),
        "universe": universe,
        "domain_results": domain_results,
        "outcome_layer": outcome_layer,
        "rules": {
            "strict_requires": ["market_universe", "market_snapshot", "market_environment", "domain_config_history", "theme_score", "theme_stage", "chain_opportunity", "stock_score", "trade_signal"],
            "outcome_layer_is_non_blocking": True,
            "source_policy": "只读已落库快照，不调用当前题材详情或外部接口。",
        },
    }


__all__ = ["HISTORICAL_REPLAY_READINESS_VERSION", "inspect_historical_replay_readiness"]
