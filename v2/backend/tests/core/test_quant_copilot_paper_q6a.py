"""Core unit tests for SOP 16 Package Q6A: Copilot Gateway & Paper-to-Factor Compiler.

Strictly offline & zero paid LLM calls (llm_calls=0) via injected mock_transport.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import HTTPException
import numpy as np
import polars as pl
import pytest

from app.api.quant_studio import api_copilot_paper_to_factor, api_copilot_runs, api_copilot_status
from app.db.connection import get_conn, init_db
from app.llm.slot_health import clear_runtime_slot_overrides, get_llm_slot_health
from app.quant_studio.config import QuantStudioConfig
from app.quant_studio.copilot_gateway import (
    CopilotGateway,
    CopilotPermissionError,
    CopilotTransportError,
    list_copilot_runs,
    record_copilot_run,
    set_default_mock_transport,
)
from app.quant_studio.paper_to_factor import (
    PaperToFactorRequest,
    compile_paper_to_factor,
)


pytestmark = pytest.mark.core


class _FakeHttpError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _make_synthetic_panel(n_days: int = 25, n_stocks: int = 8) -> pl.DataFrame:
    rng = np.random.default_rng(42)
    days = [f"2026-01-{d + 1:02d}" for d in range(n_days)]
    instruments = [f"{600000 + i:06d}.XSHG" for i in range(n_stocks)]
    rows: list[dict[str, Any]] = []
    for inst in instruments:
        price = 10.0 + float(rng.uniform(0, 20))
        for day in days:
            ret = float(rng.normal(0.001, 0.02))
            price = max(1.0, price * (1.0 + ret))
            rows.append(
                {
                    "trade_day": day,
                    "instrument_id": inst,
                    "open": price * 0.995,
                    "high": price * 1.015,
                    "low": price * 0.985,
                    "close": price,
                    "volume": float(rng.uniform(1e5, 5e6)),
                    "amount": float(rng.uniform(1e6, 5e7)),
                    "ret_1d": ret,
                    "turnover_free": float(rng.uniform(0.5, 8.0)),
                    "market_cap": float(rng.uniform(5e9, 1e11)),
                    "pb": float(rng.uniform(0.8, 6.0)),
                    "pe_ttm": float(rng.uniform(8.0, 40.0)),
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


def test_confirm_paid_llm_required_returns_403(tmp_path) -> None:
    init_db()
    panel = _make_synthetic_panel()
    cfg = _isolated_quant_cfg(tmp_path)

    gw = CopilotGateway(provider="deepseek", mock_transport=lambda req: {"json": {"ok": True}})
    with pytest.raises(CopilotPermissionError):
        gw.invoke_json(
            task_type="paper_to_factor",
            system_prompt="sys",
            user_prompt="usr",
            confirm_paid_llm=False,
        )

    req = PaperToFactorRequest(
        paper_text="20-day momentum factor based on daily returns",
        confirm_paid_llm=False,
    )
    with pytest.raises(CopilotPermissionError):
        compile_paper_to_factor(req, mock_transport=lambda r: {"json": {}}, panel=panel, config=cfg)

    with pytest.raises(HTTPException) as exc_info:
        api_copilot_paper_to_factor(req)
    assert exc_info.value.status_code == 403


def test_paper_to_factor_self_repair_on_invalid_field(tmp_path) -> None:
    init_db()
    clear_runtime_slot_overrides()
    panel = _make_synthetic_panel()
    cfg = _isolated_quant_cfg(tmp_path)

    seen_prompts: list[dict[str, Any]] = []

    def _mock_transport(req: dict[str, Any]) -> dict[str, Any]:
        seen_prompts.append(req)
        call_no = len(seen_prompts)
        if call_no == 1:
            # Round 1: intentionally output an invalid field name
            return {
                "json": {
                    "compute_mode": "dsl",
                    "code_or_expr": "Cs_Rank(Ts_Mean(non_existent_magic_col, 5))",
                    "name": "Broken Field Momentum",
                    "category": "momentum",
                    "hypothesis": "5-day average return momentum",
                    "direction": 1,
                    "provenance": {"paper_title": "Test Momentum Paper", "year": 2024},
                },
                "usage": {"prompt_tokens": 120, "completion_tokens": 45},
            }
        # Round 2: repaired to valid PIT column ret_1d
        return {
            "json": {
                "compute_mode": "dsl",
                "code_or_expr": "Cs_Rank(Ts_Mean(ret_1d, 5))",
                "name": "5D Return Momentum",
                "category": "momentum",
                "hypothesis": "Cross-sectional rank of 5-day rolling mean daily return",
                "direction": 1,
                "provenance": {"paper_title": "Test Momentum Paper", "year": 2024},
            },
            "usage": {"prompt_tokens": 180, "completion_tokens": 50},
        }

    req = PaperToFactorRequest(
        paper_text="Cross-sectional rank of 5-day average daily return.",
        paper_title="Test Momentum Paper",
        year=2024,
        preferred_mode="dsl",
        confirm_paid_llm=True,
        max_repair_rounds=2,
    )
    result = compile_paper_to_factor(req, mock_transport=_mock_transport, panel=panel, config=cfg)

    assert len(seen_prompts) == 2
    # Verify real 60+ DSL operators were injected in the system prompt
    sys_prompt = seen_prompts[0]["messages"][0]["content"]
    assert "Ts_Mean(x, d)" in sys_prompt
    assert "Cs_Rank(x)" in sys_prompt
    assert result["dictionary_meta"]["dsl_operator_count"] >= 60

    # Verify self-repair succeeded and deterministic error was fed back
    assert result["status"] == "succeeded"
    assert result["repair_rounds"] == 1
    assert len(result["repair_history"]) == 1
    assert "non_existent_magic_col" in result["repair_history"][0]["error"]
    assert result["lookahead_passed"] is True
    assert result["audit_status"] in {"passed", "warning"}
    assert result["lifecycle_status"] == "draft"
    assert result["requires_human_review"] is True
    assert result["can_register_as_validated"] is False
    assert result["draft"]["code_or_expr"] == "Cs_Rank(Ts_Mean(ret_1d, 5))"
    assert result["execution"]["is_mock"] is True
    assert result["execution"]["prompt_tokens"] == 300

    # Verify audit row persisted in quant_copilot_run_v1
    runs = list_copilot_runs(limit=10, task_type="paper_to_factor")
    assert len(runs) == 1
    assert runs[0]["run_id"] == result["copilot_run_id"]
    assert runs[0]["repair_rounds"] == 1
    assert runs[0]["status"] == "succeeded"


def test_paper_to_factor_lookahead_shift_minus_1_blocked(tmp_path) -> None:
    init_db()
    clear_runtime_slot_overrides()
    panel = _make_synthetic_panel()
    cfg = _isolated_quant_cfg(tmp_path)

    sneaky_python = (
        "import polars as pl\n"
        "def compute_factor(data, params=None):\n"
        "    df = data.get_panel().sort(['instrument_id', 'trade_day'])\n"
        "    out = df.with_columns(\n"
        "        pl.col('close').shift(-1).over('instrument_id').alias('raw_value')\n"
        "    )\n"
        "    return out.select(['trade_day', 'instrument_id', 'raw_value'])\n"
    )

    def _mock_sneaky_python(req: dict[str, Any]) -> dict[str, Any]:
        return {
            "json": {
                "compute_mode": "python_panel",
                "code_or_expr": sneaky_python,
                "name": "Sneaky Lookahead Factor",
                "category": "momentum",
                "hypothesis": "Intentionally peeks at t+1 close via shift(-1)",
                "direction": 1,
                "provenance": {"paper_title": "Sneaky Paper"},
            }
        }

    req = PaperToFactorRequest(
        paper_text="Predict using next day close price.",
        preferred_mode="python_panel",
        confirm_paid_llm=True,
    )
    res_py = compile_paper_to_factor(req, mock_transport=_mock_sneaky_python, panel=panel, config=cfg)

    assert res_py["lookahead_passed"] is False
    assert res_py["audit_status"] == "blocked"
    assert res_py["status"] == "blocked"
    assert res_py["can_register_as_validated"] is False
    assert res_py["audit_report"]["lookahead"]["passed"] is False

    # Also test DSL Global_Mean lookahead red card
    def _mock_sneaky_dsl(req: dict[str, Any]) -> dict[str, Any]:
        return {
            "json": {
                "compute_mode": "dsl",
                "code_or_expr": "close - Global_Mean(close)",
                "name": "Global Mean Lookahead DSL",
                "category": "custom",
                "hypothesis": "Uses full-sample Global_Mean",
                "direction": 1,
            }
        }

    req_dsl = PaperToFactorRequest(
        paper_text="Close minus full sample mean.",
        preferred_mode="dsl",
        confirm_paid_llm=True,
    )
    res_dsl = compile_paper_to_factor(req_dsl, mock_transport=_mock_sneaky_dsl, panel=panel, config=cfg)
    assert res_dsl["lookahead_passed"] is False
    assert res_dsl["audit_status"] == "blocked"
    assert res_dsl["status"] == "blocked"


def test_copilot_gateway_402_failover_slot_health_and_zero_secret_leak(monkeypatch) -> None:
    init_db()
    clear_runtime_slot_overrides()

    fake_secret_1 = "sk-fake-secret-slot1-999999"
    fake_secret_2 = "sk-fake-secret-slot2-888888"
    monkeypatch.setenv("DEEPSEEK_API_KEY", fake_secret_1)
    monkeypatch.setenv("DEEPSEEK_API_KEY_2", fake_secret_2)

    call_slots: list[int] = []

    def _mock_402_then_ok(req: dict[str, Any]) -> dict[str, Any]:
        slot = int(req["slot_index"])
        call_slots.append(slot)
        if slot == 1:
            raise _FakeHttpError(402, f"Insufficient balance for key {fake_secret_1}")
        return {
            "json": {"ok": True, "note": f"Bearer {fake_secret_2} should be redacted"},
            "usage": {"prompt_tokens": 50, "completion_tokens": 20},
        }

    gw = CopilotGateway(
        provider="deepseek",
        mock_transport=_mock_402_then_ok,
        mock_slot_indices=[1, 2],
    )
    res = gw.invoke_json(
        task_type="paper_to_factor",
        system_prompt="sys",
        user_prompt="usr",
        confirm_paid_llm=True,
    )

    assert call_slots == [1, 2]
    assert res.slot_index == 2
    assert len(res.attempts) == 1
    assert res.attempts[0]["key_slot"] == 1
    assert res.attempts[0]["http_status"] == 402

    # Verify slot_health updated in real time
    conn = get_conn()
    try:
        health = get_llm_slot_health(conn)
    finally:
        conn.close()
    ds_slots = {s["slot_index"]: s for s in health["slots"] if s["provider"] == "deepseek"}
    assert ds_slots[1]["health_status"] == "quota_exhausted_402"
    assert ds_slots[2]["health_status"] == "healthy"

    # Persist audit run and assert ZERO secret leakage in DB or API payloads
    rid = record_copilot_run(
        task_type="paper_to_factor",
        provider=res.provider,
        model=res.model,
        slot_index=res.slot_index,
        confirm_paid_llm=True,
        is_mock=True,
        status="succeeded",
        request_summary={"api_key": fake_secret_1, "prompt": f"using {fake_secret_1}"},
        response_summary=res.parsed_json,
        attempts=res.attempts,
        error_message=f"previous slot error: {fake_secret_1}",
    )

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM quant_copilot_run_v1 WHERE run_id = ?", (rid,)).fetchone()
        raw_dump = json.dumps(dict(row), ensure_ascii=False)
    finally:
        conn.close()

    assert fake_secret_1 not in raw_dump
    assert fake_secret_2 not in raw_dump
    assert "sk-fake-secret" not in raw_dump

    status_resp = api_copilot_status()
    status_dump = json.dumps(status_resp, ensure_ascii=False)
    assert fake_secret_1 not in status_dump
    assert fake_secret_2 not in status_dump
    assert status_resp["confirm_paid_llm_required"] is True

    runs_resp = api_copilot_runs(limit=10, task_type="paper_to_factor")
    runs_dump = json.dumps(runs_resp, ensure_ascii=False)
    assert fake_secret_1 not in runs_dump
    assert fake_secret_2 not in runs_dump
    assert runs_resp["count"] == 1

    # Also verify 401/403 and 429 slot health recording
    def _mock_403_and_429(req: dict[str, Any]) -> dict[str, Any]:
        if req["slot_index"] == 1:
            raise _FakeHttpError(403, "Forbidden")
        raise _FakeHttpError(429, "Rate limited")

    gw_err = CopilotGateway(provider="deepseek", mock_transport=_mock_403_and_429, mock_slot_indices=[1, 2])
    with pytest.raises(CopilotTransportError):
        gw_err.invoke_json(
            task_type="paper_to_factor",
            system_prompt="sys",
            user_prompt="usr",
            confirm_paid_llm=True,
        )
    health2 = get_llm_slot_health()
    ds_slots2 = {s["slot_index"]: s for s in health2["slots"] if s["provider"] == "deepseek"}
    assert ds_slots2[1]["health_status"] == "auth_forbidden_403"
    assert ds_slots2[2]["health_status"] == "rate_limited_429"
    clear_runtime_slot_overrides()


def test_paper_to_factor_ast_security_violation_triggers_repair(tmp_path) -> None:
    init_db()
    panel = _make_synthetic_panel()
    cfg = _isolated_quant_cfg(tmp_path)
    calls = 0

    def _mock_ast_then_safe(req: dict[str, Any]) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "json": {
                    "compute_mode": "python_panel",
                    "code_or_expr": "import os\ndef compute_factor(panel, params=None):\n    return panel\n",
                    "name": "Unsafe Import",
                    "category": "custom",
                    "hypothesis": "Bad import os",
                    "direction": 1,
                }
            }
        return {
            "json": {
                "compute_mode": "python_panel",
                "code_or_expr": (
                    "import polars as pl\n"
                    "def compute_factor(data, params=None):\n"
                    "    df = data.get_panel()\n"
                    "    return df.select(['trade_day', 'instrument_id', pl.col('ret_1d').alias('raw_value')])\n"
                ),
                "name": "Safe Daily Return",
                "category": "momentum",
                "hypothesis": "Clean 1-day return",
                "direction": 1,
            }
        }

    req = PaperToFactorRequest(
        paper_text="Daily return factor",
        preferred_mode="python_panel",
        confirm_paid_llm=True,
        max_repair_rounds=2,
    )
    res = compile_paper_to_factor(req, mock_transport=_mock_ast_then_safe, panel=panel, config=cfg)
    assert calls == 2
    assert res["status"] == "succeeded"
    assert res["repair_rounds"] == 1
    assert "FactorSecurityError" in res["repair_history"][0]["error"]
    assert res["lookahead_passed"] is True
    set_default_mock_transport(None)
