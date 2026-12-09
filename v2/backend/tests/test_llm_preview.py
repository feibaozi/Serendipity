from fastapi.testclient import TestClient

from app.main import app
from app.llm.preview import build_theme_preview_messages


def test_v2_theme_preview_endpoint_forwards_bounded_history(monkeypatch):
    from app.api import llm as api_llm

    captured = {}

    def fake_run_theme_preview_chat(**kwargs):
        captured.update(kwargs)
        return {
            "ok": True,
            "data": {
                "status": "success",
                "content": "当前题材强度主要来自页面已有评分。",
                "caption": "LLM 来源：agnes_primary",
            },
            "error": None,
        }

    monkeypatch.setattr(api_llm, "run_theme_preview_chat", fake_run_theme_preview_chat)
    client = TestClient(app)
    history = [{"role": "system", "content": "ignored"}]
    history.extend({"role": "user", "content": "x" * 4000} for _ in range(10))

    response = client.post(
        "/api/v2/llm/theme-preview-chat",
        json={
            "domain_id": "minor_metals_all",
            "theme_id": "cobalt_salt",
            "user_message": "为什么走强？",
            "conversation_history": history[-8:],
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert captured["domain_id"] == "minor_metals_all"
    assert len(captured["conversation_history"]) == 8


def test_v2_theme_preview_endpoint_returns_friendly_failure(monkeypatch):
    from app.api import llm as api_llm

    monkeypatch.setattr(
        api_llm,
        "run_theme_preview_chat",
        lambda **kwargs: {
            "ok": False,
            "data": {
                "status": "error",
                "error_category": "policy_rejected",
                "message": "当前请求未通过模型安全校验，请改为请求事实整理。",
            },
            "error": "当前请求未通过模型安全校验，请改为请求事实整理。",
        },
    )
    client = TestClient(app)

    response = client.post(
        "/api/v2/llm/theme-preview-chat",
        json={
            "domain_id": "minor_metals_all",
            "theme_id": "cobalt_salt",
            "user_message": "请解释页面数据",
        },
    )

    payload = response.json()
    assert response.status_code == 200
    assert payload["ok"] is False
    assert payload["data"]["error_category"] == "policy_rejected"
    assert "usage policy" not in str(payload)


def test_theme_preview_prompt_includes_historical_feedback_without_changing_score():
    messages = build_theme_preview_messages(
        user_message="历史验证对当前判断有什么帮助？",
        theme={
            "theme_id": "theme-a",
            "theme_name": "示例题材",
            "description": "页面事实",
            "mainline_score": {"total_score": 72.0},
            "bottleneck_score": {"total_score": 68.0},
            "stocks": [{"stock_code": "000001", "stock_name": "示例股票"}],
        },
        parent_path=[{"name": "示例产业链"}],
        other_themes=[],
        review_context={
            "status": "partial",
            "label": "部分周期可验证",
            "before_trade_date": "2026-09-10",
            "event_count": 3,
            "source_event_ids": ["event-1", "event-2"],
            "version": "theme_review_context_v2",
            "reason": "部分周期尚未结算",
            "horizons": {
                "5": {
                    "status": "observed",
                    "event_count": 3,
                    "settled_event_count": 3,
                    "average_excess_return_pct": 4.2,
                    "benchmark_win_rate_pct": 66.7,
                },
                "10": {"status": "insufficient", "event_count": 3, "settled_event_count": 1},
                "20": {"status": "insufficient", "event_count": 3, "settled_event_count": 0},
            },
        },
    )

    system_prompt = messages[0]["content"]
    assert "历史研究反馈（只读参考，不改变当前评分）" in system_prompt
    assert "截至：2026-09-10" in system_prompt
    assert "来源事件：event-1、event-2" in system_prompt
    assert "反馈规则版本：theme_review_context_v2" in system_prompt
    assert "T+5：状态 observed，已结算 3/3，平均超额 4.2%" in system_prompt
    assert "样本不足时不得形成方向性结论" in system_prompt
    assert "不使用未来数据" in system_prompt
