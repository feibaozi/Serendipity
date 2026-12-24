"""Read-only Stock Deep Fundamentals & Valuation Band Engine (Wave 1 · Package R1).

Zero-write, zero-LLM read-only engine aggregating:
1. 3Y/5Y Daily Valuation Bands (PE-TTM / PB / PS-TTM):
   - Reads `qdc_market.sqlite` `stock_valuation_daily` (`?mode=ro`) and seamlessly
     backfills multi-year history from `D:\\数据\\QDCData\\cn_valuation_1d/full/*.parquet`
     via DuckDB zero-copy (SQLite takes precedence on overlapping trade days).
   - Computes outlier-filtered 20% / 50% / 80% historical percentile bands, current
     percentile rank, valuation zone label, and implied price valuation channels.
2. 8–12 Quarter Financial Trends & Earnings Quality:
   - DuckDB zero-copy read over `cn_financial_indicator/full/*.parquet` and
     `cn_fin_statements/cashflow/full/*.parquet`.
   - Derives single-quarter revenue / deducted net profit & YoY, gross margin, net
     margin, ROE, OCF / parent net profit ratio, and debt-to-assets ratio.
   - Strictly follows ADR-01 (`notice_date`) and ADR-02 (missing -> `None`, never 0).
3. Latest Revenue Structure Top 6:
   - DuckDB zero-copy read over `cn_revenue_segment/full/*.parquet` (preferring product
     breakdown, falling back to industry breakdown).
4. K-line Event Anchors:
   - Earnings disclosure dates (`notice_date`) & restricted share unlock dates for
     daily K-line annotation.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
from typing import Any

import duckdb

from app.db.connection import get_market_db_path
from app.platform_data.market_store import connect_ro
from app.platform_data.sync_engine import default_qdc_root
from app.stock_research.anomaly_signals import evaluate_stock_anomaly_signals

_CODE6_RE = re.compile(r"(\d{6})")

# Sensible positive-value upper caps for historical percentile bands (exclude extreme distortion)
_METRIC_CAPS: dict[str, float] = {
    "pe_ttm": 500.0,
    "pb": 100.0,
    "ps_ttm": 200.0,
}


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _norm_date(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    text = str(val).strip()
    if not text or text.lower() in {"none", "nan", "nat"}:
        return None
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = re.sub(r"[^0-9]", "", text)
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return None


def _normalize_symbol_ids(raw: str) -> tuple[str, str, str]:
    text = str(raw or "").strip().upper()
    m = _CODE6_RE.search(text)
    if not m:
        raise ValueError(f"Invalid A-share symbol: {raw!r}")
    code6 = m.group(1)
    if ".SH" in text or ".XSHG" in text:
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if ".SZ" in text or ".XSHE" in text:
        return code6, f"{code6}.XSHE", f"{code6}.SZ"
    if ".BJ" in text or ".XBSE" in text:
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    if code6.startswith(("6", "9")):
        return code6, f"{code6}.XSHG", f"{code6}.SH"
    if code6.startswith(("4", "8")):
        return code6, f"{code6}.XBSE", f"{code6}.BJ"
    return code6, f"{code6}.XSHE", f"{code6}.SZ"


def _parquet_files(qdc_root: Path, dataset: str, min_year: int | None = None) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    out: list[str] = []
    for p in sorted(ds_dir.rglob("*.parquet")):
        if min_year is not None:
            stem = p.stem
            if stem[:4].isdigit() and int(stem[:4]) < min_year:
                continue
        out.append(p.as_posix())
    return out


def _quantile(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _valuation_zone(pct: float | None) -> tuple[str, str]:
    if pct is None:
        return "unavailable", "暂无有效分位"
    if pct < 20.0:
        return "undervalued", "显著低估"
    if pct < 38.0:
        return "low", "偏低估"
    if pct <= 65.0:
        return "fair", "合理区间"
    if pct <= 82.0:
        return "high", "偏高估"
    return "overvalued", "显著高估"


def _compute_metric_band(
    series: list[dict[str, Any]],
    metric: str,
) -> dict[str, Any]:
    cap = _METRIC_CAPS.get(metric, 500.0)
    valid_vals = sorted(
        float(row[metric])
        for row in series
        if row.get(metric) is not None and 0.0 < float(row[metric]) <= cap
    )
    latest_row = series[-1] if series else None
    current_val = _clean_float(latest_row.get(metric), 2) if latest_row else None
    latest_close = _clean_float(latest_row.get("close"), 2) if latest_row else None

    if not valid_vals:
        return {
            "metric": metric,
            "current": current_val,
            "p20": None,
            "p50": None,
            "p80": None,
            "min": None,
            "max": None,
            "current_percentile": None,
            "sample_count": 0,
            "zone": "unavailable",
            "zone_label": "暂无有效分位",
            "price_band": {"p20": None, "p50": None, "p80": None},
        }

    p20 = _quantile(valid_vals, 0.20)
    p50 = _quantile(valid_vals, 0.50)
    p80 = _quantile(valid_vals, 0.80)

    current_pct: float | None = None
    if current_val is not None and current_val > 0.0:
        le_count = sum(1 for v in valid_vals if v <= current_val)
        current_pct = round((le_count / len(valid_vals)) * 100.0, 1)

    zone, zone_label = _valuation_zone(current_pct)

    price_p20 = price_p50 = price_p80 = None
    if latest_close is not None and latest_close > 0.0 and current_val is not None and current_val > 0.0:
        denom = latest_close / current_val
        if p20 is not None:
            price_p20 = round(denom * p20, 2)
        if p50 is not None:
            price_p50 = round(denom * p50, 2)
        if p80 is not None:
            price_p80 = round(denom * p80, 2)

    return {
        "metric": metric,
        "current": current_val,
        "p20": _clean_float(p20, 2),
        "p50": _clean_float(p50, 2),
        "p80": _clean_float(p80, 2),
        "min": _clean_float(valid_vals[0], 2),
        "max": _clean_float(valid_vals[-1], 2),
        "current_percentile": current_pct,
        "sample_count": len(valid_vals),
        "zone": zone,
        "zone_label": zone_label,
        "price_band": {
            "p20": price_p20,
            "p50": price_p50,
            "p80": price_p80,
        },
    }


def _load_valuation_series(
    *,
    code6: str,
    instrument_id: str,
    ts_code: str,
    years: int,
    as_of: str | None,
    qdc_root: Path,
    market_db_path: Path | None,
    dcon: duckdb.DuckDBPyConnection,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Merge qdc_market.sqlite stock_valuation_daily + QDC cn_valuation_1d Parquet."""
    sources: list[str] = []
    by_day: dict[str, dict[str, Any]] = {}

    # Determine cutoff date based on as_of or today
    anchor_dt = date.fromisoformat(as_of[:10]) if as_of else datetime.now(timezone.utc).date()
    cutoff_dt = anchor_dt - timedelta(days=int(years * 366) + 15)
    cutoff_str = cutoff_dt.isoformat()
    min_year = cutoff_dt.year

    # 1. Backfill multi-year daily valuation from DuckDB zero-copy cn_valuation_1d
    val_files = _parquet_files(qdc_root, "cn_valuation_1d/full", min_year=min_year)
    if not val_files:
        val_files = _parquet_files(qdc_root, "cn_valuation_1d", min_year=min_year)
    if val_files:
        candidates = [instrument_id, ts_code, code6]
        try:
            sql = """
                SELECT trade_date, close, pe_ttm, pb, ps_ttm, market_cap
                FROM read_parquet($1, union_by_name=true)
                WHERE symbol IN ($2, $3, $4)
                  AND trade_date >= $5
            """
            params: list[Any] = [val_files, candidates[0], candidates[1], candidates[2], cutoff_str]
            if as_of:
                sql += " AND trade_date <= $6"
                params.append(as_of[:10])
            sql += " ORDER BY trade_date ASC"
            rows = dcon.execute(sql, params).fetchall()
            if rows:
                sources.append("QDC cn_valuation_1d (DuckDB zero-copy)")
                for r in rows:
                    day = _norm_date(r[0])
                    if not day:
                        continue
                    by_day[day] = {
                        "trade_day": day,
                        "close": _clean_float(r[1], 2),
                        "pe_ttm": _clean_float(r[2], 2),
                        "pb": _clean_float(r[3], 2),
                        "ps_ttm": _clean_float(r[4], 2),
                        "market_cap": _clean_float(r[5], 2),
                    }
        except Exception:
            pass

    # 2. Overlay authoritative qdc_market.sqlite stock_valuation_daily (?mode=ro)
    db_path = market_db_path or get_market_db_path(configured_only=False)
    if db_path is not None and Path(db_path).exists():
        con = connect_ro(db_path)
        try:
            sql = """
                SELECT trade_day, close, pe_ttm, pb, ps_ttm, market_cap
                FROM stock_valuation_daily
                WHERE instrument_id = ?
                  AND trade_day >= ?
            """
            qparams: list[Any] = [instrument_id, cutoff_str]
            if as_of:
                sql += " AND trade_day <= ?"
                qparams.append(as_of[:10])
            sql += " ORDER BY trade_day ASC, publication_id ASC"
            rows = con.execute(sql, qparams).fetchall()
            if rows:
                sources.append("qdc_market.sqlite stock_valuation_daily (?mode=ro)")
                for r in rows:
                    day = _norm_date(r[0])
                    if not day:
                        continue
                    by_day[day] = {
                        "trade_day": day,
                        "close": _clean_float(r[1], 2),
                        "pe_ttm": _clean_float(r[2], 2),
                        "pb": _clean_float(r[3], 2),
                        "ps_ttm": _clean_float(r[4], 2),
                        "market_cap": _clean_float(r[5], 2),
                    }
        except Exception:
            pass
        finally:
            con.close()

    if not by_day:
        return [], sources

    # Re-trim strictly to [latest_day - years, latest_day] so 3Y/5Y window is exact
    all_days = sorted(by_day.keys())
    latest_dt = date.fromisoformat(all_days[-1])
    exact_cutoff = (latest_dt - timedelta(days=int(years * 365.25))).isoformat()
    trimmed = [by_day[d] for d in all_days if d >= exact_cutoff]
    return trimmed, sources


def _period_label(report_date: str) -> str:
    if len(report_date) < 10:
        return report_date
    y = report_date[:4]
    mmdd = report_date[5:10]
    if mmdd == "03-31":
        return f"{y}Q1"
    if mmdd == "06-30":
        return f"{y}Q2"
    if mmdd == "09-30":
        return f"{y}Q3"
    if mmdd == "12-31":
        return f"{y}Q4"
    return report_date


def _prev_quarter_date(report_date: str) -> str | None:
    if len(report_date) < 10:
        return None
    y = report_date[:4]
    mmdd = report_date[5:10]
    if mmdd == "06-30":
        return f"{y}-03-31"
    if mmdd == "09-30":
        return f"{y}-06-30"
    if mmdd == "12-31":
        return f"{y}-09-30"
    return None


def _yoy_prior_date(report_date: str) -> str | None:
    if len(report_date) < 10 or not report_date[:4].isdigit():
        return None
    return f"{int(report_date[:4]) - 1:04d}{report_date[4:10]}"


def _load_financial_trends(
    *,
    code6: str,
    ts_code: str,
    quarters: int,
    as_of: str | None,
    qdc_root: Path,
    dcon: duckdb.DuckDBPyConnection,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Read cn_financial_indicator/full + cn_fin_statements/cashflow via DuckDB zero-copy."""
    sources: list[str] = []
    ind_files = _parquet_files(qdc_root, "cn_financial_indicator/full")
    if not ind_files:
        ind_files = _parquet_files(qdc_root, "cn_financial_indicator")
    if not ind_files:
        return [], [], sources

    # 1. Read financial indicators
    by_period: dict[str, dict[str, Any]] = {}
    try:
        rows = dcon.execute(
            """
            SELECT
                REPORT_DATE,
                REPORT_TYPE,
                NOTICE_DATE,
                UPDATE_DATE,
                TOTALOPERATEREVE,
                PARENTNETPROFIT,
                KCFJCXSYJLR,
                TOTALOPERATEREVETZ,
                PARENTNETPROFITTZ,
                KCFJCXSYJLRTZ,
                XSMLL,
                XSJLL,
                ROEJQ,
                ZCFZL,
                EPSJB,
                BPS
            FROM read_parquet($1, union_by_name=true)
            WHERE SECURITY_CODE = $2 OR SECUCODE = $3
            ORDER BY REPORT_DATE ASC, UPDATE_DATE ASC
            """,
            [ind_files, code6, ts_code],
        ).fetchall()
        if rows:
            sources.append("QDC cn_financial_indicator/full (DuckDB zero-copy)")
        for r in rows:
            rp = _norm_date(r[0])
            if not rp:
                continue
            notice = _norm_date(r[2])
            if as_of and notice and notice > as_of[:10]:
                continue
            by_period[rp] = {
                "report_date": rp,
                "period_label": _period_label(rp),
                "report_type": str(r[1] or ""),
                "notice_date": notice,
                "cum_revenue": _clean_float(r[4], 2),
                "cum_parent_netprofit": _clean_float(r[5], 2),
                "cum_deducted_netprofit": _clean_float(r[6], 2),
                "cum_revenue_yoy_pct": _clean_float(r[7], 2),
                "cum_parent_netprofit_yoy_pct": _clean_float(r[8], 2),
                "cum_deducted_netprofit_yoy_pct": _clean_float(r[9], 2),
                "gross_margin_pct": _clean_float(r[10], 2),
                "net_margin_pct": _clean_float(r[11], 2),
                "roe_pct": _clean_float(r[12], 2),
                "debt_to_assets_pct": _clean_float(r[13], 2),
                "eps": _clean_float(r[14], 4),
                "bps": _clean_float(r[15], 4),
                "cum_operating_cashflow": None,
            }
    except Exception:
        return [], [], sources

    if not by_period:
        return [], [], sources

    # 2. Read operating cash flow from cn_fin_statements/cashflow
    cf_files = _parquet_files(qdc_root, "cn_fin_statements/cashflow/full")
    if not cf_files:
        cf_files = _parquet_files(qdc_root, "cn_fin_statements/cashflow")
    if cf_files:
        try:
            cf_rows = dcon.execute(
                """
                SELECT report_date, NETCASH_OPERATE, notice_date
                FROM read_parquet($1, union_by_name=true)
                WHERE SECURITY_CODE = $2 OR SECUCODE = $3 OR symbol = $2
                ORDER BY report_date ASC
                """,
                [cf_files, code6, ts_code],
            ).fetchall()
            matched_cf = False
            for r in cf_rows:
                rp = _norm_date(r[0])
                if not rp or rp not in by_period:
                    continue
                ocf = _clean_float(r[1], 2)
                if ocf is not None:
                    by_period[rp]["cum_operating_cashflow"] = ocf
                    matched_cf = True
            if matched_cf:
                sources.append("QDC cn_fin_statements/cashflow (DuckDB zero-copy)")
        except Exception:
            pass

    # 3. Derive single-quarter values & YoY growth (ADR-02: never zero-fill missing prior quarter)
    all_periods = sorted(by_period.keys())
    for rp in all_periods:
        cur = by_period[rp]
        prev_rp = _prev_quarter_date(rp)
        if prev_rp is None:
            # Q1: single quarter equals cumulative
            cur["q_revenue"] = cur["cum_revenue"]
            cur["q_parent_netprofit"] = cur["cum_parent_netprofit"]
            cur["q_deducted_netprofit"] = cur["cum_deducted_netprofit"]
            cur["q_operating_cashflow"] = cur["cum_operating_cashflow"]
        elif prev_rp in by_period:
            prev = by_period[prev_rp]
            cur["q_revenue"] = (
                _clean_float(cur["cum_revenue"] - prev["cum_revenue"], 2)
                if cur["cum_revenue"] is not None and prev["cum_revenue"] is not None
                else None
            )
            cur["q_parent_netprofit"] = (
                _clean_float(cur["cum_parent_netprofit"] - prev["cum_parent_netprofit"], 2)
                if cur["cum_parent_netprofit"] is not None and prev["cum_parent_netprofit"] is not None
                else None
            )
            cur["q_deducted_netprofit"] = (
                _clean_float(cur["cum_deducted_netprofit"] - prev["cum_deducted_netprofit"], 2)
                if cur["cum_deducted_netprofit"] is not None and prev["cum_deducted_netprofit"] is not None
                else None
            )
            cur["q_operating_cashflow"] = (
                _clean_float(cur["cum_operating_cashflow"] - prev["cum_operating_cashflow"], 2)
                if cur["cum_operating_cashflow"] is not None and prev["cum_operating_cashflow"] is not None
                else None
            )
        else:
            cur["q_revenue"] = None
            cur["q_parent_netprofit"] = None
            cur["q_deducted_netprofit"] = None
            cur["q_operating_cashflow"] = None

        # OCF / Parent Net Profit ratio (earnings quality; only meaningful when net profit > 0)
        if (
            cur["cum_operating_cashflow"] is not None
            and cur["cum_parent_netprofit"] is not None
            and cur["cum_parent_netprofit"] > 0
        ):
            cur["ocf_to_netprofit"] = round(
                cur["cum_operating_cashflow"] / cur["cum_parent_netprofit"], 2
            )
        else:
            cur["ocf_to_netprofit"] = None

    for rp in all_periods:
        cur = by_period[rp]
        yoy_rp = _yoy_prior_date(rp)
        prior = by_period.get(yoy_rp) if yoy_rp else None
        if prior and cur["q_revenue"] is not None and prior["q_revenue"] is not None and prior["q_revenue"] > 0:
            cur["q_revenue_yoy_pct"] = round(
                ((cur["q_revenue"] - prior["q_revenue"]) / abs(prior["q_revenue"])) * 100.0, 2
            )
        else:
            cur["q_revenue_yoy_pct"] = None

        if (
            prior
            and cur["q_deducted_netprofit"] is not None
            and prior["q_deducted_netprofit"] is not None
            and abs(prior["q_deducted_netprofit"]) > 0
        ):
            cur["q_deducted_netprofit_yoy_pct"] = round(
                ((cur["q_deducted_netprofit"] - prior["q_deducted_netprofit"]) / abs(prior["q_deducted_netprofit"]))
                * 100.0,
                2,
            )
        else:
            cur["q_deducted_netprofit_yoy_pct"] = None

    selected = [by_period[rp] for rp in all_periods[-quarters:]]
    earnings_anchors = [
        {
            "date": item["notice_date"],
            "kind": "earnings",
            "label": f"{item['period_label']}披露",
            "report_date": item["report_date"],
        }
        for item in selected
        if item.get("notice_date")
    ]
    return selected, earnings_anchors, sources


def _load_revenue_structure(
    *,
    code6: str,
    ts_code: str,
    qdc_root: Path,
    dcon: duckdb.DuckDBPyConnection,
) -> tuple[dict[str, Any], list[str]]:
    """Read latest period Top 6 revenue segments from cn_revenue_segment/full."""
    sources: list[str] = []
    seg_files = _parquet_files(qdc_root, "cn_revenue_segment/full")
    if not seg_files:
        seg_files = _parquet_files(qdc_root, "cn_revenue_segment")
    if not seg_files:
        return {"available": False, "report_date": None, "category_type": None, "items": []}, sources

    try:
        rows = dcon.execute(
            """
            SELECT report_date, category_type, main_business_composition,
                   operating_revenue, revenue_ratio, gross_margin
            FROM read_parquet($1, union_by_name=true)
            WHERE symbol = $2 OR symbol = $3
            """,
            [seg_files, code6, ts_code],
        ).fetchall()
    except Exception:
        return {"available": False, "report_date": None, "category_type": None, "items": []}, sources

    if not rows:
        return {"available": False, "report_date": None, "category_type": None, "items": []}, sources

    sources.append("QDC cn_revenue_segment/full (DuckDB zero-copy)")
    parsed: list[dict[str, Any]] = []
    for r in rows:
        rp = _norm_date(r[0])
        name = str(r[2] or "").strip()
        if not rp or not name:
            continue
        ratio = _clean_float(r[4], 6)
        gm = _clean_float(r[5], 6)
        # QDC cn_revenue_segment stores ratios as 0..1 fractions; normalize to 0..100%
        ratio_pct = round(ratio * 100.0, 2) if ratio is not None and abs(ratio) <= 1.05 else _clean_float(ratio, 2)
        gm_pct = round(gm * 100.0, 2) if gm is not None and abs(gm) <= 1.5 else _clean_float(gm, 2)
        parsed.append(
            {
                "report_date": rp,
                "category_type": str(r[1] or "").strip(),
                "name": name,
                "operating_revenue": _clean_float(r[3], 2),
                "revenue_ratio_pct": ratio_pct,
                "gross_margin_pct": gm_pct,
            }
        )

    if not parsed:
        return {"available": False, "report_date": None, "category_type": None, "items": []}, sources

    latest_rp = max(p["report_date"] for p in parsed)
    latest_items = [p for p in parsed if p["report_date"] == latest_rp]

    # Prefer product breakdown, then industry, then region
    chosen_cat = None
    for pref in ("按产品分类", "按行业分类", "按地区分类"):
        subset = [p for p in latest_items if pref in p["category_type"]]
        if subset:
            chosen_cat = pref
            latest_items = subset
            break
    if chosen_cat is None:
        chosen_cat = latest_items[0]["category_type"] or "主营构成"

    # Deduplicate by name and sort by revenue_ratio_pct descending
    dedup: dict[str, dict[str, Any]] = {}
    for item in latest_items:
        dedup[item["name"]] = item
    ranked = sorted(
        dedup.values(),
        key=lambda x: (x["revenue_ratio_pct"] if x["revenue_ratio_pct"] is not None else -1.0),
        reverse=True,
    )[:6]

    return {
        "available": len(ranked) > 0,
        "report_date": latest_rp,
        "category_type": chosen_cat,
        "items": ranked,
    }, sources


def _load_unlock_anchors(
    *,
    code6: str,
    ts_code: str,
    qdc_root: Path,
    dcon: duckdb.DuckDBPyConnection,
) -> list[dict[str, Any]]:
    """Read restricted share unlock dates for K-line annotation (zero-copy)."""
    files = _parquet_files(qdc_root, "cn_restricted_release/share_float")
    anchors: list[dict[str, Any]] = []
    if files:
        try:
            rows = dcon.execute(
                """
                SELECT float_date, SUM(float_ratio) AS total_ratio
                FROM read_parquet($1, union_by_name=true)
                WHERE ts_code = $2
                GROUP BY float_date
                ORDER BY float_date DESC
                LIMIT 12
                """,
                [files, ts_code],
            ).fetchall()
            for r in rows:
                dt = _norm_date(r[0])
                if not dt:
                    continue
                ratio = _clean_float(r[1], 2)
                lbl = f"解禁{ratio:.1f}%" if ratio is not None and ratio > 0 else "解禁"
                anchors.append({"date": dt, "kind": "unlock", "label": lbl, "float_ratio_pct": ratio})
        except Exception:
            pass
    if not anchors:
        rfiles = _parquet_files(qdc_root, "cn_restricted_release/restricted")
        if rfiles:
            try:
                rows = dcon.execute(
                    """
                    SELECT unlock_date, SUM(pre_unlock_market_cap_ratio)
                    FROM read_parquet($1, union_by_name=true)
                    WHERE symbol = $2 OR symbol = $3
                    GROUP BY unlock_date
                    ORDER BY unlock_date DESC
                    LIMIT 12
                    """,
                    [rfiles, code6, ts_code],
                ).fetchall()
                for r in rows:
                    dt = _norm_date(r[0])
                    if dt:
                        anchors.append({"date": dt, "kind": "unlock", "label": "解禁", "float_ratio_pct": _clean_float(r[1], 2)})
            except Exception:
                pass
    return anchors


def get_stock_fundamentals_deep(
    symbol: str,
    *,
    years: int = 5,
    quarters: int = 12,
    as_of_date: str | None = None,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only deep valuation bands + 8-12Q financial trends + revenue structure (0 LLM)."""
    code6, instrument_id, ts_code = _normalize_symbol_ids(symbol)
    clamped_years = max(1, min(10, int(years)))
    clamped_quarters = max(4, min(20, int(quarters)))
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    as_of = _norm_date(as_of_date) if as_of_date else None

    dcon = duckdb.connect(":memory:")
    try:
        val_series, val_sources = _load_valuation_series(
            code6=code6,
            instrument_id=instrument_id,
            ts_code=ts_code,
            years=clamped_years,
            as_of=as_of,
            qdc_root=root,
            market_db_path=Path(market_db_path) if market_db_path else None,
            dcon=dcon,
        )
        pe_band = _compute_metric_band(val_series, "pe_ttm")
        pb_band = _compute_metric_band(val_series, "pb")
        ps_band = _compute_metric_band(val_series, "ps_ttm")

        fin_trends, earnings_anchors, fin_sources = _load_financial_trends(
            code6=code6,
            ts_code=ts_code,
            quarters=clamped_quarters,
            as_of=as_of,
            qdc_root=root,
            dcon=dcon,
        )
        rev_struct, rev_sources = _load_revenue_structure(
            code6=code6,
            ts_code=ts_code,
            qdc_root=root,
            dcon=dcon,
        )
        unlock_anchors = _load_unlock_anchors(
            code6=code6,
            ts_code=ts_code,
            qdc_root=root,
            dcon=dcon,
        )
    finally:
        dcon.close()

    # Build concise one-line valuation summary for top strip
    summary_parts: list[str] = []
    if pe_band["current"] is not None:
        if pe_band["current_percentile"] is not None:
            summary_parts.append(
                f"PE-TTM {pe_band['current']:.1f}x · 近{clamped_years}年 {pe_band['current_percentile']:.0f}% 分位 · {pe_band['zone_label']}"
            )
        else:
            summary_parts.append(f"PE-TTM {pe_band['current']:.1f}x")
    if pb_band["current"] is not None and pb_band["current_percentile"] is not None:
        summary_parts.append(f"PB {pb_band['current']:.2f}x ({pb_band['current_percentile']:.0f}%分位)")

    all_sources = list(dict.fromkeys(val_sources + fin_sources + rev_sources))

    # Derive 0-LLM anomaly/divergence signals from valuation, financials & upcoming 30D unlocks
    latest_fin = fin_trends[-1] if fin_trends else {}
    anchor_dt_str = val_series[-1]["trade_day"] if val_series else (as_of or datetime.now(timezone.utc).date().isoformat())
    anchor_dt = date.fromisoformat(anchor_dt_str)
    d30_str = (anchor_dt + timedelta(days=30)).isoformat()
    unlock_30d_ratio = sum(
        float(u["float_ratio_pct"])
        for u in unlock_anchors
        if u.get("date") and anchor_dt_str <= str(u["date"]) <= d30_str and u.get("float_ratio_pct") is not None
    )
    pct_5d_val = None
    pct_20d_val = None
    if len(val_series) >= 6 and val_series[-1].get("close") and val_series[-6].get("close"):
        pct_5d_val = ((val_series[-1]["close"] / val_series[-6]["close"]) - 1.0) * 100.0
    if len(val_series) >= 21 and val_series[-1].get("close") and val_series[-21].get("close"):
        pct_20d_val = ((val_series[-1]["close"] / val_series[-21]["close"]) - 1.0) * 100.0

    anomaly_signals = evaluate_stock_anomaly_signals(
        {
            "pct_5d": pct_5d_val,
            "pct_20d": pct_20d_val,
            "pe_3y_percentile": pe_band.get("current_percentile"),
            "revenue_yoy_pct": latest_fin.get("q_revenue_yoy_pct") or latest_fin.get("cum_revenue_yoy_pct"),
            "netprofit_yoy_pct": latest_fin.get("q_deducted_netprofit_yoy_pct") or latest_fin.get("cum_parent_netprofit_yoy_pct"),
            "unlock_ratio_30d_pct": unlock_30d_ratio if unlock_30d_ratio > 0 else None,
        }
    )

    return {
        "symbol": instrument_id,
        "code6": code6,
        "ts_code": ts_code,
        "years": clamped_years,
        "quarters": clamped_quarters,
        "as_of_date": val_series[-1]["trade_day"] if val_series else as_of,
        "anomaly_signals": anomaly_signals,
        "valuation": {
            "summary_text": " ｜ ".join(summary_parts) if summary_parts else "暂无有效历史估值分位数据",
            "point_count": len(val_series),
            "start_date": val_series[0]["trade_day"] if val_series else None,
            "end_date": val_series[-1]["trade_day"] if val_series else None,
            "bands": {
                "pe_ttm": pe_band,
                "pb": pb_band,
                "ps_ttm": ps_band,
            },
            "series": val_series,
        },
        "financial_trends": {
            "available": len(fin_trends) > 0,
            "count": len(fin_trends),
            "periods": fin_trends,
        },
        "revenue_structure": rev_struct,
        "kline_anchors": {
            "earnings": earnings_anchors,
            "unlocks": unlock_anchors,
        },
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
            "time_mode": "adr01_notice_date_and_current_valuation",
            "missing_policy": "adr02_null_no_zero_fill",
            "sources": all_sources,
        },
    }
