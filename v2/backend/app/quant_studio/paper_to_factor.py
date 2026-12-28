"""Direction 1: Paper-to-Factor Automated Compiler with Deterministic Gate & Self-Repair (Q6A, ADR-20).

Pipeline:
1. Enforce ``confirm_paid_llm=True`` via ``CopilotGateway`` (403 otherwise).
2. Inject the real 60+ DSL operator catalog (``dsl_engine.list_dsl_operators``) and the
   QDC 414-column field dictionary (``factor_catalog_qdc.index_qdc_native_catalog``) plus
   active PIT panel columns into a strict JSON-schema prompt.
3. Compile user paper / broker report / formula text into a reviewable factor draft
   (``compute_mode`` in ``{'dsl', 'python_panel'}``, ``code_or_expr``, ``name``,
   ``category``, ``hypothesis``, ``direction``, ``provenance``).
4. Force every generated draft through the deterministic Q1B security & lookahead gate:
   - DSL AST parser + Polars evaluation + truncation-perturbation lookahead gate; OR
   - Python AST security gate + isolated subprocess runner + truncation-perturbation lookahead gate.
5. On deterministic syntax / unknown-field / AST / runtime errors, feed the exact error
   back to the LLM for controlled self-repair up to ``max_repair_rounds <= 2``.
6. On lookahead leakage (e.g. ``shift(-1)``), issue an immediate hard red card
   (``lookahead_passed=False``, ``audit_status='blocked'``).
7. Never bypass human review to mark any factor ``validated``; output is always a ``draft``.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Literal
import uuid

import polars as pl
from pydantic import BaseModel, ConfigDict, Field

from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    record_copilot_run,
)
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dsl_engine import (
    DslSyntaxError,
    evaluate_dsl_factor,
    list_dsl_operators,
    parse_dsl,
)
from app.quant_studio.factor_auditor import run_full_factor_audit
from app.quant_studio.factor_catalog_qdc import (
    QDC_NATIVE_SKU_SPECS,
    index_qdc_native_catalog,
)
from app.quant_studio.python_runner import (
    FactorExecutionError,
    FactorExecutionMemoryError,
    FactorExecutionTimeoutError,
    FactorSecurityError,
    audit_python_factor_ast,
    run_python_factor_isolated,
)


MAX_REPAIR_ROUNDS_HARD_CAP = 5

_FALLBACK_PIT_COLUMNS = [
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "ret_1d",
    "turnover_free",
    "market_cap",
    "circ_mv",
    "pb",
    "pe_ttm",
    "ps_ttm",
    "roe_pit",
    "revenue_yoy_pit",
    "net_profit_yoy_pit",
    "main_net_inflow",
    "margin_balance",
]


class PaperToFactorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_text: str = Field(..., min_length=5, max_length=500000)
    paper_title: str = Field(default="", max_length=300)
    authors: str = Field(default="", max_length=300)
    year: int | None = Field(default=None, ge=1900, le=2100)
    source_kind: Literal["academic_paper", "broker_report", "in_house", "paid_vendor"] = "academic_paper"
    preferred_mode: Literal["auto", "dsl", "python_panel"] = "auto"
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    confirm_paid_llm: bool = False
    max_repair_rounds: int = Field(default=2, ge=0, le=MAX_REPAIR_ROUNDS_HARD_CAP)
    start_date: str | None = None
    end_date: str | None = None
    auto_register_and_dossier: bool = False
    generate_ai_memo: bool = False
    factor_id_hint: str | None = Field(default=None, max_length=96)


def _derive_safe_factor_id(hint: str | None, draft_name: str) -> str:
    raw = (hint or "").strip() or (draft_name or "").strip()
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower()
    if not slug or not slug[0].isalpha():
        slug = f"paper_{slug}" if slug else f"paper_factor_{uuid.uuid4().hex[:8]}"
    return slug[:64]


def build_compiler_dictionary_context(
    *,
    panel_columns: list[str] | None = None,
    config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Assemble the real 60+ DSL operators & 414-column QDC field dictionary for prompt injection."""
    operators = list_dsl_operators()
    qdc_entries = index_qdc_native_catalog(config=config)

    by_sku: dict[str, list[str]] = {}
    for entry in qdc_entries:
        sku = str(entry.get("sku") or "")
        col = str(entry.get("column") or "")
        if sku and col:
            by_sku.setdefault(sku, []).append(col)

    if not by_sku:
        # Offline/synthetic fallback: still expose SKU definitions
        for spec in QDC_NATIVE_SKU_SPECS:
            by_sku[str(spec["sku"])] = []

    pit_cols = [
        c for c in (panel_columns or _FALLBACK_PIT_COLUMNS)
        if c not in {"trade_day", "instrument_id"}
    ]
    return {
        "dsl_operator_count": len(operators),
        "dsl_operators": [f"{op['sig']} ({op['desc']})" for op in operators],
        "pit_panel_columns": pit_cols,
        "qdc_catalog_column_count": len(qdc_entries),
        "qdc_sku_columns": by_sku,
    }


def _build_system_prompt(dict_ctx: dict[str, Any], preferred_mode: str) -> str:
    ops_text = "\n".join(f"  - {s}" for s in dict_ctx["dsl_operators"])
    pit_cols_text = ", ".join(dict_ctx["pit_panel_columns"])
    sku_summary_lines: list[str] = []
    for sku, cols in dict_ctx["qdc_sku_columns"].items():
        preview = ", ".join(cols[:25])
        suffix = f" ... (+{len(cols) - 25} more)" if len(cols) > 25 else ""
        sku_summary_lines.append(f"  - {sku} ({len(cols)} cols): {preview}{suffix}")
    qdc_text = "\n".join(sku_summary_lines)

    mode_guidance = {
        "auto": "Prefer 'dsl' whenever expressible with the DSL operators; use 'python_panel' only if complex multi-step pandas/numpy/polars logic is required.",
        "dsl": "You MUST output compute_mode='dsl' using ONLY the listed DSL operators and PIT panel columns.",
        "python_panel": "You MUST output compute_mode='python_panel' defining `def compute_factor(data, params=None):` calling `df = data.get_panel()` and returning a DataFrame with ['trade_day', 'instrument_id', 'raw_value'].",
    }[preferred_mode]

    return (
        "You are Serendipity Quant Studio's deterministic Paper-to-Factor compiler.\n"
        "Convert the user's paper/report/formula text into ONE strictly causal, zero-lookahead factor draft.\n"
        "HARD RULES:\n"
        "1. NEVER use future data (no shift(-k), no future lead, no Global_Mean, no full-sample mean/std).\n"
        "2. Use ONLY valid PIT panel columns or valid QDC columns.\n"
        f"3. Mode instruction: {mode_guidance}\n"
        "4. Return STRICT JSON object with keys:\n"
        "   {\n"
        '     "compute_mode": "dsl" | "python_panel",\n'
        '     "code_or_expr": "<DSL expression or Python code>",\n'
        '     "name": "<concise factor name>",\n'
        '     "category": "<momentum|reversal|volatility|liquidity|valuation|fundamental|flow|quality|technical|custom>",\n'
        '     "hypothesis": "<economic intuition and formula explanation>",\n'
        '     "direction": 1 | -1,\n'
        '     "provenance": {\n'
        '       "paper_title": "...",\n'
        '       "authors": "...",\n'
        '       "year": null | 2024,\n'
        '       "formula_excerpt": "...",\n'
        '       "notes": "..."\n'
        "     }\n"
        "   }\n\n"
        f"Available PIT panel columns ({len(dict_ctx['pit_panel_columns'])}):\n  {pit_cols_text}\n\n"
        f"Available DSL operators ({dict_ctx['dsl_operator_count']}):\n{ops_text}\n\n"
        f"QDC native catalog dictionary ({dict_ctx['qdc_catalog_column_count']} numeric columns across SKUs):\n{qdc_text}\n"
    )


def _normalize_draft_payload(
    raw_obj: dict[str, Any],
    request: PaperToFactorRequest,
) -> dict[str, Any]:
    raw_mode = str(raw_obj.get("compute_mode") or "dsl").strip().lower()
    if raw_mode in {"python", "python_code", "python_panel"}:
        compute_mode = "python_panel"
    elif raw_mode == "dsl":
        compute_mode = "dsl"
    else:
        raise ValueError(f"Unsupported compute_mode '{raw_mode}'; expected 'dsl' or 'python_panel'")

    code_or_expr = str(raw_obj.get("code_or_expr") or "").strip()
    if not code_or_expr:
        raise ValueError("LLM returned empty code_or_expr")

    name = str(raw_obj.get("name") or request.paper_title or "Paper Compiled Factor").strip()[:200]
    category = str(raw_obj.get("category") or "custom").strip()[:64] or "custom"
    hypothesis = str(raw_obj.get("hypothesis") or "").strip()
    direction_raw = raw_obj.get("direction", 1)
    direction = -1 if str(direction_raw).strip() in {"-1", "-1.0"} else 1

    prov_raw = raw_obj.get("provenance") if isinstance(raw_obj.get("provenance"), dict) else {}
    provenance = {
        "source_kind": request.source_kind,
        "paper_title": str(prov_raw.get("paper_title") or request.paper_title or "").strip(),
        "authors": str(prov_raw.get("authors") or request.authors or "").strip(),
        "year": prov_raw.get("year") if prov_raw.get("year") is not None else request.year,
        "formula_excerpt": str(prov_raw.get("formula_excerpt") or "").strip(),
        "notes": str(prov_raw.get("notes") or "").strip(),
    }

    return {
        "compute_mode": compute_mode,
        "registry_compute_mode": "python_code" if compute_mode == "python_panel" else "dsl",
        "code_or_expr": code_or_expr,
        "name": name,
        "category": category,
        "hypothesis": hypothesis,
        "direction": direction,
        "provenance": provenance,
    }


def _evaluate_and_audit_draft(
    draft: dict[str, Any],
    panel: pl.DataFrame,
    config: QuantStudioConfig,
) -> dict[str, Any]:
    """Run mandatory Q1B AST security check + truncation-perturbation lookahead gate."""
    mode = draft["compute_mode"]
    code_or_expr = draft["code_or_expr"]

    if mode == "dsl":
        # 1. Zero-eval AST parse check
        parse_dsl(code_or_expr)
        # 2. Full evaluation on PIT panel (checks field names & operator arities)
        factor_df = evaluate_dsl_factor(code_or_expr, panel)
        recompute_fn = lambda trunc_panel, _cutoff: evaluate_dsl_factor(code_or_expr, trunc_panel)
        audit_report = run_full_factor_audit(
            factor_df,
            panel=panel,
            recompute_fn=recompute_fn,
            reference_factors=None,
            compute_elapsed_seconds=0.0,
        )
        return {
            "ast_passed": True,
            "lookahead_passed": bool(audit_report["lookahead_passed"]),
            "audit_status": str(audit_report["audit_status"]),
            "audit_report": audit_report,
            "preview_rows": int(factor_df.height),
        }

    # python_panel mode: mandatory Q1B AST security check + isolated subprocess + lookahead gate
    ast_info = audit_python_factor_ast(code_or_expr)
    factor_df, prof = run_python_factor_isolated(
        code_or_expr,
        panel,
        params={},
        config=config,
        timeout_seconds=30.0,
        max_memory_mb=1024,
    )

    def _recompute_py(trunc_panel: pl.DataFrame, _cutoff_day: str) -> pl.DataFrame:
        res_df, _ = run_python_factor_isolated(
            code_or_expr,
            trunc_panel,
            params={},
            config=config,
            timeout_seconds=30.0,
            max_memory_mb=1024,
        )
        return res_df

    audit_report = run_full_factor_audit(
        factor_df,
        panel=panel,
        recompute_fn=_recompute_py,
        reference_factors=None,
        compute_elapsed_seconds=float(prof.get("elapsed_seconds") or 0.0),
        peak_memory_mb=prof.get("peak_memory_mb"),
    )
    return {
        "ast_passed": True,
        "ast_info": ast_info,
        "lookahead_passed": bool(audit_report["lookahead_passed"]),
        "audit_status": str(audit_report["audit_status"]),
        "audit_report": audit_report,
        "preview_rows": int(factor_df.height),
    }


def compile_paper_to_factor(
    request: PaperToFactorRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    panel: pl.DataFrame | None = None,
    config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Compile paper/report text into an audited, reviewable factor draft (never auto-validated)."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "Paper-to-Factor compiler requires explicit confirm_paid_llm=true (ADR-20)."
        )

    cfg = config or get_quant_config()
    provider = QdcDuckDbPanelProvider(cfg)
    if panel is None:
        panel = provider.get_panel(start_date=request.start_date, end_date=request.end_date)
    if panel.is_empty():
        raise ValueError("PIT panel is empty; refresh PIT panels before compiling factors.")

    dict_ctx = build_compiler_dictionary_context(panel_columns=list(panel.columns), config=cfg)
    system_prompt = _build_system_prompt(dict_ctx, request.preferred_mode)
    user_prompt = json.dumps(
        {
            "paper_title": request.paper_title,
            "authors": request.authors,
            "year": request.year,
            "source_kind": request.source_kind,
            "preferred_mode": request.preferred_mode,
            "paper_text": request.paper_text,
        },
        ensure_ascii=False,
    )

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )

    max_repairs = min(int(request.max_repair_rounds), MAX_REPAIR_ROUNDS_HARD_CAP)
    extra_messages: list[dict[str, str]] = []
    repair_history: list[dict[str, Any]] = []
    total_prompt_tokens = 0
    total_completion_tokens = 0
    total_latency_ms = 0.0
    all_attempts: list[dict[str, Any]] = []
    last_call = None
    last_draft: dict[str, Any] | None = None
    last_error: str | None = None

    for round_idx in range(max_repairs + 1):
        call_res = gateway.invoke_json(
            task_type="paper_to_factor",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            confirm_paid_llm=request.confirm_paid_llm,
            temperature=0.0,
            max_tokens=2048,
            extra_messages=extra_messages if extra_messages else None,
        )
        last_call = call_res
        total_prompt_tokens += call_res.prompt_tokens
        total_completion_tokens += call_res.completion_tokens
        total_latency_ms += call_res.latency_ms
        all_attempts.extend(call_res.attempts)

        try:
            draft = _normalize_draft_payload(call_res.parsed_json, request)
            last_draft = draft
            gate = _evaluate_and_audit_draft(draft, panel, cfg)
        except (
            DslSyntaxError,
            FactorSecurityError,
            FactorExecutionError,
            FactorExecutionTimeoutError,
            FactorExecutionMemoryError,
            ValueError,
            KeyError,
            pl.exceptions.PolarsError,
        ) as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            last_error = err_msg
            repair_history.append(
                {
                    "round": round_idx,
                    "code_or_expr": (last_draft or {}).get("code_or_expr", ""),
                    "error": err_msg,
                }
            )
            if round_idx < max_repairs:
                extra_messages.append({"role": "assistant", "content": call_res.raw_text})
                extra_messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Deterministic compilation/security check FAILED on attempt {round_idx + 1}: {err_msg}\n"
                            f"Valid PIT panel columns are: {', '.join(dict_ctx['pit_panel_columns'])}.\n"
                            "Fix ONLY the syntax/field/AST error while keeping the factor strictly causal (zero lookahead). "
                            "Return the corrected full JSON object."
                        ),
                    }
                )
                continue

            # Exhausted repair rounds
            run_id = record_copilot_run(
                task_type="paper_to_factor",
                provider=call_res.provider,
                model=call_res.model,
                slot_index=call_res.slot_index,
                confirm_paid_llm=True,
                is_mock=call_res.is_mock,
                status="failed",
                repair_rounds=round_idx,
                prompt_tokens=total_prompt_tokens,
                completion_tokens=total_completion_tokens,
                latency_ms=round(total_latency_ms, 2),
                request_summary={
                    "paper_title": request.paper_title,
                    "source_kind": request.source_kind,
                    "preferred_mode": request.preferred_mode,
                    "paper_text_chars": len(request.paper_text),
                },
                response_summary={
                    "repair_rounds": round_idx,
                    "last_code_or_expr": (last_draft or {}).get("code_or_expr", ""),
                },
                attempts=all_attempts,
                error_message=err_msg,
            )
            return {
                "copilot_run_id": run_id,
                "status": "failed",
                "lifecycle_status": "draft",
                "requires_human_review": True,
                "can_register_as_validated": False,
                "lookahead_passed": False,
                "audit_status": "blocked",
                "repair_rounds": round_idx,
                "repair_history": repair_history,
                "draft": last_draft,
                "audit_report": None,
                "error_message": err_msg,
                "dictionary_meta": {
                    "dsl_operator_count": dict_ctx["dsl_operator_count"],
                    "pit_panel_column_count": len(dict_ctx["pit_panel_columns"]),
                    "qdc_catalog_column_count": dict_ctx["qdc_catalog_column_count"],
                },
                "execution": {
                    "provider": call_res.provider,
                    "model": call_res.model,
                    "slot_index": call_res.slot_index,
                    "is_mock": call_res.is_mock,
                    "prompt_tokens": total_prompt_tokens,
                    "completion_tokens": total_completion_tokens,
                    "latency_ms": round(total_latency_ms, 2),
                },
                "created_at": utc_now_iso(),
            }

        # Deterministic gate completed (either passed or lookahead-blocked)
        lookahead_ok = bool(gate["lookahead_passed"])
        run_status = "succeeded" if lookahead_ok else "blocked"

        registered_factor: dict[str, Any] | None = None
        ai_memo_result: dict[str, Any] | None = None
        auto_register_warning: str | None = None

        if lookahead_ok and request.auto_register_and_dossier:
            from app.quant_studio.factor_registry import register_factor

            target_fid = _derive_safe_factor_id(request.factor_id_hint, draft["name"])
            try:
                # Strict ADR-20: NEVER auto-promote to validated; always register as 'draft'
                registered_factor = register_factor(
                    factor_id=target_fid,
                    name=draft["name"],
                    compute_mode=draft["registry_compute_mode"],
                    code_or_expr=draft["code_or_expr"],
                    category=draft["category"],
                    source_kind=request.source_kind,
                    source_metadata={"provenance": draft["provenance"], "compiled_by": "paper_to_factor"},
                    hypothesis=draft["hypothesis"],
                    direction=draft["direction"],
                    provider=provider,
                    start_date=request.start_date,
                    end_date=request.end_date,
                    auto_promote_if_passed=False,
                    auto_build_dossier=True,
                    force_draft_status=True,
                )
                if request.generate_ai_memo and registered_factor.get("factor_id"):
                    from app.quant_studio.copilot_factor_dossier import (
                        CopilotFactorDossierMemoRequest,
                        generate_factor_dossier_memos,
                    )

                    memo_resp = generate_factor_dossier_memos(
                        CopilotFactorDossierMemoRequest(
                            factor_ids=[str(registered_factor["factor_id"])],
                            provider=request.provider,
                            model=request.model,
                            confirm_paid_llm=True,
                            force_regenerate=True,
                            auto_build_missing_dossier=False,
                        ),
                        mock_transport=mock_transport,
                        provider=provider,
                    )
                    if memo_resp.get("items"):
                        ai_memo_result = memo_resp["items"][0].get("ai_memo")
                        registered_factor["ai_memo"] = ai_memo_result
            except Exception as exc:
                auto_register_warning = f"auto_register_and_dossier degraded: {exc}"

        run_id = record_copilot_run(
            task_type="paper_to_factor",
            provider=call_res.provider,
            model=call_res.model,
            slot_index=call_res.slot_index,
            confirm_paid_llm=True,
            is_mock=call_res.is_mock,
            status=run_status,
            repair_rounds=round_idx,
            prompt_tokens=total_prompt_tokens,
            completion_tokens=total_completion_tokens,
            latency_ms=round(total_latency_ms, 2),
            request_summary={
                "paper_title": request.paper_title,
                "source_kind": request.source_kind,
                "preferred_mode": request.preferred_mode,
                "paper_text_chars": len(request.paper_text),
                "auto_register_and_dossier": bool(request.auto_register_and_dossier),
                "generate_ai_memo": bool(request.generate_ai_memo),
            },
            response_summary={
                "name": draft["name"],
                "compute_mode": draft["compute_mode"],
                "code_or_expr": draft["code_or_expr"],
                "lookahead_passed": lookahead_ok,
                "audit_status": gate["audit_status"],
                "registered_factor_id": registered_factor.get("factor_id") if registered_factor else None,
            },
            attempts=all_attempts,
            error_message=None if lookahead_ok else str(gate["audit_report"].get("lookahead", {}).get("reason") or "lookahead_blocked"),
        )
        return {
            "copilot_run_id": run_id,
            "status": run_status,
            "lifecycle_status": "draft",
            "requires_human_review": True,
            "can_register_as_validated": False,
            "lookahead_passed": lookahead_ok,
            "audit_status": gate["audit_status"],
            "repair_rounds": round_idx,
            "repair_history": repair_history,
            "draft": draft,
            "audit_report": gate["audit_report"],
            "preview_rows": gate["preview_rows"],
            "registered_factor": registered_factor,
            "ai_memo": ai_memo_result,
            "auto_register_warning": auto_register_warning,
            "dictionary_meta": {
                "dsl_operator_count": dict_ctx["dsl_operator_count"],
                "pit_panel_column_count": len(dict_ctx["pit_panel_columns"]),
                "qdc_catalog_column_count": dict_ctx["qdc_catalog_column_count"],
            },
            "execution": {
                "provider": call_res.provider,
                "model": call_res.model,
                "slot_index": call_res.slot_index,
                "is_mock": call_res.is_mock,
                "prompt_tokens": total_prompt_tokens,
                "completion_tokens": total_completion_tokens,
                "latency_ms": round(total_latency_ms, 2),
            },
            "created_at": utc_now_iso(),
        }

    # Unreachable fallback
    raise RuntimeError(f"Paper-to-Factor compiler exited unexpectedly: {last_error}")
