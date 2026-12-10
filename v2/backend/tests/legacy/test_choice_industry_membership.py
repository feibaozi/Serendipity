from app.market_universe.choice_industry_membership import (
    _load_active_stock_dates,
    _apply_choice_source_boundaries,
    _load_choice_source_boundaries,
    audit_choice_daily_membership,
    materialize_choice_historical_industry,
)
from fastapi.testclient import TestClient

from app.main import app


def _catalog():
    return [
        {"board_code": "004001", "board_name": "农业", "kind": "industry_l1", "parent_code": None},
        {"board_code": "004001001", "board_name": "种植业", "kind": "industry_l2", "parent_code": "004001"},
        {"board_code": "004001001001", "board_name": "粮食种植", "kind": "industry_l3", "parent_code": "004001001"},
    ]


def _observations(dates):
    return [
        {
            "sector_type": "industry",
            "sector_code": code,
            "as_of_date": trade_date,
            "source_status": "ok",
            "verification_state": "not_required",
            "is_accounted": 1,
        }
        for trade_date in dates
        for code in ("004001", "004001001", "004001001001")
    ]


def _members(dates, stock_code="000001"):
    rows = []
    for trade_date in dates:
        for code in ("004001", "004001001", "004001001001"):
            rows.append(
                {
                    "sector_type": "industry",
                    "sector_code": code,
                    "as_of_date": trade_date,
                    "stock_code": stock_code,
                    "is_member": 1,
                    "source_id": "choice/sector",
                    "quality_status": "verified",
                    "raw_json": "{}",
                }
            )
    return rows


def test_choice_history_requires_every_board_observation_and_hierarchy():
    dates = ["2026-01-02", "2026-01-05"]
    report = audit_choice_daily_membership(
        open_dates=dates,
        catalog_records=_catalog(),
        observation_rows=_observations(dates),
        membership_rows=_members(dates),
        active_stock_dates={"000001": set(dates)},
        stock_names={"000001": "测试股票"},
    )

    assert report["strict_ready"] is True
    assert report["observed_hierarchy_count"] == 2
    assert report["interval_count"] == 3
    assert {row["sector_code"] for row in report["intervals"]} == {"004001", "004001001", "004001001001"}


def test_choice_history_blocks_missing_board_observation():
    dates = ["2026-01-02"]
    observations = _observations(dates)[:-1]
    report = audit_choice_daily_membership(
        open_dates=dates,
        catalog_records=_catalog(),
        observation_rows=observations,
        membership_rows=_members(dates),
        active_stock_dates={"000001": set(dates)},
    )

    assert report["strict_ready"] is False
    assert "choice_industry_observation_coverage_incomplete" in report["reason"]


def test_choice_history_blocks_parent_chain_mismatch():
    dates = ["2026-01-02"]
    catalog = _catalog()
    catalog[2] = {**catalog[2], "parent_code": "004099999"}
    report = audit_choice_daily_membership(
        open_dates=dates,
        catalog_records=catalog,
        observation_rows=_observations(dates),
        membership_rows=_members(dates),
        active_stock_dates={"000001": set(dates)},
    )

    assert report["strict_ready"] is False
    assert "choice_industry_parent_chain_invalid" in report["reason"]


def test_choice_history_exclusion_applies_to_explicit_population():
    active = _load_active_stock_dates(
        open_dates=["2026-01-02"],
        stock_codes=["000001", "688047"],
        excluded_stock_codes=["688047"],
    )

    assert sorted(active) == ["000001"]


def test_choice_source_boundary_is_applied_only_to_affected_dates():
    active = {"688047": {"2026-08-14", "2026-08-17"}}
    removed = _apply_choice_source_boundaries(
        active,
        open_dates=["2026-08-14", "2026-08-17"],
        boundaries=[
            {
                "stock_code": "688047",
                "boundary_start": "2024-09-02",
                "boundary_end": "2026-08-14",
            }
        ],
    )

    assert removed == 1
    assert active == {"688047": {"2026-08-17"}}


def test_choice_source_boundary_loader_reads_only_confirmed_overlap(monkeypatch):
    monkeypatch.setattr(
        "app.market_universe.choice_industry_membership.list_exception_cases",
        lambda **_: [
            {
                "case_id": "exc-boundary",
                "object_key": "688047",
                "scope": {
                    "boundary_start": "2024-09-02",
                    "boundary_end": "2026-08-14",
                    "source_ids": ["choice/sector"],
                },
                "resolution_note": "Choice source boundary",
            }
        ],
    )

    overlapping = _load_choice_source_boundaries(
        start_date="2026-08-01",
        end_date="2026-08-20",
    )
    outside = _load_choice_source_boundaries(
        start_date="2026-08-17",
        end_date="2026-09-10",
    )

    assert overlapping[0]["stock_code"] == "688047"
    assert outside == []


def test_choice_history_accepts_complete_multi_industry_membership():
    dates = ["2026-01-02"]
    catalog = _catalog() + [
        {"board_code": "004002", "board_name": "食品", "kind": "industry_l1", "parent_code": None},
        {"board_code": "004002001", "board_name": "食品加工", "kind": "industry_l2", "parent_code": "004002"},
        {"board_code": "004002001001", "board_name": "农产品加工", "kind": "industry_l3", "parent_code": "004002001"},
    ]
    observations = [
        {
            "sector_type": "industry",
            "sector_code": row["board_code"],
            "as_of_date": dates[0],
            "source_status": "ok",
            "verification_state": "not_required",
            "is_accounted": 1,
        }
        for row in catalog
    ]
    members = _members(dates) + [
        {
            "sector_type": "industry",
            "sector_code": code,
            "as_of_date": dates[0],
            "stock_code": "000001",
            "is_member": 1,
            "source_id": "choice/sector",
            "quality_status": "verified",
            "raw_json": "{}",
        }
        for code in ("004002", "004002001", "004002001001")
    ]

    report = audit_choice_daily_membership(
        open_dates=dates,
        catalog_records=catalog,
        observation_rows=observations,
        membership_rows=members,
        active_stock_dates={"000001": set(dates)},
    )

    assert report["strict_ready"] is True
    assert report["multi_membership_count"] == 1
    assert report["interval_count"] == 6


def test_choice_history_api_defaults_to_read_only(monkeypatch):
    captured = {}

    def fake_audit(**kwargs):
        captured.update(kwargs)
        return {"status": "passed", "strict_ready": True, "source_id": "choice/sector"}

    monkeypatch.setattr(
        "app.api.market_universe.audit_choice_historical_industry",
        fake_audit,
    )
    response = TestClient(app).post(
        "/api/v2/universe/sectors/choice-industry-intervals/refresh",
        json={
            "start_date": "2026-01-02",
            "end_date": "2026-01-05",
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert captured["stock_codes"] is None


def test_choice_history_materialization_is_atomic_and_idempotent(monkeypatch, tmp_path):
    from app.db import connection
    from app.db.connection import init_db, get_conn

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-intervals.db")
    init_db()
    interval = {
        "interval_id": "choice-smi-test",
        "sector_id": "industry:004001001001",
        "sector_type": "industry",
        "sector_code": "004001001001",
        "sector_name": "粮食种植",
        "stock_code": "000001",
        "stock_name": "测试股票",
        "in_date": "2026-01-02",
        "out_date": "2026-01-06",
        "is_current": 0,
        "source_id": "choice/sector",
        "source_run_id": None,
        "fetched_at": None,
        "data_version": "choice-industry-interval-v1",
        "quality_status": "verified",
        "raw_json": '{"membership_level":"l3"}',
    }
    monkeypatch.setattr(
        "app.market_universe.choice_industry_membership.audit_choice_historical_industry",
        lambda **kwargs: {
            "status": "passed",
            "strict_ready": True,
            "intervals": [dict(interval)],
        },
    )

    first = materialize_choice_historical_industry(
        start_date="2026-01-02",
        end_date="2026-01-05",
        stock_codes=["000001"],
        write=True,
    )
    second = materialize_choice_historical_industry(
        start_date="2026-01-02",
        end_date="2026-01-05",
        stock_codes=["000001"],
        write=True,
    )

    assert first["status"] == "succeeded"
    assert second["written_interval_count"] == 1
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM sector_membership_interval_v2 WHERE source_id='choice/sector'"
        ).fetchone()
        assert row["count"] == 1
    finally:
        conn.close()


def test_choice_industry_quality_reads_only_choice_intervals(monkeypatch, tmp_path):
    from app.db import connection
    from app.db.connection import get_conn, init_db
    from app.market_universe.choice_industry_membership import get_choice_industry_membership_quality

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-quality.db")
    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO sector_membership_interval_v2
            (interval_id, sector_id, sector_type, sector_code, sector_name,
             stock_code, stock_name, in_date, out_date, is_current, source_id,
             source_run_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("choice-quality-1", "industry:004001", "industry", "004001", "农业",
                 "000001", "测试股票", "2024-09-02", "2024-09-03", 0, "choice/sector",
                 None, "2026-09-17", "choice-v1", "verified", '{"membership_level":"l1"}'),
                ("sw-quality-1", "industry:801010.SI", "industry", "801010.SI", "申万农林牧渔",
                 "000001", "测试股票", "2024-09-02", None, 1, "tushare/index_member_all",
                 None, "2026-09-17", "legacy-v1", "verified", '{"membership_level":"l1"}'),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    result = get_choice_industry_membership_quality()

    assert result["source_id"] == "choice/sector"
    assert result["taxonomy"] == "choice"
    assert result["row_count"] == 1
    assert [row["source_id"] for row in result["sources"]] == ["choice/sector"]
