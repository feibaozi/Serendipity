from fastapi.testclient import TestClient

from app.api import news_policy as news_policy_api
from app.data_sources.news_window import NewsWindowResult
from app.main import app


def test_news_window_api_returns_date_safe_contract(monkeypatch):
    monkeypatch.setattr(
        news_policy_api,
        "read_news_window",
        lambda *args, **kwargs: NewsWindowResult(
            records=[{"event_date": "2026-08-01", "title": "目标日资讯"}],
            next_cursor="offset:100",
            requested_window={"start_date": "2026-08-01", "end_date": "2026-08-01"},
            returned_window={"start_date": "2026-08-01", "end_date": "2026-08-01"},
            source_status="partial",
            page_count=1,
            truncated=True,
            source_request_id="nw-api-test",
            source_id="fake/news",
            quality_flags=["provider_pagination_unavailable"],
        ),
    )

    response = TestClient(app).get(
        "/api/v2/news-policy/window?start_date=2026-08-01&end_date=2026-08-01&page_size=100"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["source_status"] == "partial"
    assert payload["data"]["next_cursor"] == "offset:100"
    assert payload["data"]["requested_window"]["start_date"] == "2026-08-01"


def test_news_window_api_returns_validation_error(monkeypatch):
    response = TestClient(app).get(
        "/api/v2/news-policy/window?start_date=2026-08-01&end_date=2026-09-01"
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is False
    assert "31" in payload["error"]
