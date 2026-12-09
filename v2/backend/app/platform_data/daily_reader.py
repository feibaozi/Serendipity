"""Bind the stock-profile daily reader to a published local fact selection."""
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3

from .daily_store import read_daily


def _calendar_snapshot(path, publication_id, selection=None):
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.execute('BEGIN')
        found = conn.execute('SELECT manifest FROM reference_publication WHERE id=?',
                             (publication_id,)).fetchone()
        if found is None:
            raise ValueError('Unknown reference publication')
        manifest = json.loads(found[0])
        if selection is not None:
            from .daily_products import product_exchanges
            manifest = dict(start=selection['start'], end=selection['end'], exchanges=product_exchanges(selection))
        rows = conn.execute('SELECT r.exchange,r.trade_day,r.is_open,r.confirmed '
            'FROM reference_calendar r WHERE r.publication_id=(SELECT MAX(v.publication_id) '
            'FROM reference_calendar v WHERE v.exchange=r.exchange AND v.trade_day=r.trade_day '
            'AND v.publication_id<=?) AND r.trade_day BETWEEN ? AND ?',
            (publication_id, manifest['start'], manifest['end'])).fetchall()
    return manifest, {(exchange, day): (is_open, confirmed) for exchange, day, is_open, confirmed in rows}


def _observation_coverage(rows, instrument, start, end, calendar, reference_publication_id):
    observed = {row['trade_day'] for row in rows}
    result = dict(status='calendar_unverified', observed_day_count=len(observed),
        latest_observed_day=max(observed, default=None), confirmed_open_day_count=None,
        latest_confirmed_open_day=None,
        missing_observation_days=[], unknown_calendar_days=[], observations_on_closed_days=[],
        continuous_observed_through=None, reference_publication_id=reference_publication_id,
        definition='Row presence against a fixed confirmed exchange calendar; continuity starts at the requested window start. Not tradability or field-quality verification.')
    if calendar is None:
        return result
    manifest, values = calendar
    exchange = manifest['exchanges'].get(instrument)
    opened, unknown, closed_observations = [], [], []
    continuous = None
    interrupted = False
    day, last = date.fromisoformat(start), date.fromisoformat(end)
    while True:
        key = day.isoformat()
        state = values.get((exchange, key))
        if state is None or state[1] != 1 or state[0] not in (0, 1):
            unknown.append(key)
            interrupted = True
        elif state[0] == 1:
            opened.append(key)
            if key not in observed:
                interrupted = True
            elif not interrupted:
                continuous = key
        elif key in observed:
            closed_observations.append(key)
        if day == last:
            break
        day += timedelta(days=1)
    missing = sorted(set(opened) - observed)
    result.update(status='calendar_unknown' if unknown else
        'partial' if missing or closed_observations else
        'observed_complete' if opened else 'no_confirmed_open_days',
        confirmed_open_day_count=len(opened), missing_observation_days=missing,
        latest_confirmed_open_day=max(opened, default=None),
        unknown_calendar_days=unknown, observations_on_closed_days=closed_observations,
        continuous_observed_through=continuous)
    return result


def stock_daily_reader(path: str | Path, publication_id: int, *,
                       reference_path=None, reference_publication_id=None):
    """Create an explicit reader for isolated integration or an approved scope."""
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        found = conn.execute('SELECT input_manifest FROM daily_publication WHERE id=?',
                             (publication_id,)).fetchone()
    if found is None:
        raise ValueError('Unknown publication')
    return _selection_reader(path, publication_id, json.loads(found[0]),
                             reference_path, reference_publication_id)


def stock_daily_product_reader(path: str | Path, product_id: str):
    """Resolve current product inputs once per call; never import or run research."""
    from .daily_products import read_daily_product

    def get_stock_daily(*args, **kwargs):
        product = read_daily_product(path, product_id)
        return bind_daily_product_reader(path, product)(*args, **kwargs)

    return get_stock_daily


def bind_daily_product_reader(path, product):
    """Bind an already resolved product context for one complete request."""
    reader = _selection_reader(path, product['publication_id'], product['manifest'],
                               product['reference_path'], product['reference_publication_id'], current_product=True)

    def get_stock_daily(*args, **kwargs):
        result = reader(*args, **kwargs)
        result['data']['product'] = {key: product[key] for key in
            ('product_id', 'purpose', 'pause_reason', 'production_enabled')}
        if product['pause_reason']:
            result['data']['quality_flags'].append('product_paused')
        return result

    return get_stock_daily


def _selection_reader(path, publication_id, manifest, reference_path, reference_publication_id, *, current_product=False):
    from .daily_products import resolve_product_instrument
    if (reference_path is None) != (reference_publication_id is None):
        raise ValueError('Reference path and publication must be specified together')
    calendar = (_calendar_snapshot(reference_path, reference_publication_id, manifest if current_product else None)
                if reference_path is not None else None)

    def get_stock_daily(symbol, start_date=None, end_date=None, limit=500, prefer_history=True):
        start = date.fromisoformat(start_date).isoformat() if start_date else manifest['start']
        end = date.fromisoformat(end_date).isoformat() if end_date else manifest['end']
        if start > end or type(limit) is not int or limit <= 0:
            raise ValueError('Require an ordered interval and a positive row limit')
        instrument = resolve_product_instrument(manifest, symbol)
        selected_start, selected_end = max(start, manifest['start']), min(end, manifest['end'])
        rows = read_daily(path, instrument_id=instrument, start=selected_start, end=selected_end,
                          publication_id=publication_id) if instrument and selected_start <= selected_end else []
        coverage = _observation_coverage(rows, instrument, start, end, calendar, reference_publication_id)
        records = [{**r, 'fact_publication_id': r['publication_id'], 'publication_id': publication_id,
                    'date': r['trade_day'], 'trade_date': r['trade_day'],
                    'stock_code': symbol, 'source_id': 'qdc/local'} for r in rows]
        records = list(reversed(records))[:limit]
        partial = start < manifest['start'] or end > manifest['end'] or not instrument
        flags = ['local_scope_partial'] if partial else []
        if manifest.get('source_units', {}).get('amount') == 'unconfirmed':
            flags.append('amount_unit_unconfirmed')
        elif any(row['amount'] is None for row in rows):
            flags.append('amount_value_missing')
        return {'ok': bool(records), 'error': None if records else 'local_daily_missing',
                'data': {'category': 'stock_daily', 'records': records,
                         'row_count': len(records), 'returned_count': len(records),
                         'publication_id': publication_id,
                         'observation_coverage': coverage,
                         'value_units': {'volume': 'shares', 'amount': 'yuan' if any(row['amount'] is not None for row in rows) else None},
                         'latest_date': records[0]['trade_date'] if records else None,
                         'quality_flags': flags,
                         'limitations': manifest.get('limitations', []),
                         'source': {'source_id': 'qdc/local', 'provider': 'qdc',
                                    'endpoint': 'local', 'is_fallback': False,
                                    'latest_date': records[0]['trade_date'] if records else None}}}

    return get_stock_daily
