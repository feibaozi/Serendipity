"""Single Source of Truth for Quant Strategy Polymorphic Capabilities (Package QH1).

Deterministically classifies every strategy or backtest run into one of 5 canonical
``execution_mode`` values without altering the SQLite ``quant_strategy_v1.strategy_kind``
CHECK constraint ('declarative', 'python_event', 'multi_pod'):
- ``declarative_stock``
- ``multi_pod``
- ``multi_asset_etf``
- ``futures_hedge``
- ``python_event``
"""
from __future__ import annotations

import json
import logging
from typing import Any, Literal, Mapping

from app.db.connection import get_conn

logger = logging.getLogger(__name__)

ExecutionMode = Literal[
    "declarative_stock",
    "multi_pod",
    "multi_asset_etf",
    "futures_hedge",
    "python_event",
]

SweepAxisProfile = Literal["stock", "multi_pod", "none"]

MODE_LABELS: dict[ExecutionMode, str] = {
    "declarative_stock": "声明式选股",
    "multi_pod": "Multi-Pod 组合",
    "multi_asset_etf": "ETF 动量轮动",
    "futures_hedge": "股指期货对冲",
    "python_event": "Python SDK 事件",
}


def resolve_strategy_capabilities(
    *,
    strategy_kind: str | None = None,
    asset_scope: str | None = None,
    strategy_id: str | None = None,
    universe_id: str | None = None,
    source_metadata: Mapping[str, Any] | None = None,
    has_declarative_version: bool | None = None,
    pod_track_type: str | None = None,
    engine_type: str | None = None,
) -> dict[str, Any]:
    """Deterministically normalize a strategy or backtest run into canonical capabilities."""
    skind = str(strategy_kind or "").strip().lower()
    ascope = str(asset_scope or "").strip().lower()
    sid = str(strategy_id or "").strip()
    sid_low = sid.lower()
    uid = str(universe_id or "").strip().upper()
    meta = source_metadata if isinstance(source_metadata, Mapping) else {}
    ptt = str(pod_track_type or meta.get("pod_track_type") or "").strip().lower()
    etype = str(engine_type or "").strip().lower()
    meta_mode = str(meta.get("execution_mode") or "").strip().lower()

    # 1. Deterministic 5-mode classification (priority order prevents ambiguity)
    if (
        skind == "multi_pod"
        or sid_low.startswith("mp_")
        or uid == "MULTI_POD"
        or ptt == "multi_pod"
        or meta_mode == "multi_pod"
    ):
        mode: ExecutionMode = "multi_pod"
    elif (
        ascope in {"cn_futures", "cn_future"}
        or ptt == "futures_hedge"
        or sid_low.startswith("sys_futures_hedge")
        or uid.startswith("HEDGE_")
        or etype == "futures_hedge"
        or meta_mode == "futures_hedge"
    ):
        mode = "futures_hedge"
    elif (
        ascope in {"cn_etf", "cn_cb"}
        or sid_low in {"sys_multi_asset_etf", "sys_multi_asset_cb"}
        or ptt in {"multi_asset_etf", "multi_asset_cb"}
        or uid.startswith("ETF")
        or uid.startswith("CB_")
        or etype in {"multi_asset_etf", "multi_asset_cb"}
        or meta_mode == "multi_asset_etf"
    ):
        mode = "multi_asset_etf"
    elif skind == "python_event" or meta_mode == "python_event":
        mode = "python_event"
    else:
        mode = "declarative_stock"

    unsupported_reasons: dict[str, str] = {}

    if mode == "declarative_stock":
        missing_decl_cfg = has_declarative_version is False
        can_run = not missing_decl_cfg
        can_preview = not missing_decl_cfg
        can_sweep = not missing_decl_cfg
        sweep_profile: SweepAxisProfile = "stock" if can_sweep else "none"
        can_wf = not missing_decl_cfg
        can_attr = True
        can_paper = not missing_decl_cfg
        is_port_or_ma = False
        if missing_decl_cfg:
            reason = "该策略缺少有效声明式版本配置（config_json），请先在策略构建器中保存版本"
            unsupported_reasons["run_backtest"] = reason
            unsupported_reasons["preview_intents"] = reason
            unsupported_reasons["param_sweep"] = reason
            unsupported_reasons["walk_forward"] = reason
            unsupported_reasons["paper_trade"] = reason
    elif mode == "multi_pod":
        can_run = True
        can_preview = True
        can_sweep = True
        sweep_profile = "multi_pod"
        can_wf = True
        can_attr = False
        can_paper = True
        is_port_or_ma = True
        unsupported_reasons["stock_attribution"] = (
            "Multi-Pod 组合策略在组合层按子策略加权合成，不含单股持仓表，不适用单股 Barra/Brinson/容量归因"
        )
    elif mode == "multi_asset_etf":
        can_run = True
        can_preview = True
        can_sweep = False
        sweep_profile = "none"
        can_wf = False
        can_attr = False
        can_paper = True
        is_port_or_ma = True
        unsupported_reasons["param_sweep"] = "ETF 动量轮动策略暂不支持 2D 参数热力图扫描"
        unsupported_reasons["walk_forward"] = "ETF 动量轮动策略暂不支持 Walk-Forward 滚动参数验证"
        unsupported_reasons["stock_attribution"] = (
            "组合/ETF 策略不含个股持仓，不适用单股 Barra/Brinson/容量归因"
        )
    elif mode == "futures_hedge":
        can_run = False
        can_preview = False
        can_sweep = False
        sweep_profile = "none"
        can_wf = False
        can_attr = False
        can_paper = False
        is_port_or_ma = True
        unsupported_reasons["run_backtest"] = "股指期货对冲子策略需在「多资产与对冲」面板基于底仓回测曲线运行"
        unsupported_reasons["preview_intents"] = "股指期货对冲策略不支持现货目标权重预览"
        unsupported_reasons["param_sweep"] = "股指期货对冲策略暂不支持 2D 参数热力图扫描"
        unsupported_reasons["walk_forward"] = "股指期货对冲策略暂不支持 Walk-Forward 滚动验证"
        unsupported_reasons["stock_attribution"] = "股指期货对冲策略不含个股持仓，不适用单股 Barra/Brinson/容量归因"
        unsupported_reasons["paper_trade"] = "股指期货对冲策略暂不支持现货盘后模拟盘"
    else:  # python_event
        can_run = False
        can_preview = False
        can_sweep = False
        sweep_profile = "none"
        can_wf = False
        can_attr = True
        can_paper = False
        is_port_or_ma = False
        unsupported_reasons["run_backtest"] = "Python SDK 事件策略请通过 Python SDK 沙箱回测入口运行"
        unsupported_reasons["preview_intents"] = "Python SDK 事件策略为逐日状态机回调，不支持静态信号预览"
        unsupported_reasons["param_sweep"] = "Python SDK 事件策略暂不支持 2D 参数热力图扫描"
        unsupported_reasons["walk_forward"] = "Python SDK 事件策略暂不支持 Walk-Forward 滚动验证"
        unsupported_reasons["paper_trade"] = "Python SDK 事件策略暂不支持直接部署盘后模拟盘"

    return {
        "execution_mode": mode,
        "mode_label": MODE_LABELS[mode],
        "is_portfolio_or_multi_asset": is_port_or_ma,
        "can_run_backtest": can_run,
        "can_preview_intents": can_preview,
        "can_param_sweep": can_sweep,
        "sweep_axis_profile": sweep_profile,
        "can_walk_forward": can_wf,
        "can_stock_attribution": can_attr,
        "can_paper_trade": can_paper,
        "unsupported_reasons": unsupported_reasons,
    }


def _safe_json_loads(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        parsed = json.loads(str(raw))
        return parsed if isinstance(parsed, dict) else {}
    except Exception as exc:
        logger.warning("[quant_studio.strategy_capabilities] failed to parse JSON metadata: %s", exc)
        return {}


def resolve_strategy_capabilities_from_db(
    strategy_id: str,
    *,
    universe_id: str | None = None,
    kpis: Mapping[str, Any] | None = None,
    engine_type: str | None = None,
    conn: Any | None = None,
) -> dict[str, Any]:
    """Resolve capabilities for a ``strategy_id`` using read-only SQLite metadata."""
    sid = str(strategy_id or "").strip()
    own_conn = conn is None
    c = conn if conn is not None else get_conn()
    try:
        s_row = c.execute(
            """
            SELECT strategy_id, strategy_kind, asset_scope, active_version, source_metadata_json
            FROM quant_strategy_v1
            WHERE strategy_id = ?
            """,
            (sid,),
        ).fetchone()
        if s_row is None:
            kpi_map = kpis if isinstance(kpis, Mapping) else {}
            return resolve_strategy_capabilities(
                strategy_id=sid,
                universe_id=universe_id,
                pod_track_type=str(kpi_map.get("pod_track_type") or "") or None,
                engine_type=engine_type,
            )

        meta = _safe_json_loads(s_row["source_metadata_json"])
        v_row = c.execute(
            """
            SELECT config_json
            FROM quant_strategy_version_v1
            WHERE strategy_id = ? AND version = ?
            """,
            (sid, str(s_row["active_version"] or "v1")),
        ).fetchone()
        v_cfg = _safe_json_loads(v_row["config_json"]) if v_row is not None else {}
        has_decl_ver = bool(
            v_row is not None
            and isinstance(v_cfg, dict)
            and bool(v_cfg.get("combine_config") or v_cfg.get("universe_id"))
        )

        eff_univ = universe_id or (str(v_cfg.get("universe_id") or "") or None)
        if eff_univ is None:
            r_row = c.execute(
                """
                SELECT universe_id, kpi_json
                FROM quant_backtest_run_v1
                WHERE strategy_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (sid,),
            ).fetchone()
            if r_row is not None:
                eff_univ = str(r_row["universe_id"] or "") or None
                if kpis is None:
                    kpis = _safe_json_loads(r_row["kpi_json"])

        kpi_map = kpis if isinstance(kpis, Mapping) else {}
        return resolve_strategy_capabilities(
            strategy_kind=str(s_row["strategy_kind"] or ""),
            asset_scope=str(s_row["asset_scope"] or ""),
            strategy_id=sid,
            universe_id=eff_univ,
            source_metadata=meta,
            has_declarative_version=has_decl_ver,
            pod_track_type=str(kpi_map.get("pod_track_type") or "") or None,
            engine_type=engine_type,
        )
    finally:
        if own_conn:
            c.close()


def resolve_etf_rotation_params(
    strategy_id: str,
    *,
    source_metadata: Mapping[str, Any] | None = None,
    conn: Any | None = None,
) -> dict[str, Any]:
    """Extract ETF/CB rotation hyperparameters from latest backtest kpi_json or strategy metadata."""
    sid = str(strategy_id or "").strip()
    meta = dict(source_metadata) if isinstance(source_metadata, Mapping) else {}
    last_kpis: dict[str, Any] = {}
    asset_scope = "cn_etf"
    universe_id = "ETF_POOL"

    own_conn = conn is None
    c = conn if conn is not None else get_conn()
    try:
        s_row = c.execute(
            "SELECT asset_scope, source_metadata_json FROM quant_strategy_v1 WHERE strategy_id = ?",
            (sid,),
        ).fetchone()
        if s_row is not None:
            if s_row["asset_scope"]:
                asset_scope = str(s_row["asset_scope"]).strip().lower()
            db_meta = _safe_json_loads(s_row["source_metadata_json"])
            for k, v in db_meta.items():
                meta.setdefault(k, v)
        r_row = c.execute(
            """
            SELECT universe_id, kpi_json
            FROM quant_backtest_run_v1
            WHERE strategy_id = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (sid,),
        ).fetchone()
        if r_row is not None:
            if r_row["universe_id"]:
                universe_id = str(r_row["universe_id"])
            last_kpis = _safe_json_loads(r_row["kpi_json"])
    finally:
        if own_conn:
            c.close()

    asset_class: Literal["cn_etf", "cn_cb"] = "cn_cb" if asset_scope == "cn_cb" else "cn_etf"

    def _pick_int(key: str, default: int, lo: int, hi: int) -> int:
        raw = last_kpis.get(key)
        if raw is None:
            raw = meta.get(key)
        try:
            val = int(raw) if raw is not None else default
        except (TypeError, ValueError):
            val = default
        return max(lo, min(hi, val))

    raw_syms = last_kpis.get("symbols")
    if not isinstance(raw_syms, list):
        raw_syms = meta.get("symbols")
    symbols: list[str] | None = (
        [str(s).strip() for s in raw_syms if str(s).strip()]
        if isinstance(raw_syms, list) and raw_syms
        else None
    )

    return {
        "asset_class": asset_class,
        "universe_id": universe_id,
        "top_k": _pick_int("top_k", 5, 1, 30),
        "lookback_days": _pick_int("lookback_days", 20, 3, 120),
        "rebalance_interval": _pick_int("rebalance_interval", 5, 1, 30),
        "symbols": symbols,
    }
