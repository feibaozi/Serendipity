from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests

from app.data_sources.models import AuditCategory, AuditItemResult, AuditProbeSpec
from app.data_sources import published_daily
from app.data_sources.tushare_client import (
    dataframe_payload,
    query_tushare_df,
    redact_tushare_error,
)


ProbeFn = Callable[[AuditProbeSpec], AuditItemResult]
_STATE_PROBE_SAMPLE_START_DATE = "19900101"


PROBE_SPECS: tuple[AuditProbeSpec, ...] = (
    AuditProbeSpec(
        category=AuditCategory.stock_basic,
        provider="tushare",
        endpoint="stock_basic",
        required_fields=["stock_code", "stock_name", "list_date", "status"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.stock_basic,
        provider="akshare_eastmoney",
        endpoint="stock_zh_a_spot_em_stock_basic_proxy",
        required_fields=["stock_code", "stock_name"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.history_state,
        provider="tushare",
        endpoint="namechange",
        required_fields=["stock_code", "stock_name", "start_date"],
        freshness_rule="on_demand",
    ),
    AuditProbeSpec(
        category=AuditCategory.history_state,
        provider="tushare",
        endpoint="suspend_d",
        required_fields=["stock_code", "date", "suspend_timing", "suspend_type"],
        freshness_rule="on_demand",
    ),
    AuditProbeSpec(
        category=AuditCategory.history_state,
        provider="tushare",
        endpoint="stock_st",
        required_fields=["stock_code", "stock_name", "date", "type", "type_name"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.stock_daily,
        provider="tushare",
        endpoint="daily",
        required_fields=["date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.stock_daily,
        provider="choice_excel",
        endpoint="daily_ohlcv",
        required_fields=["date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.stock_daily,
        provider="akshare_eastmoney",
        endpoint="stock_zh_a_hist",
        required_fields=["date", "open", "high", "low", "close", "volume", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.financial,
        provider="tushare",
        endpoint="fina_indicator",
        required_fields=["stock_code", "report_period", "publish_date", "roe", "revenue", "net_profit"],
        freshness_rule="quarterly_report",
    ),
    AuditProbeSpec(
        category=AuditCategory.financial,
        provider="akshare",
        endpoint="stock_financial_analysis_indicator",
        required_fields=["report_period", "roe", "revenue", "net_profit"],
        freshness_rule="quarterly_report",
    ),
    AuditProbeSpec(
        category=AuditCategory.realtime_quote,
        provider="akshare_eastmoney",
        endpoint="stock_zh_a_spot_em",
        required_fields=["stock_code", "stock_name", "price", "pct_change", "amount"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.realtime_quote,
        provider="tencent_quote",
        endpoint="qt_gtimg_hq",
        required_fields=["stock_code", "stock_name", "price", "pct_change", "amount"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.realtime_quote,
        provider="sina_quote",
        endpoint="hq_sinajs",
        required_fields=["stock_code", "stock_name", "price", "pct_change", "amount"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.sector_daily,
        provider="akshare_eastmoney",
        endpoint="stock_board_concept_name_em",
        required_fields=["sector_name", "pct_change", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.sector_daily,
        provider="akshare_sina",
        endpoint="stock_sector_spot",
        required_fields=["sector_name", "pct_change", "amount"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.sector_daily,
        provider="tushare",
        endpoint="ths_index",
        required_fields=["sector_code", "sector_name", "type"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.sector_daily,
        provider="tushare",
        endpoint="ths_member",
        required_fields=["sector_code", "stock_code", "stock_name"],
        freshness_rule="on_demand",
    ),
    AuditProbeSpec(
        category=AuditCategory.sector_daily,
        provider="tushare",
        endpoint="ths_daily",
        required_fields=["sector_code", "date", "close", "pct_change", "volume", "turnover"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.market_breadth,
        provider="akshare_sina",
        endpoint="stock_zh_a_spot",
        required_fields=["up_count", "down_count", "limit_up_count", "limit_down_count", "amount"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.market_breadth,
        provider="akshare_eastmoney",
        endpoint="stock_zt_pool_em",
        required_fields=["date", "limit_up_count", "stock_code", "stock_name", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.capital_events,
        provider="akshare_lhb",
        endpoint="stock_lhb_detail_daily_sina",
        required_fields=["event_date", "stock_code", "stock_name", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.capital_events,
        provider="akshare_lhb",
        endpoint="stock_lhb_detail_em",
        required_fields=["event_date", "stock_code", "stock_name", "net_buy_amount", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.capital_events,
        provider="akshare_hsgt",
        endpoint="stock_hsgt_hist_em",
        required_fields=["event_date", "net_buy_amount", "buy_amount", "sell_amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.news_policy,
        provider="akshare_news",
        endpoint="news_cctv",
        required_fields=["published_at", "title", "summary"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.news_policy,
        provider="akshare_news",
        endpoint="stock_news_em",
        required_fields=["published_at", "title", "summary", "url", "source"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.news_policy,
        provider="akshare_notice",
        endpoint="stock_notice_report",
        required_fields=["published_at", "title", "url", "stock_code"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.commodity_overseas,
        provider="akshare_futures",
        endpoint="futures_foreign_commodity_realtime",
        required_fields=["commodity_name", "price", "pct_change"],
        freshness_rule="intraday",
    ),
    AuditProbeSpec(
        category=AuditCategory.commodity_overseas,
        provider="akshare_futures",
        endpoint="futures_foreign_hist",
        required_fields=["date", "open", "high", "low", "close"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.commodity_overseas,
        provider="yfinance",
        endpoint="history",
        required_fields=["date", "open", "high", "low", "close", "volume"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.commodity_overseas,
        provider="fred",
        endpoint="DGS10",
        required_fields=["date", "value"],
        freshness_rule="daily",
    ),
    AuditProbeSpec(
        category=AuditCategory.stock_daily,
        provider="baostock",
        endpoint="query_history_k_data_plus",
        required_fields=["date", "stock_code", "open", "high", "low", "close", "volume", "amount"],
        freshness_rule="trading_day",
    ),
    AuditProbeSpec(
        category=AuditCategory.llm_json,
        provider="configured_llm_route",
        endpoint="json_schema_smoke",
        required_fields=["valid_json", "schema_ok"],
        freshness_rule="on_demand",
    ),
)


_FIELD_ALIASES: dict[str, set[str]] = {
    "stock_code": {"stock_code", "ts_code", "con_code", "symbol", "code", "\u4ee3\u7801", "f12"},
    "stock_name": {"stock_name", "name", "con_name", "\u540d\u79f0", "\u80a1\u7968\u540d\u79f0", "\u80a1\u7968\u7b80\u79f0", "f14"},
    "list_date": {"list_date", "\u4e0a\u5e02\u65e5\u671f"},
    "status": {"status", "list_status"},
    "start_date": {"start_date", "\u5f00\u59cb\u65e5", "\u8d77\u59cb\u65e5"},
    "end_date": {"end_date", "\u7ed3\u675f\u65e5"},
    "date": {"date", "trade_date", "\u65e5\u671f"},
    "sector_code": {"sector_code", "ts_code", "\u677f\u5757\u4ee3\u7801", "\u6307\u6570\u4ee3\u7801"},
    "suspend_timing": {"suspend_timing", "\u505c\u590d\u724c\u65f6\u95f4"},
    "suspend_type": {"suspend_type", "\u505c\u590d\u724c\u7c7b\u578b"},
    "type": {"type", "st_type", "\u7c7b\u578b"},
    "type_name": {"type_name", "st_type_name", "\u7c7b\u578b\u540d称"},
    "open": {"open", "\u4eca\u5f00", "\u5f00\u76d8"},
    "high": {"high", "\u6700\u9ad8"},
    "low": {"low", "\u6700\u4f4e"},
    "close": {"close", "\u6536\u76d8", "\u6700\u65b0\u4ef7", "f2"},
    "volume": {"volume", "vol", "\u6210\u4ea4\u91cf", "f5"},
    "amount": {"amount", "\u6210\u4ea4\u989d", "\u603b\u6210\u4ea4\u989d", "f6"},
    "report_period": {"report_period", "end_date", "\u65e5\u671f", "\u62a5\u544a\u671f"},
    "publish_date": {"publish_date", "ann_date", "f_ann_date", "\u516c\u544a\u65e5\u671f"},
    "roe": {"roe", "roe_dt", "\u51c0\u8d44\u4ea7\u6536\u76ca\u7387", "\u51c0\u8d44\u4ea7\u6536\u76ca\u7387(%)"},
    "revenue": {"revenue", "or_yoy", "q_sales_yoy", "\u8425\u4e1a\u603b\u6536\u5165", "\u4e3b\u8425\u4e1a\u52a1\u6536\u5165"},
    "net_profit": {"net_profit", "netprofit_yoy", "q_profit_yoy", "\u5f52\u6bcd\u51c0\u5229\u6da6", "\u51c0\u5229\u6da6"},
    "price": {"price", "latest_price", "\u6700\u65b0\u4ef7", "\u5f53\u524d\u4ef7", "f2"},
    "pct_change": {"pct_change", "pct_chg", "\u6da8\u8dcc\u5e45", "f3"},
    "turnover": {"turnover", "turnover_rate", "\u6362\u624b\u7387"},
    "sector_name": {"sector_name", "name", "\u677f\u5757", "\u677f\u5757\u540d\u79f0", "\u540d\u79f0", "f14"},
    "up_count": {"up_count", "\u4e0a\u6da8\u5bb6\u6570"},
    "down_count": {"down_count", "\u4e0b\u8dcc\u5bb6\u6570"},
    "limit_up_count": {"limit_up_count", "\u6da8\u505c\u5bb6\u6570", "\u8fde\u677f\u6570", "\u6da8\u505c\u7edf\u8ba1"},
    "limit_down_count": {"limit_down_count", "\u8dcc\u505c\u5bb6\u6570"},
    "broken_limit_rate": {"broken_limit_rate", "\u70b8\u677f\u7387", "\u70b8\u677f\u6b21\u6570"},
    "event_date": {"event_date", "\u65e5\u671f", "\u4e0a\u699c\u65e5"},
    "net_buy_amount": {"net_buy_amount", "\u9f99\u864e\u699c\u51c0\u4e70\u989d", "\u5f53\u65e5\u6210\u4ea4\u51c0\u4e70\u989d"},
    "buy_amount": {"buy_amount", "\u4e70\u5165\u6210\u4ea4\u989d", "\u9f99\u864e\u699c\u4e70\u5165\u989d"},
    "sell_amount": {"sell_amount", "\u5356\u51fa\u6210\u4ea4\u989d", "\u9f99\u864e\u699c\u5356\u51fa\u989d"},
    "published_at": {"published_at", "\u53d1\u5e03\u65f6\u95f4", "\u516c\u544a\u65e5\u671f", "date"},
    "title": {"title", "\u65b0\u95fb\u6807\u9898", "\u516c\u544a\u6807\u9898"},
    "summary": {"summary", "content", "\u65b0\u95fb\u5185\u5bb9"},
    "url": {"url", "\u65b0\u95fb\u94fe\u63a5", "\u7f51\u5740"},
    "source": {"source", "\u6587\u7ae0\u6765\u6e90"},
    "commodity_name": {"commodity_name", "\u540d\u79f0"},
    "value": {"value", "DGS10", "\u6570\u503c", "\u5b9e\u9645\u503c"},
    "valid_json": {"valid_json"},
    "schema_ok": {"schema_ok"},
}

_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Referer": "https://quote.eastmoney.com/",
}

def _project_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _load_project_env() -> None:
    env_path = _project_root() / ".env"
    if not env_path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(dotenv_path=env_path, override=True)
    except Exception:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip()


def _safe_error(exc: BaseException) -> tuple[str, str]:
    return exc.__class__.__name__, redact_tushare_error(exc)


_REPLACEMENT_CHAR = chr(0xFFFD)


def _normalized_error_message(spec: AuditProbeSpec, error_type: str, error_message: str) -> str:
    lower = (error_message or "").lower()
    if spec.provider == "tushare" and ("token" in lower or _REPLACEMENT_CHAR in error_message):
        return "Tushare token \u6821\u9a8c\u5931\u8d25\uff0c\u8bf7\u5728 .env \u4e2d\u66f4\u65b0\u6709\u6548\u7684 TUSHARE_TOKEN\u3002"
    if spec.provider == "baostock":
        return "Baostock \u767b\u5f55\u5931\u8d25\uff0c\u5f53\u524d\u7f51\u7edc\u6216\u8d26\u53f7\u88ab\u670d\u52a1\u7aef\u9650\u5236\u3002"
    if "remotedisconnected" in lower or "connection aborted" in lower:
        return "\u6570\u636e\u6e90\u8fde\u63a5\u88ab\u8fdc\u7aef\u65ad\u5f00\uff0c\u901a\u5e38\u4e0e\u5f53\u524d\u7f51\u7edc\u3001\u4ee3\u7406\u6216\u76ee\u6807\u7ad9\u70b9\u98ce\u63a7\u6709\u5173\u3002"
    if "timeout" in lower or "timed out" in lower:
        return "\u6570\u636e\u6e90\u8bf7\u6c42\u8d85\u65f6\uff0c\u8bf7\u68c0\u67e5\u7f51\u7edc\u8fde\u901a\u6027\u6216\u7a0d\u540e\u91cd\u8bd5\u3002"
    return error_message[:500]


def score_latency(latency_ms: float | None) -> float:
    if latency_ms is None:
        return 0
    if latency_ms <= 500:
        return 100
    if latency_ms <= 1500:
        return 85
    if latency_ms <= 3000:
        return 70
    if latency_ms <= 8000:
        return 45
    return 20


def weighted_source_score(result: AuditItemResult) -> float:
    return round(
        result.connectivity_score * 0.25
        + result.freshness_score * 0.25
        + result.schema_score * 0.20
        + result.sample_quality_score * 0.15
        + result.latency_score * 0.10
        + result.quota_stability_score * 0.05,
        2,
    )


def recommendation_for(score: float) -> str:
    if score >= 85:
        return "primary"
    if score >= 70:
        return "fallback"
    if score >= 50:
        return "manual"
    return "disabled"


def _status_for(score: float, row_count: int | None, error_type: str | None = None) -> str:
    if error_type:
        return "failed"
    if row_count is not None and row_count <= 0:
        return "degraded"
    if score >= 70:
        return "passed"
    if score >= 45:
        return "degraded"
    return "failed"


def _schema_score(required_fields: list[str], observed_fields: set[str]) -> tuple[float, list[str]]:
    if not required_fields:
        return 100, []
    missing = []
    for field in required_fields:
        aliases = _FIELD_ALIASES.get(field, {field})
        if not aliases.intersection(observed_fields):
            missing.append(field)
    hit_count = len(required_fields) - len(missing)
    return round(hit_count / max(1, len(required_fields)) * 100, 1), missing


def _freshness_score(latest_date: str | None, freshness_rule: str) -> float:
    if freshness_rule in {"on_demand", "daily"}:
        return 100
    if not latest_date:
        return 0
    try:
        normalized = str(latest_date).replace("/", "-")[:10]
        if re.fullmatch(r"\d{8}", normalized):
            normalized = f"{normalized[:4]}-{normalized[4:6]}-{normalized[6:]}"
        latest = date.fromisoformat(normalized)
    except Exception:
        return 50
    age = (date.today() - latest).days
    if freshness_rule in {"trading_day", "intraday"}:
        if age <= 3:
            return 100
        if age <= 7:
            return 75
        if age <= 20:
            return 45
        return 10
    if freshness_rule == "quarterly_report":
        if age <= 140:
            return 100
        if age <= 220:
            return 70
        if age <= 420:
            return 40
        return 10
    return 50


def _latest_open_trade_date() -> str:
    today = date.today()
    payload = _post_tushare(
        "trade_cal",
        {
            "exchange": "SSE",
            "start_date": (today - timedelta(days=45)).strftime("%Y%m%d"),
            "end_date": today.strftime("%Y%m%d"),
            "is_open": 1,
        },
        "cal_date,is_open",
    )
    fields = [str(field) for field in payload.get("fields") or []]
    cal_idx = fields.index("cal_date") if "cal_date" in fields else -1
    open_idx = fields.index("is_open") if "is_open" in fields else -1
    open_dates = [
        str(row[cal_idx])
        for row in payload.get("items") or []
        if cal_idx >= 0
        and open_idx >= 0
        and len(row) > max(cal_idx, open_idx)
        and str(row[open_idx]) in {"1", "True", "true"}
    ]
    if not open_dates:
        raise RuntimeError("Tushare trade_cal returned no open trading date")
    return max(open_dates)


def _payload_latest_date(payload: dict[str, Any], field_names: tuple[str, ...]) -> str | None:
    fields = [str(field) for field in payload.get("fields") or []]
    indexes = [fields.index(field) for field in field_names if field in fields]
    values = [
        str(row[index])
        for row in payload.get("items") or []
        for index in indexes
        if len(row) > index and row[index] not in (None, "")
    ]
    return max(values) if values else None


def _finalize_result(result: AuditItemResult) -> AuditItemResult:
    result.latency_score = score_latency(result.latency_ms)
    result.source_score = weighted_source_score(result)
    if result.error_type == "not_implemented":
        result.status = "skipped"
        result.recommendation = "manual_review"
        return result
    if result.recommendation == "manual_review":
        result.recommendation = recommendation_for(result.source_score)
    if result.status == "skipped":
        result.status = _status_for(result.source_score, result.row_count, result.error_type)
    return result


def _base_result(spec: AuditProbeSpec, started: float) -> AuditItemResult:
    return AuditItemResult(
        category=spec.category,
        provider=spec.provider,
        endpoint=spec.endpoint,
        status="skipped",
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
        sample={"required_fields": spec.required_fields, "freshness_rule": spec.freshness_rule},
    )


def _failed_result(spec: AuditProbeSpec, started: float, exc: BaseException) -> AuditItemResult:
    error_type, error_message = _safe_error(exc)
    error_message = _normalized_error_message(spec, error_type, error_message)
    result = _base_result(spec, started)
    result.status = "failed"
    result.error_type = error_type
    result.error_message = error_message
    lower_message = error_message.lower()
    result.quota_stability_score = 0 if "permission" in lower_message or "\u79ef\u5206" in error_message or "token" in lower_message else 50
    return _finalize_result(result)


def placeholder_probe(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    result = _base_result(spec, started)
    result.latest_date = date.today().isoformat()
    result.row_count = 0
    result.connectivity_score = 0
    result.freshness_score = 0
    result.schema_score = 0
    result.sample_quality_score = 0
    result.quota_stability_score = 50
    result.error_type = "not_implemented"
    result.error_message = "Probe scaffold only; real provider call is not enabled yet."
    return _finalize_result(result)


def run_probe(spec: AuditProbeSpec) -> AuditItemResult:
    if spec.category == AuditCategory.stock_daily:
        today = date.today()
        if spec.provider == "choice_excel":
            dates = [today - timedelta(days=offset) for offset in range(10)
                     if (today - timedelta(days=offset)).weekday() < 5]
            first, last = min(dates), max(dates)
        else:
            first, last = today - timedelta(days=45), today
        scope = published_daily.shared_daily_scope("000001.SZ", first.isoformat(), last.isoformat())
        if scope is not None:
            return AuditItemResult(category=spec.category, provider=spec.provider, endpoint=spec.endpoint,
                status="skipped", recommendation="disabled", row_count=0,
                error_type="old_daily_scope_skipped",
                error_message=scope.get("reason") or "old daily probe scope requires splitting",
                sample={"route": scope, "requires_split": True, "writes_performed": False})
    if spec.provider == "tushare":
        return _probe_tushare(spec)
    if spec.provider == "choice_excel":
        return _probe_choice_excel(spec)
    if spec.provider == "akshare_eastmoney":
        if spec.endpoint == "stock_zt_pool_em":
            return _probe_akshare_limit_pool(spec)
        return _probe_eastmoney(spec)
    if spec.provider == "baostock":
        return _probe_baostock(spec)
    if spec.provider == "akshare":
        return _probe_akshare(spec)
    if spec.provider == "akshare_sina":
        return _probe_akshare_sina(spec)
    if spec.provider == "tencent_quote":
        return _probe_tencent_quote(spec)
    if spec.provider == "sina_quote":
        return _probe_sina_quote(spec)
    if spec.provider == "akshare_lhb":
        return _probe_akshare_lhb(spec)
    if spec.provider == "akshare_hsgt":
        return _probe_akshare_hsgt(spec)
    if spec.provider == "akshare_news":
        return _probe_akshare_news(spec)
    if spec.provider == "akshare_notice":
        return _probe_akshare_notice(spec)
    if spec.provider == "akshare_futures":
        return _probe_akshare_futures(spec)
    if spec.provider == "yfinance":
        return _probe_yfinance(spec)
    if spec.provider == "fred":
        return _probe_fred(spec)
    if spec.provider == "configured_llm_route":
        return _probe_llm_json(spec)
    return placeholder_probe(spec)


def _post_tushare(api_name: str, params: dict[str, Any], fields: str) -> dict[str, Any]:
    frame = query_tushare_df(api_name, params=params, fields=fields)
    return dataframe_payload(frame)


def _probe_tushare(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        today = date.today()
        if spec.endpoint == "stock_basic":
            payload = _post_tushare(
                "stock_basic",
                {"exchange": "", "list_status": "L"},
                "ts_code,symbol,name,area,industry,list_date,list_status",
            )
            latest_date = today.isoformat()
        elif spec.endpoint == "daily":
            payload = _post_tushare(
                "daily",
                {
                    "ts_code": "000001.SZ",
                    "start_date": (today - timedelta(days=45)).strftime("%Y%m%d"),
                    "end_date": today.strftime("%Y%m%d"),
                },
                "ts_code,trade_date,open,high,low,close,vol,amount,pct_chg",
            )
            fields = payload.get("fields") or []
            items = payload.get("items") or []
            trade_idx = fields.index("trade_date") if "trade_date" in fields else -1
            latest_date = str(max((row[trade_idx] for row in items if trade_idx >= 0 and len(row) > trade_idx), default="")) or None
        elif spec.endpoint == "fina_indicator":
            payload = _post_tushare(
                "fina_indicator",
                {
                    "ts_code": "000001.SZ",
                    "start_date": (today - timedelta(days=800)).strftime("%Y%m%d"),
                    "end_date": today.strftime("%Y%m%d"),
                },
                "ts_code,end_date,ann_date,roe,grossprofit_margin,netprofit_margin,debt_to_assets,or_yoy,netprofit_yoy",
            )
            fields = payload.get("fields") or []
            items = payload.get("items") or []
            ann_idx = fields.index("ann_date") if "ann_date" in fields else -1
            latest_date = str(max((row[ann_idx] for row in items if ann_idx >= 0 and len(row) > ann_idx), default="")) or None
        elif spec.endpoint == "ths_index":
            payload = _post_tushare(
                "ths_index",
                {},
                "ts_code,name,type",
            )
            items = payload.get("items") or []
            latest_date = today.isoformat()
        elif spec.endpoint == "ths_member":
            catalog = _post_tushare("ths_index", {}, "ts_code,name,type")
            catalog_fields = [str(field) for field in catalog.get("fields") or []]
            code_idx = catalog_fields.index("ts_code") if "ts_code" in catalog_fields else -1
            catalog_items = catalog.get("items") or []
            sector_code = next(
                (
                    str(row[code_idx]).strip()
                    for row in catalog_items
                    if code_idx >= 0 and len(row) > code_idx and str(row[code_idx]).strip()
                ),
                None,
            )
            if not sector_code:
                raise RuntimeError("Tushare ths_index returned no sector code for member probe")
            payload = _post_tushare(
                "ths_member",
                {"ts_code": sector_code},
                "ts_code,con_code,con_name,weight",
            )
            items = payload.get("items") or []
            latest_date = today.isoformat()
        elif spec.endpoint == "ths_daily":
            observation_date = _latest_open_trade_date()
            payload = _post_tushare(
                "ths_daily",
                {"trade_date": observation_date},
                "ts_code,trade_date,open,high,low,close,pre_close,pct_change,vol,turnover_rate,turnover,total_mv,float_mv",
            )
            items = payload.get("items") or []
            latest_date = observation_date
        elif spec.endpoint == "namechange":
            payload = _post_tushare(
                "namechange",
                {
                    "ts_code": "000001.SZ",
                    "start_date": _STATE_PROBE_SAMPLE_START_DATE,
                    "end_date": today.strftime("%Y%m%d"),
                },
                "ts_code,name,start_date,end_date,change_reason",
            )
            items = payload.get("items") or []
            latest_date = _payload_latest_date(payload, ("start_date", "end_date"))
        elif spec.endpoint == "suspend_d":
            payload = _post_tushare(
                "suspend_d",
                {
                    "ts_code": "000001.SZ",
                    "start_date": _STATE_PROBE_SAMPLE_START_DATE,
                    "end_date": today.strftime("%Y%m%d"),
                },
                "ts_code,trade_date,suspend_timing,suspend_type",
            )
            items = payload.get("items") or []
            latest_date = _payload_latest_date(payload, ("trade_date",))
        elif spec.endpoint == "stock_st":
            observation_date = _latest_open_trade_date()
            payload = _post_tushare(
                "stock_st",
                {"trade_date": observation_date},
                "ts_code,name,trade_date,type,type_name",
            )
            items = payload.get("items") or []
            latest_date = observation_date
        else:
            raise RuntimeError(f"Unsupported Tushare endpoint: {spec.endpoint}")

        items = payload.get("items") or []
        fields = {str(field) for field in payload.get("fields") or []}
        schema_score, missing = _schema_score(spec.required_fields, fields)
        result = _base_result(spec, started)
        result.latest_date = latest_date
        result.row_count = len(items)
        result.connectivity_score = 100
        result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
        result.schema_score = schema_score
        result.sample_quality_score = 100 if items else (85 if not missing else 35)
        result.quota_stability_score = 80
        result.sample = {
            "fields": list(payload.get("fields") or []),
            "first_row": (items[0] if items else [])[:8] if items else [],
            "missing_required_fields": missing,
            "empty_sample_is_valid": not items and not missing,
            "sample_window_start_date": _STATE_PROBE_SAMPLE_START_DATE
            if spec.endpoint in {"namechange", "suspend_d"}
            else None,
        }
        if missing:
            result.status = "degraded" if schema_score >= 50 else "failed"
            result.error_type = "schema_missing_fields"
            result.error_message = f"Required fields missing: {', '.join(missing)}"
        elif not items and spec.category == AuditCategory.history_state:
            # An event endpoint can legitimately return no event for the sample
            # stock. Schema and connectivity are the capability signal here.
            result.status = "passed"
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_choice_excel(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        from app.data_sources.choice_excel_client import ChoiceExcelClient

        today = date.today()
        requested_dates = [
            (today - timedelta(days=offset)).strftime("%Y%m%d")
            for offset in range(10)
            if (today - timedelta(days=offset)).weekday() < 5
        ]
        with ChoiceExcelClient() as client:
            frame = client.query_daily_ohlcv("000001.SZ", requested_dates)

        valid = frame[frame["close"].notna()] if "close" in frame.columns else frame.iloc[0:0]
        latest_date = str(valid["trade_date"].max()) if not valid.empty else None
        observed = set(str(column) for column in frame.columns)
        schema_score, missing = _schema_score(spec.required_fields, observed)
        result = _base_result(spec, started)
        result.latest_date = latest_date
        result.row_count = int(len(valid))
        result.connectivity_score = 100
        result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
        result.schema_score = schema_score
        result.sample_quality_score = 100 if not valid.empty else 35
        result.quota_stability_score = 80
        result.sample = {
            "fields": list(frame.columns),
            "requested_dates": requested_dates,
            "first_row": valid.iloc[0].to_dict() if not valid.empty else {},
            "missing_required_fields": missing,
            "channel": "local_excel_com_addin",
        }
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _eastmoney_get(params: dict[str, str]) -> dict[str, Any]:
    response = requests.get("https://push2.eastmoney.com/api/qt/clist/get", params=params, headers=_HTTP_HEADERS, timeout=10)
    response.encoding = "utf-8"
    response.raise_for_status()
    return response.json()


def _eastmoney_kline(stock_code: str) -> dict[str, Any]:
    secid = f"1.{stock_code}" if str(stock_code).startswith("6") else f"0.{stock_code}"
    today = date.today()
    response = requests.get(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        params={
            "secid": secid,
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
            "klt": "101",
            "fqt": "1",
            "beg": (today - timedelta(days=45)).strftime("%Y%m%d"),
            "end": today.strftime("%Y%m%d"),
        },
        headers=_HTTP_HEADERS,
        timeout=10,
    )
    response.encoding = "utf-8"
    response.raise_for_status()
    return response.json()


def _probe_eastmoney(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.category == AuditCategory.stock_basic:
            payload = _eastmoney_get(
                {
                    "pn": "1",
                    "pz": "50",
                    "po": "1",
                    "np": "1",
                    "ut": "bd1d9ddb04089700cf9c27f6f7426281",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f3",
                    "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
                    "fields": "f12,f14",
                }
            )
            observed = {"f12", "f14"}
        elif spec.category == AuditCategory.stock_daily:
            payload = _eastmoney_kline("000001")
            observed = {"date", "open", "close", "high", "low", "volume", "amount"}
            rows = ((payload.get("data") or {}).get("klines") or [])
            latest_date = max((str(row).split(",")[0] for row in rows), default=None)
            schema_score, missing = _schema_score(spec.required_fields, observed)
            result = _base_result(spec, started)
            result.latest_date = latest_date
            result.row_count = len(rows)
            result.connectivity_score = 100
            result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
            result.schema_score = schema_score
            result.sample_quality_score = 100 if rows else 35
            result.quota_stability_score = 70
            result.sample = {"first_row": rows[0] if rows else "", "missing_required_fields": missing}
            return _finalize_result(result)
        elif spec.category == AuditCategory.realtime_quote:
            payload = _eastmoney_get(
                {
                    "pn": "1",
                    "pz": "20",
                    "po": "1",
                    "np": "1",
                    "ut": "bd1d9ddb04089700cf9c27f6f7426281",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f3",
                    "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
                    "fields": "f12,f14,f2,f3,f5,f6",
                }
            )
            observed = {"f12", "f14", "f2", "f3", "f5", "f6"}
        elif spec.category == AuditCategory.sector_daily:
            payload = _eastmoney_get(
                {
                    "pn": "1",
                    "pz": "20",
                    "po": "1",
                    "np": "1",
                    "ut": "bd1d9ddb04089700cf9c27f6f7426281",
                    "fltt": "2",
                    "invt": "2",
                    "fid": "f3",
                    "fs": "m:90+t:3+f:!50",
                    "fields": "f12,f14,f3,f6",
                }
            )
            observed = {"f12", "f14", "f3", "f6"}
        else:
            raise RuntimeError(f"Unsupported EastMoney category: {spec.category}")

        rows = ((payload.get("data") or {}).get("diff") or [])
        schema_score, missing = _schema_score(spec.required_fields, observed)
        result = _base_result(spec, started)
        result.latest_date = date.today().isoformat()
        result.row_count = len(rows)
        result.connectivity_score = 100
        result.freshness_score = _freshness_score(result.latest_date, spec.freshness_rule)
        result.schema_score = schema_score
        result.sample_quality_score = 100 if rows else 35
        result.quota_stability_score = 70
        result.sample = {"first_row": rows[0] if rows else {}, "missing_required_fields": missing}
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.endpoint != "stock_financial_analysis_indicator":
            raise RuntimeError(f"Unsupported AkShare endpoint: {spec.endpoint}")
        import akshare as ak

        df = ak.stock_financial_analysis_indicator(symbol="000001")
        rows = [] if df is None else df.to_dict("records")
        fields = set(map(str, getattr(df, "columns", []))) if df is not None else set()
        schema_score, missing = _schema_score(spec.required_fields, fields)
        latest_date = None
        if rows:
            for candidate in ("日期", "报告期", "report_period"):
                if candidate in rows[0]:
                    latest_date = str(max(str(row.get(candidate) or "") for row in rows if row.get(candidate)))[:10]
                    break
        result = _base_result(spec, started)
        result.latest_date = latest_date
        result.row_count = len(rows)
        result.connectivity_score = 100
        result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
        result.schema_score = schema_score
        result.sample_quality_score = 100 if rows else 35
        result.quota_stability_score = 65
        result.sample = {"fields": list(fields), "first_row": rows[0] if rows else {}, "missing_required_fields": missing}
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_baostock(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import baostock as bs

        login = bs.login()
        if getattr(login, "error_code", "") != "0":
            raise RuntimeError(getattr(login, "error_msg", "baostock login failed"))
        try:
            today = date.today()
            rs = bs.query_history_k_data_plus(
                "sz.000001",
                "date,code,open,high,low,close,volume,amount",
                start_date=(today - timedelta(days=45)).isoformat(),
                end_date=today.isoformat(),
                frequency="d",
                adjustflag="2",
            )
            if getattr(rs, "error_code", "") != "0":
                raise RuntimeError(getattr(rs, "error_msg", "baostock query failed"))
            rows = []
            while rs.next():
                rows.append(rs.get_row_data())
        finally:
            bs.logout()
        observed = {"date", "stock_code", "code", "open", "high", "low", "close", "volume", "amount"}
        schema_score, missing = _schema_score(spec.required_fields, observed)
        latest_date = max((row[0] for row in rows if row), default=None)
        result = _base_result(spec, started)
        result.latest_date = latest_date
        result.row_count = len(rows)
        result.connectivity_score = 100
        result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
        result.schema_score = schema_score
        result.sample_quality_score = 100 if rows else 35
        result.quota_stability_score = 80
        result.sample = {"first_row": rows[0] if rows else [], "missing_required_fields": missing}
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _extract_json_object(text: str) -> dict[str, Any]:
    stripped = str(text or "").strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```(?:json)?", "", stripped, flags=re.IGNORECASE).strip()
        stripped = re.sub(r"```$", "", stripped).strip()
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", stripped, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def _frame_records(df: Any) -> list[dict[str, Any]]:
    if df is None or getattr(df, "empty", True):
        return []
    return df.to_dict("records")


def _frame_fields(df: Any) -> set[str]:
    if df is None:
        return set()
    return {str(column) for column in getattr(df, "columns", [])}


def _pick_column(fields: set[str], names: list[str]) -> str | None:
    for name in names:
        if name in fields:
            return name
    return None


def _latest_from_records(records: list[dict[str, Any]], names: list[str]) -> str | None:
    values: list[str] = []
    for row in records:
        for name in names:
            value = row.get(name)
            if value not in (None, ""):
                values.append(str(value)[:10])
                break
    return max(values) if values else None


def _date_candidates(days: int = 10):
    today = date.today()
    for offset in range(days):
        yield today - timedelta(days=offset)


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _records_result(
    spec: AuditProbeSpec,
    started: float,
    records: list[dict[str, Any]],
    observed: set[str],
    latest_date: str | None,
    quota_score: float = 70,
) -> AuditItemResult:
    schema_score, missing = _schema_score(spec.required_fields, observed)
    result = _base_result(spec, started)
    result.latest_date = latest_date
    result.row_count = len(records)
    result.connectivity_score = 100
    result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
    result.schema_score = schema_score
    result.sample_quality_score = 100 if records else 35
    result.quota_stability_score = quota_score
    result.sample = {"first_row": records[0] if records else {}, "missing_required_fields": missing}
    return _finalize_result(result)


def _df_result(
    spec: AuditProbeSpec,
    started: float,
    df: Any,
    observed: set[str] | None = None,
    latest_date: str | None = None,
    quota_score: float = 70,
    sample_extra: dict[str, Any] | None = None,
) -> AuditItemResult:
    records = _frame_records(df)
    fields = _frame_fields(df)
    observed_fields = set(observed or set()).union(fields)
    schema_score, missing = _schema_score(spec.required_fields, observed_fields)
    result = _base_result(spec, started)
    result.latest_date = latest_date
    result.row_count = len(records)
    result.connectivity_score = 100
    result.freshness_score = _freshness_score(latest_date, spec.freshness_rule)
    result.schema_score = schema_score
    result.sample_quality_score = 100 if records else 35
    result.quota_stability_score = quota_score
    result.sample = {
        "fields": list(fields),
        "first_row": records[0] if records else {},
        "missing_required_fields": missing,
    }
    if sample_extra:
        result.sample.update(sample_extra)
    return _finalize_result(result)


def _probe_akshare_sina(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak
        import pandas as pd

        if spec.endpoint == "stock_zh_a_spot":
            df = ak.stock_zh_a_spot()
            fields = _frame_fields(df)
            pct_col = _pick_column(fields, ["\u6da8\u8dcc\u5e45", "changepercent", "pct_change", "\u6da8\u5e45"])
            amount_col = _pick_column(fields, ["\u6210\u4ea4\u989d", "amount"])
            derived = {"up_count", "down_count", "limit_up_count", "limit_down_count"}
            sample_extra: dict[str, Any] = {}
            if pct_col and df is not None and not df.empty:
                pct = pd.to_numeric(df[pct_col], errors="coerce")
                sample_extra = {
                    "derived": {
                        "up_count": int((pct > 0).sum()),
                        "down_count": int((pct < 0).sum()),
                        "limit_up_count": int((pct >= 9.8).sum()),
                        "limit_down_count": int((pct <= -9.8).sum()),
                    }
                }
            if amount_col:
                derived.add("amount")
            return _df_result(spec, started, df, observed=derived, latest_date=date.today().isoformat(), quota_score=60, sample_extra=sample_extra)
        if spec.endpoint == "stock_sector_spot":
            df = ak.stock_sector_spot()
            observed = {"sector_name", "pct_change", "amount"}
            return _df_result(spec, started, df, observed=observed, latest_date=date.today().isoformat(), quota_score=60)
        raise RuntimeError(f"Unsupported AkShare Sina endpoint: {spec.endpoint}")
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_tencent_quote(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.endpoint != "qt_gtimg_hq":
            raise RuntimeError(f"Unsupported Tencent quote endpoint: {spec.endpoint}")
        response = requests.get(
            "https://qt.gtimg.cn/q=sh000001,sz000001,sh600519",
            headers={**_HTTP_HEADERS, "Referer": "https://gu.qq.com/"},
            timeout=10,
        )
        response.encoding = "gbk"
        response.raise_for_status()
        rows = []
        for match in re.finditer(r'v_\w+="([^"]*)";', response.text):
            parts = match.group(1).split("~")
            if len(parts) < 38:
                continue
            rows.append(
                {
                    "stock_name": parts[1],
                    "stock_code": parts[2],
                    "price": parts[3],
                    "pct_change": parts[32] if len(parts) > 32 else "",
                    "amount": parts[37] if len(parts) > 37 else "",
                    "timestamp": parts[30] if len(parts) > 30 else "",
                }
            )
        observed = {"stock_code", "stock_name", "price", "pct_change", "amount"}
        return _records_result(spec, started, rows, observed=observed, latest_date=date.today().isoformat(), quota_score=75)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_sina_quote(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.endpoint != "hq_sinajs":
            raise RuntimeError(f"Unsupported Sina quote endpoint: {spec.endpoint}")
        response = requests.get(
            "https://hq.sinajs.cn/list=sh000001,sz000001,sh600519",
            headers={**_HTTP_HEADERS, "Referer": "https://finance.sina.com.cn/"},
            timeout=10,
        )
        response.encoding = "gb18030"
        response.raise_for_status()
        rows = []
        for match in re.finditer(r'var hq_str_(\w+)="([^"]*)";', response.text):
            symbol = match.group(1)
            parts = match.group(2).split(",")
            if len(parts) < 32 or not parts[0]:
                continue
            previous_close = _to_float(parts[2])
            price = _to_float(parts[3])
            pct_change = None
            if previous_close and price is not None:
                pct_change = round((price - previous_close) / previous_close * 100, 4)
            rows.append(
                {
                    "stock_name": parts[0],
                    "stock_code": symbol[-6:],
                    "price": price,
                    "pct_change": pct_change,
                    "amount": parts[9] if len(parts) > 9 else "",
                    "timestamp": f"{parts[30]} {parts[31]}" if len(parts) > 31 else "",
                }
            )
        observed = {"stock_code", "stock_name", "price", "pct_change", "amount"}
        return _records_result(spec, started, rows, observed=observed, latest_date=date.today().isoformat(), quota_score=70)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_limit_pool(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        if spec.endpoint != "stock_zt_pool_em":
            raise RuntimeError(f"Unsupported limit pool endpoint: {spec.endpoint}")
        df = None
        latest_date = None
        for d in _date_candidates(10):
            try:
                candidate = ak.stock_zt_pool_em(date=d.strftime("%Y%m%d"))
            except Exception:
                continue
            if candidate is not None and not candidate.empty:
                df = candidate
                latest_date = d.isoformat()
                break
        observed = {"date", "limit_up_count", "stock_code", "stock_name", "amount"}
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=55)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_lhb(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        observed = {"event_date", "stock_code", "stock_name", "amount"}
        latest_date = None
        if spec.endpoint == "stock_lhb_detail_daily_sina":
            df = None
            for d in _date_candidates(10):
                try:
                    candidate = ak.stock_lhb_detail_daily_sina(date=d.strftime("%Y%m%d"))
                except Exception:
                    continue
                if candidate is not None and not candidate.empty:
                    df = candidate
                    latest_date = d.isoformat()
                    break
        elif spec.endpoint == "stock_lhb_detail_em":
            end = date.today()
            start = end - timedelta(days=10)
            df = ak.stock_lhb_detail_em(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
            observed.update({"net_buy_amount", "buy_amount", "sell_amount"})
            latest_date = _latest_from_records(_frame_records(df), ["\u4e0a\u699c\u65e5", "event_date", "\u65e5\u671f"])
        else:
            raise RuntimeError(f"Unsupported LHB endpoint: {spec.endpoint}")
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=65)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_hsgt(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        if spec.endpoint != "stock_hsgt_hist_em":
            raise RuntimeError(f"Unsupported HSGT endpoint: {spec.endpoint}")
        df = ak.stock_hsgt_hist_em()
        observed = {"event_date", "net_buy_amount", "buy_amount", "sell_amount"}
        latest_date = _latest_from_records(_frame_records(df), ["\u65e5\u671f", "event_date"])
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=65)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_news(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        if spec.endpoint == "news_cctv":
            df = None
            latest_date = None
            for d in _date_candidates(7):
                try:
                    candidate = ak.news_cctv(date=d.strftime("%Y%m%d"))
                except Exception:
                    continue
                if candidate is not None and not candidate.empty:
                    df = candidate
                    latest_date = d.isoformat()
                    break
            observed = {"published_at", "title", "summary"}
        elif spec.endpoint == "stock_news_em":
            df = ak.stock_news_em(symbol="300750")
            observed = {"published_at", "title", "summary", "url", "source"}
            latest_date = _latest_from_records(_frame_records(df), ["\u53d1\u5e03\u65f6\u95f4", "published_at"])
        else:
            raise RuntimeError(f"Unsupported news endpoint: {spec.endpoint}")
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=65)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_notice(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        if spec.endpoint != "stock_notice_report":
            raise RuntimeError(f"Unsupported notice endpoint: {spec.endpoint}")
        df = None
        latest_date = None
        for d in _date_candidates(7):
            try:
                candidate = ak.stock_notice_report(date=d.strftime("%Y%m%d"))
            except Exception:
                continue
            if candidate is not None and not candidate.empty:
                df = candidate
                latest_date = d.isoformat()
                break
        observed = {"published_at", "title", "url", "stock_code"}
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=55)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_akshare_futures(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        import akshare as ak

        if spec.endpoint == "futures_foreign_commodity_realtime":
            df = ak.futures_foreign_commodity_realtime(symbol="GC")
            observed = {"commodity_name", "price", "pct_change"}
            latest_date = date.today().isoformat()
            quota = 65
        elif spec.endpoint == "futures_foreign_hist":
            df = ak.futures_foreign_hist(symbol="GC")
            observed = {"date", "open", "high", "low", "close"}
            latest_date = _latest_from_records(_frame_records(df), ["date", "\u65e5\u671f"])
            quota = 65
        else:
            raise RuntimeError(f"Unsupported futures endpoint: {spec.endpoint}")
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=quota)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_yfinance(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.endpoint != "history":
            raise RuntimeError(f"Unsupported yfinance endpoint: {spec.endpoint}")
        import yfinance as yf

        df = yf.download("GC=F", period="10d", interval="1d", progress=False)
        observed = {"date", "open", "high", "low", "close", "volume"}
        latest_date = None
        if df is not None and not df.empty:
            latest_date = str(df.index[-1])[:10]
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=45)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _probe_fred(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        if spec.endpoint != "DGS10":
            raise RuntimeError(f"Unsupported FRED endpoint: {spec.endpoint}")
        from pandas_datareader import data as pdr

        end = date.today()
        start = end - timedelta(days=45)
        df = pdr.DataReader("DGS10", "fred", start, end)
        observed = {"date", "value", "DGS10"}
        latest_date = None
        if df is not None and not df.empty:
            latest_date = str(df.dropna().index[-1])[:10] if not df.dropna().empty else str(df.index[-1])[:10]
        return _df_result(spec, started, df, observed=observed, latest_date=latest_date, quota_score=80)
    except Exception as exc:
        return _failed_result(spec, started, exc)


def _llm_json_worker(output_queue) -> None:
    try:
        _load_project_env()
        import sys

        root = _project_root()
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from app.shared.llm.task_router import LLMTask, get_task_router

        task = LLMTask(
            task_type="L0b_v2_data_source_audit_smoke",
            messages=[
                {"role": "system", "content": "Return only compact JSON."},
                {"role": "user", "content": "Return exactly {\"valid_json\": true, \"schema_ok\": true}."},
            ],
            temperature=0.0,
            max_tokens=80,
        )
        response = get_task_router().run_task(task)
        content = str(response.get("content") or "")
        parsed = _extract_json_object(content)
        output_queue.put({"ok": True, "response": response, "parsed": parsed})
    except BaseException as exc:
        error_type, error_message = _safe_error(exc)
        output_queue.put({"ok": False, "error_type": error_type, "error_message": error_message})


def _probe_llm_json(spec: AuditProbeSpec) -> AuditItemResult:
    started = time.perf_counter()
    try:
        from multiprocessing import get_context

        ctx = get_context("spawn")
        output_queue = ctx.Queue()
        process = ctx.Process(target=_llm_json_worker, args=(output_queue,))
        process.start()
        process.join(25)
        if process.is_alive():
            process.terminate()
            process.join(5)
            raise TimeoutError("LLM JSON smoke timed out after 25 seconds.")
        if output_queue.empty():
            raise RuntimeError("LLM JSON smoke exited without a result.")
        payload = output_queue.get()
        if not payload.get("ok"):
            raise RuntimeError(str(payload.get("error_message") or payload.get("error_type") or "LLM JSON smoke failed"))

        response = payload.get("response") or {}
        parsed = payload.get("parsed") or {}
        observed = set(parsed.keys())
        schema_score, missing = _schema_score(spec.required_fields, observed)
        sample_ok = bool(parsed.get("valid_json") is True and parsed.get("schema_ok") is True)
        result = _base_result(spec, started)
        result.latest_date = date.today().isoformat()
        result.row_count = 1
        result.connectivity_score = 100 if response.get("status") == "success" else 40
        result.freshness_score = 100
        result.schema_score = schema_score
        result.sample_quality_score = 100 if sample_ok else 50
        result.quota_stability_score = 70
        result.sample = {
            "model": response.get("model"),
            "key_slot": response.get("key_slot"),
            "selection_reason": response.get("selection_reason"),
            "parsed": parsed,
            "missing_required_fields": missing,
        }
        return _finalize_result(result)
    except Exception as exc:
        return _failed_result(spec, started, exc)
