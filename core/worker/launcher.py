"""Worker process entry point."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import uvicorn

from utils.logger import logger


IO_POOL_SIZE = int(os.getenv("SERENDIPITY_IO_POOL_SIZE", "20"))
CPU_POOL_SIZE = max(1, int(os.getenv("SERENDIPITY_CPU_POOL_SIZE", str((os.cpu_count() or 4) - 2))))
WORKER_PORT = int(os.getenv("SERENDIPITY_WORKER_PORT", "8000"))


def start_worker(port: int = WORKER_PORT):
    """Start the worker API and task dispatcher."""
    logger.info(f"Worker starting (IO pool={IO_POOL_SIZE}, CPU pool={CPU_POOL_SIZE}, port={port})")

    from core.worker.task_dispatcher import TaskDispatcher

    io_pool = ThreadPoolExecutor(max_workers=IO_POOL_SIZE)
    cpu_pool = ProcessPoolExecutor(max_workers=CPU_POOL_SIZE)
    dispatcher = TaskDispatcher(io_pool=io_pool, cpu_pool=cpu_pool)
    threading.Thread(target=dispatcher.run, daemon=True, name="task-dispatcher").start()
    logger.info("Task dispatcher started")

    from core.worker.api_server import app

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    start_worker()
