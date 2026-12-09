"""Offline single-market daily checks; no fit, IO or holdout access authority."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import re
from typing import Literal


_MARKET_TIME = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class Sample:
    symbol: str
    day: date
    decision_at: datetime
    feature_available_at: tuple[datetime | None, ...]
    label_end_at: datetime | None
    label_available_at: datetime | None = None


@dataclass(frozen=True)
class Exposure:
    dataset_id: str
    content_hash: str
    first_day: date
    last_day: date
    symbols: tuple[str, ...]  # Empty means the full population, not an unknown overlap.
    kind: Literal['structure', 'feature_distribution', 'results']


@dataclass(frozen=True)
class Assessment:
    symbol: str
    day: date
    segment: Literal['train', 'development', 'holdout']
    status: Literal['eligible', 'excluded', 'exploratory_only', 'holdout_candidate']
    reason: str | None = None


def _local(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError('timestamps must include a timezone')
    return value.astimezone(_MARKET_TIME)


def _hash_valid(value: str) -> bool:
    return re.fullmatch(r'[a-f0-9]{64}', value) is not None


def audit_split(calendar: tuple[date, ...], samples: list[Sample], *,
                development_day: date, holdout_day: date, horizon_sessions: int,
                evaluated_at: datetime, content_hash: str, exposures: tuple[Exposure, ...] = (),
                exposure_review_complete: bool = False) -> list[Assessment]:
    """Assess supplied metadata only. A holdout candidate is not independent validation."""
    if tuple(sorted(set(calendar))) != calendar:
        raise ValueError('calendar must be unique and sorted')
    index = {day: i for i, day in enumerate(calendar)}
    if development_day not in index or holdout_day not in index or not 0 < index[development_day] < index[holdout_day]:
        raise ValueError('three nonempty chronological segments required')
    if type(horizon_sessions) is not int or horizon_sessions < 1 or not _hash_valid(content_hash):
        raise ValueError('positive session horizon and content hash required')
    cutoff = _local(evaluated_at)
    relevant = []
    for exposure in exposures:
        if (not _hash_valid(exposure.content_hash) or exposure.first_day > exposure.last_day
                or exposure.kind not in ('structure', 'feature_distribution', 'results')):
            raise ValueError('invalid exposure record')
        if exposure.content_hash == content_hash and exposure.kind != 'structure':
            relevant.append(exposure)

    results = []
    seen = set()
    for sample in samples:
        key = (sample.symbol, sample.day)
        if not sample.symbol or sample.day not in index or key in seen:
            raise ValueError('unique symbol and in-calendar day required')
        seen.add(key)
        if sample.day < development_day:
            segment, next_day = 'train', development_day
        elif sample.day < holdout_day:
            segment, next_day = 'development', holdout_day
        else:
            segment, next_day = 'holdout', None
        status, reason = _assess(sample, calendar, index[sample.day] + horizon_sessions,
                                 cutoff, next_day, relevant, exposure_review_complete)
        results.append(Assessment(*key, segment, status, reason))
    return results


def _assess(sample, calendar, end_index, cutoff, next_day, exposures, reviewed):
    decision = _local(sample.decision_at)
    features = tuple(_local(t) if t is not None else None for t in sample.feature_available_at)
    end = _local(sample.label_end_at) if sample.label_end_at is not None else None
    available = _local(sample.label_available_at) if sample.label_available_at is not None else None
    if decision.date() != sample.day:
        raise ValueError('decision and market day differ')
    if end is not None and (end_index >= len(calendar) or end.date() != calendar[end_index]):
        raise ValueError('label endpoint differs from the frozen session horizon')
    if available is not None and (end is None or available < end):
        raise ValueError('label availability precedes endpoint')
    if not features or any(t is None for t in features):
        return 'excluded', 'feature_availability_unknown'
    if any(t > decision for t in features):
        return 'excluded', 'feature_after_decision'
    if end is None:
        return 'excluded', 'label_window_unavailable'
    if next_day is not None and end.date() >= next_day:
        return 'excluded', 'label_crosses_boundary'
    if available is None:
        return 'excluded', 'label_availability_unknown'
    if available > cutoff or (next_day is not None and available >= datetime.combine(next_day, time.min, _MARKET_TIME)):
        return 'excluded', 'label_not_mature'
    if next_day is not None:
        return 'eligible', None
    if any((not e.symbols or sample.symbol in e.symbols)
           and e.first_day <= end.date() and e.last_day >= sample.day for e in exposures):
        return 'exploratory_only', 'holdout_exposed'
    if not reviewed:
        return 'exploratory_only', 'exposure_review_incomplete'
    return 'holdout_candidate', None
