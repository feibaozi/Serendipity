"""Serendipity signature alternative-data templates & 5 built-in PIT alpha factors.

Preserves the 3 legacy Serendipity factor templates (ADR-02 / ADR-05 / ADR-14):
1. ``graph_upstream_momentum``
2. ``news_positive_catalyst_density``
3. ``board_leader_diffusion``

Adds the 5 out-of-the-box deterministic PIT Serendipity OS factors (SOP 23 Package O1):
1. ``graph_demand_pull_diffusion_5d``: ``rev=4`` ``demand_pull/+1`` 1-hop incoming edges + M2 ``stock_weights`` + PIT 5d excess return spread.
2. ``graph_cost_substitute_pressure_10d``: ``cost_input|substitute/-1`` incoming edges + M2 ``stock_weights`` + PIT 10d negative pressure exposure.
3. ``chain_purity_mainflow_consensus_5d``: M2 ``stock_weights`` + PIT 5d main net inflow / amount_yuan ratio.
4. ``earnings_surprise_credibility_pit``: read-only ``QDCData/imai_events/{forecast_value,fulfillment}`` strictly ``available_date <= trade_day``.
5. ``news_novelty_risk_adjusted_5d``: read-only ``QDCData/imai_infolayer/panel_news_symbol_daily`` strictly ``trade_date <= trade_day``, 5d ``(novel_cnt - 2*risk_cnt)`` 60d rolling Z-Score.

Strict invariants:
- Zero LLM calls (``llm_calls=0``).
- Zero writes to ``qdc_market.sqlite`` or ``QDCData``.
- Strictly PIT-causal (ADR-18) and partial-missing ``null`` without zero-filling (ADR-02).
"""
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import sqlite3
from typing import Any

import polars as pl

from app.domains.catalog import (
    flatten_chain_nodes,
    get_stock_exposure,
    list_domains,
    load_domain_chain,
    normalize_stock_weights,
)
from app.quant_studio.config import normalize_instrument_id, utc_now_iso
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


SERENDIPITY_BUILTIN_FACTORS: dict[str, dict[str, Any]] = {
    "graph_demand_pull_diffusion_5d": {
        "factor_id": "graph_demand_pull_diffusion_5d",
        "name": "需求拉动产业链补涨扩散 (5日)",
        "category": "serendipity_graph",
        "direction": 1,
        "intraday_usable": True,
        "hypothesis": "当下游/拉动端环节在近 5 日率先走强时，沿 rev=4 demand_pull/+1 1 跳边向上游高纯度受益股传导，产生纯度加权补涨扩散动量。",
        "data_sources": ["matching_network_snapshot_v2(rev=4)", "domain_chain.stock_weights", "pit_panels.hfq_close"],
        "adr_notes": "ADR-18 严格后视 5 日收益；ADR-02 未入图个股保持 NULL 不填 0；ADR-05 不回写主观分。",
    },
    "graph_cost_substitute_pressure_10d": {
        "factor_id": "graph_cost_substitute_pressure_10d",
        "name": "成本推升与替代承压暴露 (10日)",
        "category": "serendipity_graph",
        "direction": 1,
        "intraday_usable": True,
        "hypothesis": "沿 rev=4 cost_input/substitute/-1 入边，当上游原材料或替代技术环节近 10 日大幅上涨时，对应高纯度受压环节承受毛利挤压或替代压力（因子值为负向暴露，越高越不受压）。",
        "data_sources": ["matching_network_snapshot_v2(rev=4)", "domain_chain.stock_weights", "pit_panels.hfq_close"],
        "adr_notes": "ADR-18 严格后视 10 日收益；ADR-02 无负向入边个股保留 NULL。",
    },
    "chain_purity_mainflow_consensus_5d": {
        "factor_id": "chain_purity_mainflow_consensus_5d",
        "name": "产业链纯度主力资金共识 (5日)",
        "category": "serendipity_graph",
        "direction": 1,
        "intraday_usable": True,
        "hypothesis": "将 M2 业务纯度权重与近 5 日主力净流入占成交额比相乘，捕捉高纯度核心产业链标的的资金共振强度。",
        "data_sources": ["domain_chain.stock_weights", "pit_panels.main_net_inflow", "pit_panels.amount_yuan"],
        "adr_notes": "ADR-18 严格 5 日后视滚动求和；ADR-02 非产业链覆盖或缺失资金流个股保留 NULL。",
    },
    "earnings_surprise_credibility_pit": {
        "factor_id": "earnings_surprise_credibility_pit",
        "name": "业绩预告增速×历史兑现率 (PIT)",
        "category": "serendipity_event",
        "direction": 1,
        "intraday_usable": True,
        "hypothesis": "以业绩预告同比增速中值乘以公司过去 4 期预告实际兑现率，过滤惯性画饼公司并奖励高可信度业绩超预期。",
        "data_sources": ["QDCData/imai_events/forecast_value", "QDCData/imai_events/fulfillment"],
        "adr_notes": "ADR-18 严格 available_date <= trade_day 与 resolved_date <= trade_day；缺文件优雅降级全 NULL。",
    },
    "news_novelty_risk_adjusted_5d": {
        "factor_id": "news_novelty_risk_adjusted_5d",
        "name": "新颖度风险调整新闻声量 Z-Score (5日)",
        "category": "serendipity_news",
        "direction": 1,
        "intraday_usable": False,
        "hypothesis": "对全 A 股近 5 日 (novel_cnt - 2*risk_cnt) 净新颖催化计算相对 60 日滚动窗口 Z-Score，捕捉突发正向新颖催化并严厉惩罚风险爆发。",
        "data_sources": ["QDCData/imai_infolayer/panel_news_symbol_daily"],
        "adr_notes": "ADR-14 日级新闻标注 intraday_usable=False；ADR-18 严格 trade_date <= trade_day；缺文件优雅降级。",
    },
    "etf_passive_flow_5d_ratio": {
        "factor_id": "etf_passive_flow_5d_ratio",
        "name": "ETF 每日 PCF 穿透被动资金流占比 (5日)",
        "category": "serendipity_flow",
        "direction": 1,
        "intraday_usable": True,
        "hypothesis": "通过重组全市场 ETF 每日 PCF 申赎清单与份额变动（剔除拆分日与必须现金替代），计算个股近 5 日累计 ETF 被动净买入占 5 日累计成交额之比，捕捉刚性被动买盘支撑。",
        "data_sources": ["quant_lake/etf_passive_flow", "QDCData/cn_etf_pcf", "QDCData/imai_etf", "QDCData/cn_etf_adj"],
        "adr_notes": "ADR-18 严格 5 日后视滚动求和；ADR-02 未被 ETF 覆盖或缺失成交额个股保留 NULL 不填 0。",
    },
}


def list_serendipity_templates() -> list[dict[str, Any]]:
    return [{"template_id": k, **v} for k, v in SERENDIPITY_FACTOR_TEMPLATES.items()]


def _connect_ro(path: Path | None) -> sqlite3.Connection | None:
    if path is None or not path.is_file():
        return None
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _parse_polarity(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        iv = int(val)
        return 1 if iv > 0 else (-1 if iv < 0 else 0)
    text = str(val).strip().lower()
    if text in ("1", "+1", "positive", "pos"):
        return 1
    if text in ("-1", "negative", "neg"):
        return -1
    if text in ("0", "neutral"):
        return 0
    return None


def _load_typed_graph_and_purity(provider: QdcDuckDbPanelProvider) -> dict[str, Any]:
    """Read-only loader for rev=4 typed edges and M2 company purity weights (0 LLM)."""
    edges: list[dict[str, Any]] = []
    network_revision: int | None = None
    bindings_by_domain_node: dict[tuple[str, str], str] = {}
    object_stock_weights: dict[str, dict[str, float]] = {}
    stock_max_purity: dict[str, float] = {}

    conn = _connect_ro(provider.config.app_db_path)
    if conn is not None:
        try:
            has_net = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='matching_network_snapshot_v2'"
            ).fetchone()
            if has_net:
                row = conn.execute(
                    "SELECT revision, payload_json FROM matching_network_snapshot_v2 ORDER BY revision DESC LIMIT 1"
                ).fetchone()
                if row is not None:
                    network_revision = int(row["revision"])
                    payload = json.loads(row["payload_json"] or "{}")
                    raw_edges = (payload.get("graph") or {}).get("edges") or []
                    for e in raw_edges:
                        src = str(e.get("source") or e.get("source_object_id") or "").strip()
                        tgt = str(e.get("target") or e.get("target_object_id") or "").strip()
                        if not src or not tgt:
                            continue
                        edges.append(
                            {
                                "source": src,
                                "target": tgt,
                                "role_type": str(e.get("role_type") or "").strip().lower(),
                                "polarity": _parse_polarity(e.get("polarity")),
                            }
                        )
                    for b in payload.get("bindings") or []:
                        did = str(b.get("domain_id") or "").strip()
                        nid = str(b.get("node_id") or "").strip()
                        oid = str(b.get("object_id") or "").strip()
                        if did and nid and oid:
                            bindings_by_domain_node[(did, nid)] = oid

            has_bind = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_node_binding_v2'"
            ).fetchone()
            if has_bind:
                for r in conn.execute(
                    "SELECT domain_id, node_id, object_id FROM domain_node_binding_v2 WHERE ended_at IS NULL"
                ).fetchall():
                    did = str(r["domain_id"] or "").strip()
                    nid = str(r["node_id"] or "").strip()
                    oid = str(r["object_id"] or "").strip()
                    if did and nid and oid:
                        bindings_by_domain_node[(did, nid)] = oid

            has_so = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='standard_object_v2'"
            ).fetchone()
            if has_so:
                for r in conn.execute("SELECT object_id, identity_json FROM standard_object_v2").fetchall():
                    try:
                        ident = json.loads(r["identity_json"] or "{}")
                    except json.JSONDecodeError:
                        continue
                    oid = str(r["object_id"])
                    for key in ("instrument_id", "stock_code", "symbol", "ts_code"):
                        if key in ident:
                            norm = normalize_instrument_id(ident[key])
                            if norm:
                                object_stock_weights.setdefault(oid, {}).setdefault(norm, 1.0)
                                stock_max_purity[norm] = max(stock_max_purity.get(norm, 0.0), 1.0)
        finally:
            conn.close()

    # Load M2 domain chain purity weights (stock_weights)
    try:
        domains = list_domains()
    except Exception:
        domains = []
    for dom in domains:
        did = str(dom.get("domain_id") or "").strip()
        if not did:
            continue
        try:
            chain = load_domain_chain(did)
        except (FileNotFoundError, ValueError):
            continue
        for node in flatten_chain_nodes(chain):
            nid = str(node.get("node_id") or "").strip()
            raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
            weights = normalize_stock_weights(node.get("stock_weights") or raw_node.get("stock_weights"))
            tickers = [str(c).strip() for c in (node.get("a_share_tickers") or []) if str(c).strip()]
            bound_oid = bindings_by_domain_node.get((did, nid))
            for code6 in tickers:
                norm = normalize_instrument_id(code6)
                if not norm:
                    continue
                exp = get_stock_exposure(weights, code6)
                w = float(exp["weight"])
                if w <= 0:
                    continue
                stock_max_purity[norm] = max(stock_max_purity.get(norm, 0.0), w)
                if bound_oid:
                    prev_w = object_stock_weights.setdefault(bound_oid, {}).get(norm, 0.0)
                    object_stock_weights[bound_oid][norm] = max(prev_w, w)

    return {
        "network_revision": network_revision,
        "edges": edges,
        "object_stock_weights": object_stock_weights,
        "stock_max_purity": stock_max_purity,
    }


def _build_object_returns_df(
    ret_df: pl.DataFrame,
    ret_col: str,
    object_stock_weights: dict[str, dict[str, float]],
    target_object_ids: set[str],
) -> pl.DataFrame:
    """Compute purity-weighted return per (trade_day, object_id) for requested objects."""
    rows: list[dict[str, Any]] = []
    for oid in target_object_ids:
        for inst_id, wt in (object_stock_weights.get(oid) or {}).items():
            if wt > 0:
                rows.append({"object_id": oid, "instrument_id": inst_id, "obj_weight": float(wt)})
    if not rows:
        return pl.DataFrame(schema={"trade_day": pl.Utf8, "object_id": pl.Utf8, "obj_ret": pl.Float64})

    map_df = pl.DataFrame(rows)
    return (
        map_df.join(ret_df.select(["trade_day", "instrument_id", ret_col]), on="instrument_id", how="inner")
        .filter(pl.col(ret_col).is_finite())
        .with_columns((pl.col(ret_col) * pl.col("obj_weight")).alias("_wret"))
        .group_by(["trade_day", "object_id"])
        .agg(
            pl.col("_wret").sum().alias("_sum_wret"),
            pl.col("obj_weight").sum().alias("_sum_w"),
        )
        .with_columns(
            pl.when(pl.col("_sum_w") > 1e-12)
            .then(pl.col("_sum_wret") / pl.col("_sum_w"))
            .otherwise(None)
            .alias("obj_ret")
        )
        .select(["trade_day", "object_id", "obj_ret"])
    )


def _compute_graph_demand_pull_diffusion_5d(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["trade_day", "instrument_id"])
    graph_data = _load_typed_graph_and_purity(provider)
    edges = [
        e
        for e in graph_data["edges"]
        if e["role_type"] == "demand_pull" and e["polarity"] == 1
    ]
    obj_weights: dict[str, dict[str, float]] = graph_data["object_stock_weights"]

    if not edges or not obj_weights:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_demand_pull_diffusion_5d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    ret_df = (
        panel.select(["trade_day", "instrument_id", "hfq_close"])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            (pl.col("hfq_close") / pl.col("hfq_close").shift(5).over("instrument_id") - 1.0).alias("ret_5d")
        )
        .select(["trade_day", "instrument_id", "ret_5d"])
    )

    src_oids = {e["source"] for e in edges}
    src_obj_rets = _build_object_returns_df(ret_df, "ret_5d", obj_weights, src_oids)
    if src_obj_rets.is_empty():
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_demand_pull_diffusion_5d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    edge_df = pl.DataFrame([{"source_oid": e["source"], "target_oid": e["target"]} for e in edges]).unique()
    # Target object incoming demand_pull return averaged across incoming edges
    tgt_incoming = (
        edge_df.join(src_obj_rets, left_on="source_oid", right_on="object_id", how="inner")
        .filter(pl.col("obj_ret").is_finite())
        .group_by(["trade_day", "target_oid"])
        .agg(pl.col("obj_ret").mean().alias("pull_ret_5d"))
    )

    tgt_map_rows: list[dict[str, Any]] = []
    for tgt_oid in {e["target"] for e in edges}:
        for inst_id, wt in (obj_weights.get(tgt_oid) or {}).items():
            if wt > 0:
                tgt_map_rows.append({"target_oid": tgt_oid, "instrument_id": inst_id, "purity_w": float(wt)})

    if not tgt_map_rows or tgt_incoming.is_empty():
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_demand_pull_diffusion_5d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    tgt_map_df = pl.DataFrame(tgt_map_rows)
    scored = (
        tgt_incoming.join(tgt_map_df, on="target_oid", how="inner")
        .join(ret_df, on=["trade_day", "instrument_id"], how="inner")
        .filter(pl.col("ret_5d").is_finite() & pl.col("pull_ret_5d").is_finite())
        .with_columns(
            (pl.col("purity_w") * (pl.col("pull_ret_5d") - pl.col("ret_5d"))).alias("_spread_w")
        )
        .group_by(["trade_day", "instrument_id"])
        .agg(
            pl.col("_spread_w").sum().alias("_num"),
            pl.col("purity_w").sum().alias("_den"),
            pl.col("purity_w").max().alias("_max_w"),
        )
        .with_columns(
            pl.when(pl.col("_den") > 1e-12)
            .then((pl.col("_num") / pl.col("_den")) * pl.col("_max_w"))
            .otherwise(None)
            .alias("factor_value")
        )
        .select(["trade_day", "instrument_id", "factor_value"])
    )

    out = keys.join(scored, on=["trade_day", "instrument_id"], how="left").sort(["trade_day", "instrument_id"])
    return out, {
        "factor_id": "graph_demand_pull_diffusion_5d",
        "network_revision": graph_data["network_revision"],
        "matched_edges": len(edges),
        "intraday_usable": True,
        "degraded": False,
    }


def _compute_graph_cost_substitute_pressure_10d(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["trade_day", "instrument_id"])
    graph_data = _load_typed_graph_and_purity(provider)
    edges = [
        e
        for e in graph_data["edges"]
        if e["role_type"] in ("cost_input", "substitute") and e["polarity"] == -1
    ]
    obj_weights: dict[str, dict[str, float]] = graph_data["object_stock_weights"]

    if not edges or not obj_weights:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_cost_substitute_pressure_10d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    ret_df = (
        panel.select(["trade_day", "instrument_id", "hfq_close"])
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            (pl.col("hfq_close") / pl.col("hfq_close").shift(10).over("instrument_id") - 1.0).alias("ret_10d")
        )
        .select(["trade_day", "instrument_id", "ret_10d"])
    )

    src_oids = {e["source"] for e in edges}
    src_obj_rets = _build_object_returns_df(ret_df, "ret_10d", obj_weights, src_oids)
    if src_obj_rets.is_empty():
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_cost_substitute_pressure_10d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    edge_df = pl.DataFrame([{"source_oid": e["source"], "target_oid": e["target"]} for e in edges]).unique()
    tgt_incoming = (
        edge_df.join(src_obj_rets, left_on="source_oid", right_on="object_id", how="inner")
        .filter(pl.col("obj_ret").is_finite())
        .group_by(["trade_day", "target_oid"])
        .agg(pl.col("obj_ret").mean().alias("pressure_ret_10d"))
    )

    tgt_map_rows: list[dict[str, Any]] = []
    for tgt_oid in {e["target"] for e in edges}:
        for inst_id, wt in (obj_weights.get(tgt_oid) or {}).items():
            if wt > 0:
                tgt_map_rows.append({"target_oid": tgt_oid, "instrument_id": inst_id, "purity_w": float(wt)})

    if not tgt_map_rows or tgt_incoming.is_empty():
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "graph_cost_substitute_pressure_10d",
                "network_revision": graph_data["network_revision"],
                "matched_edges": len(edges),
                "intraday_usable": True,
                "degraded": True,
            },
        )

    tgt_map_df = pl.DataFrame(tgt_map_rows)
    scored = (
        tgt_incoming.join(tgt_map_df, on="target_oid", how="inner")
        .with_columns((-pl.col("purity_w") * pl.col("pressure_ret_10d")).alias("_neg_pressure"))
        .group_by(["trade_day", "instrument_id"])
        .agg(
            pl.col("_neg_pressure").mean().alias("factor_value"),
        )
        .select(["trade_day", "instrument_id", "factor_value"])
    )

    out = keys.join(scored, on=["trade_day", "instrument_id"], how="left").sort(["trade_day", "instrument_id"])
    return out, {
        "factor_id": "graph_cost_substitute_pressure_10d",
        "network_revision": graph_data["network_revision"],
        "matched_edges": len(edges),
        "intraday_usable": True,
        "degraded": False,
    }


def _compute_chain_purity_mainflow_consensus_5d(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["trade_day", "instrument_id"])
    graph_data = _load_typed_graph_and_purity(provider)
    purity_map: dict[str, float] = graph_data["stock_max_purity"]

    if not purity_map:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "chain_purity_mainflow_consensus_5d",
                "mapped_stocks": 0,
                "intraday_usable": True,
                "degraded": True,
            },
        )

    has_mf_amt = "main_net_inflow" in panel.columns and "amount_yuan" in panel.columns
    has_mf_ratio = "main_net_inflow_ratio" in panel.columns
    if not has_mf_amt and not has_mf_ratio:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")),
            {
                "factor_id": "chain_purity_mainflow_consensus_5d",
                "mapped_stocks": len(purity_map),
                "intraday_usable": True,
                "degraded": True,
                "reason": "missing_mainflow_columns",
            },
        )

    purity_df = pl.DataFrame(
        [{"instrument_id": k, "purity_w": float(v)} for k, v in purity_map.items()]
    )

    if has_mf_amt:
        mf_df = (
            panel.select(["trade_day", "instrument_id", "main_net_inflow", "amount_yuan"])
            .sort(["instrument_id", "trade_day"])
            .with_columns(
                pl.col("main_net_inflow")
                .cast(pl.Float64)
                .rolling_sum(window_size=5, min_samples=1)
                .over("instrument_id")
                .alias("_mf_5d"),
                pl.col("amount_yuan")
                .cast(pl.Float64)
                .rolling_sum(window_size=5, min_samples=1)
                .over("instrument_id")
                .alias("_amt_5d"),
                pl.col("main_net_inflow")
                .is_not_null()
                .cast(pl.Int64)
                .rolling_sum(window_size=5, min_samples=1)
                .over("instrument_id")
                .alias("_mf_cnt"),
            )
            .with_columns(
                pl.when((pl.col("_mf_cnt") > 0) & (pl.col("_amt_5d") > 1e-12))
                .then(pl.col("_mf_5d") / pl.col("_amt_5d"))
                .otherwise(None)
                .alias("_mf_ratio_5d")
            )
            .select(["trade_day", "instrument_id", "_mf_ratio_5d"])
        )
    else:
        mf_df = (
            panel.select(["trade_day", "instrument_id", "main_net_inflow_ratio"])
            .sort(["instrument_id", "trade_day"])
            .with_columns(
                pl.col("main_net_inflow_ratio")
                .cast(pl.Float64)
                .rolling_mean(window_size=5, min_samples=1)
                .over("instrument_id")
                .alias("_mf_ratio_5d")
            )
            .select(["trade_day", "instrument_id", "_mf_ratio_5d"])
        )

    out = (
        keys.join(mf_df, on=["trade_day", "instrument_id"], how="left")
        .join(purity_df, on="instrument_id", how="left")
        .with_columns(
            pl.when(pl.col("purity_w").is_not_null() & pl.col("_mf_ratio_5d").is_finite())
            .then(pl.col("purity_w") * pl.col("_mf_ratio_5d"))
            .otherwise(None)
            .alias("factor_value")
        )
        .select(["trade_day", "instrument_id", "factor_value"])
        .sort(["trade_day", "instrument_id"])
    )
    return out, {
        "factor_id": "chain_purity_mainflow_consensus_5d",
        "mapped_stocks": len(purity_map),
        "intraday_usable": True,
        "degraded": False,
    }


def _parquet_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.parquet") if p.is_file() and not p.name.startswith("."))


def _normalize_symbol_series(df: pl.DataFrame, col_candidates: tuple[str, ...]) -> pl.DataFrame:
    sym_col = next((c for c in col_candidates if c in df.columns), None)
    if sym_col is None:
        return df.with_columns(pl.lit(None, dtype=pl.Utf8).alias("instrument_id"))
    raw_vals = df[sym_col].to_list()
    norm_vals = [normalize_instrument_id(v) for v in raw_vals]
    return df.with_columns(pl.Series("instrument_id", norm_vals, dtype=pl.Utf8))


def _compute_earnings_surprise_credibility_pit(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["instrument_id", "trade_day"])
    max_d = str(panel["trade_day"].max())

    base = provider.config.qdc_root / "imai_events"
    fv_files = _parquet_files(base / "forecast_value" / "full")
    ff_files = _parquet_files(base / "fulfillment" / "full")

    if not fv_files:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")).sort(
                ["trade_day", "instrument_id"]
            ),
            {
                "factor_id": "earnings_surprise_credibility_pit",
                "intraday_usable": True,
                "degraded": True,
                "reason": "missing_forecast_value_parquet",
            },
        )

    fv_raw = pl.concat([pl.read_parquet(p) for p in fv_files], how="diagonal_relaxed")
    fv_raw = _normalize_symbol_series(fv_raw, ("security_id", "symbol", "stock_code", "sec_code"))
    fv_raw = fv_raw.filter(pl.col("instrument_id").is_not_null())

    ff_raw: pl.DataFrame | None = None
    if ff_files:
        ff_raw = pl.concat([pl.read_parquet(p) for p in ff_files], how="diagonal_relaxed")
        ff_raw = _normalize_symbol_series(ff_raw, ("security_id", "symbol", "stock_code", "sec_code"))
        ff_raw = ff_raw.filter(pl.col("instrument_id").is_not_null())

    # Resolve forecast available_date (prefer direct column, else join fulfillment.forecast_available_date)
    avail_col = next(
        (c for c in ("available_date", "forecast_available_date", "disclosure_date", "pub_date") if c in fv_raw.columns),
        None,
    )
    if avail_col is not None:
        fv_df = fv_raw.with_columns(pl.col(avail_col).cast(pl.Utf8).str.slice(0, 10).alias("available_date"))
    elif ff_raw is not None and "forecast_available_date" in ff_raw.columns and "event_id" in fv_raw.columns and "forecast_event_id" in ff_raw.columns:
        ff_dates = (
            ff_raw.select(
                pl.col("forecast_event_id").cast(pl.Utf8).alias("event_id"),
                pl.col("forecast_available_date").cast(pl.Utf8).str.slice(0, 10).alias("available_date"),
            )
            .filter(pl.col("available_date").is_not_null())
            .unique(subset=["event_id"], keep="first")
        )
        fv_df = fv_raw.with_columns(pl.col("event_id").cast(pl.Utf8)).join(ff_dates, on="event_id", how="left")
    else:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")).sort(
                ["trade_day", "instrument_id"]
            ),
            {
                "factor_id": "earnings_surprise_credibility_pit",
                "intraday_usable": True,
                "degraded": True,
                "reason": "missing_forecast_available_date",
            },
        )

    # Compute YoY forecast midpoint
    yoy_low_expr = pl.col("yoy_low").cast(pl.Float64) if "yoy_low" in fv_df.columns else pl.lit(None, dtype=pl.Float64)
    yoy_high_expr = pl.col("yoy_high").cast(pl.Float64) if "yoy_high" in fv_df.columns else pl.lit(None, dtype=pl.Float64)
    fv_clean = (
        fv_df.with_columns(
            yoy_low_expr.alias("_yl"),
            yoy_high_expr.alias("_yh"),
        )
        .with_columns(
            pl.when(pl.col("_yl").is_finite() & pl.col("_yh").is_finite())
            .then((pl.col("_yl") + pl.col("_yh")) / 2.0)
            .when(pl.col("_yl").is_finite())
            .then(pl.col("_yl"))
            .when(pl.col("_yh").is_finite())
            .then(pl.col("_yh"))
            .otherwise(None)
            .alias("yoy_mid")
        )
        .filter(
            pl.col("available_date").is_not_null()
            & (pl.col("available_date").str.len_chars() == 10)
            & (pl.col("available_date") <= max_d)
            & pl.col("yoy_mid").is_finite()
        )
        .with_columns(pl.col("available_date").str.to_date("%Y-%m-%d", strict=False).alias("_fv_dt"))
        .filter(pl.col("_fv_dt").is_not_null())
        .group_by(["instrument_id", "_fv_dt"])
        .agg(pl.col("yoy_mid").mean().alias("yoy_mid"))
        .sort(["instrument_id", "_fv_dt"])
    )

    if fv_clean.is_empty():
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")).sort(
                ["trade_day", "instrument_id"]
            ),
            {
                "factor_id": "earnings_surprise_credibility_pit",
                "intraday_usable": True,
                "degraded": True,
                "reason": "no_valid_forecasts_up_to_date",
            },
        )

    # Compute strictly PIT rolling 4-period historical fulfillment credibility
    cred_df: pl.DataFrame | None = None
    if ff_raw is not None and "within_range" in ff_raw.columns:
        res_date_expr = (
            pl.coalesce(
                [
                    pl.col(c).cast(pl.Utf8).str.slice(0, 10)
                    for c in ("actual_available_date", "resolved_date")
                    if c in ff_raw.columns
                ]
            )
            if any(c in ff_raw.columns for c in ("actual_available_date", "resolved_date"))
            else pl.lit(None, dtype=pl.Utf8)
        )
        ff_resolved = (
            ff_raw.with_columns(
                res_date_expr.alias("resolved_avail"),
                pl.col("within_range").cast(pl.Float64, strict=False).alias("_wr"),
            )
            .filter(
                pl.col("resolved_avail").is_not_null()
                & (pl.col("resolved_avail").str.len_chars() == 10)
                & (pl.col("resolved_avail") <= max_d)
                & pl.col("_wr").is_finite()
            )
            .with_columns(pl.col("resolved_avail").str.to_date("%Y-%m-%d", strict=False).alias("_res_dt"))
            .filter(pl.col("_res_dt").is_not_null())
            .group_by(["instrument_id", "_res_dt"])
            .agg(pl.col("_wr").mean().alias("_wr_day"))
            .sort(["instrument_id", "_res_dt"])
            .with_columns(
                pl.col("_wr_day")
                .rolling_mean(window_size=4, min_samples=1)
                .over("instrument_id")
                .alias("hist_credibility")
            )
            .select(["instrument_id", "_res_dt", "hist_credibility"])
        )
        if not ff_resolved.is_empty():
            cred_df = ff_resolved

    keys_dated = (
        keys.with_columns(pl.col("trade_day").str.to_date("%Y-%m-%d").alias("_td"))
        .sort(["instrument_id", "_td"])
    )
    fv_sorted = fv_clean.sort(["instrument_id", "_fv_dt"])

    merged = keys_dated.join_asof(
        fv_sorted,
        left_on="_td",
        right_on="_fv_dt",
        by="instrument_id",
        strategy="backward",
        tolerance=timedelta(days=180),
        check_sortedness=False,
    )

    if cred_df is not None:
        cred_sorted = cred_df.sort(["instrument_id", "_res_dt"])
        merged = merged.join_asof(
            cred_sorted,
            left_on="_td",
            right_on="_res_dt",
            by="instrument_id",
            strategy="backward",
            check_sortedness=False,
        )
    else:
        merged = merged.with_columns(pl.lit(None, dtype=pl.Float64).alias("hist_credibility"))

    out = (
        merged.with_columns(
            pl.when(pl.col("yoy_mid").is_finite())
            .then(pl.col("yoy_mid") * pl.col("hist_credibility").fill_null(0.5))
            .otherwise(None)
            .alias("factor_value")
        )
        .select(["trade_day", "instrument_id", "factor_value"])
        .sort(["trade_day", "instrument_id"])
    )
    return out, {
        "factor_id": "earnings_surprise_credibility_pit",
        "forecast_rows_used": fv_clean.height,
        "fulfillment_rows_used": cred_df.height if cred_df is not None else 0,
        "intraday_usable": True,
        "degraded": False,
    }


def _compute_news_novelty_risk_adjusted_5d(
    panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    keys = panel.select(["trade_day", "instrument_id"]).unique().sort(["instrument_id", "trade_day"])
    max_d = str(panel["trade_day"].max())

    folder = provider.config.qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full"
    files = _parquet_files(folder)
    if not files:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")).sort(
                ["trade_day", "instrument_id"]
            ),
            {
                "factor_id": "news_novelty_risk_adjusted_5d",
                "intraday_usable": False,
                "adr14_mode": "eod_research",
                "degraded": True,
                "reason": "missing_panel_news_symbol_daily",
            },
        )

    raw_news = pl.concat([pl.read_parquet(p) for p in files], how="diagonal_relaxed")
    raw_news = _normalize_symbol_series(raw_news, ("symbol", "security_id", "stock_code", "sec_code"))
    if "trade_date" not in raw_news.columns or "novel_cnt" not in raw_news.columns or "risk_cnt" not in raw_news.columns:
        return (
            keys.with_columns(pl.lit(None, dtype=pl.Float64).alias("factor_value")).sort(
                ["trade_day", "instrument_id"]
            ),
            {
                "factor_id": "news_novelty_risk_adjusted_5d",
                "intraday_usable": False,
                "adr14_mode": "eod_research",
                "degraded": True,
                "reason": "missing_required_news_columns",
            },
        )

    news_daily = (
        raw_news.with_columns(
            pl.col("trade_date").cast(pl.Utf8).str.slice(0, 10).alias("trade_day"),
            pl.col("novel_cnt").cast(pl.Float64).fill_null(0.0).alias("_novel"),
            pl.col("risk_cnt").cast(pl.Float64).fill_null(0.0).alias("_risk"),
        )
        .filter(
            pl.col("instrument_id").is_not_null()
            & pl.col("trade_day").is_not_null()
            & (pl.col("trade_day") <= max_d)
        )
        .group_by(["trade_day", "instrument_id"])
        .agg((pl.col("_novel").sum() - 2.0 * pl.col("_risk").sum()).alias("_daily_score"))
    )

    out = (
        keys.join(news_daily, on=["trade_day", "instrument_id"], how="left")
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            pl.col("_daily_score").is_not_null().cast(pl.Int64).alias("_has_news"),
            pl.col("_daily_score").fill_null(0.0).alias("_score0"),
        )
        .with_columns(
            pl.col("_has_news").rolling_sum(window_size=5, min_samples=1).over("instrument_id").alias("_cnt_5d"),
            pl.col("_score0").rolling_sum(window_size=5, min_samples=1).over("instrument_id").alias("_s5"),
        )
        .with_columns(
            pl.col("_s5").rolling_mean(window_size=60, min_samples=5).over("instrument_id").alias("_mu60"),
            pl.col("_s5").rolling_std(window_size=60, min_samples=5).over("instrument_id").alias("_sd60"),
        )
        .with_columns(
            pl.when((pl.col("_cnt_5d") > 0) & pl.col("_sd60").is_finite() & (pl.col("_sd60") > 1e-12))
            .then((pl.col("_s5") - pl.col("_mu60")) / pl.col("_sd60"))
            .otherwise(None)
            .alias("factor_value")
        )
        .select(["trade_day", "instrument_id", "factor_value"])
        .sort(["trade_day", "instrument_id"])
    )
    return out, {
        "factor_id": "news_novelty_risk_adjusted_5d",
        "news_rows_used": news_daily.height,
        "intraday_usable": False,
        "adr14_mode": "eod_research",
        "degraded": False,
    }


def compute_serendipity_builtin_factor(
    factor_id: str,
    provider: QdcDuckDbPanelProvider,
    *,
    panel: pl.DataFrame | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Compute one of the 5 Serendipity builtin PIT factors returning (trade_day, instrument_id, factor_value)."""
    if factor_id not in SERENDIPITY_BUILTIN_FACTORS:
        raise ValueError(
            f"Unknown Serendipity builtin factor '{factor_id}'. "
            f"Supported: {sorted(SERENDIPITY_BUILTIN_FACTORS)}"
        )

    base_panel = (
        panel
        if panel is not None
        else provider.get_panel(
            start_date=start_date,
            end_date=end_date,
            columns=[
                "trade_day",
                "instrument_id",
                "hfq_close",
                "ret_1d",
                "amount_yuan",
                "main_net_inflow",
                "main_net_inflow_ratio",
                "is_tradable",
            ],
        )
    )
    if base_panel.is_empty():
        return (
            pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "factor_value": pl.Float64}),
            {"factor_id": factor_id, "intraday_usable": SERENDIPITY_BUILTIN_FACTORS[factor_id]["intraday_usable"], "degraded": True},
        )

    if factor_id == "graph_demand_pull_diffusion_5d":
        return _compute_graph_demand_pull_diffusion_5d(base_panel, provider)
    if factor_id == "graph_cost_substitute_pressure_10d":
        return _compute_graph_cost_substitute_pressure_10d(base_panel, provider)
    if factor_id == "chain_purity_mainflow_consensus_5d":
        return _compute_chain_purity_mainflow_consensus_5d(base_panel, provider)
    if factor_id == "earnings_surprise_credibility_pit":
        return _compute_earnings_surprise_credibility_pit(base_panel, provider)
    if factor_id == "news_novelty_risk_adjusted_5d":
        return _compute_news_novelty_risk_adjusted_5d(base_panel, provider)
    if factor_id == "etf_passive_flow_5d_ratio":
        return _compute_etf_passive_flow_5d_ratio(base_panel, provider)
    raise ValueError(f"Unhandled builtin factor: {factor_id}")


def _compute_etf_passive_flow_5d_ratio(
    base_panel: pl.DataFrame,
    provider: QdcDuckDbPanelProvider,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """6th Serendipity built-in PIT factor: 5D cumulative ETF PCF passive flow / 5D amount_yuan."""
    keys = base_panel.select(["trade_day", "instrument_id", "amount_yuan"]).unique(
        subset=["trade_day", "instrument_id"]
    )
    lake_dir = provider.config.quant_lake_root / "etf_passive_flow"
    pq_files = sorted(lake_dir.glob("*.parquet")) if lake_dir.is_dir() else []
    if not pq_files:
        out = keys.select(["trade_day", "instrument_id"]).with_columns(
            pl.lit(None, dtype=pl.Float64).alias("factor_value")
        )
        return out, {
            "factor_id": "etf_passive_flow_5d_ratio",
            "intraday_usable": True,
            "degraded": True,
            "reason": "etf_passive_flow_parquet_missing",
        }

    flow_df = (
        pl.concat([pl.read_parquet(p, columns=["trade_day", "instrument_id", "passive_flow_yuan"]) for p in pq_files])
        .with_columns(
            pl.col("trade_day").cast(pl.Utf8),
            pl.col("instrument_id").cast(pl.Utf8),
            pl.col("passive_flow_yuan").cast(pl.Float64),
        )
        .group_by(["trade_day", "instrument_id"])
        .agg(pl.col("passive_flow_yuan").sum())
    )

    merged = (
        keys.join(flow_df, on=["trade_day", "instrument_id"], how="left")
        .sort(["instrument_id", "trade_day"])
        .with_columns(
            pl.col("passive_flow_yuan")
            .rolling_sum(window_size=5, min_samples=1)
            .over("instrument_id")
            .alias("_pf5"),
            pl.col("amount_yuan")
            .cast(pl.Float64)
            .rolling_sum(window_size=5, min_samples=1)
            .over("instrument_id")
            .alias("_amt5"),
        )
        .with_columns(
            pl.when(pl.col("_pf5").is_not_null() & (pl.col("_amt5") > 0))
            .then(pl.col("_pf5") / pl.col("_amt5"))
            .otherwise(None)
            .alias("factor_value")
        )
        .select(["trade_day", "instrument_id", "factor_value"])
        .sort(["trade_day", "instrument_id"])
    )
    return merged, {
        "factor_id": "etf_passive_flow_5d_ratio",
        "intraday_usable": True,
        "degraded": False,
        "source_files": len(pq_files),
    }


def list_serendipity_builtin_factors(
    *,
    provider: QdcDuckDbPanelProvider | None = None,
) -> dict[str, Any]:
    """Read-only catalog of the 5 Serendipity builtin PIT factors with readiness & registration flags."""
    prov = provider or QdcDuckDbPanelProvider()
    pit_status = prov.get_status()
    pit_ready = bool(pit_status.get("ready"))

    graph_data = _load_typed_graph_and_purity(prov)
    demand_edges = sum(
        1 for e in graph_data["edges"] if e["role_type"] == "demand_pull" and e["polarity"] == 1
    )
    pressure_edges = sum(
        1
        for e in graph_data["edges"]
        if e["role_type"] in ("cost_input", "substitute") and e["polarity"] == -1
    )
    purity_stocks = len(graph_data["stock_max_purity"])

    fv_ready = bool(_parquet_files(prov.config.qdc_root / "imai_events" / "forecast_value" / "full"))
    ff_ready = bool(_parquet_files(prov.config.qdc_root / "imai_events" / "fulfillment" / "full"))
    news_ready = bool(
        _parquet_files(prov.config.qdc_root / "imai_infolayer" / "panel_news_symbol_daily" / "full")
    )
    etf_lake_dir = prov.config.quant_lake_root / "etf_passive_flow"
    etf_flow_ready = bool(etf_lake_dir.is_dir() and list(etf_lake_dir.glob("*.parquet")))

    registered_map: dict[str, dict[str, Any]] = {}
    conn = _connect_ro(prov.config.app_db_path)
    if conn is not None:
        try:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='quant_factor_v1'"
            ).fetchone()
            if has_tbl:
                fids = list(SERENDIPITY_BUILTIN_FACTORS.keys())
                ph = ",".join("?" for _ in fids)
                for r in conn.execute(
                    f"SELECT factor_id, status, active_version, updated_at FROM quant_factor_v1 WHERE factor_id IN ({ph})",
                    fids,
                ).fetchall():
                    registered_map[str(r["factor_id"])] = {
                        "status": str(r["status"]),
                        "active_version": r["active_version"],
                        "updated_at": r["updated_at"],
                    }
        finally:
            conn.close()

    readiness_map: dict[str, tuple[bool, str]] = {
        "graph_demand_pull_diffusion_5d": (
            pit_ready and demand_edges > 0 and purity_stocks > 0,
            f"PIT={'就绪' if pit_ready else '缺失'} · rev={graph_data['network_revision']} demand_pull/+1={demand_edges} 边 · 纯度股={purity_stocks}",
        ),
        "graph_cost_substitute_pressure_10d": (
            pit_ready and pressure_edges > 0 and purity_stocks > 0,
            f"PIT={'就绪' if pit_ready else '缺失'} · rev={graph_data['network_revision']} cost/sub/-1={pressure_edges} 边 · 纯度股={purity_stocks}",
        ),
        "chain_purity_mainflow_consensus_5d": (
            pit_ready and purity_stocks > 0,
            f"PIT={'就绪' if pit_ready else '缺失'} · M2 纯度覆盖={purity_stocks} 只",
        ),
        "earnings_surprise_credibility_pit": (
            pit_ready and fv_ready,
            f"PIT={'就绪' if pit_ready else '缺失'} · forecast_value={'就绪' if fv_ready else '缺失'} · fulfillment={'就绪' if ff_ready else '缺失'}",
        ),
        "news_novelty_risk_adjusted_5d": (
            pit_ready and news_ready,
            f"PIT={'就绪' if pit_ready else '缺失'} · panel_news_symbol_daily={'就绪' if news_ready else '缺失'}",
        ),
        "etf_passive_flow_5d_ratio": (
            pit_ready and etf_flow_ready,
            f"PIT={'就绪' if pit_ready else '缺失'} · quant_lake/etf_passive_flow={'就绪' if etf_flow_ready else '待构建'}",
        ),
    }

    items: list[dict[str, Any]] = []
    for fid, spec in SERENDIPITY_BUILTIN_FACTORS.items():
        ready, detail = readiness_map[fid]
        reg = registered_map.get(fid)
        items.append(
            {
                **spec,
                "data_ready": ready,
                "readiness_detail": detail,
                "registered": reg is not None,
                "registered_status": reg["status"] if reg else None,
                "active_version": reg["active_version"] if reg else None,
                "updated_at": reg["updated_at"] if reg else None,
            }
        )

    return {
        "count": len(items),
        "registered_count": sum(1 for x in items if x["registered"]),
        "ready_count": sum(1 for x in items if x["data_ready"]),
        "pit_ready": pit_ready,
        "network_revision": graph_data["network_revision"],
        "items": items,
        "writes_performed": False,
        "llm_calls": 0,
        "as_of": utc_now_iso(),
    }


def register_serendipity_builtin_factors(
    *,
    factor_ids: list[str] | None = None,
    provider: QdcDuckDbPanelProvider | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    auto_promote_if_passed: bool = True,
) -> dict[str, Any]:
    """Compute, run ADR-18 lookahead audit, and register selected Serendipity builtin factors (0 LLM)."""
    from app.quant_studio.factor_registry import register_factor

    prov = provider or QdcDuckDbPanelProvider()
    target_ids = list(SERENDIPITY_BUILTIN_FACTORS.keys()) if not factor_ids else [str(x).strip() for x in factor_ids if str(x).strip()]
    unknown = [fid for fid in target_ids if fid not in SERENDIPITY_BUILTIN_FACTORS]
    if unknown:
        raise ValueError(f"Unknown Serendipity builtin factor_ids: {unknown}")

    results: list[dict[str, Any]] = []
    registered_count = 0
    for fid in target_ids:
        spec = SERENDIPITY_BUILTIN_FACTORS[fid]
        res = register_factor(
            factor_id=fid,
            name=spec["name"],
            compute_mode="serendipity_template",
            code_or_expr=fid,
            category=spec["category"],
            source_kind="in_house",
            source_metadata={
                "serendipity_builtin": True,
                "data_sources": spec["data_sources"],
                "intraday_usable": spec["intraday_usable"],
                "adr_notes": spec["adr_notes"],
            },
            hypothesis=spec["hypothesis"],
            params={"template_id": fid},
            direction=int(spec["direction"]),
            provider=prov,
            start_date=start_date,
            end_date=end_date,
            auto_promote_if_passed=auto_promote_if_passed,
        )
        audit = res.get("audit") or {}
        if audit.get("lookahead_passed"):
            registered_count += 1
        results.append(
            {
                "factor_id": fid,
                "name": spec["name"],
                "version": res.get("version"),
                "status": res.get("status"),
                "parquet_rel_path": res.get("parquet_rel_path"),
                "lookahead_passed": bool(audit.get("lookahead_passed")),
                "audit_status": audit.get("audit_status"),
                "row_count": res.get("row_count"),
                "valid_rows": res.get("valid_rows"),
            }
        )

    return {
        "requested_count": len(target_ids),
        "registered_count": registered_count,
        "results": results,
        "llm_calls": 0,
        "as_of": utc_now_iso(),
    }


def compute_serendipity_template_factor(
    template_id: str,
    provider: QdcDuckDbPanelProvider,
    *,
    panel: pl.DataFrame | None = None,
    params: dict[str, Any] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Compute one of the 3 legacy templates or 5 builtin Serendipity factors without lookahead."""
    if template_id in SERENDIPITY_BUILTIN_FACTORS:
        df, meta = compute_serendipity_builtin_factor(
            template_id,
            provider,
            panel=panel,
            start_date=start_date,
            end_date=end_date,
        )
        return df.rename({"factor_value": "raw_value"}), meta

    from app.quant_studio.microstructure_builder import (
        MICRO_FACTOR_ID_TO_COL,
        compute_microstructure_template_factor,
    )

    if template_id in MICRO_FACTOR_ID_TO_COL:
        base_panel = (
            panel
            if panel is not None
            else provider.get_panel(
                start_date=start_date,
                end_date=end_date,
                columns=["trade_day", "instrument_id"],
            )
        )
        if base_panel.is_empty():
            return (
                pl.DataFrame(schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64}),
                {"template_id": template_id, "intraday_usable": True, "degraded": True},
            )
        return compute_microstructure_template_factor(template_id, base_panel, provider)

    if template_id not in SERENDIPITY_FACTOR_TEMPLATES:
        raise ValueError(
            f"Unknown Serendipity factor template '{template_id}'. "
            f"Supported: {sorted(SERENDIPITY_FACTOR_TEMPLATES) + sorted(SERENDIPITY_BUILTIN_FACTORS)}"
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


__all__ = [
    "SERENDIPITY_BUILTIN_FACTORS",
    "SERENDIPITY_FACTOR_TEMPLATES",
    "compute_serendipity_builtin_factor",
    "compute_serendipity_template_factor",
    "list_serendipity_builtin_factors",
    "list_serendipity_templates",
    "register_serendipity_builtin_factors",
]
