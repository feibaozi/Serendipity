"""QDC pipeline runs & shared pipeline_run_v2 lifecycle store.

Houses the lean ``pipeline_run_v2`` read/write/stale-recovery/progress helpers
and dedicated QDC platform sync / EOD update stage entrypoints.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
from typing import Any

import psutil

from app.db.connection import get_conn, init_db
from app.platform_data.eod_update import run_qdc_eod_update
from app.platform_data.sync_engine import run_qdc_platform_sync
from app.scheduler.reading import read_rows

QDC_PLATFORM_SYNC_TASK = "qdc_platform_sync"
QDC_EOD_UPDATE_TASK = "qdc_eod_update"


def run_qdc_sync_stage(config: dict[str, Any] | None = None) -> dict[str, Any]:
    return run_qdc_platform_sync(config)


def run_qdc_eod_update_stage(config: dict[str, Any] | None = None) -> dict[str, Any]:
    return run_qdc_eod_update(config)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()



STALE_RUN_ERROR = "执行进程已退出或PID已被复用，已标记为失败；重试前请确认原任务范围。"



def _process_owner() -> dict[str, Any]:
    return {'pid': os.getpid(), 'created_at': psutil.Process().create_time()}



def _process_owner_status(owner: Any) -> str:
    if not isinstance(owner, dict) or type(owner.get('pid')) is not int or owner['pid'] <= 0:
        return 'unknown'
    try:
        created_at = float(owner['created_at'])
        if not math.isfinite(created_at) or created_at <= 0:
            return 'unknown'
        return 'alive' if abs(psutil.Process(owner['pid']).create_time() - created_at) < .001 else 'dead'
    except psutil.AccessDenied:
        return 'unknown'
    except psutil.NoSuchProcess:
        return 'dead'
    except (KeyError, ValueError, TypeError, OverflowError):
        return 'unknown'



def _json_load(value: str | None, fallback: Any) -> Any:
    try:
        return json.loads(value or "")
    except (TypeError, json.JSONDecodeError):
        return fallback



def _row_to_run(row) -> dict[str, Any] | None:
    if row is None:
        return None
    payload = dict(row)
    payload["task_names"] = _json_load(payload.pop("task_names_json", "[]"), [])
    payload["config"] = _json_load(payload.pop("config_json", "{}"), {})
    payload["summary"] = _json_load(payload.pop("summary_json", "{}"), {})
    return payload



def _load_run(run_id: str) -> dict[str, Any] | None:
    rows = read_rows('pipeline_run_v2', "SELECT * FROM pipeline_run_v2 WHERE run_id=?", (run_id,))
    return _row_to_run(rows[0]) if rows else None



def _observed_run(run):
    if run and run['status'] in {'queued', 'running'}:
        config = run.get('config')
        status = _process_owner_status(config.get('process_owner') if isinstance(config, dict) else None)
        run['owner_observation'] = status
        run['observation_notice'] = {'unknown': '执行归属待核实；原任务状态未修改。',
                                     'dead': '执行进程已退出；等待明确写操作清理。'}.get(status)
    return run



def recover_stale_pipeline_runs() -> int:
    """Recover abandoned owners, never infer death from a reader's startup time."""
    init_db()
    conn = get_conn()
    recovered = 0
    try:
        rows = conn.execute(
            """
            SELECT run_id, task_names_json, summary_json, config_json
            FROM pipeline_run_v2
            WHERE status IN ('queued', 'running')
            """
        ).fetchall()
        for row in rows:
            config = _json_load(row['config_json'], {})
            if _process_owner_status(config.get('process_owner') if isinstance(config, dict) else None) != 'dead':
                continue
            task_names = _json_load(row["task_names_json"], [])
            summary = _json_load(row["summary_json"], {})
            if not isinstance(summary, dict):
                summary = {}
            progress = summary.get('pipeline_progress') or {}
            summary['pipeline_progress'] = _pipeline_progress(task_names, summary, status='failed',
                current_task=progress.get('current_task'),
                current_started_at=progress.get('current_started_at'), error_message=STALE_RUN_ERROR)
            changed = conn.execute(
                """
                UPDATE pipeline_run_v2
                SET status='failed', finished_at=?, summary_json=?, error_message=?
                WHERE run_id=? AND status IN ('queued', 'running') AND config_json=?
                """,
                (_utc_now(), json.dumps(summary, ensure_ascii=False), STALE_RUN_ERROR, row["run_id"], row['config_json']),
            )
            recovered += changed.rowcount
        conn.commit()
    finally:
        conn.close()
    return recovered



def get_pipeline_run(run_id: str) -> dict[str, Any] | None:
    return _observed_run(_load_run(run_id))



def list_pipeline_runs(limit: int = 20) -> list[dict[str, Any]]:
    rows = read_rows('pipeline_run_v2',
        "SELECT * FROM pipeline_run_v2 ORDER BY requested_at DESC LIMIT ?",
        (max(1, min(int(limit), 100)),))
    return [_observed_run(_row_to_run(row)) for row in rows]



def _update_run(run_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments = []
    values: list[Any] = []
    for key, value in fields.items():
        if key in {"task_names_json", "config_json", "summary_json"} and not isinstance(value, str):
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{key}=?")
        values.append(value)
    values.append(run_id)
    conn = get_conn()
    try:
        conn.execute(f"UPDATE pipeline_run_v2 SET {', '.join(assignments)} WHERE run_id=?", values)
        conn.commit()
    finally:
        conn.close()



def _pipeline_progress(
    task_names: list[str],
    results: dict[str, Any],
    *,
    status: str,
    current_task: str | None = None,
    current_started_at: str | None = None,
    error_message: str | None = None,
) -> dict[str, Any]:
    completed_tasks = [task for task in task_names if task in results]
    current_index = task_names.index(current_task) if current_task in task_names else None
    return {
        "status": status,
        "total_tasks": len(task_names),
        "completed_count": len(completed_tasks),
        "completed_tasks": completed_tasks,
        "current_task": current_task,
        "current_index": current_index,
        "current_started_at": current_started_at,
        "updated_at": _utc_now(),
        "error_message": error_message,
    }



def _persist_pipeline_progress(
    run_id: str,
    task_names: list[str],
    results: dict[str, Any],
    *,
    status: str,
    current_task: str | None = None,
    current_started_at: str | None = None,
    error_message: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    payload = dict(results)
    if details:
        payload.update(details)
    payload["pipeline_progress"] = _pipeline_progress(
        task_names,
        results,
        status=status,
        current_task=current_task,
        current_started_at=current_started_at,
        error_message=error_message,
    )
    _update_run(run_id, summary_json=payload)

