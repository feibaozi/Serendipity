"""A股交易日历 —— 判断日期是否为交易日"""

from datetime import date, timedelta
from typing import Optional


# 2024-2026 主要节假日（简化版，生产环境接入 AkShare trade_date_hist_sina）
_HOLIDAYS_2024_2026 = {
    # 2024
    date(2024, 1, 1), date(2024, 2, 9), date(2024, 2, 12), date(2024, 2, 13),
    date(2024, 2, 14), date(2024, 2, 15), date(2024, 2, 16),
    date(2024, 4, 4), date(2024, 4, 5),
    date(2024, 5, 1), date(2024, 5, 2), date(2024, 5, 3),
    date(2024, 6, 10),
    date(2024, 9, 16), date(2024, 9, 17),
    date(2024, 10, 1), date(2024, 10, 2), date(2024, 10, 3),
    date(2024, 10, 4), date(2024, 10, 7),
    # 2025
    date(2025, 1, 1), date(2025, 1, 28), date(2025, 1, 29), date(2025, 1, 30),
    date(2025, 1, 31), date(2025, 2, 3), date(2025, 2, 4),
    date(2025, 4, 4), date(2025, 5, 1), date(2025, 5, 2),
    date(2025, 5, 30), date(2025, 10, 1), date(2025, 10, 2),
    date(2025, 10, 3), date(2025, 10, 6), date(2025, 10, 7), date(2025, 10, 8),
    # 2026
    date(2026, 1, 1), date(2026, 2, 17), date(2026, 2, 18), date(2026, 2, 19),
    date(2026, 2, 20), date(2026, 2, 23), date(2026, 2, 24),
    date(2026, 4, 6), date(2026, 5, 1),
    date(2026, 6, 22), date(2026, 10, 1), date(2026, 10, 2),
    date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7),
}


def is_trading_day(d: date) -> bool:
    """判断是否为A股交易日"""
    if d.weekday() >= 5:  # Saturday/Sunday
        return False
    if d in _HOLIDAYS_2024_2026:
        return False
    return True


def get_last_trading_day(d: Optional[date] = None) -> date:
    """获取最近一个交易日"""
    if d is None:
        d = date.today()
    current = d - timedelta(days=1)
    for _ in range(10):
        if is_trading_day(current):
            return current
        current -= timedelta(days=1)
    return d


def get_next_trading_day(d: Optional[date] = None) -> date:
    """获取下一个交易日"""
    if d is None:
        d = date.today()
    current = d + timedelta(days=1)
    for _ in range(10):
        if is_trading_day(current):
            return current
        current += timedelta(days=1)
    return d
