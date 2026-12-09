"""Optional normal-route adapter for explicitly enabled shared daily products."""
import base64
from contextlib import closing
from datetime import date, timedelta
import json
import sqlite3

from app.db.connection import get_daily_facts_path
from app.platform_data.daily_products import _product, resolve_product_instrument
from app.platform_data.daily_reader import bind_daily_product_reader


def _interval(start, end):
    last = date.fromisoformat(end) if end else date.today()
    first = date.fromisoformat(start) if start else last - timedelta(days=180)
    if first > last:
        raise ValueError('invalid_daily_route_interval')
    return first.isoformat(), last.isoformat()


def _blocked(reason):
    return dict(ok=False, error=reason, data=dict(category='stock_daily', records=[],
        row_count=0, returned_count=0, quality_flags=[reason],
        source=dict(source_id='qdc/local', is_fallback=False)))


def daily_route_configuration(purpose='daily_observation'):
    path = get_daily_facts_path(configured_only=True)
    if path is None:
        return None
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute('BEGIN')
            ids = conn.execute('SELECT product_id FROM daily_product WHERE production_enabled=1 AND purpose=?',
                               (purpose,)).fetchall()
            products = [_product(conn, row[0]) for row in ids]
    except (OSError, sqlite3.Error):
        return dict(error='shared_daily_store_unavailable')
    if not products:
        return None
    return dict(path=path, products=products)


def _select(configuration, symbol, start, end):
    if configuration is None or 'error' in configuration:
        return configuration
    normalized = str(symbol or '').strip().upper()
    try:
        first, last = _interval(start, end)
    except (ValueError, TypeError):
        return dict(error='invalid_daily_route_interval')
    products = [p for p in configuration['products'] if first <= p['manifest']['end'] and last >= p['manifest']['start']]
    try:
        matches = [p for p in products if not normalized or resolve_product_instrument(p['manifest'], normalized)]
    except ValueError as exc:
        return dict(error=str(exc))
    if not matches:
        return None
    if not normalized:
        return dict(error='shared_daily_explicit_symbol_required')
    if len(matches) != 1:
        return dict(error='ambiguous_daily_product_route')
    return dict(path=configuration['path'], product=matches[0], symbol=normalized, start=first, end=last)


def _resolve(symbol, start, end, purpose):
    return _select(daily_route_configuration(purpose), symbol, start, end)


def shared_daily_scope(symbol=None, start_date=None, end_date=None, *, purpose='daily_observation'):
    """Inspect routing metadata only, including broad requests touching a cut scope."""
    return daily_scope_checker(purpose=purpose)(symbol, start_date, end_date)


def daily_scope_checker(*, purpose='daily_observation'):
    """Freeze one routing configuration for a batch, without reading price rows."""
    configuration = daily_route_configuration(purpose)
    return lambda symbol=None, start_date=None, end_date=None: _scope_result(
        _select(configuration, symbol, start_date, end_date))


def _scope_result(resolved):
    if resolved is None:
        return None
    if 'error' in resolved:
        return dict(status='blocked', reason=resolved['error'])
    manifest = resolved['product']['manifest']
    partial = resolved['start'] < manifest['start'] or resolved['end'] > manifest['end']
    return dict(status='routed', product_id=resolved['product']['product_id'], partial_window=partial,
                reason='shared_daily_scope_requires_split' if partial else 'shared_daily_scope')


def _bind(resolved):
    if 'error' in resolved:
        return lambda *args, **kwargs: _blocked(resolved['error'])
    try:
        return bind_daily_product_reader(resolved['path'], resolved['product'])
    except (OSError, sqlite3.Error, ValueError):
        return lambda *args, **kwargs: _blocked('shared_daily_reference_unavailable')


def routed_daily_reader(symbol, start_date=None, end_date=None, *, purpose='daily_observation'):
    """None means uncut scope; errors remain a reader so callers cannot fall back."""
    resolved = _resolve(symbol, start_date, end_date, purpose)
    if resolved is None:
        return None
    return _bind(resolved)


def routed_daily_readers(configuration, symbols, start_date=None, end_date=None):
    """Resolve one current input context per product for a multi-stock request."""
    readers, bound = {}, {}
    for symbol in symbols:
        resolved = _select(configuration, symbol, start_date, end_date)
        if resolved is None:
            continue
        key = ('error', resolved['error']) if 'error' in resolved else ('product', resolved['product']['product_id'])
        if key not in bound:
            bound[key] = _bind(resolved)
        readers[symbol] = bound[key]
    return readers


def latest_daily_observation_date(legacy_conn, configuration):
    """Latest observed day across active sources, excluding retired legacy keys."""
    if configuration is not None and 'error' in configuration:
        raise ValueError(configuration['error'])
    days, exclusions, parameters = [], [], []
    if configuration is not None:
        with closing(sqlite3.connect(configuration['path'].as_uri() + '?mode=ro', uri=True)) as conn:
            for product in configuration['products']:
                manifest = product['manifest']
                instruments = sorted(set(manifest['aliases'].values()))
                day = conn.execute('SELECT MAX(trade_day) FROM daily_revision WHERE '
                    'instrument_id IN (SELECT value FROM json_each(?)) AND trade_day BETWEEN ? AND ? '
                    'AND publication_id<=?', (json.dumps(instruments), manifest['start'], manifest['end'],
                                               product['publication_id'])).fetchone()[0]
                if day:
                    days.append(day)
                codes = sorted({s.rsplit('.', 1)[0] for s in instruments})
                exclusions.append('(stock_code IN (SELECT value FROM json_each(?)) AND trade_date BETWEEN ? AND ?)')
                parameters.extend((json.dumps(codes), manifest['start'], manifest['end']))
    where = ' WHERE NOT (' + ' OR '.join(exclusions) + ')' if exclusions else ''
    try:
        row = legacy_conn.execute('SELECT MAX(trade_date) FROM stock_daily_v2' + where, parameters).fetchone()
    except sqlite3.OperationalError as exc:
        if configuration is None or 'no such table' not in str(exc).lower():
            raise
        row = None
    if row and row[0]:
        days.append(str(row[0]))
    return max(days, default=None)


def read_routed_daily(symbol=None, start_date=None, end_date=None, limit=500, cursor=None,
                      *, explicit_source=None, purpose='daily_observation'):
    resolved = _resolve(symbol, start_date, end_date, purpose)
    if resolved is None:
        return None
    if 'error' in resolved:
        return _blocked(resolved['error'])
    if explicit_source is not None and explicit_source != 'qdc/local':
        return _blocked('old_daily_source_disabled_for_scope')
    product = dict(resolved['product'])
    start, end = resolved['start'], resolved['end']
    try:
        if type(limit) is not int or limit <= 0:
            raise ValueError('invalid_daily_route_limit')
        offset = 0
        if cursor:
            # Reuse the established route envelope; the opaque token pins this page set.
            from .router import _route_cursor_parts
            source, _, token = _route_cursor_parts(cursor)
            if source != 'qdc/local' or not token:
                raise ValueError('shared_daily_requires_issued_cursor')
            state = json.loads(base64.urlsafe_b64decode(token).decode())
            if (state['product_id'] != product['product_id'] or state['symbol'] != resolved['symbol']
                    or state['start'] != start or state['end'] != end
                    or type(state['publication_id']) is not int or not 0 < state['publication_id'] <= product['publication_id']
                    or type(state['offset']) is not int or state['offset'] < 0):
                raise ValueError('shared_daily_cursor_context_changed')
            ref = state['reference_publication_id']
            if ref is not None and (type(ref) is not int or product['reference_publication_id'] is None
                                    or not 0 < ref <= product['reference_publication_id']):
                raise ValueError('shared_daily_cursor_reference_changed')
            product['publication_id'] = state['publication_id']
            product['reference_publication_id'] = ref
            offset = state['offset']
        reader = bind_daily_product_reader(resolved['path'], product)
        result = reader(resolved['symbol'], start_date=start, end_date=end,
                        limit=(date.fromisoformat(end)-date.fromisoformat(start)).days+1)
        data = result['data']
        records = data['records']
        page = records[offset:offset+limit]
        next_cursor = None
        if offset + len(page) < len(records):
            state = dict(product_id=product['product_id'], symbol=resolved['symbol'], start=start, end=end,
                publication_id=product['publication_id'], reference_publication_id=product['reference_publication_id'],
                offset=offset+len(page))
            token = base64.urlsafe_b64encode(json.dumps(state, separators=(',', ':')).encode()).decode()
            next_cursor = 'source:qdc/local|token:' + token
        data.update(records=page, row_count=len(records), returned_count=len(page),
                    next_cursor=next_cursor, truncated=next_cursor is not None)
        if cursor and not page:
            result['ok'], result['error'] = True, None
        return result
    except (ValueError, TypeError, KeyError, OSError, sqlite3.Error) as exc:
        return _blocked(str(exc))
