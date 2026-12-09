"""Read QDC daily partitions and prepare an explicit, reproducible publication."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.dataset as ds

from . import daily_store


def _read_partition(path: Path, columns: list[str], predicate=None) -> tuple[list[dict], dict]:
    before = path.stat()
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    dataset = ds.dataset(path, format='parquet')
    rows = dataset.to_table(columns=columns, filter=predicate).to_pylist()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f'Partition changed during read: {path.name}')
    # Rehash catches replacement with preserved filesystem timestamps.
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'Partition changed during read: {path.name}')
    return rows, {'sha256': digest, 'schema': str(dataset.schema), 'bytes': before.st_size}


def prepare_daily_import(source_root: str | Path, symbols: list[str], start: str, end: str,
                         *, volume_unit: str, amount_unit: str, unit_evidence: str) -> dict:
    """Select known securities using declared units, never infer units from values.

    Exact canonical symbols or six-digit code plus the explicit identity market
    (e.g. 600519.SH) are accepted. Identity evidence does not establish a
    complete historical universe or historical market availability.
    """
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if first > last or not symbols:
        raise ValueError('Require symbols and an ordered date interval')
    if volume_unit not in ('shares', 'lots') or amount_unit not in ('yuan', 'ten_thousand_yuan', 'unconfirmed'):
        raise ValueError('Explicit supported source units are required')
    if not unit_evidence.strip():
        raise ValueError('Unit evidence is required')
    root = Path(source_root).resolve()
    identity = root / 'cn_governance/listing_identity/full/all.parquet'
    identities, info = _read_partition(identity, ['symbol', 'code6', 'market', 'listing_date'])
    requested = set(symbols)
    mappings = {}
    listing_dates = {}
    for row in identities:
        canonical = row['symbol']
        for alias in (canonical, f"{row['code6']}.{row['market']}"):
            if alias in requested:
                if alias in mappings and mappings[alias] != canonical:
                    raise ValueError(f'Ambiguous identity: {alias}')
                mappings[alias] = canonical
                listing_dates[canonical] = row['listing_date']
    if requested - mappings.keys():
        raise ValueError(f'Unknown identities: {sorted(requested - mappings.keys())}')
    canonical_symbols = sorted(set(mappings.values()))
    # Consumers use canonical, exchange-qualified, or six-digit stock identifiers.
    # Bare codes are admitted only when the identity table resolves them uniquely.
    bare = {}
    for row in identities:
        bare.setdefault(row['code6'], set()).add(row['symbol'])
        if row['symbol'] in canonical_symbols:
            mappings[row['symbol']] = row['symbol']
            mappings[f"{row['code6']}.{row['market']}"] = row['symbol']
    for code, candidates in bare.items():
        if len(candidates) == 1 and next(iter(candidates)) in canonical_symbols:
            mappings[code] = next(iter(candidates))
    files = [{'path': identity.relative_to(root).as_posix(), **info}]
    zone = ZoneInfo('Asia/Shanghai')
    lower = int(datetime.combine(first, time(), zone).timestamp() * 1000)
    upper = int(datetime.combine(last + timedelta(days=1), time(), zone).timestamp() * 1000)
    predicate = ds.field('symbol').isin(canonical_symbols) & (ds.field('ts') >= lower) & (ds.field('ts') < upper)
    columns = ['symbol', 'ts', *daily_store.VALUES]
    selected = []
    missing_months = []
    month = first.replace(day=1)
    while month <= last:
        path = root / 'cn_daily_full/full' / f'{month:%Y-%m}.parquet'
        if path.exists():
            rows, info = _read_partition(path, columns, predicate)
            selected.extend(rows)
            files.append({'path': path.relative_to(root).as_posix(), **info})
        else:
            missing_months.append(f'{month:%Y-%m}')
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    records = []
    for row in selected:
        day = datetime.fromtimestamp(row['ts'] / 1000, zone).date()
        listed = listing_dates[row['symbol']]
        if listed and day < listed:
            raise ValueError(f"Daily value predates listed identity: {row['symbol']} {day}")
        record = {key: row[key] for key in daily_store.VALUES}
        if record['volume'] is not None:
            record['volume'] *= 100 if volume_unit == 'lots' else 1
        if amount_unit == 'unconfirmed':
            record['amount'] = None
        elif record['amount'] is not None:
            record['amount'] *= 10000 if amount_unit == 'ten_thousand_yuan' else 1
        records.append({'instrument_id': row['symbol'], 'trade_day': day.isoformat(), **record})
    # Store normalization rejects conflicting overlapping keys before publication.
    unique, duplicates = daily_store._normalize(records)
    for partition in files:
        with (root / partition['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != partition['sha256']:
                raise ValueError(f"Partition changed during selection: {partition['path']}")
    manifest = {'mapping_version': 'qdc-daily-v1', 'symbols': canonical_symbols,
                'aliases': mappings, 'start': start, 'end': end, 'files': files,
                'source_units': {'volume': volume_unit, 'amount': amount_unit},
                'unit_evidence': unit_evidence, 'timestamp': 'milliseconds, Asia/Shanghai',
                'matched_rows': len(records), 'distinct_keys': len(unique),
                'duplicate_rows': duplicates, 'missing_months': missing_months,
                'limitations': ['Historical universe completeness and market-known time are not established.']}
    if amount_unit == 'unconfirmed':
        manifest['limitations'].append('Source amount unit unconfirmed; normalized amount is null.')
    batch_key = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    return {'records': unique, 'manifest': manifest, 'batch_key': batch_key}


def publish_daily_import(store_path: str | Path, prepared: dict, *, reference_publications=None) -> dict:
    """Publish only a nonempty selection whose declared monthly range is present."""
    if prepared['manifest']['missing_months']:
        raise ValueError('Missing monthly partitions; narrow the publication range explicitly')
    return daily_store.import_daily(store_path, prepared['records'],
                                    batch_key=prepared['batch_key'],
                                    input_manifest=prepared['manifest'], reference_publications=reference_publications)
