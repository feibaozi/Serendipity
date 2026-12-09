from fastapi.testclient import TestClient

from app.main import app
from app.market_data.snapshot import build_market_snapshot


def test_build_market_snapshot_normalizes_routed_payloads():
    def fake_breadth(limit=1):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/breadth", "latest_date": "2026-08-01", "source_score": 90, "is_fallback": False},
                "records": [{"up_count": 3000, "down_count": 1800, "limit_up_count": 60, "limit_down_count": 8, "amount": "120000"}],
                "quality_flags": [],
            },
            "error": None,
        }

    def fake_sectors(limit=20):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/sector", "latest_date": "2026-08-01", "source_score": 88, "is_fallback": False},
                "records": [
                    {"sector_name": "A", "pct_change": 1.2, "amount": 10},
                    {"sector_name": "B", "pct_change": 3.4, "amount": 20},
                ],
                "quality_flags": [],
            },
            "error": None,
        }

    def fake_quotes(symbols, limit=50):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/quote", "latest_date": "2026-08-01", "source_score": 91, "is_fallback": True},
                "records": [{"stock_code": symbols[0], "stock_name": "平安银行", "price": "10.5", "pct_change": "1.1"}],
                "quality_flags": ["fallback_source"],
            },
            "error": None,
        }

    result = build_market_snapshot(
        symbols=["000001"],
        sector_limit=2,
        market_breadth_reader=fake_breadth,
        sector_reader=fake_sectors,
        quote_reader=fake_quotes,
    )

    assert result["ok"] is True
    assert result["data"]["status"] == "passed"
    assert result["data"]["market_breadth"]["limit_up_count"] == 60
    assert result["data"]["sector_leaders"][0]["sector_name"] == "B"
    assert result["data"]["watch_quotes"][0]["stock_name"] == "平安银行"
    assert "fallback_source" in result["data"]["quality_flags"]


def test_build_market_snapshot_allows_partial_degradation():
    def failed_reader(**kwargs):
        return {"ok": False, "data": None, "error": "failed"}

    def ok_reader(**kwargs):
        return {
            "ok": True,
            "data": {"source": {"source_id": "fake/ok"}, "records": [], "quality_flags": []},
            "error": None,
        }

    result = build_market_snapshot(
        market_breadth_reader=failed_reader,
        sector_reader=ok_reader,
        quote_reader=ok_reader,
    )

    assert result["ok"] is True
    assert result["data"]["status"] == "degraded"
    assert "partial_snapshot" in result["data"]["quality_flags"]


def test_build_market_snapshot_passes_explicit_sector_source():
    captured = {}

    def reader(**kwargs):
        captured.update(kwargs)
        return {
            "ok": True,
            "data": {"source": {"source_id": "derived/sector_daily_canonical_v1"}, "records": [], "quality_flags": []},
            "error": None,
        }

    result = build_market_snapshot(
        sector_reader=reader,
        market_breadth_reader=lambda **kwargs: {"ok": True, "data": {"source": {}, "records": [], "quality_flags": []}, "error": None},
        quote_reader=lambda **kwargs: {"ok": True, "data": {"source": {}, "records": [], "quality_flags": []}, "error": None},
        sector_source_id="choice/sector",
    )

    assert result["data"]["sector_source_id"] == "choice/sector"
    assert captured["sector_source_id"] == "choice/sector"


def test_market_snapshot_api_endpoint(monkeypatch):
    from app.api import market as api_market

    monkeypatch.setattr(
        api_market,
        "build_market_snapshot",
        lambda symbols=None, sector_limit=20, quote_limit=50, **kwargs: {
            "ok": True,
            "data": {"snapshot_at": "2026-08-01T00:00:00Z", "status": "passed", "watch_quotes": symbols},
            "error": None,
        },
    )
    client = TestClient(app)

    response = client.get("/api/v2/market/snapshot?symbols=000001&sector_limit=5&sector_source_id=choice%2Fsector")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["watch_quotes"] == ["000001"]



def test_persist_market_snapshot_evidence_roundtrip(monkeypatch, tmp_path):
    from app.db import connection
    from app.evidence.repository import latest_market_snapshot_evidence, persist_market_snapshot_evidence

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "serendipity_v2_market_test.db")
    snapshot = {
        "snapshot_at": "2026-08-01T09:30:00+00:00",
        "status": "passed",
        "market_breadth": {"up_count": 3000, "down_count": 1800, "limit_up_count": 60},
        "sector_leaders": [{"sector_name": "AI算力", "pct_change": 4.2}],
        "watch_quotes": [{"stock_code": "000001", "stock_name": "平安银行", "price": 10.5}],
        "source_summary": [
            {"label": "market_breadth", "ok": True, "source_id": "fake/breadth", "latest_date": "2026-08-01", "source_score": 90, "is_fallback": False},
            {"label": "sector_daily", "ok": True, "source_id": "fake/sector", "latest_date": "2026-08-01", "source_score": 88, "is_fallback": False},
            {"label": "realtime_quote", "ok": True, "source_id": "fake/quote", "latest_date": "2026-08-01", "source_score": 91, "is_fallback": True},
        ],
        "quality_flags": ["fallback_source"],
    }

    saved = persist_market_snapshot_evidence(snapshot)
    latest = latest_market_snapshot_evidence()

    assert saved["score_record_key"].startswith("market_snapshot_v0:20260801T093000")
    assert saved["evidence_count"] == 3
    assert saved["link_count"] == 3
    assert latest is not None
    assert latest["score_table"] == "market_snapshot_v2"
    assert latest["evidence"][0]["llm_extract"]["snapshot_at"] == "2026-08-01T09:30:00+00:00"
    assert latest["explanation"]["score_table_label"] == "市场快照证据"
    assert latest["explanation"]["source_count"] == 3


def test_market_snapshot_evidence_api_endpoints(monkeypatch):
    from app.api import market as api_market

    monkeypatch.setattr(
        api_market,
        "build_market_snapshot",
        lambda symbols=None, sector_limit=20, quote_limit=50, **kwargs: {
            "ok": True,
            "data": {"snapshot_at": "2026-08-01T09:30:00+00:00", "source_summary": []},
            "error": None,
        },
    )
    monkeypatch.setattr(
        api_market,
        "persist_market_snapshot_evidence",
        lambda snapshot: {"score_record_key": "market_snapshot_v0:20260801T093000", "evidence_count": 1, "link_count": 1, "evidence_ids": ["ev_market"]},
    )
    monkeypatch.setattr(
        api_market,
        "latest_market_snapshot_evidence",
        lambda: {"score_table": "market_snapshot_v2", "score_record_key": "market_snapshot_v0:20260801T093000", "evidence": []},
    )
    client = TestClient(app)

    post_response = client.post("/api/v2/market/snapshot/evidence?symbols=000001&sector_limit=5")
    get_response = client.get("/api/v2/market/snapshot/evidence")

    assert post_response.status_code == 200
    assert post_response.json()["data"]["evidence"]["evidence_count"] == 1
    assert get_response.status_code == 200
    assert get_response.json()["data"]["score_table"] == "market_snapshot_v2"
