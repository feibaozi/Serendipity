"""Publication-time contract for the six audited V2 news sources, not system times."""
from datetime import datetime, time, timedelta, timezone
import re
from zoneinfo import ZoneInfo

KNOWN_SOURCES = {
    'datahubco/news', 'tushare_relay/news', 'local/news_policy_raw_v2',
    'akshare_news/news_cctv', 'tushare_relay/cctv_news', 'tushare_relay/anns_d_pdf',
}
DATE_SOURCES = {'akshare_news/news_cctv', 'tushare_relay/cctv_news',
                'tushare_relay/anns_d_pdf'}
CONTRACT = 'v2-source-publication-time-shanghai-v1'


def publication_time(source_id, raw):
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError('source_time_missing')
    value = raw.strip()
    date_only = bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}|\d{8}', value))
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None and source_id not in KNOWN_SOURCES:
        raise ValueError('source_timezone_contract_unknown')
    zone = ZoneInfo('Asia/Shanghai')
    # These providers only expose a date; the database zero time is a placeholder.
    if date_only or source_id in DATE_SOURCES:
        if source_id not in KNOWN_SOURCES:
            raise ValueError('source_timezone_contract_unknown')
        day = parsed.date()
        start = datetime.combine(day, time(), zone)
        return dict(status='normalized', normalized=day.isoformat(), raw=raw,
                    precision='day', contract=CONTRACT, source_timezone='Asia/Shanghai',
                    interval_start=start.isoformat(),
                    interval_end=(start + timedelta(days=1)).isoformat())
    aware = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=zone)
    return dict(status='normalized', raw=raw, precision='instant',
                contract='explicit_offset' if parsed.tzinfo is not None else CONTRACT,
                source_timezone=str(parsed.tzinfo) if parsed.tzinfo else 'Asia/Shanghai',
                normalized=aware.astimezone(timezone.utc).isoformat())
