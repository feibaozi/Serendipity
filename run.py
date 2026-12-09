#!/usr/bin/env python
"""Unified process manager for Serendipity."""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from utils.logger import logger


PROCESSES_SINGLE = {
    "ui": [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", "8501"],
}

PROCESSES_DUAL = {
    "ui": [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", "8501"],
    "worker": [sys.executable, "-m", "core.worker.launcher"],
}

PROCESSES_TRIPLE = {
    "ui": [sys.executable, "-m", "streamlit", "run", "app.py", "--server.port", "8501"],
    "scheduler": [sys.executable, "-m", "core.scheduler.launcher"],
    "worker": [sys.executable, "-m", "core.worker.launcher"],
}

MODE_MAP = {
    "single": PROCESSES_SINGLE,
    "dual": PROCESSES_DUAL,
    "triple": PROCESSES_TRIPLE,
}


def _write_pid_file(procs: dict[str, subprocess.Popen]) -> None:
    pid_file = Path("data_cache/.serendipity_pids")
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    with pid_file.open("w", encoding="utf-8") as fh:
        for name, proc in procs.items():
            fh.write(f"{name}={proc.pid}\n")


def _clean_subprocess_env() -> dict[str, str]:
    """Return an environment with one canonical PATH key on Windows."""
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


def _start_process(name: str, cmd: list[str]) -> subprocess.Popen:
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    log_file = (log_dir / f"{name}.log").open("a", encoding="utf-8")
    proc = subprocess.Popen(cmd, stdout=log_file, stderr=log_file, env=_clean_subprocess_env())
    logger.info(f"Started {name:12} PID={proc.pid:6d}  {' '.join(cmd[:4])}")
    return proc


def start_all(mode: str) -> None:
    config = MODE_MAP.get(mode)
    if not config:
        logger.error(f"Unknown mode: {mode}. Use: single | dual | triple")
        sys.exit(1)

    logger.info(f"Serendipity starting in {mode.upper()} mode ({len(config)} processes)")
    procs = {name: _start_process(name, cmd) for name, cmd in config.items()}
    _write_pid_file(procs)

    auto_restart = {"scheduler", "worker"}
    try:
        while True:
            for name, proc in list(procs.items()):
                if proc.poll() is None:
                    continue
                exit_code = proc.returncode
                logger.warning(f"{name} exited with code={exit_code}")
                if name in auto_restart:
                    logger.info(f"Restarting {name} in 5 seconds")
                    time.sleep(5)
                    procs[name] = _start_process(name, config[name])
                    _write_pid_file(procs)
                elif name == "ui":
                    logger.info("UI stopped; shutting down companion processes")
                    for other_name, other_proc in procs.items():
                        if other_name == name or other_proc.poll() is not None:
                            continue
                        other_proc.terminate()
                        other_proc.wait(timeout=10)
                    return
            time.sleep(5)
    except KeyboardInterrupt:
        logger.info("Graceful shutdown requested")
        for proc in procs.values():
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
        for name, proc in procs.items():
            try:
                proc.wait(timeout=30)
                logger.info(f"Stopped {name}")
            except subprocess.TimeoutExpired:
                logger.warning(f"Force killing {name}")
                proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="dual", choices=["single", "dual", "triple"])
    args = parser.parse_args()
    start_all(args.mode)
