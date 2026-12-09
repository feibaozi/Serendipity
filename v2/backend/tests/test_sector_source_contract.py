from __future__ import annotations

import json

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_universe.industry_membership import list_industry_membership_intervals
from app.market_universe.sector_source_contract import (
    HISTORICAL_INDUSTRY_SOURCE_IDS,
    SHENWAN_SOURCE_ID,
    THS_MEMBER_SOURCE_ID,
    taxonomy_for_source,
)


def test_source_taxonomy_is_explicit():
    assert taxonomy_for_source(SHENWAN_SOURCE_ID) == "shenwan"
    assert taxonomy_for_source(THS_MEMBER_SOURCE_ID) == "ths"
    assert taxonomy_for_source("unknown/source") == "unknown"
    assert HISTORICAL_INDUSTRY_SOURCE_IDS == (
        "tushare/index_member_all",
        "reviewed/historical_industry_snapshot",
    )


def test_historical_interval_reader_excludes_current_ths_facts(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "source_contract.db")
    init_db()
    conn = get_conn()
    try:
        rows = [
            (
                "sw-interval",
                "industry:801010.SI",
                "industry",
                "801010.SI",
                "农林牧渔",
                "000001",
                "测试股票",
                "2024-01-01",
                None,
                1,
                "tushare/index_member_all",
                "run-sw",
                "2026-09-10T00:00:00+00:00",
                "test",
                "verified",
                json.dumps({"membership_level": "l1"}, ensure_ascii=False),
            ),
            (
                "ths-interval",
                "industry:884001.TI",
                "industry",
                "884001.TI",
                "同花顺行业",
                "000001",
                "测试股票",
                "2024-01-01",
                None,
                1,
                "tushare/ths_member",
                "run-ths",
                "2026-09-10T00:00:00+00:00",
                "test",
                "verified",
                json.dumps({"membership_level": "l1"}, ensure_ascii=False),
            ),
        ]
        conn.executemany(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    finally:
        conn.close()

    result = list_industry_membership_intervals(stock_code="000001")

    assert [row["source_id"] for row in result] == [SHENWAN_SOURCE_ID]
    assert result[0]["taxonomy"] == "shenwan"
    assert result[0]["strict_historical_source"] is True
