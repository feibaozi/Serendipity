"""Local worker process control helpers."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from core.runtime_status import get_worker_health


ROOT = Path(__file__).resolve().parents[2]


def _clean_subprocess_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path_value = ""
    for key, value in os.environ.items():
        if key.lower() == "path":
            path_value = value
            continue
        env[key] = value
    if path_value:
        env["PATH"] = path_value
    return env


def _creation_flags() -> int:
    if os.name != "nt":
        return 0
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))


def start_local_worker(*, wait_sec: float = 4.0) -> dict[str, Any]:
    """Start the local worker if its API is offline."""

    before = get_worker_health(timeout_sec=0.8)
    if before.get("status") == "ok":
        return {"status": "already_running", "pid": None, "health": before, "error": ""}

    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    log_file = (log_dir / "worker_control.log").open("a", encoding="utf-8")

    proc = subprocess.Popen(
        [sys.executable, "-m", "core.worker.launcher"],
        cwd=str(ROOT),
        stdout=log_file,
        stderr=log_file,
        stdin=subprocess.DEVNULL,
        env=_clean_subprocess_env(),
        creationflags=_creation_flags(),
    )

    deadline = time.time() + max(wait_sec, 0.5)
    health = {"status": "offline", "detail": {}, "error": "worker health check did not complete"}
    while time.time() < deadline:
        time.sleep(0.3)
        health = get_worker_health(timeout_sec=0.8)
        if health.get("status") == "ok":
            break
        if proc.poll() is not None:
            break

    return {
        "status": "started" if health.get("status") == "ok" else "start_failed",
        "pid": proc.pid,
        "health": health,
        "error": "" if health.get("status") == "ok" else str(health.get("error") or f"process exited with code {proc.poll()}"),
    }


__all__ = ["start_local_worker"]
