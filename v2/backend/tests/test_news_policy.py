from fastapi.testclient import TestClient

from app.main import app
from app.news_policy import service as news_service
from app.news_policy.service import build_news_policy_feed


def _fake_news_reader(symbol=None, limit=20):
    return {
        "ok": True,
        "data": {
            "source": {"source_id": "fake/news", "latest_date": "2026-08-02", "source_score": 88, "is_fallback": False},
            "records": [
                {
                    "published_at": "2026-08-02",
                    "title": "光伏 钙钛矿政策加速落地",
                    "summary": "",
                    "content": "产业链关注钙钛矿电池设备和材料环节。",
                    "url": "https://example.com/a",
                    "source": "测试新闻",
                    "stock_code": "300750",
                    "stock_name": "宁德时代",
                }
            ],
            "quality_flags": [],
        },
        "error": None,
    }


def test_build_news_policy_feed_matches_domain(monkeypatch):
    monkeypatch.setattr(news_service, "load_domain_config", lambda domain_id: {"keywords": {"core": ["光伏", "钙钛矿"]}})
    monkeypatch.setattr(
        news_service,
        "load_domain_chain",
        lambda domain_id: {"layers": [{"layer": 2, "name": "cell", "nodes": [{"id": "perovskite_cell", "name": "钙钛矿电池"}]}]},
    )

    result = build_news_policy_feed(domain_id="solar_pv", symbol="300750", limit=5, news_reader=_fake_news_reader)

    assert result["ok"] is True
    article = result["data"]["articles"][0]
    assert article["related_domain_ids"] == ["solar_pv"]
    assert "钙钛矿" in article["matched_terms"]
    assert article["content"] == "产业链关注钙钛矿电池设备和材料环节。"
    assert result["data"]["source_summary"][0]["source_id"] == "fake/news"


def test_persist_news_policy_evidence_roundtrip(monkeypatch, tmp_path):
    from app.db import connection
    from app.evidence.repository import latest_news_policy_evidence, persist_news_policy_evidence

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "serendipity_v2_news_test.db")
    feed = {
        "feed_at": "2026-08-02T09:30:00+00:00",
        "domain_id": "solar_pv",
        "symbol": "300750",
        "articles": [
            {
                "published_at": "2026-08-02",
                "title": "光伏政策",
                "summary": "钙钛矿电池支持政策。",
                "url": "https://example.com/a",
                "source": "测试新闻",
                "stock_code": "300750",
                "related_domain_ids": ["solar_pv"],
                "related_themes": ["perovskite_cell"],
                "matched_terms": ["钙钛矿"],
                "relevance_score": 20,
            }
        ],
        "source_summary": [{"label": "news_policy", "source_id": "fake/news", "source_score": 88}],
    }

    saved = persist_news_policy_evidence(feed)
    latest = latest_news_policy_evidence(domain_id="solar_pv", symbol="300750")

    assert saved["score_record_key"].startswith("news_policy_v0:solar_pv:300750:20260802T093000")
    assert saved["evidence_count"] == 1
    assert latest is not None
    assert latest["score_table"] == "news_policy_v2"
    assert latest["evidence"][0]["related_domain_ids"] == ["solar_pv"]
    assert latest["evidence"][0]["related_themes"] == ["perovskite_cell"]
    assert latest["explanation"]["score_table_label"] == "新闻政策证据"
    assert latest["explanation"]["factor_breakdown"][0]["matched_terms"]


def test_news_policy_api_endpoints(monkeypatch):
    from app.api import news_policy as api_news

    monkeypatch.setattr(
        api_news,
        "build_news_policy_feed",
        lambda domain_id=None, symbol=None, limit=20: {
            "ok": True,
            "data": {"feed_at": "2026-08-02T09:30:00+00:00", "domain_id": domain_id, "symbol": symbol, "articles": [], "source_summary": []},
            "error": None,
        },
    )
    monkeypatch.setattr(
        api_news,
        "persist_news_policy_evidence",
        lambda feed: {"score_record_key": "news_policy_v0:solar_pv:all:20260802T093000", "evidence_count": 1, "link_count": 1, "evidence_ids": ["ev_news"]},
    )
    monkeypatch.setattr(
        api_news,
        "latest_news_policy_evidence",
        lambda domain_id=None, symbol=None: {"score_table": "news_policy_v2", "score_record_key": "news_policy_v0:solar_pv:all:20260802T093000", "evidence": []},
    )
    client = TestClient(app)

    feed_response = client.get("/api/v2/news-policy/feed?domain_id=solar_pv&limit=5")
    post_response = client.post("/api/v2/news-policy/evidence?domain_id=solar_pv&limit=5")
    get_response = client.get("/api/v2/news-policy/evidence?domain_id=solar_pv")

    assert feed_response.status_code == 200
    assert feed_response.json()["data"]["domain_id"] == "solar_pv"
    assert post_response.json()["data"]["evidence"]["evidence_count"] == 1
    assert get_response.json()["data"]["score_table"] == "news_policy_v2"



def test_news_policy_evidence_accepts_date_payload(monkeypatch, tmp_path):
    from datetime import date

    from app.db import connection
    from app.evidence.repository import persist_news_policy_evidence

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "serendipity_v2_news_date_test.db")
    feed = {
        "feed_at": "2026-08-02T09:30:00+00:00",
        "domain_id": "solar_pv",
        "symbol": "all",
        "articles": [
            {
                "published_at": "2026-08-02",
                "title": "带日期对象的新闻",
                "summary": "raw_row 里含 date 对象。",
                "source": "测试新闻",
                "related_domain_ids": ["solar_pv"],
                "related_themes": [],
                "matched_terms": [],
                "relevance_score": 0,
                "raw_row": {"date": date(2026, 8, 2)},
            }
        ],
        "source_summary": [{"label": "news_policy", "source_id": "fake/news", "source_score": 88}],
    }

    saved = persist_news_policy_evidence(feed)

    assert saved["evidence_count"] == 1


def test_news_archive_payload_api(monkeypatch):
    from app.api import news_policy as api_news

    monkeypatch.setattr(
        api_news,
        "read_archived_news",
        lambda news_id, content_hash=None, limit=100: {
            "status": "ready",
            "records": [{"news_id": news_id, "record": {"title": "归档"}}],
            "verified_count": 1,
            "missing_files": [],
            "verification_errors": [],
        },
    )
    response = TestClient(app).get("/api/v2/news-policy/archive/news-1")

    assert response.status_code == 200
    assert response.json()["data"]["records"][0]["news_id"] == "news-1"
