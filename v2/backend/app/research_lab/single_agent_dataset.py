"""Current logical inputs; metadata selection and reusable read-only copies."""
import json
import sqlite3
import shutil
import hashlib
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import catalogue_profile, library_metadata, library_qualification
from .execution import write_json
from .planning import seal
from app.db.connection import get_daily_facts_path, get_market_db_path

INPUT_COPY_BYTES = 512 * 1024**2

QDC_MARKET_DAILY_COLUMNS: dict[str, str] = {
    'open': 'open',
    'high': 'high',
    'low': 'low',
    'close': 'close',
    'volume_shares': 'volume_shares',
    'amount_yuan': 'amount_yuan',
    'volume': 'volume_shares',
    'amount': 'amount_yuan',
}
QDC_MARKET_DAILY_UNITS: dict[str, str] = {
    'open': 'source_value',
    'high': 'source_value',
    'low': 'source_value',
    'close': 'source_value',
    'volume_shares': 'shares',
    'amount_yuan': 'yuan',
}


def _active_qdc_market_store() -> Path | None:
    store = get_market_db_path(configured_only=True)
    if store is None or not store.is_file():
        return None
    try:
        with sqlite3.connect(store.resolve().as_uri() + '?mode=ro', uri=True) as conn:
            conn.execute('PRAGMA query_only = ON')
            row = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dataset_publication'"
            ).fetchone()
            return store.resolve() if row is not None else None
    except sqlite3.Error:
        return None


def _qdc_market_publication(store: Path, publication_id: int) -> dict:
    with sqlite3.connect(store.resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.execute('PRAGMA query_only = ON')
        row = conn.execute(
            'SELECT id, domain, batch_key, fingerprint, manifest_json, source_min_day, source_max_day, published_at '
            'FROM dataset_publication WHERE id=?',
            (publication_id,),
        ).fetchone()
        if row is None:
            raise ValueError('Published daily selection unavailable')
        agg = conn.execute(
            'SELECT MIN(source_min_day), MAX(source_max_day) '
            'FROM dataset_publication WHERE domain=? AND id<=?',
            (row[1], publication_id),
        ).fetchone()
    start_day = (agg[0] if agg and agg[0] else None) or row[5]
    end_day = (agg[1] if agg and agg[1] else None) or row[6]
    return dict(
        publication_id=int(row[0]),
        domain=str(row[1]),
        batch_key=str(row[2]),
        fingerprint=str(row[3]),
        platform_updated_at=str(row[7]),
        start=start_day,
        end=end_day,
        metadata=json.loads(row[4]),
    )


def _qdc_market_catalogue(store: Path, publication_id=None):
    if publication_id is not None:
        return dict(status='available', store_kind='qdc_market', publication=_qdc_market_publication(store, publication_id))
    with sqlite3.connect(store.resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.execute('PRAGMA query_only = ON')
        ptrs = conn.execute(
            'SELECT p.product_id, p.domain, p.purpose, p.definition_json, p.publication_id, p.pause_reason, p.enabled '
            'FROM product_pointer p '
            "WHERE p.domain='stock_daily' ORDER BY p.product_id"
        ).fetchall()
        ref_pub = conn.execute(
            "SELECT MAX(id), MAX(published_at), MAX(source_max_day) FROM dataset_publication WHERE domain='reference_events'"
        ).fetchone()
        a_share_count_row = conn.execute(
            'SELECT COUNT(*) FROM ('
            '  SELECT instrument_id, is_a_share, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn '
            '  FROM instrument_identity'
            ') WHERE rn = 1 AND is_a_share = 1'
        ).fetchone()
        sample_rows = conn.execute(
            'SELECT instrument_id FROM ('
            '  SELECT instrument_id, is_a_share, ROW_NUMBER() OVER (PARTITION BY instrument_id ORDER BY publication_id DESC) AS rn '
            '  FROM instrument_identity'
            ') WHERE rn = 1 AND is_a_share = 1 ORDER BY instrument_id LIMIT 10'
        ).fetchall()
        symbol_count = int(a_share_count_row[0]) if a_share_count_row else 0
        sample_symbols = [str(r[0]) for r in sample_rows]
        products = []
        for product_id, domain, purpose, _def_json, pub_id, pause_reason, enabled in ptrs:
            pub = _qdc_market_publication(store, int(pub_id))
            limitations = [
                '仅含已观测交易日行；停牌/休市不补行、缺失不填 0。',
                '默认导出原始未复权日线（amount_yuan 单位已实证为元，volume_shares 单位为股）。',
            ]
            if ref_pub and ref_pub[0] is not None:
                limitations.append(
                    f'reference_events 已同步至 publication_id={ref_pub[0]}（事实日至 {ref_pub[2]}）。'
                )
            products.append(
                dict(
                    product_id=str(product_id),
                    domain=str(domain),
                    purpose=str(purpose),
                    publication_id=int(pub_id),
                    pause_reason=pause_reason,
                    enabled=bool(enabled),
                    platform_updated_at=pub['platform_updated_at'],
                    symbols=sample_symbols,
                    symbol_count=symbol_count,
                    start=pub['start'],
                    end=pub['end'],
                    columns=dict(QDC_MARKET_DAILY_UNITS),
                    keys=['instrument_id', 'trade_day'],
                    store_kind='qdc_market',
                    limitations=limitations,
                )
            )
    return dict(
        status='available' if products else 'unavailable',
        store_kind='qdc_market',
        products=products,
        prepare_input=dict(
            product_id='choose a listed product_id (e.g. qdc.stock_daily)',
            symbol='choose a covered A-share symbol (e.g. 600519.XSHG)',
            start='YYYY-MM-DD within scope',
            end='YYYY-MM-DD within scope',
            columns=['open', 'high', 'low', 'close', 'volume_shares', 'amount_yuan'],
        ),
        detail='Explicit publication_id selects a fixed publication from qdc_market.sqlite',
    )


def _qdc_published_entry(store: Path, raw) -> dict:
    from app.platform_data.query_facade import resolve_instrument

    spec = PublishedSelection.model_validate(raw)
    if (date.fromisoformat(spec.start).isoformat() != spec.start
            or date.fromisoformat(spec.end).isoformat() != spec.end or spec.start > spec.end):
        raise ValueError('Use an ordered ISO interval')
    if len(set(spec.columns)) != len(spec.columns) or set(spec.columns) - set(QDC_MARKET_DAILY_COLUMNS):
        raise ValueError('Select unique published daily columns')
    product_id = spec.product_id
    if product_id is not None:
        with sqlite3.connect(store.resolve().as_uri() + '?mode=ro', uri=True) as conn:
            conn.execute('PRAGMA query_only = ON')
            ptr = conn.execute(
                "SELECT publication_id, pause_reason, enabled FROM product_pointer WHERE product_id=? AND domain='stock_daily'",
                (product_id,),
            ).fetchone()
        if ptr is None:
            raise ValueError(f'Unknown published daily product: {product_id}')
        if int(ptr[2] or 0) == 0 or (ptr[1] and str(ptr[1]).strip()):
            raise ValueError(f'Published daily product is paused: {ptr[1] or product_id}')
        pub_id = int(ptr[0])
    else:
        pub_id = int(spec.publication_id)
    pub = _qdc_market_publication(store, pub_id)
    if pub['domain'] != 'stock_daily':
        raise ValueError('Explicit publication_id must belong to stock_daily domain')
    if not pub['start'] or not pub['end'] or spec.start < pub['start'] or spec.end > pub['end']:
        raise ValueError('Selection outside published security/date scope')
    try:
        inst = resolve_instrument(spec.symbol, store_path=store)
    except ValueError as exc:
        raise ValueError('Selection outside published security/date scope') from exc
    canonical_symbol = str(inst['instrument_id'])
    columns = [dict(name=k, dtype='string', source_field=k) for k in ('instrument_id', 'trade_day')]
    columns += [
        dict(name=col, dtype='double', source_field=QDC_MARKET_DAILY_COLUMNS[col])
        for col in spec.columns
    ]
    selection = spec.model_dump(exclude={'product_id'})
    selection['publication_id'] = pub['publication_id']
    selection['symbol'] = canonical_symbol
    item = dict(
        publication_id=pub['publication_id'],
        domain=pub['domain'],
        fingerprint=pub['fingerprint'],
        platform_updated_at=pub['platform_updated_at'],
        start=pub['start'],
        end=pub['end'],
    )
    if product_id is not None:
        item['product_id'] = product_id
    return dict(
        kind='qdc_market_daily',
        store=str(store.resolve()),
        selection=selection,
        publication=item,
        columns=columns,
    )


def _materialize_qdc_market_daily(entry: dict, destination: Path) -> None:
    from app.platform_data.query_facade import get_stock_daily

    spec = entry['selection']
    rows = get_stock_daily(
        spec['symbol'],
        spec['start'],
        spec['end'],
        adj_mode='raw',
        store_path=entry['store'],
        publication_id=spec['publication_id'],
    )
    if not rows:
        raise ValueError('No daily observations in selected published interval')
    cols = list(spec['columns'])
    projection = [
        {
            'instrument_id': row['instrument_id'],
            'trade_day': row['trade_day'],
            **{col: row.get(QDC_MARKET_DAILY_COLUMNS[col]) for col in cols},
        }
        for row in rows
    ]
    schema = pa.schema(
        [
            pa.field('instrument_id', pa.string()),
            pa.field('trade_day', pa.string()),
            *[pa.field(col, pa.float64()) for col in cols],
        ]
    )
    pq.write_table(pa.Table.from_pylist(projection, schema=schema), destination)


class PublishedSelection(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    publication_id: int | None = Field(default=None, gt=0)
    product_id: str | None = Field(default=None, min_length=1)
    symbol: str = Field(min_length=1)
    start: str
    end: str
    columns: list[str] = Field(min_length=1)

    @model_validator(mode='after')
    def version_selector(self):
        if (self.publication_id is None) == (self.product_id is None):
            raise ValueError('Select one product_id or explicit publication_id')
        return self


def _published_metadata(publication_id, store=None):
    with sqlite3.connect(Path(store or get_daily_facts_path()).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        row = conn.execute('SELECT id,input_manifest,input_fingerprint FROM daily_publication WHERE id=?',
                           (publication_id,)).fetchone()
    if row is None:
        raise ValueError('Published daily selection unavailable')
    return dict(publication_id=row[0], metadata=json.loads(row[1]), fingerprint=row[2])


def published_daily_catalogue(publication_id=None):
    """List current product selections, or inspect an explicit fixed publication."""
    qdc_store = _active_qdc_market_store()
    if qdc_store is not None:
        return _qdc_market_catalogue(qdc_store, publication_id=publication_id)
    store = get_daily_facts_path()
    if not store.is_file():
        return dict(status='unavailable', products=[])
    if publication_id is not None:
        return dict(status='available', publication=_published_metadata(publication_id))
    with sqlite3.connect(store.as_uri() + '?mode=ro', uri=True) as conn:
        rows = conn.execute('SELECT product_id,purpose,definition,publication_id,pause_reason '
                            'FROM daily_product ORDER BY product_id').fetchall()
    products = []
    for product_id, purpose, encoded, number, pause_reason in rows:
        meta = json.loads(encoded)
        symbols = meta.get('symbols') or sorted(set(meta['aliases'].values()))
        units = dict(open='source_value', high='source_value', low='source_value', close='source_value',
                     volume='shares', amount='yuan')
        products.append(dict(product_id=product_id, purpose=purpose, publication_id=number, pause_reason=pause_reason,
            symbols=symbols[:10], symbol_count=len(symbols), start=meta['start'], end=meta['end'],
            columns=units, keys=['instrument_id', 'trade_day'], limitations=meta.get('limitations', [])))
    return dict(status='available', products=products,
        prepare_input=dict(product_id='choose a listed product_id', symbol='choose a covered symbol',
            start='YYYY-MM-DD within scope', end='YYYY-MM-DD within scope', columns=['standard value columns']),
        detail='Explicit publication_id selects a fixed publication')


def _published_entry(raw, products=None):
    qdc_store = _active_qdc_market_store()
    if qdc_store is not None:
        return _qdc_published_entry(qdc_store, raw)
    from app.platform_data.daily_store import VALUES
    spec = PublishedSelection.model_validate(raw)
    if (date.fromisoformat(spec.start).isoformat() != spec.start
            or date.fromisoformat(spec.end).isoformat() != spec.end or spec.start > spec.end):
        raise ValueError('Use an ordered ISO interval')
    if len(set(spec.columns)) != len(spec.columns) or set(spec.columns) - set(VALUES):
        raise ValueError('Select unique published daily columns')
    store = str(get_daily_facts_path())
    if spec.product_id is not None:
        from app.platform_data.daily_products import read_daily_product
        if products is None:
            products = {}
        if spec.product_id not in products:
            products[spec.product_id] = read_daily_product(store, spec.product_id)
        product = products[spec.product_id]
        item = _published_metadata(product['publication_id'], store)
        item['metadata'] = product['manifest']
        item['product_id'] = product['product_id']
    else:
        item = _published_metadata(spec.publication_id, store)
    meta = item['metadata']
    if ((spec.symbol not in meta['aliases'] and spec.symbol not in meta.get('symbols', []))
            or spec.start < meta['start'] or spec.end > meta['end']):
        raise ValueError('Selection outside published security/date scope')
    columns = [dict(name=k, dtype='string', source_field=k) for k in ('instrument_id','trade_day')]
    columns += [dict(name=k, dtype='double', source_field=k) for k in spec.columns]
    selection = spec.model_dump(exclude={'product_id'})
    selection['publication_id'] = item['publication_id']
    return dict(kind='published_daily', store=store, selection=selection, publication=item, columns=columns)


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class TimeTransform(Contract):
    unit: Literal['seconds', 'milliseconds', 'microseconds', 'nanoseconds']
    timezone: str

    @model_validator(mode='after')
    def valid_timezone(self):
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Use a valid IANA timezone') from None
        return self


class Selection(Contract):
    candidate_id: Annotated[str, Field(pattern=r'^library_[a-f0-9]{64}$')]
    symbol_field: str = Field(min_length=1)
    date_field: str = Field(min_length=1)
    symbols: list[str] | None = None
    start: str
    end: str
    columns: dict[str, str] = Field(min_length=1)
    timestamp_transform: TimeTransform | None = None

    @model_validator(mode='after')
    def window(self):
        if date.fromisoformat(self.end) < date.fromisoformat(self.start):
            raise ValueError('End date precedes start date')
        if any(not k or not v for k, v in self.columns.items()) or any(not v for v in (self.symbols or [])):
            raise ValueError('Selected names and symbols must be nonempty')
        if self.symbol_field == self.date_field:
            raise ValueError('Object and date keys must be distinct')
        if self.symbols is not None:
            self.symbols = sorted(set(self.symbols))
        return self


def _files(item, selection):
    root = library_metadata._source_root().resolve()
    result = []
    for part in item['partitions']:
        path = root / item['dataset_folder'] / part['partition']
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError('Source partition unavailable in authorized library')
        stat = path.stat()
        if stat.st_size != part['bytes']:
            raise ValueError('Source partition changed; refresh its manifest')
        result.append((path, dict(partition=part['partition'], size=stat.st_size, modified_ns=stat.st_mtime_ns)))
    if not result:
        raise ValueError('Source has no partitions')
    return result


def _mapping(selection):
    mapping = dict(sorted(selection.columns.items()))
    for source in (selection.symbol_field, selection.date_field):
        if source not in mapping.values():
            name = source
            while name in mapping:
                name = '_source_' + name
            mapping[name] = source
    return mapping


def _file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _frozen_files(entry):
    if not all(key in entry for key in ('source_root', 'dataset_folder', 'definition')):
        raise ValueError('Prepared input lacks a frozen source definition; prepare it again')
    root = Path(entry['source_root']).resolve()
    files = []
    for identity in entry['files']:
        if 'sha256' not in identity:
            raise ValueError('Prepared input lacks source fingerprints; prepare it again')
        path = root / entry['dataset_folder'] / identity['partition']
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError('Selected source partition unavailable')
        if _file_hash(path) != identity['sha256']:
            raise ValueError('Selected source content changed; prepare current inputs')
        files.append((path, identity))
    return files


def _columns(schema, selection):
    requested = set(_mapping(selection).values())
    if requested - set(schema.names):
        raise ValueError('Selected column absent from source schema')
    if selection.symbols is not None:
        catalogue_profile.symbol_values(schema, selection.symbol_field, selection.symbols)
    date_type = schema.field(selection.date_field).type
    if pa.types.is_integer(date_type) != (selection.timestamp_transform is not None):
        raise ValueError('Integer time requires unit/timezone; noninteger time cannot use epoch transform')
    if not (pa.types.is_integer(date_type) or pa.types.is_date(date_type) or pa.types.is_timestamp(date_type)
            or pa.types.is_string(date_type) or pa.types.is_large_string(date_type)):
        raise ValueError('Unsupported time column type')
    return [dict(name=name, dtype=str(schema.field(field).type), source_field=field)
            for name, field in _mapping(selection).items()]


def prepare(directory, inputs):
    if not isinstance(inputs, dict) or not inputs or any(not isinstance(k, str) or not k for k in inputs):
        raise ValueError('Use nonempty aliases for logical inputs')
    raw_inputs = {k: v for k, v in inputs.items() if not {'publication_id', 'product_id'} & v.keys()}
    source, items = library_metadata._build_catalogue() if raw_inputs else ({'version': None}, [])
    entries, schemas, products = {}, {}, {}
    for alias, raw in sorted(inputs.items()):
        if {'publication_id', 'product_id'} & raw.keys():
            entries[alias] = _published_entry(raw, products)
            schemas[alias] = entries[alias]['columns']
            continue
        spec = Selection.model_validate(raw)
        item = next((x for x in items if x['candidate_id'] == spec.candidate_id), None)
        if item is None:
            raise ValueError('Candidate changed; inspect current metadata')
        files = _files(item, spec)
        schema = pq.read_schema(files[0][0])
        columns = _columns(schema, spec)
        for path, _ in files[1:]:
            if _columns(pq.read_schema(path), spec) != columns:
                raise ValueError('Partition column types differ')
        schemas[alias] = columns
        for path, identity in files:
            before = path.stat()
            identity['sha256'] = _file_hash(path)
            if _columns(pq.read_schema(path), spec) != columns:
                raise ValueError('Source column definitions changed during preparation')
            after = path.stat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError('Source changed during preparation')
        requested = set(_mapping(spec).values())
        definition = [field for field in item.get('fields', []) if field.get('name') in requested]
        entries[alias] = dict(selection=spec.model_dump(mode='json'), files=[x[1] for x in files], columns=columns,
            source_root=str(library_metadata._source_root().resolve()), dataset_folder=item['dataset_folder'],
            logical_key=item.get('logical_key'), definition=dict(fields=definition,
                mapping=_mapping(spec), timestamp_transform=spec.model_dump(mode='json')['timestamp_transform']))
    body = dict(source_version=source['version'], inputs=entries)
    handle = seal(body)
    storage = Path(directory) / 'datasets'
    storage.mkdir(parents=True, exist_ok=True)
    write_json(storage / (handle + '.json'), body)
    return dict(status='prepared', dataset_handle=handle, schemas=schemas,
                coverage_status='metadata_prepared_not_observed', answer_computed=False)


def read(directory, handle):
    if not isinstance(handle, str) or len(handle) != 64 or any(c not in '0123456789abcdef' for c in handle):
        raise ValueError('Use a returned dataset handle')
    value = json.loads((Path(directory) / 'datasets' / (handle + '.json')).read_text(encoding='utf-8'))
    if seal(value) != handle:
        raise ValueError('Current dataset changed')
    return value


def _time_filter(schema, spec):
    field = ds.field(spec.date_field)
    kind = schema.field(spec.date_field).type
    first, last = date.fromisoformat(spec.start), date.fromisoformat(spec.end)
    if spec.timestamp_transform:
        return ((field >= library_qualification._epoch_boundary(first, spec.timestamp_transform))
                & (field < library_qualification._epoch_boundary(last + timedelta(days=1), spec.timestamp_transform)))
    if pa.types.is_timestamp(kind):
        tz = ZoneInfo(kind.tz) if kind.tz else None
        return ((field >= pa.scalar(datetime.combine(first, time.min, tzinfo=tz), type=kind))
                & (field < pa.scalar(datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz), type=kind)))
    if pa.types.is_string(kind) or pa.types.is_large_string(kind):
        return (field >= spec.start) & (field < (last + timedelta(days=1)).isoformat())
    return (field >= pa.scalar(first, type=kind)) & (field <= pa.scalar(last, type=kind))


def selection_filter(schema, spec):
    predicate = _time_filter(schema, spec)
    if spec.symbols is not None:
        predicate &= ds.field(spec.symbol_field).isin(
            catalogue_profile.symbol_values(schema, spec.symbol_field, spec.symbols))
    return predicate


def materialize(directory, handle, *, budget_bytes=INPUT_COPY_BYTES):
    value = read(directory, handle)
    if type(budget_bytes) is not int or budget_bytes <= 0:
        raise ValueError('Input copy requires a positive byte budget')
    parent = Path(directory) / 'datasets'
    target = parent / (handle + '-files')
    if target.exists():
        if target.is_symlink() or not target.resolve().is_relative_to(parent.resolve()):
            raise ValueError('Current input copy escaped this session')
        paths = list(target.rglob('*.parquet'))
        if any(p.is_symlink() or not p.resolve().is_relative_to(target.resolve()) for p in paths):
            raise ValueError('Current input copy contains an unsafe file')
        if sum(p.stat().st_size for p in paths) > budget_bytes:
            raise ValueError('Current input copy exceeds the byte budget')
        fingerprint_file = target / 'copy-manifest.json'
        if not fingerprint_file.is_file() or fingerprint_file.is_symlink():
            raise ValueError('Input copy lacks integrity evidence; original copy cannot be verified')
        expected = json.loads(fingerprint_file.read_text(encoding='utf-8'))
        actual = {p.relative_to(target).as_posix(): _file_hash(p) for p in paths}
        if expected != dict(dataset_handle=handle, files=actual):
            raise ValueError('Published input copy changed')
        return {alias: target / str(index) for index, alias in enumerate(value['inputs'])}
    current_files = {}
    for alias, entry in value['inputs'].items():
        if entry.get('kind') == 'qdc_market_daily':
            current = _qdc_market_publication(Path(entry['store']), entry['selection']['publication_id'])
            if current['fingerprint'] != entry['publication']['fingerprint']:
                raise ValueError('Published input definition changed')
        elif entry.get('kind') == 'published_daily':
            current = _published_metadata(entry['selection']['publication_id'], entry['store'])
            if (current['fingerprint'] != entry['publication']['fingerprint']
                    or ('product_id' not in entry['publication'] and current != entry['publication'])):
                raise ValueError('Published input definition changed')
        else:
            current_files[alias] = _frozen_files(entry)
    total_bytes = 0
    mapping = {}
    with tempfile.TemporaryDirectory(prefix='input-copy-', dir=parent) as temporary:
        stage = Path(temporary).resolve()
        if not stage.is_relative_to(parent.resolve()):
            raise ValueError('Input staging directory escaped this session')
        for index, (alias, entry) in enumerate(value['inputs'].items()):
            if entry.get('kind') == 'qdc_market_daily':
                folder = stage / str(index)
                folder.mkdir()
                destination = folder / 'input.parquet'
                _materialize_qdc_market_daily(entry, destination)
                total_bytes += destination.stat().st_size
                if total_bytes > budget_bytes:
                    raise ValueError('Input copy byte budget exceeded; no partial input published')
                mapping[alias] = target / str(index)
                continue
            if entry.get('kind') == 'published_daily':
                from app.platform_data.daily_snapshot import freeze_daily_snapshot
                spec = entry['selection']
                snapshot = freeze_daily_snapshot(entry['store'], spec['publication_id'],
                    symbol=spec['symbol'], start=spec['start'], end=spec['end'], columns=spec['columns'],
                    selection_manifest=entry['publication']['metadata'],
                    output_directory=parent / 'published-snapshots')
                folder = stage / str(index)
                folder.mkdir()
                shutil.copyfile(snapshot['path'], folder / 'input.parquet')
                total_bytes += (folder / 'input.parquet').stat().st_size
                if total_bytes > budget_bytes:
                    raise ValueError('Input copy byte budget exceeded; no partial input published')
                mapping[alias] = target / str(index)
                continue
            spec = Selection.model_validate(entry['selection'])
            files = current_files[alias]
            folder = stage / str(index)
            folder.mkdir()
            projection = _mapping(spec)
            for number, (path, identity) in enumerate(files):
                schema = pq.read_schema(path)
                if _columns(schema, spec) != entry['columns']:
                    raise ValueError('Source column types changed')
                scanner = ds.dataset(path, format='parquet').scanner(
                    columns=list(dict.fromkeys(projection.values())), filter=selection_filter(schema, spec),
                    batch_size=65536, use_threads=False)
                destination = folder / f'{number}.parquet'
                output_schema = pa.schema([pa.field(name, schema.field(field).type)
                                          for name, field in projection.items()])
                with pq.ParquetWriter(destination, output_schema) as writer:
                    for batch in scanner.to_batches():
                        if batch.nbytes > budget_bytes:
                            raise ValueError('Input copy byte budget exceeded; no partial input published')
                        projected = batch.select(list(projection.values())).rename_columns(list(projection))
                        writer.write_batch(projected)
                total_bytes += destination.stat().st_size
                if total_bytes > budget_bytes:
                    raise ValueError('Input copy byte budget exceeded; no partial input published')
                if _file_hash(path) != identity['sha256']:
                    raise ValueError('Selected source changed during execution')
            mapping[alias] = target / str(index)
        for files in current_files.values():
            for path, identity in files:
                if _file_hash(path) != identity['sha256']:
                    raise ValueError('Selected source changed before input publication')
        write_json(stage / 'copy-manifest.json', dict(dataset_handle=handle,
            files={p.relative_to(stage).as_posix(): _file_hash(p) for p in stage.rglob('*.parquet')}))
        stage.rename(target)
    return mapping
