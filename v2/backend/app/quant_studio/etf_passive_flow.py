"""ETF Daily PCF Penetration Passive Capital Flow Engine (Package E3 · Module B).

Glass-Box Algorithm (verified against QDCData 510300 & cn_etf_pcf):
1. Exclude ETF share split/merge dates from `cn_etf_adj/split_events` so splits are never
   miscounted as huge net creations.
2. Compute daily ETF Creation Unit delta:
   ΔCU_{e,t} = (Shares_{e,t} - Shares_{e,t-1}) / creation_redemption_unit_{e,t}
   (both `imai_etf.shares` and `cn_etf_pcf.creation_redemption_unit` are in 1-share units).
3. Penetrate each ETF's PCF basket excluding must-cash-substitution (`substitution_flag = '2'`):
   ΔQ_{e->i,t} = ΔCU_{e,t} × quantity_{e,i,t}
   est_flow_yuan_{e->i,t} = ΔQ_{e->i,t} × close_{i,t}
4. Aggregate per A-share stock into `passive_flow_yuan`, `broad_etf_flow_yuan`,
   `sector_etf_flow_yuan`, `passive_turnover_ratio`, `passive_float_ratio`, and causal
   5D/20D rolling sums.

Invariants:
- Strictly read-only on `D:\\数据\\QDCData` and `qdc_market.sqlite`.
- Materializes yearly Parquet partitions ONLY into `quant_lake/etf_passive_flow/YYYY.parquet`.
- ADR-02 compliant: zero-filling missing denominators is prohibited.
- `llm_calls=0`.
"""
from __future__ import annotations

from datetime import date, timedelta
import math
from pathlib import Path
import re
import sqlite3
from time import perf_counter
from typing import Any

import duckdb
import polars as pl

from app.db.connection import get_market_db_path
from app.market_cockpit.sync import _classify_etf_category
from app.platform_data.market_store import connect_ro
from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config

_CODE6_RE = re.compile(r"(\d{6})")
_CORE_BROAD_ETF_CODES: frozenset[str] = frozenset(
    {"510300", "510310", "510330", "159919", "510050", "510500", "512100", "588000", "159915", "510180"}
)


def _etf_bucket(etf_code: str, name: str | None) -> str:
    if etf_code in _CORE_BROAD_ETF_CODES:
        return "broad"
    cat = _classify_etf_category(name)
    if cat == "broad":
        return "broad"
    n = str(name or "").upper()
    if any(k in n for k in ("300ETF", "50ETF", "500ETF", "1000ETF", "2000ETF", "180ETF", "A500", "A50ETF")):
        return "broad"
    return cat


def _clean_float(val: Any, digits: int = 4) -> float | None:
    if val is None:
        return None
    f = float(val)
    if not math.isfinite(f):
        return None
    return round(f, digits)


def _normalize_code6(raw: str) -> str:
    m = _CODE6_RE.search(str(raw or "").strip().upper())
    if not m:
        raise ValueError(f"Invalid A-share symbol: {raw!r}")
    return m.group(1)


def _code6_to_symbol(code6: str) -> str:
    if code6.startswith(("6", "9")):
        return f"{code6}.XSHG"
    if code6.startswith(("4", "8")):
        return f"{code6}.XBSE"
    return f"{code6}.XSHE"


def _parquet_files(qdc_root: Path, dataset: str, years: set[int] | None = None) -> list[str]:
    ds_dir = qdc_root / dataset
    if not ds_dir.exists():
        return []
    out: list[str] = []
    for p in sorted(ds_dir.rglob("*.parquet")):
        if years is None:
            out.append(p.as_posix())
            continue
        stem = p.stem
        if stem == "all" or not stem[:4].isdigit():
            out.append(p.as_posix())
        elif int(stem[:4]) in years:
            out.append(p.as_posix())
    return out


def _load_split_exclusion_pairs(con: duckdb.DuckDBPyConnection, qdc_root: Path) -> set[tuple[str, str]]:
    """Return set of (etf_code6, trade_day_iso) that must be excluded due to ETF splits/merges."""
    files = _parquet_files(qdc_root, "cn_etf_adj/split_events")
    if not files:
        return set()
    rows = con.execute(
        """
        SELECT
            substr(CAST(code AS VARCHAR), 1, 6) AS code6,
            CAST(ex_date AS VARCHAR) AS ex_d,
            CAST(shares_date AS VARCHAR) AS sh_d
        FROM read_parquet($files, union_by_name=true)
        """,
        {"files": files},
    ).fetchall()
    excluded: set[tuple[str, str]] = set()
    for code6, ex_d, sh_d in rows:
        c6 = str(code6 or "").strip()
        if not c6:
            continue
        for raw_d in (ex_d, sh_d):
            if raw_d:
                ds = str(raw_d)[:10]
                excluded.add((c6, ds))
    return excluded


def _resolve_latest_common_etf_day(
    con: duckdb.DuckDBPyConnection,
    qdc_root: Path,
    target_date: str | None = None,
) -> str | None:
    if target_date and str(target_date).strip():
        cleaned = str(target_date).strip()[:10]
        date.fromisoformat(cleaned)
    else:
        cleaned = None

    etf_files = _parquet_files(qdc_root, "imai_etf")
    pcf_files = _parquet_files(qdc_root, "cn_etf_pcf")
    if not etf_files or not pcf_files:
        return cleaned

    # Check latest files first for speed
    etf_recent = etf_files[-3:]
    pcf_recent = pcf_files[-3:]
    if cleaned:
        row = con.execute(
            """
            SELECT MAX(d) FROM (
                SELECT CAST(date AS VARCHAR) AS d FROM read_parquet($ef, union_by_name=true)
                WHERE CAST(date AS VARCHAR) <= $td
                INTERSECT
                SELECT substr(CAST(trade_day AS VARCHAR), 1, 10) AS d FROM read_parquet($pf, union_by_name=true)
                WHERE substr(CAST(trade_day AS VARCHAR), 1, 10) <= $td
            )
            """,
            {"ef": etf_recent, "pf": pcf_recent, "td": cleaned},
        ).fetchone()
        if row and row[0]:
            return str(row[0])[:10]
        # Fallback to full scan if older date requested
        row2 = con.execute(
            """
            SELECT MAX(d) FROM (
                SELECT CAST(date AS VARCHAR) AS d FROM read_parquet($ef, union_by_name=true)
                WHERE CAST(date AS VARCHAR) <= $td
                INTERSECT
                SELECT substr(CAST(trade_day AS VARCHAR), 1, 10) AS d FROM read_parquet($pf, union_by_name=true)
                WHERE substr(CAST(trade_day AS VARCHAR), 1, 10) <= $td
            )
            """,
            {"ef": etf_files, "pf": pcf_files, "td": cleaned},
        ).fetchone()
        return str(row2[0])[:10] if row2 and row2[0] else cleaned

    row = con.execute(
        """
        SELECT MAX(d) FROM (
            SELECT CAST(date AS VARCHAR) AS d FROM read_parquet($ef, union_by_name=true)
            INTERSECT
            SELECT substr(CAST(trade_day AS VARCHAR), 1, 10) AS d FROM read_parquet($pf, union_by_name=true)
        )
        """,
        {"ef": etf_recent, "pf": pcf_recent},
    ).fetchone()
    return str(row[0])[:10] if row and row[0] else None


def build_etf_passive_flow_year(
    year: int,
    *,
    qdc_root: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build and atomically persist `quant_lake/etf_passive_flow/{year}.parquet`."""
    t0 = perf_counter()
    qcfg = get_quant_config()
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    lake = Path(quant_lake_root).resolve() if quant_lake_root else qcfg.quant_lake_root

    needed_years = {year - 1, year}
    pcf_files = _parquet_files(root, "cn_etf_pcf", {year})
    etf_files = _parquet_files(root, "imai_etf", needed_years)
    daily_files = _parquet_files(root, "cn_daily_full", {year})
    val_files = _parquet_files(root, "cn_valuation_1d", {year})

    if not pcf_files or not etf_files or not daily_files:
        return {
            "year": year,
            "status": "skipped",
            "reason": "missing_source_parquets",
            "rows": 0,
            "elapsed_seconds": round(perf_counter() - t0, 3),
        }

    con = duckdb.connect()
    try:
        con.execute("PRAGMA threads=4")
        split_pairs = _load_split_exclusion_pairs(con, root)

        # Register split exclusion table in DuckDB
        if split_pairs:
            split_df = pl.DataFrame(
                {"etf_code": [p[0] for p in split_pairs], "trade_day": [p[1] for p in split_pairs]}
            )
        else:
            split_df = pl.DataFrame(schema={"etf_code": pl.Utf8, "trade_day": pl.Utf8})
        con.register("split_exclusions", split_df.to_arrow())

        # Compute daily ETF share deltas for target year (using year-1 tail for Jan continuity)
        # and classify broad vs sector/other in Python on distinct (code, name)
        etf_names = con.execute(
            """
            SELECT substr(CAST(code AS VARCHAR), 1, 6) AS code6, MAX(CAST(name AS VARCHAR)) AS name
            FROM read_parquet($ef, union_by_name=true)
            GROUP BY 1
            """,
            {"ef": etf_files},
        ).fetchall()
        cat_rows = [
            (str(c), 1 if _etf_bucket(str(c), n) == "broad" else 0)
            for c, n in etf_names
            if c
        ]
        cat_df = pl.DataFrame(
            {
                "etf_code": [r[0] for r in cat_rows],
                "is_broad": [r[1] for r in cat_rows],
            },
            schema={"etf_code": pl.Utf8, "is_broad": pl.Int8},
        )
        con.register("etf_categories", cat_df.to_arrow())

        year_start = f"{year:04d}-01-01"
        year_end = f"{year:04d}-12-31"

        agg_arrow = con.sql(
            """
            WITH shares_raw AS (
                SELECT
                    substr(CAST(code AS VARCHAR), 1, 6) AS etf_code,
                    substr(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                    AVG(CAST(shares AS DOUBLE)) AS shares
                FROM read_parquet($ef, union_by_name=true)
                WHERE shares IS NOT NULL
                GROUP BY 1, 2
            ),
            shares_delta AS (
                SELECT
                    etf_code,
                    trade_day,
                    shares - LAG(shares) OVER (PARTITION BY etf_code ORDER BY trade_day) AS delta_shares
                FROM shares_raw
            ),
            valid_delta AS (
                SELECT sd.etf_code, sd.trade_day, sd.delta_shares
                FROM shares_delta sd
                LEFT JOIN split_exclusions se
                  ON sd.etf_code = se.etf_code AND sd.trade_day = se.trade_day
                WHERE sd.trade_day BETWEEN $y0 AND $y1
                  AND sd.delta_shares IS NOT NULL
                  AND sd.delta_shares <> 0
                  AND se.etf_code IS NULL
            ),
            pcf_day AS (
                SELECT
                    substr(CAST(trade_day AS VARCHAR), 1, 10) AS trade_day,
                    substr(CAST(etf_code AS VARCHAR), 1, 6) AS etf_code,
                    substr(CAST(instrument_id AS VARCHAR), 1, 6) AS code6,
                    CAST(quantity AS DOUBLE) AS qty,
                    CAST(creation_redemption_unit AS DOUBLE) AS cu_unit,
                    CAST(substitution_flag AS VARCHAR) AS sub_flag
                FROM read_parquet($pf, union_by_name=true)
                WHERE substr(CAST(trade_day AS VARCHAR), 1, 10) BETWEEN $y0 AND $y1
                  AND creation_redemption_unit > 0
            ),
            stock_px AS (
                SELECT
                    strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') AS trade_day,
                    substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                    MAX(CAST(symbol AS VARCHAR)) AS symbol,
                    AVG(CAST(close AS DOUBLE)) AS close_px,
                    SUM(CAST(amount AS DOUBLE)) AS amount_yuan
                FROM read_parquet($df, union_by_name=true)
                WHERE strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') BETWEEN $y0 AND $y1
                GROUP BY 1, 2
            ),
            penetrated AS (
                SELECT
                    p.trade_day,
                    p.code6,
                    p.etf_code,
                    COALESCE(c.is_broad, 0) AS is_broad,
                    p.sub_flag,
                    CASE
                        WHEN p.sub_flag <> '2' AND p.qty > 0
                        THEN (vd.delta_shares / p.cu_unit) * p.qty * sp.close_px
                        ELSE 0.0
                    END AS flow_yuan,
                    CASE WHEN p.sub_flag = '2' THEN 1 ELSE 0 END AS is_must_cash,
                    sp.symbol,
                    sp.amount_yuan
                FROM pcf_day p
                INNER JOIN valid_delta vd
                  ON p.etf_code = vd.etf_code AND p.trade_day = vd.trade_day
                INNER JOIN stock_px sp
                  ON p.code6 = sp.code6 AND p.trade_day = sp.trade_day
                LEFT JOIN etf_categories c
                  ON p.etf_code = c.etf_code
            )
            SELECT
                trade_day,
                code6,
                MAX(symbol) AS instrument_id,
                SUM(flow_yuan) AS passive_flow_yuan,
                SUM(CASE WHEN is_broad = 1 THEN flow_yuan ELSE 0.0 END) AS broad_etf_flow_yuan,
                SUM(CASE WHEN is_broad = 0 THEN flow_yuan ELSE 0.0 END) AS sector_etf_flow_yuan,
                COUNT(DISTINCT CASE WHEN is_must_cash = 0 THEN etf_code ELSE NULL END) AS etf_count,
                SUM(is_must_cash) AS must_cash_etf_count,
                MAX(amount_yuan) AS amount_yuan
            FROM penetrated
            GROUP BY 1, 2
            ORDER BY 1 ASC, 2 ASC
            """,
            params={
                "ef": etf_files,
                "pf": pcf_files,
                "df": daily_files,
                "y0": year_start,
                "y1": year_end,
            },
        ).to_arrow_table()

        df = pl.from_arrow(agg_arrow)
        if not isinstance(df, pl.DataFrame) or df.is_empty():
            return {
                "year": year,
                "status": "empty",
                "rows": 0,
                "elapsed_seconds": round(perf_counter() - t0, 3),
            }

        # Join optional circulating_market_cap for passive_float_ratio (ADR-02 NULL if unavailable)
        if val_files:
            val_arrow = con.sql(
                """
                SELECT
                    substr(CAST(trade_date AS VARCHAR), 1, 10) AS trade_day,
                    substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                    AVG(CAST(circulating_market_cap AS DOUBLE)) AS circ_mcap
                FROM read_parquet($vf, union_by_name=true)
                WHERE substr(CAST(trade_date AS VARCHAR), 1, 10) BETWEEN $y0 AND $y1
                  AND circulating_market_cap > 0
                GROUP BY 1, 2
                """,
                params={"vf": val_files, "y0": year_start, "y1": year_end},
            ).to_arrow_table()
            val_df = pl.from_arrow(val_arrow)
            if isinstance(val_df, pl.DataFrame) and not val_df.is_empty():
                df = df.join(val_df, on=["trade_day", "code6"], how="left")
            else:
                df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias("circ_mcap"))
        else:
            df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias("circ_mcap"))

        df = (
            df.sort(["code6", "trade_day"])
            .with_columns(
                pl.when(pl.col("amount_yuan") > 0)
                .then(pl.col("passive_flow_yuan") / pl.col("amount_yuan"))
                .otherwise(None)
                .alias("passive_turnover_ratio"),
                pl.when(pl.col("circ_mcap") > 0)
                .then(pl.col("passive_flow_yuan") / pl.col("circ_mcap"))
                .otherwise(None)
                .alias("passive_float_ratio"),
                pl.col("passive_flow_yuan")
                .rolling_sum(window_size=5, min_samples=1)
                .over("code6")
                .alias("passive_flow_5d_yuan"),
                pl.col("passive_flow_yuan")
                .rolling_sum(window_size=20, min_samples=1)
                .over("code6")
                .alias("passive_flow_20d_yuan"),
                pl.col("amount_yuan")
                .rolling_sum(window_size=5, min_samples=1)
                .over("code6")
                .alias("amount_5d_yuan"),
            )
            .with_columns(
                pl.when(pl.col("amount_5d_yuan") > 0)
                .then(pl.col("passive_flow_5d_yuan") / pl.col("amount_5d_yuan"))
                .otherwise(None)
                .alias("etf_passive_flow_5d_ratio")
            )
            .sort(["trade_day", "code6"])
        )

        out_dir = lake / "etf_passive_flow"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{year:04d}.parquet"
        tmp_path = out_dir / f".{year:04d}.parquet.tmp"
        df.write_parquet(tmp_path)
        tmp_path.replace(out_path)

        return {
            "year": year,
            "status": "succeeded",
            "rows": int(df.height),
            "trade_days": int(df["trade_day"].n_unique()),
            "output_path": str(out_path),
            "size_mb": round(out_path.stat().st_size / (1024 * 1024), 2),
            "elapsed_seconds": round(perf_counter() - t0, 3),
        }
    finally:
        con.close()


def build_etf_passive_flow_panel(
    years: list[int] | None = None,
    *,
    qdc_root: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Build yearly ETF passive flow Parquet partitions for requested/available years."""
    t0 = perf_counter()
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    if years is None:
        pcf_dir = root / "cn_etf_pcf"
        found_years: set[int] = set()
        if pcf_dir.exists():
            for p in pcf_dir.rglob("*.parquet"):
                if len(p.stem) >= 4 and p.stem[:4].isdigit():
                    found_years.add(int(p.stem[:4]))
        target_years = sorted(found_years)[-5:] if found_years else []
    else:
        target_years = sorted({int(y) for y in years})

    results = [
        build_etf_passive_flow_year(y, qdc_root=root, quant_lake_root=quant_lake_root)
        for y in target_years
    ]
    total_rows = sum(int(r.get("rows") or 0) for r in results)
    any_ok = any(r.get("status") == "succeeded" for r in results)
    return {
        "status": "succeeded" if any_ok else "empty",
        "years_processed": target_years,
        "total_rows": total_rows,
        "results": results,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "llm_calls": 0,
    }


def get_stock_etf_passive_flow(
    symbol: str,
    *,
    trade_date: str | None = None,
    top_n: int = 15,
    qdc_root: str | Path | None = None,
) -> dict[str, Any]:
    """Live read-only DuckDB glass-box ETF PCF penetration breakdown for a single A-share stock."""
    code6 = _normalize_code6(symbol)
    qdc_sym = _code6_to_symbol(code6)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()

    con = duckdb.connect()
    try:
        target_day = _resolve_latest_common_etf_day(con, root, target_date=trade_date)
        if not target_day:
            return {
                "symbol": qdc_sym,
                "code6": code6,
                "trade_date": trade_date,
                "status": "empty",
                "summary": {
                    "total_passive_flow_yuan": 0.0,
                    "broad_etf_flow_yuan": 0.0,
                    "sector_etf_flow_yuan": 0.0,
                    "passive_turnover_ratio_pct": None,
                    "contributing_etf_count": 0,
                    "must_cash_sub_etf_count": 0,
                    "split_excluded_etf_count": 0,
                },
                "top_etfs": [],
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        td_dt = date.fromisoformat(target_day)
        years_needed = {td_dt.year - 1, td_dt.year}
        pcf_files = _parquet_files(root, "cn_etf_pcf", {td_dt.year})
        etf_files = _parquet_files(root, "imai_etf", years_needed)
        daily_files = _parquet_files(root, "cn_daily_full", {td_dt.year})
        if not pcf_files or not etf_files:
            return {
                "symbol": qdc_sym,
                "code6": code6,
                "trade_date": target_day,
                "status": "empty",
                "summary": {
                    "total_passive_flow_yuan": 0.0,
                    "broad_etf_flow_yuan": 0.0,
                    "sector_etf_flow_yuan": 0.0,
                    "passive_turnover_ratio_pct": None,
                    "contributing_etf_count": 0,
                    "must_cash_sub_etf_count": 0,
                    "split_excluded_etf_count": 0,
                },
                "top_etfs": [],
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        split_pairs = _load_split_exclusion_pairs(con, root)

        # Fetch stock close & amount on target_day
        stock_close: float | None = None
        stock_amount: float | None = None
        if daily_files:
            px_row = con.execute(
                """
                SELECT AVG(CAST(close AS DOUBLE)), SUM(CAST(amount AS DOUBLE))
                FROM read_parquet($df, union_by_name=true)
                WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = $code6
                  AND strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') = $td
                """,
                {"df": daily_files, "code6": code6, "td": target_day},
            ).fetchone()
            if px_row and px_row[0] is not None:
                stock_close = float(px_row[0])
                stock_amount = float(px_row[1]) if px_row[1] is not None else None

        # Fetch all PCF rows for this stock on target_day
        pcf_rows = con.execute(
            """
            SELECT
                substr(CAST(etf_code AS VARCHAR), 1, 6) AS etf_code,
                MAX(CAST(fund_name AS VARCHAR)) AS fund_name,
                MAX(CAST(instrument_name AS VARCHAR)) AS inst_name,
                AVG(CAST(quantity AS DOUBLE)) AS qty,
                AVG(CAST(creation_redemption_unit AS DOUBLE)) AS cu_unit,
                MAX(CAST(substitution_flag AS VARCHAR)) AS sub_flag
            FROM read_parquet($pf, union_by_name=true)
            WHERE substr(CAST(instrument_id AS VARCHAR), 1, 6) = $code6
              AND substr(CAST(trade_day AS VARCHAR), 1, 10) = $td
            GROUP BY 1
            """,
            {"pf": pcf_files, "code6": code6, "td": target_day},
        ).fetchall()

        if not pcf_rows:
            return {
                "symbol": qdc_sym,
                "code6": code6,
                "trade_date": target_day,
                "status": "empty",
                "summary": {
                    "total_passive_flow_yuan": 0.0,
                    "broad_etf_flow_yuan": 0.0,
                    "sector_etf_flow_yuan": 0.0,
                    "passive_turnover_ratio_pct": None,
                    "contributing_etf_count": 0,
                    "must_cash_sub_etf_count": 0,
                    "split_excluded_etf_count": 0,
                },
                "top_etfs": [],
                "glassbox": None,
                "writes_performed": False,
                "llm_calls": 0,
            }

        etf_codes = sorted({str(r[0]) for r in pcf_rows if r[0]})
        lookback_d = (td_dt - timedelta(days=20)).isoformat()
        sh_rows = con.execute(
            """
            WITH raw AS (
                SELECT
                    substr(CAST(code AS VARCHAR), 1, 6) AS etf_code,
                    MAX(CAST(name AS VARCHAR)) AS short_name,
                    substr(CAST(date AS VARCHAR), 1, 10) AS td,
                    AVG(CAST(shares AS DOUBLE)) AS shares
                FROM read_parquet($ef, union_by_name=true)
                WHERE substr(CAST(code AS VARCHAR), 1, 6) = ANY($codes)
                  AND substr(CAST(date AS VARCHAR), 1, 10) BETWEEN $d0 AND $td
                GROUP BY 1, 3
            ),
            lagged AS (
                SELECT
                    etf_code,
                    short_name,
                    td,
                    shares,
                    LAG(shares) OVER (PARTITION BY etf_code ORDER BY td) AS prev_shares
                FROM raw
            )
            SELECT etf_code, short_name, shares, prev_shares
            FROM lagged
            WHERE td = $td
            """,
            {"ef": etf_files, "codes": etf_codes, "d0": lookback_d, "td": target_day},
        ).fetchall()
        sh_map: dict[str, tuple[str, float | None, float | None]] = {
            str(r[0]): (
                str(r[1] or r[0]),
                float(r[2]) if r[2] is not None else None,
                float(r[3]) if r[3] is not None else None,
            )
            for r in sh_rows
        }
    finally:
        con.close()

    stock_name = str(pcf_rows[0][2] or code6)
    total_flow = 0.0
    broad_flow = 0.0
    sector_flow = 0.0
    must_cash_cnt = 0
    split_excl_cnt = 0
    details: list[dict[str, Any]] = []

    for etf_code, fund_name, _inst_name, qty, cu_unit, sub_flag in pcf_rows:
        ec = str(etf_code)
        sf = str(sub_flag or "")
        if sf == "2":
            must_cash_cnt += 1
            continue
        if (ec, target_day) in split_pairs:
            split_excl_cnt += 1
            continue
        sh_info = sh_map.get(ec)
        if not sh_info or sh_info[1] is None or sh_info[2] is None:
            continue
        if cu_unit is None or float(cu_unit) <= 0 or qty is None or float(qty) <= 0:
            continue
        short_name, curr_sh, prev_sh = sh_info
        delta_sh = curr_sh - prev_sh
        if abs(delta_sh) < 1e-6:
            continue
        delta_cu = delta_sh / float(cu_unit)
        delta_stock_shares = delta_cu * float(qty)
        est_flow = delta_stock_shares * stock_close if stock_close is not None else None
        display_name = short_name or str(fund_name or ec)
        cat = _etf_bucket(ec, display_name)
        if est_flow is not None:
            total_flow += est_flow
            if cat == "broad":
                broad_flow += est_flow
            else:
                sector_flow += est_flow
        details.append(
            {
                "etf_code": ec,
                "name": display_name,
                "category": cat,
                "shares_prev": _clean_float(prev_sh, 2),
                "shares_curr": _clean_float(curr_sh, 2),
                "delta_shares": _clean_float(delta_sh, 2),
                "cu_unit": _clean_float(cu_unit, 2),
                "delta_cu": _clean_float(delta_cu, 4),
                "qty_per_cu": _clean_float(qty, 2),
                "delta_stock_shares": _clean_float(delta_stock_shares, 2),
                "stock_close": _clean_float(stock_close, 4),
                "est_flow_yuan": _clean_float(est_flow, 2),
                "substitution_flag": sf,
            }
        )

    details.sort(key=lambda x: abs(float(x["est_flow_yuan"] or 0.0)), reverse=True)
    top_etfs = details[: max(1, int(top_n))]
    turnover_ratio = (
        round(total_flow / stock_amount * 100.0, 4)
        if (stock_amount is not None and stock_amount > 0)
        else None
    )

    top_sub = ""
    if top_etfs:
        t0_item = top_etfs[0]
        top_sub = (
            f"最大贡献 {t0_item['name']}({t0_item['etf_code']})："
            f"ΔCU={t0_item['delta_cu']} × 每CU {t0_item['qty_per_cu']}股 × 收盘价 {t0_item['stock_close']}元 "
            f"= {t0_item['est_flow_yuan']}元；"
        )

    formula = (
        "ΔCU = (当日份额 - 前日份额) / 最小申赎单位(CU)；"
        "单只ETF穿透净买入(元) = ΔCU × PCF每CU股数 × 当日收盘价（剔除拆分日与必须现金替代 flag=2）"
    )
    substitution = (
        f"份额披露日 {target_day}：{top_sub}"
        f"合计穿透净流 = {round(total_flow, 2)} 元（宽基 {round(broad_flow, 2)} 元 / 行业主题 {round(sector_flow, 2)} 元），"
        f"占当日成交额比 = {f'{turnover_ratio:.2f}%' if turnover_ratio is not None else '缺失(NULL)'}；"
        f"已排除必须现金替代 {must_cash_cnt} 只、拆分/合并日 {split_excl_cnt} 只。"
    )

    return {
        "symbol": qdc_sym,
        "code6": code6,
        "name": stock_name,
        "trade_date": target_day,
        "status": "ready",
        "summary": {
            "total_passive_flow_yuan": round(total_flow, 2),
            "broad_etf_flow_yuan": round(broad_flow, 2),
            "sector_etf_flow_yuan": round(sector_flow, 2),
            "stock_close": _clean_float(stock_close, 4),
            "stock_amount_yuan": _clean_float(stock_amount, 2),
            "passive_turnover_ratio_pct": turnover_ratio,
            "contributing_etf_count": len(details),
            "must_cash_sub_etf_count": must_cash_cnt,
            "split_excluded_etf_count": split_excl_cnt,
        },
        "top_etfs": top_etfs,
        "glassbox": {
            "formula": formula,
            "substitution": substitution,
            "lineage": {
                "datasets": [
                    "cn_etf_pcf",
                    "imai_etf",
                    "cn_etf_adj/split_events",
                    "cn_daily_full",
                ],
                "as_of_date": target_day,
                "availability_note": f"ETF 份额披露日为 {target_day}（交易所盘后披露）；已自动剔除 cn_etf_adj 份额拆分/合并日与 substitution_flag=2（必须现金替代）条目。",
                "limitations": [
                    "substitution_flag=1（允许现金替代）按实物申赎全额穿透估算，实际做市商可能部分使用现金替代。",
                    "仅度量全市场 ETF 申赎引发的被动资金流，不含主动公募/游资买卖。",
                ],
            },
        },
        "writes_performed": False,
        "llm_calls": 0,
    }


def _load_stock_name_and_industry_map(
    market_db_path: str | Path | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """Read-only lookup of code6 -> (name, sw_l1_name) from qdc_market.sqlite."""
    mpath = Path(market_db_path) if market_db_path is not None else get_market_db_path(configured_only=False)
    if mpath is None or not mpath.is_file():
        return {}, {}
    name_map: dict[str, str] = {}
    ind_map: dict[str, str] = {}
    try:
        conn = connect_ro(mpath)
        try:
            for r in conn.execute("SELECT code6, name FROM instrument_identity").fetchall():
                c6 = str(r["code6"] or "").strip()
                if c6 and r["name"]:
                    name_map[c6] = str(r["name"])
            for r in conn.execute(
                """
                SELECT substr(instrument_id, 1, 6) AS code6, l1_name
                FROM stock_industry
                WHERE l1_name IS NOT NULL AND l1_name <> ''
                ORDER BY snapshot_date ASC
                """
            ).fetchall():
                c6 = str(r["code6"] or "").strip()
                if c6 and r["l1_name"]:
                    ind_map[c6] = str(r["l1_name"])
        finally:
            conn.close()
    except Exception:
        pass
    return name_map, ind_map


def get_market_etf_passive_leaders(
    *,
    trade_date: str | None = None,
    limit: int = 20,
    qdc_root: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only market-wide ETF passive net inflow/outflow Top N stocks & SW L1 industry summary."""
    qcfg = get_quant_config()
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    lake = Path(quant_lake_root).resolve() if quant_lake_root else qcfg.quant_lake_root
    lake_dir = lake / "etf_passive_flow"

    con = duckdb.connect()
    try:
        target_day = _resolve_latest_common_etf_day(con, root, target_date=trade_date)
        rows: list[dict[str, Any]] = []
        data_source = "live_duckdb"

        # Fast path: use pre-materialized quant_lake/etf_passive_flow/YYYY.parquet if available
        if target_day and lake_dir.is_dir():
            y_file = lake_dir / f"{target_day[:4]}.parquet"
            if y_file.is_file():
                df = pl.read_parquet(y_file).filter(pl.col("trade_day") == target_day)
                if not df.is_empty():
                    data_source = "quant_lake"
                    rows = df.to_dicts()

        # Live DuckDB single-day fallback (~0.3s) if quant_lake parquet not materialized yet
        if not rows and target_day:
            td_dt = date.fromisoformat(target_day)
            pcf_files = _parquet_files(root, "cn_etf_pcf", {td_dt.year})
            etf_files = _parquet_files(root, "imai_etf", {td_dt.year - 1, td_dt.year})
            daily_files = _parquet_files(root, "cn_daily_full", {td_dt.year})
            if pcf_files and etf_files and daily_files:
                split_pairs = _load_split_exclusion_pairs(con, root)
                split_df = (
                    pl.DataFrame(
                        {"etf_code": [p[0] for p in split_pairs], "trade_day": [p[1] for p in split_pairs]}
                    )
                    if split_pairs
                    else pl.DataFrame(schema={"etf_code": pl.Utf8, "trade_day": pl.Utf8})
                )
                con.register("split_exclusions", split_df.to_arrow())
                etf_names = con.execute(
                    "SELECT substr(CAST(code AS VARCHAR), 1, 6), MAX(CAST(name AS VARCHAR)) FROM read_parquet($ef, union_by_name=true) GROUP BY 1",
                    {"ef": etf_files},
                ).fetchall()
                cat_df = pl.DataFrame(
                    {
                        "etf_code": [str(c) for c, _ in etf_names if c],
                        "is_broad": [1 if _etf_bucket(str(c), n) == "broad" else 0 for c, n in etf_names if c],
                    },
                    schema={"etf_code": pl.Utf8, "is_broad": pl.Int8},
                )
                con.register("etf_categories", cat_df.to_arrow())

                lookback_d = (td_dt - timedelta(days=20)).isoformat()
                res_arrow = con.sql(
                    """
                    WITH sh_raw AS (
                        SELECT
                            substr(CAST(code AS VARCHAR), 1, 6) AS etf_code,
                            substr(CAST(date AS VARCHAR), 1, 10) AS td,
                            AVG(CAST(shares AS DOUBLE)) AS shares
                        FROM read_parquet($ef, union_by_name=true)
                        WHERE substr(CAST(date AS VARCHAR), 1, 10) BETWEEN $d0 AND $td
                        GROUP BY 1, 2
                    ),
                    sh_delta AS (
                        SELECT
                            etf_code,
                            td,
                            shares - LAG(shares) OVER (PARTITION BY etf_code ORDER BY td) AS delta_shares
                        FROM sh_raw
                    ),
                    valid_delta AS (
                        SELECT sd.etf_code, sd.delta_shares
                        FROM sh_delta sd
                        LEFT JOIN split_exclusions se
                          ON sd.etf_code = se.etf_code AND sd.td = se.trade_day
                        WHERE sd.td = $td AND sd.delta_shares IS NOT NULL AND sd.delta_shares <> 0
                          AND se.etf_code IS NULL
                    ),
                    pcf_day AS (
                        SELECT
                            substr(CAST(etf_code AS VARCHAR), 1, 6) AS etf_code,
                            substr(CAST(instrument_id AS VARCHAR), 1, 6) AS code6,
                            MAX(CAST(instrument_name AS VARCHAR)) AS inst_name,
                            AVG(CAST(quantity AS DOUBLE)) AS qty,
                            AVG(CAST(creation_redemption_unit AS DOUBLE)) AS cu_unit
                        FROM read_parquet($pf, union_by_name=true)
                        WHERE substr(CAST(trade_day AS VARCHAR), 1, 10) = $td
                          AND CAST(substitution_flag AS VARCHAR) <> '2'
                          AND quantity > 0 AND creation_redemption_unit > 0
                        GROUP BY 1, 2
                    ),
                    stock_px AS (
                        SELECT
                            substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                            MAX(CAST(symbol AS VARCHAR)) AS instrument_id,
                            AVG(CAST(close AS DOUBLE)) AS close_px,
                            SUM(CAST(amount AS DOUBLE)) AS amount_yuan
                        FROM read_parquet($df, union_by_name=true)
                        WHERE strftime(to_timestamp(ts / 1000) + INTERVAL 8 HOURS, '%Y-%m-%d') = $td
                        GROUP BY 1
                    )
                    SELECT
                        p.code6,
                        MAX(sp.instrument_id) AS instrument_id,
                        MAX(p.inst_name) AS name,
                        SUM((vd.delta_shares / p.cu_unit) * p.qty * sp.close_px) AS passive_flow_yuan,
                        SUM(CASE WHEN COALESCE(c.is_broad, 0) = 1 THEN (vd.delta_shares / p.cu_unit) * p.qty * sp.close_px ELSE 0.0 END) AS broad_etf_flow_yuan,
                        SUM(CASE WHEN COALESCE(c.is_broad, 0) = 0 THEN (vd.delta_shares / p.cu_unit) * p.qty * sp.close_px ELSE 0.0 END) AS sector_etf_flow_yuan,
                        COUNT(DISTINCT p.etf_code) AS etf_count,
                        MAX(sp.amount_yuan) AS amount_yuan
                    FROM pcf_day p
                    INNER JOIN valid_delta vd ON p.etf_code = vd.etf_code
                    INNER JOIN stock_px sp ON p.code6 = sp.code6
                    LEFT JOIN etf_categories c ON p.etf_code = c.etf_code
                    GROUP BY 1
                    """,
                    params={"ef": etf_files, "pf": pcf_files, "df": daily_files, "d0": lookback_d, "td": target_day},
                ).to_arrow_table()
                df_live = pl.from_arrow(res_arrow)
                if isinstance(df_live, pl.DataFrame) and not df_live.is_empty():
                    rows = df_live.to_dicts()
    finally:
        con.close()

    name_map, ind_map = _load_stock_name_and_industry_map()
    enriched: list[dict[str, Any]] = []
    ind_agg: dict[str, dict[str, Any]] = {}
    market_total = 0.0
    broad_total = 0.0
    sector_total = 0.0

    for r in rows:
        c6 = str(r.get("code6") or "")
        pf = float(r.get("passive_flow_yuan") or 0.0)
        bf = float(r.get("broad_etf_flow_yuan") or 0.0)
        sf = float(r.get("sector_etf_flow_yuan") or 0.0)
        amt = float(r.get("amount_yuan") or 0.0)
        market_total += pf
        broad_total += bf
        sector_total += sf
        ind_name = ind_map.get(c6) or "未分类"
        stock_name = name_map.get(c6) or str(r.get("name") or c6)
        item = {
            "code6": c6,
            "symbol": str(r.get("instrument_id") or _code6_to_symbol(c6)),
            "name": stock_name,
            "industry": ind_name,
            "passive_flow_yuan": round(pf, 2),
            "broad_etf_flow_yuan": round(bf, 2),
            "sector_etf_flow_yuan": round(sf, 2),
            "etf_count": int(r.get("etf_count") or 0),
            "amount_yuan": round(amt, 2) if amt > 0 else None,
            "passive_turnover_ratio_pct": round(pf / amt * 100.0, 2) if amt > 0 else None,
        }
        enriched.append(item)
        if ind_name != "未分类":
            bucket = ind_agg.setdefault(
                ind_name,
                {"industry": ind_name, "passive_flow_yuan": 0.0, "broad_etf_flow_yuan": 0.0, "sector_etf_flow_yuan": 0.0, "stock_count": 0},
            )
            bucket["passive_flow_yuan"] += pf
            bucket["broad_etf_flow_yuan"] += bf
            bucket["sector_etf_flow_yuan"] += sf
            bucket["stock_count"] += 1

    lim = max(1, min(int(limit), 100))
    inflow_top = sorted(enriched, key=lambda x: x["passive_flow_yuan"], reverse=True)[:lim]
    outflow_top = sorted(enriched, key=lambda x: x["passive_flow_yuan"])[:lim]
    industry_summary = sorted(
        [
            {
                "industry": b["industry"],
                "passive_flow_yuan": round(b["passive_flow_yuan"], 2),
                "broad_etf_flow_yuan": round(b["broad_etf_flow_yuan"], 2),
                "sector_etf_flow_yuan": round(b["sector_etf_flow_yuan"], 2),
                "stock_count": b["stock_count"],
            }
            for b in ind_agg.values()
        ],
        key=lambda x: abs(x["passive_flow_yuan"]),
        reverse=True,
    )[:20]

    return {
        "status": "ready" if enriched else "empty",
        "trade_date": target_day,
        "data_source": data_source,
        "stock_count": len(enriched),
        "market_total_passive_flow_yuan": round(market_total, 2),
        "broad_total_yuan": round(broad_total, 2),
        "sector_total_yuan": round(sector_total, 2),
        "inflow_top20": inflow_top,
        "outflow_top20": outflow_top,
        "industry_summary": industry_summary,
        "writes_performed": False,
        "llm_calls": 0,
    }
