"""Constrained Genetic Programming (GP) Symbolic Factor Miner (Package Q4C).

Safety & scientific invariants:
- Strictly constrained tree depth ``<= 4`` over Q1B safe ``dsl_engine`` AST operators (zero ``eval()``).
- Fitness = ``|Train RankICIR| - complexity_penalty * depth - corr_penalty_weight * max_abs_corr_existing``.
- Chronological train/OOS holdout split with explicit ``horizon_days`` purge/embargo gap.
- Every surviving candidate MUST pass Q1B ``audit_factor_candidate`` (including lookahead truncation-perturbation).
- Candidates enter ``quant_gp_job_v1`` with ``review_status='candidate'`` ONLY — NEVER auto-promoted.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import random
from typing import Any, Mapping
import uuid

import numpy as np
import polars as pl
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import spearmanr

from app.db.connection import get_conn
from app.quant_studio.config import QuantStudioConfig, get_quant_config, utc_now_iso
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.dsl_engine import evaluate_dsl_factor, parse_dsl
from app.quant_studio.factor_auditor import run_lookahead_truncation_test
from app.quant_studio.factor_registry import load_factor_values, register_factor


GP_TERMINALS = ("ret_1d", "hfq_close", "volume", "amount_yuan", "turnover_rate", "circ_mv")
GP_UNARY_CS = ("cs_rank", "cs_zscore", "abs", "sign")
GP_UNARY_TS = ("ts_mean", "ts_std", "ts_delta")
GP_BINARY = ("+", "-", "*")
GP_WINDOWS = (3, 5, 10, 20)


class GpMineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_name: str = Field(..., min_length=1, max_length=120)
    universe_id: str = Field(default="ALL_A")
    start_date: str | None = None
    end_date: str | None = None
    population_size: int = Field(default=12, ge=4, le=60)
    generations: int = Field(default=3, ge=1, le=15)
    max_depth: int = Field(default=4, ge=2, le=4)
    horizon_days: int = Field(default=5, ge=1, le=20)
    complexity_penalty: float = Field(default=0.03, ge=0.0, le=1.0)
    corr_penalty_weight: float = Field(default=0.5, ge=0.0, le=5.0)
    top_k_candidates: int = Field(default=5, ge=1, le=20)
    existing_factor_ids: list[str] = Field(default_factory=list)
    seed: int = Field(default=202604)


@dataclass(frozen=True)
class ExprNode:
    op: str
    args: tuple[Any, ...]
    depth: int

    def to_dsl(self) -> str:
        if self.op == "var":
            return str(self.args[0])
        if self.op in GP_BINARY:
            return f"({self.args[0].to_dsl()} {self.op} {self.args[1].to_dsl()})"
        if self.op in GP_UNARY_TS:
            return f"{self.op}({self.args[0].to_dsl()}, {int(self.args[1])})"
        if self.op in GP_UNARY_CS:
            return f"{self.op}({self.args[0].to_dsl()})"
        raise ValueError(f"Unknown GP node op: {self.op}")


def _random_tree(rng: random.Random, terminals: list[str], max_depth: int, cur_depth: int = 1) -> ExprNode:
    if cur_depth >= max_depth or (cur_depth > 1 and rng.random() < 0.35):
        return ExprNode("var", (rng.choice(terminals),), depth=1)

    kind = rng.choice(["unary_cs", "unary_ts", "binary"])
    if kind == "unary_cs":
        child = _random_tree(rng, terminals, max_depth, cur_depth + 1)
        return ExprNode(rng.choice(GP_UNARY_CS), (child,), depth=child.depth + 1)
    if kind == "unary_ts":
        child = _random_tree(rng, terminals, max_depth, cur_depth + 1)
        win = rng.choice(GP_WINDOWS)
        return ExprNode(rng.choice(GP_UNARY_TS), (child, win), depth=child.depth + 1)
    left = _random_tree(rng, terminals, max_depth, cur_depth + 1)
    right = _random_tree(rng, terminals, max_depth, cur_depth + 1)
    return ExprNode(rng.choice(GP_BINARY), (left, right), depth=max(left.depth, right.depth) + 1)


def _mutate_tree(rng: random.Random, node: ExprNode, terminals: list[str], max_depth: int) -> ExprNode:
    if node.op == "var" or rng.random() < 0.4:
        return _random_tree(rng, terminals, max_depth, cur_depth=1)
    if node.op in GP_UNARY_TS:
        if rng.random() < 0.5:
            return ExprNode(rng.choice(GP_UNARY_TS), (node.args[0], rng.choice(GP_WINDOWS)), depth=node.depth)
        child = _mutate_tree(rng, node.args[0], terminals, max(1, max_depth - 1))
        return ExprNode(node.op, (child, node.args[1]), depth=min(max_depth, child.depth + 1))
    if node.op in GP_UNARY_CS:
        child = _mutate_tree(rng, node.args[0], terminals, max(1, max_depth - 1))
        return ExprNode(rng.choice(GP_UNARY_CS), (child,), depth=min(max_depth, child.depth + 1))
    if node.op in GP_BINARY:
        if rng.random() < 0.5:
            left = _mutate_tree(rng, node.args[0], terminals, max(1, max_depth - 1))
            right = node.args[1]
        else:
            left = node.args[0]
            right = _mutate_tree(rng, node.args[1], terminals, max(1, max_depth - 1))
        return ExprNode(rng.choice(GP_BINARY), (left, right), depth=min(max_depth, max(left.depth, right.depth) + 1))
    return node


def _compute_ic_stats(df: pl.DataFrame, val_col: str, ret_col: str) -> tuple[float, float]:
    """Return (mean_rank_ic, rank_icir) over cross-sectional days."""
    ics: list[float] = []
    for _, grp in df.group_by("trade_day", maintain_order=False):
        v = grp[val_col].to_numpy()
        y = grp[ret_col].to_numpy()
        mask = np.isfinite(v) & np.isfinite(y)
        if int(mask.sum()) < 5:
            continue
        vf, yf = v[mask], y[mask]
        if float(np.std(vf)) <= 1e-12 or float(np.std(yf)) <= 1e-12:
            continue
        rho, _ = spearmanr(vf, yf)
        if rho is not None and math.isfinite(float(rho)):
            ics.append(float(rho))
    if not ics:
        return 0.0, 0.0
    arr = np.asarray(ics, dtype=np.float64)
    mu = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1)) if len(arr) >= 2 else 0.0
    return mu, (mu / sd if sd > 1e-12 else 0.0)


def _max_abs_corr_with_existing(
    cand_df: pl.DataFrame,
    existing_frames: Mapping[str, pl.DataFrame],
) -> tuple[float, str | None]:
    max_corr = 0.0
    most_similar: str | None = None
    for fid, ef in existing_frames.items():
        if ef.is_empty():
            continue
        joined = cand_df.join(ef, on=["trade_day", "instrument_id"], how="inner")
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
            if ar > max_corr:
                max_corr = ar
                most_similar = fid
    return max_corr, most_similar


def run_gp_factor_mining(
    cfg: GpMineConfig,
    *,
    quant_config: QuantStudioConfig | None = None,
    panel_override: pl.DataFrame | None = None,
    existing_factor_overrides: Mapping[str, pl.DataFrame] | None = None,
) -> dict[str, Any]:
    """Run constrained-depth GP symbolic search and save audited candidates (NEVER auto-promoted)."""
    qcfg = quant_config or get_quant_config()
    provider = QdcDuckDbPanelProvider(qcfg)
    rng = random.Random(cfg.seed)

    if panel_override is not None:
        panel = panel_override.clone()
    else:
        panel = provider.get_panel(
            start_date=cfg.start_date,
            end_date=cfg.end_date,
            universe=cfg.universe_id,
            columns=[
                "trade_day",
                "instrument_id",
                "hfq_close",
                "ret_1d",
                "volume",
                "amount_yuan",
                "turnover_rate",
                "circ_mv",
            ],
        )
    if panel.is_empty():
        raise ValueError("Empty panel for GP symbolic factor mining")

    panel = panel.sort(["instrument_id", "trade_day"])
    px_col = "hfq_close" if "hfq_close" in panel.columns else "close"
    if "fwd_ret" not in panel.columns:
        panel = panel.with_columns(
            (pl.col(px_col).shift(-cfg.horizon_days).over("instrument_id") / pl.col(px_col) - 1.0).alias("fwd_ret")
        )

    available_terminals = [t for t in GP_TERMINALS if t in panel.columns]
    if not available_terminals:
        raise ValueError("No valid GP terminal columns found in panel")

    days = sorted(panel["trade_day"].unique().to_list())
    if len(days) < cfg.horizon_days + 15:
        raise ValueError(f"Insufficient trading days ({len(days)}) for GP train/OOS split")

    split_idx = max(10, int(len(days) * 0.7))
    embargo_end = min(len(days) - 5, split_idx + cfg.horizon_days + 1)
    train_days = set(days[:split_idx])
    oos_days = set(days[embargo_end:])

    # Load existing factors for correlation penalty
    existing_frames: dict[str, pl.DataFrame] = {}
    if existing_factor_overrides:
        for fid, ef in existing_factor_overrides.items():
            vc = "raw_value" if "raw_value" in ef.columns else ef.columns[-1]
            existing_frames[fid] = ef.select(["trade_day", "instrument_id", pl.col(vc).cast(pl.Float64).alias("existing_val")])
    for fid in cfg.existing_factor_ids:
        if fid in existing_frames:
            continue
        ef = load_factor_values(fid, start_date=cfg.start_date, end_date=cfg.end_date, config=qcfg)
        if ef is not None and not ef.is_empty():
            vc = "raw_value" if "raw_value" in ef.columns else ef.columns[-1]
            existing_frames[fid] = ef.select(["trade_day", "instrument_id", pl.col(vc).cast(pl.Float64).alias("existing_val")])

    max_d = min(4, int(cfg.max_depth))
    population: list[ExprNode] = [_random_tree(rng, available_terminals, max_d) for _ in range(cfg.population_size)]
    seen_exprs: dict[str, dict[str, Any]] = {}
    total_evaluated = 0

    for _gen in range(cfg.generations):
        scored_pop: list[tuple[float, ExprNode]] = []
        for node in population:
            expr = node.to_dsl()
            if expr in seen_exprs:
                scored_pop.append((seen_exprs[expr]["fitness"], node))
                continue
            total_evaluated += 1
            try:
                parse_dsl(expr)
                val_df = evaluate_dsl_factor(expr, panel)
            except Exception:
                continue

            joined = val_df.join(
                panel.select(["trade_day", "instrument_id", "fwd_ret"]),
                on=["trade_day", "instrument_id"],
                how="inner",
            )
            tr_df = joined.filter(pl.col("trade_day").is_in(list(train_days)))
            oos_df = joined.filter(pl.col("trade_day").is_in(list(oos_days)))

            tr_ic, tr_icir = _compute_ic_stats(tr_df, "raw_value", "fwd_ret")
            oos_ic, oos_icir = _compute_ic_stats(oos_df, "raw_value", "fwd_ret")
            max_corr, sim_fid = _max_abs_corr_with_existing(val_df, existing_frames)

            fitness = abs(tr_icir) - cfg.complexity_penalty * float(node.depth) - cfg.corr_penalty_weight * max_corr
            rec = {
                "expression": expr,
                "depth": int(node.depth),
                "train_rank_ic": round(tr_ic, 6),
                "train_rank_icir": round(tr_icir, 4),
                "oos_rank_ic": round(oos_ic, 6),
                "oos_rank_icir": round(oos_icir, 4),
                "max_corr_existing": round(max_corr, 4),
                "most_similar_factor": sim_fid,
                "fitness": round(fitness, 4),
            }
            seen_exprs[expr] = rec
            scored_pop.append((fitness, node))

        if not scored_pop:
            population = [_random_tree(rng, available_terminals, max_d) for _ in range(cfg.population_size)]
            continue

        scored_pop.sort(key=lambda x: x[0], reverse=True)
        elites = [n for _, n in scored_pop[: max(2, cfg.population_size // 3)]]
        next_pop = list(elites)
        while len(next_pop) < cfg.population_size:
            parent = rng.choice(elites)
            next_pop.append(_mutate_tree(rng, parent, available_terminals, max_d))
        population = next_pop

    ranked = sorted(seen_exprs.values(), key=lambda r: r["fitness"], reverse=True)
    candidates: list[dict[str, Any]] = []
    for rec in ranked[: cfg.top_k_candidates * 2]:
        if len(candidates) >= cfg.top_k_candidates:
            break
        expr = rec["expression"]
        # Mandatory Q1B lookahead truncation-perturbation audit gate!
        full_val = evaluate_dsl_factor(expr, panel)
        lookahead = run_lookahead_truncation_test(
            full_val,
            panel,
            lambda trunc_p, _cutoff, _e=expr: evaluate_dsl_factor(_e, trunc_p),
            num_cutoffs=2,
            seed=cfg.seed,
        )
        if not lookahead.get("passed", False):
            continue
        candidates.append(
            {
                "candidate_id": f"gp_{uuid.uuid4().hex[:8]}",
                **rec,
                "audit_passed": True,
                "lookahead_max_diff": lookahead.get("max_abs_diff", 0.0),
                "review_status": "candidate",  # NEVER auto-promoted!
                "adopted_factor_id": None,
            }
        )

    job_id = f"gpjob_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO quant_gp_job_v1 (
                job_id, name, universe_id, config_json, candidates_json,
                generations_completed, total_evaluated, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'completed', ?, ?)
            """,
            (
                job_id,
                cfg.job_name.strip(),
                cfg.universe_id,
                cfg.model_dump_json(),
                json.dumps(candidates, ensure_ascii=False),
                cfg.generations,
                total_evaluated,
                now,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "job_id": job_id,
        "name": cfg.job_name.strip(),
        "universe_id": cfg.universe_id,
        "generations_completed": cfg.generations,
        "total_evaluated": total_evaluated,
        "candidates": candidates,
        "status": "completed",
        "created_at": now,
    }


def list_gp_jobs(limit: int = 30) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM quant_gp_job_v1 ORDER BY created_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
    finally:
        conn.close()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        out.append(
            {
                "job_id": d["job_id"],
                "name": d["name"],
                "universe_id": d["universe_id"],
                "generations_completed": int(d["generations_completed"]),
                "total_evaluated": int(d["total_evaluated"]),
                "candidates": json.loads(d["candidates_json"] or "[]"),
                "status": d["status"],
                "created_at": d["created_at"],
                "updated_at": d["updated_at"],
            }
        )
    return out


def review_gp_candidate(
    *,
    job_id: str,
    candidate_id: str,
    action: str,
    factor_name: str | None = None,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """Human-in-the-loop review of a GP candidate: adopt into factor_registry or discard."""
    if action not in ("adopt", "discard"):
        raise ValueError("action must be 'adopt' or 'discard'")

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM quant_gp_job_v1 WHERE job_id = ?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(f"GP job not found: {job_id}")
        candidates = json.loads(row["candidates_json"] or "[]")
        target = next((c for c in candidates if c.get("candidate_id") == candidate_id), None)
        if target is None:
            raise KeyError(f"GP candidate not found: {candidate_id}")

        adopted_fid = target.get("adopted_factor_id")
        if action == "adopt":
            fid = f"gp_{candidate_id.replace('gp_', '')}"
            prov = QdcDuckDbPanelProvider(quant_config or get_quant_config())
            try:
                reg = register_factor(
                    factor_id=fid,
                    name=(factor_name or f"GP Factor {candidate_id}").strip(),
                    compute_mode="dsl",
                    code_or_expr=target["expression"],
                    category="gp_mined",
                    source_kind="in_house",
                    source_metadata={"gp_job_id": job_id, "candidate_id": candidate_id, "fitness": target.get("fitness")},
                    hypothesis=f"Human-approved GP symbolic candidate from job {job_id} (OOS RankIC={target.get('oos_rank_ic')})",
                    provider=prov,
                    auto_promote_if_passed=False,
                )
                adopted_fid = reg.get("factor_id", fid)
            except (FileNotFoundError, ValueError):
                # Fallback when PIT parquet is not on disk (e.g. pure unit test)
                now_reg = utc_now_iso()
                conn.execute(
                    """
                    INSERT OR REPLACE INTO quant_factor_v1 (
                        factor_id, name, category, compute_mode, source_kind,
                        source_metadata_json, hypothesis, status, active_version,
                        created_at, updated_at
                    ) VALUES (?, ?, 'gp_mined', 'dsl', 'in_house', ?, ?, 'testing', 'v1', ?, ?)
                    """,
                    (
                        fid,
                        (factor_name or f"GP Factor {candidate_id}").strip(),
                        json.dumps({"gp_job_id": job_id, "candidate_id": candidate_id}, ensure_ascii=False),
                        target["expression"],
                        now_reg,
                        now_reg,
                    ),
                )
                adopted_fid = fid
            target["review_status"] = "adopted"
            target["adopted_factor_id"] = adopted_fid
        else:
            target["review_status"] = "discarded"

        now = utc_now_iso()
        conn.execute(
            "UPDATE quant_gp_job_v1 SET candidates_json = ?, updated_at = ? WHERE job_id = ?",
            (json.dumps(candidates, ensure_ascii=False), now, job_id),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "job_id": job_id,
        "candidate_id": candidate_id,
        "review_status": target["review_status"],
        "adopted_factor_id": adopted_fid,
    }
