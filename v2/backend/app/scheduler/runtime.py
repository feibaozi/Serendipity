from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.db.connection import get_conn, init_db
from app.scheduler.runs import create_daily_run, execute_daily_run
from app.scheduler.reading import read_rows


_RUNTIME_ID = "default"
_TIMEZONE = "Asia/Shanghai"
_RECOMMENDED_TIME = "17:30"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(_TIMEZONE))


def _to_iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _next_scheduled_at(now: datetime) -> datetime:
    hour, minute = (int(part) for part in _RECOMMENDED_TIME.split(":"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate += timedelta(days=1)
    return candidate


def _ensure_runtime_row() -> None:
    init_db()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT runtime_id FROM scheduler_runtime_v2 WHERE runtime_id=?",
            (_RUNTIME_ID,),
        ).fetchone()
        if row is None:
            now = _local_now()
            conn.execute(
                """
                INSERT INTO scheduler_runtime_v2
                (runtime_id, enabled, mode, timezone, recommended_time, poll_seconds,
                 next_run_at, updated_at)
                VALUES (?, 0, 'manual_until_validated', ?, ?, 30, ?, ?)
                """,
                (
                    _RUNTIME_ID,
                    _TIMEZONE,
                    _RECOMMENDED_TIME,
                    _to_iso(_next_scheduled_at(now)),
                    _utc_now(),
                ),
            )
            conn.commit()
    finally:
        conn.close()


def _read_runtime_row() -> dict[str, Any]:
    rows = read_rows('scheduler_runtime_v2',
        "SELECT * FROM scheduler_runtime_v2 WHERE runtime_id=?", (_RUNTIME_ID,))
    if rows:
        return dict(rows[0])
    return {'runtime_id': _RUNTIME_ID, 'enabled': False, 'mode': 'manual_until_validated',
            'timezone': _TIMEZONE, 'recommended_time': _RECOMMENDED_TIME,
            'poll_seconds': 30, 'next_run_at': None, 'initialized': False}


def _update_runtime(**fields: Any) -> None:
    if not fields:
        return
    _ensure_runtime_row()
    assignments = []
    values: list[Any] = []
    for key, value in fields.items():
        assignments.append(f"{key}=?")
        values.append(value)
    assignments.append("updated_at=?")
    values.append(_utc_now())
    values.append(_RUNTIME_ID)
    conn = get_conn()
    try:
        conn.execute(
            f"UPDATE scheduler_runtime_v2 SET {', '.join(assignments)} WHERE runtime_id=?",
            values,
        )
        conn.commit()
    finally:
        conn.close()


class SchedulerRuntime:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def state(self) -> dict[str, Any]:
        row = _read_runtime_row()
        row["enabled"] = bool(row.get("enabled"))
        row["active"] = bool(self._thread and self._thread.is_alive())
        return row

    def start(self, poll_seconds: int = 30) -> dict[str, Any]:
        safe_poll = max(5, min(int(poll_seconds), 3600))
        now = _local_now()
        with self._lock:
            self._stop_event.clear()
            row = _read_runtime_row()
            next_run = row.get("next_run_at") or _to_iso(_next_scheduled_at(now))
            _update_runtime(
                enabled=1,
                mode="automatic_enabled",
                poll_seconds=safe_poll,
                started_at=_utc_now(),
                stopped_at=None,
                next_run_at=next_run,
                last_error=None,
            )
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._loop,
                    name="serendipity-scheduler",
                    daemon=True,
                )
                self._thread.start()
        return self.state()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.set()
            thread = self._thread
            _update_runtime(
                enabled=0,
                mode="manual_until_validated",
                stopped_at=_utc_now(),
            )
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1)
        return self.state()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            row = _read_runtime_row()
            poll_seconds = max(5, min(int(row.get("poll_seconds") or 30), 3600))
            if self._stop_event.wait(poll_seconds):
                break
            try:
                self.tick_once()
            except Exception as exc:
                _update_runtime(last_error=f"{exc.__class__.__name__}: {exc}"[:1000])

    def tick_once(self) -> dict[str, Any]:
        row = _read_runtime_row()
        _update_runtime(last_tick_at=_utc_now())
        if not row.get("enabled"):
            return self.state()
        now = _local_now()
        next_run_raw = row.get("next_run_at")
        try:
            next_run = datetime.fromisoformat(str(next_run_raw)) if next_run_raw else _next_scheduled_at(now)
        except ValueError:
            next_run = _next_scheduled_at(now)
        if now < next_run:
            return self.state()
        try:
            run = create_daily_run(
                symbols=[],
                full_market=True,
                task_names=None,
                profile="qdc_eod_update",
            )
            execute_daily_run(run["run_id"])
            next_run = _next_scheduled_at(now + timedelta(minutes=1))
            _update_runtime(
                last_run_id=run["run_id"],
                next_run_at=_to_iso(next_run),
                last_error=None,
            )
        except Exception as exc:
            retry_at = now + timedelta(minutes=15)
            _update_runtime(
                next_run_at=_to_iso(retry_at),
                last_error=f"{exc.__class__.__name__}: {exc}"[:1000],
            )
        return self.state()


_RUNTIME = SchedulerRuntime()


def get_runtime_state() -> dict[str, Any]:
    return _RUNTIME.state()


def start_runtime(*, poll_seconds: int = 30) -> dict[str, Any]:
    return _RUNTIME.start(poll_seconds=poll_seconds)


def stop_runtime() -> dict[str, Any]:
    return _RUNTIME.stop()


def tick_runtime_once() -> dict[str, Any]:
    return _RUNTIME.tick_once()
