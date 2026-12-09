from __future__ import annotations

import math
import re
from datetime import date
from statistics import median
from typing import Any, Sequence

from app.db.connection import get_conn, init_db
from app.data_history.stock_daily import STOCK_DAILY_MARKET_SOURCES
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    resolve_business_sector_source,
)


CAPITAL_RULE_VERSION = "sector_capital_rule_v1"
CAPITAL_LOOKBACK_DAYS = 20
CAPITAL_PERSISTENCE_WINDOW = 5
CAPITAL_FACTOR_KEYS = (
    "net_flow_strength",
    "flow_turnover_ratio",
    "flow_persistence",
    "flow_breadth",
    "leader_flow_consistency",
    "price_flow_divergence",
)
CAPITAL_WEIGHTS = {
    "net_flow_strength": 0.30,
    "flow_turnover_ratio": 0.20,
    "flow_persistence": 0.20,
    "flow_breadth": 0.15,
    "leader_flow_consistency": 0.10,
    "price_flow_divergence": 0.05,
}
STRICT_QUALITY = {"passed", "verified"}


def _clip(value: float, lower: float = 0.0, upper: float = 100.0) -> float:
    return round(max(lower, min(upper, float(value))), 4)


def _normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ValueError(f"Invalid trade_date: {value!r}") from exc


def _numbers(values: Sequence[Any]) -> list[float]:
    result: list[float] = []
    for value in values:
        try:
            if value is not None:
                result.append(float(value))
        except (TypeError, ValueError):
            continue
    return result


def _strict(value: Any) -> bool:
    return str(value or "").strip().lower() in STRICT_QUALITY


def _factor(raw_value: float | None, normalized_value: float | None, *, status: str, **details: Any) -> dict[str, Any]:
    return {
        "raw_value": round(raw_value, 8) if raw_value is not None else None,
        "normalized_value": round(normalized_value, 4) if normalized_value is not None else None,
        "status": status,
        **details,
    }


def calculate_net_flow_strength(target_net_flow: float | None, historical_net_flows: Sequence[Any]) -> dict[str, Any]:
    history = _numbers(historical_net_flows)
    if target_net_flow is None or not history:
        return _factor(None, None, status="partial", history_count=len(history))
    baseline = median([abs(value) for value in history])
    if baseline <= 0:
        normalized = 50.0 if float(target_net_flow) == 0 else (100.0 if target_net_flow > 0 else 0.0)
    else:
        normalized = 50.0 + 50.0 * math.tanh(float(target_net_flow) / baseline)
    return _factor(
        float(target_net_flow),
        _clip(normalized),
        status="passed",
        history_count=len(history),
        baseline_median_abs=round(float(baseline), 8),
    )


def calculate_flow_turnover_ratio(net_flow_cny: float | None, turnover_cny: float | None) -> dict[str, Any]:
    if net_flow_cny is None or turnover_cny is None or turnover_cny <= 0:
        return _factor(None, None, status="partial")
    ratio = float(net_flow_cny) / float(turnover_cny)
    return _factor(ratio, _clip(50.0 + ratio * 250.0), status="passed", unit="ratio")


def calculate_flow_persistence(net_flows: Sequence[Any], *, window: int = CAPITAL_PERSISTENCE_WINDOW) -> dict[str, Any]:
    values = _numbers(net_flows)[-max(1, int(window)):]
    if not values:
        return _factor(None, None, status="blocked", observed_count=0, positive_count=0, window=window)
    positive_count = sum(value > 0 for value in values)
    raw = positive_count / len(values)
    return _factor(
        raw,
        _clip(raw * 100.0),
        status="passed" if len(values) >= window else "partial",
        observed_count=len(values),
        positive_count=positive_count,
        window=window,
    )


def calculate_flow_breadth(net_flows: Sequence[Any]) -> dict[str, Any]:
    values = _numbers(net_flows)
    if not values:
        return _factor(None, None, status="blocked", valid_count=0, positive_count=0)
    positive_count = sum(value > 0 for value in values)
    return _factor(
        positive_count / len(values),
        _clip(positive_count / len(values) * 100.0),
        status="passed",
        valid_count=len(values),
        positive_count=positive_count,
    )


def calculate_leader_flow_consistency(leader_flow: float | None, sector_net_flow: float | None) -> dict[str, Any]:
    if leader_flow is None or sector_net_flow is None:
        return _factor(None, None, status="partial")
    same_direction = (leader_flow >= 0 and sector_net_flow >= 0) or (leader_flow < 0 and sector_net_flow < 0)
    share = abs(float(leader_flow)) / max(abs(float(sector_net_flow)), 1e-12)
    raw = (0.6 if same_direction else 0.0) + 0.4 * min(1.0, share)
    return _factor(
        raw,
        _clip(raw * 100.0),
        status="passed",
        same_direction=same_direction,
        leader_flow_share=round(min(1.0, share), 8),
    )


def calculate_price_flow_divergence(price_return: float | None, sector_net_flow: float | None) -> dict[str, Any]:
    if price_return is None or sector_net_flow is None:
        return _factor(None, None, status="partial")
    if price_return >= 0 and sector_net_flow >= 0:
        normalized = 100.0
    elif price_return < 0 and sector_net_flow >= 0:
        normalized = 75.0
    elif price_return >= 0 and sector_net_flow < 0:
        normalized = 0.0
    else:
        normalized = 35.0
    return _factor(
        0.0 if (price_return >= 0) == (sector_net_flow >= 0) else 1.0,
        normalized,
        status="passed",
        price_direction="up" if price_return >= 0 else "down",
        flow_direction="inflow" if sector_net_flow >= 0 else "outflow",
    )


def calculate_capital_score(factor_values: dict[str, float | None]) -> dict[str, Any]:
    factors: list[dict[str, Any]] = []
    weighted_sum = 0.0
    used_weight = 0.0
    missing: list[str] = []
    for key in CAPITAL_FACTOR_KEYS:
        value = factor_values.get(key)
        weight = CAPITAL_WEIGHTS[key]
        if value is None:
            missing.append(key)
            factors.append({"factor": key, "normalized_value": None, "weight": weight, "contribution": None, "status": "partial"})
            continue
        contribution = float(value) * weight
        weighted_sum += contribution
        used_weight += weight
        factors.append({"factor": key, "normalized_value": round(float(value), 4), "weight": weight, "contribution": round(contribution, 4), "status": "passed"})
    return {
        "score": round(weighted_sum / used_weight, 4) if used_weight else None,
        "weights": dict(CAPITAL_WEIGHTS),
        "factors": factors,
        "used_weight": round(used_weight, 6),
        "missing_factors": missing,
        "status": "passed" if not missing and used_weight else ("partial" if used_weight else "blocked"),
    }


def _source_amount_to_cny(value: Any, source_id: Any, table: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    source = str(source_id or "")
    if table == "moneyflow" and source in {"tushare/moneyflow", "tushare_relay/moneyflow"}:
        return number * 10000.0
    if table == "stock_daily" and source in STOCK_DAILY_MARKET_SOURCES:
        return number * 1000.0
    return None


def _load_inputs(
    trade_date: str,
    sector_type: str,
    sector_code: str,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    init_db()
    sector_source_id = resolve_business_sector_source(sector_source_id)
    conn = get_conn()
    try:
        date_rows = conn.execute(
            """
            SELECT trade_date FROM trade_calendar_v2
            WHERE market='CN_A_SHARE' AND is_open=1 AND trade_date<=?
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
            GROUP BY trade_date ORDER BY trade_date DESC LIMIT ?
            """,
            (trade_date, CAPITAL_LOOKBACK_DAYS + 1),
        ).fetchall()
        dates = sorted(str(row["trade_date"]) for row in date_rows)
        members_rows = conn.execute(
            f"""
            SELECT DISTINCT as_of_date, stock_code, source_id
            FROM choice_sector_membership_v2
            WHERE sector_type=? AND sector_code=? AND as_of_date IN ({','.join('?' for _ in dates)})
              AND is_member=1 AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
              AND source_id=?
            ORDER BY as_of_date, stock_code
            """,
            [sector_type, sector_code, *dates]
            + [CHOICE_SECTOR_SOURCE_ID],
        ).fetchall() if dates else []
        members_by_date: dict[str, set[str]] = {}
        membership_sources: set[str] = set()
        for row in members_rows:
            members_by_date.setdefault(str(row["as_of_date"]), set()).add(str(row["stock_code"]))
            if row["source_id"]:
                membership_sources.add(str(row["source_id"]))
        codes = sorted({code for members in members_by_date.values() for code in members})
        code_placeholders = ",".join("?" for _ in codes)
        date_placeholders = ",".join("?" for _ in dates)
        moneyflow_rows = conn.execute(
            """
            WITH ranked AS (
                SELECT trade_date, stock_code, net_mf_amount, amount_unit, source_id, fetched_at, quality_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY trade_date, stock_code
                           ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                               WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                               fetched_at DESC, source_id ASC
                       ) AS row_rank
                FROM stock_moneyflow_daily_v2
                WHERE trade_date IN ({dates}) AND stock_code IN ({codes})
            )
            SELECT trade_date, stock_code, net_mf_amount, amount_unit, source_id, fetched_at, quality_status
            FROM ranked WHERE row_rank=1
            """.format(dates=date_placeholders, codes=code_placeholders),
            [*dates, *codes],
        ).fetchall() if dates and codes else []
        stock_rows = conn.execute(
            """
            WITH ranked AS (
                SELECT stock_code, pct_change, amount, source_id, fetched_at, quality_status,
                       ROW_NUMBER() OVER (
                           PARTITION BY stock_code
                           ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                               WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                               fetched_at DESC, source_id ASC
                       ) AS row_rank
                FROM stock_daily_v2
                WHERE trade_date=? AND stock_code IN ({})
            )
            SELECT stock_code, pct_change, amount, source_id, fetched_at, quality_status
            FROM ranked WHERE row_rank=1
            """.format(code_placeholders),
            [trade_date, *codes],
        ).fetchall() if codes else []
        sector_row = conn.execute(
            """
            SELECT sector_name, pct_change, leader_stock_code, leader_stock_name,
                   member_source_id AS source_id, quality_status
            FROM sector_daily_canonical_v2
            WHERE trade_date=? AND sector_code=? AND member_source_id=?
            LIMIT 1
            """,
            (trade_date, sector_code, CHOICE_SECTOR_SOURCE_ID),
        ).fetchone()
    finally:
        conn.close()
    return {
        "dates": dates,
        "members_by_date": members_by_date,
        "membership_sources": sorted(membership_sources),
        "moneyflow_rows": {(str(row["trade_date"]), str(row["stock_code"])): dict(row) for row in moneyflow_rows},
        "stock_rows": {str(row["stock_code"]): dict(row) for row in stock_rows},
        "sector_row": dict(sector_row) if sector_row else {},
    }


def calculate_sector_capital(
    trade_date: str,
    *,
    sector_type: str,
    sector_code: str,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    sector_source_id = resolve_business_sector_source(sector_source_id)
    inputs = _load_inputs(selected_date, sector_type, sector_code, sector_source_id)
    dates = inputs["dates"]
    members_by_date = inputs["members_by_date"]
    target_members = sorted(members_by_date.get(selected_date, set()))
    moneyflow_rows = inputs["moneyflow_rows"]
    stock_rows = inputs["stock_rows"]

    def valid_flow_rows(day: str) -> list[dict[str, Any]]:
        return [
            moneyflow_rows[(day, code)]
            for code in sorted(members_by_date.get(day, set()))
            if (day, code) in moneyflow_rows
            and _strict(moneyflow_rows[(day, code)].get("quality_status"))
            and moneyflow_rows[(day, code)].get("net_mf_amount") is not None
        ]

    flow_by_date = {day: valid_flow_rows(day) for day in dates}
    target_flows = flow_by_date.get(selected_date, [])
    target_net_flow = sum(float(row["net_mf_amount"]) for row in target_flows) if target_flows else None
    historical_net_flows = [
        sum(float(row["net_mf_amount"]) for row in flow_by_date[day])
        for day in dates[:-1]
        if flow_by_date.get(day)
    ]
    target_stock_rows = [
        stock_rows[code]
        for code in target_members
        if code in stock_rows and _strict(stock_rows[code].get("quality_status"))
    ]
    target_stock_amounts = [
        _source_amount_to_cny(row.get("amount"), row.get("source_id"), "stock_daily")
        for row in target_stock_rows
    ]
    target_stock_amounts = [value for value in target_stock_amounts if value is not None]
    target_net_flow_cny = [
        _source_amount_to_cny(row.get("net_mf_amount"), row.get("source_id"), "moneyflow")
        for row in target_flows
    ]
    target_net_flow_cny = [value for value in target_net_flow_cny if value is not None]
    turnover_cny = sum(target_stock_amounts) if len(target_stock_amounts) == len(target_stock_rows) and target_stock_rows else None
    total_net_flow_cny = sum(target_net_flow_cny) if len(target_net_flow_cny) == len(target_flows) and target_flows else None
    sector_row = inputs["sector_row"]
    leader_code = str(sector_row.get("leader_stock_code") or "").strip() or None
    leader_flow_row = next((row for row in target_flows if str(row.get("stock_code")) == leader_code), None)

    factor_details = {
        "net_flow_strength": calculate_net_flow_strength(target_net_flow, historical_net_flows),
        "flow_turnover_ratio": calculate_flow_turnover_ratio(total_net_flow_cny, turnover_cny),
        "flow_persistence": calculate_flow_persistence(
            [sum(float(row["net_mf_amount"]) for row in flow_by_date[day]) for day in dates if flow_by_date.get(day)]
        ),
        "flow_breadth": calculate_flow_breadth([row.get("net_mf_amount") for row in target_flows]),
        "leader_flow_consistency": calculate_leader_flow_consistency(
            leader_flow_row.get("net_mf_amount") if leader_flow_row else None,
            target_net_flow,
        ),
        "price_flow_divergence": calculate_price_flow_divergence(
            sector_row.get("pct_change"),
            target_net_flow,
        ),
    }
    score = calculate_capital_score({key: item.get("normalized_value") for key, item in factor_details.items()})
    factor_rows: list[dict[str, Any]] = []
    for key in CAPITAL_FACTOR_KEYS:
        row = dict(factor_details[key])
        score_row = next(item for item in score["factors"] if item["factor"] == key)
        row.update({"factor": key, "weight": score_row["weight"], "contribution": score_row["contribution"]})
        factor_rows.append(row)

    target_member_count = len(target_members)
    target_flow_count = len(target_flows)
    missing_items = list(score["missing_factors"])
    if not target_member_count:
        missing_items.append("strict_membership")
    elif target_flow_count < target_member_count:
        missing_items.append(f"capital_flow.coverage:{target_member_count - target_flow_count}")
    if len(dates) < CAPITAL_LOOKBACK_DAYS + 1:
        missing_items.append(f"capital_history_window:{len(dates)}/{CAPITAL_LOOKBACK_DAYS + 1}")
    if target_flows and not target_net_flow_cny:
        missing_items.append("capital_flow.amount_unit_unverified")
    status = "passed" if score["status"] == "passed" and not missing_items else "partial" if score["score"] is not None else "blocked"
    source_ids = sorted({str(row.get("source_id")) for row in target_flows if row.get("source_id")})
    stock_source_ids = sorted({str(row.get("source_id")) for row in target_stock_rows if row.get("source_id")})
    return {
        "trade_date": selected_date,
        "sector_type": sector_type,
        "sector_code": sector_code,
        "sector_source_id": sector_source_id,
        "rule_version": CAPITAL_RULE_VERSION,
        "status": status,
        "quality_status": status,
        "capital_score": score["score"],
        "capital_score_status": score["status"],
        "capital_used_weight": score["used_weight"],
        "capital_data_mode": "direct" if target_flows else "missing",
        "capital_factor_details": factor_rows,
        "capital_input_summary": {
            "history_window": len(dates),
            "expected_history_window": CAPITAL_LOOKBACK_DAYS + 1,
            "target_member_count": target_member_count,
            "target_flow_observed_count": target_flow_count,
            "target_net_flow": target_net_flow,
            "target_net_flow_cny": total_net_flow_cny,
            "turnover_cny": turnover_cny,
            "sector_return": sector_row.get("pct_change"),
            "leader_stock_code": leader_code,
            "leader_net_flow": leader_flow_row.get("net_mf_amount") if leader_flow_row else None,
            "capital_history_observed_dates": [day for day in dates if flow_by_date.get(day)],
        },
        "capital_calculation": {
            "formula": "weighted mean of available normalized capital factors; missing factors are excluded and capital_used_weight is shown",
            "factor_order": list(CAPITAL_FACTOR_KEYS),
            "weights": dict(CAPITAL_WEIGHTS),
            "lookback_days": CAPITAL_LOOKBACK_DAYS,
            "persistence_window": CAPITAL_PERSISTENCE_WINDOW,
            "membership_rule": "each date uses that date's strict point-in-time members",
            "sector_source_rule": "Choice fixed catalog + Choice dated membership + Choice canonical metrics only",
            "amount_conversion": {
                "tushare/moneyflow": "net_mf_amount * 10000 = CNY",
                "tushare_relay/moneyflow": "net_mf_amount * 10000 = CNY",
                "tushare/daily": "amount * 1000 = CNY",
                "tushare_relay/daily": "amount * 1000 = CNY",
                "unrecognized_source": "ratio factor omitted; no cross-source unit assumption",
            },
        },
        "capital_source_refs": [
            {"table": "stock_moneyflow_daily_v2", "fields": ["net_mf_amount", "amount_unit"], "trade_dates": dates, "source_ids": source_ids},
            {"table": "stock_daily_v2", "fields": ["pct_change", "amount"], "trade_dates": [selected_date], "source_ids": stock_source_ids},
            {"table": "choice_sector_membership_v2", "fields": ["stock_code", "as_of_date", "is_member"], "trade_dates": sorted(members_by_date), "source_ids": inputs["membership_sources"]},
            {"table": "sector_daily_canonical_v2", "fields": ["pct_change", "leader_stock_code"], "trade_dates": [selected_date], "source_ids": [str(sector_row.get("source_id"))] if sector_row.get("source_id") else []},
        ],
        "missing_items": sorted(set(str(item) for item in missing_items if str(item).strip())),
        "future_data_used": False,
        "writes_performed": False,
    }
