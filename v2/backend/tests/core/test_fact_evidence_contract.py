"""Core contract tests for /api/v2/evidence/facts (zero missing `facts` map)."""
from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from app.evidence.facts import get_fact_evidence

pytestmark = pytest.mark.core


def test_get_fact_evidence_always_returns_facts_dict_when_db_has_no_dates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_db = tmp_path / "empty_app.sqlite"
    sqlite3.connect(empty_db).close()
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(empty_db))

    payload = get_fact_evidence(trade_date=None, stock_code=None, resolve_daily_route=False)

    assert payload["status"] == "unavailable"
    assert isinstance(payload.get("facts"), dict)
    assert payload["facts"] == {}
    assert payload["available_layer_count"] == 0
    assert payload["layer_count"] == 0
