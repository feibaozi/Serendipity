"""Manual EOD Paper Trading Engine with Implementation Shortfall Tracking (Package Q3D).

Strict safety invariants:
- Manual-only EOD advancement (zero broker auto-order, zero background auto-scheduler).
- Strictly idempotent per (portfolio_id, trade_day): advancing the same day twice is a no-op.
- Reuses ``AStockExecutionModel`` for realistic T+1, 100-share lot, limit-up/down, suspension,
  commission, stamp duty, and blocked-order audit logging.
- Tracks theoretical frictionless NAV alongside actual paper NAV to compute Implementation Shortfall (bps).
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import logging
import math
from typing import Any, Mapping, Sequence
import uuid

import duckdb
import polars as pl

from app.db.connection import get_conn
from app.quant_studio.backtest_vectorized import load_benchmark_returns
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import ExecutionContext, TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.execution_astock import AStockExecutionModel, PortfolioLedger, PositionLot
from app.quant_studio.execution_multi_asset import ETFExecutionModel
from app.quant_studio.ml_tabular import assert_ml_model_paper_eligible
from app.quant_studio.strategy_capabilities import resolve_etf_rotation_params, resolve_strategy_capabilities
from app.quant_studio.strategy_registry import get_strategy_detail, load_declarative_strategy, record_lineage_edge

logger = logging.getLogger(__name__)


def _is_etf_symbol(instrument_id: str) -> bool:
    code6 = str(instrument_id or "").strip().split(".")[0]
    return len(code6) == 6 and code6.isdigit() and code6.startswith(("51", "52", "56", "58", "15", "16"))


def _resolve_etf_parquet_files(qcfg: QuantStudioConfig, start_date: str | None, end_date: str | None) -> list[str]:
    sub_dir = qcfg.qdc_root / "cn_etf_1d" / "full"
    if not sub_dir.exists():
        return []
    all_files = sorted(sub_dir.glob("*.parquet"))
    if not all_files:
        return []
    y0 = int(start_date[:4]) if start_date and len(start_date) >= 4 and start_date[:4].isdigit() else 1990
    y1 = int(end_date[:4]) if end_date and len(end_date) >= 4 and end_date[:4].isdigit() else 2100
    selected = [
        p.as_posix()
        for p in all_files
        if len(p.stem) >= 4 and p.stem[:4].isdigit() and y0 <= int(p.stem[:4]) <= y1
    ]
    return selected or [p.as_posix() for p in all_files[-2:]]


def _load_etf_day_slice(
    trade_day: str,
    symbols: Sequence[str],
    qcfg: QuantStudioConfig,
) -> dict[str, dict[str, Any]]:
    """Read-only single-day ETF OHLCV + ret_1d slice from QDCData/cn_etf_1d for paper mark-to-market & execution."""
    clean_syms = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    if not clean_syms:
        return {}
    try:
        dt = date.fromisoformat(trade_day[:10])
        lookback_start = (dt - timedelta(days=20)).isoformat()
    except ValueError as exc:
        logger.warning("[quant_studio.paper_trading] invalid trade_day %r in _load_etf_day_slice: %s", trade_day, exc)
        lookback_start = trade_day
    files = _resolve_etf_parquet_files(qcfg, lookback_start, trade_day)
    if not files:
        return {}
    glob_list = "[" + ",".join(f"'{p}'" for p in files) + "]"
    con = duckdb.connect(":memory:")
    try:
        df = pl.from_arrow(
            con.execute(
                f"""
                SELECT
                    strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
                    symbol AS instrument_id,
                    open, high, low, close,
                    volume AS volume_shares,
                    amount AS amount_yuan
                FROM read_parquet({glob_list})
                WHERE UPPER(symbol) = ANY($syms)
                  AND close > 0
                ORDER BY instrument_id, trade_day
                """,
                {"syms": clean_syms},
            ).to_arrow_table()
        )
    except Exception as exc:
        logger.warning("[quant_studio.paper_trading] failed to load ETF day slice (%s): %s", trade_day, exc)
        return {}
    finally:
        con.close()
    if df.is_empty():
        return {}
    df = df.filter((pl.col("trade_day") >= lookback_start) & (pl.col("trade_day") <= trade_day))
    if df.is_empty():
        return {}
    df = df.sort(["instrument_id", "trade_day"]).with_columns(
        (pl.col("close") / pl.col("close").shift(1).over("instrument_id") - 1.0).fill_null(0.0).alias("ret_1d")
    )
    today_df = df.filter(pl.col("trade_day") == trade_day)
    out: dict[str, dict[str, Any]] = {}
    for r in today_df.to_dicts():
        inst = str(r["instrument_id"])
        r["hfq_close"] = r["close"]
        r["is_st"] = False
        r["is_suspended"] = False
        r["is_limit_up"] = False
        r["is_limit_down"] = False
        r["is_one_word_limit_up"] = False
        r["is_one_word_limit_down"] = False
        r["is_tradable"] = True
        r["is_etf"] = True
        out[inst] = r
    return out


def _load_etf_adv_map(
    end_day: str,
    symbols: Sequence[str],
    qcfg: QuantStudioConfig,
) -> dict[str, float]:
    """Read-only 20-day mean amount_yuan for ETF symbols from QDCData/cn_etf_1d."""
    clean_syms = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
    if not clean_syms:
        return {}
    try:
        dt = date.fromisoformat(end_day[:10])
        start_d = (dt - timedelta(days=45)).isoformat()
    except ValueError as exc:
        logger.warning("[quant_studio.paper_trading] invalid end_day %r in _load_etf_adv_map: %s", end_day, exc)
        start_d = end_day
    files = _resolve_etf_parquet_files(qcfg, start_d, end_day)
    if not files:
        return {}
    glob_list = "[" + ",".join(f"'{p}'" for p in files) + "]"
    con = duckdb.connect(":memory:")
    try:
        df = pl.from_arrow(
            con.execute(
                f"""
                SELECT
                    strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
                    symbol AS instrument_id,
                    amount AS amount_yuan
                FROM read_parquet({glob_list})
                WHERE UPPER(symbol) = ANY($syms)
                  AND amount > 0
                """,
                {"syms": clean_syms},
            ).to_arrow_table()
        )
    except Exception as exc:
        logger.warning("[quant_studio.paper_trading] failed to load ETF ADV map (%s): %s", end_day, exc)
        return {}
    finally:
        con.close()
    if df.is_empty():
        return {}
    df = df.filter((pl.col("trade_day") >= start_d) & (pl.col("trade_day") <= end_day))
    if df.is_empty():
        return {}
    # Take last 20 observations per ETF
    df = df.sort(["instrument_id", "trade_day"]).group_by("instrument_id").tail(20)
    agg = df.group_by("instrument_id").agg(pl.col("amount_yuan").mean().alias("adv"))
    return {
        str(r["instrument_id"]): float(r["adv"])
        for r in agg.to_dicts()
        if r.get("adv") is not None and float(r["adv"]) > 0
    }


def _generate_etf_rotation_intents(
    *,
    trade_day: str,
    qcfg: QuantStudioConfig,
    top_k: int = 5,
    lookback_days: int = 20,
    symbols: Sequence[str] | None = None,
    weight_scale: float = 1.0,
    reason_prefix: str = "cn_etf_rot",
    min_adv_yuan: float = 5e7,
) -> list[TargetIntent]:
    """Generate strictly causal next-day ETF momentum rotation intents using closes <= trade_day."""
    try:
        dt = date.fromisoformat(trade_day[:10])
        start_d = (dt - timedelta(days=max(90, lookback_days * 3))).isoformat()
    except ValueError as exc:
        logger.warning("[quant_studio.paper_trading] invalid trade_day %r in _generate_etf_rotation_intents: %s", trade_day, exc)
        start_d = trade_day
    files = _resolve_etf_parquet_files(qcfg, start_d, trade_day)
    if not files:
        return []
    glob_list = "[" + ",".join(f"'{p}'" for p in files) + "]"
    con = duckdb.connect(":memory:")
    try:
        if symbols:
            want = sorted({str(s).strip().upper() for s in symbols if str(s).strip()})
            df = pl.from_arrow(
                con.execute(
                    f"""
                    SELECT
                        strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
                        symbol AS instrument_id,
                        close,
                        amount AS amount_yuan
                    FROM read_parquet({glob_list})
                    WHERE UPPER(symbol) = ANY($syms)
                      AND close > 0 AND volume > 0
                    ORDER BY instrument_id, trade_day
                    """,
                    {"syms": want},
                ).to_arrow_table()
            )
        else:
            df = pl.from_arrow(
                con.execute(
                    f"""
                    SELECT
                        strftime(timezone('Asia/Shanghai', to_timestamp(ts / 1000.0)), '%Y-%m-%d') AS trade_day,
                        symbol AS instrument_id,
                        close,
                        amount AS amount_yuan
                    FROM read_parquet({glob_list})
                    WHERE close > 0 AND volume > 0
                    ORDER BY instrument_id, trade_day
                    """
                ).to_arrow_table()
            )
    except Exception as exc:
        logger.warning("[quant_studio.paper_trading] failed to generate ETF rotation intents (%s): %s", trade_day, exc)
        return []
    finally:
        con.close()
    if df.is_empty():
        return []
    df = df.filter((pl.col("trade_day") >= start_d) & (pl.col("trade_day") <= trade_day))
    if df.is_empty():
        return []

    df = df.sort(["instrument_id", "trade_day"]).with_columns(
        (pl.col("close") / pl.col("close").shift(lookback_days).over("instrument_id") - 1.0).alias("mom"),
        pl.col("amount_yuan").rolling_mean(window_size=20, min_samples=5).over("instrument_id").alias("adv20"),
    )
    snap = df.filter(pl.col("trade_day") == trade_day)
    if snap.is_empty():
        last_d = str(df["trade_day"].max())
        snap = df.filter(pl.col("trade_day") == last_d)

    scored: list[tuple[float, str]] = []
    for r in snap.to_dicts():
        m = r.get("mom")
        adv = r.get("adv20")
        if m is None or not math.isfinite(float(m)):
            continue
        if not symbols and (adv is None or float(adv) < min_adv_yuan):
            continue
        scored.append((float(m), str(r["instrument_id"])))
    scored.sort(reverse=True)
    chosen = [inst for _, inst in scored[: max(1, int(top_k))]]
    if not chosen:
        return []
    per_w = round((0.95 * float(weight_scale)) / len(chosen), 6)
    return [
        TargetIntent(
            trade_day=trade_day,
            instrument_id=inst,
            target_weight=per_w,
            side="rebalance",
            reason=reason_prefix,
        )
        for inst in chosen
    ]


def _generate_multipod_paper_intents(
    *,
    strategy_id: str,
    trade_day: str,
    current_nav: float,
    peak_nav: float,
    prov: QdcDuckDbPanelProvider,
    qcfg: QuantStudioConfig,
) -> tuple[list[TargetIntent], dict[str, Any]]:
    """Decompose a Multi-Pod portfolio into scaled next-day stock + ETF TargetIntents (strictly causal <= trade_day)."""
    sid = strategy_id.strip()
    conn = get_conn()
    try:
        s_row = conn.execute(
            "SELECT strategy_id, name, strategy_kind, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        if s_row is None or str(s_row["strategy_kind"]) != "multi_pod":
            return [], {}
        meta = json.loads(s_row["source_metadata_json"] or "{}")
        mp_id = str(meta.get("multipod_id") or (sid[3:] if sid.startswith("mp_") else "")).strip()
        mp_row = conn.execute(
            "SELECT * FROM quant_multipod_v1 WHERE multipod_id = ?",
            (mp_id,),
        ).fetchone()
        if mp_row is None:
            return [], {}
        mp_dict = dict(mp_row)
        run_ids: list[str] = list(json.loads(mp_dict["run_ids_json"] or "[]"))
        saved_weights: dict[str, float] = {
            str(k): float(v) for k, v in json.loads(mp_dict["weights_json"] or "{}").items()
        }
        dd_ctrl: dict[str, Any] = json.loads(mp_dict["dd_control_json"] or "{}")

        child_meta: dict[str, dict[str, Any]] = {}
        for rid in run_ids:
            r_row = conn.execute(
                "SELECT run_id, strategy_id, strategy_version, universe_id, kpi_json FROM quant_backtest_run_v1 WHERE run_id = ?",
                (rid,),
            ).fetchone()
            if r_row is not None:
                child_meta[rid] = {
                    "strategy_id": str(r_row["strategy_id"]),
                    "strategy_version": str(r_row["strategy_version"] or "v1"),
                    "universe_id": str(r_row["universe_id"] or ""),
                    "kpis": json.loads(r_row["kpi_json"] or "{}"),
                }
    finally:
        conn.close()

    # Resolve latest causal pod weights <= trade_day from weight_history if available
    active_weights = dict(saved_weights)
    wh = dd_ctrl.get("weight_history")
    if isinstance(wh, list) and wh:
        eligible = [row for row in wh if isinstance(row, dict) and str(row.get("trade_day") or "") <= trade_day]
        if eligible:
            latest_w = eligible[-1].get("weights")
            if isinstance(latest_w, dict) and latest_w:
                active_weights = {str(k): float(v) for k, v in latest_w.items()}
    w_sum = sum(max(0.0, float(v)) for v in active_weights.values())
    if w_sum > 1e-12:
        active_weights = {k: max(0.0, float(v)) / w_sum for k, v in active_weights.items()}
    elif run_ids:
        active_weights = {rid: 1.0 / len(run_ids) for rid in run_ids}

    # Portfolio-level causal drawdown step-down scale from paper account NAV history
    eff_peak = max(float(peak_nav), float(current_nav), 1e-6)
    cur_dd = float(current_nav) / eff_peak - 1.0
    dd_enabled = bool(dd_ctrl.get("dd_control_enabled", True))
    th1 = float(dd_ctrl.get("dd_step1_threshold") if dd_ctrl.get("dd_step1_threshold") is not None else -0.08)
    sc1 = float(dd_ctrl.get("dd_step1_scale") if dd_ctrl.get("dd_step1_scale") is not None else 0.70)
    th2 = float(dd_ctrl.get("dd_step2_threshold") if dd_ctrl.get("dd_step2_threshold") is not None else -0.15)
    sc2 = float(dd_ctrl.get("dd_step2_scale") if dd_ctrl.get("dd_step2_scale") is not None else 0.40)
    dd_scale = 1.0
    if dd_enabled:
        if cur_dd <= th2:
            dd_scale = sc2
        elif cur_dd <= th1:
            dd_scale = sc1

    # Bounded lookback window for fast declarative leg signal generation (420 calendar days covers 250d factors/RSRS)
    try:
        dt = date.fromisoformat(trade_day[:10])
        decl_start = (dt - timedelta(days=420)).isoformat()
    except ValueError as exc:
        logger.warning("[quant_studio.paper_trading] invalid trade_day %r in _generate_multipod_paper_intents: %s", trade_day, exc)
        decl_start = None

    merged_weights: dict[str, float] = {}
    merged_reasons: dict[str, list[str]] = {}
    leg_summaries: list[dict[str, Any]] = []
    degraded_warnings: list[str] = []

    for rid in run_ids:
        pod_w = float(active_weights.get(rid, 0.0))
        if pod_w <= 1e-6:
            continue
        cm = child_meta.get(rid)
        if not cm:
            continue
        child_sid = cm["strategy_id"]
        child_ver = cm["strategy_version"]
        child_univ = cm["universe_id"]
        child_kpis = cm["kpis"]
        pod_track = str(child_kpis.get("pod_track_type") or "")
        eff_scale = pod_w * dd_scale

        leg_intents: list[TargetIntent] = []
        leg_kind = "declarative"
        if pod_track == "multi_asset_etf" or child_sid == "sys_multi_asset_etf" or child_univ.startswith("ETF"):
            leg_kind = "multi_asset_etf"
            leg_intents = _generate_etf_rotation_intents(
                trade_day=trade_day,
                qcfg=qcfg,
                top_k=int(child_kpis.get("top_k") or 5),
                lookback_days=int(child_kpis.get("lookback_days") or 20),
                symbols=child_kpis.get("symbols") if isinstance(child_kpis.get("symbols"), list) else None,
                weight_scale=eff_scale,
                reason_prefix=f"multipod:{child_sid}(ETF {pod_w * 100:.1f}%×{dd_scale:.2f}x)",
            )
        else:
            try:
                strat = load_declarative_strategy(child_sid, version=child_ver)
                all_intents, _ = strat.generate_all_intents(prov, start_date=decl_start, end_date=trade_day)
                if all_intents:
                    last_sig_day = max(it.trade_day for it in all_intents)
                    raw_latest = [it for it in all_intents if it.trade_day == last_sig_day]
                    for it in raw_latest:
                        tw = float(it.target_weight or 0.0) * eff_scale
                        if tw > 1e-6:
                            leg_intents.append(
                                TargetIntent(
                                    trade_day=trade_day,
                                    instrument_id=it.instrument_id,
                                    target_weight=round(tw, 6),
                                    side="rebalance",
                                    reason=f"multipod:{child_sid}({pod_w * 100:.1f}%×{dd_scale:.2f}x)",
                                )
                            )
            except Exception as exc:
                logger.warning(
                    "[quant_studio.paper_trading] failed to generate leg intents for %s@%s on %s: %s",
                    child_sid,
                    child_ver,
                    trade_day,
                    exc,
                )
                degraded_warnings.append(f"子策略 {child_sid} 信号生成降级（{exc}）")
                leg_intents = []

        for it in leg_intents:
            inst = it.instrument_id
            merged_weights[inst] = merged_weights.get(inst, 0.0) + float(it.target_weight or 0.0)
            merged_reasons.setdefault(inst, []).append(it.reason or f"multipod:{child_sid}")

        leg_summaries.append(
            {
                "run_id": rid,
                "strategy_id": child_sid,
                "kind": leg_kind,
                "pod_weight": round(pod_w, 4),
                "effective_weight": round(eff_scale, 4),
                "instrument_count": len(leg_intents),
            }
        )

    final_intents = [
        TargetIntent(
            trade_day=trade_day,
            instrument_id=inst,
            target_weight=round(w, 6),
            side="rebalance",
            reason=" + ".join(merged_reasons.get(inst, ["multipod"])),
        )
        for inst, w in sorted(merged_weights.items(), key=lambda kv: -kv[1])
        if w > 1e-6
    ]
    alloc_meta = {
        "multipod_id": mp_id,
        "trade_day": trade_day,
        "current_drawdown": round(cur_dd, 4),
        "dd_scale": round(dd_scale, 4),
        "dd_control_enabled": dd_enabled,
        "legs": leg_summaries,
        "total_target_weight": round(sum(merged_weights.values()), 4),
        "degraded_warnings": degraded_warnings,
    }
    return final_intents, alloc_meta


def deploy_paper_portfolio(
    *,
    name: str,
    strategy_id: str,
    strategy_version: str | None = None,
    initial_capital: float = 1_000_000.0,
    benchmark_code: str = "000300.XSHG",
    execution_price_mode: str = "next_open",
    universe_id: str | None = None,
    portfolio_id: str | None = None,
    config_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deploy a frozen strategy version as an independent manual EOD paper portfolio."""
    assert_ml_model_paper_eligible(strategy_id)
    detail = get_strategy_detail(strategy_id)
    ver = strategy_version or (detail.get("active_version") if detail else "v1") or "v1"
    skind = str(detail.get("strategy_kind") or "declarative") if detail else "declarative"
    univ = universe_id or ("MULTI_POD" if skind == "multi_pod" else "HS300")
    eff_bench = benchmark_code
    merged_cfg: dict[str, Any] = dict(config_overrides or {})
    merged_cfg["strategy_kind"] = skind

    if skind == "multi_pod":
        s_meta = detail.get("source_metadata") if detail and isinstance(detail.get("source_metadata"), dict) else {}
        mp_id = str(s_meta.get("multipod_id") or (strategy_id[3:] if strategy_id.startswith("mp_") else "")).strip()
        if mp_id:
            merged_cfg["multipod_id"] = mp_id
            c_mp = get_conn()
            try:
                mp_row = c_mp.execute(
                    "SELECT allocation_method, run_ids_json, weights_json, dd_control_json FROM quant_multipod_v1 WHERE multipod_id = ?",
                    (mp_id,),
                ).fetchone()
                if mp_row is not None:
                    dd_c = json.loads(mp_row["dd_control_json"] or "{}")
                    merged_cfg["allocation_method"] = str(mp_row["allocation_method"] or "risk_parity")
                    merged_cfg["pod_run_ids"] = json.loads(mp_row["run_ids_json"] or "[]")
                    merged_cfg["pod_weights"] = json.loads(mp_row["weights_json"] or "{}")
                    if benchmark_code == "000300.XSHG" and dd_c.get("benchmark_code"):
                        eff_bench = str(dd_c["benchmark_code"])
            finally:
                c_mp.close()
    elif detail and detail.get("versions"):
        matched = next((v for v in detail["versions"] if v["version"] == ver), detail["versions"][0])
        if universe_id is None and isinstance(matched.get("config"), dict):
            univ = str(matched["config"].get("universe_id") or univ)

    pid = (portfolio_id or f"paper_{uuid.uuid4().hex[:10]}").strip()
    now = utc_now_iso()
    cap = float(initial_capital)

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, strategy_version, universe_id,
                benchmark_code, initial_capital, cash, latest_equity, latest_nav,
                latest_trade_day, execution_price_mode, status, config_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1.0, NULL, ?, 'active', ?, ?, ?)
            """,
            (
                pid,
                name.strip(),
                strategy_id,
                ver,
                univ,
                eff_bench,
                cap,
                cap,
                cap,
                execution_price_mode,
                json.dumps(merged_cfg, ensure_ascii=False),
                now,
                now,
            ),
        )
        record_lineage_edge(
            upstream_kind="strategy",
            upstream_id=strategy_id,
            upstream_version=ver,
            downstream_kind="paper_portfolio",
            downstream_id=pid,
            downstream_version="active",
            relation_type="deployed_as_paper",
            meta={"initial_capital": cap, "benchmark_code": eff_bench, "strategy_kind": skind},
            conn=conn,
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "portfolio_id": pid,
        "name": name.strip(),
        "strategy_id": strategy_id,
        "strategy_version": ver,
        "universe_id": univ,
        "benchmark_code": eff_bench,
        "initial_capital": cap,
        "cash": cap,
        "latest_equity": cap,
        "latest_nav": 1.0,
        "latest_trade_day": None,
        "execution_price_mode": execution_price_mode,
        "status": "active",
        "config": merged_cfg,
        "created_at": now,
    }


def list_paper_portfolios(*, status: str | None = None) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM quant_paper_portfolio_v1 WHERE status = ? ORDER BY updated_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM quant_paper_portfolio_v1 ORDER BY updated_at DESC"
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["config"] = json.loads(d.pop("config_json", "{}") or "{}")
            items.append(d)
        return items
    finally:
        conn.close()


def enrich_pending_orders_exec_advice(
    pending_orders: list[dict[str, Any]],
    *,
    latest_equity: float,
    latest_trade_day: str | None = None,
    adv_lookup_override: Mapping[str, float] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> list[dict[str, Any]]:
    """Attach read-only 20D ADV, order/ADV ratio, TWAP/VWAP algo suggestion & impact bps (pure advisory)."""
    if not pending_orders:
        return pending_orders

    adv_map: dict[str, float] = {}
    if adv_lookup_override is not None:
        adv_map = {str(k): float(v) for k, v in adv_lookup_override.items() if v is not None and float(v) > 0}
    else:
        insts = sorted({str(o["instrument_id"]) for o in pending_orders if o.get("instrument_id")})
        if insts:
            try:
                qcfg = quant_config or get_quant_config()
                prov = QdcDuckDbPanelProvider(qcfg)
                all_days = prov.get_trade_days()
                if all_days:
                    end_d = latest_trade_day or all_days[-1]
                    recent = [d for d in all_days if d <= end_d][-20:]
                    if recent:
                        p = prov.get_panel(
                            start_date=recent[0],
                            end_date=recent[-1],
                            instruments=insts,
                            columns=["trade_day", "instrument_id", "amount_yuan"],
                        )
                        if not p.is_empty():
                            agg = p.group_by("instrument_id").agg(pl.col("amount_yuan").mean().alias("adv"))
                            for rec in agg.to_dicts():
                                if rec["adv"] is not None and float(rec["adv"]) > 0:
                                    adv_map[str(rec["instrument_id"])] = float(rec["adv"])
                    missing_etfs = [s for s in insts if s not in adv_map and _is_etf_symbol(s)]
                    if missing_etfs:
                        adv_map.update(_load_etf_adv_map(end_d, missing_etfs, qcfg))
            except Exception as exc:
                logger.warning("[quant_studio.paper_trading] failed to enrich pending orders with 20D ADV: %s", exc)

    eq = max(float(latest_equity or 0.0), 1.0)
    out: list[dict[str, Any]] = []
    for o in pending_orders:
        item = dict(o)
        inst = str(item.get("instrument_id") or "")
        tw = float(item.get("target_weight") or 0.0)
        est_notional = abs(tw) * eq
        adv = adv_map.get(inst)
        if adv is not None and adv > 1e-6:
            ratio = est_notional / adv
            if ratio > 0.03:
                algo = "VWAP 分4段执行"
            elif ratio >= 0.01:
                algo = "TWAP 分2-3段执行"
            else:
                algo = "开盘限价单"
            impact_bps = round(10000.0 * 0.1 * 0.02 * math.sqrt(max(ratio, 0.0)), 1)
            item["adv_20d_yuan"] = round(adv, 2)
            item["order_adv_ratio"] = round(ratio, 6)
            item["suggested_exec_algo"] = algo
            item["estimated_impact_bps"] = impact_bps
        else:
            item["adv_20d_yuan"] = None
            item["order_adv_ratio"] = None
            item["suggested_exec_algo"] = "开盘限价单"
            item["estimated_impact_bps"] = None
        out.append(item)
    return out


def enrich_positions_stop_alerts(
    pos_rows: list[dict[str, Any]],
    *,
    peak_price_map: Mapping[str, float] | None = None,
    stop_loss_pct: float = 0.10,
    trailing_activate_pct: float = 0.15,
    trailing_drawdown_pct: float = 0.08,
) -> list[dict[str, Any]]:
    """Attach read-only advisory stop-loss & trailing-stop alert lines (zero auto-order)."""
    peaks = peak_price_map or {}
    out: list[dict[str, Any]] = []
    for r in pos_rows:
        item = dict(r)
        inst = str(item.get("instrument_id") or "")
        avg_cost = float(item.get("avg_cost") or 0.0)
        last_px = float(item.get("last_price") or 0.0)
        peak_px = max(float(peaks.get(inst, 0.0)), last_px, avg_cost)

        stop_px = round(avg_cost * (1.0 - stop_loss_pct), 2) if avg_cost > 1e-6 else None
        trail_px: float | None = None
        if avg_cost > 1e-6 and peak_px > 1e-6:
            if (peak_px / avg_cost - 1.0) >= trailing_activate_pct:
                trail_px = round(peak_px * (1.0 - trailing_drawdown_pct), 2)

        alert = "normal"
        if stop_px is not None and last_px > 0 and last_px <= stop_px:
            alert = "stop_loss_triggered"
        elif trail_px is not None and last_px > 0 and last_px <= trail_px:
            alert = "trailing_stop_triggered"
        elif stop_px is not None and last_px > 0 and last_px <= stop_px * 1.03:
            alert = "near_stop_loss"

        item["peak_price"] = round(peak_px, 2) if peak_px > 0 else None
        item["stop_loss_price"] = stop_px
        item["trailing_stop_price"] = trail_px
        item["alert_status"] = alert
        out.append(item)
    return out


def get_paper_portfolio_detail(portfolio_id: str) -> dict[str, Any] | None:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_paper_portfolio_v1 WHERE portfolio_id = ?", (portfolio_id,)
        ).fetchone()
        if row is None:
            return None
        port = dict(row)
        port["config"] = json.loads(port.pop("config_json", "{}") or "{}")

        nav_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? ORDER BY trade_day ASC",
                (portfolio_id,),
            ).fetchall()
        ]
        latest_day = port.get("latest_trade_day")
        pos_rows = (
            [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM quant_paper_position_v1 WHERE portfolio_id = ? AND trade_day = ? ORDER BY weight DESC",
                    (portfolio_id, latest_day),
                ).fetchall()
            ]
            if latest_day
            else []
        )
        peak_rows = conn.execute(
            "SELECT instrument_id, MAX(last_price) AS max_px FROM quant_paper_position_v1 WHERE portfolio_id = ? GROUP BY instrument_id",
            (portfolio_id,),
        ).fetchall()
        peak_map = {str(r["instrument_id"]): float(r["max_px"] or 0.0) for r in peak_rows}
        pending_orders = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status = 'pending_next_day' ORDER BY target_weight DESC",
                (portfolio_id,),
            ).fetchall()
        ]
        recent_orders = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status != 'pending_next_day' ORDER BY updated_at DESC LIMIT 100",
                (portfolio_id,),
            ).fetchall()
        ]
        cfg_d = port.get("config") or {}
        port["nav_curve"] = nav_rows
        port["positions"] = enrich_positions_stop_alerts(
            pos_rows,
            peak_price_map=peak_map,
            stop_loss_pct=float(cfg_d.get("stock_stop_loss_pct") or 0.10),
            trailing_activate_pct=float(cfg_d.get("trailing_stop_activate_pct") or 0.15),
            trailing_drawdown_pct=float(cfg_d.get("trailing_stop_drawdown_pct") or 0.08),
        )
        port["pending_orders"] = enrich_pending_orders_exec_advice(
            pending_orders,
            latest_equity=float(port.get("latest_equity") or port.get("initial_capital") or 1_000_000.0),
            latest_trade_day=latest_day,
        )
        port["recent_orders"] = recent_orders
        return port
    finally:
        conn.close()


def advance_paper_portfolio_eod(
    portfolio_id: str,
    *,
    trade_day: str | None = None,
    panel: pl.DataFrame | None = None,
    next_day_intents: Sequence[TargetIntent] | None = None,
    benchmark_return: float | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Manually advance a paper portfolio by one EOD trading day (strictly idempotent)."""
    qcfg = quant_config or get_quant_config()
    conn = get_conn()
    try:
        p_row = conn.execute(
            "SELECT * FROM quant_paper_portfolio_v1 WHERE portfolio_id = ?", (portfolio_id,)
        ).fetchone()
        if p_row is None:
            raise KeyError(f"Paper portfolio not found: {portfolio_id}")
        port = dict(p_row)
    finally:
        conn.close()

    prov = QdcDuckDbPanelProvider(qcfg)
    if trade_day is None:
        if panel is not None and not panel.is_empty():
            all_days = sorted(panel["trade_day"].unique().to_list())
        else:
            all_days = prov.get_trade_days()
        if not all_days:
            raise ValueError("No trading days available in PIT panel")
        prev_day = port.get("latest_trade_day")
        if prev_day is None:
            # Start from 5th-to-last trading day if available so user can advance multiple days smoothly
            trade_day = all_days[-min(5, len(all_days))]
        else:
            later = [d for d in all_days if d > str(prev_day)]
            trade_day = later[0] if later else str(prev_day)

    # Strict idempotency check: if already booked for trade_day, return immediately with 0 duplicates!
    conn = get_conn()
    try:
        existing = conn.execute(
            "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? AND trade_day = ?",
            (portfolio_id, trade_day),
        ).fetchone()
        if existing is not None:
            return {
                "portfolio_id": portfolio_id,
                "trade_day": trade_day,
                "already_processed": True,
                "orders_executed": 0,
                "orders_blocked": 0,
                "nav": float(existing["nav"]),
                "equity": float(existing["equity"]),
                "implementation_shortfall_bps": float(existing["implementation_shortfall_bps"]),
            }
    finally:
        conn.close()

    # Load today's market slice
    if panel is not None:
        day_df = panel.filter(pl.col("trade_day") == trade_day)
    else:
        day_df = prov.get_panel(
            start_date=trade_day,
            end_date=trade_day,
            columns=[
                "trade_day",
                "instrument_id",
                "open",
                "high",
                "low",
                "close",
                "hfq_close",
                "volume_shares",
                "amount_yuan",
                "ret_1d",
                "up_limit",
                "down_limit",
                "is_st",
                "is_suspended",
                "is_limit_up",
                "is_limit_down",
                "is_one_word_limit_up",
                "is_one_word_limit_down",
                "is_tradable",
            ],
        )
    if day_df.is_empty():
        raise ValueError(f"No market data available for trade_day={trade_day}")

    day_market: dict[str, dict[str, Any]] = {str(r["instrument_id"]): r for r in day_df.to_dicts()}

    # Load previous ledger state & pending orders from SQLite
    conn = get_conn()
    try:
        prev_day = port.get("latest_trade_day")
        prev_nav_row = (
            conn.execute(
                "SELECT * FROM quant_paper_nav_v1 WHERE portfolio_id = ? AND trade_day = ?",
                (portfolio_id, prev_day),
            ).fetchone()
            if prev_day
            else None
        )
        prev_pos_rows = (
            conn.execute(
                "SELECT * FROM quant_paper_position_v1 WHERE portfolio_id = ? AND trade_day = ?",
                (portfolio_id, prev_day),
            ).fetchall()
            if prev_day
            else []
        )
        pending_rows = conn.execute(
            "SELECT * FROM quant_paper_order_v1 WHERE portfolio_id = ? AND status = 'pending_next_day'",
            (portfolio_id,),
        ).fetchall()
        peak_nav_row = conn.execute(
            "SELECT MAX(nav) AS max_nav FROM quant_paper_nav_v1 WHERE portfolio_id = ?",
            (portfolio_id,),
        ).fetchone()
    finally:
        conn.close()

    # Hydrate ETF market prices for any held or pending ETF instruments not in the A-share PIT panel
    needed_etfs = sorted(
        {
            str(r["instrument_id"])
            for r in (*prev_pos_rows, *pending_rows)
            if str(r["instrument_id"]) not in day_market and _is_etf_symbol(str(r["instrument_id"]))
        }
    )
    if needed_etfs:
        etf_slice = _load_etf_day_slice(trade_day, needed_etfs, qcfg)
        day_market.update(etf_slice)

    ledger = PortfolioLedger(cash=float(port["cash"]))
    for pr in prev_pos_rows:
        ledger.positions[str(pr["instrument_id"])] = PositionLot(
            instrument_id=str(pr["instrument_id"]),
            total_shares=int(pr["total_shares"]),
            sellable_shares=int(pr["sellable_shares"]),
            avg_cost=float(pr["avg_cost"]),
            last_price=float(pr["last_price"]),
        )
    # Pre-market T+1 unlock
    ledger.unlock_t_plus_1()

    # Execute pending orders from prior close via AStockExecutionModel (stocks) + ETFExecutionModel (ETFs, 0% stamp duty)
    fills = []
    blocked = []
    pending_target_weights: dict[str, float] = {}
    if pending_rows:
        stock_intents_exec: list[TargetIntent] = []
        etf_intents_exec: list[TargetIntent] = []
        for o in pending_rows:
            inst = str(o["instrument_id"])
            tw = float(o["target_weight"]) if o["target_weight"] is not None else None
            tq = float(o["requested_qty"]) if (tw is None and o["requested_qty"] is not None) else None
            if tw is not None and tw > 0:
                pending_target_weights[inst] = tw
            ti = TargetIntent(
                trade_day=trade_day,
                instrument_id=inst,
                target_weight=tw,
                target_qty=tq,
                side=str(o["side"]),
                order_type=str(port["execution_price_mode"]),
                reason="paper_eod_execute",
            )
            if _is_etf_symbol(inst) or bool((day_market.get(inst) or {}).get("is_etf")):
                etf_intents_exec.append(ti)
            else:
                stock_intents_exec.append(ti)

        ctx = ExecutionContext(
            trade_day=trade_day,
            execution_price_mode=str(port["execution_price_mode"]),
        )
        nav_pre = ledger.mark_to_market(
            {inst: float(r.get("open") or r.get("close") or 0.0) for inst, r in day_market.items()}
        )
        has_held_etf = any(_is_etf_symbol(k) for k in ledger.positions)
        has_held_stock = any(not _is_etf_symbol(k) for k in ledger.positions)

        if not etf_intents_exec and not has_held_etf:
            exec_model = AStockExecutionModel()
            fills, blocked = exec_model.execute_day(
                stock_intents_exec,
                day_market,
                {"ledger": ledger, "nav_ref": nav_pre},
                ctx,
            )
        else:
            # Partition positions cleanly between stock sub-ledger and ETF sub-ledger sharing cash
            stock_positions = {k: v for k, v in ledger.positions.items() if not _is_etf_symbol(k)}
            etf_positions = {k: v for k, v in ledger.positions.items() if _is_etf_symbol(k)}

            if stock_intents_exec or has_held_stock:
                stock_ledger = PortfolioLedger(cash=ledger.cash, positions=stock_positions)
                s_fills, s_blk = AStockExecutionModel().execute_day(
                    stock_intents_exec,
                    day_market,
                    {"ledger": stock_ledger, "nav_ref": nav_pre},
                    ctx,
                )
                fills.extend(s_fills)
                blocked.extend(s_blk)
                ledger.cash = stock_ledger.cash
                stock_positions = stock_ledger.positions

            if etf_intents_exec or has_held_etf:
                etf_ledger = PortfolioLedger(cash=ledger.cash, positions=etf_positions)
                e_fills, e_blk = ETFExecutionModel().execute_day(
                    etf_intents_exec,
                    day_market,
                    {"ledger": etf_ledger, "nav_ref": nav_pre},
                    ctx,
                )
                fills.extend(e_fills)
                blocked.extend(e_blk)
                ledger.cash = etf_ledger.cash
                etf_positions = etf_ledger.positions

            ledger.positions = {**stock_positions, **etf_positions}

    # Mark-to-market end of day
    close_prices = {
        inst: float(r["close"])
        for inst, r in day_market.items()
        if r.get("close") is not None and not bool(r.get("is_suspended"))
    }
    equity = ledger.mark_to_market(close_prices)
    init_cap = max(1e-6, float(port["initial_capital"]))
    prev_equity = float(prev_nav_row["equity"]) if prev_nav_row else init_cap
    prev_theo_nav = float(prev_nav_row["theoretical_nav"]) if prev_nav_row else 1.0
    prev_bench_nav = float(prev_nav_row["benchmark_nav"]) if prev_nav_row else 1.0

    nav = equity / init_cap
    daily_ret = (equity / prev_equity - 1.0) if prev_equity > 1e-12 else 0.0

    # Benchmark daily return
    if benchmark_return is not None:
        b_ret = float(benchmark_return)
    else:
        b_map = load_benchmark_returns(str(port["benchmark_code"]), [trade_day], config=qcfg)
        b_ret = float(b_map.get(trade_day, 0.0))
    bench_nav = prev_bench_nav * (1.0 + b_ret)

    # Theoretical frictionless return (from pending target weights or previous weights)
    if pending_target_weights:
        theo_w = pending_target_weights
    else:
        theo_w = {str(pr["instrument_id"]): float(pr["weight"]) for pr in prev_pos_rows}
    theo_ret = sum(
        w * float((day_market.get(inst) or {}).get("ret_1d") or 0.0)
        for inst, w in theo_w.items()
    )
    theo_nav = prev_theo_nav * (1.0 + theo_ret)
    is_bps = round((theo_nav - nav) * 10000.0, 2)

    # Generate tomorrow's suggested rebalance orders (pending_next_day)
    tomorrow_intents: list[TargetIntent] = []
    degraded_warnings: list[str] = []
    port_cfg: dict[str, Any] = json.loads(port.get("config_json") or "{}")
    if next_day_intents is not None:
        tomorrow_intents = list(next_day_intents)
    else:
        sid = str(port["strategy_id"])
        s_detail = get_strategy_detail(sid)
        caps = (
            s_detail.get("capabilities")
            if (isinstance(s_detail, dict) and isinstance(s_detail.get("capabilities"), dict))
            else resolve_strategy_capabilities(
                strategy_kind=str(port_cfg.get("strategy_kind") or "declarative"),
                strategy_id=sid,
                universe_id=str(port.get("universe_id") or "") or None,
            )
        )
        exec_mode = str(caps.get("execution_mode") or "declarative_stock")
        if exec_mode == "multi_pod":
            hist_peak = max(
                1.0,
                float(peak_nav_row["max_nav"]) if (peak_nav_row and peak_nav_row["max_nav"] is not None) else 1.0,
                nav,
            )
            tomorrow_intents, alloc_meta = _generate_multipod_paper_intents(
                strategy_id=sid,
                trade_day=trade_day,
                current_nav=nav,
                peak_nav=hist_peak,
                prov=prov,
                qcfg=qcfg,
            )
            if alloc_meta:
                port_cfg["strategy_kind"] = "multi_pod"
                port_cfg["last_pod_allocation"] = alloc_meta
                if isinstance(alloc_meta.get("degraded_warnings"), list):
                    degraded_warnings.extend(str(w) for w in alloc_meta["degraded_warnings"])
        elif exec_mode == "multi_asset_etf":
            etf_params = resolve_etf_rotation_params(sid)
            tomorrow_intents = _generate_etf_rotation_intents(
                trade_day=trade_day,
                qcfg=qcfg,
                top_k=int(port_cfg.get("top_k") or etf_params["top_k"]),
                lookback_days=int(port_cfg.get("lookback_days") or etf_params["lookback_days"]),
                symbols=(
                    port_cfg.get("symbols")
                    if isinstance(port_cfg.get("symbols"), list)
                    else etf_params["symbols"]
                ),
                reason_prefix=f"etf_rot:{sid}",
            )
        else:
            try:
                strat = load_declarative_strategy(
                    sid, version=str(port["strategy_version"])
                )
                # Bounded lookback window for fast EOD signal generation
                try:
                    decl_start = (date.fromisoformat(trade_day[:10]) - timedelta(days=420)).isoformat()
                except ValueError as exc:
                    logger.warning("[quant_studio.paper_trading] invalid trade_day %r for declarative lookback: %s", trade_day, exc)
                    decl_start = None
                all_intents, _ = strat.generate_all_intents(prov, start_date=decl_start, end_date=trade_day)
                if all_intents:
                    last_sig_day = max(it.trade_day for it in all_intents)
                    tomorrow_intents = [it for it in all_intents if it.trade_day == last_sig_day]
            except Exception as exc:
                logger.warning(
                    "[quant_studio.paper_trading] failed to generate next-day intents for %s on %s: %s",
                    sid,
                    trade_day,
                    exc,
                )
                degraded_warnings.append(f"次日调仓信号生成降级（{exc}）")
                tomorrow_intents = []

    now = utc_now_iso()
    fill_by_inst = {f.instrument_id: f for f in fills}
    blk_by_inst = {b.instrument_id: b for b in blocked}

    conn = get_conn()
    try:
        # 1. Mark previous pending orders as filled / blocked / cancelled
        for o in pending_rows:
            oid = str(o["order_id"])
            inst = str(o["instrument_id"])
            f = fill_by_inst.get(inst)
            b = blk_by_inst.get(inst)
            if f is not None:
                status = "partially_filled" if b is not None else "filled"
                conn.execute(
                    """
                    UPDATE quant_paper_order_v1
                    SET exec_day = ?, side = ?, filled_qty = ?, fill_price = ?, gross_amount = ?,
                        commission = ?, stamp_duty = ?, transfer_fee = ?, slippage_cost = ?,
                        status = ?, block_reason = ?, detail = ?, updated_at = ?
                    WHERE order_id = ?
                    """,
                    (
                        trade_day,
                        f.side,
                        f.filled_qty,
                        f.fill_price,
                        f.gross_amount,
                        f.commission,
                        f.stamp_duty,
                        f.transfer_fee,
                        f.slippage_cost,
                        status,
                        b.block_reason if b else None,
                        b.detail if b else f.reason,
                        now,
                        oid,
                    ),
                )
            elif b is not None:
                conn.execute(
                    """
                    UPDATE quant_paper_order_v1
                    SET exec_day = ?, status = 'blocked', block_reason = ?, detail = ?, updated_at = ?
                    WHERE order_id = ?
                    """,
                    (trade_day, b.block_reason, b.detail, now, oid),
                )
            else:
                conn.execute(
                    "UPDATE quant_paper_order_v1 SET exec_day = ?, status = 'cancelled', detail = 'no_delta', updated_at = ? WHERE order_id = ?",
                    (trade_day, now, oid),
                )

        # Record any extra fills/blocks not in pending_rows (e.g. exit sells)
        pending_insts = {str(o["instrument_id"]) for o in pending_rows}
        for f in fills:
            if f.instrument_id not in pending_insts:
                conn.execute(
                    """
                    INSERT INTO quant_paper_order_v1 (
                        order_id, portfolio_id, signal_day, exec_day, instrument_id, side,
                        target_weight, requested_qty, filled_qty, fill_price, gross_amount,
                        commission, stamp_duty, transfer_fee, slippage_cost, status, detail, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, 'filled', ?, ?, ?)
                    """,
                    (
                        f"po_{uuid.uuid4().hex[:12]}",
                        portfolio_id,
                        prev_day or trade_day,
                        trade_day,
                        f.instrument_id,
                        f.side,
                        f.filled_qty,
                        f.filled_qty,
                        f.fill_price,
                        f.gross_amount,
                        f.commission,
                        f.stamp_duty,
                        f.transfer_fee,
                        f.slippage_cost,
                        f.reason,
                        now,
                        now,
                    ),
                )

        # 2. Insert daily NAV row
        conn.execute(
            """
            INSERT INTO quant_paper_nav_v1 (
                portfolio_id, trade_day, equity, cash, nav, daily_return,
                benchmark_nav, theoretical_nav, implementation_shortfall_bps, holding_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                portfolio_id,
                trade_day,
                round(equity, 2),
                round(ledger.cash, 2),
                round(nav, 6),
                round(daily_ret, 6),
                round(bench_nav, 6),
                round(theo_nav, 6),
                is_bps,
                len(ledger.positions),
                now,
            ),
        )

        # 3. Insert daily positions
        for inst, pos in sorted(ledger.positions.items()):
            mv = pos.total_shares * pos.last_price
            conn.execute(
                """
                INSERT INTO quant_paper_position_v1 (
                    portfolio_id, trade_day, instrument_id, total_shares, sellable_shares,
                    avg_cost, last_price, market_value, weight
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    portfolio_id,
                    trade_day,
                    inst,
                    int(pos.total_shares),
                    int(pos.sellable_shares),
                    round(pos.avg_cost, 4),
                    round(pos.last_price, 4),
                    round(mv, 2),
                    round(mv / max(equity, 1e-6), 6),
                ),
            )

        # 4. Queue tomorrow's suggested rebalance orders (manual advisory list)
        for it in tomorrow_intents:
            conn.execute(
                """
                INSERT INTO quant_paper_order_v1 (
                    order_id, portfolio_id, signal_day, exec_day, instrument_id, side,
                    target_weight, requested_qty, status, detail, created_at, updated_at
                ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, 'pending_next_day', ?, ?, ?)
                """,
                (
                    f"po_{uuid.uuid4().hex[:12]}",
                    portfolio_id,
                    trade_day,
                    it.instrument_id,
                    it.side if it.side in {"buy", "sell", "rebalance"} else "rebalance",
                    it.target_weight,
                    float(it.target_qty or 0.0),
                    it.reason or "suggested_next_day_rebalance",
                    now,
                    now,
                ),
            )

        # 5. Update portfolio header (including updated Multi-Pod allocation snapshot in config_json)
        conn.execute(
            """
            UPDATE quant_paper_portfolio_v1
            SET cash = ?, latest_equity = ?, latest_nav = ?, latest_trade_day = ?, config_json = ?, updated_at = ?
            WHERE portfolio_id = ?
            """,
            (
                round(ledger.cash, 2),
                round(equity, 2),
                round(nav, 6),
                trade_day,
                json.dumps(port_cfg, ensure_ascii=False),
                now,
                portfolio_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "portfolio_id": portfolio_id,
        "trade_day": trade_day,
        "already_processed": False,
        "orders_executed": len(fills),
        "orders_blocked": len(blocked),
        "queued_tomorrow_orders": len(tomorrow_intents),
        "equity": round(equity, 2),
        "cash": round(ledger.cash, 2),
        "nav": round(nav, 6),
        "theoretical_nav": round(theo_nav, 6),
        "benchmark_nav": round(bench_nav, 6),
        "implementation_shortfall_bps": is_bps,
        "holding_count": len(ledger.positions),
        "degraded_warnings": degraded_warnings,
    }
