from fastapi.testclient import TestClient

from app.backtests.order_source_probe import run_order_source_probe
from app.main import app


def test_order_source_probe_is_read_only_and_reports_current_gap():
    result = run_order_source_probe()

    assert result["version"] == "order_source_probe_v1"
    assert result["status"] == "blocked"
    assert result["strict_ready"] is False
    assert result["network_requests_performed"] is False
    assert result["writes_performed"] is False
    assert result["future_data_used"] is False
    assert "order_timestamp" in result["required_fields"]
    assert result["usable_candidate_count"] == 0
    daily = next(row for row in result["results"] if row["source_id"] == "tushare/daily")
    assert daily["status"] == "unsupported"
    assert "order_quantity" in daily["missing_required_fields"]


def test_order_source_probe_api_exposes_capability_evidence():
    response = TestClient(app).get("/api/v2/backtests/execution-facts/orders/source-probe")
    payload = response.json()

    assert response.status_code == 200
    assert payload["ok"] is True
    assert payload["data"]["writes_performed"] is False
    assert payload["data"]["candidate_count"] == 3
    assert payload["data"]["blocking_reasons"] == [
        "no_external_order_source_supports_required_fields"
    ]
