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
from app.quant_studio.factor_registry import (
    dry_run_factor,
    get_factor_detail,
    list_factors,
    promote_factor_status,
    register_factor,
    seed_builtin_lite_barra_factors,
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
from app.quant_studio.declarative_strategy import DeclarativeStrategyConfig
from app.quant_studio.factor_combiner import FactorCombineConfig, combine_factors
from app.quant_studio.serendipity_factors import list_serendipity_templates
from app.quant_studio.strategy_registry import (
    get_strategy_detail,
    list_strategies,
    load_declarative_strategy,
    query_lineage_dag,
    register_declarative_strategy,
)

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


class FactorPromoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_status: Literal["draft", "testing", "validated", "production_paper", "deprecated"]
    version: str | None = None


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
            codes6 = _collect_domain_stock_codes(payload.domain_id, theme_id=payload.theme_id)
            resolved_symbols = sorted(
                {n for c in codes6 if (n := normalize_instrument_id(c)) is not None}
            )
            source_ref.setdefault("domain_id", payload.domain_id)
            if payload.theme_id:
                source_ref.setdefault("theme_id", payload.theme_id)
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
) -> dict[str, Any]:
    items = list_factors(
        category=category,
        source_kind=source_kind,
        status=status,
        compute_mode=compute_mode,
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


@router.post("/factors/seed-lite-barra")
def api_seed_lite_barra() -> dict[str, Any]:
    prov = QdcDuckDbPanelProvider()
    try:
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
        )
    except (DslSyntaxError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (FactorSecurityError, PermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FactorExecutionTimeoutError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except (FactorExecutionMemoryError, FactorExecutionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/factors/{factor_id}")
def api_get_factor_detail(factor_id: str) -> dict[str, Any]:
    detail = get_factor_detail(factor_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Factor not found: {factor_id}")
    return detail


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


@router.post("/strategies/{strategy_id}/preview-intents")
def api_preview_strategy_intents(
    strategy_id: str,
    payload: StrategyPreviewIntentsRequest,
) -> dict[str, Any]:
    try:
        strat = load_declarative_strategy(strategy_id, version=payload.version)
        intents, summary = strat.generate_all_intents(
            start_date=payload.start_date,
            end_date=payload.end_date,
        )
        return {
            "summary": summary,
            "sample_intents": [it.model_dump() for it in intents[-payload.sample_limit:]],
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
