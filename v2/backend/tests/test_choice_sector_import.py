from pathlib import Path
from argparse import Namespace

from app.db import connection
from app.db.connection import get_conn, init_db
from app.market_universe.choice_sector_import import (
    build_choice_sector_facts,
    load_choice_sector_catalog,
    persist_choice_sector_catalog,
    persist_choice_sector_facts,
)
from app.market_universe.choice_sector_policy import classify_choice_response
from app.market_universe.sectors import get_choice_sector_coverage
from scripts.import_choice_sector_facts import _select_records


def _setup(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice.db")
    init_db()
    conn = get_conn()
    try:
        for code in ("000001", "600519"):
            conn.execute(
                """
                INSERT INTO stock_master_v2
                (entity_id, stock_code, canonical_name, data_version, source_id,
                 fetched_at, updated_at, quality_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (f"entity:{code}", code, f"Local {code}", "v1", "test", "2026-09-07", "2026-09-07", "verified"),
            )
        conn.commit()
    finally:
        conn.close()


def _record(code: str = "004001") -> dict[str, str]:
    return {"board_code": code, "board_name": "农林牧渔", "kind": "industry_l1"}


def test_choice_catalog_has_fixed_scope_and_valid_hierarchy():
    records = load_choice_sector_catalog()
    assert len(records) == 893
    assert {record["kind"] for record in records} == {
        "industry_l1",
        "industry_l2",
        "industry_l3",
        "concept_or_style",
    }
    assert sum(record["kind"] == "industry_l1" for record in records) == 27
    assert sum(record["kind"] == "industry_l2" for record in records) == 105
    assert sum(record["kind"] == "industry_l3" for record in records) == 257
    assert sum(record["kind"] == "concept_or_style" for record in records) == 504
    assert {record["board_code"] for record in records}.__len__() == 893
    assert {
        record["board_code"]
        for record in records
        if record.get("choice_coverage_policy") == "excluded_from_required_coverage"
    } == {"004017005", "004019002"}


def test_choice_catalog_registration_is_idempotent(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-catalog.db")
    init_db()
    records = load_choice_sector_catalog()
    first = persist_choice_sector_catalog(records, write=True, captured_at="2026-09-14")
    second = persist_choice_sector_catalog(records, write=True, captured_at="2026-09-14")
    assert first["stored_count"] == 893
    assert second["stored_count"] == 893
    conn = get_conn()
    try:
        assert conn.execute(
            "SELECT COUNT(*) FROM choice_sector_registry_v2 WHERE source_id='choice/sector'"
        ).fetchone()[0] == 893
    finally:
        conn.close()


def test_choice_catalog_refresh_repairs_stale_registry_quality(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-catalog-quality.db")
    init_db()
    records = load_choice_sector_catalog()
    persist_choice_sector_catalog(records, write=True, captured_at="2026-09-13")
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE choice_sector_registry_v2 SET quality_status='partial' "
            "WHERE source_id='choice/sector' AND sector_code='004001'"
        )
        conn.commit()
    finally:
        conn.close()

    persist_choice_sector_catalog(records, write=True, captured_at="2026-09-14")
    conn = get_conn()
    try:
        assert conn.execute(
            "SELECT quality_status FROM choice_sector_registry_v2 "
            "WHERE source_id='choice/sector' AND sector_code='004001'"
        ).fetchone()[0] == "catalog_only"
    finally:
        conn.close()


def test_import_selector_keeps_all_fixed_catalog_boards():
    records = load_choice_sector_catalog()
    selected = _select_records(
        records,
        Namespace(kind=[], code=[], all=True, limit=10),
    )
    assert len(selected) == 893
    assert sum(
        record.get("choice_coverage_policy") == "excluded_from_required_coverage"
        for record in selected
    ) == 2


def test_choice_coverage_reports_the_requested_date_without_mixing_sources(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-coverage.db")
    init_db()
    persist_choice_sector_catalog(load_choice_sector_catalog(), write=True, captured_at="2026-09-14")
    fact = build_choice_sector_facts(
        _record(),
        trade_date="2026-09-09",
        raw_members=["000001", "Alpha"],
        stock_master={"000001": {}},
    )
    persist_choice_sector_facts([fact], write=True, source_run_id="coverage-run")
    report = get_choice_sector_coverage(as_of_date="2026-09-09")
    assert report["source_id"] == "choice/sector"
    assert report["expected_sector_count"] == 893
    assert report["covered_sector_count"] == 1
    assert report["status"] == "partial"


def test_choice_policy_separates_confirmable_empty_from_source_failure():
    empty = classify_choice_response(
        raw_members=[],
        error_code=10000009,
        error_message="No data",
        stock_master={},
    )
    assert empty["source_status"] == "no_observation"
    assert empty["observation_state"] == "empty_pending_check"
    assert empty["verification_required"] is True
    assert empty["retryable"] is True

    retryable = classify_choice_response(
        raw_members=[],
        error_code=500,
        error_message="Gateway timeout",
        stock_master={},
    )
    assert retryable["source_status"] == "retryable_error"
    assert retryable["retryable"] is True


def test_confirmed_empty_is_accounted_without_fabricating_members(monkeypatch, tmp_path: Path):
    _setup(monkeypatch, tmp_path)
    persist_choice_sector_catalog(load_choice_sector_catalog(), write=True, captured_at="2026-09-14")
    fact = build_choice_sector_facts(
        _record(),
        trade_date="2026-09-07",
        raw_members=[],
        error_code=10000009,
        error_message="No data",
        stock_master={"000001": {}},
    )
    result = persist_choice_sector_facts(
        [fact],
        write=True,
        source_run_id="empty-run",
        verification_overrides={("004001", "2026-09-07"): "confirmed"},
    )
    assert result["observation_result"]["accounted_count"] == 1
    conn = get_conn()
    try:
        observation = conn.execute(
            "SELECT observation_state, verification_state, is_accounted FROM choice_sector_observation_v2"
        ).fetchone()
        assert tuple(observation) == ("empty_pending_check", "confirmed", 1)
        assert conn.execute("SELECT COUNT(*) FROM choice_sector_membership_v2").fetchone()[0] == 0
        assert conn.execute(
            "SELECT quality_status FROM choice_sector_registry_v2 WHERE sector_code='004001'"
        ).fetchone()[0] == "catalog_only"
    finally:
        conn.close()
    coverage = get_choice_sector_coverage(as_of_date="2026-09-07")
    assert coverage["covered_sector_count"] == 1
    assert coverage["missing_sector_count"] == 892
    assert coverage["observation_by_type"]["industry"]["confirmed_empty_count"] == 1


def test_builder_filters_choice_members_to_local_a_share_master():
    facts = build_choice_sector_facts(
        _record(),
        trade_date="2026-09-07",
        raw_members=["000001", "Alpha", "200001", "B", "600519", "Beta", "999999", "Missing"],
        stock_master={"000001": {"canonical_name": "Local 000001"}, "600519": {"canonical_name": "Local 600519"}},
    )
    assert facts["status"] == "partial"
    assert [row["stock_code"] for row in facts["membership_records"]] == ["000001", "600519"]
    assert facts["excluded_codes"] == ["200001"]
    assert facts["unmatched_codes"] == ["999999"]
    assert facts["source_id"] == "choice/sector"


def test_partial_mapping_keeps_valid_member_rows_strictly_readable(monkeypatch, tmp_path: Path):
    _setup(monkeypatch, tmp_path)
    facts = [
        build_choice_sector_facts(
            _record(),
            trade_date="2026-09-07",
            raw_members=["000001", "Alpha", "999999", "Missing"],
            stock_master={"000001": {}},
        )
    ]

    assert facts[0]["status"] == "partial"
    result = persist_choice_sector_facts(facts, write=True, source_run_id="partial-mapping-run")
    assert result["status"] == "written"

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code, quality_status FROM choice_sector_membership_v2"
        ).fetchall()
    finally:
        conn.close()
    assert [(row["stock_code"], row["quality_status"]) for row in rows] == [("000001", "verified")]


def test_choice_write_is_idempotent_in_dedicated_tables(monkeypatch, tmp_path: Path):
    _setup(monkeypatch, tmp_path)
    facts = [
        build_choice_sector_facts(
            _record(),
            trade_date="2026-09-07",
            raw_members=["000001", "Alpha", "600519", "Beta"],
            stock_master={"000001": {}, "600519": {}},
        )
    ]
    first = persist_choice_sector_facts(facts, write=True, source_run_id="run-1", fetched_at="2026-09-07T00:00:00+00:00")
    second = persist_choice_sector_facts(facts, write=True, source_run_id="run-2", fetched_at="2026-09-07T00:00:00+00:00")
    assert first["status"] == "written"
    assert second["status"] == "written"
    conn = get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM choice_sector_registry_v2").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM choice_sector_membership_v2").fetchone()[0] == 2
    finally:
        conn.close()


def test_choice_failure_cannot_overwrite_accounted_observation(monkeypatch, tmp_path: Path):
    _setup(monkeypatch, tmp_path)
    success = build_choice_sector_facts(
        _record(),
        trade_date="2026-09-07",
        raw_members=["000001", "Alpha"],
        stock_master={"000001": {}},
    )
    failure = build_choice_sector_facts(
        _record(),
        trade_date="2026-09-07",
        raw_members=[],
        error_code=500,
        error_message="Gateway timeout",
        stock_master={"000001": {}},
    )

    persist_choice_sector_facts([success], write=True, source_run_id="success-run")
    persist_choice_sector_facts([failure], write=True, source_run_id="failure-run")

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT source_status, observation_state, is_accounted, source_run_id "
            "FROM choice_sector_observation_v2"
        ).fetchone()
    finally:
        conn.close()
    assert tuple(row) == ("ok", "members_observed", 1, "success-run")


def test_choice_code_can_coexist_with_other_source_without_overwrite(monkeypatch, tmp_path: Path):
    _setup(monkeypatch, tmp_path)
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, name_aliases_json,
             market, source_id, fetched_at, data_version, quality_status, raw_json, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("concept:004001", "concept", "004001", "Existing", "[]", "CN_A_SHARE", "tushare/ths_index", "2026-09-07", "v1", "verified", "{}", "2026-09-07"),
        )
        conn.commit()
    finally:
        conn.close()
    facts = [
        build_choice_sector_facts(
            {**_record(), "kind": "concept_or_style"},
            trade_date="2026-09-07",
            raw_members=["000001", "Alpha"],
            stock_master={"000001": {}},
        )
    ]
    result = persist_choice_sector_facts(facts, write=True)
    assert result["status"] == "written"
    assert result["storage"]["registry_table"] == "choice_sector_registry_v2"
    conn = get_conn()
    try:
        assert conn.execute("SELECT canonical_name FROM sector_registry_v2 WHERE sector_code='004001'").fetchone()[0] == "Existing"
        assert conn.execute("SELECT COUNT(*) FROM sector_membership_v2").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM choice_sector_membership_v2").fetchone()[0] == 1
    finally:
        conn.close()
