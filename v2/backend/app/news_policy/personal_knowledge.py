"""Explicit personal-library delivery of immutable source snapshots."""
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone


def source_version(news):
    fields = {key: news.get(key) or '' for key in ('title', 'source_id', 'published_at', 'content')}
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def configured_root():
    value = os.environ.get('SERENDIPITY_PERSONAL_VAULT_ROOT')
    return Path(value).absolute() if value else None


def _tools():
    project = str(Path(__file__).resolve().parents[4])
    if project not in sys.path:
        sys.path.insert(0, project)
    from scripts.obsidian_market.delivery import atomic_json, safe_path
    from scripts.obsidian_market.locking import zone_lock
    from scripts.obsidian_market.selection import publish_material as publish
    return atomic_json, safe_path, zone_lock, publish


def news_material(news_id, news, *, synthetic=False):
    if not (news.get('content') or '').strip():
        raise ValueError('full_text_required')
    instant = datetime.fromisoformat(news['published_at'])
    if instant.tzinfo is None:
        raise ValueError('source_timezone_required')
    return {'id': 'news_' + hashlib.sha256(news_id.encode()).hexdigest()[:24],
            'version': source_version(news), 'kind': 'news', 'zone': 'market',
            'title': news['title'], 'time': instant.isoformat(), 'body': news['content'],
            'references': [], 'status': 'succeeded', 'synthetic': synthetic,
            'metadata': {'source_id': news['source_id'], 'upstream_id': news_id,
                         'text_kind': 'full',
                         'collected': True, 'retention': 'permanent'}}


def deliver(root, material):
    """Persist before publishing; retry always reads the same immutable snapshot."""
    atomic_json, safe_path, zone_lock, publish = _tools()
    key = hashlib.sha256((material['id'] + '--' + material['version']).encode()).hexdigest()[:32]
    with zone_lock(root, name='personal_delivery'):
        snapshot = safe_path(root, '.delivery/snapshots/' + key + '.json')
        if snapshot.exists():
            old = json.loads(snapshot.read_text(encoding='utf-8'))
            if old != material:
                raise ValueError('snapshot_version_collision')
        else:
            atomic_json(snapshot, material)
        state = {'id': material['id'], 'version': material['version'], 'collected': material['kind'] == 'news'}
        try:
            receipt = publish(root, material)
            state.update(status='delivered', receipt=receipt)
        except (OSError, ValueError) as exc:
            state.update(status='delivery_failed', error=type(exc).__name__)
        atomic_json(safe_path(root, '.delivery/status/' + key + '.json'), state)
        return state


def collect(conn, run_key, expected_version, *, root=None, synthetic=False):
    synthetic = synthetic or os.environ.get('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC') == '1'
    root = root or configured_root()
    if root is None:
        raise ValueError('personal_library_not_configured')
    row = conn.execute('''SELECT n.* FROM news_screening_run_v2 r
        JOIN news_policy_raw_v2 n ON n.news_id=r.news_id WHERE r.run_key=?''', (run_key,)).fetchone()
    if row is None:
        raise ValueError('processing_record_not_found')
    news = dict(row)
    material = news_material(news['news_id'], news, synthetic=synthetic)
    if material['version'] != expected_version:
        raise ValueError('source_version_changed_reload')
    return deliver(root, material)


def retry(root, identity, version):
    _, safe_path, _, _ = _tools()
    if not identity or not version or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in identity + version):
        raise ValueError('snapshot_identity_invalid')
    key = hashlib.sha256((identity + '--' + version).encode()).hexdigest()[:32]
    material = json.loads(safe_path(root, '.delivery/snapshots/' + key + '.json').read_text(encoding='utf-8'))
    return deliver(root, material)


def deliver_research(research, *, root=None, synthetic=False):
    synthetic = synthetic or os.environ.get('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC') == '1'
    root = root or configured_root()
    if root is None or not synthetic:
        return None
    try:
        _tools()
        from scripts.obsidian_market.selection import source_enabled
        from scripts.obsidian_market.selection_queue import enqueue
        if not source_enabled(root, 'research'):
            return {'status':'skip', 'reason':'source_scope_disabled'}
        if research['status'] != 'succeeded':
            return None
        # The saved input is the source of truth even when the live news is newer.
        source = selection_news_material(research['input']['context']['news'])
        reference = {key:source[key] for key in ('id','version')}
        material = {'id': research['research_id'], 'version': research['answer_hash'], 'kind': 'research',
                    'zone': 'market', 'title': research['input']['question'],
                    'time': datetime.fromtimestamp(research['decided_at'], timezone.utc).isoformat(),
                    'body': research['answer'], 'references': [reference], 'status': 'succeeded',
                    'synthetic': True, 'metadata': {'source_id':'serendipity/navigation_research',
                        'opinion': True, 'object_id': research['object_id'],
                        'question': research['input']['question']}}
        return enqueue(root, material, source_materials=[source],
                       workflow_context={'trigger':'research_saved', 'research_id':research['research_id'],
                                         'object_id':research['object_id']})
    except (OSError, ValueError) as exc:
        return {'status':'hold', 'reason':'selection_enqueue_failed', 'error':type(exc).__name__}


def selection_news_material(snapshot, *, synthetic=True, publication_time=None):
    """Map the exact workflow snapshot; automatic admission never implies collection."""
    fields = snapshot['fields']
    source = {'title':fields.get('title',''), 'source_id':snapshot['source'],
              'published_at':snapshot['published_at'], 'content':fields.get('content','')}
    text_kind = 'full' if source['content'].strip() else snapshot['body_field']
    body = fields.get('content') or fields.get('summary') or fields.get('title') or ''
    version = source_version(source)
    if text_kind != 'full':
        version = hashlib.sha256(json.dumps(dict(source, summary=body),
            ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if publication_time and publication_time['precision'] == 'day':
        instant_text = source['published_at']
    else:
        instant = datetime.fromisoformat(source['published_at'])
        if instant.tzinfo is None:
            raise ValueError('source_timezone_required')
        instant_text = instant.isoformat()
    return dict(id='news_' + hashlib.sha256(snapshot['material_id'].encode()).hexdigest()[:24],
        version=version, kind='news', zone='market', title=source['title'],
        time=instant_text, body=body, references=[], status='succeeded', synthetic=synthetic,
        metadata={'source_id':source['source_id'],'upstream_id':snapshot['material_id'],
                  'text_kind':text_kind})


def queue_news(snapshot, result):
    root = configured_root()
    if root is None or os.environ.get('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC') != '1' or snapshot is None:
        return None
    try:
        _tools()
        from scripts.obsidian_market.selection import source_enabled
        from scripts.obsidian_market.selection_queue import enqueue
        if not source_enabled(root, 'news'):
            return {'status':'skip', 'reason':'source_scope_disabled'}
        return enqueue(root, selection_news_material(snapshot), workflow_context={
            'trigger':'news_pipeline', 'news_id':snapshot['material_id'],
            'targeted_status':result['targeted']['status'], 'shared_status':result['shared']['status'],
            'navigation':result['targeted'].get('navigation', {})})
    except (OSError, ValueError) as exc:
        return {'status':'hold', 'reason':'selection_enqueue_failed', 'error':type(exc).__name__}
