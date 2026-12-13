"""Three Serendipity signature alternative-data derivative factor templates (ADR-02 / ADR-05 / ADR-14).

Templates:
1. ``graph_upstream_momentum``: supply-chain upstream N-day momentum spillover via RO graph adjacency.
2. ``news_positive_catalyst_density``: trailing K-day frozen positive news catalyst density
   (strictly keyed by ``available_date <= trade_day``, ``intraday_usable=False`` per ADR-14).
3. ``board_leader_diffusion``: Eastmoney board (or Shenwan L1 fallback) leader-to-follower diffusion score.
"""
from __future__ import annotations

from typing import Any

import polars as pl

from app.quant_studio.data_provider import QdcDuckDbPanelProvider


SERENDIPITY_FACTOR_TEMPLATES: dict[str, dict[str, Any]] = {
    "graph_upstream_momentum": {
        "name": "产业链上游动量溢出 (Graph Upstream Momentum)",
        "category": "serendipity_alt",
        "description": "基于 Serendipity 全局标准对象产业链图谱，计算下游个股对应上游环节标的近 N 日加权平均动量。",
        "default_params": {"lookback_days": 10},
        "intraday_usable": True,
        "adr_notes": "无上游邻居的个股按 ADR-02 保留 NULL 不补零；仅作量化因子消费，严守 ADR-05 不回写主观总分。",
    },
    "news_positive_catalyst_density": {
        "name": "近 K 日冻结正向新闻催化密度 (Frozen News Catalyst Density)",
        "category": "serendipity_alt",
        "description": "基于 Serendipity 冻结新闻与 QDC 信息层，按 available_date <= trade_day 统计近 K 日正向催化净密度。",
        "default_params": {"window_days": 5, "intraday_strict": False},
        "intraday_usable": False,
        "adr_notes": "严格遵守 ADR-14：日级新闻仅允许盘后研究口径（intraday_usable=False），intraday_strict=True 时硬阻断。",
    },
    "board_leader_diffusion": {
        "name": "东财板块龙头领涨扩散分 (Board Leader Diffusion)",
        "category": "serendipity_alt",
        "description": "基于东财板块观测成员（缺板块表时降级申万一级行业），计算板块内领涨龙头 N 日收益与个股自身收益之差。",
        "default_params": {"lookback_days": 5, "top_k": 3},
        "intraday_usable": True,
        "adr_notes": "遵循 ADR-02 仅使用已观测成员计算，绝不虚构全体板块分母。",
    },
}


def list_serendipity_templates() -> list[dict[str, Any]]:
    return [{"template_id": k, **v} for k, v in SERENDIPITY_FACTOR_TEMPLATES.items()]


def compute_serendipity_template_factor(
    template_id: str,
    provider: QdcDuckDbPanelProvider,
    *,
    panel: pl.DataFrame | None = None,
    params: dict[str, Any] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Compute one of the 3 built-in Serendipity alternative factor templates without lookahead."""
    if template_id not in SERENDIPITY_FACTOR_TEMPLATES:
        raise ValueError(
            f"Unknown Serendipity factor template '{template_id}'. "
            f"Supported: {sorted(SERENDIPITY_FACTOR_TEMPLATES)}"
        )
    merged_params = {**SERENDIPITY_FACTOR_TEMPLATES[template_id]["default_params"], **(params or {})}

    base_panel = (
        panel
        if panel is not None
        else provider.get_panel(
            start_date=start_date,
            end_date=end_date,
            columns=["trade_day", "instrument_id", "hfq_close", "ret_1d", "sw_l1_code"],
        )
    )
    if base_panel.is_empty():
        return (
            pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64}),
            {"template_id": template_id, "params": merged_params, "intraday_usable": False},
        )

    if template_id == "graph_upstream_momentum":
        return _compute_graph_upstream_momentum(base_panel, provider, merged_params)
    if template_id == "news_positive_catalyst_density":
        return _compute_news_catalyst_density(base_panel, provider, merged_params)
    if template_id == "board_leader_diffusion":
        return _compute_board_leader_diffusion(base_panel, provider, merged_params)
    raise ValueError(f"Unhandled template: {template_id}")


def _compute_graph_upstream_momentum(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
    params: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    n_days = max(1, int(params.get("lookback_days", 10)))
    adj = provider.get_graph_adjacency()

    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["trade_day", "instrument_id"])
    if adj.is_empty():
        out = keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("raw_value"))
        return out, {
            "template_id": "graph_upstream_momentum",
            "params": params,
            "graph_edges": 0,
            "intraday_usable": True,
        }

    # Strictly backward N-day momentum for upstream instruments
    mom_df = (
        panel.select(["trade_day", "instrument_id", "hfq_close"])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            (
                pl.col("hfq_close") / pl.col("hfq_close").shift(n_days).over("instrument_id") - 1.0
            ).alias("up_mom")
        )
        .select(
            "trade_day",
            pl.col("instrument_id").alias("upstream_instrument_id"),
            "up_mom",
        )
        .filter(pl.col("up_mom").is_finite())
    )

    joined = (
        adj.select(["upstream_instrument_id", "downstream_instrument_id", "weight"])
        .join(mom_df, on="upstream_instrument_id", how="inner")
        .with_columns((pl.col("up_mom") * pl.col("weight")).alias("_wmom"))
        .group_by(["trade_day", "downstream_instrument_id"])
        .agg(
            pl.col("_wmom").sum().alias("_sum_w"),
            pl.col("weight").sum().alias("_den"),
        )
        .with_columns(
            pl.when(pl.col("_den") > 1e-12)
            .then(pl.col("_sum_w") / pl.col("_den"))
            .otherwise(None)
            .alias("raw_value")
        )
        .select(
            "trade_day",
            pl.col("downstream_instrument_id").alias("instrument_id"),
            "raw_value",
        )
    )

    out = keys.join(joined, on=["trade_day", "instrument_id"], how="left").sort(
        ["trade_day", "instrument_id"]
    )
    return out, {
        "template_id": "graph_upstream_momentum",
        "params": params,
        "graph_edges": adj.height,
        "intraday_usable": True,
    }


def _compute_news_catalyst_density(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
    params: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    window_days = max(1, int(params.get("window_days", 5)))
    intraday_strict = bool(params.get("intraday_strict", False))

    if intraday_strict:
        raise PermissionError(
            "ADR-14 hard block: news_positive_catalyst_density uses day-level news "
            "(intraday_usable=False) and is forbidden when intraday_strict=True"
        )

    min_d = str(panel["trade_day"].min())
    max_d = str(panel["trade_day"].max())
    news_df = provider.get_frozen_news_signals(
        start_date=None,
        end_date=max_d,
        mode="eod_research",
        intraday_strict=False,
    )
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["instrument_id", "trade_day"])
    if news_df.is_empty():
        out = keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("raw_value")).sort(
            ["trade_day", "instrument_id"]
        )
        return out, {
            "template_id": "news_positive_catalyst_density",
            "params": params,
            "intraday_usable": False,
            "adr14_mode": "eod_research",
            "news_rows_used": 0,
        }

    # Strictly PIT: map each news available_date to the first trade_day >= available_date
    trade_days = sorted(keys["trade_day"].unique().to_list())
    td_df = pl.DataFrame({"trade_day": trade_days}).with_columns(
        pl.col("trade_day").str.to_date("%Y-%m-%d").alias("_td")
    )
    news_dated = (
        news_df.filter(pl.col("available_date") <= max_d)
        .with_columns(pl.col("available_date").str.to_date("%Y-%m-%d").alias("_ad"))
        .sort("_ad")
        .join_asof(td_df.sort("_td"), left_on="_ad", right_on="_td", strategy="forward")
        .filter(pl.col("trade_day").is_not_null())
        .group_by(["trade_day", "instrument_id"])
        .agg(
            pl.col("news_count").sum().alias("n_cnt"),
            pl.col("positive_count").sum().alias("pos_cnt"),
            pl.col("negative_count").sum().alias("neg_cnt"),
        )
    )

    merged = (
        keys.join(news_dated, on=["trade_day", "instrument_id"], how="left")
        .with_columns(
            pl.col("n_cnt").fill_null(0).cast(pl.Float64),
            pl.col("pos_cnt").fill_null(0).cast(pl.Float64),
            pl.col("neg_cnt").fill_null(0).cast(pl.Float64),
        )
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            pl.col("n_cnt").rolling_sum(window_size=window_days, min_samples=1).over("instrument_id").alias("_win_n"),
            pl.col("pos_cnt").rolling_sum(window_size=window_days, min_samples=1).over("instrument_id").alias("_win_pos"),
            pl.col("neg_cnt").rolling_sum(window_size=window_days, min_samples=1).over("instrument_id").alias("_win_neg"),
        )
        .with_columns(
            pl.when(pl.col("_win_n") > 0)
            .then((pl.col("_win_pos") - pl.col("_win_neg")) / (pl.col("_win_n") + 1.0))
            .otherwise(None)
            .alias("raw_value")
        )
        .filter(pl.col("trade_day") >= min_d)
        .select(["trade_day", "instrument_id", "raw_value"])
        .sort(["trade_day", "instrument_id"])
    )
    return merged, {
        "template_id": "news_positive_catalyst_density",
        "params": params,
        "intraday_usable": False,
        "adr14_mode": "eod_research",
        "news_rows_used": news_dated.height,
    }


def _compute_board_leader_diffusion(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
    params: dict[str, Any],
) -> tuple[pl.DataFrame, dict[str, Any]]:
    n_days = max(1, int(params.get("lookback_days", 5)))
    top_k = max(1, int(params.get("top_k", 3)))

    ret_df = (
        panel.select([c for c in ("trade_day", "instrument_id", "hfq_close", "sw_l1_code") if c in panel.columns])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            (
                pl.col("hfq_close") / pl.col("hfq_close").shift(n_days).over("instrument_id") - 1.0
            ).alias("own_mom")
        )
    )

    max_d = str(panel["trade_day"].max())
    board_df = provider.get_eastmoney_board_members(trade_day=max_d)
    source_used = "eastmoney_board"
    if not board_df.is_empty():
        mapped = ret_df.join(
            board_df.select(["board_code", "instrument_id"]).unique(),
            on="instrument_id",
            how="inner",
        )
        grp_col = "board_code"
    elif "sw_l1_code" in ret_df.columns:
        source_used = "sw_l1_fallback"
        mapped = ret_df.filter(pl.col("sw_l1_code").is_not_null())
        grp_col = "sw_l1_code"
    else:
        out = panel.select(["trade_day", "instrument_id"]).with_columns(
            pl.lit(None, dtype=pl.Float64).alias("raw_value")
        )
        return out, {
            "template_id": "board_leader_diffusion",
            "params": params,
            "board_source": "none",
            "intraday_usable": True,
        }

    # For each (trade_day, group), mean of top_k leader returns minus stock's own return
    leaders = (
        mapped.filter(pl.col("own_mom").is_finite())
        .with_columns(
            pl.col("own_mom").rank(method="ordinal", descending=True).over(["trade_day", grp_col]).alias("_rk")
        )
        .filter(pl.col("_rk") <= top_k)
        .group_by(["trade_day", grp_col])
        .agg(pl.col("own_mom").mean().alias("leader_mom"))
    )

    diffused = (
        mapped.join(leaders, on=["trade_day", grp_col], how="left")
        .with_columns((pl.col("leader_mom") - pl.col("own_mom")).alias("diff_score"))
        .group_by(["trade_day", "instrument_id"])
        .agg(pl.col("diff_score").mean().alias("raw_value"))
    )

    out = (
        panel.select(["trade_day", "instrument_id"])
        .unique()
        .join(diffused, on=["trade_day", "instrument_id"], how="left")
        .sort(["trade_day", "instrument_id"])
    )
    return out, {
        "template_id": "board_leader_diffusion",
        "params": params,
        "board_source": source_used,
        "intraday_usable": True,
    }
