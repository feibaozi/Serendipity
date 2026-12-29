"""Immutable Trial Counter ledger & Deflated Sharpe Ratio (DSR) calculator (Package Q2C).

Implements Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio combined with
ADR-19 Sample-Adequacy Guard, backed by the append-only ``quant_trial_ledger_v1`` table.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any
import uuid

import numpy as np
from scipy.stats import norm

from app.db.connection import get_conn
from app.quant_studio.config import utc_now_iso
from app.quant_studio.contracts import classify_sample_adequacy

EULER_GAMMA = 0.5772156649015329


def compute_deflated_sharpe_ratio(
    *,
    sharpe_annual: float,
    trading_days: int,
    n_trials: int,
    returns_skew: float = 0.0,
    returns_kurtosis: float = 3.0,
    trial_sharpe_std_annual: float | None = None,
) -> dict[str, Any]:
    """Compute Deflated Sharpe Ratio probability ``DSR in [0, 1]``.

    As ``n_trials`` increases, the expected maximum null Sharpe ``SR0`` strictly increases,
    so ``dsr_probability`` strictly decreases for the same observed Sharpe.
    """
    t = max(2, int(trading_days))
    n = max(1, int(n_trials))
    sr_daily = float(sharpe_annual) / math.sqrt(252.0)

    # Cross-trial Sharpe dispersion (Bailey & Lopez de Prado 2014):
    # Use actual empirical dispersion across the strategy family's trials, with a small 0.08 floor
    # so identical repeated runs still preserve strict monotonic multiple-testing decay without
    # artificially inflating flat parameter plateaus by 7x.
    eff_std_ann = max(float(trial_sharpe_std_annual or 0.0), 0.08)
    sr_std_daily = eff_std_ann / math.sqrt(252.0)

    if n <= 1:
        sr0_daily = 0.0
    else:
        p1 = min(1.0 - 1e-12, max(1e-12, 1.0 - 1.0 / float(n)))
        p2 = min(1.0 - 1e-12, max(1e-12, 1.0 - 1.0 / (float(n) * math.e)))
        z_max = (1.0 - EULER_GAMMA) * float(norm.ppf(p1)) + EULER_GAMMA * float(norm.ppf(p2))
        sr0_daily = max(0.0, sr_std_daily * z_max)

    # Non-normal Sharpe estimator variance (Lo 2002 / Bailey & Lopez de Prado 2014)
    skew = float(returns_skew) if math.isfinite(returns_skew) else 0.0
    kurt = float(returns_kurtosis) if math.isfinite(returns_kurtosis) else 3.0
    denom_inner = 1.0 - skew * sr_daily + ((kurt - 1.0) / 4.0) * (sr_daily ** 2)
    denom_inner = max(1e-6, denom_inner)
    sr_se = math.sqrt(denom_inner / float(t - 1))

    z_score = (sr_daily - sr0_daily) / max(sr_se, 1e-12)
    dsr_prob = float(norm.cdf(z_score))
    adequacy = classify_sample_adequacy(t)

    return {
        "n_trials": n,
        "observed_sharpe_annual": round(float(sharpe_annual), 4),
        "expected_max_null_sharpe_annual": round(sr0_daily * math.sqrt(252.0), 4),
        "dsr_z_score": round(float(z_score), 4),
        "dsr_probability": round(dsr_prob, 6),
        "sample_adequacy": adequacy,
    }


def record_backtest_trial(
    *,
    strategy_family_id: str,
    run_id: str | None = None,
    eval_run_id: str | None = None,
    trial_kind: str = "backtest",
    params: dict[str, Any] | None = None,
    sharpe_annual: float = 0.0,
    returns_skew: float = 0.0,
    returns_kurtosis: float = 3.0,
    trading_days: int = 0,
    meta: dict[str, Any] | None = None,
    conn: Any | None = None,
) -> dict[str, Any]:
    """Append an immutable trial row to ``quant_trial_ledger_v1`` and compute updated DSR."""
    own_conn = conn is None
    c = conn if conn is not None else get_conn()
    try:
        prev_rows = c.execute(
            "SELECT sharpe_annual FROM quant_trial_ledger_v1 WHERE strategy_family_id = ?",
            (strategy_family_id,),
        ).fetchall()
        prev_sharpes = [
            float(r["sharpe_annual"])
            for r in prev_rows
            if r["sharpe_annual"] is not None and math.isfinite(float(r["sharpe_annual"]))
        ]
        all_sharpes = prev_sharpes + [float(sharpe_annual)]
        n_trials = len(prev_rows) + 1
        sr_std = float(np.std(all_sharpes, ddof=1)) if len(all_sharpes) >= 2 else None

        dsr_info = compute_deflated_sharpe_ratio(
            sharpe_annual=sharpe_annual,
            trading_days=max(2, trading_days),
            n_trials=n_trials,
            returns_skew=returns_skew,
            returns_kurtosis=returns_kurtosis,
            trial_sharpe_std_annual=sr_std,
        )

        params_canon = json.dumps(params or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        params_hash = hashlib.sha256(params_canon.encode("utf-8")).hexdigest()
        trial_id = f"trl_{uuid.uuid4().hex[:12]}"
        adequacy_level = str(dsr_info["sample_adequacy"]["level"])
        now = utc_now_iso()

        c.execute(
            """
            INSERT INTO quant_trial_ledger_v1 (
                trial_id, strategy_family_id, run_id, eval_run_id, trial_kind,
                params_hash, sharpe_annual, returns_skew, returns_kurtosis,
                trading_days, sample_adequacy, dsr_probability, meta_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trial_id,
                strategy_family_id,
                run_id,
                eval_run_id,
                trial_kind,
                params_hash,
                round(float(sharpe_annual), 6),
                round(float(returns_skew), 6),
                round(float(returns_kurtosis), 6),
                int(trading_days),
                adequacy_level,
                dsr_info["dsr_probability"],
                json.dumps(meta or {}, ensure_ascii=False),
                now,
            ),
        )
        if own_conn:
            c.commit()

        return {
            "trial_id": trial_id,
            "strategy_family_id": strategy_family_id,
            "run_id": run_id,
            "params_hash": params_hash,
            "ledger_immutable": True,
            **dsr_info,
        }
    finally:
        if own_conn:
            c.close()


def get_trial_ledger_summary(
    strategy_family_id: str,
    *,
    limit: int = 50,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Read immutable trial history & dynamically recompute current DSR for a strategy family."""
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT * FROM quant_trial_ledger_v1
            WHERE strategy_family_id = ?
            ORDER BY created_at DESC
            """,
            (strategy_family_id,),
        ).fetchall()
        run_kpi_row = (
            conn.execute(
                "SELECT trading_days, kpi_json FROM quant_backtest_run_v1 WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if run_id
            else None
        )
    finally:
        conn.close()

    n_trials = len(rows)
    items = []
    all_sharpes: list[float] = []
    for r in rows:
        sr_val = r["sharpe_annual"]
        if sr_val is not None and math.isfinite(float(sr_val)):
            all_sharpes.append(float(sr_val))
    for r in rows[:limit]:
        d = dict(r)
        d["meta"] = json.loads(d.pop("meta_json", "{}") or "{}")
        items.append(d)

    # Pick representative observation to evaluate against the full family's trial count & empirical dispersion:
    # 1) Explicit run_id if provided (preferring its real backtest KPIs);
    # 2) Otherwise latest non-param_sweep backtest row (never let a 2D heatmap corner cell hijack the headline);
    # 3) Otherwise the highest-Sharpe row in the family (or latest row).
    ref_sharpe: float | None = None
    ref_skew = 0.0
    ref_kurt = 3.0
    ref_days = 0

    if run_kpi_row is not None:
        rkpi = json.loads(run_kpi_row["kpi_json"] or "{}")
        sr_cand = rkpi.get("sharpe_annual") if rkpi.get("sharpe_annual") is not None else rkpi.get("sharpe")
        if sr_cand is not None and math.isfinite(float(sr_cand)):
            ref_sharpe = float(sr_cand)
            ref_skew = float(rkpi.get("returns_skew") or 0.0)
            ref_kurt = float(rkpi.get("returns_kurtosis") or 3.0)
            ref_days = int(run_kpi_row["trading_days"] or rkpi.get("trading_days") or 0)

    if ref_sharpe is None and rows:
        matched_row = None
        if run_id:
            matched_row = next((r for r in rows if str(r["run_id"] or "") == str(run_id)), None)
        if matched_row is None:
            matched_row = next((r for r in rows if str(r["trial_kind"] or "") != "param_sweep"), None)
        if matched_row is None:
            matched_row = max(
                rows,
                key=lambda r: float(r["sharpe_annual"]) if r["sharpe_annual"] is not None else -1e9,
            )
        if matched_row["sharpe_annual"] is not None and math.isfinite(float(matched_row["sharpe_annual"])):
            ref_sharpe = float(matched_row["sharpe_annual"])
            ref_skew = float(matched_row["returns_skew"] or 0.0)
            ref_kurt = float(matched_row["returns_kurtosis"] or 3.0)
            ref_days = int(matched_row["trading_days"] or 0)

    sr_std = float(np.std(all_sharpes, ddof=1)) if len(all_sharpes) >= 2 else None
    if ref_sharpe is not None and n_trials > 0:
        recomputed = compute_deflated_sharpe_ratio(
            sharpe_annual=ref_sharpe,
            trading_days=max(2, ref_days),
            n_trials=n_trials,
            returns_skew=ref_skew,
            returns_kurtosis=ref_kurt,
            trial_sharpe_std_annual=sr_std,
        )
        latest_dsr: float | None = float(recomputed["dsr_probability"])
        latest_sr: float | None = round(ref_sharpe, 6)
        sample_adq = recomputed["sample_adequacy"]
        expected_max_null_sr: float | None = float(recomputed["expected_max_null_sharpe_annual"])
    else:
        latest = items[0] if items else None
        latest_dsr = latest["dsr_probability"] if latest else None
        latest_sr = latest["sharpe_annual"] if latest else None
        sample_adq = classify_sample_adequacy(int(latest["trading_days"])) if latest else classify_sample_adequacy(0)
        expected_max_null_sr = None

    return {
        "strategy_family_id": strategy_family_id,
        "n_trials": n_trials,
        "latest_dsr_probability": latest_dsr,
        "latest_sharpe_annual": latest_sr,
        "empirical_sharpe_std_annual": round(sr_std, 4) if sr_std is not None else None,
        "expected_max_null_sharpe_annual": expected_max_null_sr,
        "sample_adequacy": sample_adq,
        "ledger_immutable": True,
        "trials": items,
    }
