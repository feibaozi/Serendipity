"""Freeze a selected published daily dataset into an immutable local projection."""
from datetime import date
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from .daily_store import VALUES, read_daily


def freeze_daily_snapshot(store_path, publication_id, *, symbol, start, end, columns, output_directory,
                          selection_manifest=None):
    """Read one published scope and return its Parquet projection and provenance.

    This engineering function creates a read-only input artifact. Its result does
    not authorize a research calculation or expose it to a development container.
    """
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first.isoformat() != start or last.isoformat() != end or first > last:
        raise ValueError('Use an ordered ISO date interval')
    if not columns or len(set(columns)) != len(columns) or set(columns) - set(VALUES):
        raise ValueError('Select unique published daily value columns')
    store = Path(store_path).resolve()
    with sqlite3.connect(store.as_uri() + '?mode=ro', uri=True) as conn:
        found = conn.execute('SELECT input_manifest,input_fingerprint FROM daily_publication WHERE id=?',
                             (publication_id,)).fetchone()
    if found is None:
        raise ValueError('Unknown publication')
    source = json.loads(found[0]) if selection_manifest is None else selection_manifest
    instrument = source['aliases'].get(symbol)
    if instrument is None and symbol in source.get('symbols', []):
        instrument = symbol
    if instrument is None:
        raise ValueError('Security absent from published selection')
    if start < source['start'] or end > source['end']:
        raise ValueError('Requested dates exceed published selection')
    rows = read_daily(store, instrument_id=instrument, start=start, end=end,
                      publication_id=publication_id)
    if not rows:
        raise ValueError('No daily observations in selected published interval')
    projection = [{key: row[key] for key in ('instrument_id', 'trade_day', *columns)} for row in rows]
    units = {'open': 'source_value', 'high': 'source_value', 'low': 'source_value', 'close': 'source_value',
             'volume': 'shares', 'amount': 'yuan'}
    if not any(row['amount'] is not None for row in rows):
        units['amount'] = None
    body = dict(store=str(store), publication_id=publication_id,
                publication_fingerprint=found[1], source_manifest=source,
                instrument_id=instrument, start=start, end=end, columns=list(columns),
                units={key: units[key] for key in columns}, row_count=len(rows),
                content_fingerprint=hashlib.sha256(json.dumps(projection, sort_keys=True).encode()).hexdigest(),
                coverage='observed_rows_only', calculation_authorized=False)
    encoded = json.dumps(body, sort_keys=True, ensure_ascii=False, indent=2).encode()
    handle = hashlib.sha256(encoded).hexdigest()
    parent = Path(output_directory).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / handle

    def result(reused):
        if target.is_symlink() or any((target / name).is_symlink() for name in ('input.parquet', 'manifest.json')):
            raise ValueError('Snapshot files must remain inside their immutable directory')
        saved = json.loads((target / 'manifest.json').read_text(encoding='utf-8'))
        parquet = target / 'input.parquet'
        if saved['selection'] != body or hashlib.sha256(parquet.read_bytes()).hexdigest() != saved['parquet_sha256']:
            raise ValueError('Published snapshot content changed')
        return dict(status='ready', snapshot_handle=handle, path=parquet,
                    manifest_path=target / 'manifest.json', row_count=len(rows), reused=reused)

    if target.exists():
        return result(True)
    with tempfile.TemporaryDirectory(prefix='daily-snapshot-', dir=parent) as temporary:
        stage = Path(temporary) / 'completed'
        stage.mkdir()
        schema = pa.schema([pa.field('instrument_id', pa.string()), pa.field('trade_day', pa.string()),
                            *[pa.field(key, pa.float64()) for key in columns]])
        parquet = stage / 'input.parquet'
        pq.write_table(pa.Table.from_pylist(projection, schema=schema), parquet)
        (stage / 'manifest.json').write_text(json.dumps(dict(selection=body,
            parquet_sha256=hashlib.sha256(parquet.read_bytes()).hexdigest()),
            ensure_ascii=False, sort_keys=True, indent=2), encoding='utf-8')
        try:
            stage.rename(target)
        except OSError:
            if not target.exists():
                raise
            return result(True)
    return result(False)
