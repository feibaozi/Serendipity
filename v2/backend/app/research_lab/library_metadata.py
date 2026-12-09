"""Searchable, versioned metadata catalogue backed by the registered local QDC source."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3

from .planning import canonical, seal

APP_ROOT = Path(__file__).resolve().parents[4]
INDEX_PATH = APP_ROOT / 'data/research_lab/qdc_catalogue.sqlite'
# The application index includes searchable aliases independent of the QDC source version.
INDEX_FORMAT_VERSION = 1
DEFAULT_SOURCE_ROOT = Path('D:/数据/QDCData')
MAX_DICTIONARY_BYTES = 8 * 1024**2
MAX_SKU_BYTES = 8 * 1024**2
MAX_FIELDS_PER_TABLE = 512
MAX_PARTITIONS_PER_TABLE = 10000
SEARCH_LIMIT = 20
_SAFE_TEXT = re.compile(r'^[^\x00-\x1f\x7f]{1,2000}$')
_SHA256 = re.compile(r'^[0-9a-f]{64}$')


def _safe_text(value):
    if not isinstance(value, str) or not value.strip() or not _SAFE_TEXT.fullmatch(value):
        return None
    try:
        from .team_alignment import IntentOpinion
        return IntentOpinion.intent_value(value.strip())
    except ValueError:
        return None


def _safe_key(value):
    return (isinstance(value, str) and len(value) <= 128 and value not in ('', '.', '..')
            and '/' not in value and '\\' not in value and _safe_text(value) == value)


def _safe_field(value):
    return isinstance(value, str) and len(value) <= 200 and _safe_text(value) == value


def _aliases(value):
    if isinstance(value,str):
        value=[value]
    if not isinstance(value,list) or len(value)>32:
        return []
    return sorted(set(text for raw in value if (text:=_safe_text(raw)) is not None))


def _source_root(source_root=None):
    if source_root is None:
        source_root = os.environ.get('SERENDIPITY_QDC_ROOT') or DEFAULT_SOURCE_ROOT
    root = Path(source_root)
    if root.is_symlink() or not root.is_dir():
        raise FileNotFoundError('registered local library unavailable')
    resolved = root.resolve(strict=True)
    marker = resolved / '.qdc' / 'marker.json'
    dictionary = resolved / '数据字典.json'
    if any(path.is_symlink() or not path.is_file() for path in (marker, dictionary)):
        raise ValueError('registered local library metadata unavailable')
    return resolved


def _read_json(path, limit):
    if path.stat().st_size > limit:
        raise ValueError('library metadata exceeds its bounded size')
    return path.read_bytes()


def _date(value):
    if not isinstance(value, str):
        return None
    try:
        import datetime
        parsed = datetime.date.fromisoformat(value)
        return value if parsed.isoformat() == value else None
    except ValueError:
        return None


def _partition_list(root, folder, sku_path):
    raw = _read_json(sku_path, MAX_SKU_BYTES)
    sku = json.loads(raw.decode('utf-8-sig'))
    if sku.get('sku') != folder or not isinstance(sku.get('parts'), dict):
        raise ValueError('library partition manifest identity changed')
    partitions = []
    for name, entry in sorted(sku['parts'].items()):
        relative = PurePosixPath(name) if isinstance(name, str) else None
        if (relative is None or relative.is_absolute() or not relative.parts
                or any(part in ('', '.', '..') for part in relative.parts)
                or '\\' in name or not isinstance(entry, dict)
                or not _SHA256.fullmatch(str(entry.get('sha256', '')))
                or type(entry.get('bytes')) is not int or entry['bytes'] <= 0):
            raise ValueError('unsafe library partition manifest entry')
        path = root.joinpath(folder, *relative.parts)
        if (path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root)
                or path.stat().st_size != entry['bytes']):
            raise ValueError('library partition missing or size differs from manifest')
        partitions.append(dict(partition=name, sha256=entry['sha256'], bytes=entry['bytes'],
            date_min=_date(entry.get('date_min')), date_max=_date(entry.get('date_max')),
            date_range_known=_date(entry.get('date_min')) is not None and _date(entry.get('date_max')) is not None,
            updated_at=_safe_text(sku.get('updated_at'))))
    if len(partitions) > MAX_PARTITIONS_PER_TABLE:
        raise ValueError('library partition count exceeds its bounded size')
    return raw, sku, partitions


def _root_marker(root):
    marker_path = root / '.qdc' / 'marker.json'
    marker_raw = _read_json(marker_path, 32 * 1024)
    marker = json.loads(marker_raw.decode('utf-8-sig'))
    if not isinstance(marker.get('root_id'), str) or marker.get('format') != 'parquet':
        raise ValueError('unsupported local library root marker')
    return marker


def _build_catalogue(source_root=None):
    root = _source_root(source_root)
    marker = _root_marker(root)
    dictionary_path = root / '数据字典.json'
    dictionary_raw = _read_json(dictionary_path, MAX_DICTIONARY_BYTES)
    dictionary = json.loads(dictionary_raw.decode('utf-8-sig'))
    datasets = dictionary.get('数据集')
    if not isinstance(datasets, list):
        raise ValueError('local library dictionary schema unavailable')

    items, sku_hashes = [], {}
    seen = set()
    for dataset in datasets:
        folder = dataset.get('文件夹') if isinstance(dataset, dict) else None
        if not _safe_key(folder) or folder in seen:
            raise ValueError('unsafe or duplicate library dataset identity')
        seen.add(folder)
        dataset_dir = root / folder
        sku_path = dataset_dir / '.sku.json'
        if dataset_dir.is_symlink() or not dataset_dir.is_dir() or sku_path.is_symlink() or not sku_path.is_file():
            raise ValueError('library dataset manifest unavailable')
        sku_raw, sku, partitions = _partition_list(root, folder, sku_path)
        sku_hashes[folder] = hashlib.sha256(sku_raw).hexdigest()
        if sku.get('sku') != folder:
            raise ValueError('library dataset manifest identity changed')
        for table in dataset.get('表', []):
            subfolder = table.get('子文件夹')
            if not _safe_key(subfolder):
                raise ValueError('unsafe library table identity')
            logical_key = folder if subfolder == 'full' else f'{folder}/{subfolder}'
            if logical_key in {item['logical_key'] for item in items}:
                raise ValueError('duplicate library logical table')
            fields = []
            raw_fields = table.get('字段', [])
            if not isinstance(raw_fields, list) or len(raw_fields) > MAX_FIELDS_PER_TABLE:
                raise ValueError('library field list exceeds its bounded size')
            for field in raw_fields:
                name = field.get('字段') if isinstance(field, dict) else None
                if not _safe_field(name):
                    raise ValueError('unsafe library field name')
                fields.append(dict(name=name, declared_type=_safe_text(field.get('类型')),
                    aliases=_aliases(field.get('别名')),
                    description=_safe_text(field.get('说明')),
                    description_redacted=bool(field.get('说明')) and _safe_text(field.get('说明')) is None))
            group = _safe_text(dataset.get('分组'))
            frequency = _safe_text(dataset.get('周期'))
            label = _safe_text(dataset.get('中文名'))
            series = _safe_text(dataset.get('系列'))
            description = _safe_text(dataset.get('描述'))
            aliases = _aliases(dataset.get('别名'))
            table_partitions = [part for part in partitions
                if part['partition'] == subfolder or part['partition'].startswith(subfolder + '/')]
            known_ranges = [p for p in table_partitions if p['date_range_known']]
            missing_ranges = len(table_partitions) - len(known_ranges)
            coverage = dict(state='manifest_missing' if not table_partitions else
                'manifest_partial' if missing_ranges else 'manifest_declared',
                date_min=min((p['date_min'] for p in known_ranges), default=None),
                date_max=max((p['date_max'] for p in known_ranges), default=None),
                partitions=len(table_partitions), partitions_without_date_range=missing_ranges)
            searchable = ' '.join(x for x in [folder, logical_key, label, group, frequency, series, description,*aliases]
                if x) + ' ' + ' '.join(x for field in fields for x in
                    (field['name'], field['declared_type'] or '', field['description'] or '',*field['aliases']))
            items.append(dict(logical_key=logical_key, dataset_folder=folder, candidate_id=None,
                dataset_label=label, table_label=_safe_text(table.get('中文')) or label,
                group=group, series=series, frequency=frequency, aliases=aliases,
                update_frequency=_safe_text(dataset.get('更新频率')),
                grain=frequency, object_type=None, description=description,
                fields=fields, partitions=table_partitions, coverage=coverage,
                dataset_schema_version=str(sku.get('lib_epoch')) if sku.get('lib_epoch') is not None else None,
                manifest_updated_at=_safe_text(sku.get('updated_at')),
                registered=False, coverage_observed=False, _search=searchable))

    dictionary_hash = hashlib.sha256(dictionary_raw).hexdigest()
    version = seal(dict(root_id=marker['root_id'], format=marker['format'],
        dictionary_sha256=dictionary_hash, sku_hashes=sku_hashes))
    source = dict(source_id='qdc.local', root_id_hash=seal(marker['root_id']), format=marker['format'],
        version=version, dictionary_sha256=dictionary_hash,
        sku_hashes=sku_hashes)
    for item in items:
        item['candidate_id'] = 'library_' + seal([version, item['logical_key']])
    return source, items


def _index_path(index_root=None):
    if index_root is not None:
        root = Path(index_root)
    else:
        root = INDEX_PATH.parent
    if root.is_symlink():
        raise ValueError('library index outside application storage')
    root.mkdir(parents=True, exist_ok=True)
    path = root if root.suffix == '.sqlite' else root / 'qdc_catalogue.sqlite'
    if path.is_symlink():
        raise ValueError('library index outside application storage')
    return path


def _refresh(source_root=None, index_root=None):
    source, items = _build_catalogue(source_root)
    path = _index_path(index_root)
    with closing(sqlite3.connect(path, timeout=20)) as db, db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TABLE IF NOT EXISTS catalogue_state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version TEXT NOT NULL, source_json TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS catalogue_items (candidate_id TEXT PRIMARY KEY, logical_key TEXT NOT NULL UNIQUE, item_json TEXT NOT NULL)')
        db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS catalogue_fts USING fts5(candidate_id UNINDEXED, searchable)')
        row = db.execute('SELECT version FROM catalogue_state WHERE singleton=1').fetchone()
        index_format = db.execute('PRAGMA user_version').fetchone()[0]
        if row is None or row[0] != source['version'] or index_format != INDEX_FORMAT_VERSION:
            db.execute('DELETE FROM catalogue_items')
            db.execute('DELETE FROM catalogue_fts')
            for item in items:
                safe_item = {key: value for key, value in item.items() if key != '_search'}
                db.execute('INSERT INTO catalogue_items VALUES (?,?,?)',
                    (item['candidate_id'], item['logical_key'], canonical(safe_item)))
                db.execute('INSERT INTO catalogue_fts(candidate_id,searchable) VALUES (?,?)',
                    (item['candidate_id'], item['_search']))
            db.execute('INSERT OR REPLACE INTO catalogue_state VALUES (1,?,?)',
                (source['version'], canonical(source)))
            db.execute(f'PRAGMA user_version={INDEX_FORMAT_VERSION}')
        records = db.execute('SELECT candidate_id,item_json FROM catalogue_items ORDER BY logical_key').fetchall()
    return path, source, {candidate: json.loads(raw) for candidate, raw in records}


def _search_terms(query):
    if query is None or not query.strip():
        return []
    if len(query) > 160 or _safe_text(query) is None:
        raise ValueError('library search query exceeds its bounded text scope')
    terms = [term for term in re.findall(r'[\w\u3400-\u9fff.-]+', query, re.UNICODE) if term]
    if not terms:
        raise ValueError('library search query contains no searchable terms')
    return terms[:8]


def discover(candidate_id=None, *, query=None, group=None, frequency=None, series=None, update_frequency=None,
             coverage_start=None, coverage_end=None, limit=10, offset=0, source_root=None, index_root=None):
    if type(limit) is not int or not 1 <= limit <= SEARCH_LIMIT or type(offset) is not int or not 0 <= offset <= 10000:
        raise ValueError('library catalogue page is outside its bounded range')
    filters=(query,group,frequency,series,update_frequency,coverage_start,coverage_end)
    if candidate_id is not None and any(value is not None for value in filters):
        raise ValueError('candidate detail cannot be combined with catalogue search')
    start = _date(coverage_start) if coverage_start is not None else None
    end = _date(coverage_end) if coverage_end is not None else None
    if (coverage_start is not None and start is None) or (coverage_end is not None and end is None) or (start and end and start > end):
        raise ValueError('invalid library coverage date filter')
    path, source, records = _refresh(source_root, index_root)
    request = dict(candidate_id=candidate_id, query=query, group=group, frequency=frequency, series=series,
        update_frequency=update_frequency, coverage_start=coverage_start, coverage_end=coverage_end,
        limit=limit, offset=offset)
    version = source['version']
    if candidate_id is not None:
        item = records.get(candidate_id)
        if item is None:
            raise ValueError('current library candidate required')
        return dict(operation='library_metadata', status='available', source_id=source['source_id'],
            catalogue_version=version, metadata_sources=[dict(name='QDC dictionary and .sku manifests',
                sha256=seal([source['dictionary_sha256'], source['sku_hashes']]))], metadata_only=True,
            rows_read=0, observed_coverage_checked=False, qualification_performed=False,
            formal_execution_authorized=False, request=request, candidate_id=candidate_id, item=item)

    terms = _search_terms(query)
    with closing(sqlite3.connect(path, timeout=20)) as db:
        db.row_factory = sqlite3.Row
        sql = 'SELECT i.candidate_id,i.item_json FROM catalogue_items i'
        args = []
        if terms:
            sql += ' JOIN catalogue_fts f ON f.candidate_id=i.candidate_id'
        sql += ' WHERE 1=1'
        for term in terms:
            if re.search(r'[\u3400-\u9fff]', term):
                # The default FTS tokenizer treats adjacent Chinese characters as one token.
                sql += " AND (instr(f.searchable, ?) > 0 OR instr(json_extract(i.item_json,'$.table_label'), ?) > 0)"
                args.extend([term, term])
            else:
                sql += ' AND f.rowid IN (SELECT rowid FROM catalogue_fts WHERE catalogue_fts MATCH ?)'
                args.append('"' + term + '"')
        if group is not None:
            sql += " AND json_extract(i.item_json,'$.group')=?"
            args.append(group)
        if frequency is not None:
            sql += " AND json_extract(i.item_json,'$.frequency')=?"
            args.append(frequency)
        if series is not None:
            sql += " AND json_extract(i.item_json,'$.series')=?"
            args.append(series)
        if update_frequency is not None:
            sql += " AND json_extract(i.item_json,'$.update_frequency')=?"
            args.append(update_frequency)
        rows = db.execute(sql + ' ORDER BY i.logical_key', args).fetchall()
        groups = [row[0] for row in db.execute("SELECT DISTINCT json_extract(item_json,'$.group') FROM catalogue_items WHERE json_extract(item_json,'$.group') IS NOT NULL ORDER BY 1")]
        frequencies = [row[0] for row in db.execute("SELECT DISTINCT json_extract(item_json,'$.frequency') FROM catalogue_items WHERE json_extract(item_json,'$.frequency') IS NOT NULL ORDER BY 1")]
        series_facets = [row[0] for row in db.execute("SELECT DISTINCT json_extract(item_json,'$.series') FROM catalogue_items WHERE json_extract(item_json,'$.series') IS NOT NULL ORDER BY 1")]
        update_facets = [row[0] for row in db.execute("SELECT DISTINCT json_extract(item_json,'$.update_frequency') FROM catalogue_items WHERE json_extract(item_json,'$.update_frequency') IS NOT NULL ORDER BY 1")]
    all_rows = []
    for row in rows:
        item = json.loads(row['item_json'])
        if start is not None and item['coverage']['date_max'] is not None and _date(item['coverage']['date_max']) < start:
            continue
        if end is not None and item['coverage']['date_min'] is not None and _date(item['coverage']['date_min']) > end:
            continue
        all_rows.append(item)
    count=len(all_rows)
    summaries = []
    for item in all_rows[offset:offset+limit]:
        summaries.append({key: item[key] for key in ('candidate_id','logical_key','dataset_label','table_label',
            'group','series','frequency','update_frequency','grain','object_type','coverage','manifest_updated_at','registered')})
        summaries[-1]['field_count'] = len(item['fields'])
    return dict(operation='library_metadata', status='available', source_id=source['source_id'],
        catalogue_version=version, metadata_sources=[dict(name='QDC dictionary and .sku manifests',
            sha256=seal([source['dictionary_sha256'], source['sku_hashes']]))], metadata_only=True,
        rows_read=0, observed_coverage_checked=False, qualification_performed=False,
        formal_execution_authorized=False, request=request,
        items=summaries, page=dict(total=count, limit=limit, offset=offset, has_more=offset+len(summaries)<count,
                                  match_mode='all_terms'),
        facets=dict(group=groups, series=series_facets, frequency=frequencies, update_frequency=update_facets,
            grain=frequencies, object_type_state='unknown', coverage=dict(
                date_min=min((x['coverage']['date_min'] for x in all_rows if x['coverage']['date_min']),default=None),
                date_max=max((x['coverage']['date_max'] for x in all_rows if x['coverage']['date_max']),default=None),
                unknown=sum(x['coverage']['state']!='manifest_declared' for x in all_rows))), source_version=version)


def verify(result):
    request = result.get('request')
    if not isinstance(request, dict):
        raise ValueError('library metadata request unavailable')
    expected = discover(**request)
    if result != expected:
        raise ValueError('library metadata result changed')
