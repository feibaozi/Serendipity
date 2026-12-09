import uuid
from pathlib import Path

import yaml

from db import connection


def _tmp_dir() -> Path:
    base = Path(__file__).resolve().parents[2] / "data_cache" / "pytest_tmp"
    path = base / f"llm-resilience-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _setup_db(tmp_dir: Path, monkeypatch):
    monkeypatch.setattr(connection, "get_db_path", lambda: str(tmp_dir / "serendipity.db"))
    connection.init_db()


def _config(tmp_dir: Path, retry_count: int = 2) -> Path:
    path = tmp_dir / "llm_routing.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "llm_runtime": {
                    "default_timeout_sec": 5,
                    "retry_count": retry_count,
                    "key_slots": [
                        {
                            "slot_id": "agnes_primary",
                            "model": "agnes-2.0-flash",
                            "task_types": ["L0b_preview_chat"],
                        }
                    ],
                }
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


class PolicyGateway:
    def __init__(self):
        self.models = {"agnes-2.0-flash": {"api_key_env": "AGNES_API_KEY"}}
        self.calls = []
        self.fallback_calls = []

    def get_task_chain(self, task_id):
        return ["agnes-2.0-flash"]

    def call_model(self, model_id, messages, temperature=None, task_id="unknown", **kwargs):
        self.calls.append(model_id)
        raise RuntimeError("Invalid prompt: your prompt was flagged as potentially violating our usage policy")

    def chat(self, task_id, messages, temperature=None, **kwargs):
        self.fallback_calls.append(task_id)
        raise AssertionError("policy rejection must not enter gateway fallback")


def test_classify_llm_error_covers_policy_and_parameter_failures():
    from core.llm.task_router import classify_llm_error

    assert classify_llm_error("prompt was flagged by usage policy") == "policy_rejected"
    assert classify_llm_error("prompt_cache_retention is not supported on this model") == "parameter_unsupported"
    assert classify_llm_error("subscription request not allowed: subscription_not_found") == "account_unavailable"
    assert classify_llm_error("Insufficient Balance") == "account_unavailable"


def test_policy_rejection_is_not_retried_or_gateway_fallback(monkeypatch):
    tmp_dir = _tmp_dir()
    _setup_db(tmp_dir, monkeypatch)
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    from core.llm.task_router import LLMTask, LLMTaskRouter

    gateway = PolicyGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(_config(tmp_dir)))
    result = router.run_task(
        LLMTask(
            task_type="L0b_preview_chat",
            domain_id="__system__",
            messages=[{"role": "user", "content": "请解释当前题材数据"}],
        )
    )

    assert result["status"] == "failed"
    assert result["error_category"] == "policy_rejected"
    assert result["selection_reason"] == "non_retryable_error"
    assert result["fallback_used"] is False
    assert gateway.calls == ["agnes-2.0-flash"]
    assert gateway.fallback_calls == []


def test_preview_context_is_bounded_and_raw_provider_error_is_hidden(monkeypatch):
    from core.theme.preview_chat_agent import build_preview_chat_messages, chat_with_meta

    history = [
        {"role": "system", "content": "should be removed"},
        *[{"role": "user", "content": "x" * 5000} for _ in range(10)],
    ]
    messages = build_preview_chat_messages(
        "为什么走强？",
        {"theme_name": "光伏", "total_score": 80},
        conversation_history=history,
    )
    history_messages = messages[1:-1]
    assert len(history_messages) == 8
    assert all(len(message["content"]) <= 4000 for message in history_messages)
    assert "不提供买入、卖出" in messages[0]["content"]

    class BrokenRouter:
        def run_task(self, task):
            return {
                "status": "failed",
                "error_category": "policy_rejected",
                "error_text": "raw provider moderation payload",
                "selection_reason": "non_retryable_error",
            }

    monkeypatch.setattr("core.llm.task_router.get_task_router", lambda: BrokenRouter())
    result = chat_with_meta("为什么走强？", {"theme_name": "光伏", "total_score": 80})

    assert result["status"] == "error"
    assert "raw provider moderation payload" not in result["content"]
    assert "安全校验" in result["content"]


def test_daily_brief_prompt_uses_observation_language():
    from core.llm.prompts.daily_brief import build_daily_brief_prompt

    prompt = build_daily_brief_prompt([], [], [], [], [])
    assert "异动观察" in prompt
    assert "含操作建议" not in prompt
    assert "不提供买入、卖出、仓位" in prompt
