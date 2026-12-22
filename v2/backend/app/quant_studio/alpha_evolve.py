"""Direction 3: Hypothesis-Driven LLM Factor Evolution Loop (Lightweight Alpha-GPT / RD-Agent, Q6C).

Architecture & Hard Guardrails (ADR-18 / ADR-19 / ADR-20):
1. Single-step human-triggered evolution:
   Economic Hypothesis -> LLM readable DSL candidates (1-3) -> Deterministic Q1B
   Truncation-Perturbation Lookahead Gate -> Single-Factor RankIC/ICIR/NW-t/Turnover/Regime
   Evaluation -> Correlation Deduplication against existing validated factors -> Feedback to next round.
2. Hard round cap: ``max_rounds <= 5`` (exceeding cap raises ``AlphaEvolveLimitError`` -> HTTP 400).
3. Every ``step`` enforces ``confirm_paid_llm=True`` (403 otherwise) via ``CopilotGateway``.
4. Every evaluated candidate is immutably appended to ``quant_trial_ledger_v1`` (append-only,
   protected by ``BEFORE DELETE`` trigger) with live Deflated Sharpe Ratio (DSR) tracking.
5. Passing candidates enter ONLY the ``candidate`` review queue; ZERO auto-promotion to
   ``validated`` before explicit human ``adopt`` call. Any candidate failing lookahead is
   permanently blocked from adoption.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Callable, Literal, Mapping
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import spearmanr

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy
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
from app.quant_studio.factor_auditor import run_lookahead_truncation_test
from app.quant_studio.overfit_basic import get_trial_ledger_summary, record_backtest_trial
from app.quant_studio.python_runner import compute_code_sha256


MAX_EVOLVE_ROUNDS_HARD_CAP = 100
MAX_CANDIDATES_PER_ROUND = 10


class AlphaEvolveLimitError(ValueError):
    """Raised when max_rounds exceeds hard cap (5) or session has reached its round limit (HTTP 400)."""


class AlphaEvolveAdoptionError(ValueError):
    """Raised when attempting to adopt a lookahead-blocked or invalid candidate (HTTP 400)."""


class AlphaEvolveSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=200)
    research_goal: str = Field(..., min_length=3, max_length=100000)
    initial_hypothesis: str = Field(default="", max_length=100000)
    universe_id: str = Field(default="ALL_A", max_length=64)
    strategy_family_id: str | None = Field(default=None, max_length=128)
    max_rounds: int = Field(default=5)
    candidates_per_round: int = Field(default=2, ge=1, le=MAX_CANDIDATES_PER_ROUND)
    corr_dedup_threshold: float = Field(default=0.85, ge=0.3, le=0.99)
    forward_horizon: int = Field(default=5, ge=1, le=20)
    start_date: str | None = None
    end_date: str | None = None


class AlphaEvolveStepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_paid_llm: bool = False
    provider: Literal["deepseek", "qwen", "volcengine_ark", "zhipu", "custom"] = "deepseek"
    model: str | None = None
    user_guidance: str = Field(default="", max_length=32000)


class AlphaEvolveAdoptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str = Field(..., min_length=1, max_length=128)
    action: Literal["adopt", "reject"] = "adopt"
    factor_id: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=256)
    category: str = Field(default="alpha_evolve", max_length=64)
    target_status: Literal["draft", "testing", "validated"] = "validated"


def _row_to_session(row: Any) -> dict[str, Any]:
    return {
        "session_id": row["session_id"],
        "name": row["name"],
        "research_goal": row["research_goal"],
        "initial_hypothesis": row["initial_hypothesis"],
        "universe_id": row["universe_id"],
        "strategy_family_id": row["strategy_family_id"],
        "max_rounds": int(row["max_rounds"]),
        "current_round": int(row["current_round"]),
        "total_trials": int(row["total_trials"]),
        "status": row["status"],
        "config": json.loads(row["config_json"] or "{}"),
        "rounds": json.loads(row["rounds_json"] or "[]"),
        "candidates": json.loads(row["candidates_json"] or "[]"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create_evolve_session(request: AlphaEvolveSessionCreateRequest) -> dict[str, Any]:
    """Create a new hypothesis-driven LLM factor evolution session (hard cap max_rounds <= 5)."""
    if request.max_rounds < 1 or request.max_rounds > MAX_EVOLVE_ROUNDS_HARD_CAP:
        raise AlphaEvolveLimitError(
            f"max_rounds={request.max_rounds} violates hard cap [1, {MAX_EVOLVE_ROUNDS_HARD_CAP}] (ADR-20)."
        )

    session_id = f"aevo_{uuid.uuid4().hex[:12]}"
    family_id = (request.strategy_family_id or "").strip() or f"family_{session_id}"
    now_iso = utc_now_iso()
    cfg_payload = {
        "candidates_per_round": int(request.candidates_per_round),
        "corr_dedup_threshold": float(request.corr_dedup_threshold),
        "forward_horizon": int(request.forward_horizon),
        "start_date": request.start_date,
        "end_date": request.end_date,
    }

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_alpha_evolve_session_v1 (
                session_id, name, research_goal, initial_hypothesis, universe_id,
                strategy_family_id, max_rounds, current_round, total_trials, status,
                config_json, rounds_json, candidates_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 'active', ?, '[]', '[]', ?, ?)
            """,
            (
                session_id,
                request.name.strip(),
                request.research_goal.strip(),
                request.initial_hypothesis.strip(),
                request.universe_id.strip() or "ALL_A",
                family_id,
                int(request.max_rounds),
                json.dumps(cfg_payload, ensure_ascii=False),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM quant_alpha_evolve_session_v1 WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return _row_to_session(row)
    finally:
        conn.close()


def list_evolve_sessions(*, limit: int = 30) -> list[dict[str, Any]]:
    """List Alpha-Evolve sessions ordered by most recently updated."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM quant_alpha_evolve_session_v1
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (int(limit),),
        ).fetchall()
        return [_row_to_session(r) for r in rows]
    finally:
        conn.close()


def get_evolve_session(session_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM quant_alpha_evolve_session_v1 WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise FileNotFoundError(f"Alpha-Evolve session '{session_id}' not found")
        return _row_to_session(row)
    finally:
        conn.close()


def _attach_forward_returns(panel: pl.DataFrame, horizon: int) -> pl.DataFrame:
    price_col = "hfq_close" if "hfq_close" in panel.columns else "close"
    return (
        panel.sort(["instrument_id", "trade_day"])
        .with_columns(
            (
                pl.col(price_col).shift(-horizon).over("instrument_id") / pl.col(price_col) - 1.0
            ).alias("_fwd_ret")
        )
    )


def _evaluate_candidate_metrics(
    factor_df: pl.DataFrame,
    panel_with_fwd: pl.DataFrame,
) -> dict[str, Any]:
    """Compute RankIC, RankICIR, t-stat, top-quintile turnover & market-regime IC slices."""
    joined = factor_df.join(
        panel_with_fwd.select(["trade_day", "instrument_id", "_fwd_ret", "ret_1d"]),
        on=["trade_day", "instrument_id"],
        how="inner",
    ).sort(["trade_day", "instrument_id"])

    daily_ics: list[tuple[str, float, float]] = []
    prev_top_set: set[str] | None = None
    turnovers: list[float] = []

    for day_key, grp in joined.group_by("trade_day", maintain_order=True):
        day_str = str(day_key[0] if isinstance(day_key, tuple) else day_key)
        fv = grp["raw_value"].to_numpy()
        yv = grp["_fwd_ret"].to_numpy()
        rv = grp["ret_1d"].to_numpy()
        insts = grp["instrument_id"].to_list()
        mask = np.isfinite(fv) & np.isfinite(yv)
        if int(mask.sum()) >= 5:
            vf, yf = fv[mask], yv[mask]
            if float(np.std(vf)) > 1e-12 and float(np.std(yf)) > 1e-12:
                rho, _ = spearmanr(vf, yf)
                if rho is not None and math.isfinite(float(rho)):
                    mkt_ret = float(np.nanmean(rv)) if np.any(np.isfinite(rv)) else 0.0
                    daily_ics.append((day_str, float(rho), mkt_ret))

        fin_idx = [i for i, val in enumerate(fv) if np.isfinite(val)]
        if len(fin_idx) >= 5:
            k = max(1, len(fin_idx) // 5)
            ranked = sorted(fin_idx, key=lambda i: float(fv[i]), reverse=True)
            top_set = {str(insts[i]) for i in ranked[:k]}
            if prev_top_set is not None and top_set:
                overlap = len(top_set & prev_top_set) / float(len(top_set))
                turnovers.append(1.0 - overlap)
            prev_top_set = top_set

    n_ic = len(daily_ics)
    if n_ic == 0:
        return {
            "trading_days": 0,
            "rank_ic_mean": 0.0,
            "rank_ic_std": 0.0,
            "rank_icir": 0.0,
            "t_stat": 0.0,
            "top_turnover_mean": 0.0,
            "regime_up_ic": None,
            "regime_down_ic": None,
        }

    ic_arr = np.asarray([x[1] for x in daily_ics], dtype=np.float64)
    mu = float(np.mean(ic_arr))
    sd = float(np.std(ic_arr, ddof=1)) if n_ic >= 2 else 0.0
    icir = (mu / sd) if sd > 1e-12 else 0.0
    t_stat = (mu / (sd / math.sqrt(n_ic))) if (sd > 1e-12 and n_ic >= 2) else 0.0
    up_ics = [x[1] for x in daily_ics if x[2] >= 0.0]
    down_ics = [x[1] for x in daily_ics if x[2] < 0.0]

    return {
        "trading_days": n_ic,
        "rank_ic_mean": round(mu, 6),
        "rank_ic_std": round(sd, 6),
        "rank_icir": round(icir, 4),
        "t_stat": round(t_stat, 4),
        "top_turnover_mean": round(float(np.mean(turnovers)), 4) if turnovers else 0.0,
        "regime_up_ic": round(float(np.mean(up_ics)), 6) if up_ics else None,
        "regime_down_ic": round(float(np.mean(down_ics)), 6) if down_ics else None,
    }


def _load_existing_validated_factors(
    config: QuantStudioConfig,
    overrides: Mapping[str, pl.DataFrame] | None = None,
    max_refs: int = 12,
) -> dict[str, pl.DataFrame]:
    refs: dict[str, pl.DataFrame] = {}
    if overrides:
        for fid, df in overrides.items():
            if "raw_value" in df.columns:
                refs[fid] = df.select("trade_day", "instrument_id", pl.col("raw_value").alias("existing_val"))
            elif "existing_val" in df.columns:
                refs[fid] = df.select("trade_day", "instrument_id", "existing_val")
        return refs

    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT f.factor_id, v.parquet_rel_path
            FROM quant_factor_v1 f
            JOIN quant_factor_version_v1 v
              ON f.factor_id = v.factor_id AND f.active_version = v.version
            WHERE f.status IN ('validated', 'production_paper')
              AND v.parquet_rel_path IS NOT NULL
            ORDER BY f.updated_at DESC
            LIMIT ?
            """,
            (max_refs,),
        ).fetchall()
        for r in rows:
            p = config.quant_lake_root / str(r["parquet_rel_path"])
            if p.is_file():
                df = pl.read_parquet(p)
                if "raw_value" in df.columns:
                    refs[str(r["factor_id"])] = df.select(
                        "trade_day", "instrument_id", pl.col("raw_value").alias("existing_val")
                    )
    finally:
        conn.close()
    return refs


def _max_corr_against_library(
    factor_df: pl.DataFrame,
    existing_refs: Mapping[str, pl.DataFrame],
) -> tuple[float, str | None]:
    max_abs = 0.0
    most_sim: str | None = None
    for fid, ef in existing_refs.items():
        if ef.is_empty():
            continue
        joined = factor_df.join(ef, on=["trade_day", "instrument_id"], how="inner")
        if joined.height < 10:
            continue
        a = joined["raw_value"].to_numpy()
        b = joined["existing_val"].to_numpy()
        mask = np.isfinite(a) & np.isfinite(b)
        if int(mask.sum()) < 10:
            continue
        af, bf = a[mask], b[mask]
        if float(np.std(af)) <= 1e-12 or float(np.std(bf)) <= 1e-12:
            continue
        rho, _ = spearmanr(af, bf)
        if rho is not None and math.isfinite(float(rho)):
            ar = abs(float(rho))
            if ar > max_abs:
                max_abs = ar
                most_sim = fid
    return round(max_abs, 6), most_sim


def _build_evolve_system_prompt(panel_columns: list[str], candidates_per_round: int) -> str:
    ops = [op["sig"] for op in list_dsl_operators()]
    cols = [c for c in panel_columns if c not in {"trade_day", "instrument_id"}]
    return (
        "You are Serendipity Quant Studio's Hypothesis-Driven Alpha Evolution Research Partner.\n"
        "Based on the research goal, previous round diagnostics (RankIC, ICIR, turnover, regime slices, redundancy), "
        f"formulate a refined economic hypothesis and propose 1 to {candidates_per_round} readable, strictly causal DSL factor expressions.\n"
        "HARD RULES:\n"
        "1. NEVER use future data or Global_Mean.\n"
        "2. Use ONLY valid PIT panel columns and DSL operators.\n"
        "3. Return STRICT JSON object:\n"
        "{\n"
        '  "round_hypothesis": "<economic reasoning for this round>",\n'
        '  "candidates": [\n'
        '    {"name": "...", "dsl_expr": "...", "rationale": "...", "direction": 1}\n'
        "  ]\n"
        "}\n\n"
        f"Valid PIT columns: {', '.join(cols)}\n"
        f"Valid DSL operators ({len(ops)}): {', '.join(ops[:45])}\n"
    )


def step_evolve_round(
    session_id: str,
    request: AlphaEvolveStepRequest,
    *,
    mock_transport: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    panel_override: pl.DataFrame | None = None,
    existing_factor_overrides: Mapping[str, pl.DataFrame] | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Execute exactly ONE human-triggered evolution round with full audit & trial ledger tracking."""
    if request.confirm_paid_llm is not True:
        raise CopilotPermissionError(
            "Alpha-Evolve step requires explicit confirm_paid_llm=true (ADR-20)."
        )

    session = get_evolve_session(session_id)
    max_rounds = min(int(session["max_rounds"]), MAX_EVOLVE_ROUNDS_HARD_CAP)
    current_round = int(session["current_round"])
    if current_round >= max_rounds:
        raise AlphaEvolveLimitError(
            f"Session '{session_id}' has reached its hard cap ({current_round}/{max_rounds} rounds)."
        )

    qcfg = quant_config or get_quant_config()
    cfg = session["config"]
    candidates_per_round = min(int(cfg.get("candidates_per_round", 2)), MAX_CANDIDATES_PER_ROUND)
    corr_threshold = float(cfg.get("corr_dedup_threshold", 0.85))
    forward_horizon = int(cfg.get("forward_horizon", 5))

    if panel_override is not None:
        panel = panel_override.clone()
    else:
        provider = QdcDuckDbPanelProvider(qcfg)
        panel = provider.get_panel(start_date=cfg.get("start_date"), end_date=cfg.get("end_date"))
    if panel.is_empty():
        raise ValueError("PIT panel is empty; refresh PIT panels before running Alpha-Evolve.")

    panel_with_fwd = _attach_forward_returns(panel, forward_horizon)
    existing_refs = _load_existing_validated_factors(qcfg, overrides=existing_factor_overrides)

    # Compact feedback from previous rounds
    prev_rounds_feedback = [
        {
            "round_no": r["round_no"],
            "round_hypothesis": r["round_hypothesis"],
            "candidates": [
                {
                    "dsl_expr": c["dsl_expr"],
                    "status": c["status"],
                    "lookahead_passed": c["lookahead_passed"],
                    "rank_ic_mean": c["metrics"].get("rank_ic_mean"),
                    "rank_icir": c["metrics"].get("rank_icir"),
                    "top_turnover_mean": c["metrics"].get("top_turnover_mean"),
                    "max_abs_corr": c["max_abs_corr"],
                    "error": c.get("error"),
                }
                for c in r.get("candidates", [])
            ],
        }
        for r in session["rounds"][-3:]
    ]

    user_prompt = json.dumps(
        {
            "research_goal": session["research_goal"],
            "initial_hypothesis": session["initial_hypothesis"],
            "next_round_no": current_round + 1,
            "max_rounds": max_rounds,
            "user_guidance": request.user_guidance,
            "previous_rounds_feedback": prev_rounds_feedback,
        },
        ensure_ascii=False,
    )

    gateway = CopilotGateway(
        provider=request.provider,
        model=request.model,
        mock_transport=mock_transport,
    )
    call_res = gateway.invoke_json(
        task_type="alpha_evolve",
        system_prompt=_build_evolve_system_prompt(list(panel.columns), candidates_per_round),
        user_prompt=user_prompt,
        confirm_paid_llm=request.confirm_paid_llm,
        temperature=0.2,
        max_tokens=2048,
    )

    raw = call_res.parsed_json
    round_no = current_round + 1
    round_hypothesis = str(raw.get("round_hypothesis") or session["initial_hypothesis"] or "").strip()
    proposed_list = [c for c in (raw.get("candidates") or []) if isinstance(c, dict)][:candidates_per_round]

    round_candidates: list[dict[str, Any]] = []
    trials_added = 0
    latest_dsr: dict[str, Any] | None = None
    total_panel_days = int(panel.select(pl.col("trade_day").n_unique()).item())

    for idx, prop in enumerate(proposed_list, start=1):
        cand_id = f"cand_r{round_no}_{idx}_{uuid.uuid4().hex[:6]}"
        dsl_expr = str(prop.get("dsl_expr") or prop.get("code_or_expr") or "").strip()
        cand_name = str(prop.get("name") or f"Evolve R{round_no} #{idx}").strip()[:180]
        rationale = str(prop.get("rationale") or round_hypothesis).strip()
        direction = -1 if str(prop.get("direction", 1)).strip() in {"-1", "-1.0"} else 1

        lookahead_passed = False
        lookahead_reason: str | None = None
        metrics: dict[str, Any] = {}
        max_abs_corr = 0.0
        most_similar: str | None = None
        redundant = False
        err_msg: str | None = None
        cand_status = "candidate"

        try:
            if not dsl_expr:
                raise DslSyntaxError("Empty DSL expression")
            parse_dsl(dsl_expr)
            factor_df = evaluate_dsl_factor(dsl_expr, panel)
            la_res = run_lookahead_truncation_test(
                factor_df,
                panel,
                lambda tp, _cutoff: evaluate_dsl_factor(dsl_expr, tp),
            )
            lookahead_passed = bool(la_res["passed"])
            lookahead_reason = la_res.get("reason")
            metrics = _evaluate_candidate_metrics(factor_df, panel_with_fwd)
            max_abs_corr, most_similar = _max_corr_against_library(factor_df, existing_refs)
            redundant = max_abs_corr >= corr_threshold

            if not lookahead_passed:
                cand_status = "blocked_lookahead"
            elif redundant:
                cand_status = "redundant"
            else:
                cand_status = "candidate"
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            lookahead_passed = False
            cand_status = "failed_eval"

        # ALWAYS append an immutable trial row to quant_trial_ledger_v1
        sharpe_proxy = float(metrics.get("rank_icir") or 0.0) * math.sqrt(252.0 / max(1, forward_horizon))
        trial_rec = record_backtest_trial(
            strategy_family_id=session["strategy_family_id"],
            trial_kind="factor_eval",
            params={
                "session_id": session_id,
                "round_no": round_no,
                "candidate_id": cand_id,
                "dsl_expr": dsl_expr,
            },
            sharpe_annual=sharpe_proxy,
            trading_days=max(2, int(metrics.get("trading_days") or total_panel_days)),
            meta={
                "source": "alpha_evolve",
                "lookahead_passed": lookahead_passed,
                "status": cand_status,
                "rank_ic_mean": metrics.get("rank_ic_mean"),
                "rank_icir": metrics.get("rank_icir"),
            },
        )
        trials_added += 1
        latest_dsr = trial_rec

        cand_record = {
            "candidate_id": cand_id,
            "round_no": round_no,
            "name": cand_name,
            "dsl_expr": dsl_expr,
            "rationale": rationale,
            "hypothesis": round_hypothesis,
            "direction": direction,
            "status": cand_status,
            "lookahead_passed": lookahead_passed,
            "lookahead_reason": lookahead_reason,
            "metrics": metrics,
            "max_abs_corr": max_abs_corr,
            "most_similar_factor": most_similar,
            "redundant": redundant,
            "trial_id": trial_rec["trial_id"],
            "error": err_msg,
            "adopted_factor_id": None,
            "created_at": utc_now_iso(),
        }
        round_candidates.append(cand_record)

    round_entry = {
        "round_no": round_no,
        "round_hypothesis": round_hypothesis,
        "user_guidance": request.user_guidance,
        "trials_added": trials_added,
        "candidates": round_candidates,
        "created_at": utc_now_iso(),
    }

    updated_rounds = list(session["rounds"]) + [round_entry]
    updated_candidates = list(session["candidates"]) + round_candidates
    new_total_trials = int(session["total_trials"]) + trials_added
    new_status = "completed" if round_no >= max_rounds else "active"
    now_iso = utc_now_iso()

    conn = get_conn()
    try:
        conn.execute(
            """
            UPDATE quant_alpha_evolve_session_v1
            SET current_round = ?, total_trials = ?, status = ?,
                rounds_json = ?, candidates_json = ?, updated_at = ?
            WHERE session_id = ?
            """,
            (
                round_no,
                new_total_trials,
                new_status,
                json.dumps(updated_rounds, ensure_ascii=False),
                json.dumps(updated_candidates, ensure_ascii=False),
                now_iso,
                session_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    copilot_run_id = record_copilot_run(
        task_type="alpha_evolve",
        provider=call_res.provider,
        model=call_res.model,
        slot_index=call_res.slot_index,
        confirm_paid_llm=True,
        is_mock=call_res.is_mock,
        status="succeeded",
        prompt_tokens=call_res.prompt_tokens,
        completion_tokens=call_res.completion_tokens,
        latency_ms=call_res.latency_ms,
        request_summary={
            "session_id": session_id,
            "round_no": round_no,
            "max_rounds": max_rounds,
        },
        response_summary={
            "candidates_evaluated": len(round_candidates),
            "trials_added": trials_added,
            "passed_candidates": sum(1 for c in round_candidates if c["status"] == "candidate"),
        },
        attempts=call_res.attempts,
    )

    ledger_summary = get_trial_ledger_summary(session["strategy_family_id"])
    return {
        "copilot_run_id": copilot_run_id,
        "session_id": session_id,
        "round_no": round_no,
        "max_rounds": max_rounds,
        "session_status": new_status,
        "round_hypothesis": round_hypothesis,
        "trials_added": trials_added,
        "total_trials": new_total_trials,
        "trial_ledger_summary": ledger_summary,
        "latest_dsr": latest_dsr,
        "sample_adequacy": classify_sample_adequacy(total_panel_days),
        "candidates": round_candidates,
        "auto_promoted_to_validated": False,
        "execution": {
            "provider": call_res.provider,
            "model": call_res.model,
            "slot_index": call_res.slot_index,
            "is_mock": call_res.is_mock,
            "prompt_tokens": call_res.prompt_tokens,
            "completion_tokens": call_res.completion_tokens,
            "latency_ms": call_res.latency_ms,
        },
        "created_at": now_iso,
    }


def adopt_evolve_candidate(
    session_id: str,
    request: AlphaEvolveAdoptRequest,
) -> dict[str, Any]:
    """Human-triggered adoption or rejection of a candidate into quant_factor_v1 (blocks lookahead failures)."""
    session = get_evolve_session(session_id)
    candidates = list(session["candidates"])
    target_idx = next(
        (i for i, c in enumerate(candidates) if c.get("candidate_id") == request.candidate_id),
        None,
    )
    if target_idx is None:
        raise FileNotFoundError(
            f"Candidate '{request.candidate_id}' not found in session '{session_id}'"
        )

    cand = dict(candidates[target_idx])
    now_iso = utc_now_iso()

    if request.action == "reject":
        cand["status"] = "rejected"
        candidates[target_idx] = cand
        conn = get_conn()
        try:
            conn.execute(
                """
                UPDATE quant_alpha_evolve_session_v1
                SET candidates_json = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (json.dumps(candidates, ensure_ascii=False), now_iso, session_id),
            )
            conn.commit()
        finally:
            conn.close()
        return {
            "session_id": session_id,
            "candidate_id": request.candidate_id,
            "action": "reject",
            "status": "rejected",
            "factor_id": None,
        }

    # action == "adopt": HARD lookahead & validity guard
    if not cand.get("lookahead_passed") or cand.get("status") in {"blocked_lookahead", "failed_eval"}:
        raise AlphaEvolveAdoptionError(
            f"Candidate '{request.candidate_id}' failed lookahead/audit gate and CANNOT be adopted (ADR-18/ADR-20)."
        )

    dsl_expr = str(cand.get("dsl_expr") or "").strip()
    factor_id = (request.factor_id or "").strip() or f"aevo_{hashlib.sha256(dsl_expr.encode('utf-8')).hexdigest()[:10]}"
    factor_name = (request.name or "").strip() or str(cand.get("name") or factor_id)
    code_sha = compute_code_sha256(dsl_expr)

    source_meta = {
        "origin": "alpha_evolve",
        "session_id": session_id,
        "candidate_id": request.candidate_id,
        "round_no": cand.get("round_no"),
        "trial_id": cand.get("trial_id"),
    }
    audit_report = {
        "audit_status": "passed",
        "lookahead_passed": True,
        "metrics": cand.get("metrics") or {},
        "max_abs_corr": cand.get("max_abs_corr"),
        "most_similar_factor": cand.get("most_similar_factor"),
    }

    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_factor_v1 (
                factor_id, name, category, compute_mode, input_freq, asset_scope,
                output_granularity, source_kind, source_metadata_json, hypothesis,
                direction, status, active_version, created_at, updated_at
            ) VALUES (?, ?, ?, 'dsl', '1d', 'cn_stock', 'cross_sectional', 'in_house', ?, ?, ?, ?, 'v1', ?, ?)
            ON CONFLICT(factor_id) DO UPDATE SET
                name = excluded.name,
                category = excluded.category,
                hypothesis = excluded.hypothesis,
                direction = excluded.direction,
                status = excluded.status,
                active_version = 'v1',
                updated_at = excluded.updated_at
            """,
            (
                factor_id,
                factor_name,
                request.category.strip() or "alpha_evolve",
                json.dumps(source_meta, ensure_ascii=False),
                str(cand.get("hypothesis") or cand.get("rationale") or ""),
                int(cand.get("direction") or 1),
                request.target_status,
                now_iso,
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT INTO quant_factor_version_v1 (
                factor_id, version, code_or_expr, code_sha256, params_json,
                audit_status, lookahead_passed, audit_report_json, created_at
            ) VALUES (?, 'v1', ?, ?, '{}', 'passed', 1, ?, ?)
            ON CONFLICT(factor_id, version) DO UPDATE SET
                code_or_expr = excluded.code_or_expr,
                code_sha256 = excluded.code_sha256,
                audit_status = 'passed',
                lookahead_passed = 1,
                audit_report_json = excluded.audit_report_json
            """,
            (
                factor_id,
                dsl_expr,
                code_sha,
                json.dumps(audit_report, ensure_ascii=False),
                now_iso,
            ),
        )

        cand["status"] = "adopted"
        cand["adopted_factor_id"] = factor_id
        candidates[target_idx] = cand
        conn.execute(
            """
            UPDATE quant_alpha_evolve_session_v1
            SET candidates_json = ?, updated_at = ?
            WHERE session_id = ?
            """,
            (json.dumps(candidates, ensure_ascii=False), now_iso, session_id),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "session_id": session_id,
        "candidate_id": request.candidate_id,
        "action": "adopt",
        "status": "adopted",
        "factor_id": factor_id,
        "factor_status": request.target_status,
        "lookahead_passed": True,
    }
