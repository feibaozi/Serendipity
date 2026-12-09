from __future__ import annotations

from statistics import median
from typing import Any

from app.scoring.protocol import ScoreFactor, build_score_result, normalize_weights


MARKET_ENVIRONMENT_SCORE_VERSION = "market_regime_rule_score_v1"
MARKET_ENVIRONMENT_WEIGHTS = normalize_weights(
    {
        "market_breadth": 0.30,
        "liquidity": 0.20,
        "risk_appetite": 0.20,
        "index_trend": 0.15,
        "sentiment_cycle": 0.15,
    }
)


def _number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def _integer(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _clip(value: float, low: float = 0, high: float = 100) -> float:
    return round(max(low, min(high, value)), 4)


def _range_score(value: float | None, low: float, high: float) -> float | None:
    if value is None:
        return None
    if high <= low:
        return 50.0
    return _clip((value - low) / (high - low) * 100)


def _row_date(row: dict[str, Any]) -> str:
    return str(row.get("trade_date") or row.get("date") or "")[:10]


def _source_evidence(row: dict[str, Any]) -> list[dict[str, Any]]:
    source_id = str(row.get("source_id") or "market_breadth_daily_v2")
    quality_status = str(row.get("quality_status") or "unknown")
    return [
        {
            "ok": quality_status not in {"failed", "blocked"},
            "source_id": source_id,
            "latest_date": _row_date(row),
            "is_fallback": False,
            "detail": {
                "table": "market_breadth_daily_v2",
                "quality_status": quality_status,
                "fetched_at": row.get("fetched_at"),
            },
        }
    ]


def _breadth_score(row: dict[str, Any]) -> tuple[float | None, dict[str, Any]]:
    up_count = _integer(row.get("up_count"))
    down_count = _integer(row.get("down_count"))
    limit_up = _integer(row.get("limit_up_count"))
    limit_down = _integer(row.get("limit_down_count"))
    advance_total = (up_count or 0) + (down_count or 0)
    limit_total = (limit_up or 0) + (limit_down or 0)
    advance_ratio = (up_count / advance_total) if advance_total else None
    limit_up_ratio = (limit_up / limit_total) if limit_total else None
    components = [
        score
        for score in (
            _range_score(advance_ratio, 0.25, 0.75),
            _range_score(limit_up_ratio, 0.20, 0.80),
        )
        if score is not None
    ]
    return (
        round(sum(components) / len(components), 4) if components else None,
        {
            "up_count": up_count,
            "down_count": down_count,
            "limit_up_count": limit_up,
            "limit_down_count": limit_down,
            "advance_ratio": round(advance_ratio, 6) if advance_ratio is not None else None,
            "limit_up_ratio": round(limit_up_ratio, 6) if limit_up_ratio is not None else None,
        },
    )


def _liquidity_score(row: dict[str, Any], history: list[dict[str, Any]]) -> tuple[float | None, dict[str, Any]]:
    amount = _number(row.get("amount"))
    values = [_number(item.get("amount")) for item in history]
    values = [value for value in values if value is not None]
    if amount is None or len(values) < 5:
        return None, {
            "amount": amount,
            "history_count": len(values),
            "median_amount": round(median(values), 4) if values else None,
        }
    rank = sum(value <= amount for value in values) / len(values)
    return round(rank * 100, 4), {
        "amount": amount,
        "history_count": len(values),
        "median_amount": round(median(values), 4),
        "percentile": round(rank * 100, 4),
    }


def _risk_appetite_score(row: dict[str, Any]) -> tuple[float | None, dict[str, Any]]:
    limit_up = _integer(row.get("limit_up_count"))
    limit_down = _integer(row.get("limit_down_count"))
    total = (limit_up or 0) + (limit_down or 0)
    ratio = limit_up / total if total else None
    score = _range_score(ratio, 0.25, 0.75)
    broken_board = _integer(row.get("broken_board_count"))
    if score is not None and broken_board is not None and limit_up:
        broken_rate = _clip(broken_board / max(limit_up, 1) * 100)
        score = score * 0.8 + (100 - broken_rate) * 0.2
    else:
        broken_rate = None
    return score, {
        "limit_up_count": limit_up,
        "limit_down_count": limit_down,
        "limit_up_ratio": round(ratio, 6) if ratio is not None else None,
        "broken_board_count": broken_board,
        "broken_board_rate": round(broken_rate, 4) if broken_rate is not None else None,
    }


def _sentiment_score(row: dict[str, Any], history: list[dict[str, Any]]) -> tuple[float | None, dict[str, Any]]:
    current_score, current_components = _breadth_score(row)
    historical_scores = []
    for item in history:
        score, _ = _breadth_score(item)
        if score is not None:
            historical_scores.append(score)
    if current_score is None or len(historical_scores) < 3:
        return None, {
            "current_breadth_score": current_score,
            "history_count": len(historical_scores),
            "trend": None,
            "breadth_components": current_components,
        }
    prior_median = median(historical_scores[1:] or historical_scores)
    trend = current_score - prior_median
    score = _clip(50 + trend * 2.5)
    return score, {
        "current_breadth_score": current_score,
        "prior_median_score": round(prior_median, 4),
        "history_count": len(historical_scores),
        "trend": round(trend, 4),
        "breadth_components": current_components,
    }


def _regime_label(score: float) -> str:
    if score >= 80:
        return "主升环境"
    if score >= 60:
        return "可交易环境"
    if score >= 40:
        return "震荡环境"
    if score >= 20:
        return "弱势环境"
    return "退潮环境"


def compute_market_environment_score(
    rows: list[dict[str, Any]],
    *,
    index_return: float | None = None,
    index_history: list[float] | None = None,
) -> dict[str, Any]:
    usable_rows = [row for row in rows if isinstance(row, dict) and _row_date(row)]
    if not usable_rows:
        raise ValueError("market breadth history is empty")
    usable_rows.sort(key=_row_date, reverse=True)
    latest = usable_rows[0]
    source_id = latest.get("source_id")
    same_source = [row for row in usable_rows if row.get("source_id") == source_id] if source_id else usable_rows
    history = same_source[:20]

    breadth_score, breadth_features = _breadth_score(latest)
    liquidity_score, liquidity_features = _liquidity_score(latest, history)
    risk_score, risk_features = _risk_appetite_score(latest)
    index_score = _range_score(index_return, -5, 5)
    sentiment_score, sentiment_features = _sentiment_score(latest, history)
    if index_score is None and index_history:
        valid_index_history = [value for value in index_history if value is not None]
        if len(valid_index_history) >= 5:
            index_score = _range_score(sum(valid_index_history[-5:]), -10, 10)

    specs = [
        ("market_breadth", "市场宽度", breadth_score, breadth_features, "涨跌家数和涨跌停结构标准化后取均值"),
        ("liquidity", "流动性", liquidity_score, liquidity_features, "当日成交额在同来源近20日分布中的分位数"),
        ("risk_appetite", "风险偏好", risk_score, risk_features, "涨停/跌停结构，并在可用时扣除炸板率影响"),
        ("index_trend", "指数趋势", index_score, {"index_return": index_return, "index_history_count": len(index_history or [])}, "指数收益或指数历史趋势；当前无指数数据时不作代理推断"),
        ("sentiment_cycle", "情绪周期", sentiment_score, sentiment_features, "当前市场宽度分与历史中位数的变化"),
    ]
    factors = [
        ScoreFactor(
            factor_id=factor_id,
            label=label,
            raw_value=features,
            score=float(score if score is not None else 50),
            weight=MARKET_ENVIRONMENT_WEIGHTS[factor_id],
            rule=rule,
            evidence=_source_evidence(latest),
            source_field=f"market_breadth_daily_v2.{factor_id}",
            direction="positive",
            missing=score is None,
            source_refs=[str(source_id or "market_breadth_daily_v2")],
        )
        for factor_id, label, score, features, rule in specs
    ]
    result = build_score_result(
        score_type="market_regime",
        score_name="市场环境评分",
        score_version=MARKET_ENVIRONMENT_SCORE_VERSION,
        factors=factors,
        weights=MARKET_ENVIRONMENT_WEIGHTS,
        formula="market_breadth*0.30 + liquidity*0.20 + risk_appetite*0.20 + index_trend*0.15 + sentiment_cycle*0.15",
        methodology="按统一评分协议将市场宽度、流动性、风险偏好、指数趋势和情绪周期标准化到0-100后加权。指数数据缺失时保留中性占位并标记缺失，不伪造代理值。",
        disclaimer="市场环境评分用于投资研究排序和风险提示，不构成自动交易指令。",
        as_of=f"{_row_date(latest)}T00:00:00+08:00",
    )
    available_count = sum(not factor["missing"] for factor in result["factors"])
    quality_status = "passed" if available_count == len(specs) else "partial"
    confidence = round(available_count / len(specs) * 100, 2)
    result.update(
        {
            "trade_date": _row_date(latest),
            "regime_label": _regime_label(float(result["total_score"])),
            "quality_status": quality_status,
            "confidence": confidence,
            "features": {
                "market_breadth": breadth_features,
                "liquidity": liquidity_features,
                "risk_appetite": risk_features,
                "index_trend": {"index_return": index_return, "history_count": len(index_history or [])},
                "sentiment_cycle": sentiment_features,
            },
            "data_warnings": [
                "index_trend_unavailable"
                if result["factors"][3]["missing"]
                else None,
                "liquidity_history_insufficient"
                if result["factors"][1]["missing"]
                else None,
                "sentiment_history_insufficient"
                if result["factors"][4]["missing"]
                else None,
            ],
        }
    )
    result["data_warnings"] = [item for item in result["data_warnings"] if item]
    return result


def compute_market_environment_from_qdc(
    trade_date: str,
    *,
    lookback_sessions: int = 20,
    benchmark_index: str = "000300.XSHG",
    store_path: str | None = None,
) -> dict[str, Any] | None:
    """Compute market environment directly from qdc_market.sqlite via query_facade.

    Uses real breadth/limit/broken-board/yuan-amount history and benchmark index
    daily returns (default 000300.XSHG) strictly read-only. Never falls back to
    legacy stock_daily_v2 or external network fetches.
    """
    from datetime import date, timedelta
    from app.data_history.market_breadth import derive_market_breadth_history_from_qdc
    from app.platform_data.query_facade import get_index_daily

    target = str(trade_date or "").strip()[:10]
    parsed_target = date.fromisoformat(target)
    rows = derive_market_breadth_history_from_qdc(
        target,
        lookback_sessions=max(20, int(lookback_sessions)),
        store_path=store_path,
    )
    if not rows or rows[0]["trade_date"] != target:
        return None

    idx_start = (parsed_target - timedelta(days=60)).isoformat()
    idx_rows = get_index_daily(benchmark_index, idx_start, target, store_path=store_path)
    idx_closes = [
        (r["trade_day"], float(r["close"]))
        for r in idx_rows
        if r.get("close") is not None and float(r["close"]) > 0
    ]
    index_returns: list[float] = []
    latest_index_return: float | None = None
    for i in range(1, len(idx_closes)):
        prev_close = idx_closes[i - 1][1]
        cur_day, cur_close = idx_closes[i]
        pct = (cur_close - prev_close) / prev_close * 100.0
        index_returns.append(round(pct, 6))
        if cur_day == target:
            latest_index_return = round(pct, 6)

    score = compute_market_environment_score(
        rows,
        index_return=latest_index_return,
        index_history=index_returns[-10:] if index_returns else None,
    )
    score["source_id"] = "qdc/qdc_market.sqlite"
    score["benchmark_index"] = benchmark_index
    score["source_quality"] = {
        **(score.get("source_quality") or {}),
        "source_id": "qdc/qdc_market.sqlite",
        "benchmark_index": benchmark_index,
        "platform_updated_at": rows[0].get("fetched_at"),
    }
    return score
