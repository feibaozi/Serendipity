"""DuckDB zero-copy PIT daily panel builder over read-only QDCData Parquet lake.

Hard PIT & ADR invariants enforced here:
1. Primary key: ``(trade_day, instrument_id)`` where ``instrument_id`` is canonical
   ``<6-digit>.<XSHG|XSHE|XBSE>``; B-shares (``90xxxx.XSHG``, ``20xxxx.XSHE``) and ``.NQ``
   are excluded, while historical delisted A-shares are retained.
2. Post-adjusted prices (``hfq_*``) computed via DuckDB ``ASOF LEFT JOIN`` on
   ``cn_adj_factor`` (``d <= trade_date``). Raw ``open/high/low/close/volume_shares/amount_yuan``
   are preserved intact (``amount_yuan`` in yuan per ADR-14).
3. Financial indicators (``cn_financial_indicator``) and financial statements
   (``cn_fin_statements/{income,balance}``) are strictly aligned via DuckDB ``ASOF LEFT JOIN``
   on ``notice_date <= trade_date`` (never by ``report_date``).
4. Consensus estimates (``cn_estimates/eps_pit_events``) are strictly aligned via DuckDB
   ``ASOF LEFT JOIN`` on ``visible_from <= trade_date``, complemented by daily PIT
   ``cn_estimates/consensus_pit_daily``.
5. Shenwan historical industry membership (``cn_sw_index/index_member_history``) is
   reconstructed strictly via ``in_date <= trade_date AND (out_date IS NULL OR trade_date < out_date)``.
6. 9 broad-based index constituent weights (``cn_index_cons``) use strictly prior month-end
   known snapshots forward-filled (``snap_date < trade_date``) with explicit metadata column
   ``index_cons_mode = 'month_end_ffill'`` (ADR-19).
7. Tradability masks merge ``cn_st``, ``cn_suspend``, ``cn_limit_flag/{limits,flag}``,
   ``cn_float_shares``, and ``cn_governance/listing_identity``.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter
from typing import Any, Sequence

import duckdb

from app.quant_studio.config import (
    BROAD_INDEX_SPECS,
    QuantStudioConfig,
    get_quant_config,
    utc_now_iso,
)


def _sql_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _parquet_list_sql(paths: Sequence[Path]) -> str:
    items = ", ".join(_sql_quote(p.resolve().as_posix()) for p in paths)
    return f"[{items}]"


def _norm_symbol_sql(col: str) -> str:
    """DuckDB SQL expression normalizing SH/SZ/BJ/XSHG/XSHE/XBSE codes to canonical instrument_id."""
    c = f"UPPER(TRIM(CAST({col} AS VARCHAR)))"
    return f"""
    CASE
        WHEN {c} IS NULL OR {c} = '' OR ENDS_WITH({c}, '.NQ') OR STARTS_WITH({c}, 'NQ.') THEN NULL
        WHEN ENDS_WITH({c}, '.XSHG') OR ENDS_WITH({c}, '.XSHE') OR ENDS_WITH({c}, '.XBSE') THEN {c}
        WHEN ENDS_WITH({c}, '.SH') THEN LEFT({c}, LENGTH({c}) - 3) || '.XSHG'
        WHEN ENDS_WITH({c}, '.SZ') THEN LEFT({c}, LENGTH({c}) - 3) || '.XSHE'
        WHEN ENDS_WITH({c}, '.BJ') THEN LEFT({c}, LENGTH({c}) - 3) || '.XBSE'
        ELSE NULL
    END
    """


def _is_a_share_sql(inst_col: str) -> str:
    """DuckDB boolean predicate admitting only A-shares (excludes B-shares & invalid codes)."""
    return f"""(
        {inst_col} IS NOT NULL
        AND LENGTH(SPLIT_PART({inst_col}, '.', 1)) = 6
        AND REGEXP_MATCHES(SPLIT_PART({inst_col}, '.', 1), '^[0-9]{{6}}$')
        AND (
            (ENDS_WITH({inst_col}, '.XSHG') AND LEFT({inst_col}, 1) = '6')
            OR (ENDS_WITH({inst_col}, '.XSHE') AND LEFT({inst_col}, 1) IN ('0', '3'))
            OR (ENDS_WITH({inst_col}, '.XBSE') AND (LEFT({inst_col}, 1) IN ('4', '8') OR LEFT({inst_col}, 2) = '92'))
        )
    )"""


def _find_parquets(root: Path, rel_dir: str, year: int | None = None) -> list[Path]:
    folder = root / rel_dir
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.parquet"))
    if year is None:
        return files
    year_str = str(year)
    matched: list[Path] = []
    for f in files:
        stem = f.stem
        if stem == "all" or stem == year_str or stem.startswith(f"{year_str}-"):
            matched.append(f)
    return matched


def discover_available_years(qdc_root: Path) -> list[int]:
    """Discover available calendar years from read-only ``cn_daily_full/full/*.parquet``."""
    folder = qdc_root / "cn_daily_full" / "full"
    if not folder.is_dir():
        return []
    years: set[int] = set()
    has_all = False
    for f in sorted(folder.glob("*.parquet")):
        stem = f.stem
        if stem == "all":
            has_all = True
        elif len(stem) >= 4 and stem[:4].isdigit():
            years.add(int(stem[:4]))
    if has_all and not years:
        con = duckdb.connect(":memory:")
        try:
            all_path = folder / "all.parquet"
            cols = {
                r[0]
                for r in con.execute(
                    f"DESCRIBE SELECT * FROM read_parquet({_sql_quote(all_path.as_posix())})"
                ).fetchall()
            }
            if "ts" in cols:
                rows = con.execute(
                    f"SELECT DISTINCT EXTRACT(YEAR FROM epoch_ms(ts) + INTERVAL 8 HOUR)::INT "
                    f"FROM read_parquet({_sql_quote(all_path.as_posix())}) ORDER BY 1"
                ).fetchall()
            else:
                rows = con.execute(
                    f"SELECT DISTINCT EXTRACT(YEAR FROM CAST(trade_date AS DATE))::INT "
                    f"FROM read_parquet({_sql_quote(all_path.as_posix())}) ORDER BY 1"
                ).fetchall()
            years.update(int(r[0]) for r in rows if r[0] is not None)
        finally:
            con.close()
    return sorted(years)


def _parquet_columns(con: duckdb.DuckDBPyConnection, paths: Sequence[Path]) -> set[str]:
    if not paths:
        return set()
    rows = con.execute(
        f"DESCRIBE SELECT * FROM read_parquet({_sql_quote(paths[0].resolve().as_posix())})"
    ).fetchall()
    return {str(r[0]) for r in rows}


def build_pit_panel_for_year(
    year: int,
    *,
    config: QuantStudioConfig | None = None,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Build and atomically write ``quant_lake/pit_panels/{year}.parquet`` via DuckDB."""
    t0 = perf_counter()
    cfg = config or get_quant_config()
    cfg.ensure_lake_dirs()

    out_path = cfg.pit_panels_dir / f"{year}.parquet"
    if out_path.exists() and not overwrite:
        return _summarize_existing_panel(out_path, year=year, reused=True, elapsed=perf_counter() - t0)

    daily_files = _find_parquets(cfg.qdc_root, "cn_daily_full/full", year=year)
    if not daily_files:
        raise FileNotFoundError(
            f"No cn_daily_full parquet files found for year={year} under {cfg.qdc_root}"
        )

    con = duckdb.connect(":memory:")
    try:
        con.execute("PRAGMA threads=4")
        daily_cols = _parquet_columns(con, daily_files)
        if "ts" in daily_cols:
            day_expr = "CAST(epoch_ms(ts) + INTERVAL 8 HOUR AS DATE)"
        elif "trade_date" in daily_cols:
            day_expr = "CAST(trade_date AS DATE)"
        elif "trade_day" in daily_cols:
            day_expr = "CAST(trade_day AS DATE)"
        else:
            raise ValueError(f"Unsupported cn_daily_full schema (no ts/trade_date): {daily_cols}")

        sym_col = "symbol" if "symbol" in daily_cols else "ts_code"
        norm_daily_sym = _norm_symbol_sql(sym_col)

        # 1. Base daily bars (A-share only, delisted retained, deduplicated by trade_date + instrument_id)
        con.execute(
            f"""
            CREATE TEMP TABLE base_daily AS
            WITH raw AS (
                SELECT
                    {day_expr} AS trade_date,
                    {norm_daily_sym} AS instrument_id,
                    CAST(open AS DOUBLE) AS open,
                    CAST(high AS DOUBLE) AS high,
                    CAST(low AS DOUBLE) AS low,
                    CAST(close AS DOUBLE) AS close,
                    CAST(volume AS DOUBLE) AS volume_shares,
                    CAST(amount AS DOUBLE) AS amount_yuan
                FROM read_parquet({_parquet_list_sql(daily_files)}, union_by_name=true)
            )
            SELECT
                trade_date,
                instrument_id,
                open, high, low, close, volume_shares, amount_yuan
            FROM raw
            WHERE EXTRACT(YEAR FROM trade_date) = {int(year)}
              AND {_is_a_share_sql('instrument_id')}
            QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY close DESC NULLS LAST) = 1
            """
        )

        # 2. Adjustment factors (ASOF LEFT JOIN on d <= trade_date)
        adj_files = _find_parquets(cfg.qdc_root, "cn_adj_factor/full")
        if adj_files:
            con.execute(
                f"""
                CREATE TEMP TABLE adj_src AS
                SELECT
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(d AS DATE) AS eff_date,
                    CAST(hfq_factor AS DOUBLE) AS hfq_factor
                FROM read_parquet({_parquet_list_sql(adj_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                  AND d IS NOT NULL
                  AND hfq_factor IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, eff_date ORDER BY hfq_factor DESC) = 1
                """
            )
            con.execute(
                """
                CREATE TEMP TABLE base_adj AS
                SELECT
                    b.*,
                    COALESCE(a.hfq_factor, 1.0) AS hfq_factor,
                    b.open * COALESCE(a.hfq_factor, 1.0) AS hfq_open,
                    b.high * COALESCE(a.hfq_factor, 1.0) AS hfq_high,
                    b.low * COALESCE(a.hfq_factor, 1.0) AS hfq_low,
                    b.close * COALESCE(a.hfq_factor, 1.0) AS hfq_close
                FROM base_daily b
                ASOF LEFT JOIN adj_src a
                  ON b.instrument_id = a.instrument_id
                 AND b.trade_date >= a.eff_date
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE base_adj AS
                SELECT
                    b.*,
                    1.0::DOUBLE AS hfq_factor,
                    b.open AS hfq_open,
                    b.high AS hfq_high,
                    b.low AS hfq_low,
                    b.close AS hfq_close
                FROM base_daily b
                """
            )

        # 3. Valuation daily
        val_files = _find_parquets(cfg.qdc_root, "cn_valuation_1d/full", year=year)
        if val_files:
            val_cols = _parquet_columns(con, val_files)
            def _vcol(name: str, alias: str | None = None) -> str:
                out_name = alias or name
                if name in val_cols:
                    return f"CAST({name} AS DOUBLE) AS {out_name}"
                return f"NULL::DOUBLE AS {out_name}"

            con.execute(
                f"""
                CREATE TEMP TABLE val_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    {_vcol('market_cap')},
                    {_vcol('circulating_market_cap')},
                    {_vcol('total_shares')},
                    {_vcol('circulating_shares')},
                    {_vcol('pe_ttm')},
                    {_vcol('pe_static')},
                    {_vcol('pb')},
                    {_vcol('ps_ttm')},
                    {_vcol('PEG', 'peg')},
                    {_vcol('pcf')},
                    {_vcol('pe_ttm_excl_nonrecurring')},
                    {_vcol('pb_lyr')},
                    {_vcol('dividend_yield_ttm')},
                    {_vcol('dividend_yield_lfy')}
                FROM read_parquet({_parquet_list_sql(val_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY market_cap DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE val_src (
                    trade_date DATE, instrument_id VARCHAR,
                    market_cap DOUBLE, circulating_market_cap DOUBLE,
                    total_shares DOUBLE, circulating_shares DOUBLE,
                    pe_ttm DOUBLE, pe_static DOUBLE, pb DOUBLE, ps_ttm DOUBLE,
                    peg DOUBLE, pcf DOUBLE, pe_ttm_excl_nonrecurring DOUBLE,
                    pb_lyr DOUBLE, dividend_yield_ttm DOUBLE, dividend_yield_lfy DOUBLE
                )
                """
            )

        # 4. Float shares
        float_files = _find_parquets(cfg.qdc_root, "cn_float_shares/full", year=year)
        if float_files:
            con.execute(
                f"""
                CREATE TEMP TABLE float_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(float_shares AS DOUBLE) AS float_shares,
                    CAST(free_float_shares AS DOUBLE) AS free_float_shares
                FROM read_parquet({_parquet_list_sql(float_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY free_float_shares DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE float_src (
                    trade_date DATE, instrument_id VARCHAR,
                    float_shares DOUBLE, free_float_shares DOUBLE
                )
                """
            )

        # 5. PIT Financial Indicators (STRICT ASOF JOIN notice_date <= trade_date)
        fin_ind_files = _find_parquets(cfg.qdc_root, "cn_financial_indicator/full")
        if fin_ind_files:
            fi_cols = _parquet_columns(con, fin_ind_files)
            code_col = "SECUCODE" if "SECUCODE" in fi_cols else "symbol"
            notice_col = "NOTICE_DATE" if "NOTICE_DATE" in fi_cols else "notice_date"
            report_col = "REPORT_DATE" if "REPORT_DATE" in fi_cols else "report_date"
            update_col = "UPDATE_DATE" if "UPDATE_DATE" in fi_cols else notice_col

            def _fcol(name: str, alias: str) -> str:
                if name in fi_cols:
                    return f"CAST({name} AS DOUBLE) AS {alias}"
                return f"NULL::DOUBLE AS {alias}"

            con.execute(
                f"""
                CREATE TEMP TABLE fin_ind_src AS
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql(code_col)} AS instrument_id,
                        TRY_CAST(LEFT(CAST({notice_col} AS VARCHAR), 10) AS DATE) AS fin_notice_date,
                        TRY_CAST(LEFT(CAST({report_col} AS VARCHAR), 10) AS DATE) AS fin_report_date,
                        CAST({update_col} AS VARCHAR) AS upd_key,
                        {_fcol('ROEJQ', 'fin_roe_jq')},
                        {_fcol('ROEKCJQ', 'fin_roe_kcjq')},
                        {_fcol('EPSJB', 'fin_eps_jb')},
                        {_fcol('BPS', 'fin_bps')},
                        {_fcol('TOTALOPERATEREVETZ', 'fin_rev_yoy')},
                        {_fcol('PARENTNETPROFITTZ', 'fin_np_yoy')},
                        {_fcol('XSMLL', 'fin_gross_margin')},
                        {_fcol('XSJLL', 'fin_net_margin')},
                        {_fcol('ZCFZL', 'fin_debt_to_assets')},
                        {_fcol('ROIC', 'fin_roic')}
                    FROM read_parquet({_parquet_list_sql(fin_ind_files)}, union_by_name=true)
                )
                SELECT
                    instrument_id, fin_notice_date, fin_report_date,
                    fin_roe_jq, fin_roe_kcjq, fin_eps_jb, fin_bps,
                    fin_rev_yoy, fin_np_yoy, fin_gross_margin,
                    fin_net_margin, fin_debt_to_assets, fin_roic
                FROM parsed
                WHERE {_is_a_share_sql('instrument_id')}
                  AND fin_notice_date IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, fin_notice_date
                    ORDER BY fin_report_date DESC NULLS LAST, upd_key DESC NULLS LAST
                ) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE fin_ind_src (
                    instrument_id VARCHAR, fin_notice_date DATE, fin_report_date DATE,
                    fin_roe_jq DOUBLE, fin_roe_kcjq DOUBLE, fin_eps_jb DOUBLE, fin_bps DOUBLE,
                    fin_rev_yoy DOUBLE, fin_np_yoy DOUBLE, fin_gross_margin DOUBLE,
                    fin_net_margin DOUBLE, fin_debt_to_assets DOUBLE, fin_roic DOUBLE
                )
                """
            )

        # 5b. PIT Financial Statements (income + balance, multi-year 2024-2026, STRICT notice_date <= trade_date)
        inc_files = _find_parquets(cfg.qdc_root, "cn_fin_statements/income/full")
        if inc_files:
            inc_cols = _parquet_columns(con, inc_files)
            def _icol(name: str, alias: str) -> str:
                if name in inc_cols:
                    return f"CAST({name} AS DOUBLE) AS {alias}"
                return f"NULL::DOUBLE AS {alias}"

            con.execute(
                f"""
                CREATE TEMP TABLE stmt_inc_src AS
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql('symbol')} AS instrument_id,
                        TRY_CAST(LEFT(CAST(notice_date AS VARCHAR), 10) AS DATE) AS stmt_notice_date,
                        TRY_CAST(LEFT(CAST(report_date AS VARCHAR), 10) AS DATE) AS stmt_report_date,
                        {_icol('TOTAL_OPERATE_INCOME', 'stmt_total_operate_income')},
                        {_icol('TOTAL_OPERATE_INCOME_YOY', 'stmt_rev_yoy')},
                        {_icol('NETPROFIT', 'stmt_netprofit')},
                        {_icol('NETPROFIT_YOY', 'stmt_np_yoy')}
                    FROM read_parquet({_parquet_list_sql(inc_files)}, union_by_name=true)
                )
                SELECT
                    instrument_id, stmt_notice_date, stmt_report_date,
                    stmt_total_operate_income, stmt_rev_yoy, stmt_netprofit, stmt_np_yoy
                FROM parsed
                WHERE {_is_a_share_sql('instrument_id')}
                  AND stmt_notice_date IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, stmt_notice_date
                    ORDER BY stmt_report_date DESC NULLS LAST
                ) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE stmt_inc_src (
                    instrument_id VARCHAR, stmt_notice_date DATE, stmt_report_date DATE,
                    stmt_total_operate_income DOUBLE, stmt_rev_yoy DOUBLE,
                    stmt_netprofit DOUBLE, stmt_np_yoy DOUBLE
                )
                """
            )

        bal_files = _find_parquets(cfg.qdc_root, "cn_fin_statements/balance/full")
        if bal_files:
            bal_cols = _parquet_columns(con, bal_files)
            def _bcol(name: str, alias: str) -> str:
                if name in bal_cols:
                    return f"CAST({name} AS DOUBLE) AS {alias}"
                return f"NULL::DOUBLE AS {alias}"

            con.execute(
                f"""
                CREATE TEMP TABLE stmt_bal_src AS
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql('symbol')} AS instrument_id,
                        TRY_CAST(LEFT(CAST(notice_date AS VARCHAR), 10) AS DATE) AS bal_notice_date,
                        TRY_CAST(LEFT(CAST(report_date AS VARCHAR), 10) AS DATE) AS bal_report_date,
                        {_bcol('TOTAL_ASSETS', 'stmt_total_assets')},
                        {_bcol('TOTAL_LIABILITIES', 'stmt_total_liabilities')},
                        {_bcol('TOTAL_PARENT_EQUITY', 'stmt_parent_equity')}
                    FROM read_parquet({_parquet_list_sql(bal_files)}, union_by_name=true)
                )
                SELECT
                    instrument_id, bal_notice_date, bal_report_date,
                    stmt_total_assets, stmt_total_liabilities, stmt_parent_equity
                FROM parsed
                WHERE {_is_a_share_sql('instrument_id')}
                  AND bal_notice_date IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, bal_notice_date
                    ORDER BY bal_report_date DESC NULLS LAST
                ) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE stmt_bal_src (
                    instrument_id VARCHAR, bal_notice_date DATE, bal_report_date DATE,
                    stmt_total_assets DOUBLE, stmt_total_liabilities DOUBLE,
                    stmt_parent_equity DOUBLE
                )
                """
            )

        # 6. PIT Estimates: eps_pit_events (STRICT ASOF visible_from <= trade_date) + consensus_pit_daily
        est_ev_files = _find_parquets(cfg.qdc_root, "cn_estimates/eps_pit_events/full")
        if est_ev_files:
            con.execute(
                f"""
                CREATE TEMP TABLE est_ev_src AS
                SELECT
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(visible_from AS DATE) AS est_visible_from,
                    AVG(CAST(eps AS DOUBLE)) AS est_event_eps,
                    AVG(CAST(prev_eps AS DOUBLE)) AS est_event_prev_eps,
                    COUNT(*)::INTEGER AS est_event_count
                FROM read_parquet({_parquet_list_sql(est_ev_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                  AND visible_from IS NOT NULL
                GROUP BY 1, 2
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE est_ev_src (
                    instrument_id VARCHAR, est_visible_from DATE,
                    est_event_eps DOUBLE, est_event_prev_eps DOUBLE, est_event_count INTEGER
                )
                """
            )

        est_daily_files = _find_parquets(cfg.qdc_root, "cn_estimates/consensus_pit_daily/full", year=year)
        if est_daily_files:
            ed_cols = _parquet_columns(con, est_daily_files)
            def _edcol(name: str) -> str:
                if name in ed_cols:
                    return f"CAST({name} AS DOUBLE) AS {name}"
                return f"NULL::DOUBLE AS {name}"

            con.execute(
                f"""
                CREATE TEMP TABLE est_daily_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    {_edcol('eps_fy1')},
                    {_edcol('eps_fy2')},
                    {_edcol('eps_fwd12m')},
                    {_edcol('eps_fy1_rev_1m')},
                    {_edcol('eps_fy1_rev_3m')},
                    {_edcol('eps_fy1_growth')},
                    {_edcol('rating_score')},
                    {_edcol('rating_bullish_ratio')},
                    {_edcol('tp_median')}
                FROM read_parquet({_parquet_list_sql(est_daily_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY eps_fy1 DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE est_daily_src (
                    trade_date DATE, instrument_id VARCHAR,
                    eps_fy1 DOUBLE, eps_fy2 DOUBLE, eps_fwd12m DOUBLE,
                    eps_fy1_rev_1m DOUBLE, eps_fy1_rev_3m DOUBLE, eps_fy1_growth DOUBLE,
                    rating_score DOUBLE, rating_bullish_ratio DOUBLE, tp_median DOUBLE
                )
                """
            )

        # 7. Shenwan historical industry (in_date <= trade_date AND (out_date IS NULL OR trade_date < out_date))
        sw_files = _find_parquets(cfg.qdc_root, "cn_sw_index/index_member_history/full")
        if sw_files:
            sw_cols = _parquet_columns(con, sw_files)
            sw_sym = "symbol" if "symbol" in sw_cols else "ts_code"
            con.execute(
                f"""
                CREATE TEMP TABLE sw_hist_src AS
                WITH parsed AS (
                    SELECT
                        {_norm_symbol_sql(sw_sym)} AS instrument_id,
                        CASE
                            WHEN REGEXP_MATCHES(TRIM(CAST(in_date AS VARCHAR)), '^[0-9]{{8}}$')
                                THEN STRPTIME(TRIM(CAST(in_date AS VARCHAR)), '%Y%m%d')::DATE
                            ELSE TRY_CAST(LEFT(CAST(in_date AS VARCHAR), 10) AS DATE)
                        END AS in_date_d,
                        CASE
                            WHEN out_date IS NULL OR TRIM(CAST(out_date AS VARCHAR)) = '' THEN NULL
                            WHEN REGEXP_MATCHES(TRIM(CAST(out_date AS VARCHAR)), '^[0-9]{{8}}$')
                                THEN STRPTIME(TRIM(CAST(out_date AS VARCHAR)), '%Y%m%d')::DATE
                            ELSE TRY_CAST(LEFT(CAST(out_date AS VARCHAR), 10) AS DATE)
                        END AS out_date_d,
                        CAST(l1_code AS VARCHAR) AS sw_l1_code,
                        CAST(l1_name AS VARCHAR) AS sw_l1_name,
                        CAST(l2_code AS VARCHAR) AS sw_l2_code,
                        CAST(l2_name AS VARCHAR) AS sw_l2_name,
                        CAST(l3_code AS VARCHAR) AS sw_l3_code,
                        CAST(l3_name AS VARCHAR) AS sw_l3_name
                    FROM read_parquet({_parquet_list_sql(sw_files)}, union_by_name=true)
                )
                SELECT *
                FROM parsed
                WHERE {_is_a_share_sql('instrument_id')}
                  AND in_date_d IS NOT NULL
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY instrument_id, in_date_d
                    ORDER BY CASE WHEN out_date_d IS NULL THEN 1 ELSE 0 END DESC, out_date_d DESC
                ) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE sw_hist_src (
                    instrument_id VARCHAR, in_date_d DATE, out_date_d DATE,
                    sw_l1_code VARCHAR, sw_l1_name VARCHAR,
                    sw_l2_code VARCHAR, sw_l2_name VARCHAR,
                    sw_l3_code VARCHAR, sw_l3_name VARCHAR
                )
                """
            )

        # 8. 9 broad-based index constituent weights (previous month-end snapshot strictly < trade_date, ADR-19)
        idx_files = _find_parquets(cfg.qdc_root, "cn_index_cons/full")
        idx_weight_cols_sql = ", ".join(
            f"MAX(CASE WHEN index_code = '{code}' THEN CAST(weight AS DOUBLE) END) AS {wcol}"
            for code, (_, _, wcol) in BROAD_INDEX_SPECS.items()
        )
        idx_null_cols_sql = ", ".join(
            f"NULL::DOUBLE AS {wcol}" for _, (_, _, wcol) in BROAD_INDEX_SPECS.items()
        )
        if idx_files:
            idx_cols = _parquet_columns(con, idx_files)
            if "exchange" in idx_cols:
                comp_norm = """
                CASE
                    WHEN CONTAINS(CAST(component_code AS VARCHAR), '.') THEN UPPER(TRIM(CAST(component_code AS VARCHAR)))
                    WHEN CAST(exchange AS VARCHAR) IN ('上海证券交易所', 'SH', 'XSHG', 'SSE') THEN LPAD(TRIM(CAST(component_code AS VARCHAR)), 6, '0') || '.XSHG'
                    WHEN CAST(exchange AS VARCHAR) IN ('深圳证券交易所', 'SZ', 'XSHE', 'SZSE') THEN LPAD(TRIM(CAST(component_code AS VARCHAR)), 6, '0') || '.XSHE'
                    WHEN CAST(exchange AS VARCHAR) IN ('北京证券交易所', 'BJ', 'XBSE', 'BSE') THEN LPAD(TRIM(CAST(component_code AS VARCHAR)), 6, '0') || '.XBSE'
                    ELSE NULL
                END
                """
            else:
                comp_norm = _norm_symbol_sql("component_code")

            con.execute(
                f"""
                CREATE TEMP TABLE idx_cons_pivot AS
                WITH norm AS (
                    SELECT
                        CAST(trade_date AS DATE) AS snap_date,
                        TRIM(CAST(index_code AS VARCHAR)) AS index_code,
                        {_norm_symbol_sql(f'({comp_norm})')} AS instrument_id,
                        CAST(weight AS DOUBLE) AS weight
                    FROM read_parquet({_parquet_list_sql(idx_files)}, union_by_name=true)
                    WHERE trade_date IS NOT NULL
                )
                SELECT
                    snap_date,
                    instrument_id,
                    {idx_weight_cols_sql}
                FROM norm
                WHERE {_is_a_share_sql('instrument_id')}
                GROUP BY snap_date, instrument_id
                """
            )
            con.execute(
                """
                CREATE TEMP TABLE trade_day_index_snap AS
                WITH days AS (SELECT DISTINCT trade_date FROM base_daily),
                     snaps AS (SELECT DISTINCT snap_date FROM idx_cons_pivot)
                SELECT
                    d.trade_date,
                    s.snap_date AS index_cons_asof_date
                FROM days d
                ASOF LEFT JOIN snaps s
                  ON d.trade_date > s.snap_date
                """
            )
        else:
            con.execute(
                f"""
                CREATE TEMP TABLE idx_cons_pivot AS
                SELECT NULL::DATE AS snap_date, NULL::VARCHAR AS instrument_id, {idx_null_cols_sql}
                WHERE 1 = 0
                """
            )
            con.execute(
                """
                CREATE TEMP TABLE trade_day_index_snap AS
                SELECT DISTINCT trade_date, NULL::DATE AS index_cons_asof_date FROM base_daily
                """
            )

        # 9. ST, Suspend, Limits, Limit Flags, Listing Identity
        st_files = _find_parquets(cfg.qdc_root, "cn_st/full")
        if st_files:
            st_cols = _parquet_columns(con, st_files)
            st_sym = "ts_code" if "ts_code" in st_cols else "symbol"
            con.execute(
                f"""
                CREATE TEMP TABLE st_src AS
                SELECT
                    {_norm_symbol_sql(st_sym)} AS instrument_id,
                    CAST(st_start AS DATE) AS st_start,
                    CAST(st_end AS DATE) AS st_end
                FROM read_parquet({_parquet_list_sql(st_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql(st_sym))}
                  AND st_start IS NOT NULL
                """
            )
        else:
            con.execute("CREATE TEMP TABLE st_src (instrument_id VARCHAR, st_start DATE, st_end DATE)")

        susp_files = _find_parquets(cfg.qdc_root, "cn_suspend/full")
        if susp_files:
            sp_cols = _parquet_columns(con, susp_files)
            sp_sym = "ts_code" if "ts_code" in sp_cols else "symbol"
            con.execute(
                f"""
                CREATE TEMP TABLE susp_src AS
                SELECT
                    {_norm_symbol_sql(sp_sym)} AS instrument_id,
                    CAST(suspend_date AS DATE) AS suspend_date,
                    CAST(resume_date AS DATE) AS resume_date
                FROM read_parquet({_parquet_list_sql(susp_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql(sp_sym))}
                  AND suspend_date IS NOT NULL
                  AND (resume_date IS NULL OR CAST(resume_date AS DATE) >= DATE '{int(year)}-01-01')
                """
            )
        else:
            con.execute(
                "CREATE TEMP TABLE susp_src (instrument_id VARCHAR, suspend_date DATE, resume_date DATE)"
            )

        lim_files = _find_parquets(cfg.qdc_root, "cn_limit_flag/limits/full", year=year)
        if lim_files:
            con.execute(
                f"""
                CREATE TEMP TABLE lim_src AS
                SELECT
                    CAST(date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(pre_close AS DOUBLE) AS pre_close,
                    CAST(up_limit AS DOUBLE) AS up_limit,
                    CAST(down_limit AS DOUBLE) AS down_limit,
                    CAST(limit_status AS VARCHAR) AS limit_status
                FROM read_parquet({_parquet_list_sql(lim_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY up_limit DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE lim_src (
                    trade_date DATE, instrument_id VARCHAR,
                    pre_close DOUBLE, up_limit DOUBLE, down_limit DOUBLE, limit_status VARCHAR
                )
                """
            )

        flag_files = _find_parquets(cfg.qdc_root, "cn_limit_flag/flag/full")
        if flag_files:
            con.execute(
                f"""
                CREATE TEMP TABLE lim_flag_src AS
                SELECT
                    CAST(date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(limit_up AS INTEGER) AS flag_limit_up,
                    CAST(limit_down AS INTEGER) AS flag_limit_down
                FROM read_parquet({_parquet_list_sql(flag_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                  AND EXTRACT(YEAR FROM CAST(date AS DATE)) = {int(year)}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY limit_up DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE lim_flag_src (
                    trade_date DATE, instrument_id VARCHAR,
                    flag_limit_up INTEGER, flag_limit_down INTEGER
                )
                """
            )

        list_files = _find_parquets(cfg.qdc_root, "cn_governance/listing_identity/full")
        if list_files:
            con.execute(
                f"""
                CREATE TEMP TABLE list_src AS
                SELECT
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(name AS VARCHAR) AS stock_name,
                    TRY_CAST(listing_date AS DATE) AS list_date
                FROM read_parquet({_parquet_list_sql(list_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY listing_date ASC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                "CREATE TEMP TABLE list_src (instrument_id VARCHAR, stock_name VARCHAR, list_date DATE)"
            )

        # 10. Optional behavioral A-share columns (mainflow, margin, chips)
        mf_files = _find_parquets(cfg.qdc_root, "cn_mainflow_1d/full", year=year)
        if mf_files:
            con.execute(
                f"""
                CREATE TEMP TABLE mf_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(today_main_net_inflow AS DOUBLE) AS main_net_inflow,
                    CAST(today_main_net_inflow_ratio AS DOUBLE) AS main_net_inflow_ratio
                FROM read_parquet({_parquet_list_sql(mf_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY main_net_inflow DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE mf_src (
                    trade_date DATE, instrument_id VARCHAR,
                    main_net_inflow DOUBLE, main_net_inflow_ratio DOUBLE
                )
                """
            )

        mg_files = _find_parquets(cfg.qdc_root, "cn_margin/margin_detail/full", year=year)
        if mg_files:
            con.execute(
                f"""
                CREATE TEMP TABLE mg_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('symbol')} AS instrument_id,
                    CAST(margin_balance AS DOUBLE) AS margin_balance,
                    CAST(short_sell_balance AS DOUBLE) AS short_sell_balance
                FROM read_parquet({_parquet_list_sql(mg_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('symbol'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY margin_balance DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE mg_src (
                    trade_date DATE, instrument_id VARCHAR,
                    margin_balance DOUBLE, short_sell_balance DOUBLE
                )
                """
            )

        chip_files = _find_parquets(cfg.qdc_root, "cn_chips/cyq_perf/full", year=year)
        if chip_files:
            con.execute(
                f"""
                CREATE TEMP TABLE chip_src AS
                SELECT
                    CAST(trade_date AS DATE) AS trade_date,
                    {_norm_symbol_sql('ts_code')} AS instrument_id,
                    CAST(winner_rate AS DOUBLE) AS chip_winner_rate,
                    CAST(cost_50pct AS DOUBLE) AS chip_cost_50pct
                FROM read_parquet({_parquet_list_sql(chip_files)}, union_by_name=true)
                WHERE {_is_a_share_sql(_norm_symbol_sql('ts_code'))}
                QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_date ORDER BY chip_winner_rate DESC NULLS LAST) = 1
                """
            )
        else:
            con.execute(
                """
                CREATE TEMP TABLE chip_src (
                    trade_date DATE, instrument_id VARCHAR,
                    chip_winner_rate DOUBLE, chip_cost_50pct DOUBLE
                )
                """
            )

        # 11. Assemble final PIT daily panel with strict ASOF & range joins
        w_select = ", ".join(f"ic.{wcol}" for _, (_, _, wcol) in BROAD_INDEX_SPECS.items())

        tmp_path = cfg.pit_panels_dir / f".{year}.parquet.tmp"
        if tmp_path.exists():
            tmp_path.unlink()

        assemble_sql = f"""
        COPY (
            WITH step_asof AS (
                SELECT
                    b.*,
                    fi.fin_notice_date,
                    fi.fin_report_date,
                    fi.fin_roe_jq,
                    fi.fin_roe_kcjq,
                    fi.fin_eps_jb,
                    fi.fin_bps,
                    fi.fin_rev_yoy,
                    fi.fin_np_yoy,
                    fi.fin_gross_margin,
                    fi.fin_net_margin,
                    fi.fin_debt_to_assets,
                    fi.fin_roic,
                    si.stmt_notice_date,
                    si.stmt_report_date,
                    si.stmt_total_operate_income,
                    si.stmt_rev_yoy,
                    si.stmt_netprofit,
                    si.stmt_np_yoy,
                    sb.stmt_total_assets,
                    sb.stmt_total_liabilities,
                    sb.stmt_parent_equity,
                    ee.est_visible_from,
                    ee.est_event_eps,
                    ee.est_event_prev_eps,
                    ee.est_event_count,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l1_code ELSE NULL
                    END AS sw_l1_code,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l1_name ELSE NULL
                    END AS sw_l1_name,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l2_code ELSE NULL
                    END AS sw_l2_code,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l2_name ELSE NULL
                    END AS sw_l2_name,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l3_code ELSE NULL
                    END AS sw_l3_code,
                    CASE
                        WHEN sw.in_date_d IS NOT NULL AND (sw.out_date_d IS NULL OR b.trade_date < sw.out_date_d)
                            THEN sw.sw_l3_name ELSE NULL
                    END AS sw_l3_name
                FROM base_adj b
                ASOF LEFT JOIN fin_ind_src fi
                  ON b.instrument_id = fi.instrument_id
                 AND b.trade_date >= fi.fin_notice_date
                ASOF LEFT JOIN stmt_inc_src si
                  ON b.instrument_id = si.instrument_id
                 AND b.trade_date >= si.stmt_notice_date
                ASOF LEFT JOIN stmt_bal_src sb
                  ON b.instrument_id = sb.instrument_id
                 AND b.trade_date >= sb.bal_notice_date
                ASOF LEFT JOIN est_ev_src ee
                  ON b.instrument_id = ee.instrument_id
                 AND b.trade_date >= ee.est_visible_from
                ASOF LEFT JOIN sw_hist_src sw
                  ON b.instrument_id = sw.instrument_id
                 AND b.trade_date >= sw.in_date_d
            ),
            step_joined AS (
                SELECT
                    STRFTIME(a.trade_date, '%Y-%m-%d') AS trade_day,
                    a.trade_date,
                    'cn_stock'::VARCHAR AS asset_class,
                    a.instrument_id,
                    li.stock_name,
                    STRFTIME(li.list_date, '%Y-%m-%d') AS list_date,
                    CASE
                        WHEN li.list_date IS NOT NULL THEN DATEDIFF('day', li.list_date, a.trade_date)::INTEGER
                        ELSE NULL
                    END AS listed_days,
                    a.open,
                    a.high,
                    a.low,
                    a.close,
                    a.volume_shares,
                    a.amount_yuan,
                    a.hfq_factor,
                    a.hfq_open,
                    a.hfq_high,
                    a.hfq_low,
                    a.hfq_close,
                    COALESCE(
                        CASE
                            WHEN LAG(a.hfq_close) OVER (PARTITION BY a.instrument_id ORDER BY a.trade_date) > 0
                                THEN (a.hfq_close / LAG(a.hfq_close) OVER (PARTITION BY a.instrument_id ORDER BY a.trade_date)) - 1.0
                            ELSE NULL
                        END,
                        CASE
                            WHEN lm.pre_close > 0 THEN (a.close / lm.pre_close) - 1.0
                            ELSE NULL
                        END
                    ) AS ret_1d,
                    v.market_cap,
                    v.circulating_market_cap,
                    v.total_shares,
                    v.circulating_shares,
                    fl.float_shares,
                    fl.free_float_shares,
                    CASE
                        WHEN fl.free_float_shares > 0 THEN a.volume_shares / fl.free_float_shares
                        WHEN v.circulating_shares > 0 THEN a.volume_shares / v.circulating_shares
                        ELSE NULL
                    END AS turnover_free,
                    v.pe_ttm,
                    v.pe_static,
                    v.pb,
                    v.ps_ttm,
                    v.peg,
                    v.pcf,
                    v.pe_ttm_excl_nonrecurring,
                    v.pb_lyr,
                    v.dividend_yield_ttm,
                    v.dividend_yield_lfy,
                    STRFTIME(a.fin_notice_date, '%Y-%m-%d') AS fin_notice_date,
                    STRFTIME(a.fin_report_date, '%Y-%m-%d') AS fin_report_date,
                    a.fin_roe_jq,
                    a.fin_roe_kcjq,
                    a.fin_eps_jb,
                    a.fin_bps,
                    COALESCE(a.fin_rev_yoy, a.stmt_rev_yoy) AS fin_rev_yoy,
                    COALESCE(a.fin_np_yoy, a.stmt_np_yoy) AS fin_np_yoy,
                    a.fin_gross_margin,
                    a.fin_net_margin,
                    a.fin_debt_to_assets,
                    a.fin_roic,
                    STRFTIME(a.stmt_notice_date, '%Y-%m-%d') AS stmt_notice_date,
                    STRFTIME(a.stmt_report_date, '%Y-%m-%d') AS stmt_report_date,
                    a.stmt_total_operate_income,
                    a.stmt_netprofit,
                    a.stmt_total_assets,
                    a.stmt_total_liabilities,
                    a.stmt_parent_equity,
                    STRFTIME(a.est_visible_from, '%Y-%m-%d') AS est_visible_from,
                    a.est_event_eps,
                    a.est_event_prev_eps,
                    a.est_event_count,
                    ed.eps_fy1,
                    ed.eps_fy2,
                    ed.eps_fwd12m,
                    ed.eps_fy1_rev_1m,
                    ed.eps_fy1_rev_3m,
                    ed.eps_fy1_growth,
                    ed.rating_score,
                    ed.rating_bullish_ratio,
                    ed.tp_median,
                    a.sw_l1_code,
                    a.sw_l1_name,
                    a.sw_l2_code,
                    a.sw_l2_name,
                    a.sw_l3_code,
                    a.sw_l3_name,
                    'month_end_ffill'::VARCHAR AS index_cons_mode,
                    STRFTIME(ds.index_cons_asof_date, '%Y-%m-%d') AS index_cons_asof_date,
                    {w_select},
                    lm.pre_close,
                    lm.up_limit,
                    lm.down_limit,
                    lm.limit_status,
                    CASE
                        WHEN EXISTS (
                            SELECT 1 FROM st_src st
                            WHERE st.instrument_id = a.instrument_id
                              AND st.st_start <= a.trade_date
                              AND (st.st_end IS NULL OR a.trade_date <= st.st_end)
                        ) THEN 1 ELSE 0
                    END::TINYINT AS is_st,
                    CASE
                        WHEN EXISTS (
                            SELECT 1 FROM susp_src sp
                            WHERE sp.instrument_id = a.instrument_id
                              AND sp.suspend_date <= a.trade_date
                              AND (sp.resume_date IS NULL OR a.trade_date < sp.resume_date)
                        ) OR a.volume_shares IS NULL OR a.volume_shares <= 0 THEN 1 ELSE 0
                    END::TINYINT AS is_suspended,
                    CASE
                        WHEN (lm.up_limit IS NOT NULL AND a.close >= lm.up_limit - 1e-6)
                             OR COALESCE(lf.flag_limit_up, 0) = 1 THEN 1 ELSE 0
                    END::TINYINT AS is_limit_up,
                    CASE
                        WHEN (lm.down_limit IS NOT NULL AND a.close <= lm.down_limit + 1e-6)
                             OR COALESCE(lf.flag_limit_down, 0) = 1 THEN 1 ELSE 0
                    END::TINYINT AS is_limit_down,
                    mf.main_net_inflow,
                    mf.main_net_inflow_ratio,
                    mg.margin_balance,
                    mg.short_sell_balance,
                    ch.chip_winner_rate,
                    ch.chip_cost_50pct
                FROM step_asof a
                LEFT JOIN val_src v
                  ON a.instrument_id = v.instrument_id AND a.trade_date = v.trade_date
                LEFT JOIN float_src fl
                  ON a.instrument_id = fl.instrument_id AND a.trade_date = fl.trade_date
                LEFT JOIN est_daily_src ed
                  ON a.instrument_id = ed.instrument_id AND a.trade_date = ed.trade_date
                LEFT JOIN trade_day_index_snap ds
                  ON a.trade_date = ds.trade_date
                LEFT JOIN idx_cons_pivot ic
                  ON ds.index_cons_asof_date = ic.snap_date AND a.instrument_id = ic.instrument_id
                LEFT JOIN lim_src lm
                  ON a.instrument_id = lm.instrument_id AND a.trade_date = lm.trade_date
                LEFT JOIN lim_flag_src lf
                  ON a.instrument_id = lf.instrument_id AND a.trade_date = lf.trade_date
                LEFT JOIN list_src li
                  ON a.instrument_id = li.instrument_id
                LEFT JOIN mf_src mf
                  ON a.instrument_id = mf.instrument_id AND a.trade_date = mf.trade_date
                LEFT JOIN mg_src mg
                  ON a.instrument_id = mg.instrument_id AND a.trade_date = mg.trade_date
                LEFT JOIN chip_src ch
                  ON a.instrument_id = ch.instrument_id AND a.trade_date = ch.trade_date
            )
            SELECT
                * EXCLUDE (trade_date),
                CASE
                    WHEN is_limit_up = 1
                     AND open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND close IS NOT NULL
                     AND ABS(high - low) < 1e-6 AND ABS(open - close) < 1e-6
                    THEN 1 ELSE 0
                END::TINYINT AS is_one_word_limit_up,
                CASE
                    WHEN is_limit_down = 1
                     AND open IS NOT NULL AND high IS NOT NULL AND low IS NOT NULL AND close IS NOT NULL
                     AND ABS(high - low) < 1e-6 AND ABS(open - close) < 1e-6
                    THEN 1 ELSE 0
                END::TINYINT AS is_one_word_limit_down,
                CASE
                    WHEN is_suspended = 0 AND close IS NOT NULL AND close > 0
                     AND volume_shares IS NOT NULL AND volume_shares > 0
                    THEN 1 ELSE 0
                END::TINYINT AS is_tradable
            FROM step_joined
            ORDER BY trade_day, instrument_id
        ) TO {_sql_quote(tmp_path.resolve().as_posix())} (FORMAT PARQUET, COMPRESSION ZSTD)
        """
        con.execute(assemble_sql)
        os.replace(tmp_path, out_path)
    finally:
        con.close()

    summary = _summarize_existing_panel(out_path, year=year, reused=False, elapsed=perf_counter() - t0)
    _update_manifest(cfg, summary)
    return summary


def _summarize_existing_panel(
    out_path: Path,
    *,
    year: int,
    reused: bool,
    elapsed: float,
) -> dict[str, Any]:
    con = duckdb.connect(":memory:")
    try:
        row = con.execute(
            f"""
            SELECT
                COUNT(*)::BIGINT,
                COUNT(DISTINCT instrument_id)::INTEGER,
                COUNT(DISTINCT trade_day)::INTEGER,
                MIN(trade_day),
                MAX(trade_day)
            FROM read_parquet({_sql_quote(out_path.resolve().as_posix())})
            """
        ).fetchone()
    finally:
        con.close()
    return {
        "year": int(year),
        "parquet_path": str(out_path.resolve()),
        "file_size_bytes": out_path.stat().st_size,
        "row_count": int(row[0]),
        "instrument_count": int(row[1]),
        "trading_days": int(row[2]),
        "min_trade_day": str(row[3]) if row[3] else None,
        "max_trade_day": str(row[4]) if row[4] else None,
        "index_cons_mode": "month_end_ffill",
        "reused": reused,
        "elapsed_seconds": round(elapsed, 3),
        "built_at": utc_now_iso(),
    }


def _update_manifest(cfg: QuantStudioConfig, year_summary: dict[str, Any]) -> None:
    manifest_path = cfg.pit_panels_dir / "manifest.json"
    existing: dict[str, Any] = {"years": {}, "index_cons_mode": "month_end_ffill"}
    if manifest_path.is_file():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {"years": {}, "index_cons_mode": "month_end_ffill"}
    years_map = existing.setdefault("years", {})
    years_map[str(year_summary["year"])] = year_summary
    existing["updated_at"] = utc_now_iso()
    existing["index_cons_mode"] = "month_end_ffill"
    tmp = cfg.pit_panels_dir / ".manifest.json.tmp"
    tmp.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, manifest_path)


def build_all_available_pit_panels(
    *,
    config: QuantStudioConfig | None = None,
    years: Sequence[int] | None = None,
    overwrite: bool = True,
) -> list[dict[str, Any]]:
    """Build PIT daily panels for requested years (or all discovered QDCData years)."""
    cfg = config or get_quant_config()
    target_years = list(years) if years is not None else discover_available_years(cfg.qdc_root)
    if not target_years:
        raise FileNotFoundError(f"No QDCData cn_daily_full years discovered under {cfg.qdc_root}")
    results: list[dict[str, Any]] = []
    for y in sorted(set(int(v) for v in target_years)):
        results.append(build_pit_panel_for_year(y, config=cfg, overwrite=overwrite))
    return results
