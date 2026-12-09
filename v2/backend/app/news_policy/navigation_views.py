"""Read-only article navigation, projected through explicit research bindings only."""
import json

from app.news_policy.event_profile import make_material, traversal_source
from app.news_policy.market_drivers import published_instant
from app.news_policy.navigation import VERSION, _read_pair
from app.news_policy.traversal import digest
from app.platform_data.news_import import EOD_RESEARCH_NOTICE, SHANGHAI_TZ, news_qdc_time_metadata


def object_view(conn, object_id, *, as_of, intraday_strict=False):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    as_of_eod_date = as_of.astimezone(SHANGHAI_TZ).date().isoformat()
    items = []
    names = {r['object_id']: r['name'] for r in conn.execute('SELECT object_id,name FROM standard_object_v2')}
    for row in conn.execute('''SELECT n.*,j.decided_at,j.bindings_json,j.source_hash,p.label
        FROM news_navigation_pair_v2 p JOIN news_navigation_job_v2 j USING(job_id)
        JOIN news_policy_raw_v2 n ON n.news_id=p.news_id
        WHERE p.object_id=? AND j.status='succeeded' AND j.decided_at<=?
        ORDER BY COALESCE(n.published_at, n.event_date, ''),n.news_id''', (object_id, as_of.timestamp())):
        qdc_meta = news_qdc_time_metadata(conn, row['news_id'])
        intraday_usable = True if qdc_meta is None else bool(qdc_meta['intraday_usable'])
        if intraday_strict and not intraday_usable:
            continue
        material = make_material(dict(row))
        if not intraday_usable:
            avail_date = (qdc_meta or {}).get('available_date') or material.get('available_date') or str(material['published_at'])[:10]
            if not avail_date or avail_date > as_of_eod_date:
                continue
            published = published_instant(avail_date)
        else:
            published = published_instant(row['published_at'])
            if published > as_of:
                continue
            avail_date = (qdc_meta or {}).get('available_date') or str(row['published_at'])[:10]
        source = traversal_source(material)
        pair = _read_pair(conn, row['news_id'], object_id, digest(source))
        if pair['disposition'] == 'excluded':
            continue
        bindings = json.loads(row['bindings_json'])
        items.append({**pair, 'news_id': row['news_id'], 'title': row['title'],
            'published_at': row['published_at'] or avail_date,
            'available_date': avail_date,
            'intraday_usable': intraday_usable,
            'time_scope': 'intraday_exact' if intraday_usable else 'eod_research_only',
            'time_scope_notice': None if intraday_usable else EOD_RESEARCH_NOTICE,
            'age_days': max(0.0, (as_of - published).total_seconds() / 86400),
            'source': {'kind': material['material_kind'], 'text': material['text']},
            'profile_version': bindings[row['label']]['profile_version'],
            'object_names': {oid: names.get(oid, oid) for group in pair['groups'] for oid in group['objects']}})
    return {'object_id': object_id, 'as_of': as_of.isoformat(), 'items': items, 'navigation_contract': VERSION}


def bound_node_view(conn, domain_id, node_id, *, config_hash, as_of, intraday_strict=False):
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    rows = [dict(r) for r in conn.execute('SELECT * FROM domain_node_binding_v2 WHERE domain_id=? AND node_id=?', (domain_id,node_id))
            if published_instant(r['created_at']) <= as_of and (r['ended_at'] is None or published_instant(r['ended_at']) > as_of)]
    if len(rows) > 1:
        raise ValueError('overlapping_object_bindings')
    if not rows:
        return {'domain_id': domain_id, 'node_id': node_id, 'status': 'unbound'}
    row = rows[0]
    if row['config_hash'] != config_hash:
        return {'domain_id': domain_id, 'node_id': node_id, 'status': 'stale'}
    return {'domain_id': domain_id, 'node_id': node_id, 'status': 'bound', 'binding_id': row['binding_id'],
            'object_id': row['object_id'], 'object_view': object_view(conn, row['object_id'], as_of=as_of, intraday_strict=intraday_strict)}
