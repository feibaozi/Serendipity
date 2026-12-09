"""Scoped QDC main_order_flow publications; source files are opened read-only."""
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import pyarrow.dataset as ds

from .daily_import import _read_partition


SOURCE_FIELDS = {
    'main_net_amount': 'today_main_net_inflow',
    'main_net_ratio': 'today_main_net_inflow_ratio',
    'mega_net_amount': 'today_mega_order_net_inflow',
    'mega_net_ratio': 'today_mega_order_net_inflow_ratio',
    'large_net_amount': 'today_large_order_net_inflow',
    'large_net_ratio': 'today_large_order_net_inflow_ratio',
}
FIELDS = tuple(SOURCE_FIELDS)
DEFINITIONS = {
    'today_main_net_inflow': '主力净流入(万元)',
    'today_main_net_inflow_ratio': '主力净流入占比(%，1表示1%)',
    'today_mega_order_net_inflow': '超大单净流入(万元)',
    'today_mega_order_net_inflow_ratio': '超大单净流入占比(%，1表示1%)',
    'today_large_order_net_inflow': '大单净流入(万元)',
    'today_large_order_net_inflow_ratio': '大单净流入占比(%，1表示1%)',
}
UNITS = {field: ('yuan' if field.endswith('amount') else 'percent') for field in FIELDS}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS main_order_flow_contract(
 fingerprint TEXT PRIMARY KEY, definition TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS main_order_flow_publication(
 id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL,
 contract_id TEXT NOT NULL REFERENCES main_order_flow_contract(fingerprint), manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS main_order_flow_fact(
 publication_id INTEGER NOT NULL REFERENCES main_order_flow_publication(id),
 instrument_id TEXT NOT NULL, trade_day TEXT NOT NULL,
 main_net_amount REAL, main_net_ratio REAL, mega_net_amount REAL, mega_net_ratio REAL,
 large_net_amount REAL, large_net_ratio REAL,
 PRIMARY KEY(instrument_id,trade_day,publication_id));
'''


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def prepare_main_order_flow_import(source_root, symbols, start, end):
    """Select explicit Shanghai/Shenzhen A shares using dictionary-confirmed units."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or not symbols:
        raise ValueError('Require explicit securities and ordered dates')
    root = Path(source_root).resolve()
    files, missing = [], []

    def checked_path(relative):
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Main order flow source outside source root')
        return path

    dictionary = checked_path('数据字典.json')
    raw = dictionary.read_bytes()
    content = json.loads(raw)
    dataset = next(item for item in content['数据集'] if item['文件夹'] == 'cn_mainflow_1d')
    descriptions = {field['字段']: field['说明'] for table in dataset['表']
                    if table['子文件夹'] == 'full' for field in table['字段']}
    if any(descriptions.get(field) != text for field, text in DEFINITIONS.items()):
        raise ValueError('Main order flow dictionary definitions changed')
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
            raise ValueError('Main order flow contract only admits Shanghai/Shenzhen A shares')
        for alias in names:
            if alias in aliases and aliases[alias] != row['symbol']:
                raise ValueError('Ambiguous main_order_flow identity')
            aliases[alias] = row['symbol']
        listings[row['symbol']] = row['listing_date']
    unmatched = sorted(set(symbols) - aliases.keys())
    for row in identities:
        if row['symbol'] in listings:
            candidates = {item['symbol'] for item in identities if item['code6'] == row['code6']}
            if len(candidates) == 1:
                aliases[row['code6']] = row['symbol']
    predicate = (ds.field('symbol').isin(sorted(listings)) &
                 (ds.field('trade_date') >= start) & (ds.field('trade_date') <= end))
    records, matched = {}, 0
    month = first.replace(day=1)
    while month <= last and not unmatched:
        rows = read(f'cn_mainflow_1d/full/{month:%Y-%m}.parquet',
                    ['symbol', 'trade_date', *SOURCE_FIELDS.values()], predicate)
        for row in rows:
            day = date.fromisoformat(row['trade_date'])
            listed = listings[row['symbol']]
            if listed and day < listed:
                raise ValueError('Main order flow predates listed identity')
            values = tuple(None if row[source] is None else row[source] *
                           (10000 if field.endswith('amount') else 1)
                           for field, source in SOURCE_FIELDS.items())
            if any(value is not None and not math.isfinite(value) for value in values):
                raise ValueError('Nonfinite main_order_flow value')
            key = (row['symbol'], row['trade_date'])
            if key in records and records[key] != values:
                raise ValueError(f'Conflicting main_order_flow key without authoritative order: {key}')
            records[key] = values
            matched += 1
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for item in files:
        with checked_path(item['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
                raise ValueError('Main order flow source changed during selection')
    contract = dict(mapping_version='qdc-main_order_flow-v1', definitions=DEFINITIONS, units=UNITS,
                    metric='Main order net inflow = large + mega net inflow; not all-order net flow',
                    source_fields=SOURCE_FIELDS,
                    time_mode='current_revision_for_retrospective_use',
                    limitations=['Disclosure and effective timestamps are unknown; not historical as-of evidence.',
                                 'Missing source rows do not establish withdrawal or market coverage.',
                                 'No gross buy/sell, institution identity or intraday cumulative amount can be derived.'])
    manifest = dict(source_root=str(root), aliases=aliases, start=start, end=end, files=files,
                    missing_files=missing, unmatched_symbols=unmatched, matched_rows=matched, distinct_keys=len(records),
                    duplicate_rows=matched-len(records))
    return dict(contract=contract, manifest=manifest,
                records=[(symbol, day, *values) for (symbol, day), values in sorted(records.items())])


def publish_main_order_flow_import(path, prepared):
    """Append actual fact changes atomically; missing volumes cannot publish."""
    if prepared['manifest']['unmatched_symbols']:
        raise ValueError('Unmatched main order flow identities; admission stopped')
    if prepared['manifest']['missing_files']:
        raise ValueError('Missing main_order_flow partitions; narrow the scope explicitly')
    if not prepared['records']:
        raise ValueError('Empty main_order_flow selection')
    destination = Path(path).resolve()
    root = Path(prepared['manifest']['source_root']).resolve()
    if destination.is_relative_to(root):
        raise ValueError('Main order flow destination must be outside source root')
    fingerprint = hashlib.sha256(_encode(prepared).encode()).hexdigest()
    definition = _encode(prepared['contract'])
    contract_id = hashlib.sha256(definition.encode()).hexdigest()
    with sqlite3.connect(destination) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute('SELECT id FROM main_order_flow_publication WHERE fingerprint=?',
                                (fingerprint,)).fetchone()
        if previous:
            return dict(publication_id=previous[0], reused=True, changed_facts=0)
        conn.execute('INSERT OR IGNORE INTO main_order_flow_contract VALUES(?,?)', (contract_id, definition))
        publication = conn.execute(
            'INSERT INTO main_order_flow_publication(fingerprint,contract_id,manifest) VALUES(?,?,?)',
            (fingerprint, contract_id, _encode(prepared['manifest']))).lastrowid
        changed = 0
        for row in prepared['records']:
            old = conn.execute(
                f"SELECT instrument_id,trade_day,{','.join(FIELDS)} FROM main_order_flow_fact "
                'WHERE instrument_id=? AND trade_day=? ORDER BY publication_id DESC LIMIT 1',
                row[:2]).fetchone()
            if old != tuple(row):
                conn.execute('INSERT INTO main_order_flow_fact VALUES(?,?,?,?,?,?,?,?,?)', (publication, *row))
                changed += 1
    return dict(publication_id=publication, reused=False, changed_facts=changed)


def read_main_order_flow_day(path, publication_id, symbol, day):
    """Read one declared publication without contacting QDC or writing the database."""
    date.fromisoformat(day)
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        metadata = conn.execute(
            'SELECT p.manifest,c.definition FROM main_order_flow_publication p '
            'JOIN main_order_flow_contract c ON p.contract_id=c.fingerprint WHERE p.id=?',
            (publication_id,)).fetchone()
        if metadata is None:
            raise ValueError('Unknown main_order_flow publication')
        manifest, contract = map(json.loads, metadata)
        if symbol not in manifest['aliases'] or not manifest['start'] <= day <= manifest['end']:
            raise ValueError('Outside published main_order_flow scope')
        instrument = manifest['aliases'][symbol]
        row = conn.execute(
            f"SELECT publication_id,{','.join(FIELDS)} FROM main_order_flow_fact "
            'WHERE instrument_id=? AND trade_day=? AND publication_id<=? '
            'ORDER BY publication_id DESC LIMIT 1', (instrument, day, publication_id)).fetchone()
    return dict(instrument_id=instrument, day=day, publication_id=publication_id,
                fact_publication_id=row[0] if row else None,
                **dict(zip(FIELDS, row[1:] if row else [None]*len(FIELDS))),
                status='observed' if row else 'missing_observation',
                units=contract['units'], time_mode=contract['time_mode'],
                missing_files=manifest['missing_files'], limitations=contract['limitations'])
