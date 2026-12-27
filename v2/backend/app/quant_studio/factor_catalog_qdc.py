"""QDC native 300+ benchmark factor catalog & 8 built-in Lite-Barra base style factors."""
from __future__ import annotations

import os
from pathlib import Path
from time import perf_counter
from typing import Any, Sequence

import duckdb
import numpy as np
import polars as pl
import pyarrow.parquet as pq

from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.pit_builder import _is_a_share_sql, _norm_symbol_sql, _sql_quote

# Metadata describing QDCData native SKUs indexed directly (zero copy) as benchmark factors
QDC_NATIVE_SKU_SPECS: list[dict[str, Any]] = [
    {
        "sku": "cn_factor_daily",
        "rel_dir": "cn_factor_daily/full",
        "category": "technical",
        "date_col": "trade_date",
        "symbol_col": "ts_code",
        "pit_mode": "daily",
        "exclude_cols": {"ts_code", "trade_date"},
        "description": "QDC 每日技术与量价因子（183 列，含 bfq/hfq）",
    },
    {
        "sku": "cn_valuation_1d",
        "rel_dir": "cn_valuation_1d/full",
        "category": "valuation",
        "date_col": "trade_date",
        "symbol_col": "symbol",
        "pit_mode": "daily",
        "exclude_cols": {"trade_date", "symbol", "dividend_yield_lfy_status", "dividend_yield_ttm_status"},
        "description": "QDC 日级估值与股息率（45 列）",
    },
    {
        "sku": "cn_financial_indicator",
        "rel_dir": "cn_financial_indicator/full",
        "category": "fundamental",
        "date_col": "NOTICE_DATE",
        "symbol_col": "SECUCODE",
        "pit_mode": "asof_notice_date",
        "exclude_cols": {
            "SECUCODE", "SECURITY_CODE", "SECURITY_NAME_ABBR", "ORG_CODE", "ORG_TYPE",
            "REPORT_DATE", "REPORT_TYPE", "REPORT_DATE_NAME", "SECURITY_TYPE_CODE",
            "NOTICE_DATE", "UPDATE_DATE", "CURRENCY", "REPORT_YEAR", "IS_BZ",
        },
        "description": "QDC 财务指标（141 列，严格按 NOTICE_DATE ASOF PIT 对齐）",
    },
    {
        "sku": "cn_estimates_consensus",
        "rel_dir": "cn_estimates/consensus_pit_daily/full",
        "category": "analyst",
        "date_col": "trade_date",
        "symbol_col": "symbol",
        "pit_mode": "daily",
        "exclude_cols": {
            "trade_date", "symbol", "stock_code", "fy1", "latest_report_date",
            "eps_fy0_source", "eps_fy0_date",
        },
        "description": "QDC 分析师一致预期日频 PIT 面板（25 列）",
    },
    {
        "sku": "cn_mainflow_1d",
        "rel_dir": "cn_mainflow_1d/full",
        "category": "flow",
        "date_col": "trade_date",
        "symbol_col": "symbol",
        "pit_mode": "daily",
        "exclude_cols": {"trade_date", "symbol", "name"},
        "description": "QDC 五档主力资金日频流向（15 列）",
    },
    {
        "sku": "cn_chips_perf",
        "rel_dir": "cn_chips/cyq_perf/full",
        "category": "chips",
        "date_col": "trade_date",
        "symbol_col": "ts_code",
        "pit_mode": "daily",
        "exclude_cols": {"ts_code", "trade_date", "quality_flags"},
        "description": "QDC 筹码胜率与成本分布分位（18 列）",
    },
    {
        "sku": "cn_auction_1d",
        "rel_dir": "cn_auction_1d/full",
        "category": "auction",
        "date_col": "trade_date",
        "symbol_col": "symbol",
        "pit_mode": "daily",
        "exclude_cols": {"trade_date", "symbol", "name"},
        "description": "QDC 开盘集合竞价量价特征（15 列）",
    },
    {
        "sku": "cn_margin_detail",
        "rel_dir": "cn_margin/margin_detail/full",
        "category": "margin",
        "date_col": "trade_date",
        "symbol_col": "symbol",
        "pit_mode": "daily",
        "exclude_cols": {"trade_date", "exchange", "symbol", "name"},
        "description": "QDC 两融明细余额与净买入（12 列）",
    },
]

LITE_BARRA_STYLE_SPECS: list[dict[str, Any]] = [
    {
        "factor_id": "style_size",
        "name": "市值 · 总市值规模",
        "category": "style_barra",
        "hypothesis": "总市值自然对数 ln(market_cap)；方向 -1 表示小盘优先，+1 表示大盘优先",
        "direction": -1,
    },
    {
        "factor_id": "style_beta",
        "name": "贝塔 · 大盘弹性(60日)",
        "category": "style_barra",
        "hypothesis": "60日滚动个股收益对沪深300指数收益的 OLS Beta（纯历史窗口）",
        "direction": 1,
    },
    {
        "factor_id": "style_momentum",
        "name": "动量 · 中期趋势(60日剔5日)",
        "category": "style_barra",
        "hypothesis": "60日后复权累计对数收益（剔除近5日短期反转，纯历史窗口）",
        "direction": 1,
    },
    {
        "factor_id": "style_resvol",
        "name": "低波 · 残差波动率(20日)",
        "category": "style_barra",
        "hypothesis": "20日滚动特质收益标准差（ret_1d - beta * index_ret）；方向 -1 表示低波优先",
        "direction": -1,
    },
    {
        "factor_id": "style_value_bp",
        "name": "估值 · 低市净率(1/PB)",
        "category": "style_barra",
        "hypothesis": "账面市值比 1/PB（越大越便宜；PB <= 0 置 NULL，遵循 ADR-02）",
        "direction": 1,
    },
    {
        "factor_id": "style_liquidity",
        "name": "流动性 · 自由换手率(20日)",
        "category": "style_barra",
        "hypothesis": "20日自由流通换手率均值的自然对数；方向 -1 表示低换手优先",
        "direction": -1,
    },
    {
        "factor_id": "style_growth",
        "name": "成长 · 营收净利同比增速",
        "category": "style_barra",
        "hypothesis": "PIT 营收同比与归母净利润同比截面标准化等权合成（严格按 notice_date <= trade_day）",
        "direction": 1,
    },
    {
        "factor_id": "style_earnings_yield",
        "name": "估值 · 盈利收益率(1/PE)",
        "category": "style_barra",
        "hypothesis": "盈利收益率 EP = 1/PE_TTM（越大越便宜；PE_TTM 缺失或为 0 置 NULL）",
        "direction": 1,
    },
]

LITE_BARRA_STYLE_IDS: tuple[str, ...] = tuple(s["factor_id"] for s in LITE_BARRA_STYLE_SPECS)

# 12 positive-oriented, strictly causal PIT classic prebuilt factors (direction=+1 means higher=better)
CLASSIC_PREBUILT_FACTOR_SPECS: list[dict[str, Any]] = [
    {
        "factor_id": "classic_roic_quality",
        "name": "质量 · 高投入资本回报(ROIC)",
        "category": "quality",
        "hypothesis": "PIT 投入资本回报率 fin_roic（越高代表资本赚钱效率越强，大容量价值核心指标）",
        "direction": 1,
    },
    {
        "factor_id": "classic_gross_margin",
        "name": "质量 · 高毛利率护城河",
        "category": "quality",
        "hypothesis": "PIT 销售毛利率 fin_gross_margin（越高代表产品议价权与竞争壁垒越厚）",
        "direction": 1,
    },
    {
        "factor_id": "classic_roe_deducted",
        "name": "质量 · 高扣非ROE",
        "category": "quality",
        "hypothesis": "PIT 扣非加权净资产收益率 fin_roe_kcjq（剔除非经常性损益后的真实股东回报率）",
        "direction": 1,
    },
    {
        "factor_id": "classic_low_debt",
        "name": "稳健 · 低资产负债率",
        "category": "quality",
        "hypothesis": "负资产负债率 -fin_debt_to_assets（已正向化：越高代表杠杆越低、财务越稳健）",
        "direction": 1,
    },
    {
        "factor_id": "classic_dividend_yield",
        "name": "红利 · 高股息率(TTM)",
        "category": "dividend",
        "hypothesis": "过去 12 个月滚动股息率 dividend_yield_ttm（现金分红回报锚，弱市防御利器）",
        "direction": 1,
    },
    {
        "factor_id": "classic_low_ps",
        "name": "估值 · 低市销率(1/PS)",
        "category": "valuation",
        "hypothesis": "营收市值比 1/ps_ttm（已正向化：越高代表单位市值对应营收越厚、估值越便宜）",
        "direction": 1,
    },
    {
        "factor_id": "classic_low_vol_120d",
        "name": "低波 · 120日低波动",
        "category": "low_vol",
        "hypothesis": "过去 120 个交易日日收益率标准差的相反数 -std_120d(ret_1d)（已正向化：越高越稳健低波）",
        "direction": 1,
    },
    {
        "factor_id": "classic_turnover_shrink_20d",
        "name": "拥挤 · 缩量低换手(反过热)",
        "category": "volume_price",
        "hypothesis": "当日自由换手率相对近 20 日均值的比值取负 -DAVOL20（已正向化：越高越不拥挤、规避高位接盘）",
        "direction": 1,
    },
    {
        "factor_id": "classic_rev_20d",
        "name": "反转 · 20日超跌反转",
        "category": "reversal",
        "hypothesis": "过去 20 个交易日后复权对数涨幅取负 -ln(close_t / close_{t-20})（已正向化：越高代表短期超跌越充分）",
        "direction": 1,
    },
    {
        "factor_id": "classic_analyst_rev_3m",
        "name": "景气 · 分析师预期上修(3月)",
        "category": "analyst",
        "hypothesis": "严格 PIT 一致预期 FY1 EPS 近 3 个月上调幅度 eps_fy1_rev_3m（捕捉基本面景气加速）",
        "direction": 1,
    },
    {
        "factor_id": "classic_analyst_growth",
        "name": "成长 · 预期盈利高增速",
        "category": "analyst",
        "hypothesis": "严格 PIT 分析师一致预期 FY1 盈利增速 eps_fy1_growth（前瞻成长景气度）",
        "direction": 1,
    },
    {
        "factor_id": "classic_chip_overhang_cgo",
        "name": "筹码 · 筹码盈利安全垫(CGO)",
        "category": "chips",
        "hypothesis": "行为金融资本利得突出量 (close - chip_cost_50pct) / chip_cost_50pct（越高代表持仓筹码浮盈安全垫越厚、抛压越轻）",
        "direction": 1,
    },
]

CLASSIC_PREBUILT_FACTOR_IDS: tuple[str, ...] = tuple(s["factor_id"] for s in CLASSIC_PREBUILT_FACTOR_SPECS)


def _is_numeric_arrow_type(type_str: str) -> bool:
    t = type_str.lower()
    return any(k in t for k in ("double", "float", "int", "decimal"))


def index_qdc_native_catalog(config: QuantStudioConfig | None = None) -> list[dict[str, Any]]:
    """Scan read-only QDCData Parquet footers to catalog all 300+ native numeric benchmark columns."""
    cfg = config or get_quant_config()
    entries: list[dict[str, Any]] = []
    for spec in QDC_NATIVE_SKU_SPECS:
        folder = cfg.qdc_root / spec["rel_dir"]
        if not folder.is_dir():
            continue
        files = sorted(folder.glob("*.parquet"))
        if not files:
            continue
        pf = pq.ParquetFile(files[0])
        exclude = set(spec["exclude_cols"])
        for field in pf.schema_arrow:
            if field.name in exclude:
                continue
            if not _is_numeric_arrow_type(str(field.type)):
                continue
            entries.append(
                {
                    "factor_id": f"qdc_{spec['sku']}__{field.name.lower()}",
                    "sku": spec["sku"],
                    "column": field.name,
                    "dtype": str(field.type),
                    "category": spec["category"],
                    "pit_mode": spec["pit_mode"],
                    "name": f"{spec['sku']}.{field.name}",
                    "description": spec["description"],
                    "compute_mode": "qdc_native",
                    "source_kind": "qdc_native",
                }
            )
    return entries


def extract_qdc_native_factor(
    sku: str,
    column: str,
    provider: QdcDuckDbPanelProvider,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> pl.DataFrame:
    """Zero-copy extract a single native QDC column as ``(trade_day, instrument_id, raw_value)``."""
    spec_map = {s["sku"]: s for s in QDC_NATIVE_SKU_SPECS}
    if sku not in spec_map:
        raise ValueError(f"Unknown QDC native SKU: {sku}")
    spec = spec_map[sku]
    folder = provider.config.qdc_root / spec["rel_dir"]
    files = sorted(folder.glob("*.parquet")) if folder.is_dir() else []
    if not files:
        raise FileNotFoundError(f"No parquet files found for QDC SKU '{sku}' under {folder}")

    pf = pq.ParquetFile(files[0])
    available_cols = set(pf.schema_arrow.names)
    if column not in available_cols:
        raise ValueError(f"Column '{column}' not found in QDC SKU '{sku}'")

    # Safe quoted identifier for DuckDB
    col_ident = '"' + column.replace('"', '""') + '"'
    sym_ident = '"' + spec["symbol_col"].replace('"', '""') + '"'
    date_ident = '"' + spec["date_col"].replace('"', '""') + '"'
    paths_sql = "[" + ", ".join(_sql_quote(p.resolve().as_posix()) for p in files) + "]"

    con = duckdb.connect(":memory:")
    try:
        if spec["pit_mode"] == "asof_notice_date":
            # Align strictly against PIT panel (trade_day, instrument_id) using ASOF notice_date <= trade_day
            pit_keys = provider.get_panel(
                start_date=start_date,
                end_date=end_date,
                columns=["trade_day", "instrument_id"],
            )
            if pit_keys.is_empty():
                return pl.DataFrame(
                    schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64}
                )
            con.register("pit_keys_df", pit_keys.to_arrow())
            arrow_tbl = con.sql(
                f"""
                WITH src AS (
                    SELECT
                        {_norm_symbol_sql(sym_ident)} AS instrument_id,
                        TRY_CAST(LEFT(CAST({date_ident} AS VARCHAR), 10) AS DATE) AS eff_d,
                        TRY_CAST({col_ident} AS DOUBLE) AS raw_value
                    FROM read_parquet({paths_sql}, union_by_name=true)
                ),
                clean_src AS (
                    SELECT instrument_id, eff_d, raw_value
                    FROM src
                    WHERE {_is_a_share_sql('instrument_id')}
                      AND eff_d IS NOT NULL
                    QUALIFY ROW_NUMBER() OVER (PARTITION BY instrument_id, eff_d ORDER BY raw_value DESC NULLS LAST) = 1
                ),
                keys AS (
                    SELECT trade_day, CAST(trade_day AS DATE) AS td, instrument_id FROM pit_keys_df
                )
                SELECT
                    k.trade_day,
                    k.instrument_id,
                    CASE WHEN isfinite(s.raw_value) THEN s.raw_value ELSE NULL END AS raw_value
                FROM keys k
                ASOF LEFT JOIN clean_src s
                  ON k.instrument_id = s.instrument_id
                 AND k.td >= s.eff_d
                ORDER BY k.trade_day, k.instrument_id
                """
            ).to_arrow_table()
            return pl.from_arrow(arrow_tbl)

        # Daily SKU direct extraction
        where_clauses = [_is_a_share_sql("instrument_id"), "trade_day IS NOT NULL"]
        if start_date:
            where_clauses.append(f"trade_day >= {_sql_quote(str(start_date)[:10])}")
        if end_date:
            where_clauses.append(f"trade_day <= {_sql_quote(str(end_date)[:10])}")

        arrow_tbl = con.sql(
            f"""
            WITH raw AS (
                SELECT
                    STRFTIME(TRY_CAST(LEFT(CAST({date_ident} AS VARCHAR), 10) AS DATE), '%Y-%m-%d') AS trade_day,
                    {_norm_symbol_sql(sym_ident)} AS instrument_id,
                    TRY_CAST({col_ident} AS DOUBLE) AS val
                FROM read_parquet({paths_sql}, union_by_name=true)
            )
            SELECT
                trade_day,
                instrument_id,
                CASE WHEN isfinite(val) THEN val ELSE NULL END AS raw_value
            FROM raw
            WHERE {' AND '.join(where_clauses)}
            QUALIFY ROW_NUMBER() OVER (PARTITION BY trade_day, instrument_id ORDER BY raw_value DESC NULLS LAST) = 1
            ORDER BY trade_day, instrument_id
            """
        ).to_arrow_table()
        return pl.from_arrow(arrow_tbl)
    finally:
        con.close()


def _cs_zscore_expr(col_name: str, alias: str) -> pl.Expr:
    c = pl.col(col_name)
    mean_c = c.mean().over("trade_day")
    std_c = c.std().over("trade_day")
    return (
        pl.when(c.is_finite() & std_c.is_finite() & (std_c > 1e-12))
        .then((c - mean_c) / std_c)
        .otherwise(None)
        .alias(alias)
    )


def compute_lite_barra_styles(
    provider: QdcDuckDbPanelProvider,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    panel: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Compute all 8 Lite-Barra base style factors strictly without lookahead (ADR-02 / ADR-18)."""
    needed_cols = [
        "trade_day",
        "instrument_id",
        "hfq_close",
        "ret_1d",
        "market_cap",
        "pb",
        "pe_ttm",
        "turnover_free",
        "fin_rev_yoy",
        "fin_np_yoy",
    ]
    df = (
        panel.select([c for c in needed_cols if c in panel.columns])
        if panel is not None
        else provider.get_panel(start_date=start_date, end_date=end_date, columns=needed_cols)
    )
    if df.is_empty():
        return pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                **{s: pl.Float64 for s in LITE_BARRA_STYLE_IDS},
            }
        )

    # Ensure optional columns exist as null float64
    for col in needed_cols[2:]:
        if col not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias(col))

    # Join benchmark index return (000300.XSHG); if absent (mini synthetic fixture), use market mean ret_1d
    idx_df = provider.get_index_returns("000300.XSHG", start_date=start_date, end_date=end_date)
    if not idx_df.is_empty() and idx_df["index_ret"].null_count() < idx_df.height:
        df = df.join(idx_df.select(["trade_day", "index_ret"]), on="trade_day", how="left")
    else:
        mkt = df.group_by("trade_day").agg(pl.col("ret_1d").mean().alias("index_ret"))
        df = df.join(mkt, on="trade_day", how="left")

    df = df.sort(["instrument_id", "trade_day"])

    # Vectorized strictly backward rolling stats per instrument_id
    # Beta (60d rolling, min_samples=20): cov(r, rm) / var(rm)
    # Using E[r*rm] - E[r]*E[rm] over rolling window
    df = df.with_columns(
        (pl.col("ret_1d") * pl.col("index_ret")).alias("_r_rm"),
        (pl.col("index_ret") * pl.col("index_ret")).alias("_rm2"),
    )

    win_beta = 60
    min_beta = 15
    df = df.with_columns(
        pl.col("ret_1d").rolling_mean(window_size=win_beta, min_samples=min_beta).over("instrument_id").alias("_mr"),
        pl.col("index_ret").rolling_mean(window_size=win_beta, min_samples=min_beta).over("instrument_id").alias("_mm"),
        pl.col("_r_rm").rolling_mean(window_size=win_beta, min_samples=min_beta).over("instrument_id").alias("_mrm"),
        pl.col("_rm2").rolling_mean(window_size=win_beta, min_samples=min_beta).over("instrument_id").alias("_mm2"),
        # Momentum: 60d log return skipping latest 5d (fallback to 20d skipping 1d for early window)
        pl.col("hfq_close").shift(5).over("instrument_id").alias("_c5"),
        pl.col("hfq_close").shift(65).over("instrument_id").alias("_c65"),
        pl.col("hfq_close").shift(1).over("instrument_id").alias("_c1"),
        pl.col("hfq_close").shift(21).over("instrument_id").alias("_c21"),
        # Liquidity: 20d mean turnover_free
        pl.col("turnover_free").rolling_mean(window_size=20, min_samples=5).over("instrument_id").alias("_turn20"),
    )

    df = df.with_columns(
        # 1. Size
        pl.when(pl.col("market_cap").is_finite() & (pl.col("market_cap") > 0))
        .then(pl.col("market_cap").log())
        .otherwise(None)
        .alias("style_size"),
        # 2. Beta
        pl.when((pl.col("_mm2") - pl.col("_mm") * pl.col("_mm")) > 1e-10)
        .then(
            ((pl.col("_mrm") - pl.col("_mr") * pl.col("_mm")) / (pl.col("_mm2") - pl.col("_mm") * pl.col("_mm")))
            .clip(-5.0, 5.0)
        )
        .otherwise(None)
        .alias("style_beta"),
        # 3. Momentum
        pl.when(pl.col("_c5").is_finite() & pl.col("_c65").is_finite() & (pl.col("_c5") > 0) & (pl.col("_c65") > 0))
        .then((pl.col("_c5") / pl.col("_c65")).log())
        .when(pl.col("_c1").is_finite() & pl.col("_c21").is_finite() & (pl.col("_c1") > 0) & (pl.col("_c21") > 0))
        .then((pl.col("_c1") / pl.col("_c21")).log())
        .otherwise(None)
        .alias("style_momentum"),
        # 5. Value BP
        pl.when(pl.col("pb").is_finite() & (pl.col("pb") > 0))
        .then(1.0 / pl.col("pb"))
        .otherwise(None)
        .alias("style_value_bp"),
        # 6. Liquidity
        pl.when(pl.col("_turn20").is_finite() & (pl.col("_turn20") > 0))
        .then(pl.col("_turn20").log())
        .otherwise(None)
        .alias("style_liquidity"),
        # 8. Earnings Yield
        pl.when(pl.col("pe_ttm").is_finite() & (pl.col("pe_ttm").abs() > 1e-6))
        .then((1.0 / pl.col("pe_ttm")).clip(-2.0, 2.0))
        .otherwise(None)
        .alias("style_earnings_yield"),
    )

    # 4. Residual volatility (20d rolling std of ret_1d - beta * index_ret, fallback to ret_1d)
    df = df.with_columns(
        pl.when(pl.col("style_beta").is_finite() & pl.col("index_ret").is_finite())
        .then(pl.col("ret_1d") - pl.col("style_beta") * pl.col("index_ret"))
        .otherwise(pl.col("ret_1d"))
        .alias("_resid_ret")
    ).with_columns(
        pl.col("_resid_ret").rolling_std(window_size=20, min_samples=10).over("instrument_id").alias("style_resvol")
    )

    # 7. Growth (cross-sectional standardized composite of PIT fin_rev_yoy & fin_np_yoy)
    df = df.with_columns(
        _cs_zscore_expr("fin_rev_yoy", "_z_rev"),
        _cs_zscore_expr("fin_np_yoy", "_z_np"),
    ).with_columns(
        pl.when(pl.col("_z_rev").is_finite() & pl.col("_z_np").is_finite())
        .then((pl.col("_z_rev") + pl.col("_z_np")) * 0.5)
        .when(pl.col("_z_rev").is_finite())
        .then(pl.col("_z_rev"))
        .when(pl.col("_z_np").is_finite())
        .then(pl.col("_z_np"))
        .otherwise(None)
        .alias("style_growth")
    )

    return df.select(["trade_day", "instrument_id", *LITE_BARRA_STYLE_IDS]).sort(
        ["trade_day", "instrument_id"]
    )


def materialize_lite_barra_styles(
    provider: QdcDuckDbPanelProvider,
    *,
    version: str = "v1",
) -> dict[str, Any]:
    """Compute and atomically cache all 8 Lite-Barra styles into ``quant_lake/factors/style_*/``."""
    t0 = perf_counter()
    provider.config.ensure_lake_dirs()
    styles_df = compute_lite_barra_styles(provider)
    outputs: dict[str, str] = {}
    for style_id in LITE_BARRA_STYLE_IDS:
        sub = styles_df.select(
            "trade_day",
            "instrument_id",
            pl.col(style_id).cast(pl.Float64).alias("raw_value"),
        )
        fdir = provider.config.factors_dir / style_id
        fdir.mkdir(parents=True, exist_ok=True)
        out_path = fdir / f"{version}.parquet"
        tmp_path = fdir / f".{version}.parquet.tmp"
        sub.write_parquet(tmp_path, compression="zstd")
        os.replace(tmp_path, out_path)
        outputs[style_id] = str(out_path.relative_to(provider.config.quant_lake_root).as_posix())
    return {
        "styles": outputs,
        "row_count": styles_df.height,
        "trading_days": int(styles_df["trade_day"].n_unique()) if not styles_df.is_empty() else 0,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "built_at": utc_now_iso(),
    }


def load_cached_lite_barra_styles(
    config: QuantStudioConfig | None = None,
    *,
    style_ids: Sequence[str] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    version: str = "v1",
) -> pl.DataFrame | None:
    """Load cached Lite-Barra style columns as a wide DataFrame if present in quant_lake."""
    cfg = config or get_quant_config()
    targets = list(style_ids) if style_ids else list(LITE_BARRA_STYLE_IDS)
    merged: pl.DataFrame | None = None
    for sid in targets:
        p = cfg.factors_dir / sid / f"{version}.parquet"
        if not p.is_file():
            return None
        lf = pl.scan_parquet(str(p))
        if start_date:
            lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])
        part = lf.select("trade_day", "instrument_id", pl.col("raw_value").alias(sid)).collect()
        if merged is None:
            merged = part
        else:
            merged = merged.join(part, on=["trade_day", "instrument_id"], how="left")
    return merged


def compute_classic_prebuilt_factors(
    provider: QdcDuckDbPanelProvider,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    panel: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Compute all 12 positive-oriented, strictly causal PIT classic prebuilt factors.

    Zero lookahead: every rolling/lagged expression uses strictly <= trade_day observations.
    ADR-02: missing/invalid source values strictly remain NULL (never zero-filled).
    """
    needed_cols = [
        "trade_day",
        "instrument_id",
        "close",
        "hfq_close",
        "ret_1d",
        "turnover_free",
        "ps_ttm",
        "dividend_yield_ttm",
        "fin_roic",
        "fin_gross_margin",
        "fin_roe_kcjq",
        "fin_debt_to_assets",
        "eps_fy1_rev_3m",
        "eps_fy1_growth",
        "chip_cost_50pct",
    ]
    df = (
        panel.select([c for c in needed_cols if c in panel.columns])
        if panel is not None
        else provider.get_panel(start_date=start_date, end_date=end_date, columns=needed_cols)
    )
    if df.is_empty():
        return pl.DataFrame(
            schema={
                "trade_day": pl.Utf8,
                "instrument_id": pl.Utf8,
                **{fid: pl.Float64 for fid in CLASSIC_PREBUILT_FACTOR_IDS},
            }
        )

    for col in needed_cols[2:]:
        if col not in df.columns:
            df = df.with_columns(pl.lit(None, dtype=pl.Float64).alias(col))

    df = df.sort(["instrument_id", "trade_day"]).with_columns(
        pl.col("ret_1d").rolling_std(window_size=120, min_samples=20).over("instrument_id").alias("_vol120"),
        pl.col("turnover_free").rolling_mean(window_size=20, min_samples=5).over("instrument_id").alias("_turn20_ma"),
        pl.col("hfq_close").shift(20).over("instrument_id").alias("_hc20"),
    )

    df = df.with_columns(
        # 1. ROIC
        pl.when(pl.col("fin_roic").is_finite()).then(pl.col("fin_roic").cast(pl.Float64)).otherwise(None).alias("classic_roic_quality"),
        # 2. Gross Margin
        pl.when(pl.col("fin_gross_margin").is_finite()).then(pl.col("fin_gross_margin").cast(pl.Float64)).otherwise(None).alias("classic_gross_margin"),
        # 3. Deducted ROE
        pl.when(pl.col("fin_roe_kcjq").is_finite()).then(pl.col("fin_roe_kcjq").cast(pl.Float64)).otherwise(None).alias("classic_roe_deducted"),
        # 4. Low Debt (-debt_to_assets)
        pl.when(pl.col("fin_debt_to_assets").is_finite() & (pl.col("fin_debt_to_assets") >= 0))
        .then(-pl.col("fin_debt_to_assets").cast(pl.Float64))
        .otherwise(None)
        .alias("classic_low_debt"),
        # 5. Dividend Yield TTM
        pl.when(pl.col("dividend_yield_ttm").is_finite() & (pl.col("dividend_yield_ttm") >= 0))
        .then(pl.col("dividend_yield_ttm").cast(pl.Float64))
        .otherwise(None)
        .alias("classic_dividend_yield"),
        # 6. Low PS (1 / ps_ttm)
        pl.when(pl.col("ps_ttm").is_finite() & (pl.col("ps_ttm") > 1e-6))
        .then((1.0 / pl.col("ps_ttm").cast(pl.Float64)).clip(0.0, 20.0))
        .otherwise(None)
        .alias("classic_low_ps"),
        # 7. Low 120D Volatility (-vol120)
        pl.when(pl.col("_vol120").is_finite() & (pl.col("_vol120") > 0))
        .then(-pl.col("_vol120").cast(pl.Float64))
        .otherwise(None)
        .alias("classic_low_vol_120d"),
        # 8. Turnover Shrink / Anti-Crowding (-turnover_free / ma20)
        pl.when(
            pl.col("turnover_free").is_finite()
            & (pl.col("turnover_free") >= 0)
            & pl.col("_turn20_ma").is_finite()
            & (pl.col("_turn20_ma") > 1e-6)
        )
        .then(-(pl.col("turnover_free") / pl.col("_turn20_ma")).clip(0.0, 10.0))
        .otherwise(None)
        .alias("classic_turnover_shrink_20d"),
        # 9. 20D Reversal (-ln(hfq_close / shift(hfq_close, 20)))
        pl.when(
            pl.col("hfq_close").is_finite()
            & pl.col("_hc20").is_finite()
            & (pl.col("hfq_close") > 0)
            & (pl.col("_hc20") > 0)
        )
        .then(-(pl.col("hfq_close") / pl.col("_hc20")).log())
        .otherwise(None)
        .alias("classic_rev_20d"),
        # 10. Analyst EPS FY1 3M Revision
        pl.when(pl.col("eps_fy1_rev_3m").is_finite())
        .then(pl.col("eps_fy1_rev_3m").cast(pl.Float64))
        .otherwise(None)
        .alias("classic_analyst_rev_3m"),
        # 11. Analyst EPS FY1 Growth
        pl.when(pl.col("eps_fy1_growth").is_finite())
        .then(pl.col("eps_fy1_growth").cast(pl.Float64))
        .otherwise(None)
        .alias("classic_analyst_growth"),
        # 12. Chip Capital Gains Overhang (CGO proxy)
        pl.when(
            pl.col("close").is_finite()
            & pl.col("chip_cost_50pct").is_finite()
            & (pl.col("close") > 0)
            & (pl.col("chip_cost_50pct") > 1e-6)
        )
        .then(((pl.col("close") - pl.col("chip_cost_50pct")) / pl.col("chip_cost_50pct")).clip(-2.0, 2.0))
        .otherwise(None)
        .alias("classic_chip_overhang_cgo"),
    )

    return df.select(["trade_day", "instrument_id", *CLASSIC_PREBUILT_FACTOR_IDS]).sort(
        ["trade_day", "instrument_id"]
    )


def materialize_classic_prebuilt_factors(
    provider: QdcDuckDbPanelProvider,
    *,
    version: str = "v1",
) -> dict[str, Any]:
    """Compute and atomically cache all 12 classic prebuilt PIT factors into ``quant_lake/factors/classic_*/``."""
    t0 = perf_counter()
    provider.config.ensure_lake_dirs()
    classic_df = compute_classic_prebuilt_factors(provider)
    outputs: dict[str, str] = {}
    for fid in CLASSIC_PREBUILT_FACTOR_IDS:
        sub = classic_df.select(
            "trade_day",
            "instrument_id",
            pl.col(fid).cast(pl.Float64).alias("raw_value"),
        )
        fdir = provider.config.factors_dir / fid
        fdir.mkdir(parents=True, exist_ok=True)
        out_path = fdir / f"{version}.parquet"
        tmp_path = fdir / f".{version}.parquet.tmp"
        sub.write_parquet(tmp_path, compression="zstd")
        os.replace(tmp_path, out_path)
        outputs[fid] = str(out_path.relative_to(provider.config.quant_lake_root).as_posix())
    return {
        "factors": outputs,
        "count": len(outputs),
        "row_count": classic_df.height,
        "trading_days": int(classic_df["trade_day"].n_unique()) if not classic_df.is_empty() else 0,
        "elapsed_seconds": round(perf_counter() - t0, 3),
        "built_at": utc_now_iso(),
    }
