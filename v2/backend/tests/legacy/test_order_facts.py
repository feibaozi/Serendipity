from __future__ import annotations

from pathlib import Path

import pytest

from app.backtests.execution_rules import evaluate_order_fill_facts
from app.backtests.order_facts import list_order_facts, normalize_order_fact, persist_order_facts
from app.db import connection
from app.db.connection import get_conn, init_db


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "order-facts.db")
    init_db()


def _seed_run(run_id: str) -> None:
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO backtest_run_v2
            (run_id, universe_snapshot_id, strategy_id, entry_date, requested_end_date,
             exit_date, status, position_count, input_json, summary_json, provenance_json,
             created_at, finished_at)
            VALUES (?, 'scope', 'strategy', '2026-08-13', '2026-08-14',
                    '2026-08-14', 'succeeded', 1, '{}', '{}', '{}',
                    '2026-08-14T18:00:00+00:00', '2026-08-14T18:01:00+00:00')
            """,
            (run_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _record(order_id: str, status: str = "filled") -> dict:
    return {
        "order_id": order_id,
        "stock_code": "000001",
        "order_side": "entry",
        "trade_date": "2026-08-13",
        "order_timestamp": "2026-08-13T09:30:00+08:00",
        "order_status": status,
        "order_quantity": 100,
        "filled_quantity": 100 if status == "filled" else 40,
        "average_fill_price": 10.0,
        "queue_position": 1,
        "matched_volume": 1000,
        "partial_fill_rule": "partial_fill_v1",
    }


def test_normalize_order_fact_rejects_invalid_status_and_quantity():
    normalized = normalize_order_fact(_record("o-1"), source_id="manual/test")
    assert normalized["stock_code"] == "000001"
    assert normalized["order_status"] == "filled"

    with pytest.raises(ValueError, match="Unsupported order_status"):
        normalize_order_fact({**_record("o-2"), "order_status": "cancelled"}, source_id="manual/test")
    with pytest.raises(ValueError, match="cannot exceed"):
        normalize_order_fact({**_record("o-3"), "filled_quantity": 101}, source_id="manual/test")


def test_order_fill_facts_distinguish_filled_partial_rejected_and_unknown():
    positions = [
        {"stock_code": "000001", "canonical_name": "Test", "actual_entry_date": "2026-08-13", "actual_exit_date": "2026-08-14"},
        {"stock_code": "000002", "canonical_name": "Missing", "actual_entry_date": "2026-08-13", "actual_exit_date": "2026-08-14"},
    ]
    facts = [
        {**_record("entry-1", "filled"), "order_side": "entry"},
        {**_record("exit-1", "partial"), "stock_code": "000001", "order_side": "exit", "trade_date": "2026-08-14"},
    ]
    result = evaluate_order_fill_facts(
        positions,
        facts,
        [{"fetch_status": "passed"}],
    )

    assert result["status"] == "partial"
    assert result["status_counts"] == {"filled": 0, "partial": 1, "rejected": 0, "unknown": 1}
    assert result["rows"][0]["entry_fill_status"] == "filled"
    assert result["rows"][0]["exit_fill_status"] == "partial"
    assert result["rows"][1]["overall_status"] == "unknown"
    assert "queue_evidence" in result["available_fact_fields"]


def test_persist_order_facts_is_idempotent(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    _seed_run("run-orders")

    first = persist_order_facts("run-orders", [_record("o-1")], source_id="manual/test")
    second = persist_order_facts("run-orders", [_record("o-1", "partial")], source_id="manual/test")
    stored = list_order_facts("run-orders")

    assert first["fetch_status"] == "passed"
    assert second["written_count"] == 1
    assert stored["fact_count"] == 1
    assert stored["facts"][0]["order_status"] == "partial"
    assert stored["coverage_count"] == 1
