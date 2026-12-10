"""Core unit tests for SOP 11 Package P3: News Intelligence Inbox, Manual EOD Navigate, and Sanitized LLM Slot Health."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.api import news_policy as news_policy_api
from app.api import text_research as text_research_api
from app.db.connection import get_conn, init_db
from app.llm import slot_health
from app.news_policy import inbox_service

pytestmark = pytest.mark.core


@pytest.fixture
def isolated_app_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "p3_app.sqlite"
    monkeypatch.setenv("SERENDIPITY_APP_DB", str(db_path))
    monkeypatch.delenv("SERENDIPITY_MARKET_DB", raising=False)
    init_db()
    slot_health.clear_runtime_slot_overrides()
    return db_path


def _seed_news(db_path: Path) -> None:
    conn = get_conn()
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            """
            INSERT INTO news_policy_raw_v2
            (news_id, published_at, event_date, title, summary, content, source_id, source, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("n_pending_1", None, "2026-12-08", "AI服务器出货超预期", "算力需求爆发", "正文1", "imai_news", "财联社", now_iso),
                ("n_done_1", None, "2026-12-08", "白酒龙头披露三季报", "现金流稳健", "正文2", "imai_news", "财联社", now_iso),
                ("n_blocked_1", None, None, "无日期来源快讯", "缺少可用日期", "正文3", "other_src", "其他", now_iso),
            ],
        )
        conn.execute(
            """
            INSERT INTO news_screening_run_v2
            (run_key, news_id, input_json, status, result_json, created_at, updated_at, completed_at)
            VALUES ('rk1', 'n_done_1', '{}', 'complete', '{"related_objects":["obj_1","obj_2"]}', 1.0, 1.0, 1.0)
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_news_inbox_filtering_and_eod_metadata(isolated_app_db: Path) -> None:
    _seed_news(isolated_app_db)

    all_res = news_policy_api.news_policy_inbox(status="all", limit=20, offset=0)
    assert all_res.ok is True
    assert all_res.data is not None
    assert all_res.data["total"] == 3
    by_id = {item["news_id"]: item for item in all_res.data["items"]}
    assert by_id["n_pending_1"]["nav_status"] == "pending"
    assert by_id["n_pending_1"]["intraday_usable"] is False
    assert by_id["n_pending_1"]["available_date"] == "2026-12-08"
    assert by_id["n_pending_1"]["time_scope_notice"]
    assert by_id["n_done_1"]["nav_status"] == "navigated"
    assert by_id["n_done_1"]["hit_object_count"] == 2
    assert by_id["n_blocked_1"]["nav_status"] == "blocked"

    # Keyword + status filter
    kw_res = news_policy_api.news_policy_inbox(keyword="服务器", status="pending", limit=20, offset=0)
    assert kw_res.data is not None
    assert [i["news_id"] for i in kw_res.data["items"]] == ["n_pending_1"]


def test_manual_navigate_guards_and_idempotent_mock(isolated_app_db: Path) -> None:
    _seed_news(isolated_app_db)

    # 1. Missing confirm_paid_llm -> 403
    with pytest.raises(HTTPException) as unconfirmed:
        news_policy_api.news_policy_manual_navigate(
            news_policy_api.ManualNavigateRequest(
                news_ids=["n_pending_1"],
                mode="eod_research",
                confirm_paid_llm=False,
            )
        )
    assert unconfirmed.value.status_code == 403

    # 2. > 5 news_ids -> ValidationError (422 at FastAPI boundary)
    with pytest.raises(ValidationError):
        news_policy_api.ManualNavigateRequest(
            news_ids=["n1", "n2", "n3", "n4", "n5", "n6"],
            mode="eod_research",
            confirm_paid_llm=True,
        )

    # 3. Mock executor: executes pending, reuses already-navigated (0 new LLM), skips blocked/missing
    called_batches: list[list[str]] = []

    def mock_runner(conn, eligible_ids, *, mode):
        assert mode == "eod_research"
        called_batches.append(list(eligible_ids))
        return {"report": {"selected_count": len(eligible_ids)}, "llm_calls": 0}

    conn = get_conn()
    try:
        out = inbox_service.manual_navigate_news(
            conn,
            news_ids=["n_pending_1", "n_done_1", "n_blocked_1", "nonexistent_id"],
            mode="eod_research",
            confirm_paid_llm=True,
            executor_runner=mock_runner,
        )
    finally:
        conn.close()

    assert out["mode"] == "eod_research"
    assert out["intraday_usable"] is False
    assert out["executed_ids"] == ["n_pending_1"]
    assert out["reused_ids"] == ["n_done_1"]
    assert len(out["skipped"]) == 2
    assert called_batches == [["n_pending_1"]]
    assert out["llm_calls"] == 0


def test_slot_health_zero_secret_leakage_and_402_detection(
    isolated_app_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_secrets = {
        "DEEPSEEK_API_KEY": "sk-SUPER-SECRET-SLOT1-ABCDEFG",
        "DEEPSEEK_API_KEY_2": "sk-SUPER-SECRET-SLOT2-HIJKLMN",
        "DASHSCOPE_API_KEY": "sk-QWEN-SECRET-987654321",
        "VOLCENGINE_API_KEY": "ark-SECRET-FORBIDDEN-12345",
        "TYPESAFE_API_KEY": "",
    }
    monkeypatch.setattr(slot_health, "settings", lambda: dict(fake_secrets))
    slot_health.record_runtime_slot_status("deepseek", 2, "quota_exhausted_402")
    slot_health.record_runtime_slot_status("volcengine_ark", 1, "auth_forbidden_403")

    # Seed one recent successful deepseek call in llm_task_run_v2
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO llm_task_run_v2
            (task_type, payload_hash, model, key_slot, status, latency_ms, created_at)
            VALUES ('L5_daily_brief_comment', 'h1', 'deepseek-flash', 'deepseek_flash', 'succeeded', 120, ?)
            """,
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.commit()
    finally:
        conn.close()

    health_res = text_research_api.read_slot_health()
    serialized = json.dumps(health_res, ensure_ascii=False)

    # STRICT SECURITY ASSERTION: zero secret values or prefixes in serialized output
    for secret_val in fake_secrets.values():
        if secret_val:
            assert secret_val not in serialized
            assert secret_val[:8] not in serialized
            assert secret_val[-6:] not in serialized

    by_env = {s["env_key_name"]: s for s in health_res["slots"]}
    assert by_env["DEEPSEEK_API_KEY"]["configured"] is True
    assert by_env["DEEPSEEK_API_KEY"]["health_status"] == "healthy"
    assert by_env["DEEPSEEK_API_KEY"]["recent_calls_7d"] == 1
    assert by_env["DEEPSEEK_API_KEY_2"]["health_status"] == "quota_exhausted_402"
    assert by_env["VOLCENGINE_API_KEY"]["health_status"] == "auth_forbidden_403"
    assert by_env["TYPESAFE_API_KEY"]["configured"] is False
    assert by_env["TYPESAFE_API_KEY"]["health_status"] == "unverified"


def test_deepseek_402_failover_updates_runtime_slot_health(
    isolated_app_db: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace
    from app.news_policy import deepseek_screening

    fake_secrets = {
        "DEEPSEEK_API_KEY": "sk-MOCK-SLOT-ONE-111111",
        "DEEPSEEK_API_KEY_2": "sk-MOCK-SLOT-TWO-222222",
    }
    monkeypatch.setattr(slot_health, "settings", lambda: dict(fake_secrets))

    calls: list[str] = []

    class FakeOpenAI:
        def __init__(self, api_key: str, **_kwargs):
            self.api_key = api_key
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=self._create),
            )

        def _create(self, **_kwargs):
            calls.append(self.api_key)
            if self.api_key == fake_secrets["DEEPSEEK_API_KEY_2"]:
                err = RuntimeError("Insufficient Balance")
                err.status_code = 402  # type: ignore[attr-defined]
                raise err
            return SimpleNamespace(
                model="deepseek-flash",
                choices=[
                    SimpleNamespace(
                        finish_reason="stop",
                        message=SimpleNamespace(content='{"q0":"include"}', reasoning_content=None),
                    )
                ],
                usage=SimpleNamespace(model_dump=lambda: {"total_tokens": 12}),
            )

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    import openai
    monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
    monkeypatch.setattr(deepseek_screening, "send", lambda fn, **kw: fn(**kw))

    # Order keys so account 0 -> slot 1 (402? No, make account 1 fail first via pool order or test both slots)
    client = deepseek_screening.DeepSeekScreeningClient(
        keys=[fake_secrets["DEEPSEEK_API_KEY"], fake_secrets["DEEPSEEK_API_KEY_2"]]
    )
    # Force account "1" (slot 2) to be tried first, fail with 402, then failover to account "0" (slot 1)
    class OrderedPool:
        def __init__(self):
            self.order = ["1", "0"]

        def lease(self, timeout=600, excluded=None):
            excluded = excluded or set()
            chosen = next(a for a in self.order if a not in excluded)
            class _Ctx:
                def __enter__(self):
                    return chosen
                def __exit__(self, *_args):
                    return None
            return _Ctx()

    client.pool = OrderedPool()
    result = client.post({"questions": {"q0": None}, "prompt": "p", "state": "{}"})
    assert result["execution"]["account_id"] == "0"
    assert len(calls) == 2

    health_res = text_research_api.read_slot_health()
    by_env = {s["env_key_name"]: s for s in health_res["slots"]}
    assert by_env["DEEPSEEK_API_KEY"]["health_status"] == "healthy"
    assert by_env["DEEPSEEK_API_KEY_2"]["health_status"] == "quota_exhausted_402"
    serialized = json.dumps(health_res, ensure_ascii=False)
    for secret_val in fake_secrets.values():
        assert secret_val not in serialized
        assert secret_val[:8] not in serialized
