from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.data_history.sector_daily import (
    get_sector_daily_quality,
    list_sector_daily_records,
    upsert_sector_daily_records,
)
from app.data_history import sector_daily_adapter
from app.data_history.source_governance import SourceBaselineGateError
from app.data_sources import router as data_router
from app.db import connection
from app.main import app


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "sector.db")


def _records():
    return [
        {
            "trade_date": "20260801",
            "sector_code": "BK001",
            "sector_name": "AI Hardware",
            "pct_change": "3.2",
            "amount": "125000000",
            "up_count": 18,
            "down_count": 2,
        },
        {
            "trade_date": "20260801",
            "sector_name": "Solar PV",
            "pct_change": "-0.8",
            "amount": "64000000",
        },
    ]


def test_sector_upsert_is_idempotent_and_uses_name_fallback(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    first = upsert_sector_daily_records(_records(), source_id="fake/sector")
    second = upsert_sector_daily_records(_records(), source_id="fake/sector")

    rows = list_sector_daily_records(trade_date="2026-08-01", limit=10)
    quality = get_sector_daily_quality()

    assert first["written_count"] == 2
    assert second["written_count"] == 2
    assert len(rows) == 2
    assert quality["row_count"] == 2
    assert quality["sector_count"] == 2
    assert quality["max_trade_date"] == "2026-08-01"
    assert quality["source_count"] == 1


def test_sector_history_api(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    written = client.post(
        "/api/v2/history/sector-daily",
        json={"source_id": "fake/sector", "records": _records()},
    )
    read = client.get("/api/v2/history/sector-daily?trade_date=2026-08-01")
    quality = client.get("/api/v2/history/quality/sector-daily")
    overview = client.get("/api/v2/history/quality/overview")

    assert written.status_code == 200
    assert written.json()["data"]["written_count"] == 2
    assert read.json()["data"]["count"] == 2
    assert quality.json()["data"]["sector_source_id"] == "choice/sector"
    assert quality.json()["data"]["sector_count"] == 0
    assert overview.json()["data"]["tables"]["sector_daily_v2"]["sector_source_id"] == "choice/sector"
    assert overview.json()["data"]["tables"]["sector_daily_v2"]["sector_count"] == 0


def test_sector_router_prefers_local_history(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    upsert_sector_daily_records(_records(), source_id="fake/sector")

    def fail_external(*args, **kwargs):
        raise AssertionError("external sector source should not be called")

    monkeypatch.setattr(data_router, "read_category", fail_external)
    result = data_router.get_sector_daily(limit=5, trade_date="2026-08-01")

    assert result["ok"] is True
    assert result["data"]["source"]["audit_status"] == "historical_local"
    assert result["data"]["records"][0]["trade_date"] == "2026-08-01"


def test_governed_sector_adapter_requires_baseline_and_writes_evidence(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.market_universe.sectors import upsert_sector_registry_records

    upsert_sector_registry_records(
        [
            {"sector_type": "concept", "sector_code": "885001.TI", "sector_name": "示例行业"},
            {"sector_type": "concept", "sector_code": "885002.TI", "sector_name": "示例概念"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    approved = {
        "baseline_id": "baseline-sector-1",
        "source_probe_job_id": "probe-sector-1",
        "primary_source_id": "tushare/ths_daily",
        "operational_status": "ready_with_warnings",
    }
    monkeypatch.setattr(sector_daily_adapter, "require_approved_baseline", lambda *args, **kwargs: approved)
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: {
            "ok": True,
            "data": {
                "row_count": 2,
                "returned_count": 2,
                "quality_flags": [],
                "records": [
                    {
                        "trade_date": "2026-08-07",
                        "sector_code": "885001.TI",
                        "sector_name": "示例行业",
                        "pct_change": 2.1,
                        "amount": 1000000,
                    },
                    {
                        "trade_date": "2026-08-07",
                        "sector_code": "885002.TI",
                        "sector_name": "示例概念",
                        "pct_change": -0.3,
                        "amount": 800000,
                    },
                ],
            },
        },
    )

    result = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")
    repeated = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")
    rows = list_sector_daily_records(trade_date="2026-08-07", limit=10)

    assert result["status"] == "succeeded"
    assert repeated["write"]["written_count"] == 2
    assert len(rows) == 2
    assert result["read"]["excluded_non_target_market_count"] == 0
    assert {row["baseline_id"] for row in rows} == {"baseline-sector-1"}
    assert {row["source_probe_job_id"] for row in rows} == {"probe-sector-1"}


def test_governed_sector_adapter_materializes_recoverable_gap_after_raw_write(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.data_history import sector_daily_canonical as canonical
    from app.data_history.stock_daily import upsert_stock_daily_records
    from app.market_universe.sectors import upsert_sector_membership_records, upsert_sector_registry_records

    upsert_sector_registry_records(
        [{"sector_type": "concept", "sector_code": "885001.TI", "sector_name": "示例概念"}],
        source_id="fake/catalog",
        quality_status="verified",
    )
    upsert_sector_membership_records(
        [
            {
                "sector_type": "concept",
                "sector_code": "885001.TI",
                "sector_name": "示例概念",
                "stock_code": "000001.SZ",
                "as_of_date": "2026-08-07",
            },
        ],
        source_id="fake/membership",
        quality_status="verified",
    )
    upsert_stock_daily_records(
        [{
            "trade_date": "2026-08-07",
            "stock_code": "000001.SZ",
            "stock_name": "平安银行",
            "pct_change": 2.0,
            "amount": 100,
            "volume": 10,
        }],
        source_id="tushare/daily",
        quality_status="verified",
    )
    monkeypatch.setattr(sector_daily_adapter, "require_approved_baseline", lambda *args, **kwargs: {"baseline_id": "baseline-sector-1"})
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: {
            "ok": True,
            "data": {
                "records": [],
                "row_count": 0,
                "returned_count": 0,
                "quality_flags": [],
            },
        },
    )
    monkeypatch.setattr(canonical, "get_open_trade_dates", lambda *_args, **_kwargs: ["2026-08-07"])

    result = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")

    assert result["status"] == "degraded"
    assert result["write"]["written_count"] == 0
    assert result["canonical_materialization"]["written_count"] == 1
    rows = canonical.list_system_sector_daily_records(trade_date="2026-08-07", limit=10)
    assert rows[0]["record_layer"] == "canonical"
    assert rows[0]["sector_code"] == "885001.TI"


def test_sector_adapter_keeps_raw_success_when_canonical_materialization_fails(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.market_universe.sectors import upsert_sector_registry_records

    upsert_sector_registry_records(
        [
            {"sector_type": "concept", "sector_code": "885001.TI", "sector_name": "示例概念"},
            {"sector_type": "concept", "sector_code": "885002.TI", "sector_name": "缺失概念"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "require_approved_baseline",
        lambda *args, **kwargs: {"baseline_id": "baseline-sector-1"},
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: {
            "ok": True,
            "data": {
                "records": [{
                    "trade_date": "2026-08-07",
                    "sector_code": "885001.TI",
                    "sector_name": "示例概念",
                    "pct_change": 1.0,
                }],
            },
        },
    )
    monkeypatch.setattr(
        "app.data_history.sector_daily_canonical.materialize_sector_daily_canonical",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("canonical unavailable")),
    )

    result = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")

    assert result["status"] == "partial"
    assert result["write"]["written_count"] == 1
    assert result["canonical_materialization"]["status"] == "failed"
    assert "canonical unavailable" in result["canonical_materialization"]["error"]


def test_governed_sector_adapter_blocks_before_source_read_when_baseline_rejected(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    monkeypatch.setattr(
        sector_daily_adapter,
        "require_approved_baseline",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            SourceBaselineGateError(
                "source_not_approved",
                "source is not approved",
                category="sector_daily",
                source_id="fake/sector",
            )
        ),
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("source read must not start before governance passes")
        ),
    )

    try:
        sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07", source_id="fake/sector")
    except SourceBaselineGateError as exc:
        assert exc.code == "source_not_approved"
    else:
        raise AssertionError("rejected source should stop before the read")


def test_governed_sector_adapter_filters_rows_outside_current_catalog(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.market_universe.sectors import upsert_sector_registry_records

    upsert_sector_registry_records(
        [{"sector_type": "concept", "sector_code": "885001.TI", "sector_name": "示例概念"}],
        source_id="fake/catalog",
        quality_status="verified",
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "require_approved_baseline",
        lambda *args, **kwargs: {"baseline_id": "baseline-sector-1", "source_probe_job_id": "probe-sector-1"},
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: {
            "ok": True,
            "data": {
                "records": [
                    {"trade_date": "2026-08-07", "sector_code": "885001.TI", "sector_name": "示例概念", "pct_change": 1.0},
                    {"trade_date": "2026-08-07", "sector_code": "861018.TI", "sector_name": "非目标市场", "pct_change": 2.0},
                ],
            },
        },
    )

    result = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")

    assert result["write"]["written_count"] == 1
    assert result["read"]["target_market_row_count"] == 1
    assert result["read"]["excluded_non_target_market_count"] == 1


def test_governed_sector_adapter_marks_catalog_rows_missing_from_source(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    from app.market_universe.sectors import upsert_sector_registry_records

    upsert_sector_registry_records(
        [
            {"sector_type": "industry", "sector_code": "700301.TI", "sector_name": "示例行业一"},
            {"sector_type": "industry", "sector_code": "700302.TI", "sector_name": "示例行业二"},
        ],
        source_id="fake/catalog",
        quality_status="verified",
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "require_approved_baseline",
        lambda *args, **kwargs: {"baseline_id": "baseline-sector-1", "source_probe_job_id": "probe-sector-1"},
    )
    monkeypatch.setattr(
        sector_daily_adapter,
        "read_source",
        lambda *args, **kwargs: {
            "ok": True,
            "data": {
                "records": [
                    {"trade_date": "2026-08-07", "sector_code": "700301.TI", "pct_change": 1.0},
                ],
            },
        },
    )

    result = sector_daily_adapter.fetch_and_write_sector_daily("2026-08-07")

    assert result["status"] == "partial"
    assert result["read"]["source_no_observation_sector_count"] == 1
    assert result["read"]["source_no_observation_sector_codes"] == ["700302.TI"]


def test_sector_fetch_write_api_requires_explicit_confirmation(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    client = TestClient(app)

    rejected = client.post(
        "/api/v2/history/sector-daily/fetch-write",
        json={"trade_date": "2026-08-07"},
    )

    assert rejected.status_code == 200
    assert rejected.json()["ok"] is False
    assert rejected.json()["data"]["code"] == "legacy_sector_daily_writer_disabled"
    assert rejected.json()["data"]["replacement"] == "choice_sector_canonical_update"
