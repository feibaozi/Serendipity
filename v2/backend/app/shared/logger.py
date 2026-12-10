"""Serendipity 统一日志配置"""

from loguru import logger
import sys

from app.db.connection import get_project_root

LOG_DIR = get_project_root() / "logs"
LOG_DIR.mkdir(exist_ok=True)

def setup_logger(log_level: str = "INFO"):
    logger.remove()
    logger.add(
        sys.stderr,
        level=log_level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>"
    )
    logger.add(
        LOG_DIR / "serendipity_{time:YYYY-MM-DD}.log",
        rotation="10 MB",
        retention="30 days",
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}"
    )
    return logger

logger = setup_logger()
