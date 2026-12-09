"""Lease evidence is not a worker heartbeat. Never claim or recover a job here."""
import json
import time
from app.news_policy.traversal import digest


def activity(conn, trace, now=None):
    now = time.time() if now is None else now
    news_id = trace['news_id']
    active = 0
    expired = 0
    def count(rows):
        nonlocal active, expired
        for row in rows:
            if row['status'] == 'running':
                if row['lease_until'] and row['lease_until'] > now:
                    active += 1
                else:
                    expired += 1
    source = next(s for s in trace['stages'] if s['key'] == 'source')
    if source['status'] != 'scope_mismatch':
        count(conn.execute('SELECT status,lease_until FROM news_event_profile_v2 WHERE news_id=?', (news_id,)))
    count(conn.execute('''SELECT t.status,t.lease_until FROM news_screening_task_v2 t
        JOIN news_screening_run_v2 r ON r.run_key=?
        JOIN json_each(r.result_json,'$.task_keys') k ON k.value=t.task_key
        WHERE t.news_id=?''', (trace['run_key'], news_id)))
    if trace.get('shared', {}).get('status') not in (None, 'not_recorded'):
        scopes=[]
        for row in conn.execute('SELECT route_key,input_json FROM news_routing_scope_v2 WHERE news_id=?',(news_id,)):
            scope=json.loads(row['input_json'])
            if scope.get('targeted_run_key')==trace['run_key'] and digest(scope)==row['route_key']:
                scopes.append(scope)
        if len(scopes)==1:
            scope=scopes[0]
            count(conn.execute('SELECT status,lease_until FROM news_driver_eligibility_v2 WHERE news_id=? AND input_hash=?',
                               (news_id,scope.get('eligibility_input_hash'))))
            for driver in trace['shared']['drivers']:
                if driver['status']=='running':
                    count(conn.execute('SELECT status,lease_until FROM market_driver_reading_v2 WHERE news_id=? AND driver_object_id=?',
                                       (news_id,scope['driver_ids'].get(driver['driver_key']))))
    # Navigation's lease is news-scoped, not job-scoped: only report an unverified marker.
    unverified = sum(j['status'] == 'running' for j in trace['navigation_jobs'])
    return dict(active_leases=active, expired_leases=expired, unverified_running=unverified,
                auto_refresh=active > 0,
                evidence='same_scope_leases',
                note='有效租约是活动依据，不是进程心跳；轻量解读仅有新闻级租约，未作为本范围自动刷新的依据。')
