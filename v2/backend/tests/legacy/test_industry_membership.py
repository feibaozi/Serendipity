from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from app.db import connection
from app.db.connection import init_db
from app.data_history.trade_calendar import upsert_trade_calendar_records
from app.main import app
from app.market_universe.industry_membership import (
    _drop_stale_current_rows,
    audit_industry_membership_intervals,
    get_industry_membership_evidence,
    list_industry_membership_intervals,
    refresh_industry_membership_intervals,
)
from app.market_universe.sector_sources import persist_sector_source_audit
from app.market_universe.sectors import get_sector_mapping_coverage


def _setup(monkeypatch, tmp_path: Path) -> str:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "industry_intervals.db")
    init_db()
    return persist_sector_source_audit(
        {
            "adapter_id": "tushare/index_member_all",
            "source_id": "tushare/index_member_all",
            "names_source_id": "tushare/index_classify",
            "sector_type": "industry",
            "sector_name": "Electronics",
            "status": "passed",
            "row_count": 40,
            "usable_row_count": 40,
            "missing_code_count": 0,
            "latency_ms": 1,
            "latest_date": None,
            "error_type": None,
            "error_message": None,
            "sample": [],
            "capabilities": {
                "historical_interval_ready": True,
                "filter_honored": True,
            },
            "writes_performed": False,
        }
    )


def _frame(is_new: str) -> pd.DataFrame:
    if is_new == "Y":
        return pd.DataFrame(
            [
                {
                    "l1_code": "801080.SI",
                    "l1_name": "Electronics",
                    "l2_code": "801084.SI",
                    "l2_name": "Optical Electronics",
                    "l3_code": "850831.SI",
                    "l3_name": "Panels",
                    "ts_code": "000001.SZ",
                    "name": "Ping An Bank",
                    "in_date": "20200101",
                    "out_date": None,
                    "is_new": "Y",
                }
            ]
        )
    return pd.DataFrame(
        [
            {
                "l1_code": "801080.SI",
                "l1_name": "Electronics",
                "l2_code": "801084.SI",
                "l2_name": "Optical Electronics",
                "l3_code": "850831.SI",
                "l3_name": "Panels",
                "ts_code": "600519.SH",
                "name": "Kweichow Moutai",
                "in_date": "20190101",
                "out_date": "20250101",
                "is_new": "N",
            }
        ]
    )


def test_industry_interval_refresh_is_dry_run_by_default(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)

    def fake_paginated(api_name, *, params=None, **kwargs):
        assert api_name == "index_member_all"
        return _frame(str(params["is_new"]))

    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        fake_paginated,
    )
    result = refresh_industry_membership_intervals(audit_id=audit_id)

    assert result["ok"] is True
    assert result["status"] == "dry_run"
    assert result["taxonomy"] == "shenwan"
    assert result["strict_historical_source"] is True
    assert result["normalized_interval_count"] == 6
    assert list_industry_membership_intervals() == []


def test_industry_source_page_size_is_capped_to_proxy_limit(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    calls = []

    def fake_paginated(api_name, *, params=None, **kwargs):
        calls.append(kwargs["page_size"])
        return _frame(str(params["is_new"]))

    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        fake_paginated,
    )
    result = refresh_industry_membership_intervals(audit_id=audit_id, page_size=7000)

    assert result["ok"] is True
    assert calls == [3000, 3000]


def test_industry_refresh_keeps_latest_current_row_per_stock(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    current = _frame("Y")
    older = current.copy()
    older["in_date"] = "20190101"
    current_with_duplicate = pd.concat([older, current], ignore_index=True)

    def fake_paginated(api_name, *, params=None, **kwargs):
        return current_with_duplicate if params["is_new"] == "Y" else _frame("N")

    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        fake_paginated,
    )

    result = refresh_industry_membership_intervals(audit_id=audit_id)

    assert result["ok"] is True
    assert result["raw_current_count"] == 1
    assert result["normalized_interval_count"] == 6


def test_industry_refresh_replaces_stale_rows_for_same_source(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    calls = {"count": 0}

    def fake_paginated(api_name, *, params=None, **kwargs):
        calls["count"] += 1
        if calls["count"] <= 2:
            return _frame(str(params["is_new"]))
        return _frame("Y") if params["is_new"] == "Y" else pd.DataFrame()

    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        fake_paginated,
    )
    first = refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)
    second = refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)

    assert first["write_result"]["written_count"] == 6
    assert second["write_result"]["written_count"] == 3
    assert list_industry_membership_intervals(stock_code="600519") == []
    assert len(list_industry_membership_intervals(stock_code="000001")) == 3


def test_industry_interval_refresh_writes_current_and_historical_facts(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)

    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        lambda api_name, *, params=None, **kwargs: _frame(str(params["is_new"])),
    )
    result = refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)

    assert result["ok"] is True
    assert result["status"] == "succeeded"
    assert result["write_result"]["written_count"] == 6
    assert len(list_industry_membership_intervals(stock_code="600519", as_of_date="2024-06-01")) == 3
    assert len(list_industry_membership_intervals(stock_code="000001", as_of_date="2026-01-01")) == 3


def test_mapping_coverage_can_use_verified_intervals(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        lambda api_name, *, params=None, **kwargs: _frame(str(params["is_new"])),
    )
    refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2024-06-03", "is_open": 1},
            {"trade_date": "2024-06-04", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )

    coverage = get_sector_mapping_coverage(
        start_date="2024-06-03",
        end_date="2024-06-04",
        stock_codes=["600519"],
        sector_type="industry",
    )

    assert coverage["strict_ready"] is True
    assert coverage["interval_observed_pair_count"] == 2
    assert coverage["date_scoped_observed_pair_count"] == 0


def test_industry_interval_api_is_explicit(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    captured = {}

    def fake_choice_refresh(request):
        captured.update(request.model_dump())
        from app.api.market_universe import UniverseResponse

        return UniverseResponse(
            ok=True,
            data={"status": "dry_run", "strict_ready": True, "source_id": "choice/sector"},
        )

    monkeypatch.setattr("app.api.market_universe.refresh_choice_universe_industry_intervals", fake_choice_refresh)
    client = TestClient(app)
    response = client.post(
        "/api/v2/universe/sectors/industry-intervals/refresh",
        json={"start_date": "2026-01-02", "end_date": "2026-01-05", "dry_run": True},
    )
    assert response.status_code == 200
    assert response.json()["data"]["source_id"] == "choice/sector"
    assert captured["start_date"] == "2026-01-02"


def test_industry_interval_evidence_requires_a_complete_hierarchy(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        lambda api_name, *, params=None, **kwargs: _frame(str(params["is_new"])),
    )
    refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)
    upsert_trade_calendar_records(
        [{"trade_date": "2024-06-03", "is_open": 1}],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )

    evidence = get_industry_membership_evidence(
        start_date="2024-06-03",
        end_date="2024-06-03",
        stock_codes=["600519"],
    )

    assert evidence["strict_ready"] is True
    assert evidence["taxonomy"] == "shenwan"
    assert evidence["strict_historical_source"] is True
    assert evidence["observed_pair_count"] == 1
    assert evidence["evidence"][0]["status"] == "verified"
    assert set(evidence["evidence"][0]["levels"]) == {"l1", "l2", "l3"}


def test_industry_interval_evidence_api_returns_blocker_for_missing_calendar(tmp_path, monkeypatch):
    _setup(monkeypatch, tmp_path)
    client = TestClient(app)
    response = client.get(
        "/api/v2/universe/sectors/industry-intervals/evidence",
        params={
            "start_date": "2024-06-03",
            "end_date": "2024-06-03",
            "stock_codes": "600519",
        },
    )

    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is False
    assert response.json()["data"]["reason"] == "calendar_has_no_open_dates"


def test_industry_interval_quality_audit_checks_official_dates_and_stock_master(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        lambda api_name, *, params=None, **kwargs: _frame(str(params["is_new"])),
    )
    refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)
    upsert_trade_calendar_records(
        [
            {"trade_date": "2024-09-02", "is_open": 1},
            {"trade_date": "2024-09-03", "is_open": 1},
        ],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )
    conn = connection.get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO stock_master_v2
            (entity_id, stock_code, canonical_name, market, data_version,
             source_id, fetched_at, quality_status, updated_at)
            VALUES (?, ?, ?, 'A_SHARE', 'test', 'test/master',
                    '2026-09-10T00:00:00+00:00', 'passed',
                    '2026-09-10T00:00:00+00:00')
            """,
            [("e-000001", "000001", "测试一",), ("e-600519", "600519", "测试二",)],
        )
        conn.commit()
    finally:
        conn.close()

    result = audit_industry_membership_intervals()

    assert result["strict_ready"] is True
    assert result["expected_trade_date_count"] == 2
    assert result["covered_trade_date_count"] == 2
    assert result["missing_trade_dates"] == []
    assert result["overlap_conflict_count"] == 0
    assert result["stock_master_match_rate"] == 1.0
    monkeypatch.setattr(
        "app.api.market_universe.audit_choice_historical_industry",
        lambda **kwargs: {
            "status": "passed",
            "strict_ready": True,
            "taxonomy": "choice",
            "source_id": "choice/sector",
        },
    )
    client = TestClient(app)
    response = client.get("/api/v2/universe/sectors/industry-intervals/quality")
    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is True
    assert response.json()["data"]["taxonomy"] == "choice"


def test_stale_open_intervals_are_filtered_only_before_official_timeline():
    rows = [
        {"ts_code": "000991.SZ", "in_date": "20160823", "name": "旧记录"},
        {"ts_code": "000001.SZ", "in_date": "20241001", "name": "新记录"},
    ]

    filtered, skipped = _drop_stale_current_rows(
        rows,
        official_start_date="2024-09-02",
        stock_master_codes={"000001"},
    )

    assert [row["ts_code"] for row in filtered] == ["000001.SZ"]
    assert skipped[0]["stock_code"] == "000991"
    assert skipped[0]["reason"] == "pre_official_open_interval_missing_stock_master"


def test_current_interval_missing_master_inside_official_timeline_is_not_filtered():
    rows = [{"ts_code": "000991.SZ", "in_date": "20241001", "name": "新记录"}]

    filtered, skipped = _drop_stale_current_rows(
        rows,
        official_start_date="2024-09-02",
        stock_master_codes={"000001"},
    )

    assert filtered == rows
    assert skipped == []


def test_industry_interval_quality_audit_blocks_overlapping_intervals(monkeypatch, tmp_path):
    audit_id = _setup(monkeypatch, tmp_path)
    monkeypatch.setattr(
        "app.market_universe.industry_membership.query_tushare_df_paginated",
        lambda api_name, *, params=None, **kwargs: _frame(str(params["is_new"])),
    )
    refresh_industry_membership_intervals(audit_id=audit_id, dry_run=False)
    upsert_trade_calendar_records(
        [{"trade_date": "2024-09-02", "is_open": 1}],
        source_id="fake/calendar",
        market="CN_A_SHARE",
        quality_status="passed",
    )
    conn = connection.get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM sector_membership_interval_v2 "
            "WHERE source_id='tushare/index_member_all' AND stock_code='600519' "
            "AND sector_code='801080.SI'"
        ).fetchone()
        assert row is not None
        values = dict(row)
        values["interval_id"] = "overlap-test"
        values["in_date"] = "2024-06-01"
        values["out_date"] = "2024-12-31"
        conn.execute(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (:interval_id, :sector_id, :sector_type, :sector_code, :sector_name,
                    :stock_code, :stock_name, :in_date, :out_date, :is_current, :source_id,
                    :source_run_id, :fetched_at, :data_version, :quality_status, :raw_json)
            """,
            values,
        )
        conn.commit()
    finally:
        conn.close()

    result = audit_industry_membership_intervals()

    assert result["strict_ready"] is False
    assert "interval_overlap_detected" in result["reason"]
    assert result["overlap_conflict_count"] >= 1
