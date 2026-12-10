"""Synthetic-only metric contracts and pre-extraction association oracle."""
import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from app.research_lab.baseline import samples
from app.research_lab.metrics import (
    DEFINITIONS, adjusted_close_return_5, volume_ratio_20, volume_ratio_ge_2,
)


def material(n=30):
    days = pd.bdate_range('2025-01-01', periods=n).strftime('%Y-%m-%d').tolist()
    frame = pd.DataFrame([
        dict(stock_code=code, trade_date=day, volume=200. if i == 20 else 100.,
             close=100. + i, adj_factor=1.)
        for code in ('A', 'B') for i, day in enumerate(days)
    ], columns=['stock_code', 'trade_date', 'volume', 'close', 'adj_factor'])
    return frame, days


def original_samples(frame, calendar):
    # Frozen pre-M1 algorithm: test oracle only, not a production fallback.
    rows = []
    excluded = {'boundary': 0, 'invalid_window': 0}
    for code, g in frame.groupby('stock_code', sort=True):
        g = g.set_index('trade_date').reindex(calendar)
        for i, day in enumerate(calendar):
            if i < 20 or i + 5 >= len(calendar):
                excluded['boundary'] += 1
                continue
            v = g.volume.iloc[i-20:i+1].to_numpy(dtype=float)
            p = g.iloc[[i, i+5]][['close', 'adj_factor']].to_numpy(dtype=float)
            if not np.isfinite(v).all() or (v <= 0).any() or not np.isfinite(p).all() or (p <= 0).any():
                excluded['invalid_window'] += 1
                continue
            ratio = v[-1] / v[:-1].mean()
            rows.append(dict(stock_code=code, trade_date=day, ratio=float(ratio),
                             outcome=float((p[1].prod()/p[0].prod()-1)*100), event=bool(ratio >= 2)))
    return pd.DataFrame(rows, columns=['stock_code', 'trade_date', 'ratio', 'outcome', 'event']), excluded


@pytest.mark.parametrize('n', [0, 20, 21, 25, 26, 30])
def test_independent_boundaries_and_association_equivalence(n):
    f, days = material(n)
    ratio, rx = volume_ratio_20(f, days)
    outcome, ox = adjusted_close_return_5(f, days)
    stocks = 2 if n else 0
    assert len(ratio) == stocks * max(0, n-20)
    assert len(outcome) == stocks * max(0, n-5)
    assert sum(rx.values()) + len(ratio) == stocks*n
    assert sum(ox.values()) + len(outcome) == stocks*n
    actual, excluded = samples(f, days)
    expected, old_excluded = original_samples(f, days)
    assert_frame_equal(actual, expected, check_exact=True)
    assert excluded == old_excluded


def test_definitions_fixed_units_identity_and_hash():
    assert tuple(d.metric_id for d in DEFINITIONS) == (
        'volume_ratio_20_mean_excl_current', 'adjusted_close_return_5', 'volume_ratio_ge_2')
    assert [d.unit for d in DEFINITIONS] == ['multiple', 'percent', 'boolean']
    assert all(d.version == 1 and len(d.definition_hash) == 64 for d in DEFINITIONS)
    with pytest.raises(AttributeError):
        DEFINITIONS[0].unit = 'percent'


def test_exclude_current_threshold_and_percent_units():
    f, days = material()
    r, _ = volume_ratio_20(f[['stock_code', 'trade_date', 'volume']], days)
    assert r.iloc[0].ratio == 2
    assert volume_ratio_ge_2(2) is True
    assert volume_ratio_ge_2(1.999) is False
    f.loc[f.trade_date == days[25], ['close', 'adj_factor']] = [66., 2.]
    out, _ = adjusted_close_return_5(f[['stock_code', 'trade_date', 'close', 'adj_factor']], days)
    assert out.loc[out.trade_date == days[20], 'outcome'].iloc[0] == pytest.approx(10.)


@pytest.mark.parametrize('value', [0., -1., np.nan, np.inf, -np.inf])
def test_invalid_volume_does_not_remove_returns(value):
    f, days = material()
    f.loc[f.trade_date == days[20], 'volume'] = value
    ratio, _ = volume_ratio_20(f, days)
    out, _ = adjusted_close_return_5(f, days)
    assert ratio.empty
    assert len(out) == 50
    a, ax = samples(f, days)
    b, bx = original_samples(f, days)
    assert_frame_equal(a, b, check_exact=True)
    assert ax == bx


@pytest.mark.parametrize('field', ['close', 'adj_factor'])
@pytest.mark.parametrize('value', [0., -1., np.nan, np.inf])
def test_prices_never_filter_description_population(field, value):
    f, days = material()
    f.loc[f.trade_date == days[25], field] = value
    r, _ = volume_ratio_20(f, days)
    assert len(r) == 20
    assert set(days[-5:]).issubset(set(r.trade_date))
    out, _ = adjusted_close_return_5(f, days)
    assert days[20] not in set(out.trade_date)
    assert days[19] in set(out.trade_date)  # Intermediate prices are not endpoints.
    a, ax = samples(f, days)
    b, bx = original_samples(f, days)
    assert_frame_equal(a, b, check_exact=True)
    assert ax == bx


def test_missing_calendar_date_never_compresses_windows():
    f, days = material()
    f = f[f.trade_date != days[23]].sample(frac=1, random_state=7)
    r, _ = volume_ratio_20(f, days)
    out, _ = adjusted_close_return_5(f, days)
    assert days[24] not in set(r.trade_date)
    assert days[18] not in set(out.trade_date)
    assert days[17] in set(out.trade_date)
    a, ax = samples(f, days)
    b, bx = original_samples(f, days)
    assert_frame_equal(a, b, check_exact=True)
    assert ax == bx


@pytest.mark.parametrize('fn', [volume_ratio_20, adjusted_close_return_5, samples])
def test_calendar_and_duplicate_validation(fn):
    f, days = material()
    with pytest.raises(ValueError, match='duplicate'):
        fn(pd.concat([f, f.iloc[:1]]), days)
    for bad in (days[::-1], days + days[-1:]):
        with pytest.raises(ValueError, match='calendar'):
            fn(f, bad)


@pytest.mark.parametrize('value', [np.nan, np.inf, -np.inf, 0., -1.])
def test_invalid_ratio_is_not_false(value):
    with pytest.raises(ValueError, match='ratio'):
        volume_ratio_ge_2(value)


@pytest.mark.parametrize('seed', [3, 17, 29, 41])
def test_mixed_stock_windows_match_original_without_mutating_input(seed):
    f, days = material(45)
    rng = np.random.default_rng(seed)
    f['volume'] = rng.choice([100., 150., 350.], len(f))
    f['close'] = rng.uniform(10, 80, len(f))
    f['adj_factor'] = rng.choice([1., 1.5, 2.], len(f))
    for field in ('volume', 'close', 'adj_factor'):
        f.loc[rng.choice(f.index, 3, replace=False), field] = [0., np.nan, np.inf]
    f = f.drop(index=[4, 56]).sample(frac=1, random_state=seed)
    before = f.copy(deep=True)
    a, ax = samples(f, days)
    b, bx = original_samples(f, days)
    assert_frame_equal(a, b, check_exact=True)
    assert ax == bx
    assert_frame_equal(f, before, check_exact=True)
