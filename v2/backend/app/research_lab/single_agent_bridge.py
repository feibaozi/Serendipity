"""Controlled subprocess bridge from the host V2 backend to the isolated .venv single-agent CLI.

Design invariants (SOP 11 Package P0):
- Zero imports from sealed multi-agent modules and zero host dependency on deepagents/docker.
- Process-level single-turn mutex prevents overlapping CLI runs.
- Atomic turn_status.json & closure.json persistence with sanitized error summaries (never leaks env/secrets).
- Strictly preserves the human-in-the-loop submit_plan -> approved=True & start=True Docker approval gate.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Lock, Thread
from typing import Any, Callable
import uuid

from app.db.connection import get_project_root

SUPPORTED_MODELS: tuple[str, ...] = ("deepseek-flash", "deepseek-v4-pro")
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{2,63}$")
RESERVED_SESSION_NAMES = frozenset({"shared"})

_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?[^\s'\",;]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{8,}\b"),
)


class BridgeError(RuntimeError):
    """Base error for single-agent bridge operations."""


class VenvUnavailableError(BridgeError):
    """Raised when the isolated .venv research Python executable cannot be found."""


class TurnBusyError(BridgeError):
    """Raised when another single-agent turn is already running in this process."""


class SessionClosedError(BridgeError):
    """Raised when attempting to send a message or mutate an explicitly closed session."""


_bridge_lock = Lock()
_active_session_id: str | None = None
_active_turn_id: str | None = None
_active_thread: Thread | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_single_agent_root() -> Path:
    configured = (os.environ.get("SERENDIPITY_SINGLE_AGENT_ROOT") or "").strip()
    if configured:
        return Path(configured).resolve()
    return (get_project_root() / "data" / "single_agent").resolve()


def validate_session_id(session_id: str) -> str:
    cleaned = (session_id or "").strip()
    if not cleaned or not SESSION_ID_RE.fullmatch(cleaned) or cleaned.lower() in RESERVED_SESSION_NAMES:
        raise ValueError("Invalid session_id: must match ^[A-Za-z0-9][A-Za-z0-9-]{2,63}$ and not be reserved")
    root = get_single_agent_root()
    candidate = (root / cleaned).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("Invalid session_id path")
    return cleaned


def generate_session_id(prefix: str = "lab") -> str:
    safe_prefix = re.sub(r"[^A-Za-z0-9-]", "", prefix or "lab")[:16] or "lab"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"{safe_prefix}-{stamp}-{suffix}"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}")
    try:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def sanitize_error_summary(raw: str | None, max_len: int = 360) -> str:
    text = (raw or "").strip()
    if not text:
        return "Research turn failed without output"
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    # Keep last non-empty lines (usually the actionable error line rather than full tracebacks)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    compact = " | ".join(lines[-3:]) if lines else text
    compact = re.sub(r"\s+", " ", compact).strip()
    if len(compact) > max_len:
        compact = compact[: max_len - 3] + "..."
    return compact


def resolve_research_venv_python() -> dict[str, Any]:
    """Locate the isolated .venv research Python executable safely without reading secrets."""
    project_root = get_project_root().resolve()
    env_override = (os.environ.get("SERENDIPITY_RESEARCH_VENV_PYTHON") or "").strip()
    if env_override:
        raw_path = Path(env_override)
        if ".." in raw_path.parts:
            return {
                "available": False,
                "python_path": None,
                "source": "invalid_env",
                "display_label": "SERENDIPITY_RESEARCH_VENV_PYTHON 路径非法",
            }
        resolved = raw_path.resolve() if raw_path.is_absolute() else (project_root / raw_path).resolve()
        if resolved.is_file():
            return {
                "available": True,
                "python_path": str(resolved),
                "source": "env",
                "display_label": f"env:{resolved.name}",
            }
        return {
            "available": False,
            "python_path": None,
            "source": "missing_env",
            "display_label": "SERENDIPITY_RESEARCH_VENV_PYTHON 未找到",
        }

    candidates: list[tuple[str, Path, str]] = [
        ("backend_venv", project_root / "v2" / "backend" / ".venv" / "Scripts" / "python.exe", "v2/backend/.venv"),
        ("backend_venv", project_root / "v2" / "backend" / ".venv" / "bin" / "python", "v2/backend/.venv"),
        ("root_venv", project_root / ".venv" / "Scripts" / "python.exe", ".venv"),
        ("root_venv", project_root / ".venv" / "bin" / "python", ".venv"),
    ]
    for source, candidate, label in candidates:
        if candidate.is_file():
            return {
                "available": True,
                "python_path": str(candidate.resolve()),
                "source": source,
                "display_label": label,
            }

    return {
        "available": False,
        "python_path": None,
        "source": "missing",
        "display_label": "未检测到独立 .venv",
    }


def get_runtime_status() -> dict[str, Any]:
    venv = resolve_research_venv_python()
    with _bridge_lock:
        active_session = _active_session_id
        active_turn = _active_turn_id
    return {
        "venv_available": bool(venv["available"]),
        "venv_source": str(venv["source"]),
        "venv_label": str(venv["display_label"]),
        "busy": active_session is not None,
        "active_session_id": active_session,
        "active_turn_id": active_turn,
        "supported_models": list(SUPPORTED_MODELS),
    }


def read_turn_status(directory: Path) -> dict[str, Any]:
    data = _safe_read_json(directory / "turn_status.json")
    if data is not None:
        return data
    return {
        "turn_id": None,
        "session_id": directory.name,
        "mode": None,
        "model": None,
        "status": "idle",
        "started_at": None,
        "finished_at": None,
        "exit_code": None,
        "error_summary": None,
    }


def read_closure(directory: Path) -> dict[str, Any] | None:
    data = _safe_read_json(directory / "closure.json")
    if data is not None and data.get("closed") is True:
        return {
            "closed": True,
            "closed_at": data.get("closed_at"),
            "note": str(data.get("note") or ""),
        }
    return None


def close_session(directory: Path, note: str | None = None) -> dict[str, Any]:
    with _bridge_lock:
        if _active_session_id == directory.name:
            raise TurnBusyError("Cannot close session while a research turn is still running")
    existing = read_closure(directory)
    if existing is not None:
        return existing
    closure = {
        "closed": True,
        "closed_at": _utc_now_iso(),
        "note": (note or "").strip()[:500],
    }
    _atomic_write_json(directory / "closure.json", closure)
    return closure


def _run_turn_worker(
    *,
    directory: Path,
    session_id: str,
    turn_id: str,
    mode: str,
    model: str | None,
    started_at: str,
    cmd: list[str],
    cwd: str,
    prompt_file: Path,
    popen_factory: Callable[..., Any],
) -> None:
    global _active_session_id, _active_turn_id
    exit_code: int | None = None
    status = "failed"
    error_summary: str | None = None
    try:
        proc = popen_factory(
            cmd,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        stdout, stderr = proc.communicate()
        exit_code = int(proc.returncode) if proc.returncode is not None else -1
        if exit_code == 0:
            status = "succeeded"
            error_summary = None
        else:
            status = "failed"
            error_summary = sanitize_error_summary(stderr or stdout or f"Process exited with code {exit_code}")
    except Exception as exc:
        status = "failed"
        exit_code = -1
        error_summary = sanitize_error_summary(str(exc))
    finally:
        try:
            if prompt_file.exists():
                prompt_file.unlink()
        except OSError:
            pass
        _atomic_write_json(
            directory / "turn_status.json",
            {
                "turn_id": turn_id,
                "session_id": session_id,
                "mode": mode,
                "model": model,
                "status": status,
                "started_at": started_at,
                "finished_at": _utc_now_iso(),
                "exit_code": exit_code,
                "error_summary": error_summary,
            },
        )
        with _bridge_lock:
            if _active_turn_id == turn_id:
                _active_session_id = None
                _active_turn_id = None


def start_turn(
    *,
    prompt_text: str,
    is_new_session: bool,
    session_id: str | None = None,
    model: str | None = None,
    context_meta: dict[str, Any] | None = None,
    popen_factory: Callable[..., Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Launch an asynchronous single-agent CLI turn under the process-level mutex."""
    global _active_session_id, _active_turn_id, _active_thread

    cleaned_prompt = (prompt_text or "").strip()
    if not cleaned_prompt:
        raise ValueError("Prompt text must not be empty")

    cleaned_model = (model or "").strip() or None
    if cleaned_model is not None and cleaned_model not in SUPPORTED_MODELS:
        raise ValueError(f"Unsupported model: {cleaned_model}")

    venv = resolve_research_venv_python()
    if not venv["available"] or not venv["python_path"]:
        raise VenvUnavailableError("Isolated .venv research runtime is unavailable")

    root = get_single_agent_root()
    turn_id = uuid.uuid4().hex[:12]
    started_at = _utc_now_iso()
    mode = "new" if is_new_session else "message"

    with _bridge_lock:
        if _active_session_id is not None:
            raise TurnBusyError(f"Another research turn is already running ({_active_session_id})")

        if is_new_session:
            if session_id is not None and session_id.strip():
                resolved_session_id = validate_session_id(session_id)
            else:
                resolved_session_id = generate_session_id()
            directory = (root / resolved_session_id).resolve()
            if not directory.is_relative_to(root):
                raise ValueError("Invalid session directory")
            if directory.exists():
                raise FileExistsError(f"Session already exists: {resolved_session_id}")
            directory.mkdir(parents=True, exist_ok=False)
            if context_meta:
                safe_meta = {
                    "title": str(context_meta.get("title") or "")[:200],
                    "source": str(context_meta.get("source") or "")[:120],
                    "created_at": started_at,
                }
                _atomic_write_json(directory / "session_meta.json", safe_meta)
        else:
            if not session_id:
                raise ValueError("session_id is required for follow-up message")
            resolved_session_id = validate_session_id(session_id)
            directory = (root / resolved_session_id).resolve()
            if not directory.is_relative_to(root) or not directory.is_dir():
                raise FileNotFoundError(f"Session not found: {resolved_session_id}")
            if read_closure(directory) is not None:
                raise SessionClosedError(f"Session is already closed: {resolved_session_id}")

        prompt_file = directory / f".prompt-{turn_id}.txt"
        prompt_file.write_text(cleaned_prompt, encoding="utf-8")

        initial_status: dict[str, Any] = {
            "turn_id": turn_id,
            "session_id": resolved_session_id,
            "mode": mode,
            "model": cleaned_model,
            "status": "running",
            "started_at": started_at,
            "finished_at": None,
            "exit_code": None,
            "error_summary": None,
        }
        _atomic_write_json(directory / "turn_status.json", initial_status)

        _active_session_id = resolved_session_id
        _active_turn_id = turn_id

    flag = "--question-file" if is_new_session else "--message-file"
    cmd = [
        str(venv["python_path"]),
        "-m",
        "app.research_lab.single_agent",
        "--session",
        resolved_session_id,
        flag,
        str(prompt_file),
    ]
    if cleaned_model:
        cmd.extend(["--model", cleaned_model])

    backend_cwd = str((get_project_root() / "v2" / "backend").resolve())
    worker = Thread(
        target=_run_turn_worker,
        kwargs={
            "directory": directory,
            "session_id": resolved_session_id,
            "turn_id": turn_id,
            "mode": mode,
            "model": cleaned_model,
            "started_at": started_at,
            "cmd": cmd,
            "cwd": backend_cwd,
            "prompt_file": prompt_file,
            "popen_factory": popen_factory or subprocess.Popen,
        },
        daemon=True,
        name=f"single-agent-turn-{turn_id}",
    )
    _active_thread = worker
    worker.start()
    return resolved_session_id, initial_status


def wait_for_active_turn(timeout: float = 5.0) -> None:
    """Test helper: wait for the current background turn thread to finish."""
    thread = _active_thread
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)
