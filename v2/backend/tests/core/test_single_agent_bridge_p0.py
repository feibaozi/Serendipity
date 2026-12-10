"""Core unit tests for SOP 11 Package P0: Single-Agent .venv controlled bridge and API."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from threading import Event
from typing import Any

from fastapi import HTTPException
import pytest

from app.api import single_agent as single_agent_api
from app.research_lab import single_agent_bridge

pytestmark = pytest.mark.core


class _FakeProcess:
    def __init__(
        self,
        *,
        returncode: int = 0,
        stdout: str = "ok",
        stderr: str = "",
        gate: Event | None = None,
    ) -> None:
        self.returncode = returncode
        self._stdout = stdout
        self._stderr = stderr
        self._gate = gate

    def communicate(self) -> tuple[str, str]:
        if self._gate is not None:
            self._gate.wait(timeout=5.0)
        return self._stdout, self._stderr


@pytest.fixture
def isolated_lab(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    root = tmp_path / "single_agent_sessions"
    root.mkdir(parents=True, exist_ok=True)
    fake_python = tmp_path / "fake_venv_python.exe"
    fake_python.write_text("", encoding="utf-8")
    monkeypatch.setenv("SERENDIPITY_SINGLE_AGENT_ROOT", str(root))
    monkeypatch.setenv("SERENDIPITY_RESEARCH_VENV_PYTHON", str(fake_python))
    # Ensure clean lock state before/after test
    single_agent_bridge.wait_for_active_turn(timeout=2.0)
    return root, fake_python


def test_runtime_status_and_venv_guardrails(isolated_lab: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    _, fake_python = isolated_lab
    res = single_agent_api.single_agent_runtime_status()
    assert res["ok"] is True
    assert res["data"]["venv_available"] is True
    assert res["data"]["venv_source"] == "env"
    assert res["data"]["busy"] is False
    assert "deepseek-flash" in res["data"]["supported_models"]

    # Reject path traversal in SERENDIPITY_RESEARCH_VENV_PYTHON
    monkeypatch.setenv("SERENDIPITY_RESEARCH_VENV_PYTHON", "../outside/python.exe")
    bad = single_agent_api.single_agent_runtime_status()
    assert bad["data"]["venv_available"] is False
    assert bad["data"]["venv_source"] == "invalid_env"

    # Missing file -> 503 on create session
    monkeypatch.setenv("SERENDIPITY_RESEARCH_VENV_PYTHON", str(fake_python.parent / "nonexistent.exe"))
    with pytest.raises(HTTPException) as exc_info:
        single_agent_api.create_single_agent_session(
            single_agent_api.CreateSessionRequest(
                question="验证 600519 成交额",
                confirm_paid_llm=True,
            )
        )
    assert exc_info.value.status_code == 503


def test_confirm_paid_llm_and_session_id_validation(isolated_lab: tuple[Path, Path]) -> None:
    # Missing confirm_paid_llm -> 403
    with pytest.raises(HTTPException) as exc_info:
        single_agent_api.create_single_agent_session(
            single_agent_api.CreateSessionRequest(question="test", confirm_paid_llm=False)
        )
    assert exc_info.value.status_code == 403

    # Path traversal & reserved session names -> 400
    for bad_id in ("../escape", "a/b", "shared", "ab", "-bad-start", "bad_underscore"):
        with pytest.raises(HTTPException) as bad_exc:
            single_agent_api.create_single_agent_session(
                single_agent_api.CreateSessionRequest(
                    session_id=bad_id,
                    question="test",
                    confirm_paid_llm=True,
                )
            )
        assert bad_exc.value.status_code == 400


def test_create_session_and_follow_up_with_mock_subprocess(
    isolated_lab: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, fake_python = isolated_lab
    captured_cmds: list[list[str]] = []

    def fake_popen(cmd: list[str], **kwargs: Any) -> _FakeProcess:
        captured_cmds.append(list(cmd))
        assert kwargs.get("stdin") is not None
        return _FakeProcess(returncode=0, stdout="研究已完成")

    monkeypatch.setattr(single_agent_bridge.subprocess, "Popen", fake_popen)

    created = single_agent_api.create_single_agent_session(
        single_agent_api.CreateSessionRequest(
            session_id="p0-demo-session",
            question="核查 600519 除权前后成交额变化",
            model="deepseek-flash",
            confirm_paid_llm=True,
            context_meta={"title": "茅台除权核查", "source": "template"},
        )
    )
    assert created["ok"] is True
    assert created["data"]["session_id"] == "p0-demo-session"
    assert created["data"]["turn_status"]["status"] == "running"

    single_agent_bridge.wait_for_active_turn(timeout=3.0)

    status_resp = single_agent_api.get_single_agent_turn_status("p0-demo-session")
    assert status_resp["data"]["status"] == "succeeded"
    assert status_resp["data"]["exit_code"] == 0
    assert status_resp["data"]["error_summary"] is None

    assert len(captured_cmds) == 1
    assert captured_cmds[0][0] == str(fake_python.resolve())
    assert "--question-file" in captured_cmds[0]
    assert "--model" in captured_cmds[0] and "deepseek-flash" in captured_cmds[0]
    # Temporary prompt file cleaned up
    assert list((root / "p0-demo-session").glob(".prompt-*.txt")) == []

    # Follow-up message
    follow = single_agent_api.post_single_agent_message(
        "p0-demo-session",
        single_agent_api.SendMessageRequest(
            text="请补充 2026-06 对比基准",
            model="deepseek-v4-pro",
            confirm_paid_llm=True,
        ),
    )
    assert follow["ok"] is True
    single_agent_bridge.wait_for_active_turn(timeout=3.0)
    assert len(captured_cmds) == 2
    assert "--message-file" in captured_cmds[1]

    # Duplicate session creation -> 409
    with pytest.raises(HTTPException) as dup_exc:
        single_agent_api.create_single_agent_session(
            single_agent_api.CreateSessionRequest(
                session_id="p0-demo-session",
                question="duplicate",
                confirm_paid_llm=True,
            )
        )
    assert dup_exc.value.status_code == 409


def test_concurrency_mutex_409_and_sanitized_failure(
    isolated_lab: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gate = Event()

    def slow_fail_popen(cmd: list[str], **kwargs: Any) -> _FakeProcess:
        return _FakeProcess(
            returncode=1,
            stderr="RuntimeError: DEEPSEEK_API_KEY=sk-liveSecretValue999999 failed with Bearer tok_abcdef1234567890",
            gate=gate,
        )

    monkeypatch.setattr(single_agent_bridge.subprocess, "Popen", slow_fail_popen)

    started = single_agent_api.create_single_agent_session(
        single_agent_api.CreateSessionRequest(
            session_id="p0-busy-session",
            question="并发测试",
            confirm_paid_llm=True,
        )
    )
    assert started["data"]["turn_status"]["status"] == "running"

    # While running, a second start must fail with 409
    with pytest.raises(HTTPException) as busy_exc:
        single_agent_api.create_single_agent_session(
            single_agent_api.CreateSessionRequest(
                session_id="p0-second-session",
                question="第二个并发请求",
                confirm_paid_llm=True,
            )
        )
    assert busy_exc.value.status_code == 409

    # Release worker and verify sanitized failure status
    gate.set()
    single_agent_bridge.wait_for_active_turn(timeout=3.0)

    status_resp = single_agent_api.get_single_agent_turn_status("p0-busy-session")
    assert status_resp["data"]["status"] == "failed"
    assert status_resp["data"]["exit_code"] == 1
    summary = str(status_resp["data"]["error_summary"] or "")
    assert "sk-liveSecretValue999999" not in summary
    assert "tok_abcdef1234567890" not in summary
    assert "[REDACTED]" in summary


def test_manual_closure_blocks_messages_but_preserves_read_access(
    isolated_lab: tuple[Path, Path],
) -> None:
    root, _ = isolated_lab
    session_dir = root / "p0-close-demo"
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "current.json").write_text(
        json.dumps({"answer": "最终研究结论", "delivered_execution": None}, ensure_ascii=False),
        encoding="utf-8",
    )

    # Requires explicit confirmed=True
    with pytest.raises(HTTPException) as unconfirmed:
        single_agent_api.close_single_agent_session(
            "p0-close-demo",
            single_agent_api.CloseSessionRequest(confirmed=False, note="test"),
        )
    assert unconfirmed.value.status_code == 403

    closed = single_agent_api.close_single_agent_session(
        "p0-close-demo",
        single_agent_api.CloseSessionRequest(confirmed=True, note="人工审阅通过并归档"),
    )
    assert closed["ok"] is True
    assert closed["data"]["closed"] is True
    assert closed["data"]["note"] == "人工审阅通过并归档"

    # Read-only detail & summary reflect closed=True and keep answer intact
    detail = single_agent_api.get_single_agent_session("p0-close-demo")
    assert detail["data"]["summary"]["closed"] is True
    assert detail["data"]["answer"] == "最终研究结论"

    # Follow-up message is now blocked with 409
    with pytest.raises(HTTPException) as blocked_msg:
        single_agent_api.post_single_agent_message(
            "p0-close-demo",
            single_agent_api.SendMessageRequest(text="继续追问", confirm_paid_llm=True),
        )
    assert blocked_msg.value.status_code == 409


def test_zero_sealed_multi_agent_imports() -> None:
    """Verify in a fresh interpreter that importing single_agent bridge & API loads zero sealed modules."""
    import subprocess

    code = (
        "import sys; "
        "import app.research_lab.single_agent_bridge; "
        "import app.api.single_agent; "
        "sealed = ['app.api.research_team_worker', 'app.research_lab.team_dispatch', 'app.research_lab.team_worker']; "
        "loaded = [m for m in sealed if m in sys.modules]; "
        "assert not loaded, f'Unexpected sealed imports: {loaded}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
