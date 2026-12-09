"""Shared eligibility for frozen news decisions and structured fact evidence."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo


def evidence_timestamp(value: str, *, source_time: bool = False) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("Asia/Shanghai") if source_time else timezone.utc)
    return parsed.astimezone(timezone.utc)


def evidence_cutoffs(as_of: date, cutoff_at: str | None, source_cutoff_at: str | None) -> tuple[datetime, datetime]:
    latest = min(
        datetime.now(timezone.utc),
        datetime.combine(as_of, datetime.max.time(), tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc),
    )
    def explicit(value: str | None) -> datetime:
        if value is None:
            return latest
        if datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("evidence cutoffs must include a timezone")
        return evidence_timestamp(value)
    processing = explicit(cutoff_at)
    source = explicit(source_cutoff_at) if source_cutoff_at is not None else processing
    if processing > latest or source > processing:
        raise ValueError("evidence cutoffs must be within the observation and source cutoff cannot exceed processing cutoff")
    return processing, source


def register_evidence_time_functions(conn) -> None:
    def visible(value, cutoff, source_time):
        return int(bool(value) and evidence_timestamp(value, source_time=bool(source_time)) <= evidence_timestamp(cutoff))
    conn.create_function("evidence_visible", 3, visible, deterministic=True)

NEWS_MATCH_JOIN = "LEFT JOIN news_object_match_v2 m ON m.relation_id=r.relation_id"


def impact_eligibility_sql(cutoff_sql: str) -> str:
    # Callers supply a fixed SQL expression, never request input.
    return (
        "((e.evidence_type='news_policy_article' AND m.processing_status='succeeded' "
        "AND m.match_result IN ('direct','indirect') "
        f"AND date(m.decided_at, '+8 hours') <= date({cutoff_sql})) "
        "OR (COALESCE(e.evidence_type,'') <> 'news_policy_article' "
        "AND rr.relevance_class='direct'))"
    )
