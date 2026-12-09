"""Scoped, immutable reference publications read from QDC without source writes."""
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from .daily_import import _read_partition


SCHEMA = '''
CREATE TABLE IF NOT EXISTS reference_publication(
 id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reference_shares(
 publication_id INTEGER NOT NULL REFERENCES reference_publication(id),
 instrument_id TEXT NOT NULL, trade_day TEXT NOT NULL, shares REAL,
 PRIMARY KEY(publication_id,instrument_id,trade_day));
CREATE TABLE IF NOT EXISTS reference_calendar(
 publication_id INTEGER NOT NULL REFERENCES reference_publication(id),
 exchange TEXT NOT NULL, trade_day TEXT NOT NULL, is_open INTEGER, confirmed INTEGER,
 PRIMARY KEY(publication_id,exchange,trade_day));
CREATE TABLE IF NOT EXISTS reference_factor(
 publication_id INTEGER NOT NULL REFERENCES reference_publication(id),
 instrument_id TEXT NOT NULL, effective_day TEXT NOT NULL, factor REAL,
 PRIMARY KEY(publication_id,instrument_id,effective_day));
CREATE TABLE IF NOT EXISTS reference_suspension(
 publication_id INTEGER NOT NULL REFERENCES reference_publication(id),
 instrument_id TEXT NOT NULL, start_day TEXT NOT NULL, resume_day TEXT, origin TEXT NOT NULL,
 PRIMARY KEY(publication_id,instrument_id,start_day,origin));
'''


def prepare_reference_import(source_root, symbols, start, end, *, components=None):
    components = set(('shares', 'calendar', 'factors', 'suspensions') if components is None else components)
    if not components or components - {'shares', 'calendar', 'factors', 'suspensions'}:
        raise ValueError('Require supported reference components')
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or not symbols:
        raise ValueError('Require explicit securities and ordered dates')
    root = Path(source_root).resolve()
    files, missing = [], []

    def read(relative, columns):
        family = {'cn_valuation_1d': 'shares', 'trade_calendar': 'calendar',
                  'cn_adj_factor': 'factors', 'cn_suspend': 'suspensions'}.get(relative.split('/')[0])
        if family is not None and family not in components:
            return []
        path = root / relative
        if not path.is_file():
            missing.append(relative)
            return []
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Reference file outside source root')
        rows, info = _read_partition(path, columns)
        files.append({'path': relative, **info})
        return rows

    identities = read('cn_governance/listing_identity/full/all.parquet',
                      ['symbol', 'code6', 'market'])
    aliases, exchanges = {}, {}
    exchange_names = {'SH': 'SSE', 'XSHG': 'SSE', 'SZ': 'SZSE', 'XSHE': 'SZSE'}
    for row in identities:
        for alias in (row['symbol'], f"{row['code6']}.{row['market']}"):
            if alias in symbols:
                if alias in aliases and aliases[alias] != row['symbol']:
                    raise ValueError('Ambiguous reference identity')
                if row['market'] not in exchange_names:
                    raise ValueError('Reference contract currently covers Shanghai and Shenzhen')
                aliases[alias] = row['symbol']
                exchanges[row['symbol']] = exchange_names[row['market']]
    if set(symbols) - aliases.keys():
        raise ValueError('Unknown reference identity')
    selected = set(aliases.values())
    source_codes = {f"{r['code6']}.{r['market']}": r['symbol'] for r in identities
                    if r['symbol'] in selected}
    shares, calendar, factors, suspensions, invalid_shares = [], [], [], [], []
    month = first.replace(day=1)
    while month <= last:
        for row in read(f'cn_valuation_1d/full/{month:%Y-%m}.parquet',
                        ['symbol', 'trade_date', 'circulating_shares']):
            if row['symbol'] in selected and start <= row['trade_date'] <= end:
                value = row['circulating_shares']
                if value is not None and (not math.isfinite(value) or value <= 0):
                    invalid_shares.append([row['symbol'], row['trade_date']])
                    value = None
                shares.append((row['symbol'], row['trade_date'], value))
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for row in read('trade_calendar/full/all.parquet', ['exchange', 'cal_date', 'is_open', 'confirmed']):
        if row['exchange'] in exchanges.values() and first <= row['cal_date'] <= last:
            if row['is_open'] not in (None, 0, 1) or row['confirmed'] not in (None, 0, 1):
                raise ValueError('Invalid reference calendar state')
            calendar.append((row['exchange'], row['cal_date'].isoformat(), row['is_open'], row['confirmed']))
    for row in read('cn_adj_factor/full/all.parquet', ['symbol', 'd', 'hfq_factor']):
        if row['symbol'] in selected and row['d'] <= last:
            value = row['hfq_factor']
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError('Invalid adjustment factor')
            factors.append((row['symbol'], row['d'].isoformat(), value))
    relevant_factors = []
    for instrument in selected:
        prior = [r for r in factors if r[0] == instrument and r[1] < start]
        predecessor = max((r[1] for r in prior), default=None)
        relevant_factors.extend(r for r in factors if r[0] == instrument and
                                (r[1] >= start or r[1] in ('1900-01-01', predecessor)))
    factors = relevant_factors
    for row in read('cn_suspend/full/all.parquet', ['ts_code', 'suspend_date', 'resume_date', 'source']):
        # Keep closed historical keys as well, so a corrected resume date can
        # replace an earlier open interval before testing the requested window.
        if row['ts_code'] in source_codes and row['suspend_date'] <= last:
            suspensions.append((source_codes[row['ts_code']], row['suspend_date'].isoformat(),
                row['resume_date'].isoformat() if row['resume_date'] else None, row['source'] or 'unknown'))
    data = dict(shares=shares, calendar=calendar, factors=factors, suspensions=suspensions)
    for name, rows in data.items():
        keys = {}
        for row in rows:
            key = (row[0], row[1], row[3]) if name == 'suspensions' else row[:2]
            if key in keys and keys[key] != row:
                raise ValueError(f'Conflicting reference key in {name}: {key}')
            keys[key] = row
        data[name] = sorted(keys.values(), key=lambda row: (row[0], row[1], str(row[-1])))
    for entry in files:
        with (root / entry['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != entry['sha256']:
                raise ValueError('Reference source changed during selection')
    manifest = dict(aliases=aliases, exchanges=exchanges, start=start, end=end, files=files,
        missing_files=missing, invalid_share_keys=invalid_shares,
        units={'shares': 'shares', 'factor': 'dimensionless'},
        time_mode='current_revision_for_retrospective_use',
        limitations=['Historical universe and market-known times not established.',
                     'No suspension record does not establish tradability.'])
    manifest['components'] = sorted(components)
    return dict(source_root=str(root), data=data, manifest=manifest)


def publish_reference_import(path, prepared):
    """Publish this scope atomically, appending only changed natural-key facts."""
    if Path(path).resolve().is_relative_to(Path(prepared['source_root']).resolve()):
        raise ValueError('Reference target must be outside source root')
    encoded = json.dumps(prepared, sort_keys=True, separators=(',', ':'), allow_nan=False)
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    with sqlite3.connect(path) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute('SELECT id FROM reference_publication WHERE fingerprint=?',
                                (fingerprint,)).fetchone()
        if previous:
            return dict(publication_id=previous[0], reused=True)
        cursor = conn.execute('INSERT INTO reference_publication(fingerprint,manifest) VALUES(?,?)',
                              (fingerprint, json.dumps(prepared['manifest'], sort_keys=True)))
        identity = cursor.lastrowid
        for name, table, columns, keys in [
                ('shares', 'reference_shares', ('instrument_id', 'trade_day', 'shares'), (0, 1)),
                ('calendar', 'reference_calendar', ('exchange', 'trade_day', 'is_open', 'confirmed'), (0, 1)),
                ('factors', 'reference_factor', ('instrument_id', 'effective_day', 'factor'), (0, 1)),
                ('suspensions', 'reference_suspension', ('instrument_id', 'start_day', 'resume_day', 'origin'), (0, 1, 3))]:
            for row in prepared['data'][name]:
                key_predicate = ' AND '.join(f'{columns[i]}=?' for i in keys)
                old = conn.execute(f"SELECT {','.join(columns)} FROM {table} WHERE {key_predicate} "
                    'ORDER BY publication_id DESC LIMIT 1', tuple(row[i] for i in keys)).fetchone()
                if old != tuple(row):
                    conn.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in range(len(columns)+1))})",
                                 (identity, *row))
    return dict(publication_id=identity, reused=False)


def read_reference_day(path, publication_id, symbol, day):
    date.fromisoformat(day)
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        found = conn.execute('SELECT manifest FROM reference_publication WHERE id=?', (publication_id,)).fetchone()
        if not found:
            raise ValueError('Unknown reference publication')
        manifest = json.loads(found[0])
        if symbol not in manifest['aliases'] or not manifest['start'] <= day <= manifest['end']:
            raise ValueError('Outside published reference scope')
        instrument = manifest['aliases'][symbol]
        shares = conn.execute('SELECT shares FROM reference_shares WHERE publication_id<=? AND instrument_id=? AND trade_day=? ORDER BY publication_id DESC LIMIT 1',
                              (publication_id, instrument, day)).fetchone()
        calendar = conn.execute('SELECT is_open,confirmed FROM reference_calendar WHERE publication_id<=? AND exchange=? AND trade_day=? ORDER BY publication_id DESC LIMIT 1',
                                (publication_id, manifest['exchanges'][instrument], day)).fetchone()
        factor = conn.execute('SELECT effective_day,factor FROM reference_factor WHERE publication_id<=? AND instrument_id=? AND effective_day<=? ORDER BY effective_day DESC,publication_id DESC LIMIT 1',
                              (publication_id, instrument, day)).fetchone()
        suspensions = conn.execute('SELECT r.start_day,r.resume_day,r.origin FROM reference_suspension r '
            'WHERE r.instrument_id=? AND r.start_day<=? AND (r.resume_day IS NULL OR r.resume_day>?) '
            'AND r.publication_id=(SELECT MAX(v.publication_id) FROM reference_suspension v '
            'WHERE v.instrument_id=r.instrument_id AND v.start_day=r.start_day AND v.origin=r.origin '
            'AND v.publication_id<=?)', (instrument, day, day, publication_id)).fetchall()
    return dict(instrument_id=instrument, day=day, publication_id=publication_id,
        circulating_shares=shares[0] if shares else None,
        calendar=dict(is_open=calendar[0], confirmed=bool(calendar[1])) if calendar else None,
        factor=dict(effective_day=factor[0], value=factor[1]) if factor else None,
        suspensions=[dict(start_day=r[0], resume_day=r[1], origin=r[2]) for r in suspensions],
        suspension_status='observed_suspended' if suspensions else 'no_matching_record',
        missing_files=manifest['missing_files'], time_mode=manifest['time_mode'])
