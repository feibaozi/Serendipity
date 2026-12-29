"""Universal Multi-Asset Free Compare Engine (SOP Wave 1 · Package C1).

Supports unlimited (>= 1) mixed A-share stocks, indices, and ETFs over full
timeframes (1d / 1w / 1M / 1m / 5m) and custom date ranges, with 7-module
on-demand 0-LLM metric pools, pairwise correlation matrix, macro anchors,
and read-only group resolution.

Strict invariants:
- ``writes_performed=False``, ``llm_calls=0`` on every function in this module.
- ADR-01 PIT filtering (``ann_date <= as_of``, ``surv_date <= as_of``, etc.).
- ADR-02 partial-missing degradation: never zero-fill missing stock-only
  fundamentals/chip/flow fields for indices or ETFs (strictly ``None``).
- ADR-05: sentiment/news heat are objective series/columns only; never mutate
  any formal score.
- Zero N+1 Parquet scans: every DuckDB dataset is queried at most once in batch
  (``WHERE symbol = ANY($syms)``) and ONLY when a metric belonging to that
  dataset is explicitly requested in ``metrics``.
- Uses ``datetime.now(timezone.utc)`` exclusively.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import re
import sqlite3
import statistics
from typing import Any, Sequence

import duckdb

from app.db import connection as db_connection
from app.db.connection import get_market_db_path
from app.domains.catalog import flatten_chain_nodes, load_domain_chain
from app.market_cockpit.queries import (
    ALLOWED_OVERLAY_FIELDS,
    CORE_INDICES,
    FEATURED_ETFS,
    NAME_BY_SYMBOL,
    SHANGHAI_TZ,
    _resolve_intraday_parquet_files,
    _resolve_minute_kline_parquet_files,
    _resolve_series_parquet_files,
    normalize_qdc_symbol,
)
from app.market_cockpit.store import connect_cockpit_ro, default_cockpit_db_path
from app.platform_data.market_store import connect_ro
from app.platform_data.sync_engine import default_qdc_root
from app.quant_studio.config import get_quant_config
from app.quant_studio.etf_passive_flow import _etf_bucket, _load_split_exclusion_pairs
from app.stock_research.heat_and_cb import KNOWN_STOCK_TO_CB_MAP

_CODE6_RE = re.compile(r"(\d{6})")
VALID_FREQS: tuple[str, ...] = ("1d", "1w", "1M", "1m", "5m", "15m", "30m", "60m")
VALID_PRESET_WINDOWS: tuple[str, ...] = ("6m", "1y", "3y", "5y", "all", "ytd")
VALID_ADJUSTS: tuple[str, ...] = ("qfq", "hfq", "raw")
DEFAULT_WINDOW_OPTIONS: tuple[int, ...] = (5, 20, 60, 120, 250)
_MINUTE_RESAMPLE_STEPS: dict[str, int] = {"15m": 15, "30m": 30, "60m": 60}


# ---------------------------------------------------------------------------
# Authoritative 7-Module Metric Catalog, Builtin Presets & Index Packs
# ---------------------------------------------------------------------------

METRIC_GROUPS: tuple[dict[str, str], ...] = (
    {"id": "market_risk", "label": "行情与风控", "color": "#38bdf8"},
    {"id": "capital_flow", "label": "主力与两融", "color": "#f97316"},
    {"id": "etf_passive", "label": "ETF被动穿透", "color": "#a855f7"},
    {"id": "chip_inst", "label": "筹码与机构", "color": "#ec4899"},
    {"id": "valuation_fin", "label": "估值与基本面", "color": "#22c55e"},
    {"id": "sentiment_cb", "label": "情绪与转债", "color": "#eab308"},
    {"id": "macro_anchor", "label": "全市场宏观锚", "color": "#64748b"},
)

METRIC_CATALOG: tuple[dict[str, Any], ...] = (
    # 1. market_risk
    {
        "key": "amount_yuan",
        "label": "成交额",
        "group": "market_risk",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "all",
        "default_chart_type": "bar",
        "description": "日/周/月/分时成交额（元）",
    },
    {
        "key": "turnover_rate",
        "label": "换手率",
        "group": "market_risk",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "流通股换手率（%），指数按 ADR-02 保留空值",
    },
    {
        "key": "amplitude_pct",
        "label": "振幅",
        "group": "market_risk",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "bar",
        "description": "单根 K 线振幅 (High-Low)/PrevClose %",
    },
    {
        "key": "period_return_pct",
        "label": "区间涨跌幅",
        "group": "market_risk",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "所选区间累计涨跌幅（%）",
    },
    {
        "key": "excess_return_pct",
        "label": "相对基准超额",
        "group": "market_risk",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "区间收益率减基准收益率（%）",
    },
    {
        "key": "max_drawdown_pct",
        "label": "最大回撤",
        "group": "market_risk",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "区间最大峰谷回撤（%）",
    },
    {
        "key": "annualized_volatility_pct",
        "label": "年化波动率",
        "group": "market_risk",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "区间收益率样本标准差年化（%）",
    },
    {
        "key": "sharpe_rough",
        "label": "粗略夏普",
        "group": "market_risk",
        "kind": "snapshot",
        "unit": "ratio",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "区间年化收益 / 年化波动率（无风险利率=0）",
    },
    {
        "key": "return_corr_matrix",
        "label": "收益率相关性矩阵",
        "group": "market_risk",
        "kind": "matrix",
        "unit": "corr",
        "asset_scope": "all",
        "default_chart_type": "heatmap",
        "description": "对齐区间收益率两两 Pearson 相关系数矩阵",
    },
    # 2. capital_flow
    {
        "key": "main_net_cum",
        "label": "主力区间累计净流",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "A 股区间主力净流入累计曲线（元）",
    },
    {
        "key": "main_net_daily",
        "label": "当日主力净流",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "A 股单日主力净流入（元）",
    },
    {
        "key": "main_net_ratio",
        "label": "主力净占比",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "A 股单日主力净流入占成交额比（%）",
    },
    {
        "key": "mega_net_cum",
        "label": "超大单累计净流",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "A 股区间超大单净流入累计曲线（元）",
    },
    {
        "key": "margin_balance",
        "label": "融资余额",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "个股两融融资余额时序（元，cn_margin）",
    },
    {
        "key": "margin_net_buy_cum",
        "label": "融资累计净买入",
        "group": "capital_flow",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "区间融资净买入累计（元，cn_margin）",
    },
    {
        "key": "main_net_5d_yuan",
        "label": "近5日主力净流",
        "group": "capital_flow",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "近 5 个交易日主力净流入合计（元）",
    },
    {
        "key": "main_net_window_yuan",
        "label": "区间主力净流",
        "group": "capital_flow",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "所选区间主力净流入合计（元）",
    },
    {
        "key": "margin_balance_latest",
        "label": "最新融资余额",
        "group": "capital_flow",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "截至区间末最新融资余额（元）",
    },
    # 3. etf_passive
    {
        "key": "etf_passive_cum",
        "label": "ETF被动区间累计流",
        "group": "etf_passive",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "PCF 穿透个股 ETF 被动资金区间累计净流（元）",
    },
    {
        "key": "etf_passive_daily",
        "label": "ETF日频被动流",
        "group": "etf_passive",
        "kind": "timeseries",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "PCF 穿透个股 ETF 单日被动资金净流（元）",
    },
    {
        "key": "etf_passive_float_ratio",
        "label": "被动流占流通市值比",
        "group": "etf_passive",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "单日 ETF 被动流 / 流通市值（%）",
    },
    {
        "key": "etf_shares_chg_cum",
        "label": "ETF份额累计变化",
        "group": "etf_passive",
        "kind": "timeseries",
        "unit": "shares",
        "asset_scope": "etf",
        "default_chart_type": "line",
        "description": "ETF 自身区间份额累计变化（份，imai_etf）",
    },
    {
        "key": "etf_passive_5d_yuan",
        "label": "近5日ETF被动流",
        "group": "etf_passive",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "近 5 个交易日 ETF 被动穿透净流（元）",
    },
    {
        "key": "etf_broad_window_yuan",
        "label": "宽基ETF区间流",
        "group": "etf_passive",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "宽基 ETF 区间穿透净流合计（元）",
    },
    {
        "key": "etf_sector_window_yuan",
        "label": "行业ETF区间流",
        "group": "etf_passive",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "行业/主题 ETF 区间穿透净流合计（元）",
    },
    # 4. chip_inst
    {
        "key": "cyq_winner_rate",
        "label": "筹码获利盘%",
        "group": "chip_inst",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "确定性滚动 CYQ 移动筹码获利盘比例（%）",
    },
    {
        "key": "cyq_cost_deviation",
        "label": "平均成本偏离%",
        "group": "chip_inst",
        "kind": "timeseries",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "收盘价相对 CYQ 平均持仓成本偏离度（%）",
    },
    {
        "key": "cyq_concentration_90",
        "label": "90%筹码集中度",
        "group": "chip_inst",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "all",
        "default_chart_type": "line",
        "description": "CYQ 90% 筹码区间集中度（%）",
    },
    {
        "key": "unlock_90d_float_ratio",
        "label": "未来90日解禁占比",
        "group": "chip_inst",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "严格 PIT (ann_date <= as_of) 未来 90 日限售解禁占总/流通股比（%）",
    },
    {
        "key": "holder_num_chg_pct",
        "label": "最新股东户数环比",
        "group": "chip_inst",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "严格 PIT 最新已披露股东户数环比变化（%）",
    },
    {
        "key": "inst_survey_90d_cnt",
        "label": "近90日机构调研家数",
        "group": "chip_inst",
        "kind": "snapshot",
        "unit": "count",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "严格 PIT 近 90 日机构调研记录数（家次）",
    },
    {
        "key": "block_trade_90d_discount",
        "label": "近90日大宗折溢价%",
        "group": "chip_inst",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "近 90 日大宗交易金额加权折溢价率（%）",
    },
    # 5. valuation_fin
    {
        "key": "pe_ttm_series",
        "label": "PE-TTM 曲线",
        "group": "valuation_fin",
        "kind": "timeseries",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "日频 PE-TTM 估值走势（倍）",
    },
    {
        "key": "pb_series",
        "label": "PB 曲线",
        "group": "valuation_fin",
        "kind": "timeseries",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "日频 PB 市净率走势（倍）",
    },
    {
        "key": "ps_ttm_series",
        "label": "PS-TTM 曲线",
        "group": "valuation_fin",
        "kind": "timeseries",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "日频 PS-TTM 市销率走势（倍）",
    },
    {
        "key": "market_cap_yuan",
        "label": "总市值",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "yuan",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新总市值（元）",
    },
    {
        "key": "pe_ttm",
        "label": "PE-TTM",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新 PE-TTM（倍）",
    },
    {
        "key": "pe_3y_percentile",
        "label": "PE 3年分位",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "当前 PE-TTM 处于近 3 年历史分位（%）",
    },
    {
        "key": "pb",
        "label": "PB",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新 PB（倍）",
    },
    {
        "key": "ps_ttm",
        "label": "PS-TTM",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "x",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新 PS-TTM（倍）",
    },
    {
        "key": "revenue_yoy_pct",
        "label": "营收同比",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报营业总收入同比增长率（%）",
    },
    {
        "key": "netprofit_yoy_pct",
        "label": "归母净利同比",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报归母净利润同比增长率（%）",
    },
    {
        "key": "gross_margin_pct",
        "label": "销售毛利率",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报销售毛利率（%）",
    },
    {
        "key": "net_margin_pct",
        "label": "销售净利率",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报销售净利率（%）",
    },
    {
        "key": "roe_pct",
        "label": "加权ROE",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报加权净资产收益率（%）",
    },
    {
        "key": "debt_to_assets_pct",
        "label": "资产负债率",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新财报资产负债率（%）",
    },
    {
        "key": "ocf_to_netprofit",
        "label": "现金流/净利比",
        "group": "valuation_fin",
        "kind": "snapshot",
        "unit": "ratio",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "经营现金流净额 / 归母净利润（现金流含金量）",
    },
    # 6. sentiment_cb
    {
        "key": "em_rank_series",
        "label": "东财人气排名",
        "group": "sentiment_cb",
        "kind": "timeseries",
        "unit": "rank",
        "asset_scope": "stock",
        "default_chart_type": "line",
        "description": "东方财富个股人气排名曲线（数值越小越热门，ADR-05 不改分）",
    },
    {
        "key": "news_heat_series",
        "label": "新闻热度曲线",
        "group": "sentiment_cb",
        "kind": "timeseries",
        "unit": "count",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "日频个股新闻提及数曲线（imai_infolayer，ADR-05 不改分）",
    },
    {
        "key": "em_rank_latest",
        "label": "最新人气排名",
        "group": "sentiment_cb",
        "kind": "snapshot",
        "unit": "rank",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "最新东财人气排名",
    },
    {
        "key": "em_rank_chg_5d",
        "label": "5日人气变化",
        "group": "sentiment_cb",
        "kind": "snapshot",
        "unit": "rank",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "5 日东财人气排名上升名次（正值代表升温）",
    },
    {
        "key": "cb_premium_rate_pct",
        "label": "关联转债转股溢价率",
        "group": "sentiment_cb",
        "kind": "snapshot",
        "unit": "%",
        "asset_scope": "stock",
        "default_chart_type": "bar",
        "description": "存续关联可转债最新转股溢价率（%），无转债返回 null",
    },
    # 7. macro_anchor
    {
        "key": "macro:erp_pct",
        "label": "沪深300股债ERP",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "%",
        "asset_scope": "market",
        "default_chart_type": "line",
        "description": "沪深300股债风险溢价 ERP（%）",
    },
    {
        "key": "macro:cn_10y_yield",
        "label": "中债10Y收益率",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "%",
        "asset_scope": "market",
        "default_chart_type": "line",
        "description": "中国10年期国债到期收益率（%）",
    },
    {
        "key": "macro:main_net_inflow",
        "label": "全市场主力净流",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "yuan",
        "asset_scope": "market",
        "default_chart_type": "bar",
        "description": "全市场 A 股主力净流入合计（元）",
    },
    {
        "key": "macro:margin_balance",
        "label": "全市场两融余额",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "yuan",
        "asset_scope": "market",
        "default_chart_type": "line",
        "description": "全市场两融余额（元）",
    },
    {
        "key": "macro:avg_winner_rate",
        "label": "全市场筹码获利盘%",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "%",
        "asset_scope": "market",
        "default_chart_type": "line",
        "description": "全市场平均移动筹码获利盘比例（%）",
    },
    {
        "key": "macro:above_ma20_pct",
        "label": "站上MA20占比%",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "%",
        "asset_scope": "market",
        "default_chart_type": "line",
        "description": "全市场收盘价站上 MA20 个股占比（%）",
    },
    {
        "key": "macro:limit_up_count",
        "label": "涨停家数",
        "group": "macro_anchor",
        "kind": "macro_anchor",
        "unit": "count",
        "asset_scope": "market",
        "default_chart_type": "bar",
        "description": "全市场当日涨停家数（家）",
    },
)

METRIC_BY_KEY: dict[str, dict[str, Any]] = {m["key"]: m for m in METRIC_CATALOG}

BUILTIN_COMPARE_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "default_clean",
        "name": "默认精简",
        "description": "开箱即用：主图累计涨跌幅 + 单副图主力流/成交额 + 8 列核心表",
        "main_mode": "pct_return",
        "benchmark": "000300.XSHG",
        "metrics": [
            "main_net_cum",
            "amount_yuan",
            "period_return_pct",
            "excess_return_pct",
            "max_drawdown_pct",
            "market_cap_yuan",
            "pe_ttm",
            "pe_3y_percentile",
            "roe_pct",
            "main_net_window_yuan",
            "cyq_winner_rate",
        ],
    },
    {
        "id": "capital_etf",
        "name": "资金与ETF穿透",
        "description": "主力净流 + ETF被动穿透 + 融资净买入三副图联动与宽基/行业拆解",
        "main_mode": "pct_return",
        "benchmark": "000300.XSHG",
        "metrics": [
            "main_net_cum",
            "etf_passive_cum",
            "margin_net_buy_cum",
            "etf_shares_chg_cum",
            "period_return_pct",
            "excess_return_pct",
            "main_net_5d_yuan",
            "main_net_window_yuan",
            "margin_balance_latest",
            "etf_passive_5d_yuan",
            "etf_broad_window_yuan",
            "etf_sector_window_yuan",
        ],
    },
    {
        "id": "val_chip",
        "name": "估值与筹码深度",
        "description": "归一化净值 + PE-TTM 与筹码获利盘副图 + 3Y分位/现金流/解禁/户数/调研",
        "main_mode": "nav",
        "benchmark": "000300.XSHG",
        "metrics": [
            "pe_ttm_series",
            "cyq_winner_rate",
            "period_return_pct",
            "max_drawdown_pct",
            "pe_ttm",
            "pe_3y_percentile",
            "pb",
            "roe_pct",
            "ocf_to_netprofit",
            "cyq_concentration_90",
            "unlock_90d_float_ratio",
            "holder_num_chg_pct",
            "inst_survey_90d_cnt",
        ],
    },
    {
        "id": "index_rotation",
        "name": "宽基指数轮动",
        "description": "相对沪深300超额 + 成交额 + 收益率相关性热力矩阵 + 宏观ERP与获利盘锚",
        "main_mode": "excess",
        "benchmark": "000300.XSHG",
        "metrics": [
            "amount_yuan",
            "return_corr_matrix",
            "macro:erp_pct",
            "macro:avg_winner_rate",
            "period_return_pct",
            "excess_return_pct",
            "max_drawdown_pct",
            "annualized_volatility_pct",
            "sharpe_rough",
        ],
    },
)

BUILTIN_INDEX_PACKS: dict[str, dict[str, Any]] = {
    "broad_4": {
        "pack_id": "broad_4",
        "name": "四大宽基",
        "description": "上证指数 / 深证成指 / 沪深300 / 创业板指",
        "symbols": ["000001.XSHG", "399001.XSHE", "000300.XSHG", "399006.XSHE"],
    },
    "size_style": {
        "pack_id": "size_style",
        "name": "大小盘风格",
        "description": "上证50 / 沪深300 / 中证500 / 中证1000 / 创业板指 / 科创50",
        "symbols": [
            "000016.XSHG",
            "000300.XSHG",
            "000905.XSHG",
            "000852.XSHG",
            "399006.XSHE",
            "000688.XSHG",
        ],
    },
    "core_indices_9": {
        "pack_id": "core_indices_9",
        "name": "九大宽基",
        "description": "上证/深证/沪深300/创业板/科创50/中证500/中证1000/上证50/中小100",
        "symbols": [item["symbol"] for item in CORE_INDICES],
    },
    "sector_etfs": {
        "pack_id": "sector_etfs",
        "name": "核心行业ETF",
        "description": "半导体/证券/医药/军工/新能源车/黄金/恒生科技 ETF",
        "symbols": [item["symbol"] for item in FEATURED_ETFS if item["group"] == "sector_etf"],
    },
}


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def _clean_float(val: Any, digits: int = 2) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    res = round(f, digits)
    return 0.0 if res == 0.0 else res


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _parse_asset_spec(item: str | dict[str, Any]) -> tuple[str, str, str, str]:
    """Return ``(code6, qdc_symbol, ts_code, asset_type)`` reusing ``normalize_qdc_symbol``."""
    if isinstance(item, dict):
        raw_sym = str(item.get("symbol") or "").strip()
        raw_type = str(item.get("asset_type") or "auto").strip().lower()
    else:
        raw_sym = str(item or "").strip()
        raw_type = "auto"

    if raw_type not in ("auto", "stock", "index", "etf"):
        raise ValueError(f"Unsupported asset_type: {raw_type!r}")
    if not raw_sym:
        raise ValueError("Empty symbol in symbols list")

    m = _CODE6_RE.search(raw_sym.upper())
    if not m:
        raise ValueError(f"Invalid symbol: {raw_sym!r}")
    code6 = m.group(1)

    # Preserve Beijing Stock Exchange suffix when bare 4xxxxx/8xxxxx stock code is passed
    norm_input = raw_sym
    if "." not in raw_sym and code6.startswith(("4", "8")):
        norm_input = f"{code6}.XBSE"

    qdc_sym, resolved_type = normalize_qdc_symbol(norm_input, asset_type=raw_type)
    if qdc_sym.endswith(".XSHG"):
        ts_code = f"{code6}.SH"
    elif qdc_sym.endswith(".XSHE"):
        ts_code = f"{code6}.SZ"
    elif qdc_sym.endswith(".XBSE"):
        ts_code = f"{code6}.BJ"
    else:
        ts_code = qdc_sym
    return code6, qdc_sym, ts_code, resolved_type


def _parquet_files(root: Path, dataset: str, min_year: int | None = None) -> list[str]:
    ds_dir = root / dataset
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


def _compute_chip_summary(bars: list[dict[str, float]]) -> dict[str, float | None]:
    """Lightweight deterministic CYQ chip distribution summary over OHLCV bars."""
    if len(bars) < 5:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }

    lows = [b["low"] for b in bars if b["low"] > 0]
    highs = [b["high"] for b in bars if b["high"] > 0]
    if not lows or not highs:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }
    p_min = min(lows)
    p_max = max(highs)
    latest_close = bars[-1]["close"]
    if p_max <= p_min or latest_close <= 0:
        return {
            "winner_rate_pct": 50.0,
            "avg_cost": round(latest_close, 2),
            "avg_cost_deviation_pct": 0.0,
            "concentration_90_pct": 0.0,
        }

    n_bins = 50
    step = (p_max - p_min) / n_bins
    bins = [0.0] * n_bins
    decay = 0.97
    for b in bars:
        for j in range(n_bins):
            bins[j] *= decay
        vol = max(1.0, b["volume"])
        lo_idx = max(0, min(n_bins - 1, int((b["low"] - p_min) / step)))
        hi_idx = max(0, min(n_bins - 1, int((b["high"] - p_min) / step)))
        span = max(1, hi_idx - lo_idx + 1)
        per_bin = vol / span
        for j in range(lo_idx, hi_idx + 1):
            bins[j] += per_bin

    total_w = sum(bins)
    if total_w <= 0:
        return {
            "winner_rate_pct": None,
            "avg_cost": None,
            "avg_cost_deviation_pct": None,
            "concentration_90_pct": None,
        }

    avg_cost = 0.0
    winner_w = 0.0
    cum = 0.0
    p05 = p_min
    p95 = p_max
    found_05 = False
    found_95 = False
    for j in range(n_bins):
        mid = p_min + (j + 0.5) * step
        w = bins[j] / total_w
        avg_cost += mid * w
        if mid <= latest_close:
            winner_w += w
        cum += w
        if not found_05 and cum >= 0.05:
            p05 = mid
            found_05 = True
        if not found_95 and cum >= 0.95:
            p95 = mid
            found_95 = True

    conc_90 = ((p95 - p05) / (p95 + p05)) * 100.0 if (p95 + p05) > 0 else 0.0
    dev_pct = ((latest_close / avg_cost) - 1.0) * 100.0 if avg_cost > 0 else None
    return {
        "winner_rate_pct": round(_clamp(winner_w * 100.0), 1),
        "avg_cost": round(avg_cost, 2),
        "avg_cost_deviation_pct": _clean_float(dev_pct, 2),
        "concentration_90_pct": round(_clamp(conc_90), 1),
    }


def _compute_rolling_cyq_series(
    bars_by_day: dict[str, dict[str, float]],
    aligned_days: list[str],
) -> tuple[list[float | None], list[float | None]]:
    """Compute causal rolling CYQ winner_rate (%) and avg_cost_deviation (%) per aligned date."""
    if not aligned_days or not bars_by_day:
        return [None] * len(aligned_days), [None] * len(aligned_days)

    all_bars = [bars_by_day[d] for d in aligned_days if d in bars_by_day]
    if len(all_bars) < 5:
        return [None] * len(aligned_days), [None] * len(aligned_days)

    lows = [b["low"] for b in all_bars if b["low"] > 0]
    highs = [b["high"] for b in all_bars if b["high"] > 0]
    if not lows or not highs:
        return [None] * len(aligned_days), [None] * len(aligned_days)

    p_min = min(lows)
    p_max = max(highs)
    if p_max <= p_min:
        return [50.0 if d in bars_by_day else None for d in aligned_days], [
            0.0 if d in bars_by_day else None for d in aligned_days
        ]

    n_bins = 50
    step = (p_max - p_min) / n_bins
    bins = [0.0] * n_bins
    decay = 0.97

    winner_out: list[float | None] = []
    dev_out: list[float | None] = []
    seen_bars = 0

    for d in aligned_days:
        b = bars_by_day.get(d)
        if b is None:
            winner_out.append(None)
            dev_out.append(None)
            continue
        seen_bars += 1
        for j in range(n_bins):
            bins[j] *= decay
        vol = max(1.0, b["volume"])
        lo_idx = max(0, min(n_bins - 1, int((b["low"] - p_min) / step)))
        hi_idx = max(0, min(n_bins - 1, int((b["high"] - p_min) / step)))
        span = max(1, hi_idx - lo_idx + 1)
        per_bin = vol / span
        for j in range(lo_idx, hi_idx + 1):
            bins[j] += per_bin

        if seen_bars < 5:
            winner_out.append(None)
            dev_out.append(None)
            continue

        total_w = sum(bins)
        c = b["close"]
        if total_w <= 0 or c <= 0:
            winner_out.append(None)
            dev_out.append(None)
            continue

        avg_cost = 0.0
        winner_w = 0.0
        for j in range(n_bins):
            mid = p_min + (j + 0.5) * step
            w = bins[j] / total_w
            avg_cost += mid * w
            if mid <= c:
                winner_w += w
        dev_pct = ((c / avg_cost) - 1.0) * 100.0 if avg_cost > 0 else None
        winner_out.append(round(_clamp(winner_w * 100.0), 1))
        dev_out.append(_clean_float(dev_pct, 2))

    return winner_out, dev_out


def _compute_risk_stats(
    closes: list[float],
    bench_return_pct: float | None,
    *,
    periods_per_year: float = 252.0,
) -> dict[str, float | None]:
    if len(closes) < 2 or closes[0] <= 0:
        return {
            "period_return_pct": None,
            "excess_return_pct": None,
            "max_drawdown_pct": None,
            "annualized_volatility_pct": None,
            "sharpe_rough": None,
        }
    period_ret = ((closes[-1] / closes[0]) - 1.0) * 100.0
    excess_ret = (period_ret - bench_return_pct) if bench_return_pct is not None else None

    peak = closes[0]
    max_dd = 0.0
    step_rets: list[float] = []
    for i in range(1, len(closes)):
        c = closes[i]
        prev = closes[i - 1]
        if prev > 0:
            step_rets.append((c / prev) - 1.0)
        if c > peak:
            peak = c
        if peak > 0:
            dd = ((c / peak) - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd

    ann_vol: float | None = None
    sharpe: float | None = None
    if len(step_rets) >= 2:
        std_d = statistics.stdev(step_rets)
        ann_vol = std_d * math.sqrt(periods_per_year) * 100.0
        if ann_vol > 1e-6:
            ratio = closes[-1] / closes[0]
            if ratio > 0:
                ann_ret = (ratio ** (periods_per_year / len(step_rets)) - 1.0) * 100.0
                sharpe = ann_ret / ann_vol

    return {
        "period_return_pct": _clean_float(period_ret, 2),
        "excess_return_pct": _clean_float(excess_ret, 2),
        "max_drawdown_pct": _clean_float(max_dd, 2),
        "annualized_volatility_pct": _clean_float(ann_vol, 2),
        "sharpe_rough": _clean_float(sharpe, 2),
    }


def _resample_bars(
    daily_bars: dict[str, dict[str, float]],
    freq: str,
) -> dict[str, dict[str, float]]:
    """Resample daily OHLCV+amount bars to '1w' (ISO week) or '1M' (calendar month)."""
    if freq not in ("1w", "1M") or not daily_bars:
        return daily_bars

    buckets: dict[tuple[int, int], list[tuple[str, dict[str, float]]]] = {}
    for d_str in sorted(daily_bars.keys()):
        dt = date.fromisoformat(d_str)
        if freq == "1w":
            iso = dt.isocalendar()
            key = (iso[0], iso[1])
        else:
            key = (dt.year, dt.month)
        buckets.setdefault(key, []).append((d_str, daily_bars[d_str]))

    out: dict[str, dict[str, float]] = {}
    for key in sorted(buckets.keys()):
        items = buckets[key]
        last_day = items[-1][0]
        out[last_day] = {
            "open": items[0][1]["open"],
            "high": max(x[1]["high"] for x in items),
            "low": min(x[1]["low"] for x in items),
            "close": items[-1][1]["close"],
            "volume": sum(x[1].get("volume", 0.0) for x in items),
            "amount": sum(x[1].get("amount", 0.0) for x in items),
        }
    return out


def _pearson_corr(xs: list[float], ys: list[float]) -> float | None:
    n = min(len(xs), len(ys))
    if n < 2:
        return None
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    num = 0.0
    dx2 = 0.0
    dy2 = 0.0
    for i in range(n):
        dx = xs[i] - mx
        dy = ys[i] - my
        num += dx * dy
        dx2 += dx * dx
        dy2 += dy * dy
    if dx2 <= 1e-18 or dy2 <= 1e-18:
        return None
    val = max(-1.0, min(1.0, num / math.sqrt(dx2 * dy2)))
    return round(val, 4)


def _compute_correlation_matrix(
    symbols: list[str],
    close_series_by_sym: dict[str, list[float | None]],
) -> dict[str, Any]:
    """Compute pairwise Pearson correlation matrix over aligned step returns."""
    rets_by_sym: dict[str, list[float | None]] = {}
    for sym in symbols:
        closes = close_series_by_sym.get(sym) or []
        rets: list[float | None] = []
        for i in range(1, len(closes)):
            prev_c = closes[i - 1]
            cur_c = closes[i]
            if prev_c is not None and cur_c is not None and prev_c > 0:
                rets.append((cur_c / prev_c) - 1.0)
            else:
                rets.append(None)
        rets_by_sym[sym] = rets

    n = len(symbols)
    matrix: list[list[float | None]] = [[None] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = 1.0
        ri = rets_by_sym[symbols[i]]
        for j in range(i + 1, n):
            rj = rets_by_sym[symbols[j]]
            xs: list[float] = []
            ys: list[float] = []
            for a, b in zip(ri, rj):
                if a is not None and b is not None:
                    xs.append(a)
                    ys.append(b)
            corr = _pearson_corr(xs, ys)
            matrix[i][j] = corr
            matrix[j][i] = corr

    return {
        "symbols": symbols,
        "matrix": matrix,
    }


def _compute_cutoff_day(
    anchor_dt: date,
    clean_start: str | None,
    pwin: str | None,
    freq_clean: str,
    win: int,
) -> str:
    if clean_start:
        return clean_start
    if pwin == "ytd":
        return f"{anchor_dt.year:04d}-01-01"
    if pwin == "6m":
        return (anchor_dt - timedelta(days=190)).isoformat()
    if pwin == "1y":
        return (anchor_dt - timedelta(days=370)).isoformat()
    if pwin == "3y":
        return (anchor_dt - timedelta(days=3 * 366 + 15)).isoformat()
    if pwin == "5y":
        return (anchor_dt - timedelta(days=5 * 366 + 20)).isoformat()
    if pwin == "all":
        return "1990-01-01"
    if freq_clean == "1w":
        return (anchor_dt - timedelta(days=win * 7 + 30)).isoformat()
    if freq_clean == "1M":
        return (anchor_dt - timedelta(days=win * 31 + 45)).isoformat()
    return (anchor_dt - timedelta(days=int(win * 1.65) + 30)).isoformat()


def _minute_bucket_label(trade_day: str, hhmm: str, step_min: int) -> str:
    """Align a 5m bar timestamp to standard A-share 15m/30m/60m session end labels."""
    parts = hhmm.split(":")
    hh = int(parts[0])
    mm = int(parts[1])
    total = hh * 60 + mm
    if total <= 11 * 60 + 30:
        offset = max(0, total - (9 * 60 + 30))
        bucket_idx = 0 if offset == 0 else (offset - 1) // step_min
        end_total = min(11 * 60 + 30, 9 * 60 + 30 + (bucket_idx + 1) * step_min)
    else:
        offset = max(0, total - 13 * 60)
        bucket_idx = 0 if offset == 0 else (offset - 1) // step_min
        end_total = min(15 * 60, 13 * 60 + (bucket_idx + 1) * step_min)
    return f"{trade_day} {end_total // 60:02d}:{end_total % 60:02d}"


def _resample_minute_bars(
    bars_5m: dict[str, dict[str, float]],
    freq: str,
) -> dict[str, dict[str, float]]:
    """In-memory resample of aligned 5m bars (keyed by 'YYYY-MM-DD HH:MM') to 15m/30m/60m."""
    step_min = _MINUTE_RESAMPLE_STEPS.get(freq)
    if step_min is None or not bars_5m:
        return bars_5m

    buckets: dict[str, list[dict[str, float]]] = {}
    for axis_key in sorted(bars_5m.keys()):
        if " " not in axis_key:
            continue
        tday, hhmm = axis_key.split(" ", 1)
        b_key = _minute_bucket_label(tday, hhmm, step_min)
        buckets.setdefault(b_key, []).append(bars_5m[axis_key])

    out: dict[str, dict[str, float]] = {}
    for b_key in sorted(buckets.keys()):
        items = buckets[b_key]
        out[b_key] = {
            "open": items[0]["open"],
            "high": max(x["high"] for x in items),
            "low": min(x["low"] for x in items),
            "close": items[-1]["close"],
            "volume": sum(x.get("volume", 0.0) for x in items),
            "amount": sum(x.get("amount", 0.0) for x in items),
        }
    return out


def _periods_per_year(freq: str) -> float:
    if freq == "1w":
        return 52.0
    if freq == "1M":
        return 12.0
    if freq == "1m":
        return 252.0 * 240.0
    if freq == "5m":
        return 252.0 * 48.0
    if freq == "15m":
        return 252.0 * 16.0
    if freq == "30m":
        return 252.0 * 8.0
    if freq == "60m":
        return 252.0 * 4.0
    return 252.0


# ---------------------------------------------------------------------------
# Public catalog & group resolution helpers
# ---------------------------------------------------------------------------

def get_compare_catalog() -> dict[str, Any]:
    """Return authoritative 7-module metric catalog, 4 builtin presets & index packs (0 LLM)."""
    return {
        "groups": list(METRIC_GROUPS),
        "metrics": list(METRIC_CATALOG),
        "builtin_presets": list(BUILTIN_COMPARE_PRESETS),
        "index_packs": list(BUILTIN_INDEX_PACKS.values()),
        "supported_freqs": list(VALID_FREQS),
        "supported_adjusts": list(VALID_ADJUSTS),
        "supported_windows": list(DEFAULT_WINDOW_OPTIONS),
        "supported_preset_windows": list(VALID_PRESET_WINDOWS),
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
        },
    }


def resolve_compare_group(
    source_type: str,
    *,
    pack_id: str | None = None,
    group_name: str | None = None,
    domain_id: str | None = None,
    node_id: str | None = None,
    board_code: str | None = None,
    as_of_date: str | None = None,
    limit: int = 60,
    app_db_path: str | Path | None = None,
    market_db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only batch symbol resolver for watchlist/domain/board/index packs (0 LLM)."""
    stype = str(source_type or "").strip().lower()
    max_items = max(1, min(int(limit), 200))
    items: list[dict[str, Any]] = []
    label = ""

    db_market = Path(market_db_path).resolve() if market_db_path else get_market_db_path(configured_only=False)

    def _enrich_names(raw_items: list[dict[str, Any]]) -> None:
        missing_syms = [x["symbol"] for x in raw_items if not x.get("name") or x["name"] == x["code6"]]
        if not missing_syms or db_market is None or not db_market.exists():
            return
        con = connect_ro(db_market)
        try:
            ph = ",".join("?" for _ in missing_syms)
            nmap: dict[str, str] = {}
            for r in con.execute(
                f"SELECT instrument_id, name FROM instrument_identity WHERE instrument_id IN ({ph}) ORDER BY publication_id ASC",
                missing_syms,
            ).fetchall():
                if r[1]:
                    nmap[str(r[0])] = str(r[1])
            for x in raw_items:
                if x["symbol"] in nmap:
                    x["name"] = nmap[x["symbol"]]
        finally:
            con.close()

    if stype == "index_pack":
        pid = str(pack_id or "broad_4").strip()
        pack = BUILTIN_INDEX_PACKS.get(pid)
        if pack is None:
            raise ValueError(f"Unknown index_pack: {pid!r}. Available: {sorted(BUILTIN_INDEX_PACKS)}")
        label = str(pack["name"])
        for raw_s in pack["symbols"][:max_items]:
            c6, qsym, _ts, atype = _parse_asset_spec(raw_s)
            items.append(
                {
                    "symbol": qsym,
                    "code6": c6,
                    "name": NAME_BY_SYMBOL.get(qsym, c6),
                    "asset_type": atype,
                }
            )

    elif stype == "watchlist_group":
        db_app = Path(app_db_path).resolve() if app_db_path else db_connection.get_v2_db_path()
        if not db_app.exists():
            raise ValueError(f"App database not found: {db_app}")
        conn = sqlite3.connect(f"file:{db_app.as_posix()}?mode=ro", uri=True, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='user_watchlist_item_v1'"
            ).fetchone()
            if tbl is None:
                rows = []
            elif group_name and str(group_name).strip():
                gname = str(group_name).strip()
                label = f"自选分组 · {gname}"
                rows = conn.execute(
                    """
                    SELECT stock_code, stock_name
                    FROM user_watchlist_item_v1
                    WHERE group_name = ?
                    ORDER BY pinned DESC, sort_order ASC, updated_at DESC
                    LIMIT ?
                    """,
                    (gname, max_items),
                ).fetchall()
            else:
                label = "全部自选股"
                rows = conn.execute(
                    """
                    SELECT stock_code, stock_name
                    FROM user_watchlist_item_v1
                    ORDER BY pinned DESC, sort_order ASC, updated_at DESC
                    LIMIT ?
                    """,
                    (max_items,),
                ).fetchall()
        finally:
            conn.close()

        seen: set[str] = set()
        for r in rows:
            try:
                c6, qsym, _ts, atype = _parse_asset_spec(str(r["stock_code"]))
            except ValueError:
                continue
            if qsym in seen:
                continue
            seen.add(qsym)
            items.append(
                {
                    "symbol": qsym,
                    "code6": c6,
                    "name": str(r["stock_name"] or NAME_BY_SYMBOL.get(qsym, c6)),
                    "asset_type": atype,
                }
            )
        _enrich_names(items)

    elif stype == "domain_node":
        if not domain_id or not node_id:
            raise ValueError("domain_id and node_id are required for source_type='domain_node'")
        chain = load_domain_chain(domain_id)
        if not chain:
            raise ValueError(f"Domain chain not found: {domain_id!r}")
        target_node = None
        for node in flatten_chain_nodes(chain):
            if str(node.get("node_id") or "") == node_id:
                target_node = node
                break
        if target_node is None:
            raise ValueError(f"Node {node_id!r} not found in domain {domain_id!r}")

        raw_node = target_node.get("raw_node") if isinstance(target_node.get("raw_node"), dict) else {}
        tickers = list(raw_node.get("a_share_tickers") or target_node.get("a_share_tickers") or [])
        label = f"{domain_id} · {target_node.get('name') or node_id}"
        seen = set()
        for raw_t in tickers:
            try:
                c6, qsym, _ts, atype = _parse_asset_spec(str(raw_t))
            except ValueError:
                continue
            if qsym in seen:
                continue
            seen.add(qsym)
            items.append(
                {
                    "symbol": qsym,
                    "code6": c6,
                    "name": NAME_BY_SYMBOL.get(qsym, c6),
                    "asset_type": atype,
                }
            )
            if len(items) >= max_items:
                break
        _enrich_names(items)

    elif stype == "eastmoney_board":
        if not board_code or not str(board_code).strip():
            raise ValueError("board_code is required for source_type='eastmoney_board'")
        if db_market is None or not db_market.exists():
            raise ValueError("Market database is unavailable for eastmoney_board lookup")
        bcode = str(board_code).strip().upper()
        con = connect_ro(db_market)
        try:
            if as_of_date:
                mset = con.execute(
                    """
                    SELECT trade_day, member_set_hash
                    FROM board_member_set
                    WHERE system='eastmoney' AND board_code=? AND trade_day<=?
                    ORDER BY trade_day DESC, publication_id DESC
                    LIMIT 1
                    """,
                    (bcode, as_of_date[:10]),
                ).fetchone()
            else:
                mset = con.execute(
                    """
                    SELECT trade_day, member_set_hash
                    FROM board_member_set
                    WHERE system='eastmoney' AND board_code=?
                    ORDER BY trade_day DESC, publication_id DESC
                    LIMIT 1
                    """,
                    (bcode,),
                ).fetchone()
            if not mset:
                raise ValueError(f"Eastmoney board not found or has no observed members: {bcode!r}")
            obs_day, mhash = str(mset[0]), str(mset[1])
            bname_row = con.execute(
                """
                SELECT name FROM board_directory
                WHERE system='eastmoney' AND board_code=? AND trade_day=?
                ORDER BY publication_id DESC LIMIT 1
                """,
                (bcode, obs_day),
            ).fetchone()
            bname = str(bname_row[0]) if bname_row and bname_row[0] else bcode
            label = f"{bname}（{bcode}）"
            mrows = con.execute(
                "SELECT member_code FROM board_member WHERE member_set_hash=? ORDER BY member_code ASC LIMIT ?",
                (mhash, max_items),
            ).fetchall()
        finally:
            con.close()

        seen = set()
        for r in mrows:
            try:
                c6, qsym, _ts, atype = _parse_asset_spec(str(r[0]))
            except ValueError:
                continue
            if qsym in seen:
                continue
            seen.add(qsym)
            items.append(
                {
                    "symbol": qsym,
                    "code6": c6,
                    "name": NAME_BY_SYMBOL.get(qsym, c6),
                    "asset_type": atype,
                }
            )
        _enrich_names(items)

    else:
        raise ValueError(
            f"Unsupported source_type: {source_type!r}. "
            "Must be one of 'watchlist_group', 'domain_node', 'eastmoney_board', 'index_pack'."
        )

    return {
        "source_type": stype,
        "label": label,
        "count": len(items),
        "items": items,
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
        },
    }


# ---------------------------------------------------------------------------
# On-demand batch metric loaders (Zero N+1 Parquet scans)
# ---------------------------------------------------------------------------

def _load_margin_batch(
    dcon: duckdb.DuckDBPyConnection,
    root: Path,
    stock_specs: list[tuple[str, str, str, str]],
    start_day: str,
    end_day: str,
) -> tuple[dict[str, dict[str, tuple[float | None, float | None]]], bool]:
    """Batch read cn_margin -> {qdc_sym: {trade_day: (margin_balance, margin_net_buy)}}."""
    if not stock_specs:
        return {}, False
    min_year = int(start_day[:4]) - 1
    files = _parquet_files(root, "cn_margin", min_year=min_year)
    if not files:
        return {}, False

    code_to_sym = {c6: qsym for c6, qsym, _ts, _at in stock_specs}
    codes = list(code_to_sym.keys())
    out: dict[str, dict[str, tuple[float | None, float | None]]] = {}
    try:
        rows = dcon.execute(
            """
            SELECT
                substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                MAX(CAST(margin_balance AS DOUBLE)) AS m_bal,
                MAX(COALESCE(CAST(margin_buy_amount AS DOUBLE), 0.0) - COALESCE(CAST(margin_repay_amount AS DOUBLE), 0.0)) AS m_net
            FROM read_parquet($files, union_by_name=true)
            WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = ANY($codes)
              AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d0
              AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $d1
            GROUP BY 1, 2
            ORDER BY 1 ASC, 2 ASC
            """,
            {"files": files, "codes": codes, "d0": start_day, "d1": end_day},
        ).fetchall()
        for c6, td, bal, net_b in rows:
            sym = code_to_sym.get(str(c6))
            if not sym:
                continue
            out.setdefault(sym, {})[str(td)] = (_clean_float(bal, 2), _clean_float(net_b, 2))
        return out, True
    except Exception:
        return {}, False


def _load_etf_passive_batch(
    dcon: duckdb.DuckDBPyConnection,
    root: Path,
    lake_root: Path,
    stock_specs: list[tuple[str, str, str, str]],
    etf_specs: list[tuple[str, str, str, str]],
    start_day: str,
    end_day: str,
    raw_close_by_sym: dict[str, dict[str, float]] | None = None,
    circ_shares_map: dict[str, float] | None = None,
) -> tuple[dict[str, dict[str, dict[str, float | None]]], dict[str, dict[str, float]], list[str]]:
    """Batch read quant_lake/etf_passive_flow (or live QDC cn_etf_pcf + imai_etf fallback) and imai_etf for ETFs."""
    used_sources: list[str] = []
    stock_flow: dict[str, dict[str, dict[str, float | None]]] = {}
    etf_shares: dict[str, dict[str, float]] = {}
    min_year = int(start_day[:4])

    if stock_specs:
        code_to_sym = {c6: qsym for c6, qsym, _ts, _at in stock_specs}
        codes = list(code_to_sym.keys())
        pf_files = _parquet_files(lake_root, "etf_passive_flow", min_year=min_year)
        if pf_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(code6 AS VARCHAR), 1, 6) AS c6,
                        substr(CAST(trade_day AS VARCHAR), 1, 10) AS td,
                        CAST(passive_flow_yuan AS DOUBLE) AS pf,
                        CAST(broad_etf_flow_yuan AS DOUBLE) AS bf,
                        CAST(sector_etf_flow_yuan AS DOUBLE) AS sf,
                        CAST(passive_float_ratio AS DOUBLE) AS pfr
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(code6 AS VARCHAR), 1, 6) = ANY($codes)
                      AND substr(CAST(trade_day AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(trade_day AS VARCHAR), 1, 10) <= $d1
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    {"files": pf_files, "codes": codes, "d0": start_day, "d1": end_day},
                ).fetchall()
                for c6, td, pf, bf, sf, pfr in rows:
                    sym = code_to_sym.get(str(c6))
                    if not sym:
                        continue
                    stock_flow.setdefault(sym, {})[str(td)] = {
                        "passive_flow_yuan": _clean_float(pf, 2),
                        "broad_etf_flow_yuan": _clean_float(bf, 2),
                        "sector_etf_flow_yuan": _clean_float(sf, 2),
                        "passive_float_ratio_pct": _clean_float(float(pfr) * 100.0, 4) if pfr is not None else None,
                    }
                used_sources.append("quant_lake/etf_passive_flow (DuckDB batch)")
            except Exception:
                pass
        else:
            # On-the-fly glass-box DuckDB batch penetration directly from QDC cn_etf_pcf + imai_etf
            pcf_files = _parquet_files(root, "cn_etf_pcf", min_year=min_year)
            etf_all_files = _parquet_files(root, "imai_etf", min_year=min_year - 1)
            if pcf_files and etf_all_files:
                try:
                    share_start = (date.fromisoformat(start_day) - timedelta(days=15)).isoformat()
                    split_pairs = _load_split_exclusion_pairs(dcon, root)
                    rows = dcon.execute(
                        """
                        WITH shares_raw AS (
                            SELECT
                                substr(CAST(code AS VARCHAR), 1, 6) AS etf_code,
                                substr(CAST(date AS VARCHAR), 1, 10) AS trade_day,
                                AVG(CAST(shares AS DOUBLE)) AS shares,
                                MAX(CAST(name AS VARCHAR)) AS etf_name
                            FROM read_parquet($ef, union_by_name=true)
                            WHERE shares IS NOT NULL
                              AND substr(CAST(date AS VARCHAR), 1, 10) >= $s0
                              AND substr(CAST(date AS VARCHAR), 1, 10) <= $d1
                            GROUP BY 1, 2
                        ),
                        shares_delta AS (
                            SELECT
                                etf_code, trade_day, etf_name,
                                shares - LAG(shares) OVER (PARTITION BY etf_code ORDER BY trade_day) AS delta_shares
                            FROM shares_raw
                        ),
                        pcf_sub AS (
                            SELECT
                                substr(CAST(trade_day AS VARCHAR), 1, 10) AS trade_day,
                                substr(CAST(etf_code AS VARCHAR), 1, 6) AS etf_code,
                                substr(CAST(instrument_id AS VARCHAR), 1, 6) AS code6,
                                CAST(quantity AS DOUBLE) AS qty,
                                CAST(creation_redemption_unit AS DOUBLE) AS cu_unit
                            FROM read_parquet($pf, union_by_name=true)
                            WHERE substr(CAST(instrument_id AS VARCHAR), 1, 6) = ANY($codes)
                              AND substr(CAST(trade_day AS VARCHAR), 1, 10) >= $d0
                              AND substr(CAST(trade_day AS VARCHAR), 1, 10) <= $d1
                              AND creation_redemption_unit > 0
                              AND COALESCE(CAST(substitution_flag AS VARCHAR), '0') <> '2'
                        )
                        SELECT
                            p.code6,
                            p.trade_day,
                            p.etf_code,
                            sd.etf_name,
                            (sd.delta_shares / p.cu_unit) * p.qty AS delta_qty
                        FROM pcf_sub p
                        JOIN shares_delta sd
                          ON p.etf_code = sd.etf_code AND p.trade_day = sd.trade_day
                        WHERE sd.delta_shares IS NOT NULL
                          AND sd.delta_shares <> 0
                        """,
                        {
                            "ef": etf_all_files,
                            "pf": pcf_files,
                            "codes": codes,
                            "s0": share_start,
                            "d0": start_day,
                            "d1": end_day,
                        },
                    ).fetchall()
                    agg: dict[tuple[str, str], list[float]] = {}
                    for c6, td, etf_code, etf_name, delta_qty in rows:
                        ec = str(etf_code or "").strip()
                        tday = str(td or "").strip()
                        if (ec, tday) in split_pairs:
                            continue
                        sym = code_to_sym.get(str(c6))
                        if not sym or delta_qty is None or not math.isfinite(float(delta_qty)):
                            continue
                        px = (raw_close_by_sym or {}).get(sym, {}).get(tday)
                        if px is None or px <= 0:
                            continue
                        flow_yuan = float(delta_qty) * float(px)
                        bucket = _etf_bucket(ec, str(etf_name or ""))
                        cur = agg.setdefault((sym, tday), [0.0, 0.0, 0.0])
                        cur[0] += flow_yuan
                        if bucket == "broad":
                            cur[1] += flow_yuan
                        else:
                            cur[2] += flow_yuan
                    for (sym, tday), (tot, brd, sec) in agg.items():
                        px = (raw_close_by_sym or {}).get(sym, {}).get(tday)
                        c_sh = (circ_shares_map or {}).get(sym)
                        pfr_pct: float | None = None
                        if px and px > 0 and c_sh and c_sh > 0:
                            float_mcap = float(px) * float(c_sh)
                            if float_mcap > 0:
                                pfr_pct = _clean_float((tot / float_mcap) * 100.0, 4)
                        stock_flow.setdefault(sym, {})[tday] = {
                            "passive_flow_yuan": _clean_float(tot, 2),
                            "broad_etf_flow_yuan": _clean_float(brd, 2),
                            "sector_etf_flow_yuan": _clean_float(sec, 2),
                            "passive_float_ratio_pct": pfr_pct,
                        }
                    if agg:
                        used_sources.append("QDC cn_etf_pcf + imai_etf (live DuckDB batch)")
                except Exception:
                    pass

    if etf_specs:
        etf_files = _parquet_files(root, "imai_etf", min_year=min_year - 1)
        if etf_files:
            code_to_sym = {c6: qsym for c6, qsym, _ts, _at in etf_specs}
            codes = list(code_to_sym.keys())
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(code AS VARCHAR), 1, 6) AS c6,
                        substr(CAST(date AS VARCHAR), 1, 10) AS td,
                        AVG(CAST(shares AS DOUBLE)) AS sh
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(code AS VARCHAR), 1, 6) = ANY($codes)
                      AND substr(CAST(date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(date AS VARCHAR), 1, 10) <= $d1
                      AND shares IS NOT NULL
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    {"files": etf_files, "codes": codes, "d0": start_day, "d1": end_day},
                ).fetchall()
                for c6, td, sh in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym and sh is not None and math.isfinite(float(sh)):
                        etf_shares.setdefault(sym, {})[str(td)] = float(sh)
                used_sources.append("QDC imai_etf (DuckDB batch)")
            except Exception:
                pass

    return stock_flow, etf_shares, used_sources


def _load_chip_inst_snapshots_batch(
    dcon: duckdb.DuckDBPyConnection,
    root: Path,
    stock_specs: list[tuple[str, str, str, str]],
    anchor_day: str,
    requested: set[str],
) -> tuple[dict[str, dict[str, float | None]], list[str]]:
    """Batch PIT DuckDB queries for unlock, holder_num, inst_survey, block_trade."""
    out: dict[str, dict[str, float | None]] = {qsym: {} for _c6, qsym, _ts, _at in stock_specs}
    used_sources: list[str] = []
    if not stock_specs:
        return out, used_sources

    code_to_sym = {c6: qsym for c6, qsym, _ts, _at in stock_specs}
    codes = list(code_to_sym.keys())
    as_of_dt = date.fromisoformat(anchor_day)
    d90_fwd = (as_of_dt + timedelta(days=90)).isoformat()
    d90_past = (as_of_dt - timedelta(days=90)).isoformat()

    # 1. Unlock 90d (strict PIT: ann_date <= anchor_day AND float_date > anchor_day)
    if "unlock_90d_float_ratio" in requested:
        sf_files = _parquet_files(root, "cn_restricted_release/share_float")
        if sf_files:
            try:
                rows = dcon.execute(
                    """
                    WITH dedup AS (
                        SELECT
                            substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                            substr(CAST(float_date AS VARCHAR), 1, 10) AS flt_d,
                            COALESCE(CAST(holder_name AS VARCHAR), '--') AS holder_name,
                            COALESCE(CAST(share_type AS VARCHAR), '其他限售') AS share_type,
                            MAX(CAST(float_ratio AS DOUBLE)) AS flt_ratio
                        FROM read_parquet($files, union_by_name=true)
                        WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = ANY($codes)
                          AND ann_date IS NOT NULL
                          AND float_date IS NOT NULL
                          AND CAST(float_ratio AS DOUBLE) > 0
                          AND CAST(float_ratio AS DOUBLE) <= 100.0
                          AND substr(CAST(ann_date AS VARCHAR), 1, 10) <= $as_of
                          AND substr(CAST(float_date AS VARCHAR), 1, 10) > $as_of
                          AND substr(CAST(float_date AS VARCHAR), 1, 10) <= $d90
                        GROUP BY 1, 2, 3, 4
                    )
                    SELECT code6, SUM(flt_ratio) AS ratio_90d
                    FROM dedup
                    GROUP BY 1
                    """,
                    {"files": sf_files, "codes": codes, "as_of": anchor_day, "d90": d90_fwd},
                ).fetchall()
                for c6, ratio in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym:
                        out[sym]["unlock_90d_float_ratio"] = _clean_float(ratio, 4)
                used_sources.append("QDC cn_restricted_release (PIT batch)")
            except Exception:
                pass

    # 2. Shareholder count QoQ change (strict PIT: shareholder_cnt_ann_date <= anchor_day)
    if "holder_num_chg_pct" in requested:
        hn_files = _parquet_files(root, "cn_holder_num", min_year=as_of_dt.year - 3)
        if hn_files:
            try:
                rows = dcon.execute(
                    """
                    WITH ranked AS (
                        SELECT
                            substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                            CAST(shareholder_cnt_change_ratio AS DOUBLE) AS chg_ratio,
                            ROW_NUMBER() OVER (
                                PARTITION BY substr(CAST(symbol AS VARCHAR), 1, 6)
                                ORDER BY substr(CAST(report_date AS VARCHAR), 1, 10) DESC,
                                         substr(CAST(shareholder_cnt_ann_date AS VARCHAR), 1, 10) DESC
                            ) AS rn
                        FROM read_parquet($files, union_by_name=true)
                        WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = ANY($codes)
                          AND shareholder_cnt_ann_date IS NOT NULL
                          AND trim(CAST(shareholder_cnt_ann_date AS VARCHAR)) <> ''
                          AND substr(CAST(shareholder_cnt_ann_date AS VARCHAR), 1, 10) <= $as_of
                    )
                    SELECT code6, chg_ratio FROM ranked WHERE rn = 1
                    """,
                    {"files": hn_files, "codes": codes, "as_of": anchor_day},
                ).fetchall()
                for c6, chg in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym:
                        out[sym]["holder_num_chg_pct"] = _clean_float(chg, 2)
                used_sources.append("QDC cn_holder_num (PIT batch)")
            except Exception:
                pass

    # 3. Institutional surveys past 90d (strict PIT: surv_date <= anchor_day)
    if "inst_survey_90d_cnt" in requested:
        surv_files = _parquet_files(root, "cn_governance/stk_surv", min_year=as_of_dt.year - 1)
        if surv_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(ts_code AS VARCHAR), 1, 6) AS code6,
                        COUNT(*) AS cnt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(ts_code AS VARCHAR), 1, 6) = ANY($codes)
                      AND surv_date IS NOT NULL
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) <= $as_of
                      AND substr(CAST(surv_date AS VARCHAR), 1, 10) >= $d90
                    GROUP BY 1
                    """,
                    {"files": surv_files, "codes": codes, "as_of": anchor_day, "d90": d90_past},
                ).fetchall()
                for c6, cnt in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym:
                        out[sym]["inst_survey_90d_cnt"] = float(int(cnt))
                used_sources.append("QDC cn_governance/stk_surv (PIT batch)")
            except Exception:
                pass

    # 4. Block trades 90d weighted discount rate
    if "block_trade_90d_discount" in requested:
        bt_files = _parquet_files(root, "cn_block_trade", min_year=as_of_dt.year - 1)
        if bt_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                        SUM(CAST(discount_rate AS DOUBLE) * 100.0 * CAST(amount AS DOUBLE)) / NULLIF(SUM(CAST(amount AS DOUBLE)), 0) AS w_disc
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = ANY($codes)
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $as_of
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d90
                      AND discount_rate IS NOT NULL AND amount > 0
                    GROUP BY 1
                    """,
                    {"files": bt_files, "codes": codes, "as_of": anchor_day, "d90": d90_past},
                ).fetchall()
                for c6, w_disc in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym:
                        out[sym]["block_trade_90d_discount"] = _clean_float(w_disc, 2)
                used_sources.append("QDC cn_block_trade (batch)")
            except Exception:
                pass

    return out, used_sources


def _load_ocf_to_netprofit_batch(
    dcon: duckdb.DuckDBPyConnection,
    root: Path,
    stock_specs: list[tuple[str, str, str, str]],
    anchor_day: str,
) -> tuple[dict[str, float | None], bool]:
    """Batch read cn_fin_statements income + cashflow for latest PIT OCF/NetProfit."""
    if not stock_specs:
        return {}, False
    inc_files = _parquet_files(root, "cn_fin_statements/income/full") or _parquet_files(root, "cn_fin_statements/income")
    cf_files = _parquet_files(root, "cn_fin_statements/cashflow/full") or _parquet_files(root, "cn_fin_statements/cashflow")
    if not inc_files or not cf_files:
        return {}, False

    code_to_sym = {c6: qsym for c6, qsym, _ts, _at in stock_specs}
    codes = list(code_to_sym.keys())
    try:
        inc_cols = {
            str(r[0])
            for r in dcon.execute(
                "DESCRIBE SELECT * FROM read_parquet($files, union_by_name=true)",
                {"files": [inc_files[-1]]},
            ).fetchall()
        }
        np_col = "PARENT_NETPROFIT" if "PARENT_NETPROFIT" in inc_cols else (
            "PARENTNETPROFIT" if "PARENTNETPROFIT" in inc_cols else None
        )
        if not np_col:
            return {}, False
        inc_rows = dcon.execute(
            f"""
            WITH ranked AS (
                SELECT
                    substr(CAST(SECURITY_CODE AS VARCHAR), 1, 6) AS code6,
                    substr(CAST(report_date AS VARCHAR), 1, 10) AS rp,
                    CAST({np_col} AS DOUBLE) AS np,
                    ROW_NUMBER() OVER (
                        PARTITION BY substr(CAST(SECURITY_CODE AS VARCHAR), 1, 6)
                        ORDER BY substr(CAST(report_date AS VARCHAR), 1, 10) DESC
                    ) AS rn
                FROM read_parquet($files, union_by_name=true)
                WHERE substr(CAST(SECURITY_CODE AS VARCHAR), 1, 6) = ANY($codes)
                  AND (notice_date IS NULL OR substr(CAST(notice_date AS VARCHAR), 1, 10) <= $as_of)
                  AND {np_col} IS NOT NULL
            )
            SELECT code6, rp, np FROM ranked WHERE rn = 1
            """,
            {"files": inc_files, "codes": codes, "as_of": anchor_day},
        ).fetchall()
        inc_map = {str(c6): (str(rp), float(np)) for c6, rp, np in inc_rows if np is not None and abs(float(np)) > 1e-6}
        if not inc_map:
            return {}, True

        cf_rows = dcon.execute(
            """
            SELECT
                substr(CAST(SECURITY_CODE AS VARCHAR), 1, 6) AS code6,
                substr(CAST(report_date AS VARCHAR), 1, 10) AS rp,
                MAX(CAST(NETCASH_OPERATE AS DOUBLE)) AS ocf
            FROM read_parquet($files, union_by_name=true)
            WHERE substr(CAST(SECURITY_CODE AS VARCHAR), 1, 6) = ANY($codes)
              AND (notice_date IS NULL OR substr(CAST(notice_date AS VARCHAR), 1, 10) <= $as_of)
              AND NETCASH_OPERATE IS NOT NULL
            GROUP BY 1, 2
            """,
            {"files": cf_files, "codes": list(inc_map.keys()), "as_of": anchor_day},
        ).fetchall()
        cf_map = {(str(c6), str(rp)): float(ocf) for c6, rp, ocf in cf_rows if ocf is not None}

        out: dict[str, float | None] = {}
        for c6, (rp, np_val) in inc_map.items():
            ocf_val = cf_map.get((c6, rp))
            if ocf_val is not None:
                sym = code_to_sym.get(c6)
                if sym:
                    out[sym] = _clean_float(ocf_val / np_val, 2)
        return out, True
    except Exception:
        return {}, False


def _load_sentiment_cb_batch(
    dcon: duckdb.DuckDBPyConnection,
    root: Path,
    stock_specs: list[tuple[str, str, str, str]],
    start_day: str,
    end_day: str,
    requested: set[str],
) -> tuple[
    dict[str, dict[str, float]],
    dict[str, dict[str, float]],
    dict[str, dict[str, float | None]],
    list[str],
]:
    """Batch read em_hot_rank, panel_news_symbol_daily, and linked CB premium (ADR-05)."""
    em_rank_by_sym: dict[str, dict[str, float]] = {}
    news_heat_by_sym: dict[str, dict[str, float]] = {}
    snaps: dict[str, dict[str, float | None]] = {qsym: {} for _c6, qsym, _ts, _at in stock_specs}
    used_sources: list[str] = []
    if not stock_specs:
        return em_rank_by_sym, news_heat_by_sym, snaps, used_sources

    code_to_sym = {c6: qsym for c6, qsym, _ts, _at in stock_specs}
    codes = list(code_to_sym.keys())

    # 1. Eastmoney hot rank
    if requested & {"em_rank_series", "em_rank_latest", "em_rank_chg_5d"}:
        hr_files = _parquet_files(root, "cn_theme_heat/em_hot_rank")
        if hr_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) AS code6,
                        substr(CAST(snap_date AS VARCHAR), 1, 10) AS sd,
                        MIN(CAST(current_rank AS DOUBLE)) AS rk
                    FROM read_parquet($files, union_by_name=true)
                    WHERE regexp_extract(CAST(symbol AS VARCHAR), '(\\d{6})', 1) = ANY($codes)
                      AND substr(CAST(snap_date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(snap_date AS VARCHAR), 1, 10) <= $d1
                      AND current_rank IS NOT NULL
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    {"files": hr_files, "codes": codes, "d0": start_day, "d1": end_day},
                ).fetchall()
                for c6, sd, rk in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym and rk is not None:
                        em_rank_by_sym.setdefault(sym, {})[str(sd)] = float(rk)
                for sym, dmap in em_rank_by_sym.items():
                    days_sorted = sorted(dmap.keys())
                    if days_sorted:
                        latest = dmap[days_sorted[-1]]
                        snaps[sym]["em_rank_latest"] = _clean_float(latest, 0)
                        if len(days_sorted) >= 2:
                            ref_idx = max(0, len(days_sorted) - 6)
                            # Positive = rank improved (moved to smaller rank number)
                            snaps[sym]["em_rank_chg_5d"] = _clean_float(dmap[days_sorted[ref_idx]] - latest, 0)
                used_sources.append("QDC cn_theme_heat/em_hot_rank (batch)")
            except Exception:
                pass

    # 2. News heat daily panel
    if "news_heat_series" in requested:
        nh_files = _parquet_files(root, "imai_infolayer/panel_news_symbol_daily")
        if nh_files:
            try:
                rows = dcon.execute(
                    """
                    SELECT
                        substr(CAST(symbol AS VARCHAR), 1, 6) AS code6,
                        substr(CAST(trade_date AS VARCHAR), 1, 10) AS td,
                        SUM(CAST(news_cnt AS DOUBLE)) AS ncnt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE substr(CAST(symbol AS VARCHAR), 1, 6) = ANY($codes)
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $d0
                      AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $d1
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    {"files": nh_files, "codes": codes, "d0": start_day, "d1": end_day},
                ).fetchall()
                for c6, td, ncnt in rows:
                    sym = code_to_sym.get(str(c6))
                    if sym and ncnt is not None:
                        news_heat_by_sym.setdefault(sym, {})[str(td)] = float(ncnt)
                used_sources.append("QDC imai_infolayer/panel_news_symbol_daily (batch)")
            except Exception:
                pass

    # 3. Convertible bond conversion premium rate (if linked CB exists)
    if "cb_premium_rate_pct" in requested:
        linked_cbs = {
            KNOWN_STOCK_TO_CB_MAP[c6][0]: code_to_sym[c6]
            for c6 in codes
            if c6 in KNOWN_STOCK_TO_CB_MAP
        }
        if linked_cbs:
            cb_files = _parquet_files(root, "cn_cb_daily", min_year=int(end_day[:4]) - 1)
            if cb_files:
                try:
                    rows = dcon.execute(
                        """
                        WITH ranked AS (
                            SELECT
                                CAST(symbol AS VARCHAR) AS cb_sym,
                                CAST(conv_premium_rate AS DOUBLE) AS prem,
                                ROW_NUMBER() OVER (
                                    PARTITION BY CAST(symbol AS VARCHAR)
                                    ORDER BY substr(CAST(trade_date AS VARCHAR), 1, 10) DESC
                                ) AS rn
                            FROM read_parquet($files, union_by_name=true)
                            WHERE CAST(symbol AS VARCHAR) = ANY($syms)
                              AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $d1
                              AND conv_premium_rate IS NOT NULL
                        )
                        SELECT cb_sym, prem FROM ranked WHERE rn = 1
                        """,
                        {"files": cb_files, "syms": list(linked_cbs.keys()), "d1": end_day},
                    ).fetchall()
                    for cb_sym, prem in rows:
                        stock_sym = linked_cbs.get(str(cb_sym))
                        if stock_sym:
                            snaps[stock_sym]["cb_premium_rate_pct"] = _clean_float(prem, 2)
                    used_sources.append("QDC cn_cb_daily (batch)")
                except Exception:
                    pass

    return em_rank_by_sym, news_heat_by_sym, snaps, used_sources


def _load_macro_anchors(
    macro_keys: list[str],
    aligned_days: list[str],
    cockpit_db_path: str | Path | None = None,
) -> tuple[dict[str, list[float | None]], bool]:
    """Read requested market-wide macro anchor curves from market_cockpit.sqlite (?mode=ro)."""
    if not macro_keys or not aligned_days:
        return {}, False
    cpath = Path(cockpit_db_path).resolve() if cockpit_db_path else default_cockpit_db_path().resolve()
    if not cpath.exists():
        return {k: [None] * len(aligned_days) for k in macro_keys}, False

    start_d = aligned_days[0][:10]
    end_d = aligned_days[-1][:10]
    out: dict[str, list[float | None]] = {}
    conn = connect_cockpit_ro(cpath)
    try:
        for mk in macro_keys:
            field = mk.split("macro:", 1)[1] if mk.startswith("macro:") else mk
            meta = ALLOWED_OVERLAY_FIELDS.get(field)
            if not meta:
                out[mk] = [None] * len(aligned_days)
                continue
            tbl = meta.get("table", "market_daily_macro_panel")
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (tbl,),
            ).fetchone()
            if exists is None:
                out[mk] = [None] * len(aligned_days)
                continue
            rows = conn.execute(
                f"SELECT trade_day, {field} AS val FROM {tbl} WHERE trade_day BETWEEN ? AND ? ORDER BY trade_day ASC",
                (start_d, end_d),
            ).fetchall()
            val_by_day = {str(r["trade_day"])[:10]: _clean_float(r["val"], 4) for r in rows if r["val"] is not None}
            out[mk] = [val_by_day.get(d[:10]) for d in aligned_days]
    finally:
        conn.close()
    return out, True


# ---------------------------------------------------------------------------
# Main Universal Multi-Asset Compare Engine
# ---------------------------------------------------------------------------

def compare_assets(
    symbols: Sequence[str | dict[str, Any]],
    *,
    window_days: int = 60,
    preset_window: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    freq: str = "1d",
    intraday_date: str | None = None,
    intraday_days: int = 1,
    benchmark: str = "000300.XSHG",
    adjust: str = "qfq",
    as_of_date: str | None = None,
    metrics: Sequence[str] | None = None,
    include_radar: bool = True,
    qdc_root: str | Path | None = None,
    market_db_path: str | Path | None = None,
    cockpit_db_path: str | Path | None = None,
    quant_lake_root: str | Path | None = None,
) -> dict[str, Any]:
    """Universal multi-asset compare engine (>=1 stocks/indices/ETFs, 0 LLM, strictly read-only)."""
    if not symbols:
        raise ValueError("symbols must contain at least 1 asset")

    freq_clean = str(freq or "1d").strip()
    if freq_clean not in VALID_FREQS:
        raise ValueError(f"freq must be one of {VALID_FREQS}")

    adj = str(adjust or "qfq").strip().lower()
    if adj not in VALID_ADJUSTS:
        raise ValueError(f"adjust must be one of {VALID_ADJUSTS}")

    clean_intraday_days = int(intraday_days)
    if clean_intraday_days < 1 or clean_intraday_days > 20:
        raise ValueError("intraday_days must be between 1 and 20")

    win = int(window_days)
    if win < 2 or win > 2500:
        raise ValueError("window_days must be between 2 and 2500")

    pwin: str | None = None
    if preset_window is not None and str(preset_window).strip():
        pwin = str(preset_window).strip().lower()
        if pwin not in VALID_PRESET_WINDOWS:
            raise ValueError(f"preset_window must be one of {VALID_PRESET_WINDOWS}")

    clean_start: str | None = None
    clean_end: str | None = None
    if start_date and str(start_date).strip():
        clean_start = str(start_date).strip()[:10]
        date.fromisoformat(clean_start)
    if end_date and str(end_date).strip():
        clean_end = str(end_date).strip()[:10]
        date.fromisoformat(clean_end)
    if clean_start and clean_end and clean_start > clean_end:
        raise ValueError("start_date must be <= end_date")

    clean_intraday: str | None = None
    if intraday_date and str(intraday_date).strip():
        clean_intraday = str(intraday_date).strip()[:10]
        date.fromisoformat(clean_intraday)

    # Parse and deduplicate assets (NO upper limit!)
    parsed: list[tuple[str, str, str, str]] = []
    seen_syms: set[str] = set()
    for raw in symbols:
        c6, qsym, ts_code, atype = _parse_asset_spec(raw)
        if qsym in seen_syms:
            continue
        seen_syms.add(qsym)
        parsed.append((c6, qsym, ts_code, atype))
    if not parsed:
        raise ValueError("symbols must contain at least 1 valid asset")

    # Normalize benchmark: 'none', or a symbol in parsed (Pair Alpha), or an index/asset symbol
    bench_raw = str(benchmark or "none").strip()
    if bench_raw.lower() == "none" or not bench_raw:
        bench_sym = "none"
        bench_is_member = False
        bench_type = "none"
    else:
        _, b_qsym, _, b_atype = _parse_asset_spec(bench_raw)
        bench_sym = b_qsym
        bench_is_member = bench_sym in seen_syms
        bench_type = b_atype

    # Requested metrics set (on-demand scanning!)
    if metrics is None:
        # Backward-compatible lightweight default: basic valuation/financial/5D mainflow only
        requested_metrics: set[str] = {
            "period_return_pct",
            "excess_return_pct",
            "max_drawdown_pct",
            "annualized_volatility_pct",
            "sharpe_rough",
            "market_cap_yuan",
            "pe_ttm",
            "pb",
            "ps_ttm",
            "revenue_yoy_pct",
            "netprofit_yoy_pct",
            "gross_margin_pct",
            "net_margin_pct",
            "roe_pct",
            "debt_to_assets_pct",
            "main_net_5d_yuan",
        }
        explicit_metrics_mode = False
    else:
        requested_metrics = {str(m).strip() for m in metrics if str(m).strip()}
        explicit_metrics_mode = True

    stock_specs = [p for p in parsed if p[3] == "stock"]
    index_specs = [p for p in parsed if p[3] == "index"]
    etf_specs = [p for p in parsed if p[3] == "etf"]
    stock_ids = [p[1] for p in stock_specs]
    index_ids = [p[1] for p in index_specs]
    etf_ids = [p[1] for p in etf_specs]

    db_path = Path(market_db_path) if market_db_path else get_market_db_path(configured_only=False)
    root = Path(qdc_root).resolve() if qdc_root else default_qdc_root()
    lake_root = Path(quant_lake_root).resolve() if quant_lake_root else get_quant_config().quant_lake_root

    names_map: dict[str, str] = {qsym: NAME_BY_SYMBOL[qsym] for _, qsym, _, _ in parsed if qsym in NAME_BY_SYMBOL}
    ind_map: dict[str, str] = {}
    val_latest_map: dict[str, dict[str, Any]] = {}
    val_series_by_inst: dict[str, dict[str, dict[str, float | None]]] = {}
    fin_map: dict[str, dict[str, Any]] = {}
    mf_by_inst: dict[str, dict[str, dict[str, float | None]]] = {}
    mf_5d_map: dict[str, float | None] = {}
    circ_shares_map: dict[str, float] = {}
    bars_by_inst: dict[str, dict[str, dict[str, float]]] = {}
    pre_close_by_inst: dict[str, float] = {}
    bench_closes_by_axis: dict[str, float] = {}
    bench_pre_close: float | None = None
    sources: list[str] = []
    scanned_modules: list[str] = ["price_bars"]

    is_minute_kline = freq_clean in ("5m", "15m", "30m", "60m")
    is_intraday = freq_clean == "1m" or is_minute_kline
    adj_by_inst: dict[str, list[tuple[str, float]]] = {}

    # Determine anchor_day
    anchor_day = clean_end or (as_of_date[:10] if as_of_date else None) or clean_intraday

    # ------------------------------------------------------------------
    # Step 1: Load metadata, daily bars, and SQLite stock metrics (batch)
    # ------------------------------------------------------------------
    need_mainflow_ts = bool(requested_metrics & {"main_net_cum", "main_net_daily", "main_net_ratio", "mega_net_cum", "main_net_window_yuan"})
    need_mainflow_5d = bool(requested_metrics & {"main_net_5d_yuan"}) or include_radar or not explicit_metrics_mode
    need_val_ts = bool(requested_metrics & {"pe_ttm_series", "pb_series", "ps_ttm_series"})
    need_val_snap = bool(
        requested_metrics & {"market_cap_yuan", "pe_ttm", "pe_3y_percentile", "pb", "ps_ttm", "turnover_rate"}
    ) or include_radar or not explicit_metrics_mode
    need_fin_snap = bool(
        requested_metrics
        & {
            "revenue_yoy_pct",
            "netprofit_yoy_pct",
            "gross_margin_pct",
            "net_margin_pct",
            "roe_pct",
            "debt_to_assets_pct",
        }
    ) or include_radar or not explicit_metrics_mode

    if db_path is not None and Path(db_path).exists():
        con = connect_ro(db_path)
        try:
            sources.append("qdc_market.sqlite (?mode=ro)")
            all_ids = [p[1] for p in parsed]
            ph_all = ",".join("?" for _ in all_ids)

            for r in con.execute(
                f"SELECT instrument_id, name FROM instrument_identity WHERE instrument_id IN ({ph_all}) ORDER BY publication_id ASC",
                all_ids,
            ).fetchall():
                if r[1]:
                    names_map[str(r[0])] = str(r[1])

            if stock_ids:
                ph_st = ",".join("?" for _ in stock_ids)
                for r in con.execute(
                    f"SELECT instrument_id, l1_name, l2_name FROM stock_industry WHERE instrument_id IN ({ph_st}) ORDER BY snapshot_date ASC, publication_id ASC",
                    stock_ids,
                ).fetchall():
                    lbl = str(r[2] or r[1] or "").strip()
                    if lbl:
                        ind_map[str(r[0])] = lbl

            if not anchor_day:
                max_candidates: list[str] = []
                if stock_ids:
                    ph_st = ",".join("?" for _ in stock_ids)
                    rm = con.execute(f"SELECT MAX(trade_day) FROM stock_daily WHERE instrument_id IN ({ph_st})", stock_ids).fetchone()
                    if rm and rm[0]:
                        max_candidates.append(str(rm[0]))
                if index_ids:
                    ph_ix = ",".join("?" for _ in index_ids)
                    rm = con.execute(f"SELECT MAX(trade_day) FROM index_daily WHERE index_code IN ({ph_ix})", index_ids).fetchone()
                    if rm and rm[0]:
                        max_candidates.append(str(rm[0]))
                if max_candidates:
                    anchor_day = max(max_candidates)

            if not anchor_day:
                anchor_day = datetime.now(timezone.utc).date().isoformat()

            # Compute cutoff_day for daily/weekly/monthly queries
            anchor_dt = date.fromisoformat(anchor_day)
            cutoff_day = _compute_cutoff_day(anchor_dt, clean_start, pwin, freq_clean, win)

            # Load stock daily bars (for daily/weekly/monthly, or pre_close for single-day 1m intraday)
            if stock_ids:
                ph_st = ",".join("?" for _ in stock_ids)
                if adj in ("qfq", "hfq") and (not is_intraday or is_minute_kline):
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, effective_day, hfq_factor
                        FROM stock_adj_factor
                        WHERE instrument_id IN ({ph_st}) AND effective_day <= ?
                        ORDER BY effective_day ASC, publication_id ASC
                        """,
                        [*stock_ids, anchor_day],
                    ).fetchall():
                        if r[2] is not None and math.isfinite(float(r[2])) and float(r[2]) > 0:
                            adj_by_inst.setdefault(str(r[0]), []).append((str(r[1]), float(r[2])))

                if not is_intraday:
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, trade_day, open, high, low, close, volume_shares, amount_yuan
                        FROM stock_daily
                        WHERE instrument_id IN ({ph_st}) AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*stock_ids, cutoff_day, anchor_day],
                    ).fetchall():
                        if r[5] is None or float(r[5]) <= 0:
                            continue
                        iid = str(r[0])
                        tday = str(r[1])
                        bars_by_inst.setdefault(iid, {})[tday] = {
                            "open": float(r[2] or r[5]),
                            "high": float(r[3] or r[5]),
                            "low": float(r[4] or r[5]),
                            "close": float(r[5]),
                            "raw_close": float(r[5]),
                            "volume": float(r[6] or 0.0),
                            "amount": float(r[7] or 0.0),
                        }
                elif freq_clean == "1m" and clean_intraday_days == 1:
                    # Single-day 1m intraday pre_close lookup from stock_daily (< target_day)
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, trade_day, close
                        FROM stock_daily
                        WHERE instrument_id IN ({ph_st}) AND trade_day < ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*stock_ids, anchor_day],
                    ).fetchall():
                        if r[2] is not None and float(r[2]) > 0:
                            pre_close_by_inst[str(r[0])] = float(r[2])

                # Valuation (latest + optional daily series)
                if need_val_snap or need_val_ts:
                    scanned_modules.append("valuation_sqlite")
                    val_cut = cutoff_day if need_val_ts else (anchor_dt - timedelta(days=30)).isoformat()
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, trade_day, close, pe_ttm, pb, ps_ttm, market_cap, circulating_shares
                        FROM stock_valuation_daily
                        WHERE instrument_id IN ({ph_st}) AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*stock_ids, val_cut, anchor_day],
                    ).fetchall():
                        iid = str(r[0])
                        td = str(r[1])
                        val_latest_map[iid] = {
                            "close": _clean_float(r[2], 2),
                            "pe_ttm": _clean_float(r[3], 2),
                            "pb": _clean_float(r[4], 2),
                            "ps_ttm": _clean_float(r[5], 2),
                            "market_cap_yuan": _clean_float(r[6], 2),
                        }
                        if r[7] is not None and float(r[7]) > 0:
                            circ_shares_map[iid] = float(r[7])
                        if need_val_ts:
                            val_series_by_inst.setdefault(iid, {})[td] = {
                                "pe_ttm": _clean_float(r[3], 2),
                                "pb": _clean_float(r[4], 2),
                                "ps_ttm": _clean_float(r[5], 2),
                            }
                    # Fallback if latest valuation older than 30d
                    missing_val = [iid for iid in stock_ids if iid not in val_latest_map]
                    if missing_val:
                        ph_mv = ",".join("?" for _ in missing_val)
                        for r in con.execute(
                            f"""
                            SELECT instrument_id, trade_day, close, pe_ttm, pb, ps_ttm, market_cap, circulating_shares
                            FROM stock_valuation_daily
                            WHERE instrument_id IN ({ph_mv}) AND trade_day <= ?
                            ORDER BY trade_day ASC, publication_id ASC
                            """,
                            [*missing_val, anchor_day],
                        ).fetchall():
                            iid = str(r[0])
                            val_latest_map[iid] = {
                                "close": _clean_float(r[2], 2),
                                "pe_ttm": _clean_float(r[3], 2),
                                "pb": _clean_float(r[4], 2),
                                "ps_ttm": _clean_float(r[5], 2),
                                "market_cap_yuan": _clean_float(r[6], 2),
                            }
                            if r[7] is not None and float(r[7]) > 0:
                                circ_shares_map[iid] = float(r[7])

                # Financial current (latest PIT notice_date <= anchor_day if notice_date populated)
                if need_fin_snap:
                    scanned_modules.append("financial_sqlite")
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, total_operating_revenue_yoy_pct, parent_netprofit_yoy_pct,
                               sales_gross_margin_pct, sales_net_margin_pct, weighted_roe_pct, debt_to_assets_pct
                        FROM stock_financial_current
                        WHERE instrument_id IN ({ph_st})
                          AND (notice_date IS NULL OR notice_date = '' OR substr(notice_date, 1, 10) <= ?)
                        ORDER BY report_period ASC, publication_id ASC
                        """,
                        [*stock_ids, anchor_day],
                    ).fetchall():
                        fin_map[str(r[0])] = {
                            "revenue_yoy_pct": _clean_float(r[1], 2),
                            "netprofit_yoy_pct": _clean_float(r[2], 2),
                            "gross_margin_pct": _clean_float(r[3], 2),
                            "net_margin_pct": _clean_float(r[4], 2),
                            "roe_pct": _clean_float(r[5], 2),
                            "debt_to_assets_pct": _clean_float(r[6], 2),
                        }

                # Mainflow daily (batch)
                if need_mainflow_ts or need_mainflow_5d:
                    scanned_modules.append("mainflow_sqlite")
                    mf_cut = cutoff_day if need_mainflow_ts else (anchor_dt - timedelta(days=15)).isoformat()
                    for r in con.execute(
                        f"""
                        SELECT instrument_id, trade_day, main_net_amount, main_net_ratio, mega_net_amount
                        FROM stock_mainflow_daily
                        WHERE instrument_id IN ({ph_st}) AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*stock_ids, mf_cut, anchor_day],
                    ).fetchall():
                        iid = str(r[0])
                        td = str(r[1])
                        mf_by_inst.setdefault(iid, {})[td] = {
                            "main_net_amount": _clean_float(r[2], 2),
                            "main_net_ratio": _clean_float(r[3], 2),
                            "mega_net_amount": _clean_float(r[4], 2),
                        }
                    for iid, dmap in mf_by_inst.items():
                        last5 = [d for d in sorted(dmap.keys()) if dmap[d].get("main_net_amount") is not None][-5:]
                        if last5:
                            mf_5d_map[iid] = round(sum(float(dmap[d]["main_net_amount"] or 0.0) for d in last5), 2)

            # Index daily bars from SQLite (both requested indices and external index benchmark)
            sqlite_index_codes = list(index_ids)
            if bench_sym != "none" and not bench_is_member and bench_type == "index" and bench_sym not in sqlite_index_codes:
                sqlite_index_codes.append(bench_sym)

            if sqlite_index_codes:
                ph_ix = ",".join("?" for _ in sqlite_index_codes)
                if not is_intraday:
                    for r in con.execute(
                        f"""
                        SELECT index_code, trade_day, open, high, low, close, volume, amount
                        FROM index_daily
                        WHERE index_code IN ({ph_ix}) AND trade_day >= ? AND trade_day <= ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*sqlite_index_codes, cutoff_day, anchor_day],
                    ).fetchall():
                        if r[5] is None or float(r[5]) <= 0:
                            continue
                        icode = str(r[0])
                        tday = str(r[1])
                        bar = {
                            "open": float(r[2] or r[5]),
                            "high": float(r[3] or r[5]),
                            "low": float(r[4] or r[5]),
                            "close": float(r[5]),
                            "volume": float(r[6] or 0.0),
                            "amount": float(r[7] or 0.0),
                        }
                        if icode in seen_syms:
                            bars_by_inst.setdefault(icode, {})[tday] = bar
                        if icode == bench_sym and not bench_is_member:
                            bench_closes_by_axis[tday] = float(r[5])
                elif freq_clean == "1m" and clean_intraday_days == 1:
                    for r in con.execute(
                        f"""
                        SELECT index_code, trade_day, close
                        FROM index_daily
                        WHERE index_code IN ({ph_ix}) AND trade_day < ?
                        ORDER BY trade_day ASC, publication_id ASC
                        """,
                        [*sqlite_index_codes, anchor_day],
                    ).fetchall():
                        if r[2] is not None and float(r[2]) > 0:
                            icode = str(r[0])
                            if icode in seen_syms:
                                pre_close_by_inst[icode] = float(r[2])
                            if icode == bench_sym and not bench_is_member:
                                bench_pre_close = float(r[2])
        finally:
            con.close()
    else:
        if not anchor_day:
            anchor_day = datetime.now(timezone.utc).date().isoformat()
        anchor_dt = date.fromisoformat(anchor_day)
        cutoff_day = _compute_cutoff_day(anchor_dt, clean_start, pwin, freq_clean, win)

    # ------------------------------------------------------------------
    # Step 2: DuckDB batch queries for ETF/missing daily bars OR intraday 1m/5m
    # ------------------------------------------------------------------
    dcon = duckdb.connect(":memory:")
    try:
        if not is_intraday:
            lookback_yrs = max(2, int(anchor_day[:4]) - int(cutoff_day[:4]) + 1)

            def _load_duckdb_daily_batch(dataset: str, syms_batch: list[str], is_bench_only: bool = False) -> None:
                if not syms_batch:
                    return
                files = _resolve_series_parquet_files(root, dataset, anchor_day, lookback_years=lookback_yrs)
                if not files:
                    return
                rows = dcon.execute(
                    """
                    SELECT
                        CAST(symbol AS VARCHAR) AS sym,
                        strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') AS td,
                        LAST(CAST(open AS DOUBLE)) AS o,
                        MAX(CAST(high AS DOUBLE)) AS h,
                        MIN(CAST(low AS DOUBLE)) AS l,
                        LAST(CAST(close AS DOUBLE)) AS c,
                        MAX(CAST(volume AS DOUBLE)) AS v,
                        MAX(CAST(amount AS DOUBLE)) AS amt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE CAST(symbol AS VARCHAR) = ANY($syms)
                      AND close IS NOT NULL
                      AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') >= $d0
                      AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') <= $d1
                    GROUP BY 1, 2
                    ORDER BY 1 ASC, 2 ASC
                    """,
                    {"files": files, "syms": syms_batch, "d0": cutoff_day, "d1": anchor_day},
                ).fetchall()
                if rows:
                    sources.append(f"QDC {dataset} (DuckDB batch)")
                for sym, td, o, h, l, c, v, amt in rows:
                    if c is None or float(c) <= 0:
                        continue
                    s = str(sym)
                    d_s = str(td)
                    bar = {
                        "open": float(o or c),
                        "high": float(h or c),
                        "low": float(l or c),
                        "close": float(c),
                        "volume": float(v or 0.0),
                        "amount": float(amt or 0.0),
                    }
                    if not is_bench_only and s in seen_syms:
                        bars_by_inst.setdefault(s, {})[d_s] = bar
                    if s == bench_sym and not bench_is_member:
                        bench_closes_by_axis[d_s] = float(c)

            # ETFs always from cn_etf_1d
            if etf_ids:
                _load_duckdb_daily_batch("cn_etf_1d", etf_ids)

            # Missing indices fallback to cn_index_1d
            missing_idx = [s for s in index_ids if not bars_by_inst.get(s)]
            if bench_sym != "none" and not bench_is_member and bench_type == "index" and not bench_closes_by_axis:
                missing_idx.append(bench_sym)
            if missing_idx:
                _load_duckdb_daily_batch("cn_index_1d", list(dict.fromkeys(missing_idx)))

            # Missing stocks fallback to cn_daily_full
            missing_st = [s for s in stock_ids if not bars_by_inst.get(s)]
            if missing_st:
                _load_duckdb_daily_batch("cn_daily_full", missing_st)

            # External ETF or stock benchmark
            if bench_sym != "none" and not bench_is_member and not bench_closes_by_axis:
                if bench_type == "etf":
                    _load_duckdb_daily_batch("cn_etf_1d", [bench_sym], is_bench_only=True)
                elif bench_type == "stock":
                    _load_duckdb_daily_batch("cn_daily_full", [bench_sym], is_bench_only=True)

            # Apply qfq / hfq adjustment to A-share stocks (indices & ETFs stay raw)
            if stock_ids and adj in ("qfq", "hfq"):
                def _hfq_factor(iid: str, tday: str) -> float:
                    pairs = adj_by_inst.get(iid)
                    if not pairs:
                        return 1.0
                    fac = 1.0
                    for eff, val in pairs:
                        if eff <= tday:
                            fac = val
                        else:
                            break
                    return fac

                for sid in stock_ids:
                    dmap = bars_by_inst.get(sid)
                    if not dmap:
                        continue
                    sorted_days = sorted(dmap.keys())
                    latest_hfq = _hfq_factor(sid, sorted_days[-1]) if sorted_days else 1.0
                    if latest_hfq <= 0:
                        latest_hfq = 1.0
                    for tday in sorted_days:
                        b = dmap[tday]
                        b.setdefault("raw_close", b["close"])
                        hf = _hfq_factor(sid, tday)
                        mult = (hf / latest_hfq) if adj == "qfq" else hf
                        if abs(mult - 1.0) > 1e-9:
                            b["open"] = b["open"] * mult
                            b["high"] = b["high"] * mult
                            b["low"] = b["low"] * mult
                            b["close"] = b["close"] * mult

            # Resample to 1w / 1M if requested
            if freq_clean in ("1w", "1M"):
                for sym in list(bars_by_inst.keys()):
                    bars_by_inst[sym] = _resample_bars(bars_by_inst[sym], freq_clean)
                if bench_closes_by_axis and not bench_is_member:
                    b_pseudo = {
                        d: {"open": c, "high": c, "low": c, "close": c, "volume": 0.0, "amount": 0.0}
                        for d, c in bench_closes_by_axis.items()
                    }
                    b_res = _resample_bars(b_pseudo, freq_clean)
                    bench_closes_by_axis = {d: b["close"] for d, b in b_res.items()}
        else:
            # Intraday 1m (single/multi-day) OR minute K-lines 5m/15m/30m/60m (batch 5m -> in-memory resample)
            target_day = clean_end or clean_intraday or anchor_day
            use_datetime_axis = is_minute_kline or clean_intraday_days > 1
            base_min_freq = "1m" if freq_clean == "1m" else "5m"

            max_days_keep: int | None = None
            if freq_clean == "1m" and clean_intraday_days == 1:
                day_start = datetime.fromisoformat(f"{target_day}T00:00:00+08:00")
                day_end = day_start + timedelta(days=1)
                ts_min = int(day_start.timestamp() * 1000)
                ts_max = int(day_end.timestamp() * 1000)
                min_cal_day = target_day
                max_files = 3
            elif freq_clean == "1m":
                max_days_keep = clean_intraday_days
                pad_cal = clean_intraday_days * 2 + 12
                min_cal_day = (date.fromisoformat(target_day) - timedelta(days=pad_cal)).isoformat()
                day_start = datetime.fromisoformat(f"{min_cal_day}T00:00:00+08:00")
                day_end = datetime.fromisoformat(f"{target_day}T00:00:00+08:00") + timedelta(days=1)
                ts_min = int(day_start.timestamp() * 1000)
                ts_max = int(day_end.timestamp() * 1000)
                max_files = max(clean_intraday_days + 10, 15)
            else:
                # 5m / 15m / 30m / 60m minute K-lines
                if clean_start:
                    min_cal_day = clean_start
                    max_days_keep = None
                    span_days = max(1, (date.fromisoformat(target_day) - date.fromisoformat(clean_start)).days + 1)
                    max_files = min(max(span_days + 5, 10), 65)
                elif clean_intraday_days > 1:
                    max_days_keep = clean_intraday_days
                    pad_cal = clean_intraday_days * 2 + 12
                    min_cal_day = (date.fromisoformat(target_day) - timedelta(days=pad_cal)).isoformat()
                    max_files = max(clean_intraday_days + 10, 15)
                elif clean_intraday and not pwin:
                    max_days_keep = 1
                    min_cal_day = target_day
                    max_files = 3
                else:
                    default_min_days = {"5m": 10, "15m": 20, "30m": 30, "60m": 45}.get(freq_clean, 15)
                    max_days_keep = min(win, default_min_days)
                    pad_cal = int(max_days_keep * 1.8) + 15
                    min_cal_day = (date.fromisoformat(target_day) - timedelta(days=pad_cal)).isoformat()
                    max_files = min(max(max_days_keep + 12, 15), 65)
                day_start = datetime.fromisoformat(f"{min_cal_day}T00:00:00+08:00")
                day_end = datetime.fromisoformat(f"{target_day}T00:00:00+08:00") + timedelta(days=1)
                ts_min = int(day_start.timestamp() * 1000)
                ts_max = int(day_end.timestamp() * 1000)

            def _load_intraday_batch(asset_grp: str, syms_batch: list[str], is_bench_only: bool = False) -> None:
                if not syms_batch:
                    return
                ds = f"stocks_{base_min_freq}" if asset_grp == "stock" else f"cn_{asset_grp}_{base_min_freq}"
                if not use_datetime_axis:
                    files = _resolve_intraday_parquet_files(root, ds, target_day)
                else:
                    files = _resolve_minute_kline_parquet_files(
                        root, ds, target_day, max_files=max_files, start_date=min_cal_day
                    )
                if not files:
                    return
                rows = dcon.execute(
                    """
                    SELECT
                        CAST(symbol AS VARCHAR) AS sym,
                        CAST(ts AS BIGINT) AS ts_ms,
                        CAST(open AS DOUBLE) AS o,
                        CAST(high AS DOUBLE) AS h,
                        CAST(low AS DOUBLE) AS l,
                        CAST(close AS DOUBLE) AS c,
                        CAST(volume AS DOUBLE) AS v,
                        CAST(amount AS DOUBLE) AS amt
                    FROM read_parquet($files, union_by_name=true)
                    WHERE CAST(symbol AS VARCHAR) = ANY($syms)
                      AND ts >= $t0 AND ts < $t1
                      AND close IS NOT NULL
                    ORDER BY sym ASC, ts ASC
                    """,
                    {"files": files, "syms": syms_batch, "t0": ts_min, "t1": ts_max},
                ).fetchall()
                if rows:
                    sources.append(f"QDC {ds} ({target_day} batch)")
                for sym, ts_ms, o, h, l, c, v, amt in rows:
                    if c is None or float(c) <= 0:
                        continue
                    s = str(sym)
                    dt_sh = datetime.fromtimestamp(int(ts_ms) / 1000.0, SHANGHAI_TZ)
                    axis_key = dt_sh.strftime("%Y-%m-%d %H:%M") if use_datetime_axis else dt_sh.strftime("%H:%M")
                    bar = {
                        "open": float(o or c),
                        "high": float(h or c),
                        "low": float(l or c),
                        "close": float(c),
                        "volume": float(v or 0.0),
                        "amount": float(amt or 0.0),
                    }
                    if not is_bench_only and s in seen_syms:
                        bars_by_inst.setdefault(s, {})[axis_key] = bar
                    if s == bench_sym and not bench_is_member:
                        bench_closes_by_axis[axis_key] = float(c)

            if stock_ids:
                _load_intraday_batch("stock", stock_ids)
            if index_ids:
                _load_intraday_batch("index", index_ids)
            if etf_ids:
                _load_intraday_batch("etf", etf_ids)
                if freq_clean == "1m" and clean_intraday_days == 1:
                    # Batch pre_close for ETFs from cn_etf_1d
                    etf_d_files = _resolve_series_parquet_files(root, "cn_etf_1d", target_day, lookback_years=1)
                    if etf_d_files:
                        try:
                            prows = dcon.execute(
                                """
                                WITH ranked AS (
                                    SELECT
                                        CAST(symbol AS VARCHAR) AS sym,
                                        CAST(close AS DOUBLE) AS c,
                                        ROW_NUMBER() OVER (PARTITION BY CAST(symbol AS VARCHAR) ORDER BY ts DESC) AS rn
                                    FROM read_parquet($files, union_by_name=true)
                                    WHERE CAST(symbol AS VARCHAR) = ANY($syms)
                                      AND strftime((to_timestamp(ts / 1000.0) AT TIME ZONE 'UTC') + INTERVAL 8 HOUR, '%Y-%m-%d') < $td
                                      AND close IS NOT NULL
                                )
                                SELECT sym, c FROM ranked WHERE rn = 1
                                """,
                                {"files": etf_d_files, "syms": etf_ids, "td": target_day},
                            ).fetchall()
                            for sym, c in prows:
                                if c is not None and float(c) > 0:
                                    pre_close_by_inst[str(sym)] = float(c)
                        except Exception:
                            pass

            if bench_sym != "none" and not bench_is_member:
                _load_intraday_batch(bench_type if bench_type in ("stock", "index", "etf") else "index", [bench_sym], is_bench_only=True)

            # Trim multi-day intraday / minute K-lines to last max_days_keep trading days
            if use_datetime_axis and max_days_keep is not None:
                distinct_days = sorted({k[:10] for dmap in bars_by_inst.values() for k in dmap})
                if len(distinct_days) > max_days_keep:
                    keep_days = set(distinct_days[-max_days_keep:])
                    for sym in list(bars_by_inst.keys()):
                        bars_by_inst[sym] = {k: v for k, v in bars_by_inst[sym].items() if k[:10] in keep_days}
                    if bench_closes_by_axis:
                        bench_closes_by_axis = {k: v for k, v in bench_closes_by_axis.items() if k[:10] in keep_days}

            # Apply qfq / hfq adjustment to A-share stock minute K-lines before resampling
            if is_minute_kline and stock_ids and adj in ("qfq", "hfq"):
                def _hfq_factor_min(iid: str, tday: str) -> float:
                    pairs = adj_by_inst.get(iid)
                    if not pairs:
                        return 1.0
                    fac = 1.0
                    for eff, val in pairs:
                        if eff <= tday:
                            fac = val
                        else:
                            break
                    return fac

                for sid in stock_ids:
                    dmap = bars_by_inst.get(sid)
                    if not dmap:
                        continue
                    sorted_keys = sorted(dmap.keys())
                    latest_hfq = _hfq_factor_min(sid, sorted_keys[-1][:10]) if sorted_keys else 1.0
                    if latest_hfq <= 0:
                        latest_hfq = 1.0
                    for k in sorted_keys:
                        b = dmap[k]
                        hf = _hfq_factor_min(sid, k[:10])
                        mult = (hf / latest_hfq) if adj == "qfq" else hf
                        if abs(mult - 1.0) > 1e-9:
                            b["open"] = b["open"] * mult
                            b["high"] = b["high"] * mult
                            b["low"] = b["low"] * mult
                            b["close"] = b["close"] * mult

            # In-memory resample 5m -> 15m / 30m / 60m (zero extra disk reads)
            if freq_clean in _MINUTE_RESAMPLE_STEPS:
                for sym in list(bars_by_inst.keys()):
                    bars_by_inst[sym] = _resample_minute_bars(bars_by_inst[sym], freq_clean)
                if bench_closes_by_axis and not bench_is_member:
                    b_pseudo = {
                        k: {"open": c, "high": c, "low": c, "close": c, "volume": 0.0, "amount": 0.0}
                        for k, c in bench_closes_by_axis.items()
                    }
                    b_res = _resample_minute_bars(b_pseudo, freq_clean)
                    bench_closes_by_axis = {k: b["close"] for k, b in b_res.items()}

        # ------------------------------------------------------------------
        # Step 3: Align X-axis (`aligned_axis`: dates or HH:MM)
        # ------------------------------------------------------------------
        all_axis_set: set[str] = set()
        for dmap in bars_by_inst.values():
            all_axis_set.update(dmap.keys())
        sorted_axis = sorted(all_axis_set)
        if not is_intraday and not clean_start and not pwin:
            aligned_axis = sorted_axis[-win:]
        else:
            aligned_axis = sorted_axis

        eff_start = aligned_axis[0] if (aligned_axis and not is_intraday) else (clean_start or cutoff_day)
        eff_end = aligned_axis[-1] if (aligned_axis and not is_intraday) else anchor_day

        # ------------------------------------------------------------------
        # Step 4: On-demand 7-module heavy DuckDB batch scans (ZERO scan if unchecked!)
        # ------------------------------------------------------------------
        pe_3y_pct_map: dict[str, float | None] = {}
        need_val_parquet = (
            bool(stock_ids)
            and not is_intraday
            and (
                "pe_3y_percentile" in requested_metrics
                or (need_val_ts and any(iid not in val_series_by_inst for iid in stock_ids))
                or (not explicit_metrics_mode)
            )
        )
        if need_val_parquet:
            val_dir = root / "cn_valuation_1d" / "full"
            val_files = [p.as_posix() for p in sorted(val_dir.glob("*.parquet"))] if val_dir.exists() else []
            if not val_files:
                val_files = _parquet_files(root, "cn_valuation_1d", min_year=int(anchor_day[:4]) - 3)
            if val_files:
                scanned_modules.append("valuation_3y_duckdb")
                cutoff_3y = (date.fromisoformat(anchor_day) - timedelta(days=3 * 366)).isoformat()
                try:
                    rows = dcon.execute(
                        """
                        SELECT symbol, substr(CAST(trade_date AS VARCHAR), 1, 10) AS td, pe_ttm, pb, ps_ttm
                        FROM read_parquet($1, union_by_name=true)
                        WHERE symbol = ANY($2)
                          AND substr(CAST(trade_date AS VARCHAR), 1, 10) >= $3
                          AND substr(CAST(trade_date AS VARCHAR), 1, 10) <= $4
                        """,
                        [val_files, stock_ids, cutoff_3y, anchor_day],
                    ).fetchall()
                    hist_pe: dict[str, list[float]] = {}
                    for sym, td, pe, pb_v, ps_v in rows:
                        s = str(sym)
                        if pe is not None and math.isfinite(float(pe)) and 0 < float(pe) <= 500:
                            hist_pe.setdefault(s, []).append(float(pe))
                        if need_val_ts and str(td) >= eff_start:
                            val_series_by_inst.setdefault(s, {}).setdefault(
                                str(td),
                                {
                                    "pe_ttm": _clean_float(pe, 2),
                                    "pb": _clean_float(pb_v, 2),
                                    "ps_ttm": _clean_float(ps_v, 2),
                                },
                            )
                    if hist_pe or need_val_ts:
                        sources.append("QDC cn_valuation_1d (DuckDB batch)")
                    for iid, vals in hist_pe.items():
                        cur_pe = (val_latest_map.get(iid) or {}).get("pe_ttm")
                        if cur_pe is not None and cur_pe > 0 and vals:
                            le = sum(1 for v in vals if v <= cur_pe)
                            pe_3y_pct_map[iid] = round((le / len(vals)) * 100.0, 1)
                except Exception:
                    pass

        # Margin batch (ONLY if margin metrics explicitly requested)
        margin_by_sym: dict[str, dict[str, tuple[float | None, float | None]]] = {}
        if not is_intraday and stock_specs and (requested_metrics & {"margin_balance", "margin_net_buy_cum", "margin_balance_latest"}):
            margin_by_sym, ok_m = _load_margin_batch(dcon, root, stock_specs, eff_start, eff_end)
            if ok_m:
                scanned_modules.append("margin_duckdb")
                sources.append("QDC cn_margin (DuckDB batch)")

        # ETF passive batch (ONLY if etf_passive metrics explicitly requested)
        etf_passive_by_sym: dict[str, dict[str, dict[str, float | None]]] = {}
        etf_shares_by_sym: dict[str, dict[str, float]] = {}
        if not is_intraday and (
            requested_metrics
            & {
                "etf_passive_cum",
                "etf_passive_daily",
                "etf_passive_float_ratio",
                "etf_shares_chg_cum",
                "etf_passive_5d_yuan",
                "etf_broad_window_yuan",
                "etf_sector_window_yuan",
            }
        ):
            raw_close_by_sym = {
                sym: {
                    td: float(b.get("raw_close") or b["close"])
                    for td, b in (bars_by_inst.get(sym) or {}).items()
                    if (b.get("raw_close") or b.get("close"))
                }
                for _c6, sym, _ts, _at in stock_specs
            }
            etf_passive_by_sym, etf_shares_by_sym, ep_src = _load_etf_passive_batch(
                dcon,
                root,
                lake_root,
                stock_specs,
                etf_specs,
                eff_start,
                eff_end,
                raw_close_by_sym=raw_close_by_sym,
                circ_shares_map=circ_shares_map,
            )
            if ep_src:
                scanned_modules.append("etf_passive_duckdb")
                sources.extend(ep_src)

        # Chip & Inst PIT snapshots (ONLY if requested)
        chip_inst_snaps: dict[str, dict[str, float | None]] = {}
        if stock_specs and (
            requested_metrics
            & {"unlock_90d_float_ratio", "holder_num_chg_pct", "inst_survey_90d_cnt", "block_trade_90d_discount"}
        ):
            chip_inst_snaps, ci_src = _load_chip_inst_snapshots_batch(
                dcon, root, stock_specs, anchor_day, requested_metrics
            )
            if ci_src:
                scanned_modules.append("chip_inst_duckdb")
                sources.extend(ci_src)

        # OCF / NetProfit (ONLY if requested)
        ocf_map: dict[str, float | None] = {}
        if stock_specs and "ocf_to_netprofit" in requested_metrics:
            ocf_map, ok_ocf = _load_ocf_to_netprofit_batch(dcon, root, stock_specs, anchor_day)
            if ok_ocf:
                scanned_modules.append("cashflow_duckdb")
                sources.append("QDC cn_fin_statements (DuckDB batch)")

        # Sentiment & CB (ONLY if requested)
        em_rank_by_sym: dict[str, dict[str, float]] = {}
        news_heat_by_sym: dict[str, dict[str, float]] = {}
        sent_snaps: dict[str, dict[str, float | None]] = {}
        if not is_intraday and stock_specs and (
            requested_metrics & {"em_rank_series", "news_heat_series", "em_rank_latest", "em_rank_chg_5d", "cb_premium_rate_pct"}
        ):
            em_rank_by_sym, news_heat_by_sym, sent_snaps, s_src = _load_sentiment_cb_batch(
                dcon, root, stock_specs, eff_start, eff_end, requested_metrics
            )
            if s_src:
                scanned_modules.append("sentiment_cb_duckdb")
                sources.extend(s_src)
    finally:
        dcon.close()

    # Macro anchors from market_cockpit.sqlite (ONLY if requested)
    requested_macro_keys = [m for m in sorted(requested_metrics) if m.startswith("macro:")]
    macro_anchors: dict[str, list[float | None]] = {}
    if requested_macro_keys and not is_intraday:
        macro_anchors, ok_macro = _load_macro_anchors(requested_macro_keys, aligned_axis, cockpit_db_path=cockpit_db_path)
        if ok_macro:
            scanned_modules.append("macro_cockpit_sqlite")
            sources.append("market_cockpit.sqlite (?mode=ro)")

    # ------------------------------------------------------------------
    # Step 5: Compute benchmark aligned series (index OR Pair Alpha member)
    # ------------------------------------------------------------------
    if bench_is_member:
        member_bars = bars_by_inst.get(bench_sym) or {}
        bench_closes_by_axis = {k: v["close"] for k, v in member_bars.items()}
        bench_pre_close = pre_close_by_inst.get(bench_sym)

    bench_nav: list[float | None] = []
    bench_pct: list[float | None] = []
    bench_base: float | None = bench_pre_close if (is_intraday and bench_pre_close and bench_pre_close > 0) else None
    bench_valid_closes: list[float] = []
    if bench_sym != "none" and aligned_axis:
        last_b: float | None = None
        for x in aligned_axis:
            c = bench_closes_by_axis.get(x)
            if c is not None:
                last_b = c
            if last_b is not None:
                if bench_base is None:
                    bench_base = last_b
                bench_valid_closes.append(last_b)
                nav_v = round((last_b / bench_base) * 100.0, 2)
                pct_v = round(((last_b / bench_base) - 1.0) * 100.0, 2)
                bench_nav.append(nav_v)
                bench_pct.append(pct_v)
            else:
                bench_nav.append(None)
                bench_pct.append(None)

    if bench_sym != "none" and bench_valid_closes and bench_base and bench_base > 0:
        if is_intraday and bench_pre_close and bench_pre_close > 0:
            bench_ret_pct: float | None = round(((bench_valid_closes[-1] / bench_base) - 1.0) * 100.0, 2)
        elif len(bench_valid_closes) >= 2:
            bench_ret_pct = round(((bench_valid_closes[-1] / bench_valid_closes[0]) - 1.0) * 100.0, 2)
        else:
            bench_ret_pct = None
    else:
        bench_ret_pct = None

    # ------------------------------------------------------------------
    # Step 6: Assemble per-asset series, risk, CYQ, radar & on-demand metrics
    # ------------------------------------------------------------------
    timeseries_out: dict[str, dict[str, list[float | None]]] = {}
    snapshots_out: dict[str, dict[str, float | None]] = {}
    close_series_by_sym: dict[str, list[float | None]] = {}
    items_out: list[dict[str, Any]] = []
    ppy = _periods_per_year(freq_clean)

    def _set_ts(metric_key: str, sym: str, series: list[float | None]) -> None:
        timeseries_out.setdefault(metric_key, {})[sym] = series

    for c6, qsym, _ts, atype in parsed:
        dmap = bars_by_inst.get(qsym) or {}
        ordered_bars: list[dict[str, float]] = []
        pct_return_series: list[float | None] = []
        nav_series: list[float | None] = []
        excess_series: list[float | None] = []
        drawdown_series: list[float | None] = []
        open_series: list[float | None] = []
        high_series: list[float | None] = []
        low_series: list[float | None] = []
        volume_series: list[float | None] = []
        amount_series: list[float | None] = []
        close_series: list[float | None] = []

        pre_c = pre_close_by_inst.get(qsym)
        use_pre_close_base = freq_clean == "1m" and clean_intraday_days == 1
        base_close: float | None = pre_c if (use_pre_close_base and pre_c and pre_c > 0) else None
        last_close: float | None = None
        running_peak: float | None = None

        for idx, x in enumerate(aligned_axis):
            b = dmap.get(x)
            if b is not None:
                ordered_bars.append(b)
                last_close = b["close"]
                open_series.append(_clean_float(b["open"], 4))
                high_series.append(_clean_float(b["high"], 4))
                low_series.append(_clean_float(b["low"], 4))
                volume_series.append(_clean_float(b.get("volume"), 2) if b.get("volume") is not None else None)
                amount_series.append(_clean_float(b.get("amount"), 2) if b.get("amount") is not None else None)
            else:
                # ADR-02: strict None on missing bar (never zero-fill or invent phantom OHLC)
                open_series.append(None)
                high_series.append(None)
                low_series.append(None)
                volume_series.append(None)
                amount_series.append(None)
            if last_close is not None:
                if base_close is None:
                    base_close = last_close
                pct_v = round(((last_close / base_close) - 1.0) * 100.0, 2)
                nav_v = round((last_close / base_close) * 100.0, 2)
                pct_return_series.append(pct_v)
                nav_series.append(nav_v)
                close_series.append(round(last_close, 4))

                if running_peak is None or last_close > running_peak:
                    running_peak = last_close
                dd_v = round(((last_close / running_peak) - 1.0) * 100.0, 2) if running_peak > 0 else 0.0
                drawdown_series.append(dd_v)

                b_pct = bench_pct[idx] if idx < len(bench_pct) else None
                excess_series.append(round(pct_v - b_pct, 2) if b_pct is not None else None)
            else:
                pct_return_series.append(None)
                nav_series.append(None)
                excess_series.append(None)
                drawdown_series.append(None)
                close_series.append(None)

        close_series_by_sym[qsym] = close_series
        closes_only = [b["close"] for b in ordered_bars]
        risk_stats = _compute_risk_stats(closes_only, bench_ret_pct, periods_per_year=ppy)
        if is_intraday and base_close and base_close > 0 and closes_only:
            p_ret = round(((closes_only[-1] / base_close) - 1.0) * 100.0, 2)
            risk_stats["period_return_pct"] = p_ret
            risk_stats["excess_return_pct"] = round(p_ret - bench_ret_pct, 2) if bench_ret_pct is not None else None

        chip_summary = (
            _compute_chip_summary(ordered_bars)
            if not is_intraday
            else {
                "winner_rate_pct": None,
                "avg_cost": None,
                "avg_cost_deviation_pct": None,
                "concentration_90_pct": None,
            }
        )

        ohlc_summary = {
            "start_close": _clean_float(ordered_bars[0]["close"], 4) if ordered_bars else None,
            "end_close": _clean_float(ordered_bars[-1]["close"], 4) if ordered_bars else None,
            "high": _clean_float(max(b["high"] for b in ordered_bars), 4) if ordered_bars else None,
            "low": _clean_float(min(b["low"] for b in ordered_bars), 4) if ordered_bars else None,
            "total_volume": _clean_float(sum(b.get("volume", 0.0) for b in ordered_bars), 2) if ordered_bars else None,
            "total_amount_yuan": _clean_float(sum(b.get("amount", 0.0) for b in ordered_bars), 2) if ordered_bars else None,
            "bar_count": len(ordered_bars),
        }

        # ADR-02 strict null: non-stock assets NEVER receive stock-only valuation/financial/mainflow fields
        is_stock = atype == "stock"
        v = val_latest_map.get(qsym, {}) if is_stock else {}
        f = fin_map.get(qsym, {}) if is_stock else {}
        pe_pct = pe_3y_pct_map.get(qsym) if is_stock else None
        mf_5d = mf_5d_map.get(qsym) if is_stock else None
        mcap = v.get("market_cap_yuan") if is_stock else None

        # ---- Build requested timeseries for this asset ----
        if "amount_yuan" in requested_metrics:
            _set_ts(
                "amount_yuan",
                qsym,
                [_clean_float(dmap[x]["amount"], 2) if x in dmap and dmap[x].get("amount") else None for x in aligned_axis],
            )
        if "turnover_rate" in requested_metrics:
            c_sh = circ_shares_map.get(qsym) if is_stock else None
            if c_sh and c_sh > 0:
                _set_ts(
                    "turnover_rate",
                    qsym,
                    [_clean_float((dmap[x]["volume"] / c_sh) * 100.0, 2) if x in dmap else None for x in aligned_axis],
                )
            else:
                _set_ts("turnover_rate", qsym, [None] * len(aligned_axis))
        if "amplitude_pct" in requested_metrics:
            amp_s: list[float | None] = []
            prev_c_val: float | None = pre_c if is_intraday else None
            for x in aligned_axis:
                b = dmap.get(x)
                if b is None:
                    amp_s.append(None)
                else:
                    ref = prev_c_val if (prev_c_val and prev_c_val > 0) else b["open"]
                    amp_s.append(_clean_float(((b["high"] - b["low"]) / ref) * 100.0, 2) if ref and ref > 0 else None)
                    prev_c_val = b["close"]
            _set_ts("amplitude_pct", qsym, amp_s)

        # Capital flow timeseries (stocks only; ADR-02 None for index/ETF)
        mf_window_sum: float | None = None
        if requested_metrics & {"main_net_cum", "main_net_daily", "main_net_ratio", "mega_net_cum", "main_net_window_yuan"}:
            if is_stock and not is_intraday:
                mf_days = mf_by_inst.get(qsym) or {}
                m_cum_s: list[float | None] = []
                m_day_s: list[float | None] = []
                m_rat_s: list[float | None] = []
                mg_cum_s: list[float | None] = []
                acc_m = 0.0
                acc_mg = 0.0
                has_any_m = False
                has_any_mg = False
                for x in aligned_axis:
                    row_m = mf_days.get(x)
                    if row_m and row_m.get("main_net_amount") is not None:
                        val_m = float(row_m["main_net_amount"])
                        acc_m += val_m
                        has_any_m = True
                        m_day_s.append(round(val_m, 2))
                        m_cum_s.append(round(acc_m, 2))
                    else:
                        m_day_s.append(None)
                        m_cum_s.append(round(acc_m, 2) if has_any_m else None)
                    m_rat_s.append(row_m.get("main_net_ratio") if row_m else None)
                    if row_m and row_m.get("mega_net_amount") is not None:
                        acc_mg += float(row_m["mega_net_amount"])
                        has_any_mg = True
                        mg_cum_s.append(round(acc_mg, 2))
                    else:
                        mg_cum_s.append(round(acc_mg, 2) if has_any_mg else None)
                if has_any_m:
                    mf_window_sum = round(acc_m, 2)
                if "main_net_cum" in requested_metrics:
                    _set_ts("main_net_cum", qsym, m_cum_s)
                if "main_net_daily" in requested_metrics:
                    _set_ts("main_net_daily", qsym, m_day_s)
                if "main_net_ratio" in requested_metrics:
                    _set_ts("main_net_ratio", qsym, m_rat_s)
                if "mega_net_cum" in requested_metrics:
                    _set_ts("mega_net_cum", qsym, mg_cum_s)
            else:
                for k in ("main_net_cum", "main_net_daily", "main_net_ratio", "mega_net_cum"):
                    if k in requested_metrics:
                        _set_ts(k, qsym, [None] * len(aligned_axis))

        # Margin timeseries (stocks only)
        margin_latest: float | None = None
        if requested_metrics & {"margin_balance", "margin_net_buy_cum", "margin_balance_latest"}:
            if is_stock and not is_intraday:
                mg_days = margin_by_sym.get(qsym) or {}
                bal_s: list[float | None] = []
                nb_cum_s: list[float | None] = []
                acc_nb = 0.0
                has_nb = False
                for x in aligned_axis:
                    pair = mg_days.get(x)
                    if pair is not None:
                        bal_v, nb_v = pair
                        bal_s.append(bal_v)
                        if bal_v is not None:
                            margin_latest = bal_v
                        if nb_v is not None:
                            acc_nb += nb_v
                            has_nb = True
                            nb_cum_s.append(round(acc_nb, 2))
                        else:
                            nb_cum_s.append(round(acc_nb, 2) if has_nb else None)
                    else:
                        bal_s.append(None)
                        nb_cum_s.append(round(acc_nb, 2) if has_nb else None)
                if "margin_balance" in requested_metrics:
                    _set_ts("margin_balance", qsym, bal_s)
                if "margin_net_buy_cum" in requested_metrics:
                    _set_ts("margin_net_buy_cum", qsym, nb_cum_s)
            else:
                for k in ("margin_balance", "margin_net_buy_cum"):
                    if k in requested_metrics:
                        _set_ts(k, qsym, [None] * len(aligned_axis))

        # ETF passive flow & ETF shares timeseries
        ep_5d: float | None = None
        ep_broad_win: float | None = None
        ep_sector_win: float | None = None
        if requested_metrics & {
            "etf_passive_cum",
            "etf_passive_daily",
            "etf_passive_float_ratio",
            "etf_shares_chg_cum",
            "etf_passive_5d_yuan",
            "etf_broad_window_yuan",
            "etf_sector_window_yuan",
        }:
            if is_stock and not is_intraday:
                ep_days = etf_passive_by_sym.get(qsym) or {}
                ep_cum_s: list[float | None] = []
                ep_day_s: list[float | None] = []
                ep_rat_s: list[float | None] = []
                acc_ep = 0.0
                acc_br = 0.0
                acc_sc = 0.0
                has_ep = False
                daily_vals_for_5d: list[float] = []
                for x in aligned_axis:
                    rec = ep_days.get(x)
                    if rec and rec.get("passive_flow_yuan") is not None:
                        pv = float(rec["passive_flow_yuan"])
                        acc_ep += pv
                        acc_br += float(rec.get("broad_etf_flow_yuan") or 0.0)
                        acc_sc += float(rec.get("sector_etf_flow_yuan") or 0.0)
                        has_ep = True
                        daily_vals_for_5d.append(pv)
                        ep_day_s.append(round(pv, 2))
                        ep_cum_s.append(round(acc_ep, 2))
                        ep_rat_s.append(rec.get("passive_float_ratio_pct"))
                    else:
                        ep_day_s.append(None)
                        ep_cum_s.append(round(acc_ep, 2) if has_ep else None)
                        ep_rat_s.append(None)
                if has_ep:
                    ep_broad_win = round(acc_br, 2)
                    ep_sector_win = round(acc_sc, 2)
                    ep_5d = round(sum(daily_vals_for_5d[-5:]), 2)
                if "etf_passive_cum" in requested_metrics:
                    _set_ts("etf_passive_cum", qsym, ep_cum_s)
                if "etf_passive_daily" in requested_metrics:
                    _set_ts("etf_passive_daily", qsym, ep_day_s)
                if "etf_passive_float_ratio" in requested_metrics:
                    _set_ts("etf_passive_float_ratio", qsym, ep_rat_s)
                if "etf_shares_chg_cum" in requested_metrics:
                    _set_ts("etf_shares_chg_cum", qsym, [None] * len(aligned_axis))
            elif atype == "etf" and not is_intraday:
                for k in ("etf_passive_cum", "etf_passive_daily", "etf_passive_float_ratio"):
                    if k in requested_metrics:
                        _set_ts(k, qsym, [None] * len(aligned_axis))
                if "etf_shares_chg_cum" in requested_metrics:
                    sh_days = etf_shares_by_sym.get(qsym) or {}
                    base_sh: float | None = None
                    sh_chg_s: list[float | None] = []
                    for x in aligned_axis:
                        sh_v = sh_days.get(x)
                        if sh_v is not None:
                            if base_sh is None:
                                base_sh = sh_v
                            sh_chg_s.append(round(sh_v - base_sh, 2))
                        else:
                            sh_chg_s.append(None)
                    _set_ts("etf_shares_chg_cum", qsym, sh_chg_s)
            else:
                for k in ("etf_passive_cum", "etf_passive_daily", "etf_passive_float_ratio", "etf_shares_chg_cum"):
                    if k in requested_metrics:
                        _set_ts(k, qsym, [None] * len(aligned_axis))

        # Rolling CYQ timeseries
        if requested_metrics & {"cyq_winner_rate", "cyq_cost_deviation"}:
            if not is_intraday:
                w_ser, d_ser = _compute_rolling_cyq_series(dmap, aligned_axis)
            else:
                w_ser = [None] * len(aligned_axis)
                d_ser = [None] * len(aligned_axis)
            if "cyq_winner_rate" in requested_metrics:
                _set_ts("cyq_winner_rate", qsym, w_ser)
            if "cyq_cost_deviation" in requested_metrics:
                _set_ts("cyq_cost_deviation", qsym, d_ser)

        # Valuation timeseries (stocks only)
        if need_val_ts:
            if is_stock and not is_intraday:
                vdays = val_series_by_inst.get(qsym) or {}
                for mk, col in (("pe_ttm_series", "pe_ttm"), ("pb_series", "pb"), ("ps_ttm_series", "ps_ttm")):
                    if mk in requested_metrics:
                        _set_ts(mk, qsym, [(vdays.get(x) or {}).get(col) for x in aligned_axis])
            else:
                for mk in ("pe_ttm_series", "pb_series", "ps_ttm_series"):
                    if mk in requested_metrics:
                        _set_ts(mk, qsym, [None] * len(aligned_axis))

        # Sentiment timeseries (stocks only)
        if "em_rank_series" in requested_metrics:
            if is_stock and not is_intraday:
                rmap = em_rank_by_sym.get(qsym) or {}
                _set_ts("em_rank_series", qsym, [_clean_float(rmap.get(x), 0) for x in aligned_axis])
            else:
                _set_ts("em_rank_series", qsym, [None] * len(aligned_axis))
        if "news_heat_series" in requested_metrics:
            if is_stock and not is_intraday:
                nmap = news_heat_by_sym.get(qsym) or {}
                _set_ts("news_heat_series", qsym, [_clean_float(nmap.get(x), 0) for x in aligned_axis])
            else:
                _set_ts("news_heat_series", qsym, [None] * len(aligned_axis))

        # ---- Build snapshot dict for this asset (strict ADR-02 null for non-applicable) ----
        ci_s = chip_inst_snaps.get(qsym, {}) if is_stock else {}
        st_s = sent_snaps.get(qsym, {}) if is_stock else {}
        snap: dict[str, float | None] = {
            "period_return_pct": risk_stats["period_return_pct"],
            "excess_return_pct": risk_stats["excess_return_pct"],
            "max_drawdown_pct": risk_stats["max_drawdown_pct"],
            "annualized_volatility_pct": risk_stats["annualized_volatility_pct"],
            "sharpe_rough": risk_stats["sharpe_rough"],
            "close": v.get("close") if is_stock and v.get("close") is not None else ohlc_summary["end_close"],
            "market_cap_yuan": mcap,
            "pe_ttm": v.get("pe_ttm") if is_stock else None,
            "pe_3y_percentile": pe_pct,
            "pb": v.get("pb") if is_stock else None,
            "ps_ttm": v.get("ps_ttm") if is_stock else None,
            "revenue_yoy_pct": f.get("revenue_yoy_pct") if is_stock else None,
            "netprofit_yoy_pct": f.get("netprofit_yoy_pct") if is_stock else None,
            "gross_margin_pct": f.get("gross_margin_pct") if is_stock else None,
            "net_margin_pct": f.get("net_margin_pct") if is_stock else None,
            "roe_pct": f.get("roe_pct") if is_stock else None,
            "debt_to_assets_pct": f.get("debt_to_assets_pct") if is_stock else None,
            "ocf_to_netprofit": ocf_map.get(qsym) if is_stock else None,
            "main_net_5d_yuan": mf_5d,
            "main_net_window_yuan": mf_window_sum if is_stock else None,
            "margin_balance_latest": margin_latest if is_stock else None,
            "etf_passive_5d_yuan": ep_5d if is_stock else None,
            "etf_broad_window_yuan": ep_broad_win if is_stock else None,
            "etf_sector_window_yuan": ep_sector_win if is_stock else None,
            "cyq_winner_rate": chip_summary["winner_rate_pct"],
            "cyq_cost_deviation": chip_summary["avg_cost_deviation_pct"],
            "cyq_concentration_90": chip_summary["concentration_90_pct"],
            "unlock_90d_float_ratio": ci_s.get("unlock_90d_float_ratio") if is_stock else None,
            "holder_num_chg_pct": ci_s.get("holder_num_chg_pct") if is_stock else None,
            "inst_survey_90d_cnt": ci_s.get("inst_survey_90d_cnt") if is_stock else None,
            "block_trade_90d_discount": ci_s.get("block_trade_90d_discount") if is_stock else None,
            "em_rank_latest": st_s.get("em_rank_latest") if is_stock else None,
            "em_rank_chg_5d": st_s.get("em_rank_chg_5d") if is_stock else None,
            "cb_premium_rate_pct": st_s.get("cb_premium_rate_pct") if is_stock else None,
        }
        snapshots_out[qsym] = snap

        # 6-dimension radar (preserved for backward compatibility)
        radar_obj: dict[str, Any] | None = None
        if include_radar:
            missing_dims: list[str] = []
            if is_stock and pe_pct is not None:
                r_val = round(_clamp(100.0 - pe_pct), 1)
            elif is_stock and v.get("pe_ttm") is not None and v["pe_ttm"] > 0:
                r_val = round(_clamp(100.0 - min(100.0, v["pe_ttm"] * 1.2)), 1)
            else:
                r_val = 50.0
                missing_dims.append("valuation_cheapness")

            g_vals = [x for x in (f.get("revenue_yoy_pct"), f.get("netprofit_yoy_pct")) if x is not None] if is_stock else []
            if g_vals:
                r_growth = round(_clamp(50.0 + (sum(g_vals) / len(g_vals)) * 0.8), 1)
            else:
                r_growth = 50.0
                missing_dims.append("growth")

            p_scores: list[float] = []
            if is_stock and f.get("gross_margin_pct") is not None:
                p_scores.append(_clamp(f["gross_margin_pct"] * 1.1))
            if is_stock and f.get("roe_pct") is not None:
                p_scores.append(_clamp(f["roe_pct"] * 3.0))
            if p_scores:
                r_prof = round(sum(p_scores) / len(p_scores), 1)
            else:
                r_prof = 50.0
                missing_dims.append("profitability")

            if risk_stats["period_return_pct"] is not None:
                r_mom = round(_clamp(50.0 + risk_stats["period_return_pct"] * 1.2), 1)
            else:
                r_mom = 50.0
                missing_dims.append("momentum")

            if is_stock and mf_5d is not None and mcap and mcap > 0:
                r_flow = round(_clamp(50.0 + (mf_5d / mcap) * 100.0 * 30.0), 1)
            elif is_stock and mf_5d is not None:
                r_flow = round(_clamp(50.0 + (15.0 if mf_5d > 0 else -15.0)), 1)
            else:
                r_flow = 50.0
                missing_dims.append("capital_flow")

            if chip_summary["winner_rate_pct"] is not None:
                r_chip = chip_summary["winner_rate_pct"]
            else:
                r_chip = 50.0
                missing_dims.append("chip_profit")

            radar_obj = {
                "valuation_cheapness": r_val,
                "growth": r_growth,
                "profitability": r_prof,
                "momentum": r_mom,
                "capital_flow": r_flow,
                "chip_profit": r_chip,
                "missing_dims": missing_dims,
            }

        items_out.append(
            {
                "code6": c6,
                "symbol": qsym,
                "name": names_map.get(qsym, c6),
                "asset_type": atype,
                "industry": ind_map.get(qsym) if is_stock else None,
                "pct_return_series": pct_return_series,
                "nav_series": nav_series,
                "excess_series": excess_series,
                "drawdown_series": drawdown_series,
                "open_series": open_series,
                "high_series": high_series,
                "low_series": low_series,
                "close_series": close_series,
                "volume_series": volume_series,
                "amount_series": amount_series,
                "ohlc_summary": ohlc_summary,
                "risk": risk_stats,
                "chip": chip_summary,
                "radar": radar_obj,
                "metrics": {
                    "close": snap["close"],
                    "market_cap_yuan": snap["market_cap_yuan"],
                    "pe_ttm": snap["pe_ttm"],
                    "pe_3y_percentile": snap["pe_3y_percentile"],
                    "pb": snap["pb"],
                    "ps_ttm": snap["ps_ttm"],
                    "revenue_yoy_pct": snap["revenue_yoy_pct"],
                    "netprofit_yoy_pct": snap["netprofit_yoy_pct"],
                    "gross_margin_pct": snap["gross_margin_pct"],
                    "net_margin_pct": snap["net_margin_pct"],
                    "roe_pct": snap["roe_pct"],
                    "debt_to_assets_pct": snap["debt_to_assets_pct"],
                    "main_net_5d_yuan": snap["main_net_5d_yuan"],
                },
            }
        )

    # Pairwise correlation matrix (ONLY if requested)
    correlation_matrix: dict[str, Any] | None = None
    if "return_corr_matrix" in requested_metrics:
        scanned_modules.append("return_corr_matrix")
        correlation_matrix = _compute_correlation_matrix([p[1] for p in parsed], close_series_by_sym)

    return {
        "window_days": win,
        "preset_window": pwin,
        "freq": freq_clean,
        "intraday_days": clean_intraday_days,
        "start_date": eff_start if not is_intraday else (aligned_axis[0][:10] if (aligned_axis and " " in aligned_axis[0]) else (clean_intraday or anchor_day)),
        "end_date": eff_end if not is_intraday else (aligned_axis[-1][:10] if (aligned_axis and " " in aligned_axis[-1]) else (clean_intraday or anchor_day)),
        "intraday_date": (clean_intraday or anchor_day) if is_intraday else None,
        "benchmark": bench_sym,
        "benchmark_is_member": bench_is_member,
        "adjust": adj,
        "as_of_date": (aligned_axis[-1] if (aligned_axis and not is_intraday) else anchor_day),
        "dates": aligned_axis,
        "benchmark_nav": bench_nav if bench_sym != "none" else [],
        "benchmark_pct_return": bench_pct if bench_sym != "none" else [],
        "benchmark_return_pct": bench_ret_pct if bench_sym != "none" else None,
        "requested_metrics": sorted(requested_metrics),
        "stocks": items_out,
        "assets": items_out,
        "timeseries": timeseries_out,
        "snapshots": snapshots_out,
        "macro_anchors": macro_anchors,
        "correlation_matrix": correlation_matrix,
        "contract": {
            "writes_performed": False,
            "llm_calls": 0,
            "missing_policy": "adr02_null_no_zero_fill",
            "pit_policy": "adr01_ann_date_le_as_of",
            "sources": list(dict.fromkeys(sources)),
            "scanned_modules": list(dict.fromkeys(scanned_modules)),
        },
    }
