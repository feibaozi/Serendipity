"""Package QH3: Full Polymorphic Contract Matrix, Real Chained E2E & AST Anti-Silent-Catch Guard.

Zero hand-crafted fake upstream KPI dicts:
Every downstream consumer (Adaptive Eval, 2D Param Sweep, Walk-Forward, DSR Trial Ledger,
Paper Trading, AI Postmortem payload) consumes REAL outputs produced by upstream engines
across all 4 strategy forms:
  1. declarative_stock
  2. multi_pod
  3. multi_asset_etf
  4. python_event
"""
from __future__ import annotations

import ast
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api.quant_studio import (
    StrategyPreviewIntentsRequest,
    api_get_backtest_barra_attribution,
    api_get_backtest_brinson,
    api_get_backtest_capacity,
    api_get_backtest_detail,
    api_list_backtests,
    api_preview_strategy_intents,
    api_run_backtest,
)
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.adaptive_eval import ensure_adaptive_eval_on_detail
from app.quant_studio.backtest_vectorized import BacktestRunConfig
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.copilot_postmortem import extract_compact_postmortem_payload
from app.quant_studio.declarative_strategy import DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.multi_pod import MultiPodConfig, compose_multipod_portfolio, run_multipod_backtest
from app.quant_studio.overfit_basic import get_trial_ledger_summary, record_backtest_trial
from app.quant_studio.paper_trading import (
    advance_paper_portfolio_eod,
    deploy_paper_portfolio,
    get_paper_portfolio_detail,
)
from app.quant_studio.param_sweep import ParamSweepConfig, run_2d_param_sweep
from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities
from app.quant_studio.strategy_registry import (
    get_strategy_detail,
    list_strategies,
    register_declarative_strategy,
    register_python_sdk_strategy,
    update_strategy_status,
)
from app.quant_studio.walk_forward import WalkForwardConfig, run_walk_forward

pytestmark = pytest.mark.core


def _build_synthetic_quant_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create a fully isolated DB + PIT panel + QDC ETF parquet + benchmark index parquet."""
    lake_root = tmp_path / "lake"
    qdc_root = tmp_path / "qdc"
    pit_dir = lake_root / "pit_panels"
    etf_dir = qdc_root / "cn_etf_1d" / "full"
    idx_dir = qdc_root / "cn_index_1d" / "full"
    pit_dir.mkdir(parents=True, exist_ok=True)
    etf_dir.mkdir(parents=True, exist_ok=True)
    idx_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    monkeypatch.setenv("SERENDIPITY_QDC_ROOT", str(qdc_root))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(tmp_path / "missing_market.sqlite"))

    init_db()
    qcfg = get_quant_config()
    qcfg.ensure_lake_dirs()

    # 90 business-like trading days in 2024 (enough for 20d ETF momentum + 60/20 Walk-Forward + 5-tier thermometer)
    rng = np.random.default_rng(20261229)
    days: list[str] = []
    cur = date(2024, 1, 2)
    while len(days) < 90:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur += timedelta(days=1)

    # 1. Synthetic A-share PIT panel (8 stocks x 90 days) with varying market breadth so 5-tier thermometer populates
    stocks = [f"60000{i}.XSHG" for i in range(1, 9)]
    pit_rows: list[dict[str, Any]] = []
    prices = {s: 10.0 + idx * 1.5 for idx, s in enumerate(stocks)}
    for t, td in enumerate(days):
        # Cycle market drift across bull / shock / calm to produce multiple thermometer regimes
        mkt_drift = 0.015 * np.sin(t / 7.0)
        for idx, s in enumerate(stocks):
            r = float(mkt_drift + (0.0012 if idx < 4 else -0.0004) + rng.normal(0.0, 0.012))
            r = max(-0.095, min(0.095, r))
            prev_p = prices[s]
            open_p = round(prev_p * (1.0 + 0.3 * r), 4)
            close_p = round(prev_p * (1.0 + r), 4)
            prices[s] = close_p
            pit_rows.append(
                {
                    "trade_day": td,
                    "instrument_id": s,
                    "open": open_p,
                    "high": round(max(open_p, close_p) * 1.01, 4),
                    "low": round(min(open_p, close_p) * 0.99, 4),
                    "close": close_p,
                    "hfq_close": close_p,
                    "volume_shares": 2_000_000.0 + idx * 100_000.0,
                    "amount_yuan": 2.5e8 + idx * 2e7,
                    "ret_1d": r,
                    "market_cap": 1.2e10 + idx * 5e9,
                    "circ_market_cap": 1.0e10 + idx * 4e9,
                    "listed_days": 500 + idx * 30,
                    "up_limit": round(prev_p * 1.10, 4),
                    "down_limit": round(prev_p * 0.90, 4),
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": bool(r >= 0.09),
                    "is_limit_down": bool(r <= -0.09),
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": "801010" if idx < 4 else "801020",
                    "sw_l2_code": "801011" if idx < 4 else "801021",
                    "in_hs300": True,
                    "in_zz500": True,
                    "in_zz1000": False,
                    "w_000300": 0.125,
                    "w_000905": 0.125,
                    "w_000852": 0.0,
                    "pe_ttm": 12.0 + idx * 2.0,
                    "pb": 1.5 + idx * 0.3,
                }
            )
    pl.DataFrame(pit_rows).write_parquet(pit_dir / "2024.parquet")

    # 2. Synthetic QDC ETF parquet (5 liquid ETFs x 90 days)
    etfs = ["510300.XSHG", "510500.XSHG", "518880.XSHG", "511010.XSHG", "159915.XSHE"]
    etf_rows: list[dict[str, Any]] = []
    etf_px = {e: 3.0 + idx * 0.4 for idx, e in enumerate(etfs)}
    for t, td in enumerate(days):
        dt_ms = int(datetime.fromisoformat(f"{td}T07:00:00+00:00").timestamp() * 1000)
        for idx, e in enumerate(etfs):
            r = float(0.0008 + 0.0004 * np.cos((t + idx * 5) / 10.0) + rng.normal(0.0, 0.007))
            prev_p = etf_px[e]
            open_p = round(prev_p * (1.0 + 0.2 * r), 4)
            close_p = round(prev_p * (1.0 + r), 4)
            etf_px[e] = close_p
            etf_rows.append(
                {
                    "ts": dt_ms,
                    "symbol": e,
                    "open": open_p,
                    "high": round(max(open_p, close_p) * 1.005, 4),
                    "low": round(min(open_p, close_p) * 0.995, 4),
                    "close": close_p,
                    "volume": 5_000_000.0,
                    "amount": 2.0e8,
                }
            )
    pl.DataFrame(etf_rows).write_parquet(etf_dir / "2024.parquet")

    # 3. Synthetic CSI300 benchmark parquet (for real benchmark_nav & adaptive_eval)
    idx_rows: list[dict[str, Any]] = []
    idx_px = 3500.0
    for t, td in enumerate(days):
        dt_ms = int(datetime.fromisoformat(f"{td}T07:00:00+00:00").timestamp() * 1000)
        r = float(0.0003 + 0.008 * np.sin(t / 8.0) + rng.normal(0.0, 0.006))
        idx_px = round(idx_px * (1.0 + r), 4)
        idx_rows.append({"ts": dt_ms, "symbol": "000300.XSHG", "close": idx_px})
    pl.DataFrame(idx_rows).write_parquet(idx_dir / "2024.parquet")

    # 4. Pre-compute a real factor parquet in quant_lake/factors/ so declarative strategy uses real factor values
    fac_id = "qh3_mom_fac"
    fac_dir = qcfg.factors_dir / fac_id / "v1"
    fac_dir.mkdir(parents=True, exist_ok=True)
    fac_rows = [
        {"trade_day": r["trade_day"], "instrument_id": r["instrument_id"], "raw_value": float(r["ret_1d"])}
        for r in pit_rows
    ]
    pl.DataFrame(fac_rows).write_parquet(fac_dir / "2024.parquet")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO quant_factor_v1 (
                factor_id, name, category, input_freq, asset_scope, output_granularity,
                source_kind, compute_mode, active_version, status, created_at, updated_at
            ) VALUES (?, 'QH3 Momentum', 'momentum', '1d', 'cn_stock', 'cross_sectional',
                      'in_house', 'dsl', 'v1', 'validated', ?, ?)
            """,
            (fac_id, now, now),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO quant_factor_version_v1 (
                factor_id, version, code_or_expr, code_sha256, params_json,
                parquet_rel_path, audit_status, lookahead_passed, audit_report_json, created_at
            ) VALUES (?, 'v1', 'ret_1d', 'sha_qh3', '{}', ?, 'passed', 1, '{}', ?)
            """,
            (fac_id, f"factors/{fac_id}/v1/2024.parquet", now),
        )
        conn.commit()
    finally:
        conn.close()

    return {"days": days, "stocks": stocks, "etfs": etfs, "factor_id": fac_id, "qcfg": qcfg}


def test_polymorphic_contract_matrix_real_chained_e2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real end-to-end chained matrix across declarative_stock, multi_asset_etf, multi_pod, python_event."""
    env = _build_synthetic_quant_env(tmp_path, monkeypatch)
    days = env["days"]
    fac_id = env["factor_id"]
    qcfg: QuantStudioConfig = env["qcfg"]

    # =========================================================================
    # 1) declarative_stock: register -> capabilities -> preview -> backtest ->
    #    adaptive_eval -> 2D sweep -> walk-forward -> DSR -> paper -> postmortem
    # =========================================================================
    decl_sid = "strat_qh3_decl_stock"
    decl_cfg = DeclarativeStrategyConfig(
        universe_id="HS300",
        combine_config=FactorCombineConfig(
            method="equal",
            factors=[FactorWeightSpec(factor_id=fac_id, factor_version="v1", manual_weight=1.0, direction=1)],
        ),
        rebalance_freq="weekly",
        top_n=4,
        buy_rank_limit=4,
        hold_rank_limit=6,
        weighting="equal",
        max_single_weight=0.35,
    )
    register_declarative_strategy(
        strategy_id=decl_sid,
        name="QH3 声明式选股实测策略",
        config=decl_cfg,
        status="testing",
    )

    decl_detail = get_strategy_detail(decl_sid)
    assert decl_detail is not None
    dcaps = decl_detail["capabilities"]
    assert dcaps["execution_mode"] == "declarative_stock"
    assert dcaps["can_run_backtest"] is True
    assert dcaps["can_preview_intents"] is True
    assert dcaps["can_param_sweep"] is True
    assert dcaps["sweep_axis_profile"] == "stock"
    assert dcaps["can_walk_forward"] is True
    assert dcaps["can_stock_attribution"] is True
    assert dcaps["can_paper_trade"] is True

    prev_decl = api_preview_strategy_intents(decl_sid, StrategyPreviewIntentsRequest(sample_limit=20))
    assert prev_decl["capabilities"]["execution_mode"] == "declarative_stock"
    assert len(prev_decl["sample_intents"]) > 0

    bt_decl = api_run_backtest(
        BacktestRunConfig(
            strategy_id=decl_sid,
            engine_type="event_astock",
            benchmark_code="000300.XSHG",
            start_date=days[0],
            end_date=days[-1],
        )
    )
    decl_run_id = bt_decl["run_id"]
    assert bt_decl["capabilities"]["execution_mode"] == "declarative_stock"
    assert len(bt_decl["kpis"].get("regime_breakdown") or []) > 0
    assert bt_decl["kpis"].get("scenario_portrait") is not None

    bt_decl_detail = api_get_backtest_detail(decl_run_id)
    assert bt_decl_detail["capabilities"]["execution_mode"] == "declarative_stock"
    assert len(bt_decl_detail["kpis"]["regime_breakdown"]) > 0
    assert bt_decl_detail["kpis"]["scenario_portrait"]["suggested_role"] in {"core", "satellite", "hedge", "observe"}

    # 2D sweep & Walk-Forward on declarative_stock
    sw_decl = run_2d_param_sweep(
        ParamSweepConfig(
            strategy_id=decl_sid,
            param_x_name="top_n",
            param_x_values=[3, 4],
            param_y_name="hold_rank_limit",
            param_y_values=[5, 6],
            start_date=days[0],
            end_date=days[-1],
            record_trials=True,
        ),
        quant_config=qcfg,
    )
    assert len(sw_decl["cells"]) == 4

    wf_decl = run_walk_forward(
        WalkForwardConfig(
            strategy_id=decl_sid,
            mode="rolling",
            train_days=30,
            test_days=15,
            step_days=15,
            start_date=days[0],
            end_date=days[-1],
        ),
        quant_config=qcfg,
    )
    assert len(wf_decl["folds"]) >= 2

    # Dynamic DSR recalculation
    dsr_decl = get_trial_ledger_summary(decl_sid, run_id=decl_run_id)
    assert dsr_decl["n_trials"] >= 5
    assert dsr_decl["latest_dsr_probability"] is not None

    # Paper trading
    pp_decl = deploy_paper_portfolio(name="QH3 股票模拟盘", strategy_id=decl_sid)
    adv_decl = advance_paper_portfolio_eod(pp_decl["portfolio_id"], trade_day=days[-2], quant_config=qcfg)
    assert adv_decl["already_processed"] is False
    assert isinstance(adv_decl["degraded_warnings"], list)

    # AI Postmortem compact payload (0 LLM)
    pm_decl, pm_chars = extract_compact_postmortem_payload(run_id=decl_run_id)
    assert pm_decl["backtest_run"]["run_id"] == decl_run_id
    assert pm_chars > 0

    # =========================================================================
    # 2) multi_asset_etf: register -> capabilities -> unified POST /backtests/run
    #    (with scenario window) -> preview-intents -> sweep/WF/attr 422 -> paper
    # =========================================================================
    etf_sid = "sys_multi_asset_etf"
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, asset_scope, source_kind,
                source_metadata_json, description, status, active_version, created_at, updated_at
            ) VALUES (?, 'ETF 动量轮动策略', 'declarative', 'cn_etf', 'in_house',
                      ?, 'QH3 ETF 动量轮动', 'validated', 'v1', ?, ?)
            """,
            (etf_sid, json.dumps({"top_k": 2, "lookback_days": 10, "rebalance_interval": 5}), now, now),
        )
        conn.commit()
    finally:
        conn.close()

    etf_detail = get_strategy_detail(etf_sid)
    assert etf_detail is not None
    ecaps = etf_detail["capabilities"]
    assert ecaps["execution_mode"] == "multi_asset_etf"
    assert ecaps["can_run_backtest"] is True
    assert ecaps["can_preview_intents"] is True
    assert ecaps["can_param_sweep"] is False
    assert ecaps["sweep_axis_profile"] == "none"
    assert ecaps["can_walk_forward"] is False
    assert ecaps["can_stock_attribution"] is False
    assert ecaps["can_paper_trade"] is True

    # Unified POST /backtests/run routes multi_asset_etf cleanly with date window
    bt_etf = api_run_backtest(
        BacktestRunConfig(
            strategy_id=etf_sid,
            benchmark_code="000300.XSHG",
            start_date=days[0],
            end_date=days[-1],
        )
    )
    etf_run_id = bt_etf["run_id"]
    assert etf_run_id is not None
    assert bt_etf["capabilities"]["execution_mode"] == "multi_asset_etf"
    assert bt_etf["kpis"]["top_k"] == 2
    assert bt_etf["kpis"]["lookback_days"] == 10
    assert bt_etf["kpis"]["rebalance_interval"] == 5
    assert len(bt_etf["kpis"].get("regime_breakdown") or []) > 0
    assert len(bt_etf["kpis"].get("yearly_breakdown") or []) >= 1

    # Preview latest ETF intents
    prev_etf = api_preview_strategy_intents(
        etf_sid, StrategyPreviewIntentsRequest(end_date=days[-1], sample_limit=10)
    )
    assert prev_etf["capabilities"]["execution_mode"] == "multi_asset_etf"
    assert len(prev_etf["sample_intents"]) == 2

    # 2D sweep & Walk-Forward reject with clean Chinese ValueError
    with pytest.raises(ValueError, match="ETF 动量轮动策略暂不支持"):
        run_2d_param_sweep(
            ParamSweepConfig(
                strategy_id=etf_sid,
                param_x_name="top_n",
                param_x_values=[2, 3],
                param_y_name="hold_rank_limit",
                param_y_values=[4, 5],
            ),
            quant_config=qcfg,
        )
    with pytest.raises(ValueError, match="ETF 动量轮动策略暂不支持"):
        run_walk_forward(WalkForwardConfig(strategy_id=etf_sid), quant_config=qcfg)

    # Stock attribution endpoints return clean Chinese 422 (never bare FileNotFoundError)
    for fn in (api_get_backtest_brinson, api_get_backtest_capacity, api_get_backtest_barra_attribution):
        with pytest.raises(HTTPException) as exc_info:
            fn(etf_run_id)
        assert exc_info.value.status_code == 422
        assert "不含个股持仓" in str(exc_info.value.detail)

    # ETF paper portfolio
    pp_etf = deploy_paper_portfolio(name="QH3 ETF模拟盘", strategy_id=etf_sid, universe_id="ETF_POOL")
    adv_etf = advance_paper_portfolio_eod(pp_etf["portfolio_id"], trade_day=days[-2], quant_config=qcfg)
    assert adv_etf["already_processed"] is False
    assert adv_etf["queued_tomorrow_orders"] == 2

    # =========================================================================
    # 3) multi_pod: compose from REAL stock + REAL ETF runs -> run_multipod_backtest
    #    -> verify Bug #1 (regime_breakdown non-empty) & Bug #2 (trial ledger recorded)
    #    -> adaptive_eval (flagship_self + readonly backfill for legacy run)
    #    -> preview mixed intents -> 2D sweep -> WF -> mixed paper -> postmortem
    # =========================================================================
    composed = compose_multipod_portfolio(
        MultiPodConfig(
            name="QH3 黄金双轨实测组合",
            run_ids=[decl_run_id, etf_run_id],
            allocation_method="risk_parity",
            rebalance_mode="causal_monthly",
            cov_lookback_days=25,
            dd_control_enabled=True,
            dd_step1_threshold=-0.05,
            dd_step2_threshold=-0.10,
            persist_backtest_run=True,
        ),
        quant_config=qcfg,
    )
    mp_sid = str(composed["strategy_id"])
    mp_first_run_id = str(composed["backtest_run_id"])
    assert mp_first_run_id.startswith("bt_mp_")

    # Promote to validated so flagship_self can be verified
    update_strategy_status(mp_sid, status="validated", curated_note="QH3 黄金双轨旗舰")

    mp_detail = get_strategy_detail(mp_sid)
    assert mp_detail is not None
    mcaps = mp_detail["capabilities"]
    assert mcaps["execution_mode"] == "multi_pod"
    assert mcaps["can_run_backtest"] is True
    assert mcaps["can_preview_intents"] is True
    assert mcaps["can_param_sweep"] is True
    assert mcaps["sweep_axis_profile"] == "multi_pod"
    assert mcaps["can_walk_forward"] is True
    assert mcaps["can_stock_attribution"] is False
    assert mcaps["can_paper_trade"] is True

    # Re-run via run_multipod_backtest (also exercises unified /backtests/run path)
    mp_bt = api_run_backtest(
        BacktestRunConfig(
            strategy_id=mp_sid,
            benchmark_code="000300.XSHG",
            start_date=days[0],
            end_date=days[-1],
        )
    )
    mp_run_id = mp_bt["run_id"]
    # BUG #1 REGRESSION: regime_breakdown MUST be non-empty!
    assert len(mp_bt["kpis"].get("regime_breakdown") or []) > 0
    # BUG #2 REGRESSION: quant_trial_ledger_v1 MUST record trial_kind="backtest" for Multi-Pod!
    conn = get_conn()
    try:
        t_rows = conn.execute(
            """
            SELECT trial_id, run_id, trial_kind, trading_days
            FROM quant_trial_ledger_v1
            WHERE strategy_family_id = ? AND trial_kind = 'backtest'
            """,
            (mp_sid,),
        ).fetchall()
    finally:
        conn.close()
    assert len(t_rows) >= 2
    assert any(str(r["run_id"]) == mp_run_id and int(r["trading_days"]) == len(days) for r in t_rows)

    # Verify flagship_self + read-only regime_breakdown backfill on a legacy run missing regime_breakdown
    conn = get_conn()
    try:
        orig_kpi_json = conn.execute(
            "SELECT kpi_json FROM quant_backtest_run_v1 WHERE run_id = ?", (mp_run_id,)
        ).fetchone()["kpi_json"]
        stripped_kpis = json.loads(orig_kpi_json)
        stripped_kpis.pop("regime_breakdown", None)
        stripped_kpis.pop("scenario_portrait", None)
        stripped_json = json.dumps(stripped_kpis, ensure_ascii=False)
        conn.execute(
            "UPDATE quant_backtest_run_v1 SET kpi_json = ? WHERE run_id = ?",
            (stripped_json, mp_run_id),
        )
        conn.commit()
    finally:
        conn.close()

    # Now fetch detail: must backfill regime_breakdown & scenario_portrait READ-ONLY without mutating DB!
    mp_bt_detail = api_get_backtest_detail(mp_run_id)
    assert len(mp_bt_detail["kpis"].get("regime_breakdown") or []) > 0
    assert mp_bt_detail["kpis"].get("scenario_portrait") is not None
    assert mp_bt_detail["kpis"]["portfolio_complementarity"]["verdict"] == "flagship_self"
    conn = get_conn()
    try:
        after_kpi_json = conn.execute(
            "SELECT kpi_json FROM quant_backtest_run_v1 WHERE run_id = ?", (mp_run_id,)
        ).fetchone()["kpi_json"]
    finally:
        conn.close()
    assert after_kpi_json == stripped_json  # Strictly read-only (writes_performed = False)!

    # Multi-Pod preview-intents returns mixed stock + ETF targets
    prev_mp = api_preview_strategy_intents(
        mp_sid, StrategyPreviewIntentsRequest(end_date=days[-1], sample_limit=50)
    )
    assert prev_mp["capabilities"]["execution_mode"] == "multi_pod"
    mp_insts = [it["instrument_id"] for it in prev_mp["sample_intents"]]
    assert any(s.startswith("600") for s in mp_insts)
    assert any(s.startswith(("51", "15")) for s in mp_insts)

    # Multi-Pod 2D sweep & Walk-Forward
    sw_mp = run_2d_param_sweep(
        ParamSweepConfig(
            strategy_id=mp_sid,
            param_x_name="dd_step1_threshold",
            param_x_values=[-0.04, -0.08],
            param_y_name="dd_step2_threshold",
            param_y_values=[-0.10, -0.15],
            record_trials=True,
        ),
        quant_config=qcfg,
    )
    assert sw_mp["strategy_kind"] == "multi_pod"
    assert len(sw_mp["cells"]) == 4

    wf_mp = run_walk_forward(
        WalkForwardConfig(
            strategy_id=mp_sid,
            mode="rolling",
            train_days=30,
            test_days=15,
            step_days=15,
        ),
        quant_config=qcfg,
    )
    assert wf_mp["strategy_kind"] == "multi_pod"
    assert len(wf_mp["folds"]) >= 2

    # Multi-Pod mixed stock+ETF paper portfolio
    pp_mp = deploy_paper_portfolio(name="QH3 黄金双轨模拟盘", strategy_id=mp_sid)
    adv_mp = advance_paper_portfolio_eod(pp_mp["portfolio_id"], trade_day=days[-2], quant_config=qcfg)
    assert adv_mp["already_processed"] is False
    assert adv_mp["queued_tomorrow_orders"] >= 3
    pp_mp_det = get_paper_portfolio_detail(pp_mp["portfolio_id"])
    assert pp_mp_det is not None
    assert len(pp_mp_det["pending_orders"]) >= 3

    # Multi-Pod stock attribution returns clean Chinese 422
    for fn in (api_get_backtest_brinson, api_get_backtest_capacity, api_get_backtest_barra_attribution):
        with pytest.raises(HTTPException) as exc_info:
            fn(mp_run_id)
        assert exc_info.value.status_code == 422
        assert "不适用" in str(exc_info.value.detail)

    # AI Postmortem payload on Multi-Pod (0 LLM)
    pm_mp, pm_mp_chars = extract_compact_postmortem_payload(run_id=mp_run_id)
    assert pm_mp["backtest_run"]["run_id"] == mp_run_id
    assert pm_mp["backtest_run"]["kpi"]["pod_track_type"] == "multi_pod"
    assert pm_mp_chars > 0

    # =========================================================================
    # 4) python_event: register -> capabilities -> unsupported endpoints clean 422
    # =========================================================================
    py_sid = "sdk_qh3_event_strat"
    register_python_sdk_strategy(
        strategy_id=py_sid,
        name="QH3 Python SDK 事件策略",
        code="def handle_bar(ctx, bar_slice):\n    pass\n",
        universe_id="HS300",
    )
    py_detail = get_strategy_detail(py_sid)
    assert py_detail is not None
    pcaps = py_detail["capabilities"]
    assert pcaps["execution_mode"] == "python_event"
    assert pcaps["can_run_backtest"] is False
    assert pcaps["can_preview_intents"] is False
    assert pcaps["can_param_sweep"] is False
    assert pcaps["can_walk_forward"] is False
    assert pcaps["can_stock_attribution"] is True
    assert pcaps["can_paper_trade"] is False

    with pytest.raises(HTTPException) as exc_run:
        api_run_backtest(BacktestRunConfig(strategy_id=py_sid))
    assert exc_run.value.status_code == 422
    assert "Python SDK" in str(exc_run.value.detail)

    with pytest.raises(HTTPException) as exc_prev:
        api_preview_strategy_intents(py_sid, StrategyPreviewIntentsRequest())
    assert exc_prev.value.status_code == 422
    assert "Python SDK" in str(exc_prev.value.detail)

    with pytest.raises(ValueError, match="暂不支持 2D 参数热力图扫描"):
        run_2d_param_sweep(
            ParamSweepConfig(
                strategy_id=py_sid,
                param_x_name="top_n",
                param_x_values=[5],
                param_y_name="hold_rank_limit",
                param_y_values=[10],
            ),
            quant_config=qcfg,
        )
    with pytest.raises(ValueError, match="暂不支持 Walk-Forward"):
        run_walk_forward(WalkForwardConfig(strategy_id=py_sid), quant_config=qcfg)

    # Verify list_strategies and api_list_backtests both attach capabilities consistently
    listed_strats = list_strategies()
    by_sid = {s["strategy_id"]: s["capabilities"]["execution_mode"] for s in listed_strats}
    assert by_sid[decl_sid] == "declarative_stock"
    assert by_sid[etf_sid] == "multi_asset_etf"
    assert by_sid[mp_sid] == "multi_pod"
    assert by_sid[py_sid] == "python_event"

    listed_bts = api_list_backtests(strategy_id=None, engine_type=None, limit=50)["items"]
    assert len(listed_bts) >= 3
    assert all("capabilities" in item and "execution_mode" in item["capabilities"] for item in listed_bts)

    # Verify futures_hedge classifier determinism
    fh_caps = resolve_strategy_capabilities(
        strategy_kind="declarative",
        asset_scope="cn_futures",
        strategy_id="sys_futures_hedge_if",
        universe_id="HEDGE_IF",
        pod_track_type="futures_hedge",
    )
    assert fh_caps["execution_mode"] == "futures_hedge"
    assert fh_caps["can_run_backtest"] is False
    assert fh_caps["can_stock_attribution"] is False

    # Regression: CPCV handles mixed legacy nav-only equity.parquet + new daily_return equity.parquet
    from app.quant_studio.overfit_cpcv import compute_run_cpcv_analysis

    legacy_etf_dir = qcfg.runs_dir / "bt_ma_legacy_nav_only"
    legacy_etf_dir.mkdir(parents=True, exist_ok=True)
    pl.read_parquet(qcfg.runs_dir / etf_run_id / "equity.parquet").select(
        ["trade_day", "nav", "benchmark_nav"]
    ).write_parquet(legacy_etf_dir / "equity.parquet")
    cpcv_mixed = compute_run_cpcv_analysis([etf_run_id, "bt_ma_legacy_nav_only"], quant_config=qcfg)
    assert len(cpcv_mixed["paths"]) > 0
    assert 0.0 <= float(cpcv_mixed["pbo_probability"]) <= 1.0


def test_ast_anti_silent_catch_and_architecture_invariants() -> None:
    """AST static guard across 9 core quant modules + 0 hardcoded 2026*.parquet + route/table conservation."""
    backend_root = Path(__file__).resolve().parents[2]
    quant_dir = backend_root / "app" / "quant_studio"
    core_9 = [
        "multi_pod.py",
        "paper_trading.py",
        "execution_multi_asset.py",
        "backtest_vectorized.py",
        "backtest_event.py",
        "adaptive_eval.py",
        "overfit_basic.py",
        "param_sweep.py",
        "walk_forward.py",
    ]

    violations: list[str] = []
    for fname in core_9:
        fpath = quant_dir / fname
        assert fpath.is_file(), f"Missing core quant module: {fpath}"
        tree = ast.parse(fpath.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ExceptHandler):
                continue
            tname = ast.unparse(node.type) if node.type is not None else "bare"
            if tname == "bare" or "Exception" in tname:
                body_src = "\n".join(ast.unparse(stmt) for stmt in node.body)
                has_logger = any(
                    tok in body_src for tok in ("logger.warning", "logger.error", "logger.exception")
                )
                if not has_logger:
                    violations.append(f"{fname}:{node.lineno} except {tname}: {body_src}")
    assert violations == [], f"Found unlogged broad except Exception blocks: {violations}"

    # Zero hardcoded 2026*.parquet across all quant_studio modules
    hardcoded_2026 = [
        p.name for p in sorted(quant_dir.glob("*.py")) if "2026*.parquet" in p.read_text(encoding="utf-8")
    ]
    assert hardcoded_2026 == [], f"Found hardcoded 2026*.parquet in: {hardcoded_2026}"

    # Active /api/v2 routes = 397 (quant_studio = 102, sealed = 0)
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    qs_routes = [r for r in v2_routes if getattr(r, "path", "").startswith("/api/v2/quant")]
    sealed_routes = [r for r in v2_routes if "research-lab" in getattr(r, "path", "")]
    assert len(v2_routes) == 397
    assert len(qs_routes) == 102
    assert len(sealed_routes) == 0

    # Core tables in schema_app_core.sql = 89
    schema_sql = (backend_root.parent / "db" / "schema_app_core.sql").read_text(encoding="utf-8")
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS\s+([a-zA-Z0-9_]+)", schema_sql, re.IGNORECASE)
    assert len(tables) == 89


def test_cleanup_quant_test_runs_script_dry_run_and_whitelist_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Isolated verification of cleanup_quant_test_runs.py dry-run default, whitelist lock & quick_check."""
    import sys

    scripts_dir = str(Path(__file__).resolve().parents[2] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    from cleanup_quant_test_runs import run_cleanup_quant_test_runs

    lake_root = tmp_path / "isolated_lake"
    (lake_root / "runs").mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_root))
    init_db()
    c_info = get_conn()
    try:
        db_file = c_info.execute("PRAGMA database_list").fetchone()[2]
    finally:
        c_info.close()
    db_path = Path(str(db_file))
    assert db_path.is_file()

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    conn = sqlite3.connect(str(db_path))
    try:
        # 4 strategies: curated validated, non-curated testing, multipod parent, paper-occupied
        for sid, kind, st in [
            ("s_curated", "declarative", "validated"),
            ("s_testing", "declarative", "testing"),
            ("s_child_pod", "declarative", "testing"),
            ("s_paper_live", "declarative", "testing"),
        ]:
            conn.execute(
                """
                INSERT INTO quant_strategy_v1 (
                    strategy_id, name, strategy_kind, asset_scope, source_kind,
                    description, status, active_version, created_at, updated_at
                ) VALUES (?, ?, ?, 'cn_stock', 'in_house', '', ?, 'v1', ?, ?)
                """,
                (sid, sid, kind, st, now, now),
            )

        # 5 backtest runs:
        # 1) r_corrupt_test: missing equity.parquet on disk (testing) -> MUST delete
        # 2) r_ok_test: has equity.parquet (testing, unreferenced) -> delete only with --prune-non-curated
        # 3) r_curated_missing: missing equity.parquet BUT belongs to validated -> PROTECTED!
        # 4) r_multipod_ref: belongs to testing BUT referenced by quant_multipod_v1 -> PROTECTED!
        # 5) r_paper_ref: belongs to testing BUT strategy referenced by quant_paper_portfolio_v1 -> PROTECTED!
        for rid, sid in [
            ("r_corrupt_test", "s_testing"),
            ("r_ok_test", "s_testing"),
            ("r_curated_missing", "s_curated"),
            ("r_multipod_ref", "s_child_pod"),
            ("r_paper_ref", "s_paper_live"),
        ]:
            conn.execute(
                """
                INSERT INTO quant_backtest_run_v1 (
                    run_id, strategy_id, strategy_version, engine_type, universe_id,
                    benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                    status, kpi_json, lake_run_rel_dir, created_at, finished_at
                ) VALUES (?, ?, 'v1', 'vectorized', 'HS300', '000300.XSHG',
                          '2024-01-02', '2024-03-01', 40, 'short_sample_prototype',
                          'succeeded', '{}', ?, ?, ?)
                """,
                (rid, sid, f"runs/{rid}", now, now),
            )

        # Create equity.parquet for r_ok_test, r_multipod_ref, r_paper_ref (NOT r_corrupt_test or r_curated_missing)
        for rid in ("r_ok_test", "r_multipod_ref", "r_paper_ref"):
            rdir = lake_root / "runs" / rid
            rdir.mkdir(parents=True, exist_ok=True)
            pl.DataFrame({"trade_day": ["2024-01-02"], "nav": [1.0]}).write_parquet(rdir / "equity.parquet")

        # Reference r_multipod_ref in quant_multipod_v1
        conn.execute(
            """
            INSERT INTO quant_multipod_v1 (
                multipod_id, name, allocation_method, run_ids_json, weights_json,
                corr_matrix_json, dd_control_json, kpis_json, curve_json, created_at, updated_at
            ) VALUES ('mp_guard', 'MP Guard', 'risk_parity', ?, '{}', '{}', '{}', '{}', '[]', ?, ?)
            """,
            (json.dumps(["r_multipod_ref"]), now, now),
        )
        # Reference s_paper_live in quant_paper_portfolio_v1
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, strategy_version, universe_id,
                benchmark_code, initial_capital, cash, latest_equity, latest_nav,
                execution_price_mode, status, config_json, created_at, updated_at
            ) VALUES ('pp_guard', 'PP Guard', 's_paper_live', 'v1', 'HS300',
                      '000300.XSHG', 1000000, 1000000, 1000000, 1.0, 'next_open', 'active', '{}', ?, ?)
            """,
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()

    # Insert an immutable trial ledger row using real API
    record_backtest_trial(
        strategy_family_id="s_testing",
        run_id="r_corrupt_test",
        trial_kind="backtest",
        sharpe_annual=0.5,
        trading_days=40,
    )

    # 1. Default dry-run: zero writes!
    dry = run_cleanup_quant_test_runs(
        db_path=db_path,
        lake_root=lake_root,
        prune_non_curated=True,
        confirm_formal_write=False,
    )
    assert dry["mode"] == "dry_run"
    assert dry["writes_performed"] is False
    assert dry["deleted_db_rows"] == 0
    assert dry["corrupt_candidate_count"] == 1
    assert dry["non_curated_candidate_count"] == 1
    assert dry["protected_skipped_count"] == 1  # r_curated_missing protected
    assert dry["quick_check_before"] == "ok"
    assert dry["quick_check_after"] == "ok"

    # 2. Confirmed write with prune_non_curated=True
    applied = run_cleanup_quant_test_runs(
        db_path=db_path,
        lake_root=lake_root,
        prune_non_curated=True,
        confirm_formal_write=True,
    )
    assert applied["mode"] == "confirmed_write"
    assert applied["writes_performed"] is True
    assert applied["deleted_db_rows"] == 2
    assert applied["removed_cache_dirs"] == 1  # r_ok_test dir removed
    assert applied["trial_ledger_rows_before"] == 1
    assert applied["trial_ledger_rows_after"] == 1
    assert applied["quick_check_after"] == "ok"

    # Verify remaining DB rows: only the 3 protected runs remain, and trial ledger is untouched
    conn = sqlite3.connect(str(db_path))
    try:
        remaining = {
            r[0] for r in conn.execute("SELECT run_id FROM quant_backtest_run_v1").fetchall()
        }
        trials = int(conn.execute("SELECT COUNT(*) FROM quant_trial_ledger_v1").fetchone()[0])
    finally:
        conn.close()
    assert remaining == {"r_curated_missing", "r_multipod_ref", "r_paper_ref"}
    assert trials == 1
