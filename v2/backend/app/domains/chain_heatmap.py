"""QDC-native layered chain market heatmap service (SOP 18 Package G1).

Strictly read-only against ``qdc_market.sqlite`` (``?mode=ro`` + ``PRAGMA query_only=ON``),
``config/chains/<domain>.json``, and ``domain_node_binding_v2``.
Zero LLM calls (``llm_calls == 0``), zero external requests, ADR-02 missingness honesty
(unavailable metrics return ``None``, never zero-filled).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

from app.db.connection import get_conn
from app.domains.catalog import get_stock_exposure, load_domain_chain, normalize_stock_weights
from app.object_graph.service import domain_context
from app.platform_data.market_store import connect_ro
from app.platform_data.queries.common import _resolve_store


def _normalize_trade_date(trade_date: str | None) -> str | None:
    if trade_date is None:
        return None
    cleaned = str(trade_date).strip()[:10]
    if not cleaned:
        return None
    return date.fromisoformat(cleaned).isoformat()


def _return_pct(series: list[tuple[str, float]], lookback_bars: int) -> float | None:
    if len(series) <= lookback_bars:
        return None
    latest = series[-1][1]
    prior = series[-(lookback_bars + 1)][1]
    if prior is None or prior <= 0 or latest is None:
        return None
    return round((latest / prior - 1.0) * 100.0, 2)


def _load_active_node_bindings(domain_id: str, config_hash: str) -> dict[str, str]:
    conn = get_conn()
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='domain_node_binding_v2'"
        ).fetchone()
        if exists is None:
            return {}
        rows = conn.execute(
            """
            SELECT node_id, object_id
            FROM domain_node_binding_v2
            WHERE domain_id = ? AND ended_at IS NULL AND config_hash = ?
            """,
            (domain_id, config_hash),
        ).fetchall()
        return {str(r["node_id"]): str(r["object_id"]) for r in rows}
    finally:
        conn.close()


def _weighted_mean(pairs: list[tuple[float, float]]) -> float | None:
    total_w = sum(w for _, w in pairs if w > 0)
    if total_w <= 0:
        return None
    return round(sum(v * w for v, w in pairs if w > 0) / total_w, 2)


def _weighted_sum(pairs: list[tuple[float, float]]) -> float | None:
    if not pairs:
        return None
    return round(sum(v * w for v, w in pairs), 2)


def get_domain_chain_market_heatmap(
    domain_id: str,
    *,
    trade_date: str | None = None,
    min_exposure_weight: float | None = None,
    store_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build Layer 0/1/2 QDC market heatmap for a domain's industrial chain."""
    normalized_domain = str(domain_id or "").strip()
    if not normalized_domain:
        raise ValueError("domain_id is required")
    requested_date = _normalize_trade_date(trade_date)

    chain = load_domain_chain(normalized_domain)
    nodes, config_hash = domain_context(normalized_domain)
    bindings_by_node = _load_active_node_bindings(normalized_domain, config_hash)

    all_tickers = sorted(
        {
            str(code).strip()
            for node in nodes
            for code in (node.get("a_share_tickers") or [])
            if str(code).strip()
        }
    )

    market_conn = connect_ro(_resolve_store(store_path))
    try:
        if requested_date:
            day_rows = market_conn.execute(
                """
                SELECT DISTINCT trade_day
                FROM stock_daily
                WHERE trade_day <= ?
                ORDER BY trade_day DESC
                LIMIT 30
                """,
                (requested_date,),
            ).fetchall()
        else:
            day_rows = market_conn.execute(
                """
                SELECT DISTINCT trade_day
                FROM stock_daily
                ORDER BY trade_day DESC
                LIMIT 30
                """
            ).fetchall()
        recent_days = sorted(str(r[0]) for r in day_rows if r and r[0])
        effective_day = recent_days[-1] if recent_days else None
        recent_5_days = set(recent_days[-5:]) if recent_days else set()

        code_to_meta: dict[str, dict[str, Any]] = {}
        daily_by_inst: dict[str, dict[str, dict[str, float | None]]] = {}
        mainflow_by_inst: dict[str, dict[str, float | None]] = {}

        if effective_day and all_tickers:
            placeholders_code = ",".join("?" for _ in all_tickers)
            id_rows = market_conn.execute(
                f"""
                SELECT code6, instrument_id, name, publication_id
                FROM instrument_identity
                WHERE code6 IN ({placeholders_code}) AND is_a_share = 1
                ORDER BY code6 ASC, publication_id DESC
                """,
                all_tickers,
            ).fetchall()
            for row in id_rows:
                c6 = str(row["code6"])
                if c6 not in code_to_meta:
                    code_to_meta[c6] = {
                        "code6": c6,
                        "symbol": str(row["instrument_id"]),
                        "stock_name": str(row["name"] or ""),
                    }

            inst_ids = sorted({m["symbol"] for m in code_to_meta.values()})
            if inst_ids:
                placeholders_inst = ",".join("?" for _ in inst_ids)
                min_day = recent_days[0]
                d_rows = market_conn.execute(
                    f"""
                    SELECT instrument_id, trade_day, close, amount_yuan, publication_id
                    FROM stock_daily
                    WHERE instrument_id IN ({placeholders_inst})
                      AND trade_day >= ? AND trade_day <= ?
                    ORDER BY instrument_id ASC, trade_day ASC, publication_id DESC
                    """,
                    [*inst_ids, min_day, effective_day],
                ).fetchall()
                for row in d_rows:
                    inst = str(row["instrument_id"])
                    tday = str(row["trade_day"])
                    inst_map = daily_by_inst.setdefault(inst, {})
                    if tday not in inst_map:
                        inst_map[tday] = {
                            "close": float(row["close"]) if row["close"] is not None else None,
                            "amount_yuan": float(row["amount_yuan"]) if row["amount_yuan"] is not None else None,
                        }

                mf_min_day = min(recent_5_days) if recent_5_days else effective_day
                mf_rows = market_conn.execute(
                    f"""
                    SELECT instrument_id, trade_day, main_net_amount, publication_id
                    FROM stock_mainflow_daily
                    WHERE instrument_id IN ({placeholders_inst})
                      AND trade_day >= ? AND trade_day <= ?
                    ORDER BY instrument_id ASC, trade_day ASC, publication_id DESC
                    """,
                    [*inst_ids, mf_min_day, effective_day],
                ).fetchall()
                for row in mf_rows:
                    inst = str(row["instrument_id"])
                    tday = str(row["trade_day"])
                    inst_map = mainflow_by_inst.setdefault(inst, {})
                    if tday not in inst_map:
                        inst_map[tday] = (
                            float(row["main_net_amount"]) if row["main_net_amount"] is not None else None
                        )
    finally:
        market_conn.close()

    # Precompute per-ticker metrics at effective_day
    stock_metrics: dict[str, dict[str, Any]] = {}
    for code6, meta in code_to_meta.items():
        inst = meta["symbol"]
        inst_daily = daily_by_inst.get(inst) or {}
        if not effective_day or effective_day not in inst_daily:
            continue
        today_bar = inst_daily[effective_day]
        close_today = today_bar.get("close")
        if close_today is None:
            continue
        ordered_closes = [
            (d, float(v["close"]))
            for d, v in sorted(inst_daily.items())
            if d <= effective_day and v.get("close") is not None
        ]
        pct_1d = _return_pct(ordered_closes, 1)
        pct_5d = _return_pct(ordered_closes, 5)
        pct_20d = _return_pct(ordered_closes, 20)
        amount_yuan = today_bar.get("amount_yuan")

        inst_mf = mainflow_by_inst.get(inst) or {}
        mf_1d = inst_mf.get(effective_day)
        mf_5d_vals = [
            val for d, val in inst_mf.items() if d in recent_5_days and val is not None
        ]
        mf_5d = round(sum(mf_5d_vals), 2) if mf_5d_vals else None

        stock_metrics[code6] = {
            "code6": code6,
            "symbol": inst,
            "stock_name": meta["stock_name"],
            "close": round(float(close_today), 4),
            "pct_1d": pct_1d,
            "pct_5d": pct_5d,
            "pct_20d": pct_20d,
            "amount_yuan": round(float(amount_yuan), 2) if amount_yuan is not None else None,
            "main_net_1d_yuan": round(float(mf_1d), 2) if mf_1d is not None else None,
            "main_net_5d_yuan": mf_5d,
        }

    domain_amount_vals = [
        m["amount_yuan"] for m in stock_metrics.values() if m.get("amount_yuan") is not None
    ]
    domain_total_amount_yuan = round(sum(domain_amount_vals), 2) if domain_amount_vals else None
    domain_mf_1d_vals = [
        m["main_net_1d_yuan"] for m in stock_metrics.values() if m.get("main_net_1d_yuan") is not None
    ]
    domain_mf_5d_vals = [
        m["main_net_5d_yuan"] for m in stock_metrics.values() if m.get("main_net_5d_yuan") is not None
    ]

    layers_map: dict[int, dict[str, Any]] = {}
    flat_nodes: list[dict[str, Any]] = []

    for node in nodes:
        node_id = str(node.get("node_id") or "")
        layer_num = int(node.get("layer") or 0)
        layer_name = str(node.get("layer_name") or f"Layer {layer_num}")
        raw_node = node.get("raw_node") if isinstance(node.get("raw_node"), dict) else {}
        mapping_scope = str(node.get("mapping_scope") or raw_node.get("mapping_scope") or "").strip().lower()
        reference_only = mapping_scope in {"overseas_reference", "non_a_share_reference"}

        tickers = [str(c).strip() for c in (node.get("a_share_tickers") or []) if str(c).strip()]
        names = [str(n).strip() for n in (node.get("a_share_names") or [])]
        name_by_code = {tickers[i]: names[i] for i in range(min(len(tickers), len(names)))}
        node_weights = normalize_stock_weights(node.get("stock_weights") or raw_node.get("stock_weights"))
        if min_exposure_weight is not None:
            threshold = float(min_exposure_weight)
            tickers = [c for c in tickers if get_stock_exposure(node_weights, c)["weight"] >= threshold]

        matched_stocks: list[dict[str, Any]] = []
        for code6 in tickers:
            metric = stock_metrics.get(code6)
            if metric is not None:
                exp = get_stock_exposure(node_weights, code6)
                enriched = dict(metric)
                if not enriched.get("stock_name") and code6 in name_by_code:
                    enriched["stock_name"] = name_by_code[code6]
                enriched["exposure_weight"] = exp["weight"]
                enriched["exposure_tier"] = exp["tier"]
                matched_stocks.append(enriched)

        pct_1d_list = [s["pct_1d"] for s in matched_stocks if s.get("pct_1d") is not None]
        pct_5d_list = [s["pct_5d"] for s in matched_stocks if s.get("pct_5d") is not None]
        pct_20d_list = [s["pct_20d"] for s in matched_stocks if s.get("pct_20d") is not None]
        amount_list = [s["amount_yuan"] for s in matched_stocks if s.get("amount_yuan") is not None]
        mf_1d_list = [s["main_net_1d_yuan"] for s in matched_stocks if s.get("main_net_1d_yuan") is not None]
        mf_5d_list = [s["main_net_5d_yuan"] for s in matched_stocks if s.get("main_net_5d_yuan") is not None]

        weighted_pct_1d = _weighted_mean(
            [(float(s["pct_1d"]), float(s["exposure_weight"])) for s in matched_stocks if s.get("pct_1d") is not None]
        )
        weighted_pct_5d = _weighted_mean(
            [(float(s["pct_5d"]), float(s["exposure_weight"])) for s in matched_stocks if s.get("pct_5d") is not None]
        )
        weighted_pct_20d = _weighted_mean(
            [(float(s["pct_20d"]), float(s["exposure_weight"])) for s in matched_stocks if s.get("pct_20d") is not None]
        )
        weighted_net_inflow_1d = _weighted_sum(
            [(float(s["main_net_1d_yuan"]), float(s["exposure_weight"])) for s in matched_stocks if s.get("main_net_1d_yuan") is not None]
        )
        weighted_net_inflow_5d = _weighted_sum(
            [(float(s["main_net_5d_yuan"]), float(s["exposure_weight"])) for s in matched_stocks if s.get("main_net_5d_yuan") is not None]
        )

        pct_1d_median = round(float(median(pct_1d_list)), 2) if pct_1d_list else None
        pct_5d_median = round(float(median(pct_5d_list)), 2) if pct_5d_list else None
        pct_20d_median = round(float(median(pct_20d_list)), 2) if pct_20d_list else None
        up_count = sum(1 for v in pct_1d_list if v > 0) if pct_1d_list else None
        valid_count = len(matched_stocks)
        up_ratio_pct = (
            round(up_count / len(pct_1d_list) * 100.0, 2)
            if up_count is not None and pct_1d_list
            else None
        )

        node_amount_total = round(sum(amount_list), 2) if amount_list else None
        amount_share_pct = (
            round(node_amount_total / domain_total_amount_yuan * 100.0, 2)
            if node_amount_total is not None
            and domain_total_amount_yuan is not None
            and domain_total_amount_yuan > 0
            else None
        )
        main_net_1d_yuan = round(sum(mf_1d_list), 2) if mf_1d_list else None
        main_net_5d_yuan = round(sum(mf_5d_list), 2) if mf_5d_list else None

        leaders_pool = [s for s in matched_stocks if s.get("pct_1d") is not None]
        leaders_pool.sort(key=lambda item: float(item["pct_1d"]), reverse=True)
        top_leaders = leaders_pool[:3]

        missing_items: list[str] = []
        if reference_only and not tickers:
            quality_status = "reference_only"
        elif not tickers:
            quality_status = "missing"
            missing_items.append("a_share_mapping_missing")
        else:
            if valid_count == 0:
                missing_items.append("stock_daily_missing")
            elif valid_count < len(tickers):
                missing_items.append("partial_stock_daily_coverage")
            if pct_1d_median is None:
                missing_items.append("pct_1d_missing")
            if pct_5d_median is None:
                missing_items.append("pct_5d_missing")
            if pct_20d_median is None:
                missing_items.append("pct_20d_missing")
            if main_net_1d_yuan is None:
                missing_items.append("mainflow_1d_missing")
            quality_status = "missing" if valid_count == 0 else ("partial" if missing_items else "passed")

        node_item = {
            "node_id": node_id,
            "node_name": str(node.get("name") or node_id),
            "parent_node_id": node.get("parent"),
            "layer": layer_num,
            "layer_name": layer_name,
            "mapping_scope": mapping_scope or None,
            "object_id": bindings_by_node.get(node_id),
            "mapped_count": len(tickers),
            "valid_count": valid_count,
            "up_count": up_count,
            "up_ratio_pct": up_ratio_pct,
            "pct_1d_median": pct_1d_median,
            "pct_5d_median": pct_5d_median,
            "pct_20d_median": pct_20d_median,
            "weighted_pct_1d": weighted_pct_1d,
            "weighted_pct_5d": weighted_pct_5d,
            "weighted_pct_20d": weighted_pct_20d,
            "amount_yuan_total": node_amount_total,
            "amount_share_pct": amount_share_pct,
            "main_net_1d_yuan": main_net_1d_yuan,
            "main_net_5d_yuan": main_net_5d_yuan,
            "weighted_net_inflow_1d": weighted_net_inflow_1d,
            "weighted_net_inflow_5d": weighted_net_inflow_5d,
            "top_leaders": top_leaders,
            "quality_status": quality_status,
            "missing_items": missing_items,
        }
        flat_nodes.append(node_item)
        layer_bucket = layers_map.setdefault(
            layer_num,
            {"layer": layer_num, "layer_name": layer_name, "node_count": 0, "nodes": []},
        )
        layer_bucket["nodes"].append(node_item)
        layer_bucket["node_count"] = len(layer_bucket["nodes"])

    layers = [layers_map[k] for k in sorted(layers_map)]
    overall_quality = (
        "missing"
        if not effective_day or not stock_metrics
        else (
            "partial"
            if any(n["quality_status"] in {"partial", "missing"} for n in flat_nodes)
            else "passed"
        )
    )
    return {
        "domain_id": normalized_domain,
        "chain_name": str(chain.get("chain_name") or normalized_domain),
        "config_hash": config_hash,
        "trade_date": effective_day,
        "as_of": f"{effective_day}T15:00:00+08:00" if effective_day else None,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "layers": layers,
        "nodes": flat_nodes,
        "summary": {
            "total_nodes": len(flat_nodes),
            "total_unique_tickers": len(all_tickers),
            "valid_ticker_count": len(stock_metrics),
            "total_amount_yuan": domain_total_amount_yuan,
            "main_net_1d_yuan": round(sum(domain_mf_1d_vals), 2) if domain_mf_1d_vals else None,
            "main_net_5d_yuan": round(sum(domain_mf_5d_vals), 2) if domain_mf_5d_vals else None,
            "quality_status": overall_quality,
        },
        "llm_calls": 0,
    }


__all__ = ["get_domain_chain_market_heatmap"]
