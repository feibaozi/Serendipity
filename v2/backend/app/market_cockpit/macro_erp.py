"""Macro Equity-Bond ERP & Cross-Market Rate/Inflation/Policy Panel (Package E1 · Module A).

Glass-Box Constitution:
- Zero black-box scoring or buy/sell signals.
- Computes objective observable values, historical 5Y/10Y percentiles, 4-dimensional
  rate/inflation spreads, and exact formula substitutions with full QDC data lineage.
- Strictly read-only against `D:\\数据\\QDCData`; persists derived daily panel only in
  `market_cockpit.sqlite` (`market_macro_erp_panel`).
- ADR-02 compliant: missing valuation/rate series degrade transparently to NULL (never 0-filled).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import math
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any

import duckdb

from app.market_cockpit.store import connect_cockpit_ro, default_cockpit_db_path

CN_GOV_CURVE = "中债国债收益率曲线"
CN_AAA_CURVE = "中债中短期票据收益率曲线(AAA)"
MIN_HS300_MEMBERS = 50
CROSS_CALENDAR_FFILL_MAX_DAYS = 7


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _parquet_files(source_root: Path, dataset: str, since_date: str | None = None) -> list[str]:
    ds_dir = source_root / dataset
    if not ds_dir.exists():
        return []
    files = sorted(ds_dir.rglob("*.parquet"))
    if not files:
        return []
    if not since_date:
        return [f.as_posix() for f in files]
    since_year = int(since_date[:4])
    since_ym = since_date[:7]
    selected: list[str] = []
    for f in files:
        stem = f.stem
        if stem == "all" or not stem[:4].isdigit():
            selected.append(f.as_posix())
            continue
        if len(stem) == 4 and stem.isdigit():
            if int(stem) >= since_year:
                selected.append(f.as_posix())
        elif len(stem) == 7 and stem[4] == "-":
            if stem >= since_ym:
                selected.append(f.as_posix())
        elif len(stem) >= 10:
            if stem[:10] >= since_date:
                selected.append(f.as_posix())
        else:
            selected.append(f.as_posix())
    return selected


def _fingerprint(paths: list[str]) -> str:
    h = hashlib.sha256()
    for p in paths:
        st = Path(p).stat()
        h.update(f"{Path(p).name}:{st.st_size}:{int(st.st_mtime)}|".encode("utf-8"))
    return h.hexdigest()[:16]


def _lookup_with_calendar_ffill(
    sorted_days: list[str],
    values_by_day: dict[str, float],
    target_day: str,
    max_gap_days: int = CROSS_CALENDAR_FFILL_MAX_DAYS,
) -> float | None:
    """Exact match on target_day, or latest prior observation within `max_gap_days` calendar days."""
    if target_day in values_by_day:
        return values_by_day[target_day]
    if not sorted_days:
        return None
    # Binary search for rightmost day < target_day
    lo, hi = 0, len(sorted_days) - 1
    idx = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if sorted_days[mid] <= target_day:
            idx = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if idx < 0:
        return None
    prev_day = sorted_days[idx]
    try:
        gap = (date.fromisoformat(target_day) - date.fromisoformat(prev_day)).days
    except ValueError:
        return None
    if 0 <= gap <= max_gap_days:
        return values_by_day[prev_day]
    return None


def _rolling_percentile_rank(values: list[float | None], idx: int, window: int) -> float | None:
    cur = values[idx]
    if cur is None:
        return None
    start = max(0, idx - window + 1)
    sample = [v for v in values[start : idx + 1] if v is not None]
    if len(sample) < 20:
        return None
    le_cnt = sum(1 for v in sample if v <= cur)
    return round(le_cnt / len(sample) * 100.0, 2)


def _rolling_mean(values: list[int | None], idx: int, window: int = 20) -> float | None:
    start = max(0, idx - window + 1)
    sample = [float(v) for v in values[start : idx + 1] if v is not None]
    if not sample:
        return None
    return round(sum(sample) / len(sample), 2)


def _quantile(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 4)
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(sorted_vals[lo], 4)
    frac = pos - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


def sync_macro_erp_panel(
    con: duckdb.DuckDBPyConnection,
    conn: sqlite3.Connection,
    qdc_root: Path,
    since_date: str,
) -> dict[str, Any]:
    """Incrementally build/refresh `market_macro_erp_panel` from read-only QDCData."""
    t0 = perf_counter()

    bond_files = _parquet_files(qdc_root, "cn_rate_cn/bond_yield")
    us_nom_files = _parquet_files(qdc_root, "cn_rate_cn/us_treasury_yield")
    us_real_files = _parquet_files(qdc_root, "cn_rate_cn/us_real_yield")
    fx_files = _parquet_files(qdc_root, "cn_fx_1d", since_date)
    val_files = _parquet_files(qdc_root, "cn_valuation_1d", since_date)
    cons_files = _parquet_files(qdc_root, "cn_index_cons")
    policy_files = _parquet_files(qdc_root, "imai_macro/market_policy_climate_daily")

    all_files = bond_files + us_nom_files + us_real_files + fx_files + val_files + cons_files + policy_files
    if not all_files:
        return {"status": "empty", "rows_updated": 0, "elapsed_seconds": 0.0}

    fp = _fingerprint(all_files)

    # 1. CN bond yields (1Y gov, 10Y gov, 10Y AAA MTN)
    cn_10y: dict[str, float] = {}
    cn_1y: dict[str, float] = {}
    cn_aaa_10y: dict[str, float] = {}
    if bond_files:
        rows = con.execute(
            """
            SELECT
                CAST(date AS VARCHAR) AS td,
                curve,
                tenor,
                AVG(CAST(yield AS DOUBLE)) AS y
            FROM read_parquet($files, union_by_name=true)
            WHERE CAST(date AS VARCHAR) >= $since
              AND (
                  (curve = $gov AND tenor IN ('1年', '10年'))
                  OR (curve = $aaa AND tenor = '10年')
              )
            GROUP BY 1, 2, 3
            """,
            {"files": bond_files, "since": since_date, "gov": CN_GOV_CURVE, "aaa": CN_AAA_CURVE},
        ).fetchall()
        for td, curve, tenor, y in rows:
            if y is None or not math.isfinite(float(y)):
                continue
            d = str(td)[:10]
            if curve == CN_GOV_CURVE and tenor == "10年":
                cn_10y[d] = float(y)
            elif curve == CN_GOV_CURVE and tenor == "1年":
                cn_1y[d] = float(y)
            elif curve == CN_AAA_CURVE and tenor == "10年":
                cn_aaa_10y[d] = float(y)

    # 2. US 10Y nominal & 10Y TIPS real yield
    us_10y: dict[str, float] = {}
    if us_nom_files:
        rows = con.execute(
            """
            SELECT CAST(date AS VARCHAR) AS td, AVG(CAST(yield AS DOUBLE)) AS y
            FROM read_parquet($files, union_by_name=true)
            WHERE tenor = '10年'
            GROUP BY 1
            """,
            {"files": us_nom_files},
        ).fetchall()
        for td, y in rows:
            if y is not None and math.isfinite(float(y)):
                us_10y[str(td)[:10]] = float(y)

    us_real_10y: dict[str, float] = {}
    if us_real_files:
        rows = con.execute(
            """
            SELECT CAST(date AS VARCHAR) AS td, AVG(CAST(yield AS DOUBLE)) AS y
            FROM read_parquet($files, union_by_name=true)
            WHERE tenor = '10Y'
            GROUP BY 1
            """,
            {"files": us_real_files},
        ).fetchall()
        for td, y in rows:
            if y is not None and math.isfinite(float(y)):
                us_real_10y[str(td)[:10]] = float(y)

    # 3. USDCNH close
    usdcnh: dict[str, float] = {}
    if fx_files:
        rows = con.execute(
            """
            SELECT CAST(date AS VARCHAR) AS td, AVG(CAST(close AS DOUBLE)) AS c
            FROM read_parquet($files, union_by_name=true)
            WHERE symbol = 'USDCNH'
            GROUP BY 1
            """,
            {"files": fx_files},
        ).fetchall()
        for td, c in rows:
            if c is not None and math.isfinite(float(c)):
                usdcnh[str(td)[:10]] = float(c)

    # 4. HS300 valuation (market-cap weighted aggregate PE_TTM & DV_TTM, with transparent all-A median fallback)
    val_by_day: dict[str, tuple[float | None, float | None, int, str]] = {}
    if val_files:
        # All-A median fallback per day
        fallback_rows = con.execute(
            """
            SELECT
                substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                MEDIAN(CASE WHEN pe_ttm > 0 AND pe_ttm < 500 THEN CAST(pe_ttm AS DOUBLE) ELSE NULL END) AS med_pe,
                MEDIAN(CASE WHEN dividend_yield_ttm >= 0 AND dividend_yield_ttm < 30 THEN CAST(dividend_yield_ttm AS DOUBLE) ELSE NULL END) AS med_dv,
                COUNT(*) AS cnt
            FROM read_parquet($files, union_by_name=true)
            WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            GROUP BY 1
            """,
            {"files": val_files, "since": since_date},
        ).fetchall()
        fallback_map: dict[str, tuple[float | None, float | None, int]] = {
            str(r[0]): (
                _clean_float(r[1], 4),
                _clean_float(r[2], 4),
                int(r[3] or 0),
            )
            for r in fallback_rows
        }

        hs300_map: dict[str, tuple[float | None, float | None, int]] = {}
        if cons_files:
            # Join each valuation day with the latest HS300 constituent snapshot <= valuation day
            hs300_rows = con.execute(
                """
                WITH cons_dates AS (
                    SELECT DISTINCT CAST(trade_date AS DATE) AS cdate
                    FROM read_parquet($cons_files, union_by_name=true)
                    WHERE index_code = '000300'
                ),
                val_raw AS (
                    SELECT
                        CAST(substr(CAST(trade_date AS VARCHAR), 1, 10) AS DATE) AS vdate,
                        substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                        substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                        CAST(market_cap AS DOUBLE) AS mcap,
                        CAST(pe_ttm AS DOUBLE) AS pe_ttm,
                        CAST(dividend_yield_ttm AS DOUBLE) AS dv_ttm
                    FROM read_parquet($val_files, union_by_name=true)
                    WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) >= $since
                ),
                day_map AS (
                    SELECT
                        v.vdate,
                        v.td,
                        (SELECT MAX(cd.cdate) FROM cons_dates cd WHERE cd.cdate <= v.vdate) AS snap_date
                    FROM (SELECT DISTINCT vdate, td FROM val_raw) v
                ),
                hs300_cons AS (
                    SELECT
                        CAST(trade_date AS DATE) AS cdate,
                        substr(CAST(component_code AS VARCHAR), 1, 6) AS code6
                    FROM read_parquet($cons_files, union_by_name=true)
                    WHERE index_code = '000300'
                )
                SELECT
                    dm.td,
                    CASE
                        WHEN SUM(CASE WHEN v.mcap > 0 AND v.pe_ttm > 0 THEN v.mcap / v.pe_ttm ELSE 0 END) > 0
                        THEN SUM(CASE WHEN v.mcap > 0 AND v.pe_ttm > 0 THEN v.mcap ELSE 0 END)
                             / SUM(CASE WHEN v.mcap > 0 AND v.pe_ttm > 0 THEN v.mcap / v.pe_ttm ELSE 0 END)
                        ELSE NULL
                    END AS agg_pe,
                    CASE
                        WHEN SUM(CASE WHEN v.mcap > 0 AND v.dv_ttm >= 0 AND v.dv_ttm < 30 THEN v.mcap ELSE 0 END) > 0
                        THEN SUM(CASE WHEN v.mcap > 0 AND v.dv_ttm >= 0 AND v.dv_ttm < 30 THEN v.mcap * v.dv_ttm ELSE 0 END)
                             / SUM(CASE WHEN v.mcap > 0 AND v.dv_ttm >= 0 AND v.dv_ttm < 30 THEN v.mcap ELSE 0 END)
                        ELSE NULL
                    END AS agg_dv,
                    COUNT(DISTINCT CASE WHEN v.mcap > 0 AND v.pe_ttm > 0 THEN v.code6 ELSE NULL END) AS member_cnt
                FROM val_raw v
                INNER JOIN day_map dm ON v.vdate = dm.vdate
                INNER JOIN hs300_cons c ON c.cdate = dm.snap_date AND c.code6 = v.code6
                GROUP BY 1
                """,
                {"val_files": val_files, "cons_files": cons_files, "since": since_date},
            ).fetchall()
            for r in hs300_rows:
                hs300_map[str(r[0])] = (
                    _clean_float(r[1], 4),
                    _clean_float(r[2], 4),
                    int(r[3] or 0),
                )

        for td in sorted(set(fallback_map.keys()) | set(hs300_map.keys())):
            hs = hs300_map.get(td)
            if hs is not None and hs[0] is not None and hs[2] >= MIN_HS300_MEMBERS:
                val_by_day[td] = (hs[0], hs[1], hs[2], "hs300_mcap_weighted")
            else:
                fb = fallback_map.get(td)
                if fb is not None and fb[0] is not None:
                    val_by_day[td] = (fb[0], fb[1], fb[2], "all_a_median_fallback")

    # 5. Policy climate daily
    policy_by_day: dict[str, tuple[int, int, int, int]] = {}
    if policy_files:
        rows = con.execute(
            """
            SELECT
                substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                CAST(policy_total AS BIGINT),
                CAST(monetary_cnt AS BIGINT),
                CAST(regulation_cnt AS BIGINT),
                CAST(enforcement_cnt AS BIGINT)
            FROM read_parquet($files, union_by_name=true)
            WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) >= $since
            """,
            {"files": policy_files, "since": since_date},
        ).fetchall()
        for r in rows:
            policy_by_day[str(r[0])] = (
                int(r[1] or 0),
                int(r[2] or 0),
                int(r[3] or 0),
                int(r[4] or 0),
            )

    # Assemble union of China trading/rate days >= since_date
    all_days = sorted(
        d
        for d in (set(cn_10y.keys()) | set(val_by_day.keys()) | set(policy_by_day.keys()))
        if d >= since_date
    )
    if not all_days:
        return {"status": "empty", "rows_updated": 0, "elapsed_seconds": round(perf_counter() - t0, 3)}

    us_10y_days = sorted(us_10y.keys())
    us_real_days = sorted(us_real_10y.keys())
    usdcnh_days = sorted(usdcnh.keys())

    payload: list[tuple[Any, ...]] = []
    for td in all_days:
        v_tuple = val_by_day.get(td)
        pe = v_tuple[0] if v_tuple else None
        dv = v_tuple[1] if v_tuple else None
        mcnt = v_tuple[2] if v_tuple else None
        psrc = v_tuple[3] if v_tuple else None

        ey = _clean_float(100.0 / pe, 4) if (pe is not None and pe > 0) else None
        c10 = _clean_float(cn_10y.get(td), 4)
        c1 = _clean_float(cn_1y.get(td), 4)
        caaa = _clean_float(cn_aaa_10y.get(td), 4)

        erp = _clean_float(ey - c10, 4) if (ey is not None and c10 is not None) else None
        div_sp = _clean_float(dv - c10, 4) if (dv is not None and c10 is not None) else None
        term_bp = _clean_float((c10 - c1) * 100.0, 2) if (c10 is not None and c1 is not None) else None
        credit_bp = _clean_float((caaa - c10) * 100.0, 2) if (caaa is not None and c10 is not None) else None

        u10 = _clean_float(_lookup_with_calendar_ffill(us_10y_days, us_10y, td), 4)
        ureal = _clean_float(_lookup_with_calendar_ffill(us_real_days, us_real_10y, td), 4)
        ube = _clean_float(u10 - ureal, 4) if (u10 is not None and ureal is not None) else None
        cn_us_bp = _clean_float((c10 - u10) * 100.0, 2) if (c10 is not None and u10 is not None) else None
        fx_val = _clean_float(_lookup_with_calendar_ffill(usdcnh_days, usdcnh, td), 4)

        pol = policy_by_day.get(td)
        p_tot = pol[0] if pol else None
        p_mon = pol[1] if pol else None
        p_reg = pol[2] if pol else None
        p_enf = pol[3] if pol else None

        payload.append(
            (
                td,
                pe,
                ey,
                dv,
                mcnt,
                psrc,
                c10,
                c1,
                caaa,
                erp,
                div_sp,
                term_bp,
                credit_bp,
                u10,
                ureal,
                ube,
                cn_us_bp,
                fx_val,
                p_tot,
                p_mon,
                p_reg,
                p_enf,
            )
        )

    conn.executemany(
        """
        INSERT INTO market_macro_erp_panel (
            trade_day, hs300_pe_ttm, hs300_earnings_yield_pct, hs300_dv_ttm,
            hs300_member_count, pe_source,
            cn_10y_yield, cn_1y_yield, cn_aaa_10y_yield,
            erp_pct, div_spread_pct, cn_term_spread_bp, cn_credit_spread_bp,
            us_10y_yield, us_10y_real_yield, us_breakeven_10y, cn_us_10y_spread_bp,
            usdcnh_close,
            policy_total, monetary_cnt, regulation_cnt, enforcement_cnt
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(trade_day) DO UPDATE SET
            hs300_pe_ttm = excluded.hs300_pe_ttm,
            hs300_earnings_yield_pct = excluded.hs300_earnings_yield_pct,
            hs300_dv_ttm = excluded.hs300_dv_ttm,
            hs300_member_count = excluded.hs300_member_count,
            pe_source = excluded.pe_source,
            cn_10y_yield = excluded.cn_10y_yield,
            cn_1y_yield = excluded.cn_1y_yield,
            cn_aaa_10y_yield = excluded.cn_aaa_10y_yield,
            erp_pct = excluded.erp_pct,
            div_spread_pct = excluded.div_spread_pct,
            cn_term_spread_bp = excluded.cn_term_spread_bp,
            cn_credit_spread_bp = excluded.cn_credit_spread_bp,
            us_10y_yield = excluded.us_10y_yield,
            us_10y_real_yield = excluded.us_10y_real_yield,
            us_breakeven_10y = excluded.us_breakeven_10y,
            cn_us_10y_spread_bp = excluded.cn_us_10y_spread_bp,
            usdcnh_close = excluded.usdcnh_close,
            policy_total = excluded.policy_total,
            monetary_cnt = excluded.monetary_cnt,
            regulation_cnt = excluded.regulation_cnt,
            enforcement_cnt = excluded.enforcement_cnt
        """,
        payload,
    )

    # Recompute rolling 5Y/10Y ERP percentile ranks and 20D policy climate moving averages
    all_rows = conn.execute(
        """
        SELECT trade_day, erp_pct, policy_total, monetary_cnt, regulation_cnt
        FROM market_macro_erp_panel
        ORDER BY trade_day ASC
        """
    ).fetchall()
    erps = [float(r["erp_pct"]) if r["erp_pct"] is not None else None for r in all_rows]
    p_tots = [int(r["policy_total"]) if r["policy_total"] is not None else None for r in all_rows]
    p_mons = [int(r["monetary_cnt"]) if r["monetary_cnt"] is not None else None for r in all_rows]
    p_regs = [int(r["regulation_cnt"]) if r["regulation_cnt"] is not None else None for r in all_rows]

    roll_updates: list[tuple[Any, ...]] = []
    for idx, r in enumerate(all_rows):
        roll_updates.append(
            (
                _rolling_percentile_rank(erps, idx, 1250),
                _rolling_percentile_rank(erps, idx, 2500),
                _rolling_mean(p_tots, idx, 20),
                _rolling_mean(p_mons, idx, 20),
                _rolling_mean(p_regs, idx, 20),
                str(r["trade_day"]),
            )
        )

    conn.executemany(
        """
        UPDATE market_macro_erp_panel
        SET erp_pct_rank_5y = ?,
            erp_pct_rank_10y = ?,
            policy_total_20d_ma = ?,
            monetary_cnt_20d_ma = ?,
            regulation_cnt_20d_ma = ?
        WHERE trade_day = ?
        """,
        roll_updates,
    )

    # Update sync watermark
    stat = conn.execute(
        "SELECT MIN(trade_day), MAX(trade_day), COUNT(*) FROM market_macro_erp_panel"
    ).fetchone()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO cockpit_sync_watermark (dataset, first_trade_day, last_trade_day, row_count, source_fingerprint, synced_at_utc)
        VALUES ('market_macro_erp_panel', ?, ?, ?, ?, ?)
        ON CONFLICT(dataset) DO UPDATE SET
            first_trade_day = excluded.first_trade_day,
            last_trade_day = excluded.last_trade_day,
            row_count = excluded.row_count,
            source_fingerprint = excluded.source_fingerprint,
            synced_at_utc = excluded.synced_at_utc
        """,
        (stat[0], stat[1], int(stat[2] or 0), fp, now_iso),
    )
    conn.commit()
    return {
        "status": "succeeded",
        "rows_updated": len(payload),
        "first_trade_day": stat[0],
        "last_trade_day": stat[1],
        "row_count": int(stat[2] or 0),
        "elapsed_seconds": round(perf_counter() - t0, 3),
    }


def _fmt_num(val: float | None, suffix: str = "", digits: int = 2) -> str:
    if val is None:
        return "缺失(NULL)"
    return f"{val:.{digits}f}{suffix}"


def _build_glassbox_substitution(latest: dict[str, Any]) -> dict[str, Any]:
    pe = latest.get("hs300_pe_ttm")
    ey = latest.get("hs300_earnings_yield_pct")
    dv = latest.get("hs300_dv_ttm")
    c10 = latest.get("cn_10y_yield")
    c1 = latest.get("cn_1y_yield")
    caaa = latest.get("cn_aaa_10y_yield")
    erp = latest.get("erp_pct")
    div_sp = latest.get("div_spread_pct")
    term_bp = latest.get("cn_term_spread_bp")
    cred_bp = latest.get("cn_credit_spread_bp")
    u10 = latest.get("us_10y_yield")
    ureal = latest.get("us_10y_real_yield")
    ube = latest.get("us_breakeven_10y")
    cn_us_bp = latest.get("cn_us_10y_spread_bp")

    formula = (
        "ERP = (100 / 沪深300 PE_TTM) - 中债10Y；"
        "股息-国债利差 = 沪深300 DV_TTM - 中债10Y；"
        "期限利差 = (中债10Y - 中债1Y)×100bp；"
        "AAA信用利差 = (AAA中票10Y - 中债10Y)×100bp；"
        "中美10Y利差 = (中债10Y - 美债10Y)×100bp；"
        "美债10Y盈亏平衡通胀 = 美债10Y名义 - 美债10Y TIPS实际"
    )
    substitution = (
        f"ERP = (100 / {_fmt_num(pe, 'x')}) - {_fmt_num(c10, '%')} "
        f"= {_fmt_num(ey, '%')} - {_fmt_num(c10, '%')} = {_fmt_num(erp, '%')}；"
        f"股息利差 = {_fmt_num(dv, '%')} - {_fmt_num(c10, '%')} = {_fmt_num(div_sp, '%')}；"
        f"期限利差 = ({_fmt_num(c10, '%')} - {_fmt_num(c1, '%')})×100 = {_fmt_num(term_bp, 'bp', 1)}；"
        f"信用利差 = ({_fmt_num(caaa, '%')} - {_fmt_num(c10, '%')})×100 = {_fmt_num(cred_bp, 'bp', 1)}；"
        f"中美利差 = ({_fmt_num(c10, '%')} - {_fmt_num(u10, '%')})×100 = {_fmt_num(cn_us_bp, 'bp', 1)}；"
        f"美债盈亏平衡通胀 = {_fmt_num(u10, '%')} - {_fmt_num(ureal, '%')} = {_fmt_num(ube, '%')}"
    )

    pe_source = latest.get("pe_source") or "unknown"
    pe_source_label = (
        f"沪深300成分市值加权汇总（覆盖 {latest.get('hs300_member_count') or '--'} 只成分股）"
        if pe_source == "hs300_mcap_weighted"
        else f"全A中位数透明降级（ADR-02 成分缺失降级，不补零，样本 {latest.get('hs300_member_count') or '--'} 只）"
    )

    spreads = [
        {
            "key": "cn_term_spread_bp",
            "label": "中债期限利差 (10Y - 1Y)",
            "value": term_bp,
            "unit": "bp",
            "components": f"10Y {_fmt_num(c10, '%')} / 1Y {_fmt_num(c1, '%')}",
        },
        {
            "key": "cn_credit_spread_bp",
            "label": "AAA 信用利差 (AAA中票10Y - 国债10Y)",
            "value": cred_bp,
            "unit": "bp",
            "components": f"AAA10Y {_fmt_num(caaa, '%')} / 国债10Y {_fmt_num(c10, '%')}",
        },
        {
            "key": "cn_us_10y_spread_bp",
            "label": "中美 10Y 国债利差 (CN10Y - US10Y)",
            "value": cn_us_bp,
            "unit": "bp",
            "components": f"CN10Y {_fmt_num(c10, '%')} / US10Y {_fmt_num(u10, '%')}",
        },
        {
            "key": "us_breakeven_10y",
            "label": "美债 10Y 盈亏平衡通胀 (名义 - TIPS)",
            "value": ube,
            "unit": "%",
            "components": f"名义 {_fmt_num(u10, '%')} / TIPS {_fmt_num(ureal, '%')}",
        },
    ]

    return {
        "formula": formula,
        "substitution": substitution,
        "spreads": spreads,
        "lineage": {
            "datasets": [
                "cn_rate_cn/bond_yield",
                "cn_rate_cn/us_treasury_yield",
                "cn_rate_cn/us_real_yield",
                "cn_fx_1d",
                "cn_valuation_1d × cn_index_cons",
                "imai_macro/market_policy_climate_daily",
            ],
            "as_of_date": latest.get("trade_day"),
            "pe_source": pe_source,
            "pe_source_label": pe_source_label,
            "availability_note": "盘后日频同步；美债/离岸汇率遇中美节假日错位时最多沿用 7 个自然日内最近观测值，严禁补零。",
            "limitations": [
                "仅输出客观股债估值/利差/政策频次与历史分位，不输出任何黑箱综合评分或买卖建议。",
                "ERP 依赖历史滚动分位（5Y=1250 交易日 / 10Y=2500 交易日），样本不足 20 日时分位显示 NULL。",
            ],
        },
    }


def get_macro_erp_panel(
    *,
    trade_date: str | None = None,
    limit: int = 250,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Read-only query for Macro ERP time series, percentile bands, and Glass-Box breakdown."""
    cpath = (db_path or default_cockpit_db_path()).resolve()
    if not cpath.exists():
        return {
            "status": "empty",
            "reason": "market_cockpit_db_missing",
            "latest": None,
            "series": [],
            "percentile_bands": {"p20": None, "p50": None, "p80": None, "sample_days": 0},
            "glassbox": None,
            "writes_performed": False,
            "llm_calls": 0,
        }

    conn = connect_cockpit_ro(cpath)
    try:
        tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_macro_erp_panel'"
        ).fetchone()
        if tbl is None:
            return {
                "status": "empty",
                "reason": "macro_erp_table_not_synced",
                "latest": None,
                "series": [],
                "percentile_bands": {"p20": None, "p50": None, "p80": None, "sample_days": 0},
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        target_day = str(trade_date).strip()[:10] if trade_date and str(trade_date).strip() else None
        if target_day:
            date.fromisoformat(target_day)
            rows = conn.execute(
                """
                SELECT *
                FROM market_macro_erp_panel
                WHERE trade_day <= ?
                ORDER BY trade_day DESC
                LIMIT ?
                """,
                (target_day, int(limit)),
            ).fetchall()
            hist_erps = conn.execute(
                """
                SELECT erp_pct
                FROM (
                    SELECT erp_pct FROM market_macro_erp_panel
                    WHERE trade_day <= ? AND erp_pct IS NOT NULL
                    ORDER BY trade_day DESC
                    LIMIT 2500
                )
                """,
                (target_day,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT *
                FROM market_macro_erp_panel
                ORDER BY trade_day DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            hist_erps = conn.execute(
                """
                SELECT erp_pct
                FROM (
                    SELECT erp_pct FROM market_macro_erp_panel
                    WHERE erp_pct IS NOT NULL
                    ORDER BY trade_day DESC
                    LIMIT 2500
                )
                """
            ).fetchall()

        if not rows:
            return {
                "status": "empty",
                "reason": "no_rows_for_date",
                "latest": None,
                "series": [],
                "percentile_bands": {"p20": None, "p50": None, "p80": None, "sample_days": 0},
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        series = [dict(r) for r in reversed(rows)]
        latest = series[-1]
        sorted_erps = sorted(float(r[0]) for r in hist_erps if r[0] is not None)
        bands = {
            "p20": _quantile(sorted_erps, 0.20),
            "p50": _quantile(sorted_erps, 0.50),
            "p80": _quantile(sorted_erps, 0.80),
            "sample_days": len(sorted_erps),
        }
        return {
            "status": "ready",
            "trade_date": latest["trade_day"],
            "latest": latest,
            "series": series,
            "percentile_bands": bands,
            "glassbox": _build_glassbox_substitution(latest),
            "writes_performed": False,
            "llm_calls": 0,
        }
    finally:
        conn.close()
