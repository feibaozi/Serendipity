"""Scoped QDC valuation publications; source files are opened read-only."""
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import pyarrow.dataset as ds

from .daily_import import _read_partition


FIELDS = ('close', 'pe_ttm', 'pb', 'market_cap', 'circulating_market_cap')
DEFINITIONS = {
    'close': '当日收盘价；A股为元/股，B股按交易市场报价币种',
    'pe_ttm': '总市值÷归母净利润TTM（倍）',
    'pb': '总市值÷最新一期归母净资产（倍）',
    'market_cap': '总市值；A股单位元',
    'circulating_market_cap': '流通市值；A股单位元',
}
UNITS = dict(close='yuan/share', pe_ttm='multiple', pb='multiple',
             market_cap='yuan', circulating_market_cap='yuan')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS valuation_contract(
 fingerprint TEXT PRIMARY KEY, definition TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS valuation_publication(
 id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
 contract_id TEXT NOT NULL REFERENCES valuation_contract(fingerprint), manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS valuation_fact(
 publication_id INTEGER NOT NULL REFERENCES valuation_publication(id),
 instrument_id TEXT NOT NULL, trade_day TEXT NOT NULL,
 close REAL, pe_ttm REAL, pb REAL, market_cap REAL, circulating_market_cap REAL,
 PRIMARY KEY(instrument_id,trade_day,publication_id));
'''


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def prepare_valuation_import(source_root, symbols, start, end):
    """Select explicit Shanghai/Shenzhen A shares using dictionary-confirmed units."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or not symbols:
        raise ValueError('Require explicit securities and ordered dates')
    root = Path(source_root).resolve()
    files, missing = [], []

    def checked_path(relative):
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Valuation source outside source root')
        return path

    dictionary = checked_path('数据字典.json')
    raw = dictionary.read_bytes()
    content = json.loads(raw)
    dataset = next(item for item in content['数据集'] if item['文件夹'] == 'cn_valuation_1d')
    descriptions = {field['字段']: field['说明'] for table in dataset['表']
                    if table['子文件夹'] == 'full' for field in table['字段']}
    if any(descriptions.get(field) != text for field, text in DEFINITIONS.items()):
        raise ValueError('Valuation dictionary definitions changed')
    files.append(dict(path='数据字典.json', sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw)))

    def read(relative, columns, predicate=None):
        path = checked_path(relative)
        if not path.is_file():
            missing.append(relative)
            return []
        rows, info = _read_partition(path, columns, predicate)
        files.append(dict(path=relative, **info))
        return rows

    identities = read('cn_governance/listing_identity/full/all.parquet',
                      ['symbol', 'code6', 'market', 'listing_date'])
    aliases, listings = {}, {}
    for row in identities:
        names = (row['symbol'], f"{row['code6']}.{row['market']}")
        if not set(names).intersection(symbols):
            continue
        is_a = ((row['market'] == 'SH' and row['code6'].startswith('6')) or
                (row['market'] == 'SZ' and row['code6'].startswith(('0', '3'))))
        if not is_a:
            raise ValueError('Valuation contract only admits Shanghai/Shenzhen A shares')
        for alias in names:
            if alias in aliases and aliases[alias] != row['symbol']:
                raise ValueError('Ambiguous valuation identity')
            aliases[alias] = row['symbol']
        listings[row['symbol']] = row['listing_date']
    if set(symbols) - aliases.keys():
        raise ValueError('Unknown valuation identity')
    for row in identities:
        if row['symbol'] in listings:
            candidates = {item['symbol'] for item in identities if item['code6'] == row['code6']}
            if len(candidates) == 1:
                aliases[row['code6']] = row['symbol']
    predicate = (ds.field('symbol').isin(sorted(listings)) &
                 (ds.field('trade_date') >= start) & (ds.field('trade_date') <= end))
    records, matched = {}, 0
    month = first.replace(day=1)
    while month <= last:
        rows = read(f'cn_valuation_1d/full/{month:%Y-%m}.parquet',
                    ['symbol', 'trade_date', *FIELDS], predicate)
        for row in rows:
            day = date.fromisoformat(row['trade_date'])
            listed = listings[row['symbol']]
            if listed and day < listed:
                raise ValueError('Valuation predates listed identity')
            values = tuple(row[field] for field in FIELDS)
            if any(value is not None and not math.isfinite(value) for value in values):
                raise ValueError('Nonfinite valuation value')
            if any(row[field] is not None and row[field] < 0
                   for field in ('close', 'market_cap', 'circulating_market_cap')):
                raise ValueError('Negative valuation price or capitalization')
            key = (row['symbol'], row['trade_date'])
            if key in records and records[key] != values:
                raise ValueError(f'Conflicting valuation key without authoritative order: {key}')
            records[key] = values
            matched += 1
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for item in files:
        with checked_path(item['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
                raise ValueError('Valuation source changed during selection')
    contract = dict(mapping_version='qdc-valuation-v1', definitions=DEFINITIONS, units=UNITS,
                    time_mode='current_revision_for_retrospective_use',
                    limitations=['Disclosure and effective timestamps are unknown; not historical as-of evidence.',
                                 'Missing source rows do not establish withdrawal or market coverage.'])
    manifest = dict(source_root=str(root), aliases=aliases, start=start, end=end, files=files,
                    missing_files=missing, matched_rows=matched, distinct_keys=len(records),
                    duplicate_rows=matched-len(records))
    return dict(contract=contract, manifest=manifest,
                records=[(symbol, day, *values) for (symbol, day), values in sorted(records.items())])


def publish_valuation_import(path, prepared):
    """Append actual fact changes atomically; missing volumes cannot publish."""
    if prepared['manifest']['missing_files']:
        raise ValueError('Missing valuation partitions; narrow the scope explicitly')
    if not prepared['records']:
        raise ValueError('Empty valuation selection')
    destination = Path(path).resolve()
    root = Path(prepared['manifest']['source_root']).resolve()
    if destination.is_relative_to(root):
        raise ValueError('Valuation destination must be outside source root')
    fingerprint = hashlib.sha256(_encode(prepared).encode()).hexdigest()
    definition = _encode(prepared['contract'])
    contract_id = hashlib.sha256(definition.encode()).hexdigest()
    with sqlite3.connect(destination) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute('SELECT id FROM valuation_publication WHERE fingerprint=?',
                                (fingerprint,)).fetchone()
        if previous:
            return dict(publication_id=previous[0], reused=True, changed_facts=0)
        conn.execute('INSERT OR IGNORE INTO valuation_contract VALUES(?,?)', (contract_id, definition))
        publication = conn.execute(
            'INSERT INTO valuation_publication(fingerprint,contract_id,manifest) VALUES(?,?,?)',
            (fingerprint, contract_id, _encode(prepared['manifest']))).lastrowid
        changed = 0
        for row in prepared['records']:
            old = conn.execute(
                f"SELECT instrument_id,trade_day,{','.join(FIELDS)} FROM valuation_fact "
                'WHERE instrument_id=? AND trade_day=? ORDER BY publication_id DESC LIMIT 1',
                row[:2]).fetchone()
            if old != tuple(row):
                conn.execute('INSERT INTO valuation_fact VALUES(?,?,?,?,?,?,?,?)', (publication, *row))
                changed += 1
    return dict(publication_id=publication, reused=False, changed_facts=changed)


def read_valuation_day(path, publication_id, symbol, day):
    """Read one declared publication without contacting QDC or writing the database."""
    date.fromisoformat(day)
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        metadata = conn.execute(
            'SELECT p.manifest,c.definition FROM valuation_publication p '
            'JOIN valuation_contract c ON p.contract_id=c.fingerprint WHERE p.id=?',
            (publication_id,)).fetchone()
        if metadata is None:
            raise ValueError('Unknown valuation publication')
        manifest, contract = map(json.loads, metadata)
        if symbol not in manifest['aliases'] or not manifest['start'] <= day <= manifest['end']:
            raise ValueError('Outside published valuation scope')
        instrument = manifest['aliases'][symbol]
        row = conn.execute(
            f"SELECT publication_id,{','.join(FIELDS)} FROM valuation_fact "
            'WHERE instrument_id=? AND trade_day=? AND publication_id<=? '
            'ORDER BY publication_id DESC LIMIT 1', (instrument, day, publication_id)).fetchone()
    return dict(instrument_id=instrument, day=day, publication_id=publication_id,
                fact_publication_id=row[0] if row else None,
                **dict(zip(FIELDS, row[1:] if row else [None]*len(FIELDS))),
                status='observed' if row else 'missing_observation',
                units=contract['units'], time_mode=contract['time_mode'],
                missing_files=manifest['missing_files'], limitations=contract['limitations'])
