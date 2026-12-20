"""Read-only QDC 4-dimensional stock deep intelligence aggregator (SOP 21 R1).

Aggregates local read-only QDC Parquet rich datasets for a single 6-digit A-share
stock code using PyArrow predicate pushdown (0 LLM, 0 DB writes, 0 external network calls):
  1. ``cn_revenue_segment/full/*.parquet`` — latest report period revenue segments
  2. ``imai_events/disclosure_rt/full/*.parquet`` — latest 20 CNInfo real-time announcements
  3. ``imai_events/{forecast_value,fulfillment,revision}/full/all.parquet`` — latest 8 earnings forecasts & fulfillment
  4. ``imai_research/full/*.parquet`` — latest 15 broker research reports
  5. ``imai_infolayer/panel_news_symbol_daily/full/all.parquet`` — latest 30 trading days news heat series

Strictly honors ADR-02 (partial missing returns null/empty list without zero-filling)
and ADR-05 (formal_score_impact=False; text/announcements/research never modify quant scores).
"""
from __future__ import annotations

import math
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

DEFAULT_QDC_ROOT = Path(r"D:\数据\QDCData")
_CODE6_RE = re.compile(r"(\d{6})")


def _extract_code6(raw: str) -> str:
    cleaned = str(raw or "").strip().upper()
    if not re.fullmatch(r"\d{6}(?:\.(SH|SZ|BJ|XSHG|XSHE|XBSE))?", cleaned):
        match = _CODE6_RE.search(cleaned)
        if not match or len(cleaned) > 16:
            raise ValueError("stock_code must be an explicit 6-digit A-share security code")
        return match.group(1)
    return cleaned.split(".", 1)[0]


def _resolve_qdc_root(qdc_root: str | Path | None = None) -> Path:
    if qdc_root is not None and str(qdc_root).strip():
        return Path(qdc_root)
    env_val = (os.environ.get("SERENDIPITY_QDC_ROOT") or "").strip()
    if env_val:
        return Path(env_val)
    return DEFAULT_QDC_ROOT


def _candidate_symbol_ids(code6: str) -> list[str]:
    return [
        code6,
        f"{code6}.XSHG",
        f"{code6}.XSHE",
        f"{code6}.XBSE",
        f"{code6}.SH",
        f"{code6}.SZ",
        f"{code6}.BJ",
    ]


def _safe_float(value: Any, digits: int | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, digits) if digits is not None else num


def _safe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return int(num)


def _safe_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return None


def _safe_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "nat"}:
        return None
    return text


def _read_parquet_filtered(
    path: Path,
    *,
    filter_col_candidates: tuple[str, ...],
    filter_values: list[str],
    desired_columns: list[str],
) -> list[dict[str, Any]]:
    """Read matching rows from one Parquet file using PyArrow predicate pushdown."""
    if not path.is_file():
        return []
    try:
        pf = pq.ParquetFile(path)
        available_cols = set(pf.schema_arrow.names)
    except Exception:
        return []

    filter_col = next((col for col in filter_col_candidates if col in available_cols), None)
    if filter_col is None:
        return []

    cols_to_read = [col for col in desired_columns if col in available_cols]
    if filter_col not in cols_to_read:
        cols_to_read.append(filter_col)

    try:
        table = pq.read_table(
            path,
            columns=cols_to_read,
            filters=[(filter_col, "in", filter_values)],
        )
    except Exception:
        return []
    if table.num_rows == 0:
        return []
    return table.to_pylist()


def _load_revenue_segments(root: Path, code6: str, candidates: list[str]) -> tuple[list[dict[str, Any]], bool]:
    folder = root / "cn_revenue_segment" / "full"
    if not folder.is_dir():
        return [], False
    files = sorted(folder.glob("*.parquet"), reverse=True)
    if not files:
        return [], False

    desired = [
        "symbol",
        "report_date",
        "category_type",
        "main_business_composition",
        "operating_revenue",
        "revenue_ratio",
        "profit_ratio",
        "gross_margin",
    ]
    matched_rows: list[dict[str, Any]] = []
    latest_report_date: str | None = None

    for fp in files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("symbol", "stock_code", "sec_code", "security_id"),
            filter_values=candidates,
            desired_columns=desired,
        )
        if not rows:
            continue
        for row in rows:
            rdate = _safe_str(row.get("report_date"))
            if not rdate:
                continue
            rdate10 = rdate[:10]
            if latest_report_date is None or rdate10 > latest_report_date:
                latest_report_date = rdate10
            matched_rows.append({**row, "_report_date10": rdate10})
        # Files are named chronologically (e.g. 2026-09.parquet, 2026-06.parquet, 2025.parquet).
        # Once we found a report date in a newer file and move to an older year, stop early.
        if latest_report_date is not None and fp.stem[:4].isdigit() and fp.stem[:4] < latest_report_date[:4]:
            break

    if not matched_rows or latest_report_date is None:
        return [], True

    dedup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in matched_rows:
        if row["_report_date10"] != latest_report_date:
            continue
        cat = _safe_str(row.get("category_type")) or "未分类"
        comp = _safe_str(row.get("main_business_composition")) or ""
        if not comp:
            continue
        key = (latest_report_date, cat, comp)
        if key not in dedup:
            dedup[key] = {
                "report_date": latest_report_date,
                "category_type": cat,
                "main_business_composition": comp,
                "operating_revenue": _safe_float(row.get("operating_revenue"), 2),
                "revenue_ratio": _safe_float(row.get("revenue_ratio"), 6),
                "profit_ratio": _safe_float(row.get("profit_ratio"), 6),
                "gross_margin": _safe_float(row.get("gross_margin"), 6),
            }

    items = sorted(
        dedup.values(),
        key=lambda r: (
            0 if "产品" in str(r["category_type"]) else (1 if "行业" in str(r["category_type"]) else 2),
            str(r["category_type"]),
            -(r["revenue_ratio"] if r["revenue_ratio"] is not None else -1.0),
            -(r["operating_revenue"] if r["operating_revenue"] is not None else -1.0),
        ),
    )
    return items, True


def _load_announcements(
    root: Path,
    code6: str,
    candidates: list[str],
    *,
    limit: int = 20,
) -> tuple[list[dict[str, Any]], bool]:
    folder = root / "imai_events" / "disclosure_rt" / "full"
    if not folder.is_dir():
        return [], False
    files = sorted(folder.glob("*.parquet"), reverse=True)
    if not files:
        return [], False

    desired = ["ann_id", "sec_code", "security_id", "title", "category", "disclosure_time", "pdf_url"]
    by_id: dict[str, dict[str, Any]] = {}
    for fp in files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("sec_code", "security_id", "stock_code", "symbol"),
            filter_values=candidates,
            desired_columns=desired,
        )
        for row in rows:
            ann_id = _safe_str(row.get("ann_id"))
            title = _safe_str(row.get("title")) or ""
            dtime = _safe_str(row.get("disclosure_time")) or ""
            dedup_key = ann_id or f"{dtime}|{title}"
            if not dedup_key:
                continue
            item = {
                "ann_id": ann_id or dedup_key,
                "title": title,
                "category": _safe_str(row.get("category")),
                "disclosure_time": dtime or None,
                "pdf_url": _safe_str(row.get("pdf_url")),
            }
            existing = by_id.get(dedup_key)
            if existing is None or (not existing.get("pdf_url") and item.get("pdf_url")):
                by_id[dedup_key] = item

    items = sorted(
        by_id.values(),
        key=lambda r: (str(r.get("disclosure_time") or ""), str(r.get("ann_id") or "")),
        reverse=True,
    )[:limit]
    return items, True


def _parquet_files_in(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    all_file = folder / "all.parquet"
    if all_file.is_file():
        return [all_file]
    return sorted(folder.glob("*.parquet"), reverse=True)


def _load_earnings_forecasts(
    root: Path,
    code6: str,
    candidates: list[str],
    *,
    limit: int = 8,
) -> tuple[list[dict[str, Any]], bool]:
    base = root / "imai_events"
    fv_files = _parquet_files_in(base / "forecast_value" / "full")
    ff_files = _parquet_files_in(base / "fulfillment" / "full")
    rev_files = _parquet_files_in(base / "revision" / "full")
    if not fv_files and not ff_files:
        return [], False

    fv_rows: list[dict[str, Any]] = []
    for fp in fv_files:
        fv_rows.extend(
            _read_parquet_filtered(
                fp,
                filter_col_candidates=("security_id", "sec_code", "stock_code", "symbol"),
                filter_values=candidates,
                desired_columns=[
                    "event_id",
                    "security_id",
                    "report_period",
                    "report_period_type",
                    "forecast_type",
                    "np_low",
                    "np_high",
                    "yoy_low",
                    "yoy_high",
                ],
            )
        )

    ff_by_event: dict[str, dict[str, Any]] = {}
    ff_by_period: dict[str, dict[str, Any]] = {}
    for fp in ff_files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("security_id", "sec_code", "stock_code", "symbol"),
            filter_values=candidates,
            desired_columns=[
                "forecast_event_id",
                "security_id",
                "report_period",
                "forecast_type",
                "forecast_np_low",
                "forecast_np_high",
                "actual_np",
                "within_range",
                "gap_pct",
                "status",
                "forecast_available_date",
                "actual_available_date",
                "resolved_date",
            ],
        )
        for row in rows:
            eid = _safe_str(row.get("forecast_event_id"))
            rp = _safe_str(row.get("report_period"))
            if eid:
                ff_by_event[eid] = row
            if rp:
                ff_by_period[rp] = row

    rev_by_event: dict[str, dict[str, Any]] = {}
    rev_by_period: dict[str, dict[str, Any]] = {}
    for fp in rev_files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("security_id", "sec_code", "stock_code", "symbol"),
            filter_values=candidates,
            desired_columns=[
                "revision_event_id",
                "security_id",
                "report_period",
                "original_event_id",
                "revision_disclosure_time",
                "revised_np_low",
                "revised_np_high",
            ],
        )
        for row in rows:
            orig_id = _safe_str(row.get("original_event_id"))
            rp = _safe_str(row.get("report_period"))
            if orig_id:
                prev = rev_by_event.get(orig_id)
                if prev is None or str(row.get("revision_disclosure_time") or "") >= str(prev.get("revision_disclosure_time") or ""):
                    rev_by_event[orig_id] = row
            if rp:
                prev_p = rev_by_period.get(rp)
                if prev_p is None or str(row.get("revision_disclosure_time") or "") >= str(prev_p.get("revision_disclosure_time") or ""):
                    rev_by_period[rp] = row

    merged_by_key: dict[str, dict[str, Any]] = {}
    for fv in fv_rows:
        eid = _safe_str(fv.get("event_id")) or ""
        rp = _safe_str(fv.get("report_period")) or ""
        if not rp and not eid:
            continue
        ff = (ff_by_event.get(eid) if eid else None) or (ff_by_period.get(rp) if rp else None) or {}
        rev = (rev_by_event.get(eid) if eid else None) or (rev_by_period.get(rp) if rp else None) or {}

        np_low = _safe_float(fv.get("np_low"), 2)
        np_high = _safe_float(fv.get("np_high"), 2)
        if np_low is None:
            np_low = _safe_float(ff.get("forecast_np_low"), 2)
        if np_high is None:
            np_high = _safe_float(ff.get("forecast_np_high"), 2)

        key = eid or rp
        merged_by_key[key] = {
            "event_id": eid or None,
            "report_period": rp or None,
            "report_period_type": _safe_str(fv.get("report_period_type")),
            "forecast_type": _safe_str(fv.get("forecast_type")) or _safe_str(ff.get("forecast_type")),
            "np_low": np_low,
            "np_high": np_high,
            "yoy_low": _safe_float(fv.get("yoy_low"), 4),
            "yoy_high": _safe_float(fv.get("yoy_high"), 4),
            "actual_np": _safe_float(ff.get("actual_np"), 2),
            "within_range": _safe_bool(ff.get("within_range")),
            "gap_pct": _safe_float(ff.get("gap_pct"), 6),
            "status": _safe_str(ff.get("status")) or "pending",
            "revised_np_low": _safe_float(rev.get("revised_np_low"), 2),
            "revised_np_high": _safe_float(rev.get("revised_np_high"), 2),
            "revision_disclosure_time": _safe_str(rev.get("revision_disclosure_time")),
            "forecast_available_date": _safe_str(ff.get("forecast_available_date")),
            "actual_available_date": _safe_str(ff.get("actual_available_date")),
        }

    # Include fulfillment-only records when forecast_value is absent for a period
    for eid, ff in ff_by_event.items():
        if eid in merged_by_key:
            continue
        rp = _safe_str(ff.get("report_period")) or ""
        rev = rev_by_event.get(eid) or (rev_by_period.get(rp) if rp else None) or {}
        merged_by_key[eid] = {
            "event_id": eid,
            "report_period": rp or None,
            "report_period_type": None,
            "forecast_type": _safe_str(ff.get("forecast_type")),
            "np_low": _safe_float(ff.get("forecast_np_low"), 2),
            "np_high": _safe_float(ff.get("forecast_np_high"), 2),
            "yoy_low": None,
            "yoy_high": None,
            "actual_np": _safe_float(ff.get("actual_np"), 2),
            "within_range": _safe_bool(ff.get("within_range")),
            "gap_pct": _safe_float(ff.get("gap_pct"), 6),
            "status": _safe_str(ff.get("status")) or "pending",
            "revised_np_low": _safe_float(rev.get("revised_np_low"), 2),
            "revised_np_high": _safe_float(rev.get("revised_np_high"), 2),
            "revision_disclosure_time": _safe_str(rev.get("revision_disclosure_time")),
            "forecast_available_date": _safe_str(ff.get("forecast_available_date")),
            "actual_available_date": _safe_str(ff.get("actual_available_date")),
        }

    items = sorted(
        merged_by_key.values(),
        key=lambda r: (
            str(r.get("report_period") or ""),
            str(r.get("forecast_available_date") or ""),
            str(r.get("event_id") or ""),
        ),
        reverse=True,
    )[:limit]
    return items, True


def _load_broker_research(
    root: Path,
    code6: str,
    candidates: list[str],
    *,
    limit: int = 15,
) -> tuple[list[dict[str, Any]], bool]:
    folder = root / "imai_research" / "full"
    if not folder.is_dir():
        return [], False
    files = sorted(folder.glob("*.parquet"), reverse=True)
    if not files:
        return [], False

    desired = [
        "info_code",
        "stock_code",
        "title",
        "org",
        "researcher",
        "publish_date",
        "rating",
        "rating_change",
        "eps_y1",
        "eps_y2",
        "eps_y3",
        "aim_price_low",
        "aim_price_high",
    ]
    by_key: dict[str, dict[str, Any]] = {}
    for fp in files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("stock_code", "sec_code", "symbol", "security_id"),
            filter_values=candidates,
            desired_columns=desired,
        )
        for row in rows:
            pdate = _safe_str(row.get("publish_date"))
            pdate10 = pdate[:10] if pdate else None
            title = _safe_str(row.get("title")) or ""
            org = _safe_str(row.get("org"))
            info_code = _safe_str(row.get("info_code"))
            dedup_key = info_code or f"{pdate10 or ''}|{org or ''}|{title}"
            if not dedup_key or dedup_key in by_key:
                continue
            by_key[dedup_key] = {
                "info_code": info_code,
                "title": title,
                "org": org,
                "researcher": _safe_str(row.get("researcher")),
                "publish_date": pdate10,
                "rating": _safe_str(row.get("rating")),
                "rating_change": _safe_str(row.get("rating_change")),
                "eps_y1": _safe_float(row.get("eps_y1"), 4),
                "eps_y2": _safe_float(row.get("eps_y2"), 4),
                "eps_y3": _safe_float(row.get("eps_y3"), 4),
                "aim_price_low": _safe_float(row.get("aim_price_low"), 2),
                "aim_price_high": _safe_float(row.get("aim_price_high"), 2),
            }
        # Files are chronologically named (YYYY-MM.parquet / YYYY.parquet).
        # Once we already hold >= limit items and step to an earlier year, we can safely stop.
        if len(by_key) >= limit and fp.stem[:4].isdigit():
            sorted_dates = sorted((str(v.get("publish_date") or "") for v in by_key.values()), reverse=True)
            nth_date = sorted_dates[limit - 1]
            if nth_date and fp.stem[:4] < nth_date[:4]:
                break

    items = sorted(
        by_key.values(),
        key=lambda r: (str(r.get("publish_date") or ""), str(r.get("info_code") or "")),
        reverse=True,
    )[:limit]
    return items, True


def _load_news_heat_30d(
    root: Path,
    code6: str,
    candidates: list[str],
    *,
    limit: int = 30,
) -> tuple[list[dict[str, Any]], bool]:
    folder = root / "imai_infolayer" / "panel_news_symbol_daily" / "full"
    files = _parquet_files_in(folder)
    if not files:
        return [], False

    desired = ["symbol", "trade_date", "news_cnt", "novel_cnt", "title_hit_cnt", "risk_cnt", "policy_cnt"]
    by_day: dict[str, dict[str, Any]] = {}
    for fp in files:
        rows = _read_parquet_filtered(
            fp,
            filter_col_candidates=("symbol", "security_id", "stock_code", "sec_code"),
            filter_values=candidates,
            desired_columns=desired,
        )
        for row in rows:
            tday = _safe_str(row.get("trade_date"))
            if not tday:
                continue
            tday10 = tday[:10]
            by_day[tday10] = {
                "trade_date": tday10,
                "news_cnt": _safe_int(row.get("news_cnt")),
                "novel_cnt": _safe_int(row.get("novel_cnt")),
                "title_hit_cnt": _safe_int(row.get("title_hit_cnt")),
                "risk_cnt": _safe_int(row.get("risk_cnt")),
                "policy_cnt": _safe_int(row.get("policy_cnt")),
            }

    recent = sorted(by_day.values(), key=lambda r: str(r["trade_date"]), reverse=True)[:limit]
    recent.reverse()
    return recent, True


def get_stock_qdc_intel(
    symbol: str,
    *,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Aggregate read-only 4-dimensional QDC stock intelligence with zero LLM calls."""
    code6 = _extract_code6(symbol)
    root = _resolve_qdc_root(qdc_root)
    candidates = _candidate_symbol_ids(code6)
    root_available = root.is_dir()

    if not root_available:
        return {
            "stock_code": code6,
            "qdc_root_available": False,
            "latest_revenue_report_date": None,
            "revenue_segments": [],
            "announcements": [],
            "earnings_forecasts": [],
            "broker_research": [],
            "news_heat_30d": [],
            "availability": {
                "revenue_segments": False,
                "announcements": False,
                "earnings_forecasts": False,
                "broker_research": False,
                "news_heat_30d": False,
            },
            "counts": {
                "revenue_segments": 0,
                "announcements": 0,
                "earnings_forecasts": 0,
                "broker_research": 0,
                "news_heat_30d": 0,
            },
            "formal_score_impact": False,
            "llm_calls": 0,
            "adr_notice": "ADR-05: 公告/业绩预告/卖方研报/新闻声量仅供深度尽调参考，不参与个股量化评分；ADR-02: 局部缺失不填 0。",
        }

    revenue_segments, rev_avail = _load_revenue_segments(root, code6, candidates)
    announcements, ann_avail = _load_announcements(root, code6, candidates, limit=20)
    earnings_forecasts, ef_avail = _load_earnings_forecasts(root, code6, candidates, limit=8)
    broker_research, br_avail = _load_broker_research(root, code6, candidates, limit=15)
    news_heat_30d, nh_avail = _load_news_heat_30d(root, code6, candidates, limit=30)

    latest_rev_date = revenue_segments[0]["report_date"] if revenue_segments else None
    return {
        "stock_code": code6,
        "qdc_root_available": True,
        "latest_revenue_report_date": latest_rev_date,
        "revenue_segments": revenue_segments,
        "announcements": announcements,
        "earnings_forecasts": earnings_forecasts,
        "broker_research": broker_research,
        "news_heat_30d": news_heat_30d,
        "availability": {
            "revenue_segments": rev_avail,
            "announcements": ann_avail,
            "earnings_forecasts": ef_avail,
            "broker_research": br_avail,
            "news_heat_30d": nh_avail,
        },
        "counts": {
            "revenue_segments": len(revenue_segments),
            "announcements": len(announcements),
            "earnings_forecasts": len(earnings_forecasts),
            "broker_research": len(broker_research),
            "news_heat_30d": len(news_heat_30d),
        },
        "formal_score_impact": False,
        "llm_calls": 0,
        "adr_notice": "ADR-05: 公告/业绩预告/卖方研报/新闻声量仅供深度尽调参考，不参与个股量化评分；ADR-02: 局部缺失不填 0。",
    }


__all__ = ["get_stock_qdc_intel"]
