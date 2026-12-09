"""Stable daily product selections over shared facts; no production activation by default."""
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3


def _market_identity(value):
    parts = str(value).strip().upper().split('.')
    markets = {'SH': 'XSHG', 'XSHG': 'XSHG', 'SZ': 'XSHE', 'XSHE': 'XSHE',
               'BJ': 'XBSE', 'XBSE': 'XBSE'}
    if len(parts) != 2:
        return None
    if parts[1] in markets and parts[0].isdigit():
        return parts[0], markets[parts[1]]
    if parts[0] in markets and parts[1].isdigit():
        return parts[1], markets[parts[0]]
    return None


def resolve_product_instrument(definition, symbol):
    """Use declared identities and explicit exchange names, never code-prefix guesses."""
    symbol = str(symbol).strip().upper()
    aliases = definition['aliases']
    instruments = set(aliases.values())
    if symbol in aliases:
        return aliases[symbol]
    if symbol in instruments:
        return symbol
    identity = _market_identity(symbol)
    bare = len(symbol) == 6 and symbol.isdigit()
    if identity is None and not bare:
        return None
    def matches_identity(value):
        found = _market_identity(value)
        return found is not None and (found[0] == symbol if bare else found == identity)
    matches = {instrument for alias, instrument in aliases.items() if matches_identity(alias)}
    matches.update(instrument for instrument in instruments if matches_identity(instrument))
    if len(matches) > 1:
        raise ValueError('ambiguous_daily_product_identity')
    return next(iter(matches)) if len(matches) == 1 else None


def _product(conn, product_id):
    found = conn.execute('SELECT * FROM daily_product WHERE product_id=?', (product_id,)).fetchone()
    if found is None:
        raise ValueError('Unknown product')
    result = dict(found)
    result['manifest'] = json.loads(result.pop('definition'))
    result['production_enabled'] = bool(result['production_enabled'])
    return result


def read_daily_product(path, product_id):
    """Resolve a product once per request, including its fixed reference binding."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        return _product(conn, product_id)


def create_daily_product(path, product_id, *, purpose, publication_id,
                         reference_path=None, reference_publication_id=None):
    """Derive the stable selection from an explicit initial publication."""
    from .daily_store import _connect
    if not isinstance(product_id, str) or not product_id.strip() or not isinstance(purpose, str) or not purpose.strip():
        raise ValueError('Product ID and purpose must be nonempty strings')
    if (reference_path is None) != (reference_publication_id is None):
        raise ValueError('Reference path and publication must be specified together')
    if reference_path is not None:
        reference_path = str(Path(reference_path).resolve())
        with closing(sqlite3.connect(Path(reference_path).as_uri() + '?mode=ro', uri=True)) as ref:
            if ref.execute('SELECT 1 FROM reference_publication WHERE id=?',
                           (reference_publication_id,)).fetchone() is None:
                raise ValueError('Unknown reference publication')
    with closing(_connect(path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        found = conn.execute('SELECT input_manifest FROM daily_publication WHERE id=?', (publication_id,)).fetchone()
        if found is None:
            raise ValueError('Unknown publication')
        manifest = json.loads(found[0])
        symbols, aliases = manifest.get('symbols'), manifest.get('aliases')
        start, end = manifest.get('start'), manifest.get('end')
        if (not isinstance(symbols, list) or not symbols or any(not isinstance(s, str) or not s for s in symbols)
                or not isinstance(aliases, dict) or not aliases
                or any(not isinstance(a, str) or not a or s not in symbols for a, s in aliases.items())
                or not isinstance(start, str) or not isinstance(end, str)
                or date.fromisoformat(start).isoformat() != start or date.fromisoformat(end).isoformat() != end
                or start > end):
            raise ValueError('Publication requires a valid daily product selection')
        if conn.execute('SELECT 1 FROM daily_product WHERE product_id=?', (product_id,)).fetchone():
            raise ValueError('Product already exists')
        definition = {key: manifest[key] for key in ('symbols', 'aliases', 'start', 'end', 'mapping_version', 'timestamp')
                      if key in manifest}
        definition['value_units'] = dict(open='source_value', high='source_value', low='source_value', close='source_value',
                                         volume='shares', amount='yuan')
        definition['limitations'] = ['Historical universe completeness and market-known time are not established.']
        conn.execute('INSERT INTO daily_product(product_id,purpose,definition,publication_id,reference_path,reference_publication_id) '
                     'VALUES(?,?,?,?,?,?)', (product_id, purpose, json.dumps(definition, sort_keys=True),
                                             publication_id, reference_path, reference_publication_id))
        return _product(conn, product_id)


def advance_daily_products(conn, publication_id, changed_keys):
    """Advance intersecting unpaused products inside the caller's fact transaction."""
    for product in conn.execute('SELECT product_id,definition FROM daily_product WHERE pause_reason IS NULL').fetchall():
        definition = json.loads(product['definition'])
        symbols = set(definition['symbols'])
        if any(row['instrument_id'] in symbols and definition['start'] <= row['trade_day'] <= definition['end']
               for row in changed_keys):
            conn.execute('UPDATE daily_product SET publication_id=? WHERE product_id=?',
                         (publication_id, product['product_id']))


def product_exchanges(definition):
    """Resolve only explicit market namespaces in the stable identity aliases."""
    names = {'XSHG': 'SSE', 'XSHE': 'SZSE'}
    result = {}
    identities = {**{s: s for s in definition['aliases'].values()}, **definition['aliases']}
    for alias, instrument in identities.items():
        identity = _market_identity(alias)
        exchange = names.get(identity[1]) if identity else None
        if exchange:
            if instrument in result and result[instrument] != exchange:
                raise ValueError('Conflicting product exchange namespaces')
            result[instrument] = exchange
    return result


def _latest_calendar_revision(product, upper=None):
    exchanges = sorted(set(product_exchanges(product['manifest']).values()))
    if not exchanges:
        return None
    with closing(sqlite3.connect(Path(product['reference_path']).resolve().as_uri() + '?mode=ro', uri=True)) as ref:
        return ref.execute('SELECT MAX(publication_id) FROM reference_calendar WHERE '
            f"exchange IN ({','.join('?' for _ in exchanges)}) AND trade_day BETWEEN ? AND ? "
            'AND publication_id>? AND publication_id<=?',
            (*exchanges, product['manifest']['start'], product['manifest']['end'],
             product['reference_publication_id'], upper if upper is not None else 9223372036854775807)).fetchone()[0]


def advance_reference_products(conn, reference_publications):
    """Bind committed immutable calendar inputs inside the daily transaction."""
    changed = 0
    for item in conn.execute('SELECT product_id FROM daily_product WHERE pause_reason IS NULL AND reference_path IS NOT NULL').fetchall():
        product = _product(conn, item['product_id'])
        upper = reference_publications.get(product['reference_path'])
        if upper is None:
            continue
        latest = _latest_calendar_revision(product, upper)
        if latest is not None:
            conn.execute('UPDATE daily_product SET reference_publication_id=? WHERE product_id=?', (latest, product['product_id']))
            changed += 1
    return changed


def set_daily_product_paused(path, product_id, reason):
    """Pause publication, or resume at the latest actual revision in this selection."""
    from .daily_store import _connect
    if reason is not None and (not isinstance(reason, str) or not reason.strip()):
        raise ValueError('Pause reason must be a nonempty string or None')
    with closing(_connect(path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        product = _product(conn, product_id)
        publication_id = product['publication_id']
        if reason is None:
            definition = product['manifest']
            latest = conn.execute('SELECT MAX(publication_id) FROM daily_revision WHERE '
                f"instrument_id IN ({','.join('?' for _ in definition['symbols'])}) AND trade_day BETWEEN ? AND ?",
                (*definition['symbols'], definition['start'], definition['end'])).fetchone()[0]
            publication_id = max(publication_id, latest or publication_id)
        reference_id = product['reference_publication_id']
        if reason is None and product['reference_path']:
            reference_id = _latest_calendar_revision(product) or reference_id
        conn.execute('UPDATE daily_product SET pause_reason=?,publication_id=?,reference_publication_id=? WHERE product_id=?',
                     (reason, publication_id, reference_id, product_id))
        return _product(conn, product_id)


def set_daily_product_production_enabled(path, product_id, enabled):
    """Set only the explicit routing switch; this is not a data reading permission."""
    from .daily_store import _connect
    if type(enabled) is not bool:
        raise ValueError('Production enabled must be boolean')
    with closing(_connect(path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        _product(conn, product_id)
        conn.execute('UPDATE daily_product SET production_enabled=? WHERE product_id=?', (enabled, product_id))
        return _product(conn, product_id)
