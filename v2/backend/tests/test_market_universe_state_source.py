from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.market_universe.state_source import (
    audit_history_state_sources,
    get_history_state_source_capabilities,
)


def _fake_requester(endpoint: str, params: dict, fields: str) -> dict:
    if endpoint == "stock_st":
        assert "trade_date" in params
    elif endpoint != "stock_basic":
        assert params["ts_code"] == "000001.SZ"
    if endpoint == "stock_basic":
        return {
            "fields": ["ts_code", "name", "list_date", "list_status"],
            "items": [["000001.SZ", "One Bank", "19910403", "L"]],
        }
    if endpoint == "namechange":
        return {
            "fields": ["ts_code", "name", "start_date", "end_date"],
            "items": [["000001.SZ", "Old Bank", "20200101", "20221231"]],
        }
    if endpoint == "suspend_d":
        return {
            "fields": ["ts_code", "trade_date", "suspend_timing", "suspend_type"],
            "items": [["000001.SZ", "20260801", None, "S"]],
        }
    if endpoint == "stock_st":
        return {
            "fields": ["ts_code", "name", "trade_date", "type", "type_name"],
            "items": [["000001.SZ", "ST Old Bank", "20260801", "ST", "risk"] ],
        }
    raise AssertionError(endpoint)


def test_capability_manifest_keeps_strict_gate_explicit():
    report = get_history_state_source_capabilities()
    assert set(report["required_facets"]) == {
        "listing_boundary",
        "name_history",
        "suspension_history",
        "st_history",
    }
    assert report["strict_ready"] is False
    assert "st_history_source_window_limited" in report["blocking_reasons"]


def test_history_source_audit_separates_facets_and_does_not_write_history():
    report = audit_history_state_sources(
        stock_code="000001.SZ",
        start_date="2026-01-01",
        end_date="2026-08-04",
        requester=_fake_requester,
    )
    assert report["strict_ready"] is False
    assert report["writes_business_history"] is False
    assert report["facet_status"]["listing_boundary"]["status"] == "passed"
    assert report["facet_status"]["name_history"]["status"] == "passed"
    assert report["facet_status"]["suspension_history"]["status"] == "passed"
    assert report["facet_status"]["st_history"]["status"] == "passed"
    assert "name_history_requires_reconstruction" in report["blocking_reasons"]
    assert report["facet_status"]["suspension_history"]["latest_date"] == "2026-08-01"


def test_history_source_audit_reports_schema_failure_without_throwing():
    def broken_requester(endpoint: str, params: dict, fields: str) -> dict:
        if endpoint == "namechange":
            return {"fields": ["ts_code"], "items": [["000001.SZ"]]}
        return _fake_requester(endpoint, params, fields)

    report = audit_history_state_sources(requester=broken_requester)
    name_result = report["facet_status"]["name_history"]
    assert name_result["status"] == "degraded"
    assert name_result["error_type"] == "schema_missing_fields"
    assert report["strict_ready"] is False


def test_history_source_capability_api(monkeypatch, tmp_path):
    client = TestClient(app)
    response = client.get("/api/v2/universe/master/history/source-capabilities")
    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is False
    assert response.json()["data"]["required_facets"]


def test_history_verification_api_is_dry_run_by_default(monkeypatch, tmp_path):
    from app.market_universe.state import upsert_stock_master_history_records

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "verify.db")
    upsert_stock_master_history_records(
        [{
            "stock_code": "000001",
            "as_of_date": "2025-05-06",
            "name": "One Bank",
            "list_status": "L",
            "is_st": 0,
            "is_suspended": 0,
            "list_date": "20200101",
            "raw_evidence": {
                "name_source": "current_master_fallback",
                "st_membership_on_date": False,
                "suspension_source": "daily_quote_reference",
            },
        }],
        source_id="tushare/history-state-materialized",
        source_run_id="api-verification",
        quality_status="partial",
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/universe/master/history/verify",
        json={"source_id": "tushare/history-state-materialized", "source_run_id": "api-verification"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["strict_ready"] is True
    assert response.json()["data"]["write"] is False

def test_empty_sample_is_not_misclassified_as_source_failure():
    def empty_event_requester(endpoint: str, params: dict, fields: str) -> dict:
        if endpoint == "stock_basic":
            return _fake_requester(endpoint, params, fields)
        if endpoint in {"namechange", "suspend_d", "stock_st"}:
            required = fields.split(",")
            return {"fields": required, "items": []}
        raise AssertionError(endpoint)

    report = audit_history_state_sources(requester=empty_event_requester)
    name_result = report["facet_status"]["name_history"]
    suspend_result = report["facet_status"]["suspension_history"]
    assert name_result["status"] == "passed"
    assert name_result["coverage_status"] == "empty_sample"
    assert suspend_result["status"] == "passed"
    assert "name_history_sample_empty" in report["blocking_reasons"]


def test_name_change_events_materialize_known_and_unknown_states():
    from app.market_universe.state_source import materialize_name_history

    report = materialize_name_history(
        [
            {
                "name": "Old Bank",
                "start_date": "20200101",
                "end_date": "20200331",
            },
            {"name": "New Bank", "start_date": "20200401"},
        ],
        ["20191231", "20200203", "20200401", "20200501"],
    )

    assert report["status"] == "reconstructed"
    assert report["states"]["2019-12-31"]["status"] == "unknown"
    assert report["states"]["2020-02-03"]["canonical_name"] == "Old Bank"
    assert report["states"]["2020-04-01"]["canonical_name"] == "New Bank"
    assert report["states"]["2020-05-01"]["quality_status"] == "reconstructed"
    assert report["intervals"][-1]["end_date"] == "2020-05-01"
    assert report["intervals"][-1]["open_ended"] is True


def test_suspension_events_pair_intervals_and_keep_pre_event_unknown():
    from app.market_universe.state_source import materialize_suspension_history

    report = materialize_suspension_history(
        [
            {"trade_date": "20200102", "suspend_type": "S"},
            {"trade_date": "20200106", "suspend_type": "R"},
            {"trade_date": "20200110", "suspend_type": "S"},
        ],
        [
            "20200101",
            "20200102",
            "20200105",
            "20200106",
            "20200109",
            "20200110",
            "20200111",
        ],
    )

    states = report["states"]
    assert states["2020-01-01"]["status"] == "unknown"
    assert states["2020-01-02"]["event_is_suspended"] is True
    assert states["2020-01-05"]["event_is_suspended"] is True
    assert states["2020-01-06"]["event_is_suspended"] is False
    assert states["2020-01-09"]["event_is_suspended"] is False
    assert states["2020-01-10"]["event_is_suspended"] is True
    assert states["2020-01-11"]["event_is_suspended"] is True
    assert report["intervals"][0]["end_date"] == "2020-01-05"
    assert report["intervals"][1]["open_ended"] is True


def test_suspension_event_before_window_establishes_state_inside_window():
    from app.market_universe.state_source import materialize_suspension_history

    report = materialize_suspension_history(
        [
            {"trade_date": "20191230", "suspend_type": "S"},
            {"trade_date": "20200103", "suspend_type": "R"},
        ],
        ["20200101", "20200103"],
    )

    assert report["states"]["2020-01-01"]["event_is_suspended"] is True
    assert report["states"]["2020-01-03"]["event_is_suspended"] is False
    assert report["intervals"][0]["start_date"] == "2020-01-01"


def test_same_day_suspension_conflict_is_not_silently_resolved():
    from app.market_universe.state_source import materialize_suspension_history

    report = materialize_suspension_history(
        [
            {"trade_date": "20200102", "suspend_type": "S"},
            {"trade_date": "20200102", "suspend_type": "R"},
        ],
        ["20200101", "20200102"],
    )

    assert report["status"] == "partial"
    assert report["states"]["2020-01-02"]["status"] == "conflict"
    assert report["states"]["2020-01-02"]["is_suspended"] is None


def test_history_state_sample_report_is_non_persistent_and_exposes_comparison_gap():
    from app.market_universe.state_source import build_history_state_sample_report

    report = build_history_state_sample_report(
        stock_code="000001.SZ",
        start_date="2020-01-01",
        end_date="2020-01-10",
        target_dates=["2020-01-02", "2020-01-03", "2020-01-06"],
        requester=_fake_requester,
    )

    assert report["target_date_count"] == 3
    assert report["source_events"]["namechange"]["sample_count"] == 1
    assert report["source_events"]["suspend_d"]["sample_count"] == 1
    assert report["source_events"]["stock_st"]["status"] == "passed"
    assert report["name_history"]["states"]["2020-01-02"]["canonical_name"] == "Old Bank"
    assert report["suspension_history"]["states"]["2020-01-02"]["is_suspended"] is None
    assert report["st_history"]["states"]["2020-01-02"]["is_st"] is False
    assert report["st_history"]["states"]["2020-01-02"]["reason_code"] == "daily_membership_absent"
    assert report["comparison"]["checks"]["st_history_authoritative"] == "passed"
    assert report["comparison"]["status"] == "pending_external_reference"
    assert report["strict_ready"] is False
    assert report["writes_business_history"] is False


def test_history_state_sample_report_api(monkeypatch):
    from app.api import market_universe as market_universe_api

    monkeypatch.setattr(
        market_universe_api,
        "build_history_state_sample_report",
        lambda **kwargs: {
            "stock_code": kwargs["stock_code"],
            "target_date_count": len(kwargs["target_dates"]),
            "strict_ready": False,
            "writes_business_history": False,
        },
    )
    client = TestClient(app)
    response = client.post(
        "/api/v2/universe/master/history/source-sample-report",
        json={
            "stock_code": "000001.SZ",
            "target_dates": ["2020-01-02", "2020-01-03"],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["target_date_count"] == 2
    assert payload["data"]["writes_business_history"] is False


def test_repeated_daily_suspend_rows_extend_one_interval():
    from app.market_universe.state_source import materialize_suspension_history

    report = materialize_suspension_history(
        [
            {"trade_date": "20200102", "suspend_type": "S"},
            {"trade_date": "20200103", "suspend_type": "S"},
            {"trade_date": "20200104", "suspend_type": "R"},
        ],
        ["20200101", "20200102", "20200103", "20200104"],
    )

    assert report["status"] == "reconstructed"
    assert report["conflicts"] == []
    assert report["intervals"] == [
        {
            "start_date": "2020-01-02",
            "end_date": "2020-01-03",
            "event_index": 0,
            "resume_event_index": 2,
            "suspend_timing": None,
            "open_ended": False,
        }
    ]
    assert report["states"]["2020-01-03"]["event_is_suspended"] is True
    assert report["states"]["2020-01-04"]["event_is_suspended"] is False


def test_sample_report_cross_checks_suspension_against_daily_quotes():
    from app.market_universe.state_source import build_history_state_sample_report

    def requester(endpoint: str, params: dict, fields: str) -> dict:
        if endpoint == "namechange":
            return {
                "fields": ["ts_code", "name", "start_date"],
                "items": [["000001.SZ", "Old Bank", "20200101"]],
            }
        if endpoint == "suspend_d":
            return {
                "fields": ["ts_code", "trade_date", "suspend_type"],
                "items": [
                    ["000001.SZ", "20200102", "S"],
                    ["000001.SZ", "20200103", "S"],
                    ["000001.SZ", "20200104", "R"],
                ],
            }
        if endpoint == "stock_st":
            return {
                "fields": ["ts_code", "name", "trade_date", "type", "type_name"],
                "items": [["000001.SZ", "ST Old Bank", "20200102", "ST", "risk"]],
            }
        if endpoint == "daily":
            return {
                "fields": ["ts_code", "trade_date"],
                "items": [
                    ["000001.SZ", "20200101"],
                    ["000001.SZ", "20200104"],
                ],
            }
        raise AssertionError(endpoint)

    report = build_history_state_sample_report(
        stock_code="000001.SZ",
        start_date="2020-01-01",
        end_date="2020-01-04",
        target_dates=["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-04"],
        requester=requester,
    )

    assert report["comparison"]["checks"]["suspension_vs_daily"] == "passed"
    assert report["comparison"]["checks"]["name_history_independent"] == "passed"
    assert report["comparison"]["status"] == "passed"
    assert report["comparison"]["metrics"]["contradictory_quote_count"] == 0
    assert report["comparison"]["metrics"]["unexplained_missing_count"] == 0
    assert report["source_events"]["daily_reference"]["sample_count"] == 2



def test_materialize_st_history_keeps_source_window_and_daily_membership_explicit():
    from app.market_universe.state_source import materialize_st_history

    report = materialize_st_history(
        [
            {
                "ts_code": "000001.SZ",
                "name": "ST Old Bank",
                "trade_date": "20200102",
                "type": "ST",
                "type_name": "risk",
            }
        ],
        ["20151231", "20200101", "20200102", "20200103"],
    )

    assert report["status"] == "partial"
    assert report["states"]["2015-12-31"]["is_st"] is None
    assert report["states"]["2015-12-31"]["reason_code"] == "source_history_unavailable"
    assert report["states"]["2020-01-01"]["is_st"] is False
    assert report["states"]["2020-01-02"]["is_st"] is True
    assert report["states"]["2020-01-02"]["source_event_indexes"] == [0]
    assert report["states"]["2020-01-03"]["is_st"] is False
    assert "st_history_source_history_unavailable" in report["blocking_reasons"]


def test_materialize_st_history_does_not_turn_permission_failure_into_not_st():
    from app.market_universe.state_source import materialize_st_history

    report = materialize_st_history(
        [],
        ["20200102"],
        source_status="failed",
    )

    assert report["states"]["2020-01-02"]["is_st"] is None
    assert report["states"]["2020-01-02"]["reason_code"] == "source_failed"
    assert "st_history_source_failed" in report["blocking_reasons"]

def test_conservative_suspension_resolver_requires_consistent_evidence():
    from app.market_universe.state_source import (
        materialize_suspension_history,
        resolve_suspension_history_against_daily,
    )

    raw = materialize_suspension_history(
        [
            {"trade_date": "20200102", "suspend_type": "S"},
            {"trade_date": "20200103", "suspend_type": "S"},
            {"trade_date": "20200104", "suspend_type": "R"},
        ],
        ["20200101", "20200102", "20200103", "20200104"],
    )
    resolved = resolve_suspension_history_against_daily(
        raw,
        ["20200101", "20200104"],
    )

    assert resolved["status"] == "resolved"
    assert resolved["states"]["2020-01-01"]["is_suspended"] is False
    assert resolved["states"]["2020-01-02"]["is_suspended"] is True
    assert resolved["states"]["2020-01-03"]["quality_status"] == "partial"
    assert resolved["states"]["2020-01-04"]["is_suspended"] is False


def test_conservative_resolver_keeps_open_interval_unknown():
    from app.market_universe.state_source import (
        materialize_suspension_history,
        resolve_suspension_history_against_daily,
    )

    raw = materialize_suspension_history(
        [{"trade_date": "20200102", "suspend_type": "S"}],
        ["20200101", "20200102", "20200103"],
    )
    resolved = resolve_suspension_history_against_daily(raw, [])

    assert resolved["states"]["2020-01-02"]["is_suspended"] is None
    assert resolved["states"]["2020-01-02"]["reason_code"] == "suspension_end_unproven"
    assert "suspension_open_interval_unresolved" in resolved["blocking_reasons"]


def test_history_source_audit_classifies_permission_failures():
    from app.market_universe.state_source import audit_history_state_sources

    def permission_requester(endpoint: str, params: dict, fields: str) -> dict:
        if endpoint == "stock_st":
            raise RuntimeError("no access to endpoint stock_st")
        return _fake_requester(endpoint, params, fields)

    report = audit_history_state_sources(
        start_date="2016-01-01",
        end_date="2026-08-03",
        requester=permission_requester,
    )

    result = report["facet_status"]["st_history"]
    assert result["status"] == "failed"
    assert result["error_type"] == "permission_denied"
    assert "st_history_permission_denied" in report["blocking_reasons"]


def test_stock_st_preflight_rejects_pre_2016_window_without_network_call():
    from app.market_universe.state_source import audit_history_state_sources

    called = []

    def requester(endpoint: str, params: dict, fields: str) -> dict:
        called.append(endpoint)
        raise AssertionError("pre-2016 stock_st should not be requested")

    report = audit_history_state_sources(
        start_date="1990-01-01",
        end_date="2014-12-31",
        requester=requester,
    )

    result = report["facet_status"]["st_history"]
    assert result["status"] == "degraded"
    assert result["coverage_status"] == "outside_source_history"
    assert result["error_type"] == "source_history_unavailable"
    assert "stock_st" not in called


def test_stock_st_overlap_window_is_marked_partial_and_clipped_to_source_start():
    from app.market_universe.state_source import audit_history_state_sources

    calls = []

    def requester(endpoint: str, params: dict, fields: str) -> dict:
        calls.append((endpoint, params.copy()))
        return _fake_requester(endpoint, params, fields)

    report = audit_history_state_sources(
        start_date="2014-01-01",
        end_date="2020-12-31",
        requester=requester,
    )

    result = report["facet_status"]["st_history"]
    assert result["status"] == "degraded"
    assert result["coverage_status"] == "partial_source_window"
    assert result["error_type"] == "source_history_partial"
    assert result["effective_start_date"] == "2016-01-01"
    assert any(
        endpoint == "stock_st" and params["trade_date"] == "20201231"
        for endpoint, params in calls
    )
    assert "st_history_source_history_partial" in report["blocking_reasons"]
