from fastapi.testclient import TestClient

from app.main import app
from app.research import daily_brief_comment


def _brief() -> dict:
    return {
        "ok": True,
        "data": {
            "trade_date": "2026-08-18",
            "domain_id": "demo",
            "status": "partial",
            "market": {
                "quality_status": "partial",
                "environment": {"trade_date": "2026-08-18", "regime_label": "风险偏好回升", "total_score": 68.5},
                "breadth": {"trade_date": "2026-08-18", "up_count": 3300, "down_count": 1800},
            },
            "domain": {
                "theme_count": 2,
                "opportunity_count": 1,
                "signal_count": 1,
                "action_counts": {"track": 1},
                "top_themes": [{"theme_name": "示例题材", "total_score": 72, "stage_label": "观察", "snapshot_date": "2026-08-18"}],
                "top_opportunities": [],
            },
            "priority_signals": [{"stock_name": "示例公司", "stock_code": "000001.SZ", "action_label": "track", "total_score": 71, "snapshot_date": "2026-08-18"}],
            "comparison": {"previous_trade_date": "2026-08-17", "theme_changes": {"score_up": [], "score_down": [], "stage_changed": []}, "catalysts": []},
            "explanation": {
                "verdict": {"label": "选择性跟踪"},
                "summary": "有信号但输入仍有部分缺口。",
                "drivers": [{"label": "市场环境", "direction": "positive", "value": 68.5, "rationale": "环境分较高", "source_date": "2026-08-18"}],
            },
            "review_hint": {"status": "insufficient", "review_row_count": 0, "settled_count": 0, "source_date_range": {}},
            "risk_flags": [{"label": "历史复盘不足", "severity": "warning"}],
            "priority_signals": [],
            "source_tables": ["market_environment_snapshot_v2", "theme_score_snapshot_v2"],
        },
        "error": None,
    }


def test_daily_brief_comment_uses_bounded_system_facts(monkeypatch):
    captured = {}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["task"] = kwargs

    class FakeRouter:
        def run_task(self, task):
            return {
                "status": "success",
                "content": "## 结论\n选择性跟踪\n## 主要驱动\n市场环境较强\n## 风险与数据缺口\n历史复盘不足\n## 后续观察\n核查下一交易日信号。",
                "key_slot": "agnes_primary",
                "model": "agnes-2.0-flash",
                "selection_reason": "preferred_slot",
            }

    monkeypatch.setattr(daily_brief_comment, "build_daily_research_brief", lambda **kwargs: _brief())
    monkeypatch.setattr(daily_brief_comment, "load_stored_daily_brief_comment", lambda **kwargs: None)
    monkeypatch.setattr(
        daily_brief_comment,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: "其他"),
    )

    result = daily_brief_comment.run_daily_brief_comment(domain_id="demo", limit=8)

    assert result["ok"] is True
    assert result["data"]["input_quality_status"] == "partial"
    assert result["data"]["source_dates"]["brief"] == "2026-08-18"
    assert captured["task"]["task_type"] == "L5_daily_brief_comment"
    assert captured["task"]["metadata"]["input_quality_status"] == "partial"
    assert "示例题材" in captured["task"]["messages"][1]["content"]
    assert "不得补造新闻" in captured["task"]["messages"][0]["content"]


def test_daily_brief_comment_returns_friendly_llm_failure(monkeypatch):
    class FakeTask:
        def __init__(self, **kwargs):
            pass

    class FakeRouter:
        def run_task(self, task):
            return {"status": "failed", "error_category": "account_unavailable"}

    monkeypatch.setattr(daily_brief_comment, "build_daily_research_brief", lambda **kwargs: _brief())
    monkeypatch.setattr(daily_brief_comment, "load_stored_daily_brief_comment", lambda **kwargs: None)
    monkeypatch.setattr(
        daily_brief_comment,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: "账户不可用"),
    )

    result = daily_brief_comment.run_daily_brief_comment(domain_id="demo")

    assert result["ok"] is False
    assert result["data"]["error_category"] == "account_unavailable"
    assert "账户或订阅不可用" in result["error"]


def test_daily_brief_comment_reuses_saved_result_without_calling_llm(monkeypatch):
    saved = {
        "comment_version": "daily_brief_comment_v1",
        "status": "success",
        "trade_date": "2026-08-18",
        "domain_id": "demo",
        "content": "已保存的短评",
        "sections": {"结论": "已保存的短评"},
        "caption": "LLM 来源：agnes_primary",
        "input_quality_status": "partial",
        "source_tables": ["theme_score_snapshot_v2"],
        "source_dates": {"brief": "2026-08-18"},
        "cache_source": "database",
    }

    monkeypatch.setattr(daily_brief_comment, "build_daily_research_brief", lambda **kwargs: _brief())
    monkeypatch.setattr(daily_brief_comment, "load_stored_daily_brief_comment", lambda **kwargs: saved)
    monkeypatch.setattr(
        daily_brief_comment,
        "load_shared_router",
        lambda: (_ for _ in ()).throw(AssertionError("saved comment must not call LLM")),
    )

    result = daily_brief_comment.run_daily_brief_comment(domain_id="demo")

    assert result["ok"] is True
    assert result["data"]["content"] == "已保存的短评"
    assert result["data"]["cache_source"] == "database"


def test_daily_brief_comment_api_forwards_request(monkeypatch):
    from app.api import research as api_research
    captured = {}

    def fake_run_daily_brief_comment(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "data": {"status": "success"}, "error": None}

    monkeypatch.setattr(api_research, "run_daily_brief_comment", fake_run_daily_brief_comment)
    response = TestClient(app).post(
        "/api/v2/research/daily-brief-comment",
        json={"trade_date": "2026-08-18", "domain_id": "demo", "limit": 5, "confirm_paid_llm": True},
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert captured == {"trade_date": "2026-08-18", "domain_id": "demo", "limit": 5}


def test_stored_daily_brief_comment_api_reads_without_generation(monkeypatch):
    from app.api import research as api_research

    saved = {"status": "success", "trade_date": "2026-08-18", "domain_id": "demo", "content": "已保存"}
    monkeypatch.setattr(api_research, "load_stored_daily_brief_comment", lambda **kwargs: saved)

    response = TestClient(app).get(
        "/api/v2/research/daily-brief-comment?trade_date=2026-08-18&domain_id=demo"
    )

    assert response.status_code == 200
    assert response.json()["data"] == saved
