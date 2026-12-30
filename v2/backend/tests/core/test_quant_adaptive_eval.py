"""Core unit tests for Wave 1 Packages AE1 & AE2 (Adaptive Objective Evaluation & Regime Archive).

Covers:
1. 9 canonical main-cycle regimes (R01-R09, non-overlapping) + 3 stress windows (S01-S03)
   and read-only QDC index fingerprint computation (+ ADR-02 None degradation when absent).
2. Custom regime & built-in study note atomic JSON persistence in isolated quant_lake,
   built-in date-modification guard (422) & built-in deletion guard (409).
3. Same-period benchmark_comparison (drawdown_ratio, sharpe_delta, calmar_delta, positive_year_ratio)
   and flat benchmark_nav=1.0 read-only backfill.
4. Dual-era slices (modern_era_2019_plus, guojiutiao_era_2024_plus, mandatory full_period_stress)
   and cross-era divergence detection.
5. Historical regime grading + scenario_portrait (proven_regime_badges, fail_regime_badges,
   5-tier thermometer strengths, suggested_role, era_divergence_note).
6. Curated portfolio complementarity radar (high_diversifier vs redundant_overlap, 20% blend deltas).
7. Reverse strategy leaderboard (rank_strategies_on_regime) sorting & deduplication.
8. Legacy backtest detail read-only enrichment (ensure_adaptive_eval_on_detail) & strategy_role/study_note.
9. Route & schema guards: quant_studio = 102, active /api/v2 = 397, sealed = 0, core tables = 89, llm_calls = 0.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api import quant_studio as quant_api
from app.db.connection import get_conn, init_db
from app.main import create_app
from app.quant_studio.adaptive_eval import (
    build_scenario_portrait,
    compute_benchmark_comparison,
    compute_era_slices,
    compute_historical_regime_scores,
    compute_portfolio_complementarity,
    ensure_adaptive_eval_on_detail,
)
from app.quant_studio.config import QuantStudioConfig, utc_now_iso
from app.quant_studio.regime_archive import (
    BUILTIN_REGIMES,
    clear_regime_archive_caches,
    compute_regime_fingerprint,
    delete_custom_regime,
    list_regime_archive,
    rank_strategies_on_regime,
    upsert_custom_regime_or_note,
)
from app.quant_studio.strategy_registry import update_strategy_status


def _make_weekdays(start: date, end: date) -> list[str]:
    out: list[str] = []
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def _setup_isolated_ae_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    with_qdc_index: bool = True,
) -> tuple[Path, QuantStudioConfig, list[str]]:
    clear_regime_archive_caches()
    db_path = tmp_path / "ae_isolated_app.sqlite"
    qdc_dir = tmp_path / "qdc_data"
    lake_dir = tmp_path / "quant_lake"
    (lake_dir / "runs").mkdir(parents=True, exist_ok=True)
    qdc_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SERENDIPITY_DB_PATH", str(db_path))
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    monkeypatch.setenv("SERENDIPITY_QUANT_LAKE_ROOT", str(lake_dir))
    monkeypatch.setenv("SERENDIPITY_QDC_DATA_ROOT", str(qdc_dir))
    monkeypatch.setenv("SERENDIPITY_MARKET_DB", str(tmp_path / "missing_market.sqlite"))
    init_db()

    days = _make_weekdays(date(2017, 1, 3), date(2026, 12, 25))

    if with_qdc_index:
        idx_dir = qdc_dir / "cn_index_1d" / "full"
        idx_dir.mkdir(parents=True, exist_ok=True)
        rng = np.random.default_rng(20261229)
        rows: list[dict[str, Any]] = []
        symbols = [
            ("000300.XSHG", 3300.0, 0.0001),
            ("000905.XSHG", 6200.0, 0.00012),
            ("000852.XSHG", 8000.0, 0.00015),
            ("399006.XSHE", 1900.0, 0.00018),
        ]
        for sym, base_px, drift in symbols:
            px = base_px
            for td in days:
                # Shape recognizable bear in 2018 and bull in 2019-2020 & 2024.09-2025
                if "2018-01-29" <= td <= "2019-01-03":
                    r = -0.0016 + float(rng.normal(0.0, 0.008))
                elif "2024-01-02" <= td <= "2024-02-05" and sym == "000852.XSHG":
                    r = -0.011 + float(rng.normal(0.0, 0.005))
                elif "2024-09-24" <= td <= "2024-10-08":
                    r = 0.042 + float(rng.normal(0.0, 0.006))
                elif "2019-01-04" <= td <= "2021-02-18":
                    r = 0.0012 + float(rng.normal(0.0, 0.009))
                else:
                    r = drift + float(rng.normal(0.0, 0.009))
                px = max(100.0, px * (1.0 + r))
                dt_utc = datetime.fromisoformat(td).replace(tzinfo=timezone.utc)
                ts_ms = int((dt_utc - timedelta(hours=8)).timestamp() * 1000)
                rows.append(
                    {
                        "ts": ts_ms,
                        "symbol": sym,
                        "open": px,
                        "high": px * 1.01,
                        "low": px * 0.99,
                        "close": px,
                        "volume": 1e8,
                        "amount": 2.5e11 if sym == "000300.XSHG" else 1.2e11,
                        "source": "synthetic",
                    }
                )
        pl.DataFrame(rows).write_parquet(idx_dir / "synthetic_2017_2026.parquet")

    cfg = QuantStudioConfig(
        qdc_root=qdc_dir,
        quant_lake_root=lake_dir,
        market_db_path=None,
        app_db_path=db_path,
    )
    return db_path, cfg, days


def _build_equity_df(
    days: list[str],
    strat_daily_ret: np.ndarray,
    bench_daily_ret: np.ndarray,
    *,
    flat_benchmark: bool = False,
) -> pl.DataFrame:
    nav = np.cumprod(1.0 + strat_daily_ret)
    bnav = np.ones_like(nav) if flat_benchmark else np.cumprod(1.0 + bench_daily_ret)
    bret = np.zeros_like(bench_daily_ret) if flat_benchmark else bench_daily_ret
    return pl.DataFrame(
        {
            "trade_day": days,
            "equity": nav * 1_000_000.0,
            "cash": np.full_like(nav, 50_000.0),
            "nav": nav,
            "benchmark_nav": bnav,
            "daily_return": strat_daily_ret,
            "benchmark_return": bret,
            "turnover": np.full_like(nav, 0.05),
        }
    )


def _insert_strategy_and_run(
    cfg: QuantStudioConfig,
    *,
    strategy_id: str,
    name: str,
    status: str,
    run_id: str,
    eq_df: pl.DataFrame,
    strategy_kind: str = "declarative",
    engine_type: str = "event_astock",
    benchmark_code: str = "000300.XSHG",
    strategy_role: str | None = None,
) -> None:
    rel_dir = f"runs/{run_id}"
    run_dir = cfg.quant_lake_root / rel_dir
    run_dir.mkdir(parents=True, exist_ok=True)
    eq_df.write_parquet(run_dir / "equity.parquet")

    now = utc_now_iso()
    meta = {"strategy_role": strategy_role} if strategy_role else {}
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_strategy_v1 (
                strategy_id, name, strategy_kind, active_version, status,
                description, source_metadata_json, created_at, updated_at
            ) VALUES (?, ?, ?, 'v1', ?, '', ?, ?, ?)
            """,
            (strategy_id, name, strategy_kind, status, json.dumps(meta), now, now),
        )
        conn.execute(
            """
            INSERT INTO quant_backtest_run_v1 (
                run_id, strategy_id, strategy_version, engine_type, universe_id,
                benchmark_code, start_date, end_date, trading_days, sample_adequacy,
                status, kpi_json, lake_run_rel_dir, created_at, finished_at
            ) VALUES (?, ?, 'v1', ?, 'ALL_A', ?, ?, ?, ?, 'sufficient', 'succeeded', '{}', ?, ?, ?)
            """,
            (
                run_id,
                strategy_id,
                engine_type,
                benchmark_code,
                str(eq_df["trade_day"][0]),
                str(eq_df["trade_day"][-1]),
                int(eq_df.height),
                rel_dir,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


@pytest.mark.core
def test_ae1_canonical_regimes_fingerprints_and_custom_crud(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, cfg, _ = _setup_isolated_ae_env(tmp_path, monkeypatch, with_qdc_index=True)

    # 1. Verify 9 non-overlapping main cycles + 3 stress windows
    main_cycles = [r for r in BUILTIN_REGIMES if r["kind"] == "main_cycle"]
    stress_windows = [r for r in BUILTIN_REGIMES if r["kind"] == "stress_window"]
    assert len(main_cycles) == 9
    assert len(stress_windows) == 3
    for i in range(len(main_cycles) - 1):
        assert main_cycles[i]["end_date"] < main_cycles[i + 1]["start_date"]

    # 2. List archive with QDC fingerprints
    arch = list_regime_archive(quant_config=cfg, include_fingerprints=True)
    assert arch["built_in_count"] == 12
    assert arch["main_cycle_count"] == 9
    assert arch["stress_window_count"] == 3
    assert arch["writes_performed"] is False
    assert arch["llm_calls"] == 0

    r02 = next(x for x in arch["items"] if x["regime_id"] == "R02_2018_tradewar_bear")
    assert r02["fingerprint"]["data_source"] == "qdc_parquet"
    assert r02["fingerprint"]["ret_300"] is not None
    assert r02["fingerprint"]["ret_300"] < -0.10
    assert r02["fingerprint"]["hs300_avg_daily_amount_yuan"] is not None

    # 3. Built-in note update works, but built-in date modification raises ValueError (API 422)
    res_note = upsert_custom_regime_or_note(
        regime_id="R02_2018_tradewar_bear",
        user_note="2018熊市测试防盾核心基准",
        quant_config=cfg,
    )
    assert res_note["action"] == "note_updated"
    assert res_note["regime"]["user_note"] == "2018熊市测试防盾核心基准"

    with pytest.raises(ValueError, match="cannot be modified"):
        upsert_custom_regime_or_note(
            regime_id="R02_2018_tradewar_bear",
            start_date="2018-02-01",
            quant_config=cfg,
        )

    # 4. Built-in deletion blocked (ValueError -> API HTTP 409)
    with pytest.raises(ValueError, match="cannot be deleted"):
        delete_custom_regime("R02_2018_tradewar_bear", quant_config=cfg)
    with pytest.raises(HTTPException) as exc_409:
        quant_api.api_delete_custom_regime("R02_2018_tradewar_bear")
    assert exc_409.value.status_code == 409

    # 5. Custom regime CRUD persisted atomically in quant_lake/regime_archive_user.json
    created = upsert_custom_regime_or_note(
        name="2025 AI 算力主升浪",
        start_date="2025-01-02",
        end_date="2025-06-30",
        macro_policy_summary="国产算力资本开支加速",
        style_tags=["AI算力", "成长"],
        user_note="重点观察高弹性策略表现",
        quant_config=cfg,
    )
    assert created["action"] == "custom_created"
    cid = created["regime"]["regime_id"]
    assert (cfg.quant_lake_root / "regime_archive_user.json").is_file()

    arch2 = list_regime_archive(quant_config=cfg, include_fingerprints=False)
    assert arch2["custom_count"] == 1
    assert any(x["regime_id"] == cid and x["user_note"] == "重点观察高弹性策略表现" for x in arch2["items"])

    deleted = delete_custom_regime(cid, quant_config=cfg)
    assert deleted["deleted"] is True
    arch3 = list_regime_archive(quant_config=cfg, include_fingerprints=False)
    assert arch3["custom_count"] == 0


@pytest.mark.core
def test_ae1_fingerprint_degrades_to_none_when_qdc_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, cfg, _ = _setup_isolated_ae_env(tmp_path, monkeypatch, with_qdc_index=False)
    fp = compute_regime_fingerprint("2018-01-29", "2019-01-03", quant_config=cfg)
    assert fp["data_source"] == "unavailable"
    assert fp["ret_300"] is None
    assert fp["small_minus_large"] is None
    assert fp["hs300_volatility_annual"] is None


@pytest.mark.core
def test_ae2_benchmark_comparison_era_divergence_portrait_and_complementarity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, cfg, days = _setup_isolated_ae_env(tmp_path, monkeypatch, with_qdc_index=True)
    n = len(days)
    rng = np.random.default_rng(77)

    # Benchmark: -30% bear in 2018, steady moderate drift afterwards
    bench_ret = np.array(
        [-0.0018 if "2018-01-29" <= d <= "2019-01-03" else 0.0002 for d in days],
        dtype=np.float64,
    ) + rng.normal(0.0, 0.007, size=n)

    # Strategy A (Satellite with pre-2019 drawdown divergence):
    # suffers -40% in 2018, then strongly outperforms in 2019+
    strat_sat_ret = np.array(
        [
            -0.0025 if "2018-01-29" <= d <= "2019-01-03"
            else (0.0012 if d >= "2019-01-01" else 0.0002)
            for d in days
        ],
        dtype=np.float64,
    ) + rng.normal(0.0, 0.006, size=n)

    # Strategy B (Core Flagship Multi-Pod): steady low-drawdown alpha across all 10 years
    strat_core_ret = np.array(
        [0.0005 if "2018-01-29" <= d <= "2019-01-03" else 0.0008 for d in days],
        dtype=np.float64,
    ) + rng.normal(0.0, 0.004, size=n)

    # Strategy C (Uncorrelated Diversifier): orthogonal noise + positive drift
    rng_orth = np.random.default_rng(999)
    strat_div_ret = 0.0007 + rng_orth.normal(0.0, 0.005, size=n)

    eq_sat_flat = _build_equity_df(days, strat_sat_ret, bench_ret, flat_benchmark=True)
    eq_core = _build_equity_df(days, strat_core_ret, bench_ret, flat_benchmark=False)
    eq_div = _build_equity_df(days, strat_div_ret, bench_ret, flat_benchmark=False)

    _insert_strategy_and_run(
        cfg,
        strategy_id="mp_flagship_core",
        name="黄金双轨旗舰",
        status="production_paper",
        run_id="bt_mp_flagship",
        eq_df=eq_core,
        strategy_kind="multi_pod",
        strategy_role="core",
    )
    _insert_strategy_and_run(
        cfg,
        strategy_id="strat_sat_smallcap",
        name="现代窗小盘卫星",
        status="testing",
        run_id="bt_evt_sat",
        eq_df=eq_sat_flat,
        strategy_role="satellite",
    )
    _insert_strategy_and_run(
        cfg,
        strategy_id="strat_div_alpha",
        name="低相关稀缺增厚腿",
        status="testing",
        run_id="bt_evt_div",
        eq_df=eq_div,
    )

    # 1. Benchmark comparison auto-backfills flat benchmark_nav=1.0 strictly read-only
    bc_sat = compute_benchmark_comparison(eq_sat_flat, quant_config=cfg)
    assert bc_sat["has_real_benchmark"] is True
    assert bc_sat["benchmark_max_drawdown"] is not None
    assert bc_sat["drawdown_ratio"] is not None
    assert bc_sat["sharpe_delta"] is not None
    assert bc_sat["positive_year_ratio"] is not None

    # 2. Historical regime scores + era slices + divergence portrait
    hrs_sat = compute_historical_regime_scores(eq_sat_flat, quant_config=cfg)
    assert len(hrs_sat) == 12
    es_sat = compute_era_slices(
        eq_sat_flat, historical_regime_scores=hrs_sat, quant_config=cfg
    )
    assert es_sat["modern_era_2019_plus"] is not None
    assert es_sat["guojiutiao_era_2024_plus"] is not None
    assert es_sat["full_period_stress"]["pre_2019_max_drawdown"] is not None
    assert es_sat["full_period_stress"]["pre_2019_max_drawdown"] < -0.28

    portrait_sat = build_scenario_portrait(
        historical_regime_scores=hrs_sat,
        regime_breakdown=[
            {
                "regime_label": "主升环境",
                "trading_days": 200,
                "strategy_annual_return": 0.28,
                "excess_annual_return": 0.14,
            },
            {
                "regime_label": "退潮环境",
                "trading_days": 120,
                "strategy_annual_return": -0.18,
                "excess_annual_return": -0.11,
            },
        ],
        era_slices=es_sat,
        benchmark_comparison=bc_sat,
    )
    assert portrait_sat["suggested_role"] == "satellite"
    assert portrait_sat["era_divergence_note"] is not None
    assert "2019年前" in portrait_sat["era_divergence_note"]
    assert len(portrait_sat["proven_regime_badges"]) >= 1
    assert "主升环境" in portrait_sat["best_regimes"]
    assert "退潮环境" in portrait_sat["weak_regimes"]

    # 3. Curated portfolio complementarity radar
    comp_div = compute_portfolio_complementarity(
        eq_div,
        current_run_id="bt_evt_div",
        current_strategy_id="strat_div_alpha",
        quant_config=cfg,
    )
    assert comp_div["writes_performed"] is False
    assert comp_div["llm_calls"] == 0
    assert comp_div["flagship_strategy_id"] == "mp_flagship_core"
    assert comp_div["max_correlation"] is not None and comp_div["max_correlation"] < 0.35
    assert comp_div["marginal_sharpe_delta"] is not None and comp_div["marginal_sharpe_delta"] > 0.0
    assert comp_div["verdict"] in ("high_diversifier", "moderate_complement")

    # 3b. Flagship Multi-Pod inspecting itself against its own child pods -> flagship_self (never redundant_overlap)
    _insert_strategy_and_run(
        cfg,
        strategy_id="strat_child_leg",
        name="旗舰子腿",
        status="validated",
        run_id="bt_child_leg",
        eq_df=eq_core,
        strategy_kind="declarative",
    )
    comp_self = compute_portfolio_complementarity(
        eq_core,
        current_run_id="bt_mp_flagship",
        current_strategy_id="mp_flagship_core",
        current_pod_run_ids=["bt_child_leg"],
        quant_config=cfg,
    )
    assert comp_self["verdict"] == "flagship_self"
    assert "旗舰基准" in comp_self["verdict_label"]
    assert len(comp_self["peers"]) >= 1

    # 4. Reverse strategy leaderboard on R02 (2018 bear): core flagship beats satellite
    lb = rank_strategies_on_regime("R02_2018_tradewar_bear", sort_by="sharpe", quant_config=cfg)
    assert lb["writes_performed"] is False
    assert lb["llm_calls"] == 0
    assert lb["count"] == 4
    ids_ordered = [x["strategy_id"] for x in lb["items"]]
    assert ids_ordered.index("mp_flagship_core") < ids_ordered.index("strat_sat_smallcap")

    # 5. Legacy backtest detail enrichment & strategy_role/study_note update
    detail_out = ensure_adaptive_eval_on_detail(
        {"run_id": "bt_evt_sat", "strategy_id": "strat_sat_smallcap", "benchmark_code": "000300.XSHG", "kpis": {}},
        eq_sat_flat,
        quant_config=cfg,
    )
    assert "benchmark_comparison" in detail_out["kpis"]
    assert "historical_regime_scores" in detail_out["kpis"]
    assert "era_slices" in detail_out["kpis"]
    assert "scenario_portrait" in detail_out["kpis"]
    assert "portfolio_complementarity" in detail_out["kpis"]

    upd = update_strategy_status(
        "strat_sat_smallcap",
        status="validated",
        strategy_role="satellite",
        study_note="2019+现代窗卫星主力",
    )
    assert upd["source_metadata"]["strategy_role"] == "satellite"
    assert upd["source_metadata"]["study_note"] == "2019+现代窗卫星主力"


@pytest.mark.core
def test_ae2_route_count_and_zero_ddl_guards() -> None:
    app = create_app()
    v2_routes = [r.path for r in app.routes if hasattr(r, "path") and r.path.startswith("/api/v2")]
    sealed = [p for p in v2_routes if "/research-lab/" in p or "/research-team/" in p]
    assert len(quant_api.router.routes) == 102
    assert len(v2_routes) == 397
    assert len(sealed) == 0

    schema_path = Path(__file__).resolve().parents[3] / "db" / "schema_app_core.sql"
    ddl = schema_path.read_text(encoding="utf-8")
    tables = re.findall(r"(?i)CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z0-9_]+)", ddl)
    assert len(tables) == 89
