"""Core unit tests for Quant Studio Lifecycle Governance, Multi-Pod Registry Sync & Safe Deletion:
- Composing a Multi-Pod automatically registers a `multi_pod` entry in `quant_strategy_v1`
- Strategy curation status transitions (`testing` <-> `validated` <-> `deprecated`) with curated_note
- Factor delete guardrails:
  1. 8 Lite-Barra basis factors (`style_*`) blocked with 409 (`protected_lite_barra_basis`)
  2. Factors referenced by any strategy (ranking OR factor_gates) blocked with 409 (`referenced_by_strategies`)
  3. Unreferenced non-basis factors cleanly deleted along with `quant_lake/factors/<fid>/`
- Strategy & Multi-Pod delete guardrails:
  1. Strategies occupied by active paper trading portfolios blocked with 409 (`occupied_by_paper_portfolio`)
  2. Deleting a strategy cascades versions/runs + removes `quant_lake/runs/<run_id>/` while NEVER touching immutable `quant_trial_ledger_v1`
  3. Bidirectional sync deletion between `quant_multipod_v1` and `quant_strategy_v1`
- Route guard: `quant_studio = 98`, active `/api/v2 = 392`, `sealed = 0`, core tables = `89`
"""
from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import re
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api import quant_studio as quant_api
from app.api.quant_studio import (
    StrategyStatusUpdateRequest,
    api_delete_factor,
    api_delete_multipod,
    api_delete_strategy,
    api_update_strategy_status,
)
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.config import QuantStudioConfig, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.declarative_strategy import (
    DeclarativeStrategyConfig,
    FactorGateConfig,
)
from app.quant_studio.factor_combiner import FactorCombineConfig, FactorWeightSpec
from app.quant_studio.factor_registry import (
    FactorDeleteBlockedError,
    delete_factor,
    list_factors,
    register_factor,
)
from app.quant_studio.multi_pod import (
    MultiPodConfig,
    compose_multipod_portfolio,
    delete_multipod,
    list_multipods,
    sync_all_multipods_to_strategy_registry,
)
from app.quant_studio.strategy_registry import (
    StrategyDeleteBlockedError,
    delete_strategy,
    get_strategy_detail,
    list_strategies,
    register_declarative_strategy,
    update_strategy_status,
)


def _make_weekdays(start: date, count: int) -> list[str]:
    out: list[str] = []
    cur = start
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _setup_isolated_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, QuantStudioConfig, QdcDuckDbPanelProvider]:
    db_path = tmp_path / "lifecycle_app.sqlite"
    qdc_dir = tmp_path / "empty_qdc"
    lake_dir = tmp_path / "quant_lake"
    (lake_dir / "pit_panels").mkdir(parents=True, exist_ok=True)
    (lake_dir / "factors").mkdir(parents=True, exist_ok=True)
    (lake_dir / "runs").mkdir(parents=True, exist_ok=True)
    qdc_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_dir))
    monkeypatch.setenv("SERENDIPITY_QDC_DATA_ROOT", str(qdc_dir))
    init_db()

    rng = np.random.default_rng(20261229)
    days = _make_weekdays(date(2025, 1, 2), 30)
    insts = [f"{600000 + i:06d}.XSHG" for i in range(16)]
    ret = rng.normal(0.0005, 0.012, size=(len(days), len(insts)))
    px = 10.0 * np.cumprod(1.0 + ret, axis=0)
    rows: list[dict[str, Any]] = []
    for ti, td in enumerate(days):
        for si, inst in enumerate(insts):
            rows.append(
                {
                    "trade_day": td,
                    "instrument_id": inst,
                    "close": float(px[ti, si]),
                    "hfq_close": float(px[ti, si]),
                    "ret_1d": float(ret[ti, si]),
                    "market_cap": float(1e10 * (si + 1)),
                    "amount_yuan": 1e8,
                    "turnover_free": 0.02 + 0.003 * (si % 4),
                    "listed_days": 500,
                    "is_st": False,
                    "is_suspended": False,
                    "is_limit_up": False,
                    "is_limit_down": False,
                    "is_one_word_limit_up": False,
                    "is_one_word_limit_down": False,
                    "is_tradable": True,
                    "sw_l1_code": f"SW{(si % 4) + 1}",
                    "sw_l1_name": f"行业{(si % 4) + 1}",
                    "w_000300": 1.0 / 8.0 if si < 8 else None,
                    "w_000905": 1.0 / 8.0 if si >= 8 else None,
                    "w_000852": None,
                }
            )
    pl.DataFrame(rows).write_parquet(lake_dir / "pit_panels" / "2025.parquet")
    qcfg = QuantStudioConfig(
        quant_lake_root=lake_dir,
        qdc_root=qdc_dir,
        market_db_path=None,
        app_db_path=db_path,
    )
    prov = QdcDuckDbPanelProvider(qcfg)
    return db_path, qcfg, prov


@pytest.mark.core
def test_factor_delete_guardrails_and_clean_cache_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, qcfg, prov = _setup_isolated_env(tmp_path, monkeypatch)

    # 1. Seed a Lite-Barra basis factor + 2 custom factors
    for fid, expr in (
        ("style_value_bp", "-ts_mean(ret_1d, 3)"),
        ("custom_rank_alpha", "-ts_mean(ret_1d, 5)"),
        ("custom_gate_filter", "-ts_std(ret_1d, 5)"),
    ):
        register_factor(
            factor_id=fid,
            name=fid,
            compute_mode="dsl",
            code_or_expr=expr,
            provider=prov,
            auto_promote_if_passed=True,
            auto_build_dossier=False,
        )

    listed = {f["factor_id"]: f for f in list_factors(provider=prov)}
    assert listed["style_value_bp"]["deletable"] is False
    assert listed["custom_rank_alpha"]["deletable"] is True

    # Guard 1: Lite-Barra style basis factor MUST be blocked (409)
    with pytest.raises(FactorDeleteBlockedError) as exc_basis:
        delete_factor("style_value_bp", config=qcfg)
    assert exc_basis.value.reason_code == "protected_lite_barra_basis"
    with pytest.raises(HTTPException) as exc_http1:
        api_delete_factor("style_value_bp")
    assert exc_http1.value.status_code == 409

    # Register a strategy referencing custom_rank_alpha (ranking) AND custom_gate_filter (factor_gates)
    strat_cfg = DeclarativeStrategyConfig(
        universe_id="ALL_A",
        combine_config=FactorCombineConfig(
            factors=[FactorWeightSpec(factor_id="custom_rank_alpha", direction=1)],
            method="equal",
        ),
        factor_gates=[
            FactorGateConfig(factor_id="custom_gate_filter", direction=1, drop_bottom_pct=0.20),
        ],
    )
    register_declarative_strategy(
        strategy_id="strat_ref_guard",
        name="引用护栏测试策略",
        config=strat_cfg,
    )

    # Guard 2: Both ranking factor & gate factor MUST be blocked (409) with strategy list
    for blocked_fid in ("custom_rank_alpha", "custom_gate_filter"):
        with pytest.raises(FactorDeleteBlockedError) as exc_ref:
            delete_factor(blocked_fid, config=qcfg)
        assert exc_ref.value.reason_code == "referenced_by_strategies"
        assert exc_ref.value.referencing_strategies[0]["strategy_id"] == "strat_ref_guard"

    # Delete the strategy -> now both custom factors can be cleanly deleted along with cache dirs!
    del_s = delete_strategy("strat_ref_guard", config=qcfg)
    assert del_s["deleted"] is True

    assert (qcfg.factors_dir / "custom_rank_alpha").is_dir()
    del_f = delete_factor("custom_rank_alpha", config=qcfg)
    assert del_f["deleted"] is True
    assert del_f["cache_removed"] is True
    assert not (qcfg.factors_dir / "custom_rank_alpha").exists()
    assert "custom_rank_alpha" not in {f["factor_id"] for f in list_factors(provider=prov)}


@pytest.mark.core
def test_multipod_sync_curation_status_and_safe_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, qcfg, prov = _setup_isolated_env(tmp_path, monkeypatch)

    register_factor(
        factor_id="custom_f1",
        name="custom_f1",
        compute_mode="dsl",
        code_or_expr="-ts_mean(ret_1d, 5)",
        provider=prov,
        auto_promote_if_passed=True,
        auto_build_dossier=False,
    )
    for sid in ("strat_a", "strat_b"):
        register_declarative_strategy(
            strategy_id=sid,
            name=f"策略 {sid}",
            config=DeclarativeStrategyConfig(
                universe_id="ALL_A",
                combine_config=FactorCombineConfig(
                    factors=[FactorWeightSpec(factor_id="custom_f1", direction=1)],
                    method="equal",
                ),
            ),
        )

    # Seed two backtest runs + equity.parquet + immutable trial ledger row
    days = _make_weekdays(date(2025, 1, 2), 40)
    rng = np.random.default_rng(7)
    now = utc_now_iso()
    conn = get_conn()
    try:
        for rid, sid in (("run_pod_a", "strat_a"), ("run_pod_b", "strat_b")):
            rdir = qcfg.runs_dir / rid
            rdir.mkdir(parents=True, exist_ok=True)
            rets = rng.normal(0.001, 0.01, size=len(days))
            nav = np.cumprod(1.0 + rets)
            pl.DataFrame(
                {
                    "trade_day": days,
                    "nav": nav.tolist(),
                    "daily_return": rets.tolist(),
                    "benchmark_return": (rets * 0.5).tolist(),
                }
            ).write_parquet(rdir / "equity.parquet")
            conn.execute(
                """
                INSERT INTO quant_backtest_run_v1 (
                    run_id, strategy_id, strategy_version, engine_type, universe_id,
                    benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                    status, kpi_json, lake_run_rel_dir, created_at, finished_at
                ) VALUES (?, ?, 'v1', 'event_astock', 'ALL_A', '000300.XSHG', ?, ?, ?, 'short_sample_prototype', 'succeeded', '{}', ?, ?, ?)
                """,
                (rid, sid, days[0], days[-1], len(days), f"runs/{rid}", now, now),
            )
        conn.execute(
            """
            INSERT INTO quant_trial_ledger_v1 (
                trial_id, strategy_family_id, run_id, trial_kind, params_hash,
                sharpe_annual, trading_days, sample_adequacy, meta_json, created_at
            ) VALUES ('trial_keep_me', 'strat_a', 'run_pod_a', 'backtest', 'abc123', 1.2, 40, 'short_sample_prototype', '{}', ?)
            """,
            (now,),
        )
        conn.commit()
    finally:
        conn.close()

    # 1. Compose Multi-Pod -> MUST auto-register mp_<multipod_id> in quant_strategy_v1!
    mp = compose_multipod_portfolio(
        MultiPodConfig(
            name="黄金双轨测试组合",
            run_ids=["run_pod_a", "run_pod_b"],
            allocation_method="risk_parity",
            rebalance_mode="causal_monthly",
            cov_lookback_days=25,
        )
    )
    mp_id = mp["multipod_id"]
    mp_sid = mp["strategy_id"]
    assert mp_sid == f"mp_{mp_id}"

    strats = {s["strategy_id"]: s for s in list_strategies()}
    assert mp_sid in strats
    assert strats[mp_sid]["strategy_kind"] == "multi_pod"
    assert strats[mp_sid]["multipod_summary"]["multipod_id"] == mp_id

    # Idempotent backfill helper preserves status
    upd = api_update_strategy_status(
        mp_sid,
        StrategyStatusUpdateRequest(status="validated", curated_note="样本内外稳健，收入成熟精选"),
    )
    assert upd["status"] == "validated"
    assert upd["source_metadata"]["curated_note"] == "样本内外稳健，收入成熟精选"
    sync_all_multipods_to_strategy_registry()
    detail = get_strategy_detail(mp_sid)
    assert detail is not None and detail["status"] == "validated"

    # 2. Paper trading portfolio occupancy guard blocks deleting strat_a (409)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_paper_portfolio_v1 (
                portfolio_id, name, strategy_id, strategy_version, status, created_at, updated_at
            ) VALUES ('pp_active_1', '实盘模拟1号', 'strat_a', 'v1', 'active', ?, ?)
            """,
            (now, now),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(StrategyDeleteBlockedError) as exc_pp:
        delete_strategy("strat_a", config=qcfg)
    assert exc_pp.value.reason_code == "occupied_by_paper_portfolio"
    with pytest.raises(HTTPException) as exc_http_s:
        api_delete_strategy("strat_a")
    assert exc_http_s.value.status_code == 409

    # Archive paper portfolio -> strat_a can now be deleted; run cache removed; trial ledger INTACT!
    conn = get_conn()
    try:
        conn.execute("UPDATE quant_paper_portfolio_v1 SET status = 'archived' WHERE portfolio_id = 'pp_active_1'")
        conn.commit()
    finally:
        conn.close()

    del_a = delete_strategy("strat_a", config=qcfg)
    assert del_a["deleted"] is True
    assert del_a["removed_backtest_runs"] == 1
    assert not (qcfg.runs_dir / "run_pod_a").exists()
    conn = get_conn()
    try:
        trials = conn.execute("SELECT COUNT(*) FROM quant_trial_ledger_v1 WHERE trial_id = 'trial_keep_me'").fetchone()[0]
        assert trials == 1  # Immutable trial ledger untouched!
    finally:
        conn.close()

    # 3. Deleting Multi-Pod via API removes BOTH quant_multipod_v1 and synced quant_strategy_v1
    del_mp = api_delete_multipod(mp_id)
    assert del_mp["deleted"] is True
    assert del_mp["strategy_id"] == mp_sid
    assert mp_id not in {p["multipod_id"] for p in list_multipods()}
    assert get_strategy_detail(mp_sid) is None


@pytest.mark.core
def test_lifecycle_routes_and_schema_conservation() -> None:
    app = create_app()
    v2_routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v2")]
    sealed = [r for r in v2_routes if "research-lab" in getattr(r, "path", "")]
    assert len(quant_api.router.routes) == 98
    assert len(v2_routes) == 392
    assert len(sealed) == 0

    schema_path = Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS\s+([a-zA-Z0-9_]+)", schema_path.read_text(encoding="utf-8"))
    assert len(tables) == 89
