from __future__ import annotations

from pathlib import Path

from app.data_history.stock_basic import (
    get_stock_basic_quality,
    list_stock_basic_records,
    upsert_stock_basic_records,
)
from app.db import connection


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "basic.db")


def test_stock_basic_upsert_and_quality(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    result = upsert_stock_basic_records(
        [
            {"ts_code": "600519.SH", "name": "Kweichow", "industry": "Beverage", "market": "??"},
            {"stock_code": "", "name": "invalid"},
        ],
        source_id="tushare/stock_basic",
        quality_status="passed",
    )
    rows = list_stock_basic_records(limit=10)
    quality = get_stock_basic_quality()

    assert result["written_count"] == 1
    assert result["skipped_count"] == 1
    assert rows[0]["stock_code"] == "600519"
    assert rows[0]["quality_status"] == "passed"
    assert quality["stock_count"] == 1
    assert quality["missing_name_rate"] == 0
