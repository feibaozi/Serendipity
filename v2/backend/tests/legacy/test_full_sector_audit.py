from fastapi.testclient import TestClient


def _choice_report(source_id: str, status: str = "passed"):
    return {
        "source_id": source_id,
        "endpoint": "local",
        "scope": "test",
        "status": status,
        "row_count": 1,
        "writes_performed": False,
    }


def test_full_market_sector_audit_uses_choice_reports_only(monkeypatch):
    import app.market_universe.full_sector_audit as audit

    monkeypatch.setattr(audit, "_catalog_report", lambda: _choice_report("choice/sector/catalog"))
    monkeypatch.setattr(audit, "_daily_report", lambda **_: _choice_report("choice/sector/daily"))
    monkeypatch.setattr(audit, "_membership_report", lambda **_: _choice_report("choice/sector/membership"))
    monkeypatch.setattr(audit, "_history_report", lambda: _choice_report("choice/sector/history", "degraded"))

    report = audit.run_full_market_sector_audit(trade_dates=["20260828"], sample_sector_limit=1)

    assert report["audit_version"] == "full_market_sector_audit_choice_v1"
    assert report["status"] == "degraded"
    assert report["read_only"] is True
    assert report["writes_performed"] is False
    assert [item["source_id"] for item in report["sources"]] == [
        "choice/sector/catalog",
        "choice/sector/daily",
        "choice/sector/membership",
        "choice/sector/history",
    ]
    assert all("tushare/" not in item["source_id"] for item in report["sources"])
    assert report["scope"]["taxonomy"] == "choice"
    assert report["scope"]["remote_pagination"] is False


def test_full_market_sector_audit_rejects_more_than_31_dates():
    import app.market_universe.full_sector_audit as audit

    dates = [f"2026-01-{day:02d}" for day in range(1, 32)] + ["2026-02-01"]
    try:
        audit.run_full_market_sector_audit(trade_dates=dates)
    except ValueError as exc:
        assert "31" in str(exc)
    else:
        raise AssertionError("expected date window validation to fail")


def test_full_market_sector_audit_api_exposes_choice_report(monkeypatch):
    import app.api.market_universe as market_universe_api
    from app.main import app

    monkeypatch.setattr(
        market_universe_api,
        "run_full_market_sector_audit",
        lambda **kwargs: {
            "audit_version": "full_market_sector_audit_choice_v1",
            "status": "passed",
            "read_only": True,
            "writes_performed": False,
            "scope": {"taxonomy": "choice"},
            "sources": [_choice_report("choice/sector/catalog")],
        },
    )

    response = TestClient(app).post(
        "/api/v2/universe/sectors/full-audit",
        json={"trade_dates": ["20260828"]},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["scope"]["taxonomy"] == "choice"
    assert response.json()["data"]["sources"][0]["source_id"] == "choice/sector/catalog"
