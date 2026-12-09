from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest

from app.research_lab.validation.temporal import Exposure, Sample, audit_split


SHANGHAI = timezone(timedelta(hours=8))
DAYS = tuple(date(2030, 1, n) for n in (2, 3, 4, 7, 8, 9, 10, 11, 14))
HASH = 'a' * 64


def at(i, hour=16):
    return datetime.combine(DAYS[i], datetime.min.time(), SHANGHAI).replace(hour=hour)


def row(i, *, symbol='A', feature=None):
    return Sample(symbol, DAYS[i], at(i), (at(i, 15) if feature is None else feature,), at(i + 1), at(i + 1))


def audit(rows, exposures=(), *, reviewed=True):
    return audit_split(DAYS, rows, development_day=DAYS[3], holdout_day=DAYS[6], horizon_sessions=1,
                       evaluated_at=at(8, 20), content_hash=HASH, exposures=exposures,
                       exposure_review_complete=reviewed)


def test_stocks_on_same_day_share_split_and_older_features_allowed():
    rows = [row(1), row(1, symbol='B'), row(4, feature=at(1)), row(6)]
    assert [r.segment for r in audit(rows)] == ['train', 'train', 'development', 'holdout']
    assert [r.status for r in audit(rows)] == ['eligible'] * 3 + ['holdout_candidate']


@pytest.mark.parametrize('i,segment', [(2, 'train'), (5, 'development')])
def test_label_ending_on_next_split_is_excluded_without_moving_row(i, segment):
    result, = audit([row(i)])
    assert (result.segment, result.status, result.reason) == (segment, 'excluded', 'label_crosses_boundary')


@pytest.mark.parametrize('sample,reason', [
    (replace(row(1), feature_available_at=(None,)), 'feature_availability_unknown'),
    (row(1, feature=at(1, 17)), 'feature_after_decision'),
    (replace(row(1), label_available_at=at(3, 9)), 'label_not_mature'),
    (replace(row(6), label_available_at=None), 'label_availability_unknown'),
    (replace(row(7), label_available_at=at(8, 21)), 'label_not_mature'),
    (Sample('A', DAYS[8], at(8), (at(8, 15),), None), 'label_window_unavailable'),
])
def test_unusable_timestamp_has_explicit_reason(sample, reason):
    result, = audit([sample])
    assert (result.status, result.reason) == ('excluded', reason)


def test_same_content_alias_and_label_endpoint_exposure_prevent_independence():
    item = Exposure('old-dataset-id', HASH, DAYS[7], DAYS[7], ('A',), 'results')
    first, second = audit([row(6), row(6, symbol='B')], [item])
    assert (first.status, first.reason) == ('exploratory_only', 'holdout_exposed')
    assert second.status == 'holdout_candidate'


def test_structure_metadata_does_not_mark_holdout_exposed_but_unknown_review_does():
    meta = Exposure('old-id', HASH, DAYS[6], DAYS[8], (), 'structure')
    assert audit([row(6)], [meta])[0].status == 'holdout_candidate'
    result, = audit([row(6)], reviewed=False)
    assert (result.status, result.reason) == ('exploratory_only', 'exposure_review_incomplete')


@pytest.mark.parametrize('sample', [replace(row(1), decision_at=at(1).replace(tzinfo=None)),
                                    replace(row(1), label_end_at=at(3))])
def test_rejects_invalid_temporal_contract(sample):
    with pytest.raises(ValueError):
        audit([sample])
