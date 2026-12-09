"""Market data source diagnostics for operations UI."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable
import time

import pandas as pd
import requests

from core.data_update import get_latest_market_snapshot, normalize_market_snapshot_row


DiagnosticRow = dict[str, Any]


def _elapsed_ms(start: float) -> int:
    return int((time.time() - start) * 1000)


def _safe_error(exc: Exception) -> str:
    text = str(exc)
    if len(text) > 240:
        text = text[:240] + "..."
    return text


def _status_from_snapshot(row: dict[str, Any]) -> tuple[str, str]:
    flags = row.get("quality_flags") or []
    if "missing_total_volume" in flags:
        return "failed", "no usable total turnover"
    if flags:
        return "warning", "; ".join(str(flag) for flag in flags)
    return "ok", "usable market snapshot"


def _base_row(source: str, layer: str, started: float) -> DiagnosticRow:
    return {
        "source": source,
        "layer": layer,
        "status": "failed",
        "latency_ms": _elapsed_ms(started),
        "sample_rows": 0,
        "detail": "not checked",
        "suggested_action": "check source configuration",
    }


def diagnose_akshare_spot(fetcher_factory: Callable[[], Any] | None = None) -> DiagnosticRow:
    started = time.time()
    row = _base_row("AkShare", "fetcher", started)
    try:
        if fetcher_factory is None:
            from data.fetchers.akshare_fetcher import AkShareStockFetcher

            fetcher_factory = AkShareStockFetcher
        df = fetcher_factory().fetch_market_snapshot()
        sample_rows = 0 if df is None else len(pd.DataFrame(df))
        if df is None or pd.DataFrame(df).empty:
            raise RuntimeError("fetch_market_snapshot returned empty data")
        normalized = normalize_market_snapshot_row(dict(pd.DataFrame(df).iloc[0]))
        status, detail = _status_from_snapshot(normalized)
        row.update({
            "status": status,
            "latency_ms": _elapsed_ms(started),
            "sample_rows": sample_rows,
            "detail": detail,
            "suggested_action": "use as primary source" if status == "ok" else "keep fallback sources enabled",
        })
    except Exception as exc:
        row.update({
            "latency_ms": _elapsed_ms(started),
            "detail": _safe_error(exc),
            "suggested_action": "AkShare spot endpoint is unavailable; use EastMoney/Tushare fallback",
        })
    return row


def diagnose_eastmoney_clist(get_fn: Callable[..., Any] | None = None) -> DiagnosticRow:
    started = time.time()
    row = _base_row("EastMoney", "raw_http", started)
    try:
        if get_fn is None:
            get_fn = requests.get
        response = get_fn(
            "https://push2.eastmoney.com/api/qt/clist/get",
            params={
                "pn": "1",
                "pz": "5",
                "po": "1",
                "np": "1",
                "fltt": "2",
                "invt": "2",
                "fid": "f3",
                "fs": "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
                "fields": "f2,f3,f4,f5,f6,f7,f8,f12,f14,f15,f16,f17,f18,f20",
            },
            timeout=15,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://quote.eastmoney.com/",
            },
        )
        status_code = int(getattr(response, "status_code", 0) or 0)
        if hasattr(response, "raise_for_status"):
            response.raise_for_status()
        data = response.json()
        items = ((data or {}).get("data") or {}).get("diff") or []
        status = "ok" if status_code == 200 and items else "warning"
        row.update({
            "status": status,
            "latency_ms": _elapsed_ms(started),
            "sample_rows": len(items),
            "detail": f"HTTP {status_code}; rows={len(items)}",
            "suggested_action": "use as fallback source" if items else "remote returned no rows; keep Tushare fallback enabled",
        })
    except Exception as exc:
        row.update({
            "latency_ms": _elapsed_ms(started),
            "detail": _safe_error(exc),
            "suggested_action": "EastMoney raw endpoint is disconnected or rate-limited; use Tushare fallback",
        })
    return row


def diagnose_tushare_official(fetcher_factory: Callable[[], Any] | None = None) -> DiagnosticRow:
    started = time.time()
    row = _base_row("Tushare", "official_post", started)
    try:
        if fetcher_factory is None:
            from data.fetchers.tushare_fetcher import TushareFetcher

            fetcher_factory = TushareFetcher
        fetcher = fetcher_factory()
        health = fetcher.health_check()
        trade_cal = fetcher._post_api(
            "trade_cal",
            {"exchange": "SSE", "start_date": "20240601", "end_date": "20240605", "is_open": "1"},
            "cal_date,is_open",
        )
        stock_basic = fetcher._post_api("stock_basic", {"exchange": "", "list_status": "L"}, "ts_code,name")
        daily = fetcher._post_api(
            "daily",
            {"ts_code": "000001.SZ", "start_date": "20240601", "end_date": "20240630"},
            "ts_code,trade_date,open,close,amount",
        )
        sample_rows = int(len(trade_cal) + len(stock_basic) + len(daily))
        status = "ok" if sample_rows > 0 and health.get("status") in {"healthy", "degraded"} else "warning"
        row.update({
            "status": status,
            "latency_ms": _elapsed_ms(started),
            "sample_rows": sample_rows,
            "detail": f"health={health.get('status')}; trade_cal={len(trade_cal)}; stock_basic={len(stock_basic)}; daily={len(daily)}",
            "suggested_action": "use as verified fallback source" if status == "ok" else "check TUSHARE_TOKEN permissions and point balance",
        })
    except Exception as exc:
        row.update({
            "latency_ms": _elapsed_ms(started),
            "detail": _safe_error(exc),
            "suggested_action": "check TUSHARE_TOKEN and official API connectivity",
        })
    return row


def diagnose_tushare_sdk(fetcher_factory: Callable[[], Any] | None = None) -> DiagnosticRow:
    started = time.time()
    row = _base_row("Tushare", "python_sdk", started)
    try:
        if fetcher_factory is None:
            from data.fetchers.tushare_fetcher import TushareFetcher

            fetcher_factory = TushareFetcher
        fetcher = fetcher_factory()
        df = fetcher.pro.daily(ts_code="000001.SZ", start_date="20240601", end_date="20240630")
        sample_rows = 0 if df is None else len(df)
        status = "ok" if sample_rows else "warning"
        row.update({
            "status": status,
            "latency_ms": _elapsed_ms(started),
            "sample_rows": sample_rows,
            "detail": f"SDK daily rows={sample_rows}",
            "suggested_action": "SDK path usable" if sample_rows else "project uses direct official POST because installed SDK route returns empty data",
        })
    except Exception as exc:
        row.update({
            "latency_ms": _elapsed_ms(started),
            "detail": _safe_error(exc),
            "suggested_action": "project uses direct official POST instead of SDK path",
        })
    return row


def diagnose_market_sources(
    *,
    akshare_factory: Callable[[], Any] | None = None,
    eastmoney_get: Callable[..., Any] | None = None,
    tushare_factory: Callable[[], Any] | None = None,
    persist: bool = False,
) -> dict[str, Any]:
    rows = [
        diagnose_akshare_spot(akshare_factory),
        diagnose_eastmoney_clist(eastmoney_get),
        diagnose_tushare_official(tushare_factory),
        diagnose_tushare_sdk(tushare_factory),
    ]
    ok_count = sum(1 for item in rows if item.get("status") == "ok")
    warning_count = sum(1 for item in rows if item.get("status") == "warning")
    failed_count = sum(1 for item in rows if item.get("status") == "failed")
    latest = get_latest_market_snapshot()
    result = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "rows": rows,
        "summary": {
            "ok": ok_count,
            "warning": warning_count,
            "failed": failed_count,
            "active_source": latest.get("source") or "-",
            "active_source_tier": latest.get("source_tier") or "-",
            "active_date": latest.get("date") or "-",
            "active_quality": latest.get("quality_status") or "-",
        },
    }
    if persist:
        try:
            from core.market_source_history import record_market_source_log

            status = "success" if failed_count == 0 else "warning" if ok_count else "failed"
            record_market_source_log("diagnostic", result, status=status)
        except Exception:
            pass
    return result
