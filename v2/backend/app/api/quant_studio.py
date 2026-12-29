"""Quant Studio Q1 REST API router (/api/v2/quant/*).

Strictly zero external market fetches, zero paid LLM calls, zero writes to QDCData or qdc_market.sqlite.
"""
from __future__ import annotations

import json
from typing import Any, Literal
import uuid

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.backtests.basket_resolver import _collect_domain_stock_codes, resolve_backtest_basket
from app.db.connection import get_conn
from app.quant_studio.config import (
    BROAD_INDEX_SPECS,
    get_quant_config,
    normalize_instrument_id,
    utc_now_iso,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dsl_engine import DslSyntaxError, list_dsl_operators
from app.quant_studio.factor_catalog_qdc import (
    LITE_BARRA_STYLE_SPECS,
    index_qdc_native_catalog,
)
from app.quant_studio.factor_evaluator import (
    DEFAULT_COST_BPS,
    DEFAULT_HORIZONS,
    compute_factor_correlation_matrix,
    evaluate_single_factor,
)
from app.quant_studio.factor_diagnostic import (
    run_factor_tournament,
    run_single_factor_diagnostic,
)
from app.quant_studio.factor_dossier import (
    batch_refresh_factor_dossiers,
    update_factor_usage_role,
)
from app.quant_studio.factor_registry import (
    FactorDeleteBlockedError,
    delete_factor,
    dry_run_factor,
    get_factor_detail,
    list_factors,
    promote_factor_status,
    register_factor,
    seed_builtin_lite_barra_factors,
    seed_classic_prebuilt_factors,
)
from app.quant_studio.factor_orthogonality import check_factor_orthogonality
from app.quant_studio.microstructure_builder import (
    build_microstructure_year,
    list_microstructure_features,
    register_microstructure_factors,
)
from app.quant_studio.pit_builder import build_all_available_pit_panels
from app.quant_studio.preprocessing import (
    PreprocessConfig,
    delete_preprocess_template,
    list_preprocess_templates,
    save_preprocess_template,
)
from app.quant_studio.python_runner import (
    FactorExecutionError,
    FactorExecutionMemoryError,
    FactorExecutionTimeoutError,
    FactorSecurityError,
)
from app.quant_studio.attribution_barra import compute_run_barra_attribution
from app.quant_studio.attribution_brinson import compute_run_brinson_attribution
from app.quant_studio.backtest_event import run_event_backtest
from app.quant_studio.backtest_vectorized import BacktestRunConfig, run_vectorized_backtest
from app.quant_studio.black_litterman import BlViewSpec, solve_black_litterman
from app.quant_studio.capacity_analyzer import compute_run_capacity_curve
from app.quant_studio.declarative_strategy import DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, combine_factors
from app.quant_studio.optimizer_cvxpy import MvoConstraints, solve_mvo_cvxpy
from app.quant_studio.optimizer_hrp import solve_hrp, solve_risk_parity
from app.quant_studio.overfit_basic import get_trial_ledger_summary
from app.quant_studio.overfit_cpcv import compute_run_cpcv_analysis
from app.quant_studio.paper_trading import (
    advance_paper_portfolio_eod,
    deploy_paper_portfolio,
    get_paper_portfolio_detail,
    list_paper_portfolios,
)
from app.quant_studio.param_sweep import ParamSweepConfig, run_2d_param_sweep
from app.quant_studio.risk_model_lite_barra import (
    estimate_ledoit_wolf_cov,
    estimate_lite_barra_risk_model,
    load_lite_barra_risk_model,
)
from app.quant_studio.serendipity_factors import (
    list_serendipity_builtin_factors,
    list_serendipity_templates,
    register_serendipity_builtin_factors,
)
from app.quant_studio.strategy_registry import (
    StrategyDeleteBlockedError,
    delete_strategy,
    get_strategy_detail,
    list_strategies,
    load_declarative_strategy,
    query_lineage_dag,
    register_declarative_strategy,
    register_python_sdk_strategy,
    update_strategy_status,
)
from app.quant_studio.strategy_sdk import (
    LookAheadViolationError,
    StrategySecurityError,
    run_python_sdk_backtest,
)
from app.quant_studio.stress_test import compute_run_stress_test
from app.quant_studio.subjective_bridge import (
    get_stock_quant_reference,
    get_workspace_quant_summary,
)
from app.quant_studio.dl_trainer import DlTrainConfig, train_dl_model
from app.quant_studio.dl_worker import get_gpu_device_status
from app.quant_studio.event_strategy import EventStrategyConfig, run_event_driven_backtest
from app.quant_studio.event_study import EventStudyConfig, run_event_study
from app.quant_studio.execution_multi_asset import (
    FuturesHedgeRequest,
    MultiAssetBacktestRequest,
    apply_futures_hedge_to_equity_run,
    run_multi_asset_rotation_backtest,
)
from app.quant_studio.gp_miner import (
    GpMineConfig,
    list_gp_jobs,
    review_gp_candidate,
    run_gp_factor_mining,
)
from app.quant_studio.intraday_aggregator import (
    IntradayAggregateRequest,
    list_intraday_catalog,
    run_intraday_aggregation,
)
from app.quant_studio.ml_splitter import DataLeakageError
from app.quant_studio.ml_tabular import (
    MlTabularTrainConfig,
    list_ml_models,
    train_tabular_ml_model,
)
from app.quant_studio.multi_pod import (
    MultiPodConfig,
    compose_multipod_portfolio,
    delete_multipod,
    list_multipods,
    run_multipod_backtest,
)
from app.quant_studio.options_iv_timing import compute_options_iv_timing
from app.quant_studio.walk_forward import WalkForwardConfig, run_walk_forward
from app.quant_studio.copilot_gateway import (
    CopilotPermissionError,
    CopilotTransportError,
    get_copilot_status,
    list_copilot_runs,
)
from app.quant_studio.paper_to_factor import (
    PaperToFactorRequest,
    compile_paper_to_factor,
)
from app.quant_studio.copilot_postmortem import (
    CopilotPostmortemRequest,
    run_copilot_postmortem,
)
from app.quant_studio.copilot_bl_views import (
    CopilotBlViewsDraftRequest,
    draft_bl_views_from_frozen_intelligence,
)
from app.quant_studio.copilot_factor_dossier import (
    CopilotFactorDossierMemoRequest,
    generate_factor_dossier_memos,
)
from app.quant_studio.copilot_strategy_architect import (
    CopilotStrategyArchitectRequest,
    architect_strategy_from_goal,
)
from app.quant_studio.alpha_evolve import (
    AlphaEvolveAdoptRequest,
    AlphaEvolveAdoptionError,
    AlphaEvolveLimitError,
    AlphaEvolveSessionCreateRequest,
    AlphaEvolveStepRequest,
    adopt_evolve_candidate,
    create_evolve_session,
    list_evolve_sessions,
    step_evolve_round,
)
from app.quant_studio.nlp_alpha_factors import (
    NlpAlphaBuildRequest,
    build_nlp_alpha_factors,
    list_nlp_alpha_catalog,
)
from app.quant_studio.regime_hmm import HmmFitRequest, fit_causal_regime_hmm
from app.quant_studio.dfl_portfolio import DflTrainConfig, train_dfl_portfolio

router = APIRouter(prefix="/quant", tags=["quant-studio"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------

class PitRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    years: list[int] | None = None
    overwrite: bool = True


class UniverseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    universe_id: str | None = None
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    source_type: Literal["builtin_index", "eastmoney_board", "domain", "research_event", "custom_list"] = "custom_list"
    symbols: list[str] = Field(default_factory=list)
    board_code: str | None = None
    domain_id: str | None = None
    theme_id: str | None = None
    min_exposure_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    entry_date: str | None = None
    source_ref: dict[str, Any] = Field(default_factory=dict)


class FactorDryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    compute_mode: Literal["qdc_native", "dsl", "python_code", "external_parquet", "serendipity_template"]
    code_or_expr: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    start_date: str | None = None
    end_date: str | None = None
    run_audit: bool = True
    timeout_seconds: float = Field(default=60.0, gt=0.5, le=300.0)


class FactorRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=256)
    compute_mode: Literal["qdc_native", "dsl", "python_code", "external_parquet", "serendipity_template"]
    code_or_expr: str = ""
    category: str = "custom"
    input_freq: str = "1d"
    asset_scope: str = "cn_stock"
    output_granularity: Literal["cross_sectional", "sector", "market_timing"] = "cross_sectional"
    source_kind: Literal["paid_vendor", "academic_paper", "broker_report", "qdc_native", "in_house"] = "in_house"
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    hypothesis: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    direction: int = 1
    start_date: str | None = None
    end_date: str | None = None
    timeout_seconds: float = Field(default=60.0, gt=0.5, le=300.0)
    auto_promote_if_passed: bool = False
    auto_build_dossier: bool = True


class FactorPromoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal["draft", "testing", "validated", "production_paper", "deprecated"]
    version: str | None = None


class StrategyStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["draft", "testing", "validated", "production_paper", "deprecated"]
    curated_note: str | None = Field(default=None, max_length=300)
    strategy_role: Literal["core", "satellite", "hedge", "observe", ""] | None = None
    study_note: str | None = Field(default=None, max_length=1000)


class RegimeUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    regime_id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=80)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    macro_policy_summary: str | None = Field(default=None, max_length=600)
    style_tags: list[str] | None = Field(default=None, max_length=8)
    user_note: str | None = Field(default=None, max_length=2000)
    market_tone: Literal["bull", "bear", "sideways", "stress"] | None = None


class FactorRoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usage_role: Literal["ranking_alpha", "screening_filter", "risk_style", "thematic_overlay"]
    note: str = Field(default="", max_length=500)


class FactorDossierRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_ids: list[str] | None = Field(default=None, max_length=100)
    include_orthogonality: bool = True
    force: bool = False
    ortho_max_sample_days: int = Field(default=40, ge=5, le=250)


class PreprocessTemplateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: str | None = None
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""
    config: PreprocessConfig = Field(default_factory=PreprocessConfig)
    is_default: bool = False


class SingleFactorEvalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_id: str = Field(..., min_length=1)
    factor_version: str | None = None
    template_id: str | None = None
    preprocess_config: PreprocessConfig | None = None
    start_date: str | None = None
    end_date: str | None = None
    primary_horizon: int = Field(default=1, ge=1, le=120)
    horizons: list[int] = Field(default_factory=lambda: list(DEFAULT_HORIZONS))
    n_quantiles: int = Field(default=5, ge=2, le=10)
    cost_bps_list: list[float] = Field(default_factory=lambda: list(DEFAULT_COST_BPS))
    persist_run: bool = True


class CorrelationMatrixRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_ids: list[str] = Field(..., min_length=2, max_length=30)
    start_date: str | None = None
    end_date: str | None = None
    max_sample_days: int = Field(default=60, ge=5, le=500)


class SingleFactorDiagnosticRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_id: str = Field(..., min_length=1)
    factor_version: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    auto_peak_horizon: bool = True
    primary_horizon: int = Field(default=5, ge=1, le=120)
    horizons: list[int] = Field(default_factory=lambda: list(DEFAULT_HORIZONS))
    include_orthogonality: bool = True
    ortho_max_sample_days: int = Field(default=40, ge=5, le=250)


class FactorTournamentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factor_ids: list[str] | None = Field(default=None, max_length=30)
    universe_id: str = Field(default="ALL_A", min_length=1, max_length=60)
    neutralize: bool = True
    auto_peak_horizon: bool = True
    primary_horizon: int = Field(default=5, ge=1, le=120)
    horizons: list[int] = Field(default_factory=lambda: list(DEFAULT_HORIZONS))
    start_date: str | None = None
    end_date: str | None = None
    corr_max_sample_days: int = Field(default=60, ge=5, le=250)


# ---------------------------------------------------------------------------
# PIT Status, Refresh & Market Environment Thermometer
# ---------------------------------------------------------------------------

@router.get("/pit/status")
def get_pit_status() -> dict[str, Any]:
    prov = QdcDuckDbPanelProvider()
    return prov.get_status()


@router.post("/pit/refresh")
def refresh_pit_panels(payload: PitRefreshRequest) -> dict[str, Any]:
    try:
        cfg = get_quant_config()
        results = build_all_available_pit_panels(
            config=cfg,
            years=payload.years,
            overwrite=payload.overwrite,
        )
        return {"status": "ok", "built_years": results}
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/market-regime")
def get_market_regime(
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    prov = QdcDuckDbPanelProvider()
    try:
        df = prov.get_market_regime_series(start_date=start_date, end_date=end_date)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "count": df.height,
        "series": df.to_dicts(),
    }


# ---------------------------------------------------------------------------
# Universes CRUD & Main-Site Import
# ---------------------------------------------------------------------------

@router.get("/universes")
def list_universes() -> dict[str, Any]:
    builtins: list[dict[str, Any]] = [
        {
            "universe_id": "ALL_A",
            "name": "全 A 股（剔除 B 股与 .NQ）",
            "source_type": "builtin_index",
            "is_builtin": True,
            "index_cons_mode": "all_a_shares",
        }
    ]
    for code, (alias, zh_name, _wcol) in BROAD_INDEX_SPECS.items():
        builtins.append(
            {
                "universe_id": alias,
                "name": f"{zh_name} ({code})",
                "index_code": code,
                "source_type": "builtin_index",
                "is_builtin": True,
                "index_cons_mode": "month_end_ffill",
            }
        )

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM quant_universe_v1 ORDER BY updated_at DESC"
        ).fetchall()
        customs = []
        for r in rows:
            item = dict(r)
            item["source_ref"] = json.loads(item.pop("source_ref_json", "{}") or "{}")
            item["symbols"] = json.loads(item.pop("symbols_json", "[]") or "[]")
            item["is_builtin"] = False
            customs.append(item)
    finally:
        conn.close()
    return {"builtins": builtins, "customs": customs}


@router.post("/universes")
def create_or_import_universe(payload: UniverseCreateRequest) -> dict[str, Any]:
    resolved_symbols: list[str] = []
    source_ref = dict(payload.source_ref)

    if payload.source_type == "eastmoney_board" and payload.board_code:
        try:
            basket = resolve_backtest_basket(
                source_type="eastmoney_board",
                board_code=payload.board_code,
                entry_date=payload.entry_date,
                exclude_st=False,
                max_symbols=500,
            )
            raw_syms = [
                m.get("instrument_id") or m.get("stock_code")
                for m in (basket.get("selected_items") or [])
            ]
            resolved_symbols = sorted(
                {n for s in raw_syms if (n := normalize_instrument_id(s)) is not None}
            )
            source_ref.setdefault("board_code", payload.board_code)
            source_ref["effective_date"] = basket.get("entry_date")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Eastmoney board import failed: {exc}") from exc
    elif payload.source_type == "domain" and payload.domain_id:
        try:
            codes6 = _collect_domain_stock_codes(
                payload.domain_id,
                theme_id=payload.theme_id,
                min_exposure_weight=payload.min_exposure_weight,
            )
            resolved_symbols = sorted(
                {n for c in codes6 if (n := normalize_instrument_id(c)) is not None}
            )
            source_ref.setdefault("domain_id", payload.domain_id)
            if payload.theme_id:
                source_ref.setdefault("theme_id", payload.theme_id)
            if payload.min_exposure_weight is not None:
                source_ref["min_exposure_weight"] = float(payload.min_exposure_weight)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Domain import failed: {exc}") from exc
    else:
        resolved_symbols = sorted(
            {n for s in payload.symbols if (n := normalize_instrument_id(s)) is not None}
        )

    if not resolved_symbols:
        raise HTTPException(status_code=422, detail="No valid A-share symbols resolved for universe")

    uid = (payload.universe_id or f"univ_{uuid.uuid4().hex[:12]}").strip()
    now = utc_now_iso()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_universe_v1 (
                universe_id, name, description, source_type, source_ref_json,
                symbols_json, symbol_count, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(universe_id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                source_type = excluded.source_type,
                source_ref_json = excluded.source_ref_json,
                symbols_json = excluded.symbols_json,
                symbol_count = excluded.symbol_count,
                updated_at = excluded.updated_at
            """,
            (
                uid,
                payload.name.strip(),
                payload.description.strip(),
                payload.source_type,
                json.dumps(source_ref, ensure_ascii=False),
                json.dumps(resolved_symbols, ensure_ascii=False),
                len(resolved_symbols),
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "universe_id": uid,
        "name": payload.name.strip(),
        "source_type": payload.source_type,
        "source_ref": source_ref,
        "symbols": resolved_symbols,
        "symbol_count": len(resolved_symbols),
        "updated_at": now,
    }


@router.delete("/universes/{universe_id}")
def delete_universe(universe_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM quant_universe_v1 WHERE universe_id = ?", (universe_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Universe not found: {universe_id}")
        return {"deleted": True, "universe_id": universe_id}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Factors CRUD, Catalogs, Dry-Run, Registration & Promotion
# ---------------------------------------------------------------------------

@router.get("/factors")
def api_list_factors(
    category: str | None = None,
    source_kind: str | None = None,
    status: str | None = None,
    compute_mode: str | None = None,
    usage_role: str | None = None,
) -> dict[str, Any]:
    items = list_factors(
        category=category,
        source_kind=source_kind,
        status=status,
        compute_mode=compute_mode,
        usage_role=usage_role,
    )
    return {"count": len(items), "items": items}


@router.get("/factors/catalog/qdc")
def api_qdc_native_catalog(
    sku: str | None = None,
    category: str | None = None,
    q: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    cfg = get_quant_config()
    entries = index_qdc_native_catalog(cfg)
    if sku:
        entries = [e for e in entries if e["sku"] == sku]
    if category:
        entries = [e for e in entries if e["category"] == category]
    if q:
        ql = q.strip().lower()
        entries = [
            e for e in entries if ql in e["name"].lower() or ql in e["column"].lower() or ql in e["sku"].lower()
        ]
    total = len(entries)
    return {
        "total": total,
        "lite_barra_styles": LITE_BARRA_STYLE_SPECS,
        "items": entries[offset : offset + limit],
    }


@router.get("/factors/dsl/operators")
def api_dsl_operators() -> dict[str, Any]:
    ops = list_dsl_operators()
    return {"count": len(ops), "operators": ops}


@router.get("/factors/templates/serendipity")
def api_serendipity_templates() -> dict[str, Any]:
    items = list_serendipity_templates()
    return {"count": len(items), "templates": items}


# ---------------------------------------------------------------------------
# Package O1: 5 Serendipity Out-of-the-Box PIT Builtin Factors (0 LLM)
# Must be registered BEFORE /factors/{factor_id} to avoid path-param shadowing.
# ---------------------------------------------------------------------------


class SerendipityBuiltinRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor_ids: list[str] | None = Field(default=None, max_length=10)
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    auto_promote_if_passed: bool = True


@router.get("/factors/serendipity-builtin")
def api_list_serendipity_builtin_factors() -> dict[str, Any]:
    return list_serendipity_builtin_factors()


@router.post("/factors/serendipity-builtin/register")
def api_register_serendipity_builtin_factors(
    payload: SerendipityBuiltinRegisterRequest | None = None,
) -> dict[str, Any]:
    req = payload or SerendipityBuiltinRegisterRequest()
    try:
        return register_serendipity_builtin_factors(
            factor_ids=req.factor_ids,
            start_date=req.start_date,
            end_date=req.end_date,
            auto_promote_if_passed=req.auto_promote_if_passed,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/factors/seed-lite-barra")
def api_seed_lite_barra(
    scope: Literal["style", "classic", "all"] = Query(default="style"),
) -> dict[str, Any]:
    prov = QdcDuckDbPanelProvider()
    try:
        if scope == "classic":
            return seed_classic_prebuilt_factors(prov, register_in_db=True)
        if scope == "all":
            style_res = seed_builtin_lite_barra_factors(prov, register_in_db=True)
            classic_res = seed_classic_prebuilt_factors(prov, register_in_db=True)
            return {"scope": "all", "style": style_res, "classic": classic_res}
        return seed_builtin_lite_barra_factors(prov, register_in_db=True)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/factors/dry-run")
def api_dry_run_factor(payload: FactorDryRunRequest) -> dict[str, Any]:
    try:
        return dry_run_factor(
            compute_mode=payload.compute_mode,
            code_or_expr=payload.code_or_expr,
            params=payload.params,
            start_date=payload.start_date,
            end_date=payload.end_date,
            run_audit=payload.run_audit,
            timeout_seconds=payload.timeout_seconds,
        )
    except (DslSyntaxError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (FactorSecurityError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FactorExecutionTimeoutError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except (FactorExecutionMemoryError, FactorExecutionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/factors/register")
def api_register_factor(payload: FactorRegisterRequest) -> dict[str, Any]:
    try:
        return register_factor(
            factor_id=payload.factor_id,
            name=payload.name,
            compute_mode=payload.compute_mode,
            code_or_expr=payload.code_or_expr,
            category=payload.category,
            input_freq=payload.input_freq,
            asset_scope=payload.asset_scope,
            output_granularity=payload.output_granularity,
            source_kind=payload.source_kind,
            source_metadata=payload.source_metadata,
            hypothesis=payload.hypothesis,
            params=payload.params,
            direction=payload.direction,
            start_date=payload.start_date,
            end_date=payload.end_date,
            timeout_seconds=payload.timeout_seconds,
            auto_promote_if_passed=payload.auto_promote_if_passed,
            auto_build_dossier=payload.auto_build_dossier,
        )
    except (DslSyntaxError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (FactorSecurityError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FactorExecutionTimeoutError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except (FactorExecutionMemoryError, FactorExecutionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class FactorOrthogonalityCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factor_id: str = Field(..., min_length=1, max_length=128)
    factor_version: str | None = None
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    primary_horizon: int = Field(default=5, ge=1, le=60)
    max_sample_days: int = Field(default=40, ge=5, le=120)
    top_k: int = Field(default=5, ge=1, le=15)
    orthogonalize_top_n: int = Field(default=3, ge=1, le=5)


class MicrostructureBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    year: int = Field(..., ge=2017, le=2030)
    dates: list[str] | None = Field(default=None, max_length=60)
    register_factors: bool = False
    auto_promote_if_passed: bool = True


@router.post("/factors/orthogonality-check")
def api_factor_orthogonality_check(payload: FactorOrthogonalityCheckRequest) -> dict[str, Any]:
    """Package E7: 183-dim cn_factor_daily Spearman scan & Top-3 OLS residual RankIC mirror (0 LLM)."""
    try:
        return check_factor_orthogonality(
            factor_id=payload.factor_id,
            factor_version=payload.factor_version,
            start_date=payload.start_date,
            end_date=payload.end_date,
            primary_horizon=payload.primary_horizon,
            max_sample_days=payload.max_sample_days,
            top_k=payload.top_k,
            orthogonalize_top_n=payload.orthogonalize_top_n,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/microstructure/features")
def api_list_microstructure_features() -> dict[str, Any]:
    """Package E7: Read-only catalog of the 6 distilled high-frequency microstructure features (0 LLM)."""
    return list_microstructure_features()


@router.post("/microstructure/build")
def api_build_microstructure(payload: MicrostructureBuildRequest) -> dict[str, Any]:
    """Package E7: Distill 6 intraday microstructure features into quant_lake/microstructure/YYYY.parquet."""
    try:
        build_res = build_microstructure_year(payload.year, dates=payload.dates)
        reg_res = None
        if payload.register_factors and build_res.get("status") == "succeeded":
            reg_res = register_microstructure_factors(
                auto_promote_if_passed=payload.auto_promote_if_passed,
            )
        return {
            "build": build_res,
            "registration": reg_res,
            "llm_calls": 0,
        }
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/factors/dossiers/refresh")
def api_refresh_factor_dossiers(payload: FactorDossierRefreshRequest | None = None) -> dict[str, Any]:
    """Package QF1: 0-LLM single or batch refresh of persisted factor intake dossiers."""
    req = payload or FactorDossierRefreshRequest()
    try:
        return batch_refresh_factor_dossiers(
            factor_ids=req.factor_ids,
            include_orthogonality=req.include_orthogonality,
            force=req.force,
            ortho_max_sample_days=req.ortho_max_sample_days,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/factors/{factor_id}")
def api_get_factor_detail(factor_id: str) -> dict[str, Any]:
    detail = get_factor_detail(factor_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Factor not found: {factor_id}")
    return detail


@router.post("/factors/{factor_id}/role")
def api_update_factor_role(factor_id: str, payload: FactorRoleUpdateRequest) -> dict[str, Any]:
    """Package QF1: Manual factor usage_role override (protected from automatic refresh overwrite)."""
    try:
        return update_factor_usage_role(factor_id, payload.usage_role, note=payload.note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/factors/{factor_id}/promote")
def api_promote_factor(factor_id: str, payload: FactorPromoteRequest) -> dict[str, Any]:
    try:
        return promote_factor_status(factor_id, payload.target_status, version=payload.version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/factors/{factor_id}")
def api_delete_factor(factor_id: str) -> dict[str, Any]:
    """Physically delete a non-basis, unreferenced factor and its lake cache."""
    try:
        return delete_factor(factor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FactorDeleteBlockedError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "reason_code": exc.reason_code,
                "referencing_strategies": exc.referencing_strategies,
            },
        ) from exc


# ---------------------------------------------------------------------------
# Preprocessing Templates CRUD
# ---------------------------------------------------------------------------

@router.get("/preprocess-templates")
def api_list_preprocess_templates() -> dict[str, Any]:
    items = list_preprocess_templates()
    return {"count": len(items), "items": items}


@router.post("/preprocess-templates")
def api_save_preprocess_template(payload: PreprocessTemplateRequest) -> dict[str, Any]:
    return save_preprocess_template(
        template_id=payload.template_id,
        name=payload.name,
        description=payload.description,
        config=payload.config,
        is_default=payload.is_default,
    )


@router.delete("/preprocess-templates/{template_id}")
def api_delete_preprocess_template(template_id: str) -> dict[str, Any]:
    ok = delete_preprocess_template(template_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Template not found: {template_id}")
    return {"deleted": True, "template_id": template_id}


# ---------------------------------------------------------------------------
# Single-Factor Evaluation & Multi-Factor Correlation Matrix
# ---------------------------------------------------------------------------

@router.post("/evaluations/single-factor")
def api_evaluate_single_factor(payload: SingleFactorEvalRequest) -> dict[str, Any]:
    try:
        return evaluate_single_factor(
            factor_id=payload.factor_id,
            factor_version=payload.factor_version,
            template_id=payload.template_id,
            preprocess_config=payload.preprocess_config,
            start_date=payload.start_date,
            end_date=payload.end_date,
            primary_horizon=payload.primary_horizon,
            horizons=payload.horizons,
            n_quantiles=payload.n_quantiles,
            cost_bps_list=payload.cost_bps_list,
            persist_run=payload.persist_run,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/evaluations/single-factor")
def api_list_single_factor_evals(
    factor_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    conn = get_conn()
    try:
        if factor_id:
            rows = conn.execute(
                """
                SELECT eval_run_id, factor_id, factor_version, universe_id, template_id,
                       start_date, end_date, trading_days, sample_adequacy,
                       ic_mean, rank_ic_mean, rank_icir, nw_t_stat, nw_p_value,
                       monotonicity_score, top_turnover_mean, created_at
                FROM quant_factor_eval_run_v1
                WHERE factor_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (factor_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT eval_run_id, factor_id, factor_version, universe_id, template_id,
                       start_date, end_date, trading_days, sample_adequacy,
                       ic_mean, rank_ic_mean, rank_icir, nw_t_stat, nw_p_value,
                       monotonicity_score, top_turnover_mean, created_at
                FROM quant_factor_eval_run_v1
                ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return {"count": len(rows), "items": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/evaluations/single-factor/{eval_run_id}")
def api_get_single_factor_eval(eval_run_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_factor_eval_run_v1 WHERE eval_run_id = ?",
            (eval_run_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Evaluation run not found: {eval_run_id}")
        item = dict(row)
        item["summary"] = json.loads(item.pop("summary_json", "{}") or "{}")
        return item
    finally:
        conn.close()


@router.post("/evaluations/correlation-matrix")
def api_factor_correlation_matrix(payload: CorrelationMatrixRequest) -> dict[str, Any]:
    try:
        return compute_factor_correlation_matrix(
            payload.factor_ids,
            start_date=payload.start_date,
            end_date=payload.end_date,
            max_sample_days=payload.max_sample_days,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/evaluations/single-factor-diagnostic")
def api_single_factor_diagnostic(payload: SingleFactorDiagnosticRequest) -> dict[str, Any]:
    try:
        return run_single_factor_diagnostic(
            factor_id=payload.factor_id,
            factor_version=payload.factor_version,
            start_date=payload.start_date,
            end_date=payload.end_date,
            auto_peak_horizon=payload.auto_peak_horizon,
            primary_horizon=payload.primary_horizon,
            horizons=payload.horizons,
            include_orthogonality=payload.include_orthogonality,
            ortho_max_sample_days=payload.ortho_max_sample_days,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/evaluations/tournament")
def api_factor_tournament(payload: FactorTournamentRequest) -> dict[str, Any]:
    try:
        return run_factor_tournament(
            factor_ids=payload.factor_ids,
            universe_id=payload.universe_id,
            neutralize=payload.neutralize,
            auto_peak_horizon=payload.auto_peak_horizon,
            primary_horizon=payload.primary_horizon,
            horizons=payload.horizons,
            start_date=payload.start_date,
            end_date=payload.end_date,
            corr_max_sample_days=payload.corr_max_sample_days,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q2A: Multi-Factor Combine, Declarative Strategy Registry & Lineage DAG
# ---------------------------------------------------------------------------

class FactorCombinePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    combine_config: FactorCombineConfig
    start_date: str | None = None
    end_date: str | None = None
    universe_id: str = "ALL_A"
    sample_limit: int = Field(default=50, ge=1, le=500)


class StrategyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy_id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    source_kind: Literal["paid_vendor", "academic_paper", "broker_report", "in_house"] = "in_house"
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    asset_scope: str = "cn_stock"
    status: Literal["draft", "testing", "validated", "production_paper", "deprecated"] = "testing"
    config: DeclarativeStrategyConfig


class StrategyPreviewIntentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    sample_limit: int = Field(default=100, ge=1, le=1000)


@router.post("/factors/combine/preview")
def api_preview_factor_combine(payload: FactorCombinePreviewRequest) -> dict[str, Any]:
    try:
        comp_df, report = combine_factors(
            payload.combine_config,
            start_date=payload.start_date,
            end_date=payload.end_date,
            universe_id=payload.universe_id,
        )
        valid_df = comp_df.filter(comp_df["composite_score"].is_not_null())
        latest_day = str(valid_df["trade_day"].max()) if not valid_df.is_empty() else None
        sample_rows: list[dict[str, Any]] = []
        if latest_day is not None:
            sample_rows = (
                valid_df.filter(valid_df["trade_day"] == latest_day)
                .sort("composite_score", descending=True)
                .head(payload.sample_limit)
                .to_dicts()
            )
        return {
            "report": report,
            "total_rows": comp_df.height,
            "valid_rows": valid_df.height,
            "latest_trade_day": latest_day,
            "top_sample": sample_rows,
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/strategies")
def api_list_strategies(
    status: str | None = Query(default=None),
    strategy_kind: str | None = Query(default=None),
) -> dict[str, Any]:
    items = list_strategies(status=status, strategy_kind=strategy_kind)
    return {"count": len(items), "items": items}


@router.post("/strategies")
def api_register_strategy(payload: StrategyCreateRequest) -> dict[str, Any]:
    try:
        return register_declarative_strategy(
            strategy_id=payload.strategy_id,
            name=payload.name,
            config=payload.config,
            description=payload.description,
            source_kind=payload.source_kind,
            source_metadata=payload.source_metadata,
            asset_scope=payload.asset_scope,
            status=payload.status,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/strategies/{strategy_id}")
def api_get_strategy(strategy_id: str) -> dict[str, Any]:
    detail = get_strategy_detail(strategy_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Strategy not found: {strategy_id}")
    detail["lineage"] = query_lineage_dag(
        "strategy",
        strategy_id,
        version=detail.get("active_version"),
        direction="both",
    )
    return detail


@router.post("/strategies/{strategy_id}/status")
def api_update_strategy_status(
    strategy_id: str,
    payload: StrategyStatusUpdateRequest,
) -> dict[str, Any]:
    """Promote/demote/archive a strategy into curated mature vs experimental groups."""
    try:
        return update_strategy_status(
            strategy_id,
            status=payload.status,
            curated_note=payload.curated_note,
            strategy_role=payload.strategy_role,
            study_note=payload.study_note,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/strategies/{strategy_id}")
def api_delete_strategy(strategy_id: str) -> dict[str, Any]:
    """Physically delete a strategy (and synced multipod if applicable), never touching trial ledger."""
    try:
        return delete_strategy(strategy_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except StrategyDeleteBlockedError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "reason_code": exc.reason_code,
                "blocking_portfolios": exc.blocking_portfolios,
            },
        ) from exc


@router.post("/strategies/{strategy_id}/preview-intents")
def api_preview_strategy_intents(
    strategy_id: str,
    payload: StrategyPreviewIntentsRequest,
) -> dict[str, Any]:
    from app.quant_studio.paper_trading import (
        _generate_etf_rotation_intents,
        _generate_multipod_paper_intents,
    )
    from app.quant_studio.strategy_capabilities import (
        resolve_etf_rotation_params,
        resolve_strategy_capabilities_from_db,
    )

    try:
        detail = get_strategy_detail(strategy_id)
        if detail is None:
            raise KeyError(f"Strategy not found: {strategy_id}")
        caps = resolve_strategy_capabilities_from_db(strategy_id)
        if not caps["can_preview_intents"]:
            reason = caps["unsupported_reasons"].get("preview_intents") or (
                f"策略 {strategy_id}（形态：{caps['mode_label']}）暂不支持信号预览"
            )
            raise ValueError(reason)

        exec_mode = str(caps["execution_mode"])
        if exec_mode == "multi_asset_etf":
            qcfg = get_quant_config()
            prov = QdcDuckDbPanelProvider(qcfg)
            target_day = payload.end_date
            if not target_day:
                all_days = prov.get_trade_days()
                target_day = all_days[-1] if all_days else utc_now_iso()[:10]
            etf_params = resolve_etf_rotation_params(
                strategy_id,
                source_metadata=detail.get("source_metadata"),
            )
            intents = _generate_etf_rotation_intents(
                trade_day=target_day,
                qcfg=qcfg,
                top_k=int(etf_params["top_k"]),
                lookback_days=int(etf_params["lookback_days"]),
                symbols=etf_params["symbols"],
                reason_prefix=f"etf_rot:{strategy_id}",
            )
            return {
                "summary": {
                    "strategy_id": strategy_id,
                    "execution_mode": "multi_asset_etf",
                    "trade_day": target_day,
                    "total_intents": len(intents),
                    "top_k": int(etf_params["top_k"]),
                    "lookback_days": int(etf_params["lookback_days"]),
                    "universe_id": etf_params["universe_id"],
                },
                "sample_intents": [it.model_dump() for it in intents[: payload.sample_limit]],
                "capabilities": caps,
            }

        if exec_mode == "multi_pod":
            qcfg = get_quant_config()
            prov = QdcDuckDbPanelProvider(qcfg)
            target_day = payload.end_date
            if not target_day:
                all_days = prov.get_trade_days()
                target_day = all_days[-1] if all_days else utc_now_iso()[:10]
            intents, alloc_meta = _generate_multipod_paper_intents(
                strategy_id=strategy_id,
                trade_day=target_day,
                current_nav=1.0,
                peak_nav=1.0,
                prov=prov,
                qcfg=qcfg,
            )
            return {
                "summary": {
                    "strategy_id": strategy_id,
                    "execution_mode": "multi_pod",
                    "trade_day": target_day,
                    "total_intents": len(intents),
                    **alloc_meta,
                },
                "sample_intents": [it.model_dump() for it in intents[: payload.sample_limit]],
                "capabilities": caps,
                "degraded_warnings": list(alloc_meta.get("degraded_warnings") or []),
            }

        strat = load_declarative_strategy(strategy_id, version=payload.version)
        intents, summary = strat.generate_all_intents(
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return {
            "summary": summary,
            "sample_intents": [it.model_dump() for it in intents[-payload.sample_limit:]],
            "capabilities": caps,
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/lineage/{kind}/{entity_id}")
def api_query_lineage(
    kind: str,
    entity_id: str,
    version: str | None = Query(default=None),
    direction: Literal["upstream", "downstream", "both"] = Query(default="both"),
    max_depth: int = Query(default=5, ge=1, le=12),
) -> dict[str, Any]:
    return query_lineage_dag(
        kind,
        entity_id,
        version=version,
        direction=direction,
        max_depth=max_depth,
    )


# ---------------------------------------------------------------------------
# Package Q2B: Vectorized + Event-Driven A-Share Dual Backtest Engines
# ---------------------------------------------------------------------------

def _load_run_meta_and_dir(run_id: str) -> tuple[dict[str, Any], Any]:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_backtest_run_v1 WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail=f"Backtest run not found: {run_id}")
        item = dict(row)
        item["kpis"] = json.loads(item.pop("kpi_json", "{}") or "{}")
    finally:
        conn.close()
    qcfg = get_quant_config()
    rel = item.get("lake_run_rel_dir") or f"runs/{run_id}"
    run_dir = qcfg.quant_lake_root / rel
    return item, run_dir


@router.post("/backtests/run")
def api_run_backtest(payload: BacktestRunConfig) -> dict[str, Any]:
    from app.quant_studio.strategy_capabilities import (
        resolve_etf_rotation_params,
        resolve_strategy_capabilities_from_db,
    )

    try:
        caps = resolve_strategy_capabilities_from_db(
            payload.strategy_id,
            universe_id=payload.universe_id,
        )
        exec_mode = str(caps["execution_mode"])

        if exec_mode == "multi_pod":
            res = run_multipod_backtest(payload)
        elif exec_mode == "multi_asset_etf":
            etf_params = resolve_etf_rotation_params(payload.strategy_id)
            ma_req = MultiAssetBacktestRequest(
                asset_class=etf_params["asset_class"],
                top_k=int(etf_params["top_k"]),
                lookback_days=int(etf_params["lookback_days"]),
                rebalance_interval=int(etf_params["rebalance_interval"]),
                initial_capital=float(payload.initial_capital),
                start_date=payload.start_date,
                end_date=payload.end_date,
                symbols=etf_params["symbols"],
                persist_as_pod=True,
            )
            res = run_multi_asset_rotation_backtest(
                ma_req,
                benchmark_code=payload.benchmark_code,
                strategy_id_override=payload.strategy_id,
                universe_id_override=payload.universe_id or etf_params["universe_id"],
                oos_split_date=payload.oos_split_date,
                risk_free_rate=float(payload.risk_free_rate),
            )
        elif not caps["can_run_backtest"]:
            reason = caps["unsupported_reasons"].get("run_backtest") or (
                f"策略 {payload.strategy_id}（形态：{caps['mode_label']}）暂不支持经统一回测入口直接运行"
            )
            raise ValueError(reason)
        elif payload.engine_type == "event_astock":
            res = run_event_backtest(payload)
        else:
            res = run_vectorized_backtest(payload)

        kpis_out = res.get("kpis") or {}
        degraded = list(res.get("degraded_warnings") or kpis_out.get("degraded_warnings") or [])
        return {
            "run_id": res["run_id"],
            "engine_type": res["engine_type"],
            "strategy_id": res["strategy_id"],
            "strategy_version": res["strategy_version"],
            "universe_id": res["universe_id"],
            "benchmark_code": res["benchmark_code"],
            "kpis": kpis_out,
            "equity_curve": res["equity_curve"],
            "capabilities": caps,
            "degraded_warnings": degraded,
        }
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/backtests")
def api_list_backtests(
    strategy_id: str | None = Query(default=None),
    engine_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db

    conn = get_conn()
    try:
        where: list[str] = []
        args: list[Any] = []
        if strategy_id:
            where.append("strategy_id = ?")
            args.append(strategy_id)
        if engine_type:
            where.append("engine_type = ?")
            args.append(engine_type)
        wsql = ("WHERE " + " AND ".join(where)) if where else ""
        rows = conn.execute(
            f"SELECT * FROM quant_backtest_run_v1 {wsql} ORDER BY created_at DESC LIMIT ?",
            [*args, limit],
        ).fetchall()
        caps_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
        items = []
        for r in rows:
            d = dict(r)
            kpis = json.loads(d.pop("kpi_json", "{}") or "{}")
            d["kpis"] = kpis
            sid = str(d.get("strategy_id") or "")
            uid = str(d.get("universe_id") or "")
            ptt = str(kpis.get("pod_track_type") or "")
            ck = (sid, uid, ptt)
            if ck not in caps_cache:
                caps_cache[ck] = resolve_strategy_capabilities_from_db(
                    sid,
                    universe_id=uid or None,
                    kpis=kpis,
                    engine_type=str(d.get("engine_type") or "") or None,
                    conn=conn,
                )
            d["capabilities"] = caps_cache[ck]
            items.append(d)
        return {"count": len(items), "items": items}
    finally:
        conn.close()


@router.get("/backtests/{run_id}")
def api_get_backtest_detail(run_id: str) -> dict[str, Any]:
    import polars as pl
    from app.quant_studio.adaptive_eval import ensure_adaptive_eval_on_detail
    from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db

    meta, run_dir = _load_run_meta_and_dir(run_id)
    eq_path = run_dir / "equity.parquet"
    eq_df = pl.read_parquet(eq_path) if eq_path.is_file() else None
    meta["equity_curve"] = eq_df.to_dicts() if eq_df is not None else []
    if eq_df is not None:
        meta = ensure_adaptive_eval_on_detail(meta, eq_df)
    meta["capabilities"] = resolve_strategy_capabilities_from_db(
        str(meta.get("strategy_id") or ""),
        universe_id=str(meta.get("universe_id") or "") or None,
        kpis=meta.get("kpis") if isinstance(meta.get("kpis"), dict) else None,
        engine_type=str(meta.get("engine_type") or "") or None,
    )
    return meta


@router.get("/backtests/{run_id}/trades")
def api_get_backtest_trades(
    run_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=1000),
    side: str | None = Query(default=None),
) -> dict[str, Any]:
    import polars as pl

    _, run_dir = _load_run_meta_and_dir(run_id)
    p = run_dir / "trades.parquet"
    if not p.is_file():
        return {"run_id": run_id, "total": 0, "items": []}
    df = pl.read_parquet(p)
    if side:
        df = df.filter(pl.col("side") == side)
    total = df.height
    items = df.slice(offset, limit).to_dicts()
    return {"run_id": run_id, "total": total, "offset": offset, "limit": limit, "items": items}


@router.get("/backtests/{run_id}/blocked-orders")
def api_get_backtest_blocked_orders(
    run_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=1000),
    reason: str | None = Query(default=None),
) -> dict[str, Any]:
    import polars as pl

    _, run_dir = _load_run_meta_and_dir(run_id)
    p = run_dir / "blocked_orders.parquet"
    if not p.is_file():
        return {"run_id": run_id, "total": 0, "items": [], "reason_counts": {}}
    df = pl.read_parquet(p)
    reason_counts = (
        {str(r["block_reason"]): int(r["len"]) for r in df.group_by("block_reason").len().to_dicts()}
        if not df.is_empty()
        else {}
    )
    if reason:
        df = df.filter(pl.col("block_reason") == reason)
    total = df.height
    items = df.slice(offset, limit).to_dicts()
    return {
        "run_id": run_id,
        "total": total,
        "offset": offset,
        "limit": limit,
        "reason_counts": reason_counts,
        "items": items,
    }


@router.get("/backtests/{run_id}/positions")
def api_get_backtest_positions(
    run_id: str,
    trade_day: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=2000),
) -> dict[str, Any]:
    import polars as pl

    _, run_dir = _load_run_meta_and_dir(run_id)
    p = run_dir / "positions.parquet"
    if not p.is_file():
        return {"run_id": run_id, "trade_day": trade_day, "total": 0, "items": []}
    df = pl.read_parquet(p)
    if df.is_empty():
        return {"run_id": run_id, "trade_day": trade_day, "total": 0, "items": []}
    target_day = trade_day or str(df["trade_day"].max())
    sub = df.filter(pl.col("trade_day") == target_day).sort("weight", descending=True)
    return {
        "run_id": run_id,
        "trade_day": target_day,
        "total": sub.height,
        "items": sub.head(limit).to_dicts(),
    }


# ---------------------------------------------------------------------------
# Package Q2C: Trial Counter / DSR, Brinson Attribution & Capacity Curve
# ---------------------------------------------------------------------------

@router.get("/trials/{strategy_family_id}")
def api_get_trial_ledger(
    strategy_family_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    run_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return get_trial_ledger_summary(strategy_family_id, limit=limit, run_id=run_id)


@router.get("/backtests/{run_id}/brinson")
def api_get_backtest_brinson(run_id: str) -> dict[str, Any]:
    from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db

    meta, _ = _load_run_meta_and_dir(run_id)
    caps = resolve_strategy_capabilities_from_db(
        str(meta.get("strategy_id") or ""),
        universe_id=str(meta.get("universe_id") or "") or None,
        kpis=meta.get("kpis") if isinstance(meta.get("kpis"), dict) else None,
        engine_type=str(meta.get("engine_type") or "") or None,
    )
    if not caps["can_stock_attribution"]:
        raise HTTPException(
            status_code=422,
            detail=caps["unsupported_reasons"].get("stock_attribution")
            or f"该策略形态（{caps['mode_label']}）不含个股持仓，不适用 Brinson 行业归因",
        )
    try:
        return compute_run_brinson_attribution(
            run_id,
            benchmark_code=str(meta.get("benchmark_code") or "000300.XSHG"),
            start_date=meta.get("start_date"),
            end_date=meta.get("end_date"),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/backtests/{run_id}/capacity")
def api_get_backtest_capacity(run_id: str) -> dict[str, Any]:
    from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db

    meta, _ = _load_run_meta_and_dir(run_id)
    caps = resolve_strategy_capabilities_from_db(
        str(meta.get("strategy_id") or ""),
        universe_id=str(meta.get("universe_id") or "") or None,
        kpis=meta.get("kpis") if isinstance(meta.get("kpis"), dict) else None,
        engine_type=str(meta.get("engine_type") or "") or None,
    )
    if not caps["can_stock_attribution"]:
        raise HTTPException(
            status_code=422,
            detail=caps["unsupported_reasons"].get("stock_attribution")
            or f"该策略形态（{caps['mode_label']}）不含个股持仓，不适用单股容量测算",
        )
    kpis = meta.get("kpis") or {}
    ann_ret = float(kpis.get("annual_return") or 0.0)
    ann_exc = float(kpis.get("annual_excess_return") or 0.0)
    bench_ann = ann_ret - ann_exc
    try:
        return compute_run_capacity_curve(
            run_id,
            gross_annual_return=ann_ret,
            benchmark_annual_return=bench_ann,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q3A: Lite-Barra Risk Model, CVXPY MVO, HRP/Risk-Parity & Black-Litterman
# ---------------------------------------------------------------------------

class LiteBarraRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str = Field(default="lite_barra_default", min_length=1, max_length=64)
    start_date: str | None = None
    end_date: str | None = None
    half_life_factor: float = Field(default=63.0, gt=2.0, le=500.0)
    half_life_specific: float = Field(default=42.0, gt=2.0, le=500.0)
    nw_lags: int = Field(default=2, ge=0, le=10)


class PortfolioOptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["mvo_cvxpy", "hrp", "risk_parity"] = Field(default="mvo_cvxpy")
    instruments: list[str] = Field(..., min_length=2, max_length=500)
    alpha: list[float] | None = None
    w_bench: list[float] | None = None
    w_prev: list[float] | None = None
    industry_labels: list[str] | None = None
    start_date: str | None = None
    end_date: str | None = None
    constraints: MvoConstraints = Field(default_factory=MvoConstraints)


class BlackLittermanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruments: list[str] = Field(..., min_length=2, max_length=300)
    market_weights: list[float] | None = None
    prior_returns: list[float] | None = None
    views: list[BlViewSpec] = Field(default_factory=list)
    risk_aversion: float = Field(default=2.5, gt=0.0, le=20.0)
    tau: float = Field(default=0.05, gt=0.0, le=1.0)
    start_date: str | None = None
    end_date: str | None = None
    constraints: MvoConstraints | None = None


def _estimate_cov_for_instruments(
    instruments: list[str],
    start_date: str | None = None,
    end_date: str | None = None,
) -> Any:
    import numpy as np

    prov = QdcDuckDbPanelProvider()
    panel = prov.get_panel(
        start_date=start_date,
        end_date=end_date,
        instruments=instruments,
        columns=["trade_day", "instrument_id", "ret_1d"],
    )
    if panel.is_empty():
        return np.eye(len(instruments), dtype=np.float64) * 0.09
    piv = panel.pivot(values="ret_1d", index="trade_day", on="instrument_id").sort("trade_day")
    cols = []
    for inst in instruments:
        if inst in piv.columns:
            cols.append(piv[inst].to_numpy().astype(np.float64))
        else:
            cols.append(np.zeros(piv.height, dtype=np.float64))
    mat = np.column_stack(cols)
    if mat.shape[0] < 5:
        return np.eye(len(instruments), dtype=np.float64) * 0.09
    return estimate_ledoit_wolf_cov(mat, annualize=True)["covariance"]


@router.post("/risk-models/lite-barra/refresh")
def api_refresh_lite_barra(payload: LiteBarraRefreshRequest) -> dict[str, Any]:
    try:
        res = estimate_lite_barra_risk_model(
            start_date=payload.start_date,
            end_date=payload.end_date,
            half_life_factor=payload.half_life_factor,
            half_life_specific=payload.half_life_specific,
            nw_lags=payload.nw_lags,
            model_id=payload.model_id,
            persist=True,
        )
        return {"status": "ok", "meta": res["meta"]}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/risk-models/lite-barra")
def api_get_lite_barra(model_id: str = Query(default="lite_barra_default")) -> dict[str, Any]:
    try:
        res = load_lite_barra_risk_model(model_id=model_id)
        return {
            "meta": res["meta"],
            "factor_count": len(res["factor_names"]),
            "factor_names": res["factor_names"],
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/optimize/portfolio")
def api_optimize_portfolio(payload: PortfolioOptimizeRequest) -> dict[str, Any]:
    import numpy as np

    norm_insts = [normalize_instrument_id(x) or x for x in payload.instruments]
    cov = _estimate_cov_for_instruments(norm_insts, payload.start_date, payload.end_date)
    if payload.method == "hrp":
        return solve_hrp(instruments=norm_insts, cov=cov, target_gross=payload.constraints.target_gross)
    if payload.method == "risk_parity":
        return solve_risk_parity(instruments=norm_insts, cov=cov, target_gross=payload.constraints.target_gross)

    alpha = (
        np.asarray(payload.alpha, dtype=np.float64)
        if payload.alpha is not None
        else np.zeros(len(norm_insts), dtype=np.float64)
    )
    wb = np.asarray(payload.w_bench, dtype=np.float64) if payload.w_bench is not None else None
    wp = np.asarray(payload.w_prev, dtype=np.float64) if payload.w_prev is not None else None
    return solve_mvo_cvxpy(
        instruments=norm_insts,
        alpha=alpha,
        cov=cov,
        constraints=payload.constraints,
        w_bench=wb,
        w_prev=wp,
        industry_labels=payload.industry_labels,
    )


@router.post("/optimize/black-litterman")
def api_optimize_black_litterman(payload: BlackLittermanRequest) -> dict[str, Any]:
    import numpy as np

    norm_insts = [normalize_instrument_id(x) or x for x in payload.instruments]
    cov = _estimate_cov_for_instruments(norm_insts, payload.start_date, payload.end_date)
    w_mkt = np.asarray(payload.market_weights, dtype=np.float64) if payload.market_weights is not None else None
    prior = np.asarray(payload.prior_returns, dtype=np.float64) if payload.prior_returns is not None else None
    return solve_black_litterman(
        instruments=norm_insts,
        cov=cov,
        market_weights=w_mkt,
        prior_returns=prior,
        views=payload.views,
        risk_aversion=payload.risk_aversion,
        tau=payload.tau,
        constraints=payload.constraints,
    )


# ---------------------------------------------------------------------------
# Package Q3B: Python Event-Driven SDK, 2D Parameter Sweep & Walk-Forward
# ---------------------------------------------------------------------------

class PythonSdkDryRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy_id: str = Field(default="sdk_dry_run", min_length=1, max_length=120)
    code: str = Field(..., min_length=10)
    params: dict[str, Any] = Field(default_factory=dict)
    universe_id: str = Field(default="HS300")
    benchmark_code: str = Field(default="000300.XSHG")
    start_date: str | None = None
    end_date: str | None = None
    initial_capital: float = Field(default=1_000_000.0, gt=1000.0)
    timeout_seconds: float = Field(default=60.0, gt=1.0, le=180.0)


class PythonSdkRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strategy_id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=200)
    code: str = Field(..., min_length=10)
    params: dict[str, Any] = Field(default_factory=dict)
    universe_id: str = Field(default="HS300")
    description: str = ""
    source_kind: Literal["paid_vendor", "academic_paper", "broker_report", "in_house"] = "in_house"
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    status: Literal["draft", "testing", "validated", "production_paper", "deprecated"] = "testing"


@router.post("/strategies/python-sdk/dry-run")
def api_python_sdk_dry_run(payload: PythonSdkDryRunRequest) -> dict[str, Any]:
    try:
        res = run_python_sdk_backtest(
            strategy_id=payload.strategy_id,
            code=payload.code,
            params=payload.params,
            universe_id=payload.universe_id,
            benchmark_code=payload.benchmark_code,
            start_date=payload.start_date,
            end_date=payload.end_date,
            initial_capital=payload.initial_capital,
            persist=False,
            write_db=False,
            timeout_seconds=payload.timeout_seconds,
        )
        return {
            "run_id": res["run_id"],
            "code_sha256": res["code_sha256"],
            "sdk_elapsed_seconds": res["sdk_elapsed_seconds"],
            "kpis": res["kpis"],
            "equity_curve": res["equity_curve"],
        }
    except (StrategySecurityError, LookAheadViolationError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (FactorExecutionTimeoutError, FactorExecutionMemoryError, FactorExecutionError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/strategies/python-sdk/register")
def api_python_sdk_register(payload: PythonSdkRegisterRequest) -> dict[str, Any]:
    try:
        return register_python_sdk_strategy(
            strategy_id=payload.strategy_id,
            name=payload.name,
            code=payload.code,
            params=payload.params,
            universe_id=payload.universe_id,
            description=payload.description,
            source_kind=payload.source_kind,
            source_metadata=payload.source_metadata,
            status=payload.status,
        )
    except StrategySecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/backtests/param-sweep")
def api_run_param_sweep(payload: ParamSweepConfig) -> dict[str, Any]:
    try:
        return run_2d_param_sweep(payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/backtests/walk-forward")
def api_run_walk_forward(payload: WalkForwardConfig) -> dict[str, Any]:
    try:
        return run_walk_forward(payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q3C: Lite-Barra Attribution, CPCV/PBO/Bootstrap & Stress Testing
# ---------------------------------------------------------------------------

class CpcvRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_ids: list[str] = Field(..., min_length=1, max_length=20)
    n_groups: int = Field(default=6, ge=3, le=12)
    k_test_groups: int = Field(default=2, ge=1, le=6)
    purge_days: int = Field(default=2, ge=0, le=20)
    embargo_days: int = Field(default=2, ge=0, le=20)


@router.get("/backtests/{run_id}/barra-attribution")
def api_get_backtest_barra_attribution(run_id: str) -> dict[str, Any]:
    from app.quant_studio.strategy_capabilities import resolve_strategy_capabilities_from_db

    meta, _ = _load_run_meta_and_dir(run_id)
    caps = resolve_strategy_capabilities_from_db(
        str(meta.get("strategy_id") or ""),
        universe_id=str(meta.get("universe_id") or "") or None,
        kpis=meta.get("kpis") if isinstance(meta.get("kpis"), dict) else None,
        engine_type=str(meta.get("engine_type") or "") or None,
    )
    if not caps["can_stock_attribution"]:
        raise HTTPException(
            status_code=422,
            detail=caps["unsupported_reasons"].get("stock_attribution")
            or f"该策略形态（{caps['mode_label']}）不含个股持仓，不适用 Lite-Barra 单股风格归因",
        )
    try:
        return compute_run_barra_attribution(
            run_id,
            benchmark_code=str(meta.get("benchmark_code") or "000300.XSHG"),
            start_date=meta.get("start_date"),
            end_date=meta.get("end_date"),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/overfit/cpcv")
def api_run_cpcv(payload: CpcvRequest) -> dict[str, Any]:
    try:
        return compute_run_cpcv_analysis(
            payload.run_ids,
            n_groups=payload.n_groups,
            k_test_groups=payload.k_test_groups,
            purge_days=payload.purge_days,
            embargo_days=payload.embargo_days,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/backtests/{run_id}/stress-test")
def api_get_backtest_stress_test(run_id: str) -> dict[str, Any]:
    _load_run_meta_and_dir(run_id)
    try:
        return compute_run_stress_test(run_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q3D: Manual EOD Paper Trading & ADR-05 Subjective Read-Only Bridge
# ---------------------------------------------------------------------------

class PaperPortfolioCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=200)
    strategy_id: str = Field(..., min_length=1, max_length=120)
    strategy_version: str | None = None
    initial_capital: float = Field(default=1_000_000.0, gt=1000.0)
    benchmark_code: str = Field(default="000300.XSHG")
    execution_price_mode: Literal["next_open", "vwap", "close"] = Field(default="next_open")
    universe_id: str | None = None


class PaperAdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trade_day: str | None = None


@router.get("/paper/portfolios")
def api_list_paper_portfolios(status: str | None = Query(default=None)) -> dict[str, Any]:
    items = list_paper_portfolios(status=status)
    return {"count": len(items), "items": items}


@router.post("/paper/portfolios")
def api_create_paper_portfolio(payload: PaperPortfolioCreateRequest) -> dict[str, Any]:
    try:
        return deploy_paper_portfolio(
            name=payload.name,
            strategy_id=payload.strategy_id,
            strategy_version=payload.strategy_version,
            initial_capital=payload.initial_capital,
            benchmark_code=payload.benchmark_code,
            execution_price_mode=payload.execution_price_mode,
            universe_id=payload.universe_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/paper/portfolios/{portfolio_id}")
def api_get_paper_portfolio(portfolio_id: str) -> dict[str, Any]:
    detail = get_paper_portfolio_detail(portfolio_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Paper portfolio not found: {portfolio_id}")
    return detail


@router.post("/paper/portfolios/{portfolio_id}/advance")
def api_advance_paper_portfolio(
    portfolio_id: str,
    payload: PaperAdvanceRequest | None = None,
) -> dict[str, Any]:
    try:
        td = payload.trade_day if payload is not None else None
        return advance_paper_portfolio_eod(portfolio_id, trade_day=td)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/subjective-bridge/stock/{symbol}")
def api_subjective_bridge_stock(symbol: str) -> dict[str, Any]:
    return get_stock_quant_reference(symbol)


@router.get("/subjective-bridge/workspace")
def api_subjective_bridge_workspace() -> dict[str, Any]:
    return get_workspace_quant_summary()


# ---------------------------------------------------------------------------
# Package Q4A: Anti-Leakage Rolling Tabular ML & SHAP Drift
# ---------------------------------------------------------------------------

@router.get("/ml/models")
def api_list_ml_models(status: str | None = Query(default=None)) -> dict[str, Any]:
    items = list_ml_models()
    if status:
        items = [m for m in items if m.get("status") == status]
    return {"count": len(items), "items": items}


@router.post("/ml/train-tabular")
def api_train_tabular_ml(payload: MlTabularTrainConfig) -> dict[str, Any]:
    try:
        res = train_tabular_ml_model(payload)
        return {k: v for k, v in res.items() if k != "pred_df"}
    except DataLeakageError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q4B: CUDA Deep Learning Track (MLP / GRU / Transformer / GAT)
# ---------------------------------------------------------------------------

@router.get("/ml/gpu-status")
def api_ml_gpu_status() -> dict[str, Any]:
    return get_gpu_device_status()


@router.post("/ml/train-dl")
def api_train_dl_model(payload: DlTrainConfig) -> dict[str, Any]:
    try:
        return train_dl_model(payload)
    except DataLeakageError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q4C: Constrained GP Factor Mining & Multi-Pod Composition
# ---------------------------------------------------------------------------

class GpReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_id: str = Field(..., min_length=1, max_length=80)
    action: Literal["adopt", "discard"]
    factor_name: str | None = None


@router.post("/gp/mine")
def api_gp_mine(payload: GpMineConfig) -> dict[str, Any]:
    try:
        return run_gp_factor_mining(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/gp/jobs")
def api_list_gp_jobs(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
    items = list_gp_jobs(limit=limit)
    return {"count": len(items), "items": items}


@router.post("/gp/jobs/{job_id}/review")
def api_review_gp_candidate(job_id: str, payload: GpReviewRequest) -> dict[str, Any]:
    try:
        return review_gp_candidate(
            job_id=job_id,
            candidate_id=payload.candidate_id,
            action=payload.action,
            factor_name=payload.factor_name,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/multipod/compose")
def api_compose_multipod(payload: MultiPodConfig) -> dict[str, Any]:
    try:
        return compose_multipod_portfolio(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/multipod")
def api_list_multipods(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
    items = list_multipods(limit=limit)
    return {"count": len(items), "items": items}


@router.delete("/multipod/{multipod_id}")
def api_delete_multipod(multipod_id: str) -> dict[str, Any]:
    """Delete a saved Multi-Pod portfolio and its synced strategy registry entry."""
    try:
        return delete_multipod(multipod_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except StrategyDeleteBlockedError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc),
                "reason_code": exc.reason_code,
                "blocking_portfolios": exc.blocking_portfolios,
            },
        ) from exc


# ---------------------------------------------------------------------------
# Package Q5A: Intraday 1m/5m/Tick Streaming Microstructure Aggregator
# ---------------------------------------------------------------------------

@router.get("/intraday/catalog")
def api_intraday_catalog() -> dict[str, Any]:
    return list_intraday_catalog()


@router.post("/intraday/aggregate")
def api_intraday_aggregate(payload: IntradayAggregateRequest) -> dict[str, Any]:
    try:
        return run_intraday_aggregation(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q5B: Event Study (CAR) & Event-Driven Strategy Backtest
# ---------------------------------------------------------------------------

@router.post("/event-study/run")
def api_run_event_study(payload: EventStudyConfig) -> dict[str, Any]:
    try:
        return run_event_study(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/event-strategy/backtest")
def api_run_event_strategy(payload: EventStrategyConfig) -> dict[str, Any]:
    try:
        return run_event_driven_backtest(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q5C: Multi-Asset (ETF / CB / Index Futures Hedge) & Options IV Timing
# ---------------------------------------------------------------------------

@router.post("/multi-asset/backtest")
def api_multi_asset_backtest(payload: MultiAssetBacktestRequest) -> dict[str, Any]:
    try:
        return run_multi_asset_rotation_backtest(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/multi-asset/futures-hedge")
def api_futures_hedge(payload: FuturesHedgeRequest) -> dict[str, Any]:
    try:
        return apply_futures_hedge_to_equity_run(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/options/iv-timing")
def api_options_iv_timing(
    source: Literal["index", "etf"] = Query(default="index"),
    variety: str | None = Query(default=None),
    lookback_days: int = Query(default=60, ge=10, le=250),
) -> dict[str, Any]:
    try:
        return compute_options_iv_timing(source=source, variety=variety, lookback_days=lookback_days)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q6A: Controlled Quant AI Copilot Gateway & Paper-to-Factor Compiler
# ---------------------------------------------------------------------------

@router.get("/copilot/status")
def api_copilot_status() -> dict[str, Any]:
    return get_copilot_status()


@router.get("/copilot/runs")
def api_copilot_runs(
    limit: int = Query(default=50, ge=1, le=200),
    task_type: Literal[
        "paper_to_factor",
        "postmortem",
        "bl_views_draft",
        "alpha_evolve",
        "factor_dossier_memo",
        "strategy_architect",
    ]
    | None = Query(default=None),
) -> dict[str, Any]:
    items = list_copilot_runs(limit=limit, task_type=task_type)
    return {"count": len(items), "items": items}


@router.post("/copilot/paper-to-factor")
def api_copilot_paper_to_factor(payload: PaperToFactorRequest) -> dict[str, Any]:
    try:
        return compile_paper_to_factor(payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q6B: Investment Committee AI Postmortem & Frozen Intel -> BL Views
# ---------------------------------------------------------------------------

@router.post("/copilot/postmortem")
def api_copilot_postmortem(payload: CopilotPostmortemRequest) -> dict[str, Any]:
    try:
        return run_copilot_postmortem(payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/copilot/bl-views-draft")
def api_copilot_bl_views_draft(payload: CopilotBlViewsDraftRequest) -> dict[str, Any]:
    try:
        return draft_bl_views_from_frozen_intelligence(payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package QF3: AI Factor Dossier Archivist & AI Strategy Architect (+2 routes)
# ---------------------------------------------------------------------------

@router.post("/copilot/factor-dossier-memo")
def api_copilot_factor_dossier_memo(payload: CopilotFactorDossierMemoRequest) -> dict[str, Any]:
    """Package QF3: Single or 5-10 batched AI factor plain-Chinese dossier memo (requires confirm_paid_llm=true)."""
    try:
        return generate_factor_dossier_memos(payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/copilot/strategy-architect")
def api_copilot_strategy_architect(payload: CopilotStrategyArchitectRequest) -> dict[str, Any]:
    """Package QF3: AI Strategy Architect producing whitelist-validated Tab 3 draft (requires confirm_paid_llm=true)."""
    try:
        return architect_strategy_from_goal(payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q6C: Hypothesis-Driven LLM Factor Evolution Loop (Alpha-Evolve)
# ---------------------------------------------------------------------------

@router.post("/copilot/evolve/sessions")
def api_copilot_evolve_create_session(payload: AlphaEvolveSessionCreateRequest) -> dict[str, Any]:
    try:
        return create_evolve_session(payload)
    except AlphaEvolveLimitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/copilot/evolve/sessions")
def api_copilot_evolve_list_sessions(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
    items = list_evolve_sessions(limit=limit)
    return {"count": len(items), "items": items}


@router.post("/copilot/evolve/sessions/{session_id}/step")
def api_copilot_evolve_step(session_id: str, payload: AlphaEvolveStepRequest) -> dict[str, Any]:
    try:
        return step_evolve_round(session_id, payload)
    except CopilotPermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except AlphaEvolveLimitError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except CopilotTransportError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/copilot/evolve/sessions/{session_id}/adopt")
def api_copilot_evolve_adopt(session_id: str, payload: AlphaEvolveAdoptRequest) -> dict[str, Any]:
    try:
        return adopt_evolve_candidate(session_id, payload)
    except AlphaEvolveAdoptionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q6D: Local RTX 5060 Zero-Token Financial Text NLP Alpha Factory
# ---------------------------------------------------------------------------

@router.get("/nlp-alpha/catalog")
def api_nlp_alpha_catalog() -> dict[str, Any]:
    return list_nlp_alpha_catalog()


@router.post("/nlp-alpha/build")
def api_nlp_alpha_build(payload: NlpAlphaBuildRequest) -> dict[str, Any]:
    try:
        return build_nlp_alpha_factors(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package Q6E: Frontier Causal Numerical AI (Causal HMM & DFL Portfolio)
# ---------------------------------------------------------------------------

@router.post("/regime/hmm-fit")
def api_regime_hmm_fit(payload: HmmFitRequest) -> dict[str, Any]:
    try:
        return fit_causal_regime_hmm(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/ml/train-dfl")
def api_ml_train_dfl(payload: DflTrainConfig) -> dict[str, Any]:
    try:
        return train_dfl_portfolio(payload)
    except DataLeakageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Package AE1–AE2: Canonical A-Share Historical Regime Archive & Leaderboard
# ---------------------------------------------------------------------------

@router.get("/regimes/archive")
def api_list_regime_archive(
    include_fingerprints: bool = Query(default=True),
) -> dict[str, Any]:
    from app.quant_studio.regime_archive import list_regime_archive

    return list_regime_archive(include_fingerprints=include_fingerprints)


@router.post("/regimes/custom")
def api_upsert_custom_regime(payload: RegimeUpsertRequest) -> dict[str, Any]:
    from app.quant_studio.regime_archive import upsert_custom_regime_or_note

    try:
        return upsert_custom_regime_or_note(
            regime_id=payload.regime_id,
            name=payload.name,
            start_date=payload.start_date,
            end_date=payload.end_date,
            macro_policy_summary=payload.macro_policy_summary,
            style_tags=payload.style_tags,
            user_note=payload.user_note,
            market_tone=payload.market_tone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/regimes/custom/{regime_id}")
def api_delete_custom_regime(regime_id: str) -> dict[str, Any]:
    from app.quant_studio.regime_archive import delete_custom_regime

    try:
        return delete_custom_regime(regime_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/regimes/{regime_id}/leaderboard")
def api_get_regime_leaderboard(
    regime_id: str,
    sort_by: Literal[
        "sharpe",
        "strategy_return",
        "excess_return",
        "annual_return",
        "max_drawdown",
        "drawdown_ratio",
        "calmar",
    ] = Query(default="sharpe"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    from app.quant_studio.regime_archive import rank_strategies_on_regime

    try:
        return rank_strategies_on_regime(regime_id, sort_by=sort_by, limit=limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
