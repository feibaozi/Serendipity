"""Published board facts with distinct directory, price and observed member sets."""
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3

import pyarrow.dataset as ds

from .daily_import import _read_partition

SCHEMA = '''
CREATE TABLE IF NOT EXISTS board_publication(id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS board_directory(publication_id INTEGER, system TEXT, board TEXT, day TEXT,
 name TEXT, classification TEXT, directory_pct REAL, PRIMARY KEY(system,board,day,publication_id));
CREATE TABLE IF NOT EXISTS board_price(publication_id INTEGER, system TEXT, board TEXT, day TEXT,
 close REAL, price_pct REAL, PRIMARY KEY(system,board,day,publication_id));
CREATE TABLE IF NOT EXISTS board_member_set(publication_id INTEGER, system TEXT, board TEXT, day TEXT,
 fingerprint TEXT, PRIMARY KEY(system,board,day,publication_id));
CREATE TABLE IF NOT EXISTS board_member(publication_id INTEGER, system TEXT, board TEXT, day TEXT,
 member TEXT, PRIMARY KEY(system,board,day,publication_id,member));
'''


def prepare_board_import(source_root, boards, start, end):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if not boards or first > last:
        raise ValueError('Explicit boards and an ordered date interval required')
    root = Path(source_root).resolve()
    predicate = ds.field('ts_code').isin(boards) & (ds.field('trade_date') >= first) & (ds.field('trade_date') <= last)
    collected, files, missing = {}, [], []
    columns = {'dc_index': ['ts_code', 'trade_date', 'name', 'idx_type', 'pct_change'],
               'dc_daily': ['ts_code', 'trade_date', 'close', 'pct_change'],
               'dc_member': ['ts_code', 'trade_date', 'con_code']}
    for kind, selected in columns.items():
        folder = root / 'cn_board' / kind / 'full'
        parts = sorted(p for p in folder.glob('*.parquet') if p.stem == 'all' or start[:7] <= p.stem <= end[:7])
        if not parts:
            missing.append(kind)
        rows = []
        for path in parts:
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                raise ValueError('Board partition outside source root')
            found, info = _read_partition(path, selected, predicate)
            files.append({'path': path.relative_to(root).as_posix(), **info})
            rows.extend(found)
        keys = {}
        for row in rows:
            row['trade_date'] = row['trade_date'].isoformat()
            key = (row['ts_code'], row['trade_date'], row.get('con_code'))
            if key in keys and keys[key] != row:
                raise ValueError(f'Conflicting {kind} key: {key}')
            keys[key] = row
        collected[kind] = list(keys.values())
    for item in files:
        with (root / item['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
                raise ValueError('Board source changed during selection')
    return {'data': collected, 'manifest': {'system': 'eastmoney', 'boards': sorted(set(boards)),
        'start': start, 'end': end, 'files': files, 'missing': missing,
        'limitations': ['Member rows are observed coverage; completeness and historical known time are not established.'],
        'pct_unit': 'percentage_points', 'ranking_field': 'dc_daily.pct_change'}}


def publish_board_import(path, prepared):
    fingerprint = hashlib.sha256(json.dumps(prepared, sort_keys=True).encode()).hexdigest()
    data = prepared['data']
    meta = {**prepared['manifest'], 'observed_member_days': sorted({
        (row['ts_code'], row['trade_date']) for row in data['dc_member']})}
    with sqlite3.connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        found = conn.execute('SELECT id FROM board_publication WHERE fingerprint=?', (fingerprint,)).fetchone()
        if found:
            return {'publication_id': found[0], 'reused': True}
        identity = conn.execute('INSERT INTO board_publication(fingerprint,manifest) VALUES(?,?)',
            (fingerprint, json.dumps(meta, sort_keys=True))).lastrowid
        for kind, table, fields in [
            ('dc_index', 'board_directory', ['name', 'idx_type', 'pct_change']),
            ('dc_daily', 'board_price', ['close', 'pct_change']),
        ]:
            for row in data[kind]:
                key = (meta['system'], row['ts_code'], row['trade_date'])
                values = tuple(row[field] for field in fields)
                old = conn.execute(
                    f'SELECT * FROM {table} WHERE system=? AND board=? AND day=? '
                    'ORDER BY publication_id DESC LIMIT 1', key,
                ).fetchone()
                if old is None or old[4:] != values:
                    placeholders = ','.join('?' for _ in range(4 + len(values)))
                    conn.execute(
                        f'INSERT INTO {table} VALUES({placeholders})',
                        (identity, *key, *values),
                    )
        sets = {}
        for row in data['dc_member']:
            key = (meta['system'], row['ts_code'], row['trade_date'])
            sets.setdefault(key, set()).add(row['con_code'])
        for key, members in sets.items():
            digest = hashlib.sha256(json.dumps(sorted(members)).encode()).hexdigest()
            old = conn.execute(
                'SELECT fingerprint FROM board_member_set WHERE system=? AND board=? '
                'AND day=? ORDER BY publication_id DESC LIMIT 1', key,
            ).fetchone()
            if old is None or old[0] != digest:
                conn.execute(
                    'INSERT INTO board_member_set VALUES(?,?,?,?,?)', (identity, *key, digest),
                )
                conn.executemany(
                    'INSERT INTO board_member VALUES(?,?,?,?,?)',
                    [(identity, *key, member) for member in sorted(members)],
                )
    return {'publication_id': identity, 'reused': False}


def read_board_day(path, publication_id, board, day):
    date.fromisoformat(day)
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with sqlite3.connect(uri, uri=True) as conn:
        conn.row_factory = sqlite3.Row
        found = conn.execute(
            'SELECT manifest FROM board_publication WHERE id=?',
            (publication_id,),
        ).fetchone()
        if found is None:
            raise ValueError('Unknown board publication')
        meta = json.loads(found[0])
        if board not in meta['boards'] or not meta['start'] <= day <= meta['end']:
            raise ValueError('Outside board selection')
        key = (meta['system'], board, day, publication_id)
        values = {}
        for label, table in [('directory', 'board_directory'), ('price', 'board_price')]:
            row = conn.execute(
                f'SELECT * FROM {table} WHERE system=? AND board=? AND day=? '
                'AND publication_id<=? ORDER BY publication_id DESC LIMIT 1', key,
            ).fetchone()
            values[label] = dict(row) if row else None
        member_set = conn.execute(
            'SELECT publication_id FROM board_member_set WHERE system=? AND board=? '
            'AND day=? AND publication_id<=? ORDER BY publication_id DESC LIMIT 1', key,
        ).fetchone()
        observed = [board, day] in meta['observed_member_days']
        members = []
        if member_set and observed:
            members = conn.execute(
                'SELECT member FROM board_member WHERE system=? AND board=? AND day=? '
                'AND publication_id=? ORDER BY member', (*key[:3], member_set[0]),
            ).fetchall()
    return dict(
        system=meta['system'], board=board, day=day, publication_id=publication_id,
        **values, members=[row[0] for row in members],
        member_status='observed_incomplete' if member_set and observed else 'unknown',
        limitations=meta['limitations'],
    )
