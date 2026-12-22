"""Core unit tests for SOP 16 Package Q6C: Hypothesis-Driven LLM Factor Evolution Loop.

Strictly offline & zero paid LLM calls (llm_calls=0) via injected mock_transport.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api.quant_studio import (
    api_copilot_evolve_adopt,
    api_copilot_evolve_create_session,
    api_copilot_evolve_list_sessions,
    api_copilot_evolve_step,
)
from app.db.connection import get_conn, init_db
from app.quant_studio.alpha_evolve import (
    AlphaEvolveAdoptRequest,
    AlphaEvolveAdoptionError,
    AlphaEvolveLimitError,
    AlphaEvolveSessionCreateRequest,
    AlphaEvolveStepRequest,
    adopt_evolve_candidate,
    create_evolve_session,
    step_evolve_round,
)
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.copilot_gateway import CopilotPermissionError
from app.quant_studio.dsl_engine import evaluate_dsl_factor


pytestmark = pytest.mark.core


def _make_synthetic_panel(n_days: int = 30, n_stocks: int = 12) -> pl.DataFrame:
    rng = np.random.default_rng(123)
    days = [f"2026-01-{d + 1:02d}" for d in range(n_days)]
    instruments = [f"{600100 + i:06d}.XSHG" for i in range(n_stocks)]
    rows: list[dict[str, Any]] = []
    for inst in instruments:
        price = 15.0 + float(rng.uniform(0, 30))
        for day in days:
            ret = float(rng.normal(0.0005, 0.02))
            price = max(1.0, price * (1.0 + ret))
            rows.append(
                {
                    "trade_day": day,
                    "instrument_id": inst,
                    "open": price * 0.996,
                    "high": price * 1.015,
                    "low": price * 0.985,
                    "close": price,
                    "hfq_close": price,
                    "volume": float(rng.uniform(1e5, 8e6)),
                    "amount": float(rng.uniform(1e6, 8e7)),
                    "ret_1d": ret,
                    "turnover_free": float(rng.uniform(0.5, 9.0)),
                    "market_cap": float(rng.uniform(5e9, 1e11)),
                    "pb": float(rng.uniform(0.8, 5.0)),
                    "pe_ttm": float(rng.uniform(8.0, 35.0)),
                    "is_tradable": True,
                }
            )
    return pl.DataFrame(rows).sort(["instrument_id", "trade_day"])


def _isolated_quant_cfg(tmp_path) -> QuantStudioConfig:
    return QuantStudioConfig(
        qdc_root=tmp_path / "empty_qdc",
        quant_lake_root=tmp_path / "quant_lake",
        market_db_path=None,
        app_db_path=tmp_path / "isolated-v2.db",
    )


def test_evolve_max_rounds_hard_cap_400_and_confirm_403() -> None:
    init_db()

    # max_rounds > 100 must return HTTP 400
    bad_req = AlphaEvolveSessionCreateRequest(
        name="Too Many Rounds",
        research_goal="Test hard round cap",
        max_rounds=101,
    )
    with pytest.raises(AlphaEvolveLimitError):
        create_evolve_session(bad_req)
    with pytest.raises(HTTPException) as exc400:
        api_copilot_evolve_create_session(bad_req)
    assert exc400.value.status_code == 400

    # Valid session created
    sess = api_copilot_evolve_create_session(
        AlphaEvolveSessionCreateRequest(
            name="Valid Session",
            research_goal="Explore short-term reversal with volume confirmation",
            max_rounds=2,
        )
    )
    assert sess["max_rounds"] == 2
    listed = api_copilot_evolve_list_sessions(limit=10)
    assert listed["count"] == 1

    # Step without confirm_paid_llm=True must return HTTP 403
    step_req = AlphaEvolveStepRequest(confirm_paid_llm=False)
    with pytest.raises(CopilotPermissionError):
        step_evolve_round(sess["session_id"], step_req, mock_transport=lambda r: {"json": {}})
    with pytest.raises(HTTPException) as exc403:
        api_copilot_evolve_step(sess["session_id"], step_req)
    assert exc403.value.status_code == 403


def test_evolve_full_loop_trial_ledger_dedup_lookahead_and_adoption(tmp_path) -> None:
    init_db()
    panel = _make_synthetic_panel()
    cfg = _isolated_quant_cfg(tmp_path)

    # Pre-existing validated factor in library for correlation deduplication test
    existing_df = evaluate_dsl_factor("Cs_Rank(Ts_Mean(turnover_free, 5))", panel)
    existing_refs = {"existing_turnover_5d": existing_df}

    sess = create_evolve_session(
        AlphaEvolveSessionCreateRequest(
            name="Reversal & Liquidity Evolution",
            research_goal="Find low-turnover short-term reversal alpha",
            initial_hypothesis="Stocks with short-term negative returns and moderate turnover mean-revert.",
            max_rounds=2,
            candidates_per_round=2,
            corr_dedup_threshold=0.85,
        )
    )
    sid = sess["session_id"]
    family_id = sess["strategy_family_id"]

    seen_prompts: list[dict[str, Any]] = []

    def _mock_evolve(req: dict[str, Any]) -> dict[str, Any]:
        payload = json.loads(req["messages"][1]["content"])
        seen_prompts.append(payload)
        rno = payload["next_round_no"]
        if rno == 1:
            return {
                "json": {
                    "round_hypothesis": "Round 1: test 5d return reversal vs 5d turnover rank",
                    "candidates": [
                        {
                            "name": "5D Return Reversal",
                            "dsl_expr": "Neg(Cs_Rank(Ts_Mean(ret_1d, 5)))",
                            "rationale": "Short-term return reversal",
                            "direction": 1,
                        },
                        {
                            "name": "Duplicate Turnover Rank",
                            "dsl_expr": "Cs_Rank(Ts_Mean(turnover_free, 5))",
                            "rationale": "Identical to existing library factor",
                            "direction": -1,
                        },
                    ],
                },
                "usage": {"prompt_tokens": 180, "completion_tokens": 90},
            }
        # Round 2: intentionally propose a lookahead-leaking Global_Mean expression
        return {
            "json": {
                "round_hypothesis": "Round 2: test global demeaned close (should be blocked)",
                "candidates": [
                    {
                        "name": "Sneaky Global Mean",
                        "dsl_expr": "close - Global_Mean(close)",
                        "rationale": "Intentionally leaks future close via Global_Mean",
                        "direction": 1,
                    }
                ],
            },
            "usage": {"prompt_tokens": 220, "completion_tokens": 70},
        }

    # --- Round 1 ---
    r1 = step_evolve_round(
        sid,
        AlphaEvolveStepRequest(confirm_paid_llm=True, user_guidance="Focus on causal reversal"),
        mock_transport=_mock_evolve,
        panel_override=panel,
        existing_factor_overrides=existing_refs,
        quant_config=cfg,
    )
    assert r1["round_no"] == 1
    assert r1["trials_added"] == 2
    assert r1["total_trials"] == 2
    assert r1["auto_promoted_to_validated"] is False
    assert len(r1["candidates"]) == 2

    clean_cand = r1["candidates"][0]
    dup_cand = r1["candidates"][1]
    assert clean_cand["lookahead_passed"] is True
    assert clean_cand["status"] == "candidate"
    assert dup_cand["lookahead_passed"] is True
    assert dup_cand["redundant"] is True
    assert dup_cand["status"] == "redundant"
    assert dup_cand["most_similar_factor"] == "existing_turnover_5d"
    assert dup_cand["max_abs_corr"] >= 0.99

    # Verify immutable quant_trial_ledger_v1 has exact count = 2, and validated factors = 0
    conn = get_conn()
    try:
        ledger_cnt_1 = conn.execute(
            "SELECT COUNT(*) FROM quant_trial_ledger_v1 WHERE strategy_family_id = ?",
            (family_id,),
        ).fetchone()[0]
        val_cnt_before = conn.execute(
            "SELECT COUNT(*) FROM quant_factor_v1 WHERE status = 'validated'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert ledger_cnt_1 == 2
    assert val_cnt_before == 0

    # --- Round 2 ---
    r2 = step_evolve_round(
        sid,
        AlphaEvolveStepRequest(confirm_paid_llm=True),
        mock_transport=_mock_evolve,
        panel_override=panel,
        existing_factor_overrides=existing_refs,
        quant_config=cfg,
    )
    # Round 2 prompt MUST contain Round 1 feedback
    assert len(seen_prompts[1]["previous_rounds_feedback"]) == 1
    assert r2["round_no"] == 2
    assert r2["session_status"] == "completed"
    assert r2["trials_added"] == 1
    assert r2["total_trials"] == 3

    leaky_cand = r2["candidates"][0]
    assert leaky_cand["lookahead_passed"] is False
    assert leaky_cand["status"] == "blocked_lookahead"

    # Verify quant_trial_ledger_v1 incremented to 3
    conn = get_conn()
    try:
        ledger_cnt_2 = conn.execute(
            "SELECT COUNT(*) FROM quant_trial_ledger_v1 WHERE strategy_family_id = ?",
            (family_id,),
        ).fetchone()[0]
    finally:
        conn.close()
    assert ledger_cnt_2 == 3

    # --- Round 3 (exceeds max_rounds=2) must return HTTP 400 ---
    with pytest.raises(AlphaEvolveLimitError):
        step_evolve_round(
            sid,
            AlphaEvolveStepRequest(confirm_paid_llm=True),
            mock_transport=_mock_evolve,
            panel_override=panel,
            quant_config=cfg,
        )
    with pytest.raises(HTTPException) as exc_limit:
        api_copilot_evolve_step(sid, AlphaEvolveStepRequest(confirm_paid_llm=True))
    assert exc_limit.value.status_code == 400

    # --- Adopting lookahead-blocked candidate must return HTTP 400 ---
    with pytest.raises(AlphaEvolveAdoptionError):
        adopt_evolve_candidate(
            sid,
            AlphaEvolveAdoptRequest(candidate_id=leaky_cand["candidate_id"], action="adopt"),
        )
    with pytest.raises(HTTPException) as exc_adopt:
        api_copilot_evolve_adopt(
            sid,
            AlphaEvolveAdoptRequest(candidate_id=leaky_cand["candidate_id"], action="adopt"),
        )
    assert exc_adopt.value.status_code == 400

    # --- Rejecting redundant candidate works ---
    rej = adopt_evolve_candidate(
        sid,
        AlphaEvolveAdoptRequest(candidate_id=dup_cand["candidate_id"], action="reject"),
    )
    assert rej["status"] == "rejected"

    # --- Explicitly adopting clean candidate registers it as validated ---
    adopted = api_copilot_evolve_adopt(
        sid,
        AlphaEvolveAdoptRequest(
            candidate_id=clean_cand["candidate_id"],
            action="adopt",
            factor_id="aevo_rev_5d_test",
            target_status="validated",
        ),
    )
    assert adopted["status"] == "adopted"
    assert adopted["factor_id"] == "aevo_rev_5d_test"
    assert adopted["lookahead_passed"] is True

    conn = get_conn()
    try:
        val_cnt_after = conn.execute(
            "SELECT COUNT(*) FROM quant_factor_v1 WHERE status = 'validated'"
        ).fetchone()[0]
    finally:
        conn.close()
    assert val_cnt_after == 1
