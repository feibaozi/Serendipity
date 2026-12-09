"""Read-only projections of saved targeted processing scopes."""
import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.news_policy.consumption import get_receipt
from app.news_policy.screening_store import get_run, _validate_source
from app.news_policy.navigation import _read_pair
from app.news_policy.traversal import digest


def list_processing_records(conn, *, published_date=None, source_id=None, limit=20, offset=0):
    if not 1 <= limit <= 100 or not 0 <= offset <= 100000:
        raise ValueError('limit must be between 1 and 100')
    clauses, params = [], []
    if published_date:
        start = datetime.combine(date.fromisoformat(published_date), time(), ZoneInfo('Asia/Shanghai'))
        clauses.append('julianday(n.published_at)>=julianday(?) AND julianday(n.published_at)<julianday(?)')
        params.extend([start.isoformat(), (start + timedelta(days=1)).isoformat()])
    if source_id:
        clauses.append('n.source_id=?')
        params.append(source_id)
    where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
    # Sort only keys: carrying large result JSON through the sort spills to disk.
    page_sql = '''WITH page AS MATERIALIZED (SELECT r.run_key
        FROM news_screening_run_v2 r JOIN news_policy_raw_v2 n ON n.news_id=r.news_id'''
    page_sql += where + ' ORDER BY r.updated_at DESC,r.run_key LIMIT ? OFFSET ?) '
    rows = conn.execute(page_sql + '''SELECT r.run_key,r.news_id,r.status AS screening_status,r.updated_at,
        n.title,n.source_id,n.published_at,
        COALESCE(json_array_length(r.result_json,'$.reading_jobs'),0) AS target_count,
        r.result_json AS navigation_result_json
        FROM page p JOIN news_screening_run_v2 r ON r.run_key=p.run_key
        JOIN news_policy_raw_v2 n ON n.news_id=r.news_id
        ORDER BY r.updated_at DESC,r.run_key''', [*params,limit,offset]).fetchall()
    records = []
    for row in rows:
        item = dict(row)
        # Parse each page row once instead of re-expanding its JSON per pair.
        saved = json.loads(item.pop('navigation_result_json') or '{}')
        target_ids = [j['object_id'] for j in saved.get('reading_jobs', [])]
        item['navigation_succeeded'] = conn.execute('''SELECT COUNT(*)
            FROM news_navigation_pair_v2 d JOIN news_navigation_job_v2 j USING(job_id)
            WHERE d.news_id=? AND j.status='succeeded'
            AND d.object_id IN (SELECT value FROM json_each(?))''',
            (item['news_id'], json.dumps(target_ids))).fetchone()[0]
        receipt = get_receipt(conn, item['run_key'])
        result = receipt['result'] if receipt else {}
        item['consumption_status'] = result.get('status', 'pending')
        for status in ('related','unknown','excluded'):
            item[status+'_count'] = sum(o['status']==status for o in result.get('objects', []))
        records.append(item)
    sources = [r[0] for r in conn.execute('''SELECT DISTINCT n.source_id FROM news_screening_run_v2 r
        JOIN news_policy_raw_v2 n ON n.news_id=r.news_id ORDER BY n.source_id''').fetchall()]
    total=conn.execute('SELECT COUNT(*) FROM news_screening_run_v2 r JOIN news_policy_raw_v2 n ON n.news_id=r.news_id'+where,params).fetchone()[0]
    return {'records':records,'sources':sources,'total':total,'writes_performed':False}


def get_processing_record(conn, run_key):
    run = get_run(conn, run_key)
    if run is None:
        return None
    news = conn.execute('SELECT news_id,title,source_id,published_at,summary,content FROM news_policy_raw_v2 WHERE news_id=?',
                        (run['news_id'],)).fetchone()
    from app.news_policy.event_profile import make_material, traversal_source
    source_changed = news is not None and traversal_source(make_material(dict(news))) != run['input']['network']['source']
    if news is not None and not source_changed:
        _validate_source(conn,run['input']['network']['source'],run['input']['network']['events'],require_all=True)
    objects = []
    for job in ([] if source_changed else (run['result'] or {}).get('reading_jobs', [])):
        identity = run['input']['network']['profiles'][job['object_id']]['identity']
        pair = _read_pair(conn, run['news_id'], job['object_id'], digest(run['input']['network']['source']))
        objects.append({'object_id':job['object_id'],'object_name':identity['name'],
            'status':pair['disposition'] if pair else 'missing', 'groups':pair['groups'] if pair else [],
            'job_id':pair['job_id'] if pair else None})
    from app.news_policy.personal_knowledge import source_version, configured_root
    return {'source_changed': source_changed,
        'source_version': source_version(dict(news)) if news else None,
        'collection_enabled': configured_root() is not None,
        'run_key':run_key,'news_id':run['news_id'],'screening_status':run['status'],
        'news':dict(news) if news else None,'objects':objects,'receipt':get_receipt(conn,run_key),
        'writes_performed':False}
