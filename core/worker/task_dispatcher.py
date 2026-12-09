"""Task dispatcher for task_queue background jobs."""

from __future__ import annotations

import json
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime

from db.connection import get_conn
from utils.logger import logger


class TaskDispatcher:
    def __init__(self, io_pool: ThreadPoolExecutor, cpu_pool: ProcessPoolExecutor):
        self.io_pool = io_pool
        self.cpu_pool = cpu_pool
        self._running = True

    def run(self):
        """Poll task_queue and dispatch pending jobs."""
        logger.info("Task dispatcher running")
        self._recover_abandoned_running_tasks()
        while self._running:
            task = self._poll_next_task()
            if task:
                self._dispatch(task)
            else:
                time.sleep(2)

    def _recover_abandoned_running_tasks(self) -> int:
        """Requeue tasks left running by a previous worker process."""
        conn = None
        try:
            conn = get_conn()
            cur = conn.execute(
                """UPDATE task_queue
                   SET status='pending', started_at=NULL, worker_id=NULL, progress_pct=0,
                       progress_message='Recovered after worker restart; waiting to run again'
                   WHERE status='running'"""
            )
            conn.commit()
            recovered = int(cur.rowcount or 0)
            if recovered:
                logger.warning(f"Recovered {recovered} abandoned running task(s)")
            return recovered
        except Exception as exc:
            logger.error(f"Task recovery failed: {exc}")
            return 0
        finally:
            if conn is not None:
                conn.close()

    def _poll_next_task(self) -> dict | None:
        """Claim the next pending task."""
        conn = None
        try:
            conn = get_conn()
            row = conn.execute(
                "SELECT * FROM task_queue WHERE status='pending' ORDER BY priority ASC, created_at ASC LIMIT 1"
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE task_queue SET status='running', worker_id='worker-1', started_at=? WHERE id=?",
                    (datetime.now(), row["id"]),
                )
                conn.commit()
                return dict(row)
            return None
        except Exception as exc:
            logger.error(f"Poll error: {exc}")
            return None
        finally:
            if conn is not None:
                conn.close()

    def _dispatch(self, task: dict):
        """Dispatch a task to the matching executor pool."""
        profile = task.get("task_profile", "IO_BATCH")
        if profile == "CPU_HEAVY":
            self.cpu_pool.submit(self._execute, task)
        else:
            self.io_pool.submit(self._execute, task)

    def _set_task_progress(self, task_id: str, pct: float, message: str) -> None:
        conn = get_conn()
        try:
            conn.execute(
                "UPDATE task_queue SET progress_pct=?, progress_message=? WHERE task_id=?",
                (pct, message[:500], task_id),
            )
            conn.commit()
        finally:
            conn.close()

    def _task_result_message(self, task_type: str, result: dict) -> str:
        if task_type == "daily_data_sync":
            stock = result.get("stock_daily") or {}
            financial = result.get("financial_data") or {}
            news = result.get("news_flash") or {}
            block = result.get("block_trade") or {}
            return (
                f"daily data sync finished: stock {stock.get('synced_stocks', 0)}/{stock.get('target_stocks', 0)} via {stock.get('source') or '-'}; "
                f"financial {financial.get('synced_codes', 0)}/{financial.get('target_stocks', 0)} rows={financial.get('rows_inserted', 0)}; "
                f"news {news.get('rows_written', 0)}; block {block.get('rows_written', 0)}"
            )
        if task_type == "stock_quality_gate":
            return f"stock quality gate finished: {json.dumps(result or {}, ensure_ascii=False, default=str)[:360]}"
        return f"{task_type} finished: {json.dumps(result or {}, ensure_ascii=False, default=str)[:360]}"

    def _execute(self, task: dict):
        """Execute a single task and persist status/progress."""
        task_id = task["task_id"]
        task_type = task["task_type"]
        result: dict = {}
        logger.info(f"[Task] Executing {task_type} ({task_id})")
        try:
            self._set_task_progress(task_id, 10, "task claimed by worker")

            if task_type == "daily_scan":
                from core.scheduler.jobs import daily_after_market_scan

                daily_after_market_scan()
            elif task_type == "daily_data_sync":
                self._set_task_progress(task_id, 20, "syncing stock daily prices, sector data, financial data, news, and block trades")
                from core.scheduler.jobs import daily_data_sync

                result = daily_data_sync(
                    stock_limit=12,
                    financial_limit=8,
                    progress_callback=lambda pct, msg: self._set_task_progress(task_id, pct, msg),
                )
                if not isinstance(result, dict):
                    result = {"status": "success"}
                self._set_task_progress(task_id, 90, self._task_result_message(task_type, result))
            elif task_type == "stock_quality_gate":
                self._set_task_progress(task_id, 20, "checking stock daily, financial, and score coverage gaps")
                from core.scheduler.jobs import daily_stock_quality_gate

                result = daily_stock_quality_gate()
                if not isinstance(result, dict):
                    result = {"status": "success"}
                self._set_task_progress(task_id, 90, self._task_result_message(task_type, result))
            elif task_type == "backtest":
                logger.info(f"[Task] backtest is not implemented yet: {task.get('params')}")
            else:
                logger.info(f"[Task] Unknown task_type={task_type}; marked as done without handler")

            conn = get_conn()
            conn.execute(
                "UPDATE task_queue SET status='done', progress_pct=100, completed_at=?, result_json=? WHERE task_id=?",
                (datetime.now(), json.dumps(result or {}, ensure_ascii=False, default=str), task_id),
            )
            conn.commit()
            conn.close()
            logger.info(f"[Task] Done: {task_type} ({task_id})")
        except Exception as exc:
            logger.error(f"[Task] Failed: {task_type} ({task_id}): {exc}")
            logger.debug(traceback.format_exc())
            try:
                conn = get_conn()
                conn.execute(
                    "UPDATE task_queue SET status='failed', error_message=?, progress_message=?, result_json=? WHERE task_id=?",
                    (
                        str(exc),
                        f"{task_type} failed; check error_message for details",
                        json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False),
                        task_id,
                    ),
                )
                conn.commit()
                conn.close()
            except Exception:
                pass

    def stop(self):
        self._running = False
