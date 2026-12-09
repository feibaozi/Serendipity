"""Fixed, independent daily metrics. No storage, method roles or execution IO."""
from dataclasses import asdict, dataclass
import hashlib
import json

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    version: int
    kind: str
    unit: str
    input_fields: tuple[str, ...]
    formula: str
    alignment: str
    validity: str
    available_rule: str
    evaluator_id: str
    grain: tuple[str, ...] = ('stock_code', 'trade_date')

    @property
    def definition_hash(self):
        payload = json.dumps(asdict(self), sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(payload.encode('utf-8')).hexdigest()


DEFINITIONS = (
    MetricDefinition(
        'volume_ratio_20_mean_excl_current', 1, 'numeric', 'multiple', ('volume',),
        'V(t)/mean(V(t-20)..V(t-1))', 'Frozen sorted unique calendar; lookback=20',
        'All 21 volumes finite and >0; missing excludes observation; no filling',
        'After t volume finalized; historical available_at remains unknown', 'volume_ratio_20'),
    MetricDefinition(
        'adjusted_close_return_5', 1, 'numeric', 'percent', ('close', 'adj_factor'),
        '100*((close(t+5)*adj_factor(t+5))/(close(t)*adj_factor(t))-1)',
        'Frozen sorted unique calendar; forward=5; endpoints only',
        'Both endpoint prices and factors finite and >0; missing excludes observation',
        'After t+5 close finalized; not a contemporaneous feature', 'adjusted_close_return_5'),
    MetricDefinition(
        'volume_ratio_ge_2', 1, 'predicate', 'boolean', ('ratio',),
        'ratio>=2', 'Same stock/date as volume_ratio_20_mean_excl_current@1',
        'Finite positive ratio required; invalid raises, never silently false',
        'Same as referenced volume ratio', 'volume_ratio_ge_2'),
)


def _aligned_groups(frame, calendar):
    if frame.duplicated(['stock_code', 'trade_date']).any():
        raise ValueError('duplicate stock/date')
    if len(set(calendar)) != len(calendar) or sorted(calendar) != list(calendar):
        raise ValueError('calendar must be unique and sorted')
    for code, group in frame.groupby('stock_code', sort=True):
        yield code, group.set_index('trade_date').reindex(calendar)


def volume_ratio_20(frame, calendar):
    """Return valid ratio observations and exclusive exclusion counts, independently."""
    rows = []
    excluded = {'boundary': 0, 'invalid_window': 0}
    for code, group in _aligned_groups(frame, calendar):
        for i, day in enumerate(calendar):
            if i < 20:
                excluded['boundary'] += 1
                continue
            values = group.volume.iloc[i-20:i+1].to_numpy(dtype=float)
            if not np.isfinite(values).all() or (values <= 0).any():
                excluded['invalid_window'] += 1
                continue
            rows.append(dict(stock_code=code, trade_date=day,
                             ratio=float(values[-1] / values[:-1].mean())))
    return pd.DataFrame(rows, columns=['stock_code', 'trade_date', 'ratio']), excluded


def adjusted_close_return_5(frame, calendar):
    """Return valid endpoint returns in percent, without any volume requirement."""
    rows = []
    excluded = {'boundary': 0, 'invalid_window': 0}
    for code, group in _aligned_groups(frame, calendar):
        for i, day in enumerate(calendar):
            if i + 5 >= len(calendar):
                excluded['boundary'] += 1
                continue
            prices = group.iloc[[i, i+5]][['close', 'adj_factor']].to_numpy(dtype=float)
            if not np.isfinite(prices).all() or (prices <= 0).any():
                excluded['invalid_window'] += 1
                continue
            rows.append(dict(stock_code=code, trade_date=day,
                             outcome=float((prices[1].prod()/prices[0].prod()-1)*100)))
    return pd.DataFrame(rows, columns=['stock_code', 'trade_date', 'outcome']), excluded


def volume_ratio_ge_2(ratio):
    if not np.isfinite(ratio) or ratio <= 0:
        raise ValueError('ratio must be finite and positive')
    return bool(ratio >= 2)
