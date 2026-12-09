from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history import sector_daily_canonical as canonical
from app.data_history.sector_daily import upsert_sector_daily_records
from app.data_history.stock_daily import upsert_stock_daily_records
from app.data_history.stock_basic import upsert_stock_basic_records
from app.db import connection
from app.main import app
from app.market_universe.sectors import (
    upsert_sector_membership_records,
    upsert_sector_registry_records,
)


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "canonical-sector.db")


def _seed() -> None:
    upsert_sector_registry_records(
        [
            {"sector_type": "concept", "sector_code": "BK001", "sector_name": "AI Hardware"},
            {"sector_type": "concept", "sector_code": "BK002", "sector_name": "No Members"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "AI Hardware",
                "stock_code": "000001.SZ",
                "as_of_date": "2026-08-28",
            },
            {
                "sector_type": "concept",
                "sector_code": "BK001",
                "sector_name": "AI Hardware",
                "stock_code": "600000.SH",
                "as_of_date": "2026-08-28",
            },
        ],
        source_id="fake/membership",
        quality_status="verified",
    )
    upsert_stock_daily_records(
        [
            {"trade_date": "2026-08-28", "stock_code": "000001.SZ", "stock_name": "平安银行", "pct_change": 2.0, "amount": 100, "volume": 10},
            {"trade_date": "2026-08-28", "stock_code": "600000.SH", "stock_name": "浦发银行", "pct_change": -1.0, "amount": 200, "volume": 20},
        ],
        source_id="tushare/daily",
        quality_status="verified",
    )
    upsert_sector_daily_records(
        [{"trade_date": "2026-08-28", "sector_code": "BK001", "sector_name": "AI Hardware", "pct_change": 9.0}],
        source_id="tushare/ths_daily",
        quality_status="passed",
    )


def test_canonical_materialization_is_idempotent_and_overrides_raw(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    _seed()

    result = canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
    )
    repeated = canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
    )

    assert result["written_count"] == 1
    assert repeated["written_count"] == 0
    assert repeated["skipped_existing_count"] == 1
    rows = canonical.list_system_sector_daily_records(trade_date="2026-08-28", limit=10)
    assert rows[0]["source_id"] == canonical.CANONICAL_SOURCE_ID
    assert rows[0]["record_layer"] == "canonical"
    assert rows[0]["pct_change"] == 0.5
    assert rows[0]["amount"] == 300.0
    assert rows[0]["stock_count"] == 2


def test_canonical_quality_exposes_unrecoverable_sector(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    _seed()

    audit = canonical.audit_sector_daily_recovery(
        start_date="2026-08-28",
        end_date="2026-08-28",
    )
    assert audit["days"][0]["expected_sector_count"] == 2
    assert audit["days"][0]["recoverable_sector_count"] == 1
    assert audit["days"][0]["missing_membership_sector_count"] == 1

    quality = canonical.get_system_sector_daily_quality(trade_date="2026-08-28")
    assert quality["expected_sector_count"] == 2
    assert quality["resolved_sector_count"] == 1
    assert quality["canonical_sector_count"] == 0


def test_current_verified_listing_fact_overrides_old_listing_observation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    for source, fetched, delisted in [
        ('tushare/stock_basic', '2026-10-01T00:00:00Z', None),
        ('tushare_relay/stock_basic', '2026-10-26T00:00:00Z', '20261019'),
    ]:
        upsert_stock_basic_records([{'ts_code': '601198.SH', 'name': 'Example',
            'list_date': '20150226', 'delist_date': delisted}],
            source_id=source, fetched_at=fetched, quality_status='passed')
    conn=connection.get_conn()
    try:
        rows=canonical._stock_basic_for_date(conn, '2026-10-23')
    finally:
        conn.close()
    assert rows['601198']['is_active_on_date'] is False


def test_canonical_api_roundtrip(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    _seed()
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id,
             fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:concept:BK003", "concept", "BK003", "Choice AI", "choice/sector", "2026-08-28", "choice-v1", "catalog_only", "2026-08-28"),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date,
             is_member, source_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:concept:BK003", "concept", "BK003", "000001", "2026-08-28", 1, "choice/sector", "2026-08-28", "choice-v1", "verified", "{}"),
        )
        conn.commit()
    finally:
        conn.close()
    client = TestClient(app)

    response = client.post(
        "/api/v2/history/sector-daily/system/materialize",
        json={"start_date": "2026-08-28", "end_date": "2026-08-28", "only_missing_raw": False},
    )
    read = client.get("/api/v2/history/sector-daily/system", params={"trade_date": "2026-08-28"})
    quality = client.get("/api/v2/history/quality/sector-daily/system", params={"trade_date": "2026-08-28"})

    assert response.status_code == 200
    assert response.json()["data"]["written_count"] == 1
    assert read.json()["data"]["records"][0]["record_layer"] == "canonical"
    assert quality.json()["data"]["sector_source_id"] == "choice/sector"
    assert quality.json()["data"]["coverage_pct"] == 100.0


def test_choice_source_materializes_from_choice_membership(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id, fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:industry:004001", "industry", "004001", "农林牧渔", "choice/sector", "2026-08-28", "choice-sector-catalog-v2", "catalog_only", "2026-08-28"),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date, is_member, source_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:industry:004001", "industry", "004001", "000001", "2026-08-28", 1, "choice/sector", "2026-08-28", "choice-sector-v1", "verified", "{}"),
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [{"trade_date": "2026-08-28", "stock_code": "000001.SZ", "stock_name": "平安银行", "pct_change": 2.0, "amount": 100, "volume": 10}],
        source_id="tushare/daily",
        quality_status="verified",
    )
    result = canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    assert result["written_count"] == 1
    conn = get_conn()
    try:
        assert conn.execute(
            "SELECT member_source_id FROM sector_daily_canonical_v2 WHERE trade_date=? AND sector_code=?",
            ("2026-08-28", "004001"),
        ).fetchone()[0] == "choice/sector"
    finally:
        conn.close()


def test_choice_system_read_counts_confirmed_empty_without_using_legacy_rows(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.executemany(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id,
             fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("choice:concept:BK001", "concept", "BK001", "Choice AI", "choice/sector", "2026-08-28", "choice-v1", "catalog_only", "2026-08-28"),
                ("choice:concept:BK002", "concept", "BK002", "Choice Empty", "choice/sector", "2026-08-28", "choice-v1", "catalog_only", "2026-08-28"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_observation_v2
            (observation_id, sector_id, sector_type, sector_code, as_of_date,
             catalog_version, source_status, observation_state, verification_state,
             materialization_status, is_accounted, retryable, attempt_count,
             raw_member_count, parsed_member_count, eligible_member_count,
             usable_member_count, malformed_count, duplicate_count,
             unmatched_codes_json, excluded_codes_json, error_code, error_message,
             evidence_json, source_run_id, fetched_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("obs-1", "choice:concept:BK001", "concept", "BK001", "2026-08-28", "choice-v1", "ok", "members_observed", "not_required", "ready", 1, 0, 1, 1, 1, 1, 1, 0, 0, "[]", "[]", 0, None, "{}", None, "2026-08-28", "2026-08-28"),
                ("obs-2", "choice:concept:BK002", "concept", "BK002", "2026-08-28", "choice-v1", "no_observation", "empty_pending_check", "confirmed", "not_ready", 1, 0, 1, 0, 0, 0, 0, 0, 0, "[]", "[]", 0, None, "{}", None, "2026-08-28", "2026-08-28"),
            ],
        )
        conn.commit()
    finally:
        conn.close()
    upsert_sector_daily_records(
        [{"trade_date": "2026-08-28", "sector_code": "BK002", "sector_name": "Legacy row", "pct_change": 99.0}],
        source_id="tushare/ths_daily",
        quality_status="passed",
    )
    upsert_stock_daily_records(
        [{"trade_date": "2026-08-28", "stock_code": "000001.SZ", "stock_name": "平安银行", "pct_change": 2.0, "amount": 100, "volume": 10}],
        source_id="tushare/daily",
        quality_status="verified",
    )
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date,
             is_member, source_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:concept:BK001", "concept", "BK001", "000001", "2026-08-28", 1, "choice/sector", "2026-08-28", "choice-v1", "verified", "{}"),
        )
        conn.commit()
    finally:
        conn.close()

    canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    quality = canonical.get_system_sector_daily_quality(
        trade_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    rows = canonical.list_system_sector_daily_records(
        trade_date="2026-08-28",
        sector_source_id="choice/sector",
        limit=10,
    )
    client = TestClient(app)
    api_quality = client.get(
        "/api/v2/history/quality/sector-daily/system",
        params={"trade_date": "2026-08-28", "sector_source_id": "choice/sector"},
    )
    api_rows = client.get(
        "/api/v2/history/sector-daily/system",
        params={"trade_date": "2026-08-28", "sector_source_id": "choice/sector"},
    )
    from app.data_sources import router as data_router

    routed = data_router.get_sector_daily(
        limit=10,
        trade_date="2026-08-28",
        sector_source_id="choice/sector",
    )

    assert quality["expected_sector_count"] == 2
    assert quality["canonical_sector_count"] == 1
    assert quality["confirmed_empty_count"] == 1
    assert quality["resolved_sector_count"] == 2
    assert quality["missing_sector_count"] == 0
    assert quality["status"] == "passed"
    assert len(rows) == 1
    assert rows[0]["sector_code"] == "BK001"
    assert rows[0]["member_source_id"] == "choice/sector"
    assert api_quality.status_code == 200
    assert api_quality.json()["data"]["status"] == "passed"
    assert api_rows.status_code == 200
    assert api_rows.json()["data"]["records"][0]["sector_code"] == "BK001"
    assert routed["ok"] is True
    assert routed["data"]["source"]["source_id"] == "derived/sector_daily_canonical_v1"
    assert routed["data"]["records"][0]["sector_code"] == "BK001"

    formal_quality = canonical.get_choice_sector_daily_quality(trade_date="2026-08-28")
    assert formal_quality["sector_source_id"] == "choice/sector"
    assert formal_quality["record_layer"] == "canonical"
    assert formal_quality["sector_count"] == 1
    assert formal_quality["source_id"] == "choice/sector"

    conn = get_conn()
    try:
        conn.execute(
            "DELETE FROM sector_daily_canonical_v2 WHERE trade_date=? AND sector_code=?",
            ("2026-08-28", "BK001"),
        )
        conn.commit()
    finally:
        conn.close()
    missing_quality = canonical.get_system_sector_daily_quality(
        trade_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    assert missing_quality["missing_sector_count"] == 1
    assert missing_quality["missing_sectors"][0]["sector_code"] == "BK001"


def test_choice_system_read_counts_zero_usable_member_observation_as_confirmed_empty(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id,
             fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:concept:BK003", "concept", "BK003", "No usable A-share", "choice/sector", "2026-08-28", "choice-v1", "catalog_only", "2026-08-28"),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_observation_v2
            (observation_id, sector_id, sector_type, sector_code, as_of_date,
             catalog_version, source_status, observation_state, verification_state,
             materialization_status, is_accounted, retryable, attempt_count,
             raw_member_count, parsed_member_count, eligible_member_count,
             usable_member_count, malformed_count, duplicate_count,
             unmatched_codes_json, excluded_codes_json, error_code, error_message,
             evidence_json, source_run_id, fetched_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("obs-3", "choice:concept:BK003", "concept", "BK003", "2026-08-28", "choice-v1", "ok", "members_observed", "not_required", "not_ready", 1, 0, 1, 79, 79, 0, 0, 0, 0, "[]", "[]", "", "", "{}", None, "2026-08-28", "2026-08-28"),
        )
        conn.commit()
    finally:
        conn.close()

    quality = canonical.get_system_sector_daily_quality(
        trade_date="2026-08-28",
        sector_source_id="choice/sector",
    )

    assert quality["expected_sector_count"] == 1
    assert quality["confirmed_empty_count"] == 1
    assert quality["resolved_sector_count"] == 1
    assert quality["missing_sector_count"] == 0
    assert quality["status"] == "passed"


def test_choice_materialization_replaces_older_canonical_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-28"])
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id,
             fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:industry:BK001", "industry", "BK001", "Choice sector", "choice/sector", "2026-08-28", "choice-v1", "catalog_only", "2026-08-28"),
        )
        conn.execute(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date,
             is_member, source_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:industry:BK001", "industry", "BK001", "000001", "2026-08-28", 1, "choice/sector", "2026-08-28", "choice-v1", "verified", "{}"),
        )
        conn.commit()
    finally:
        conn.close()
    upsert_stock_daily_records(
        [{"trade_date": "2026-08-28", "stock_code": "000001.SZ", "stock_name": "平安银行", "pct_change": 2.0, "amount": 100, "volume": 10}],
        source_id="tushare/daily",
        quality_status="verified",
    )
    canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    conn = get_conn()
    try:
        conn.execute(
            "UPDATE sector_daily_canonical_v2 SET member_source_id=? WHERE trade_date=? AND sector_code=?",
            ("legacy/membership", "2026-08-28", "BK001"),
        )
        conn.commit()
    finally:
        conn.close()

    result = canonical.materialize_sector_daily_canonical(
        start_date="2026-08-28",
        end_date="2026-08-28",
        sector_source_id="choice/sector",
    )
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT member_source_id FROM sector_daily_canonical_v2 WHERE trade_date=? AND sector_code=?",
            ("2026-08-28", "BK001"),
        ).fetchone()
    finally:
        conn.close()

    assert result["replaced_existing_count"] == 1
    assert row["member_source_id"] == "choice/sector"


def test_choice_materialization_excludes_future_listed_members(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-09-10"])
    from app.db.connection import get_conn, init_db

    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO choice_sector_registry_v2
            (sector_id, sector_type, sector_code, canonical_name, source_id,
             fetched_at, data_version, quality_status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("choice:industry:004001", "industry", "004001", "农林牧渔", "choice/sector", "2026-09-10", "choice-v1", "catalog_only", "2026-09-10"),
        )
        conn.executemany(
            """
            INSERT INTO choice_sector_membership_v2
            (sector_id, sector_type, sector_code, stock_code, as_of_date,
             is_member, source_id, fetched_at, data_version, quality_status, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("choice:industry:004001", "industry", "004001", "000001", "2026-09-10", 1, "choice/sector", "2026-09-10", "choice-v1", "verified", "{}"),
                ("choice:industry:004001", "industry", "004001", "688801", "2026-09-10", 1, "choice/sector", "2026-09-10", "choice-v1", "verified", "{}"),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    upsert_stock_basic_records(
        [
            {"stock_code": "000001", "stock_name": "平安银行", "list_date": "19910403"},
            {"stock_code": "688801", "stock_name": "未来科技", "list_date": "20260911"},
        ],
        source_id="tushare/stock_basic",
        fetched_at="2026-09-10",
        data_version="stock-basic-v1",
        quality_status="verified",
    )
    upsert_stock_daily_records(
        [{"trade_date": "2026-09-10", "stock_code": "000001.SZ", "stock_name": "平安银行", "pct_change": 2.0, "amount": 100, "volume": 10}],
        source_id="tushare/daily",
        quality_status="verified",
    )

    result = canonical.materialize_sector_daily_canonical(
        start_date="2026-09-10",
        end_date="2026-09-10",
        sector_source_id="choice/sector",
    )
    assert result["status"] == "passed"
    assert result["days"][0]["excluded_non_active_member_count"] == 1
    assert result["days"][0]["missing_stock_sector_count"] == 0

    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT stock_count, observed_stock_count, missing_stock_count, evidence_json "
            "FROM sector_daily_canonical_v2 WHERE trade_date=? AND sector_code=?",
            ("2026-09-10", "004001"),
        ).fetchone()
    finally:
        conn.close()
    assert row["stock_count"] == 1
    assert row["observed_stock_count"] == 1
    assert row["missing_stock_count"] == 0
    assert '"excluded_non_active_member_count": 1' in row["evidence_json"]
