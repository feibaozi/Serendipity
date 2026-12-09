from core.theme.preview_chat_agent import chat, chat_with_meta


SUCCESS_TEXT = "题材强度主要来自催化兑现。"
SUCCESS_CAPTION = "LLM 来源：router_cache -> agnes_primary | 模型：agnes-2.0-flash | 命中策略：preferred_slot"
ERROR_MARKER = "预览对话暂时不可用"
ERROR_CAPTION = "LLM 状态：暂时不可用"
QUESTION = "为什么这个题材走强？"
THEME_NAME = "光伏"


def test_preview_chat_agent_returns_meta_on_success(monkeypatch):
    class FakeRouter:
        def run_task(self, task):
            assert task.task_type == "L0b_preview_chat"
            return {
                "status": "success",
                "content": SUCCESS_TEXT,
                "model": "agnes-2.0-flash",
                "key_slot": "agnes_primary",
                "selection_reason": "preferred_slot",
                "cache_hit": True,
                "cache_source_slot": "agnes_primary",
            }

    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: FakeRouter())

    result = chat_with_meta(
        QUESTION,
        {"theme_name": THEME_NAME, "total_score": 88, "lifecycle_stage": "surging"},
        [],
        [],
        [],
    )

    assert result["status"] == "success"
    assert result["content"] == SUCCESS_TEXT
    assert result["cache_hit"] is True
    assert result["caption"] == SUCCESS_CAPTION
    assert chat(
        QUESTION,
        {"theme_name": THEME_NAME, "total_score": 88, "lifecycle_stage": "surging"},
    ) == SUCCESS_TEXT


def test_preview_chat_agent_returns_fallback_on_failure(monkeypatch):
    class BrokenRouter:
        def run_task(self, task):
            raise RuntimeError("router offline")

    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: BrokenRouter())

    result = chat_with_meta(
        QUESTION,
        {"theme_name": THEME_NAME, "total_score": 88, "lifecycle_stage": "surging"},
    )

    assert result["status"] == "error"
    assert ERROR_MARKER in result["content"]
    assert result["caption"] == ERROR_CAPTION
