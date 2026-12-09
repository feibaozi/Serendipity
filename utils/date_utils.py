"""日期工具函数"""

from datetime import date, datetime, timedelta
from typing import Optional

def today_str() -> str:
    return date.today().strftime("%Y-%m-%d")

def now_utc() -> datetime:
    return datetime.utcnow()

def date_range(start: date, end: date):
    """生成日期序列"""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)

def parse_date(s: Optional[str]) -> date:
    """解析 YYYY-MM-DD 或 YYYYMMDD 格式"""
    if not s:
        return date.today()
    s = str(s).replace("-", "")
    return datetime.strptime(s, "%Y%m%d").date()
