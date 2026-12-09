"""Scheduler 进程入口 — Phase 2-3 独立进程, Phase 1 可在线程中运行"""

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from core.scheduler.jobs import register_all_jobs
from utils.logger import logger


def create_scheduler(timezone: str = 'Asia/Shanghai') -> BackgroundScheduler:
    """创建调度器实例"""
    return BackgroundScheduler(timezone=timezone)


def start_scheduler():
    """启动调度器（独立进程入口）"""
    scheduler = create_scheduler()
    register_all_jobs(scheduler)
    scheduler.start()
    logger.info("Scheduler started with all jobs registered")

    import time
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        scheduler.shutdown(wait=True)
        logger.info("Scheduler stopped")


if __name__ == '__main__':
    start_scheduler()
