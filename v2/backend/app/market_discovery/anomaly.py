from __future__ import annotations

import re
from datetime import date
from statistics import median
from typing import Any, Sequence

from app.db.connection import get_conn, init_db
from app.market_discovery.readiness import get_market_discovery_readiness
from app.market_universe.sector_source_contract import (
    CHOICE_SECTOR_SOURCE_ID,
    EASTMONEY_QDC_SOURCE_ID,
    resolve_business_sector_source,
)


ANOMALY_RULE_VERSION = "sector_anomaly_rule_v1"
DEFAULT_PROFILE_ID = "market_confirmation"
LOOKBACK_DAYS = 20
PERSISTENCE_WINDOW = 5
PERSISTENCE_THRESHOLD = 1.0
FACTOR_KEYS = (
    "relative_strength",
    "breadth",
    "turnover_expansion",
    "persistence",
    "leader_consistency",
    "dispersion",
)
BASE_WEIGHTS = {
    "relative_strength": 0.25,
    "breadth": 0.20,
    "turnover_expansion": 0.20,
    "persistence": 0.15,
    "leader_consistency": 0.10,
    "dispersion": 0.10,
}
PROFILE_WEIGHTS = {
    "market_confirmation": BASE_WEIGHTS,
    "capital_driven": {
        "relative_strength": 0.20,
        "breadth": 0.15,
        "turnover_expansion": 0.25,
        "persistence": 0.15,
        "leader_consistency": 0.15,
        "dispersion": 0.10,
    },
    "industrial_spread": {
        "relative_strength": 0.20,
        "breadth": 0.20,
        "turnover_expansion": 0.15,
        "persistence": 0.15,
        "leader_consistency": 0.10,
        "dispersion": 0.20,
    },
    "conservative": {
        "relative_strength": 0.20,
        "breadth": 0.20,
        "turnover_expansion": 0.15,
        "persistence": 0.15,
        "leader_consistency": 0.15,
        "dispersion": 0.15,
    },
}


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


def _numeric_values(values: Sequence[Any]) -> list[float]:
    result: list[float] = []
    for value in values:
        if value is None:
            continue
        try:
            result.append(float(value))
        except (TypeError, ValueError):
            continue
    return result


def calculate_relative_strength(sector_return: float | None, market_return: float | None) -> dict[str, Any]:
    if sector_return is None or market_return is None:
        return {"raw_value": None, "normalized_value": None, "status": "partial"}
    excess = float(sector_return) - float(market_return)
    return {"raw_value": round(excess, 6), "normalized_value": _clip(50 + excess * 10), "status": "passed"}


def calculate_breadth(pct_changes: Sequence[Any]) -> dict[str, Any]:
    values = _numeric_values(pct_changes)
    if not values:
        return {"raw_value": None, "normalized_value": None, "status": "blocked", "valid_count": 0, "up_count": 0}
    up_count = sum(value > 0 for value in values)
    raw = up_count / len(values)
    return {
        "raw_value": round(raw, 6),
        "normalized_value": _clip(raw * 100),
        "status": "passed",
        "valid_count": len(values),
        "up_count": up_count,
    }


def calculate_turnover_expansion(current_amount: float | None, historical_amounts: Sequence[Any]) -> dict[str, Any]:
    history = _numeric_values(historical_amounts)
    if current_amount is None or not history or median(history) <= 0:
        return {"raw_value": None, "normalized_value": None, "status": "partial", "history_count": len(history)}
    ratio = float(current_amount) / float(median(history))
    return {
        "raw_value": round(ratio, 6),
        "normalized_value": _clip(50 + (ratio - 1) * 50),
        "status": "passed",
        "history_count": len(history),
        "baseline_median": round(float(median(history)), 6),
    }


def calculate_persistence(
    sector_returns: Sequence[Any],
    *,
    threshold: float = PERSISTENCE_THRESHOLD,
    window: int = PERSISTENCE_WINDOW,
) -> dict[str, Any]:
    values = _numeric_values(sector_returns)[-max(1, int(window)):]
    if not values:
        return {"raw_value": None, "normalized_value": None, "status": "blocked", "observed_count": 0}
    strong_count = sum(value >= threshold for value in values)
    raw = strong_count / len(values)
    return {
        "raw_value": round(raw, 6),
        "normalized_value": _clip(raw * 100),
        "status": "passed" if len(values) >= window else "partial",
        "observed_count": len(values),
        "strong_count": strong_count,
        "threshold": threshold,
        "window": window,
    }


def calculate_leader_consistency(leader_return: float | None, sector_return: float | None) -> dict[str, Any]:
    if leader_return is None or sector_return is None:
        return {"raw_value": None, "normalized_value": None, "status": "partial"}
    same_direction = (leader_return >= 0 and sector_return >= 0) or (leader_return < 0 and sector_return < 0)
    closeness = max(0.0, 1.0 - abs(float(leader_return) - float(sector_return)) / 5.0)
    raw = (float(same_direction) * 0.5) + (closeness * 0.5)
    return {
        "raw_value": round(raw, 6),
        "normalized_value": _clip(raw * 100),
        "status": "passed",
        "same_direction": same_direction,
        "closeness": round(closeness, 6),
    }


def calculate_dispersion(pct_changes: Sequence[Any]) -> dict[str, Any]:
    positive = [abs(value) for value in _numeric_values(pct_changes) if value > 0]
    if not positive:
        return {"raw_value": None, "normalized_value": None, "status": "partial", "positive_count": 0}
    total = sum(positive)
    shares = [value / total for value in positive]
    hhi = sum(share * share for share in shares)
    raw = 1.0 - hhi
    return {
        "raw_value": round(raw, 6),
        "normalized_value": _clip(raw * 100),
        "status": "passed",
        "positive_count": len(positive),
        "positive_return_hhi": round(hhi, 6),
    }


def calculate_anomaly_score(
    factor_values: dict[str, float | None],
    *,
    profile_id: str = DEFAULT_PROFILE_ID,
) -> dict[str, Any]:
    weights = PROFILE_WEIGHTS.get(profile_id)
    if weights is None:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    factors: list[dict[str, Any]] = []
    weighted_sum = 0.0
    used_weight = 0.0
    missing: list[str] = []
    for key in FACTOR_KEYS:
        value = factor_values.get(key)
        weight = float(weights[key])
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
        "weights": dict(weights),
        "factors": factors,
        "used_weight": round(used_weight, 6),
        "missing_factors": missing,
        "status": "passed" if not missing and used_weight else ("partial" if used_weight else "blocked"),
    }


def _ranked_rows(conn, table: str, date_column: str, dates: list[str], codes: list[str], fields: str, key_fields: str) -> list[dict[str, Any]]:
    if not dates or not codes:
        return []
    date_placeholders = ",".join("?" for _ in dates)
    code_placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        WITH ranked AS (
            SELECT {fields},
                   ROW_NUMBER() OVER (
                       PARTITION BY {key_fields}
                       ORDER BY CASE LOWER(COALESCE(quality_status, 'unknown'))
                           WHEN 'passed' THEN 0 WHEN 'verified' THEN 0 ELSE 1 END,
                           fetched_at DESC, source_id ASC
                   ) AS row_rank
            FROM {table}
            WHERE {date_column} IN ({date_placeholders})
              AND stock_code IN ({code_placeholders})
        )
        SELECT {fields}
        FROM ranked
        WHERE row_rank=1
        """,
        [*dates, *codes],
    ).fetchall()
    return [dict(row) for row in rows]


def _load_anomaly_inputs(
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
            SELECT trade_date
            FROM trade_calendar_v2
            WHERE market='CN_A_SHARE' AND is_open=1 AND trade_date<=?
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
            GROUP BY trade_date
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            (trade_date, LOOKBACK_DAYS + 1),
        ).fetchall()
        dates = sorted(str(row["trade_date"]) for row in date_rows)
        members_rows = conn.execute(
            f"""
            SELECT DISTINCT as_of_date, stock_code, source_id
            FROM choice_sector_membership_v2
            WHERE sector_type=? AND sector_code=? AND as_of_date IN ({','.join('?' for _ in dates)})
              AND is_member=1
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
              AND source_id=?
            ORDER BY as_of_date, stock_code
            """,
            [sector_type, sector_code, *dates]
            + [CHOICE_SECTOR_SOURCE_ID],
        ).fetchall() if dates else []
        members_by_date: dict[str, set[str]] = {}
        membership_source_ids: set[str] = set()
        for row in members_rows:
            members_by_date.setdefault(str(row["as_of_date"]), set()).add(str(row["stock_code"]))
            if row["source_id"]:
                membership_source_ids.add(str(row["source_id"]))
        all_codes = sorted({code for codes in members_by_date.values() for code in codes})
        sector_rows = conn.execute(
            f"""
            SELECT trade_date, sector_code, sector_name, pct_change, amount,
                   leader_stock_code, leader_stock_name,
                   member_source_id AS source_id, calculated_at AS fetched_at,
                   quality_status
            FROM sector_daily_canonical_v2
            WHERE sector_code=? AND trade_date IN ({','.join('?' for _ in dates)})
              AND member_source_id=?
            """,
            [sector_code, *dates, CHOICE_SECTOR_SOURCE_ID],
        ).fetchall() if dates else []
        stock_rows = _ranked_rows(
            conn,
            "stock_daily_v2",
            "trade_date",
            dates,
            all_codes,
            "trade_date, stock_code, close, pct_change, amount, volume, source_id, fetched_at, quality_status",
            "trade_date, stock_code",
        )
        market_rows = conn.execute(
            """
            SELECT trade_date, AVG(pct_change) AS market_return,
                   COUNT(*) AS observed_count
            FROM stock_daily_v2
            WHERE trade_date IN ({}) AND pct_change IS NOT NULL
              AND LOWER(COALESCE(quality_status, 'unknown')) IN ('passed', 'verified')
            GROUP BY trade_date
            """.format(",".join("?" for _ in dates)),
            dates,
        ).fetchall() if dates else []
    finally:
        conn.close()
    return {
        "dates": dates,
        "members_by_date": members_by_date,
        "membership_source_ids": sorted(membership_source_ids),
        "sector_rows": {str(row["trade_date"]): dict(row) for row in sector_rows},
        "stock_rows": {(str(row["trade_date"]), str(row["stock_code"])): row for row in stock_rows},
        "market_rows": {str(row["trade_date"]): dict(row) for row in market_rows},
    }


def _calculate_eastmoney_qdc_anomaly(
    selected_date: str,
    *,
    sector_type: str,
    sector_code: str,
    profile_id: str,
) -> dict[str, Any]:
    """Compute Eastmoney board anomaly directly from qdc_market.sqlite via query_facade.

    Strictly enforces ADR-02: observed members are never presented as a full
    historical denominator (expected_member_count=None, member_ranking_ready=False).
    """
    from app.db.connection import get_market_db_path
    from app.platform_data.query_facade import (
        get_board_daily_history,
        get_board_member_observations,
        get_index_daily,
    )

    market_db = get_market_db_path(configured_only=True)
    if market_db is None:
        raise ValueError("SERENDIPITY_MARKET_DB must be configured for eastmoney anomaly calculation")

    code = sector_code.strip().upper()
    detail = get_board_member_observations(selected_date, code, system="eastmoney", store_path=market_db)
    if detail is None or detail.get("close") is None:
        return {
            "trade_date": selected_date,
            "sector_type": sector_type,
            "sector_code": code,
            "sector_source_id": EASTMONEY_QDC_SOURCE_ID,
            "sector_name": (detail or {}).get("name"),
            "profile_id": profile_id,
            "rule_version": "sector_anomaly_qdc_eastmoney_v1",
            "status": "blocked",
            "quality_status": "blocked",
            "anomaly_score": None,
            "factors": [],
            "missing_items": ["board_daily_missing"],
            "future_data_used": False,
            "writes_performed": False,
        }

    history = get_board_daily_history(code, selected_date, lookback_days=LOOKBACK_DAYS + 1, system="eastmoney", store_path=market_db)
    prior_amounts = [h.get("amount") for h in history if h["trade_day"] < selected_date and h.get("amount") is not None]
    recent_pcts = [float(h["price_pct"]) for h in history[-PERSISTENCE_WINDOW:] if h.get("price_pct") is not None]

    # Benchmark return from 000300.XSHG
    start_idx = history[0]["trade_day"] if history else selected_date
    idx_rows = get_index_daily("000300.XSHG", start_idx, selected_date, store_path=market_db)
    market_ret: float | None = None
    if len(idx_rows) >= 2 and idx_rows[-1]["trade_day"] == selected_date:
        c_prev, c_cur = idx_rows[-2].get("close"), idx_rows[-1].get("close")
        if c_prev and c_cur:
            market_ret = (float(c_cur) - float(c_prev)) / float(c_prev) * 100.0

    member_obs = detail.get("member_observations") or []
    member_pcts = [
        m["daily"]["pct_chg"]
        for m in member_obs
        if m.get("daily") and m["daily"].get("pct_chg") is not None
    ]

    rs = calculate_relative_strength(detail.get("price_pct"), market_ret)
    br = calculate_breadth(member_pcts)
    te = calculate_turnover_expansion(detail.get("amount"), prior_amounts)
    pers_hits = sum(1 for p in recent_pcts if p >= PERSISTENCE_THRESHOLD)
    pers_score = _clip(pers_hits / PERSISTENCE_WINDOW * 100.0) if recent_pcts else None
    pers = {
        "raw_value": pers_hits if recent_pcts else None,
        "normalized_value": pers_score,
        "status": "passed" if len(recent_pcts) >= PERSISTENCE_WINDOW else "partial",
    }

    weights = PROFILE_WEIGHTS[profile_id]
    factor_map = {
        "relative_strength": rs,
        "breadth": br,
        "turnover_expansion": te,
        "persistence": pers,
    }
    used_weight = 0.0
    weighted_sum = 0.0
    factor_details = []
    for fkey, fdata in factor_map.items():
        w = weights[fkey]
        nv = fdata.get("normalized_value")
        contrib = round(nv * w, 4) if nv is not None else None
        if nv is not None:
            used_weight += w
            weighted_sum += nv * w
        factor_details.append(
            {
                "factor": fkey,
                "weight": w,
                "raw_value": fdata.get("raw_value"),
                "normalized_value": nv,
                "contribution": contrib,
                "status": fdata.get("status", "partial"),
            }
        )
    anomaly_score = round(weighted_sum / used_weight, 4) if used_weight > 0 else None
    return {
        "trade_date": selected_date,
        "sector_type": detail.get("classification") or sector_type,
        "sector_code": code,
        "sector_source_id": EASTMONEY_QDC_SOURCE_ID,
        "sector_name": detail.get("name"),
        "profile_id": profile_id,
        "rule_version": "sector_anomaly_qdc_eastmoney_v1",
        "status": "partial",  # ADR-02: observed members only; full historical denominator unknown
        "quality_status": "partial",
        "anomaly_score": anomaly_score,
        "used_weight": round(used_weight, 4),
        "factor_details": factor_details,
        "observed_member_count": detail.get("observed_member_count"),
        "matched_member_count": detail.get("matched_member_count"),
        "expected_member_count": None,
        "member_ranking_ready": False,
        "mainflow_observed_count": detail.get("mainflow_observed_count"),
        "mainflow_net_amount_sum": detail.get("mainflow_net_amount_sum"),
        "capital_data_mode": "direct_observed_members" if detail.get("mainflow_observed_count") else "missing",
        "missing_items": ["historical_member_completeness_unknown"],
        "future_data_used": False,
        "writes_performed": False,
    }


def calculate_sector_anomaly(
    trade_date: str,
    *,
    sector_type: str,
    sector_code: str,
    profile_id: str = DEFAULT_PROFILE_ID,
    sector_source_id: str | None = None,
) -> dict[str, Any]:
    selected_date = _normalize_date(trade_date)
    profile_id = str(profile_id or DEFAULT_PROFILE_ID).strip()
    if profile_id not in PROFILE_WEIGHTS:
        raise ValueError(f"Unknown profile_id: {profile_id}")
    sector_source_id = resolve_business_sector_source(sector_source_id)
    if sector_source_id == EASTMONEY_QDC_SOURCE_ID:
        return _calculate_eastmoney_qdc_anomaly(
            selected_date,
            sector_type=sector_type,
            sector_code=sector_code,
            profile_id=profile_id,
        )
    readiness = get_market_discovery_readiness(
        selected_date,
        sector_type=sector_type,
        sector_code=sector_code,
        sector_source_id=sector_source_id,
    )
    if readiness["core_status"] == "blocked":
        sector_name = next(
            (
                str(item.get("sector_name") or "").strip()
                for item in (readiness.get("sectors") or [])
                if str(item.get("sector_code") or "").strip() == sector_code
                and str(item.get("sector_name") or "").strip()
            ),
            None,
        )
        return {
            "trade_date": selected_date,
            "sector_type": sector_type,
            "sector_code": sector_code,
            "sector_source_id": sector_source_id,
            "sector_name": sector_name,
            "profile_id": profile_id,
            "rule_version": ANOMALY_RULE_VERSION,
            "status": "blocked",
            "quality_status": "blocked",
            "anomaly_score": None,
            "factors": [],
            "missing_items": readiness["blocking_reasons"],
            "readiness": readiness,
            "future_data_used": False,
            "writes_performed": False,
        }

    inputs = _load_anomaly_inputs(selected_date, sector_type, sector_code, sector_source_id)
    dates = inputs["dates"]
    sector_row = inputs["sector_rows"].get(selected_date) or {}
    members = inputs["members_by_date"].get(selected_date, set())
    target_stock_rows = [inputs["stock_rows"].get((selected_date, code), {}) for code in sorted(members)]
    target_returns = [row.get("pct_change") for row in target_stock_rows if row.get("pct_change") is not None]
    market_return = (inputs["market_rows"].get(selected_date) or {}).get("market_return")
    historical_amounts = [
        (inputs["sector_rows"].get(item) or {}).get("amount")
        for item in dates[:-1]
        if (inputs["sector_rows"].get(item) or {}).get("amount") is not None
    ]
    historical_sector_returns = [
        (inputs["sector_rows"].get(item) or {}).get("pct_change")
        for item in dates
        if (inputs["sector_rows"].get(item) or {}).get("pct_change") is not None
    ]
    leader_code = sector_row.get("leader_stock_code")
    leader_row = inputs["stock_rows"].get((selected_date, str(leader_code))) if leader_code else None
    factor_details = {
        "relative_strength": calculate_relative_strength(sector_row.get("pct_change"), market_return),
        "breadth": calculate_breadth(target_returns),
        "turnover_expansion": calculate_turnover_expansion(sector_row.get("amount"), historical_amounts),
        "persistence": calculate_persistence(historical_sector_returns),
        "leader_consistency": calculate_leader_consistency((leader_row or {}).get("pct_change"), sector_row.get("pct_change")),
        "dispersion": calculate_dispersion(target_returns),
    }
    score = calculate_anomaly_score(
        {key: detail.get("normalized_value") for key, detail in factor_details.items()},
        profile_id=profile_id,
    )
    factor_rows: list[dict[str, Any]] = []
    for key in FACTOR_KEYS:
        row = dict(factor_details[key])
        row["factor"] = key
        score_row = next(item for item in score["factors"] if item["factor"] == key)
        row.update({"weight": score_row["weight"], "contribution": score_row["contribution"]})
        factor_rows.append(row)
    missing_items = list(score["missing_factors"])
    if len(dates) < LOOKBACK_DAYS + 1:
        missing_items.append(f"history_window:{len(dates)}/{LOOKBACK_DAYS + 1}")
    if any(not inputs["members_by_date"].get(item) for item in dates):
        missing_items.append("historical_membership_coverage_incomplete")
    quality_status = "passed" if not missing_items and readiness["core_status"] == "passed" else "partial"
    source_refs = [
        {
            "table": "sector_daily_canonical_v2",
            "fields": ["pct_change", "amount", "leader_stock_code"],
            "trade_dates": dates,
            "source_ids": sorted({str((inputs["sector_rows"].get(item) or {}).get("source_id")) for item in dates if (inputs["sector_rows"].get(item) or {}).get("source_id")}),
        },
        {
            "table": "choice_sector_membership_v2",
            "fields": ["sector_type", "sector_code", "stock_code", "as_of_date"],
            "trade_dates": sorted(inputs["members_by_date"]),
            "source_ids": inputs["membership_source_ids"],
        },
        {
            "table": "stock_daily_v2",
            "fields": ["pct_change", "amount", "volume"],
            "trade_dates": dates,
            "source_ids": sorted({str(row.get("source_id")) for row in target_stock_rows if row.get("source_id")}),
        },
        {
            "table": "stock_daily_v2",
            "fields": ["pct_change"],
            "trade_dates": dates,
            "method": "market baseline = mean pct_change of strict stored stock daily rows",
        },
    ]
    return {
        "trade_date": selected_date,
        "sector_type": sector_type,
        "sector_code": sector_code,
        "sector_name": sector_row.get("sector_name") or (readiness.get("sectors") or [{}])[0].get("sector_name"),
        "sector_source_id": sector_source_id,
        "profile_id": profile_id,
        "rule_version": ANOMALY_RULE_VERSION,
        "status": quality_status,
        "quality_status": quality_status,
        "anomaly_score": score["score"],
        "score_status": score["status"],
        "used_weight": score["used_weight"],
        "factor_details": factor_rows,
        "input_summary": {
            "history_window": len(dates),
            "expected_history_window": LOOKBACK_DAYS + 1,
            "target_member_count": len(members),
            "target_stock_daily_observed_count": len(target_returns),
            "market_baseline_return": market_return,
            "sector_return": sector_row.get("pct_change"),
            "sector_amount": sector_row.get("amount"),
            "leader_stock_code": leader_code,
            "leader_stock_return": (leader_row or {}).get("pct_change"),
        },
        "calculation": {
            "formula": "weighted mean of available normalized factors; missing factors are excluded and used_weight is shown",
            "factor_order": list(FACTOR_KEYS),
            "profile_weights": score["weights"],
            "lookback_days": LOOKBACK_DAYS,
            "persistence_window": PERSISTENCE_WINDOW,
            "persistence_threshold_pct": PERSISTENCE_THRESHOLD,
            "profile_scope": "price_and_participation_only; direct capital flow is not included in P1 score",
            "sector_source_id": sector_source_id,
        },
        "source_refs": source_refs,
        "missing_items": sorted(set(missing_items)),
        "readiness": readiness,
        "future_data_used": False,
        "writes_performed": False,
    }
