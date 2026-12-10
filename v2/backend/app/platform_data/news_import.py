"""QDC news identity and revision intake over the existing news material store."""
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.dataset as ds
import pyarrow.parquet as pq

from .market_store import _read_partition

from app.data_history.news import normalize_news_record, write_normalized_news_records


EOD_RESEARCH_NOTICE = '仅日级/盘后研究口径，不用于盘中时序'
SHANGHAI_TZ = ZoneInfo('Asia/Shanghai')


SCHEMA = '''
CREATE TABLE IF NOT EXISTS qdc_news_import (
 fingerprint TEXT PRIMARY KEY, manifest_json TEXT NOT NULL, observed_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qdc_news_version (
 namespace TEXT NOT NULL, external_id TEXT NOT NULL, content_version TEXT NOT NULL,
 metadata_version TEXT NOT NULL, news_id TEXT NOT NULL, metadata_json TEXT NOT NULL,
 observed_at TEXT NOT NULL, input_fingerprint TEXT NOT NULL REFERENCES qdc_news_import(fingerprint),
 PRIMARY KEY(namespace,external_id,content_version,metadata_version));
CREATE INDEX IF NOT EXISTS qdc_news_version_material ON qdc_news_version(news_id,observed_at);
CREATE TABLE IF NOT EXISTS qdc_news_current (
 namespace TEXT NOT NULL, external_id TEXT NOT NULL, content_version TEXT NOT NULL,
 metadata_version TEXT NOT NULL, news_id TEXT NOT NULL,
 PRIMARY KEY(namespace,external_id));
CREATE TABLE IF NOT EXISTS qdc_news_pending (
 namespace TEXT NOT NULL, external_id TEXT NOT NULL, content_version TEXT NOT NULL,
 metadata_version TEXT NOT NULL, news_id TEXT NOT NULL, kind TEXT NOT NULL, acknowledged INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(namespace,external_id,content_version,metadata_version,kind));
'''


def initialize_news_intake(conn):
    """Create only intake metadata tables, after the existing news schema exists."""
    if conn.in_transaction:
        raise ValueError('Initialize intake before starting a transaction')
    conn.executescript(SCHEMA)


def _encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_encoded(value).encode()).hexdigest()


def prepare_news_import(source_root, external_ids):
    """Read an explicit identity selection from stable unified-news partitions."""
    if not external_ids or any(not isinstance(v, str) or not v.strip() for v in external_ids):
        raise ValueError('Select nonempty external news identities')
    root = Path(source_root).resolve()
    directory = root / 'imai_news/full'
    files = sorted(directory.glob('*.parquet'))
    if not files:
        raise ValueError('Unified news partitions unavailable')
    selected, manifests, duplicate_rows = {}, [], 0
    for path in files:
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('News partition outside read-only source root')
        columns = pq.read_schema(path).names
        required = {'news_id', 'title', 'body', 'publish_time', 'publish_precision'}
        if not required.issubset(columns):
            raise ValueError('Unified news schema missing required identity or precision fields')
        rows, identity = _read_partition(path, columns, ds.field('news_id').isin(external_ids))
        manifests.append({'path': path.relative_to(root).as_posix(), **identity})
        for row in rows:
            key = row['news_id']
            if key in selected:
                if selected[key] != row:
                    raise ValueError('Conflicting external identity across news partitions')
                duplicate_rows += 1
            selected[key] = row
    for file in manifests:
        with (root / file['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != file['sha256']:
                raise ValueError('News source changed during selection')
    return dict(records=[selected[k] for k in sorted(selected)], manifest=dict(
        dataset='imai_news/full', files=manifests, requested_ids=sorted(set(external_ids)),
        matched_ids=sorted(selected), missing_ids=sorted(set(external_ids)-selected.keys()),
        duplicate_rows=duplicate_rows, mapping_version='qdc-news-v1'))


def _prepare(record, namespace, observed_at, source_timezone):
    external = record.get('news_id')
    if not isinstance(external, str) or not external.strip():
        raise ValueError('QDC external news_id is required')
    title, body = record.get('title') or '', record.get('body') or ''
    if not title.strip() and not body.strip():
        raise ValueError('Material has neither title nor body')
    precision = record.get('publish_precision')
    raw_time = record.get('publish_time')
    published = None
    if precision == 'second' and raw_time:
        instant = datetime.fromisoformat(raw_time.replace('Z', '+00:00'))
        if instant.tzinfo is None and source_timezone:
            instant = instant.replace(tzinfo=ZoneInfo(source_timezone))
        if instant.tzinfo is not None:
            published = instant.isoformat()
    metadata = {key: record.get(key) for key in (
        'source', 'publish_time', 'publish_precision', 'available_date', 'available_time',
        'available_rule', 'is_repost', 'origin_news_id', 'rule_version', 'url')}
    metadata['source_timezone'] = source_timezone
    metadata['intraday_usable'] = published is not None
    metadata['body_completeness'] = 'unspecified'
    version = _digest({'title': title, 'body': body})
    row = normalize_news_record(dict(title=title, content=body,
        event_date=str(raw_time)[:10] if raw_time else None, source=record.get('source'),
        url=record.get('url')), source_id='qdc/'+namespace, fetched_at=observed_at)
    semantic_metadata = {key: value for key, value in metadata.items() if key != 'url'}
    row['news_id'] = _digest([namespace, external, version, semantic_metadata])
    row['source_article_id'] = _digest([namespace, external])
    row['published_at'] = published
    row['raw_json'] = _encoded(record)
    row['raw_hash'] = _digest(record)
    return external, version, _digest(metadata), metadata, row


def ingest_news(conn, records, *, namespace='imai_news/full', observed_at,
                source_timezone=None, historical_backfill=True, authoritative_replacement=False,
                input_manifest=None):
    """Commit material, identity versions and optional review work atomically.

    Replacement must be supported by the importer's source revision contract.
    Pending work is a local notification and does not authorize model requests.
    """
    if conn.in_transaction:
        raise ValueError('Intake owns one transaction on the supplied connection')
    observed = datetime.fromisoformat(observed_at.replace('Z', '+00:00'))
    if observed.tzinfo is None:
        raise ValueError('Platform observation time requires an explicit timezone')
    prepared = [_prepare(r, namespace, observed_at, source_timezone) for r in records]
    manifest = dict(source=input_manifest, namespace=namespace,
                    materials=[dict(external_id=r[0],content_version=r[1],metadata_version=r[2]) for r in prepared])
    fingerprint = _digest(manifest)
    seen = {}
    for external, content, meta, _, _ in prepared:
        if external in seen and seen[external] != (content, meta):
            raise ValueError('Conflicting versions for one external identity in a batch')
        seen[external] = (content, meta)
    result = dict(received=len(records), inserted=0, replaced=0, metadata_updated=0, reused=0)
    conn.execute('BEGIN IMMEDIATE')
    try:
        conn.execute('INSERT OR IGNORE INTO qdc_news_import VALUES(?,?,?)',
                     (fingerprint, _encoded(manifest), observed_at))
        for external, content, meta, metadata, row in prepared:
            previous = conn.execute('SELECT content_version,metadata_version,news_id FROM qdc_news_current '
                                    'WHERE namespace=? AND external_id=?', (namespace, external)).fetchone()
            if previous and previous[0] != content and not authoritative_replacement:
                raise ValueError('Content differs; authoritative source revision is required')
            active, expired = write_normalized_news_records(conn, [row])
            if expired or not active:
                raise ValueError('Existing expired material requires explicit lifecycle handling')
            conn.execute('INSERT OR IGNORE INTO qdc_news_version VALUES(?,?,?,?,?,?,?,?)',
                         (namespace, external, content, meta, row['news_id'], _encoded(metadata), observed_at, fingerprint))
            conn.execute('INSERT INTO qdc_news_current VALUES(?,?,?,?,?) '
                         'ON CONFLICT(namespace,external_id) DO UPDATE SET '
                         'content_version=excluded.content_version,metadata_version=excluded.metadata_version,news_id=excluded.news_id',
                         (namespace, external, content, meta, row['news_id']))
            if previous and previous[0] == content:
                if previous[1] == meta:
                    result['reused'] += 1
                else:
                    result['metadata_updated'] += 1
                    old_meta = json.loads(conn.execute('SELECT metadata_json FROM qdc_news_version '
                        'WHERE namespace=? AND external_id=? AND content_version=? AND metadata_version=?',
                        (namespace, external, previous[0], previous[1])).fetchone()[0])
                    semantic_change = {k: v for k, v in old_meta.items() if k != 'url'} != {
                        k: v for k, v in metadata.items() if k != 'url'}
                    if row['url']:
                        conn.execute('UPDATE news_policy_raw_v2 SET url=? WHERE news_id=?', (row['url'], row['news_id']))
                        conn.execute('UPDATE news_source_observation_v2 SET url=? WHERE news_id=? AND source_article_id=?',
                                     (row['url'], row['news_id'], row['source_article_id']))
                    if semantic_change and not historical_backfill:
                        conn.execute('INSERT OR IGNORE INTO qdc_news_pending(namespace,external_id,content_version,metadata_version,news_id,kind) '
                                     'VALUES(?,?,?,?,?,?)', (namespace, external, content, meta, row['news_id'], 'source_metadata_review'))
            else:
                result['replaced' if previous else 'inserted'] += 1
                if not historical_backfill:
                    kind = 'source_revision_review' if previous else 'new_material'
                    if row['published_at'] is None:
                        kind = 'material_time_review'
                    conn.execute('INSERT OR IGNORE INTO qdc_news_pending(namespace,external_id,content_version,metadata_version,news_id,kind) '
                                 'VALUES(?,?,?,?,?,?)', (namespace, external, content, meta, row['news_id'],
                                  kind))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return result


def ingest_prepared_news(conn, prepared, **kwargs):
    """Store source manifest and material intake in the same transaction."""
    if not prepared['records'] or prepared['manifest']['missing_ids']:
        raise ValueError('Explicit news selection is empty or missing identities')
    return ingest_news(conn, prepared['records'], input_manifest=prepared['manifest'], **kwargs)


def select_news_from_partitions(
    source_root,
    *,
    sources=None,
    exclude_reposts=True,
    start_date=None,
    end_date=None,
    external_ids=None,
    limit=None,
):
    """Filter unified imai_news/full/*.parquet strictly read-only by source, is_repost=False, and dates."""
    root = Path(source_root).resolve()
    directory = root / 'imai_news/full'
    files = sorted(directory.glob('*.parquet'))
    if not files:
        raise ValueError('Unified news partitions unavailable')
    if start_date is not None:
        date.fromisoformat(str(start_date))
    if end_date is not None:
        date.fromisoformat(str(end_date))
    allowed_sources = (
        {str(s).strip() for s in sources if str(s).strip()}
        if sources is not None
        else None
    )
    allowed_ids = (
        {str(v).strip() for v in external_ids if str(v).strip()}
        if external_ids is not None
        else None
    )
    selected, manifests, duplicate_rows, skipped_reposts = {}, [], 0, 0
    for path in files:
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('News partition outside read-only source root')
        columns = pq.read_schema(path).names
        required = {'news_id', 'title', 'body', 'publish_time', 'publish_precision'}
        if not required.issubset(columns):
            raise ValueError('Unified news schema missing required identity or precision fields')
        expr = None
        if allowed_ids is not None:
            expr = ds.field('news_id').isin(sorted(allowed_ids))
        if allowed_sources is not None and 'source' in columns:
            src_expr = ds.field('source').isin(sorted(allowed_sources))
            expr = src_expr if expr is None else (expr & src_expr)
        if exclude_reposts and 'is_repost' in columns:
            rep_expr = ds.field('is_repost') == False  # noqa: E712
            expr = rep_expr if expr is None else (expr & rep_expr)
        if start_date is not None and 'available_date' in columns:
            s_expr = ds.field('available_date') >= str(start_date)
            expr = s_expr if expr is None else (expr & s_expr)
        if end_date is not None and 'available_date' in columns:
            e_expr = ds.field('available_date') <= str(end_date)
            expr = e_expr if expr is None else (expr & e_expr)
        rows, identity = _read_partition(path, columns, expr)
        manifests.append({'path': path.relative_to(root).as_posix(), **identity})
        for row in rows:
            if exclude_reposts and row.get('is_repost') is True:
                skipped_reposts += 1
                continue
            if allowed_sources is not None and row.get('source') not in allowed_sources:
                continue
            avail_d = str(row.get('available_date') or '')[:10]
            if start_date is not None and (not avail_d or avail_d < str(start_date)):
                continue
            if end_date is not None and (not avail_d or avail_d > str(end_date)):
                continue
            key = row['news_id']
            if key in selected:
                if selected[key] != row:
                    raise ValueError('Conflicting external identity across news partitions')
                duplicate_rows += 1
            selected[key] = row
    for file in manifests:
        with (root / file['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != file['sha256']:
                raise ValueError('News source changed during selection')
    ordered_keys = sorted(selected)
    if limit is not None:
        ordered_keys = ordered_keys[: max(0, int(limit))]
    records = [selected[k] for k in ordered_keys]
    missing_ids = sorted(allowed_ids - selected.keys()) if allowed_ids is not None else []
    return dict(
        records=records,
        manifest=dict(
            dataset='imai_news/full',
            files=manifests,
            sources=sorted(allowed_sources) if allowed_sources is not None else None,
            exclude_reposts=bool(exclude_reposts),
            start_date=str(start_date) if start_date else None,
            end_date=str(end_date) if end_date else None,
            requested_ids=sorted(allowed_ids) if allowed_ids is not None else None,
            matched_ids=ordered_keys,
            missing_ids=missing_ids,
            duplicate_rows=duplicate_rows,
            skipped_reposts=skipped_reposts,
            mapping_version='qdc-news-v1',
        ),
    )


def news_qdc_time_metadata(conn, news_id):
    """Return declared QDC time/availability metadata for a retained news_id, or None if not QDC."""
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='qdc_news_version'").fetchone()
    if exists is None:
        return None
    found = conn.execute(
        'SELECT metadata_json FROM qdc_news_version WHERE news_id=? ORDER BY observed_at DESC,rowid DESC LIMIT 1',
        (news_id,),
    ).fetchone()
    if found is None:
        return None
    metadata = json.loads(found[0])
    intraday_usable = bool(metadata.get('intraday_usable'))
    avail_date = metadata.get('available_date')
    if isinstance(avail_date, str):
        avail_date = avail_date.strip()[:10]
        try:
            date.fromisoformat(avail_date)
        except ValueError:
            avail_date = None
    else:
        avail_date = None
    return {
        'intraday_usable': intraday_usable,
        'available_date': avail_date,
        'available_time': metadata.get('available_time'),
        'available_rule': metadata.get('available_rule'),
        'publish_precision': metadata.get('publish_precision'),
        'source_timezone': metadata.get('source_timezone'),
        'time_scope': 'intraday_exact' if intraday_usable else 'eod_research_only',
        'time_scope_notice': None if intraday_usable else EOD_RESEARCH_NOTICE,
    }


def news_available_at_cutoff(conn, news_id, cutoff, *, mode='intraday_strict', target_eod_date=None):
    """Apply declared QDC availability to this exact retained content identity.

    - mode='intraday_strict' (default): requires exact second-precision timezone-aware
      available_time <= cutoff; blocks day-level / unknown-timezone news with 0 LLM calls.
    - mode='eod_research': admits day-level / unknown-timezone QDC news when
      available_date <= target_eod_date (defaulting to cutoff's Asia/Shanghai date) while
      preserving intraday_usable=False.
    """
    if mode not in {'intraday_strict', 'eod_research'}:
        raise ValueError(f'Unsupported news availability mode: {mode}')
    meta = news_qdc_time_metadata(conn, news_id)
    if meta is None:
        return True, None
    if mode == 'eod_research':
        eod_date = str(target_eod_date).strip()[:10] if target_eod_date else cutoff.astimezone(SHANGHAI_TZ).date().isoformat()
        date.fromisoformat(eod_date)
        avail_date = meta.get('available_date')
        if not avail_date:
            return False, 'qdc_available_date_unknown'
        if avail_date > eod_date:
            return False, 'qdc_after_eod_date'
        return True, None
    # Strict intraday branch: never admit day-level or unknown-timezone QDC news
    if not meta.get('intraday_usable') or meta.get('publish_precision') != 'second':
        return False, 'qdc_available_time_unknown'
    raw = meta.get('available_time')
    if not isinstance(raw, str) or len(raw.strip()) < 19:
        return False, 'qdc_available_time_unknown'
    try:
        available = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if available.tzinfo is None:
            zone = meta.get('source_timezone')
            if not zone:
                return False, 'qdc_available_time_unknown'
            available = available.replace(tzinfo=ZoneInfo(zone))
    except (ValueError, TypeError):
        return False, 'qdc_available_time_unknown'
    if available > cutoff:
        return False, 'qdc_after_available_cutoff'
    return True, None
