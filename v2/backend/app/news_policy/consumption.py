"""Append-only targeted consumption receipts, separate from frozen screening."""
import json
import time

from app.news_policy.screening_store import _transaction,_validate_source,get_run,ScreeningStore
from app.news_policy.navigation import _read_pair
from app.news_policy.traversal import digest,encoded


def _snapshot(conn,run_key):
    run = get_run(conn,run_key)
    if run is None or digest(run['input'])!=run_key:
        raise ValueError('invalid_consumption_scope')
    network = run['input']['network']
    _validate_source(conn,network['source'],network['events'],require_all=True)
    now = time.time()
    if run['updated_at']>now:
        raise ValueError('screening_not_yet_available')
    result = {'run_key':run_key,'run_result_hash':digest(run['result']),
        'status':'pending','reason':'screening_pending','objects':[],'cleanup_authorized':False}
    if run['status']=='no_entry':
        frozen = run['result']
        if (frozen['status']!='no_entry' or frozen['recall']!=run['input']['recall']
                or frozen['recall']['retrieval_status']!='complete'
                or frozen['recall']['entry_ids'] or any(frozen[k] for k in
                    ('task_keys','pending_tasks','reading_jobs','candidates'))
                or any(row['active'] or row['anchors'] or row['accepted_edges']
                       or row['pending_tasks'] for row in frozen['events'])):
            raise ValueError('invalid_empty_retrieval_result')
        # A completed retrieval is not a set of per-object model exclusions.
        result.update(status='complete',reason='no_candidates_in_current_scope')
        return result
    if run['status']!='complete':
        return result
    frozen = run['result']
    if frozen['status']!='complete' or frozen['recall']['retrieval_status']!='complete' or frozen['pending_tasks']:
        raise ValueError('incomplete_screening_result')
    store = ScreeningStore(conn)
    for key in frozen['task_keys']:
        task = store.get(key)
        if task['status']!='success' or task['decided_at']>now or digest(task['payload'])!=key:
            raise ValueError('screening_task_not_available_or_changed')
    for job in frozen['reading_jobs']:
        reading = _read_pair(conn,run['news_id'],job['object_id'],digest(network['source']))
        state = {'object_id':job['object_id'],'status':'missing'}
        if reading is not None:
            state.update(status=reading['disposition'],navigation_hash=digest(reading),
                         job_id=reading['job_id'],decided_at=reading['decided_at'])
            if reading['decided_at']>now:
                state['status']='not_yet_available'
        result['objects'].append(state)
    if all(row['status'] in {'related','unknown','excluded'} for row in result['objects']):
        result.update(status='complete',reason='targeted_scope_consumed')
    else:
        result['reason']='object_consumption_pending'
    return result


def get_receipt(conn,run_key,*,as_of=None):
    params = [run_key]
    clause = ''
    if as_of is not None:
        if as_of.tzinfo is None:
            raise ValueError('timezone_aware_cutoff_required')
        clause = ' AND created_at<=?'
        params.append(as_of.timestamp())
    row = conn.execute('SELECT * FROM news_screening_consumption_v2 WHERE run_key=?'+clause+
                       ' ORDER BY receipt_id DESC LIMIT 1',params).fetchone()
    if row is None:
        return None
    result = dict(row)
    result['result'] = json.loads(result.pop('result_json'))
    return result


from app.shared.llm.observation import observed


@observed('consumption')
def consume_run(conn,run_key):
    """Consume already-frozen answers; never parse news or invoke a model."""
    run = get_run(conn,run_key)
    if run is None:
        raise ValueError('unknown_screening_scope')
    with _transaction(conn):
        result = _snapshot(conn,run_key)
        state_hash = digest(result)
        conn.execute('''INSERT OR IGNORE INTO news_screening_consumption_v2
            (run_key,state_hash,status,result_json,created_at) VALUES (?,?,?,?,?)''',
            (run_key,state_hash,result['status'],encoded(result),time.time()))
        row = dict(conn.execute('SELECT * FROM news_screening_consumption_v2 WHERE run_key=? AND state_hash=?',
                                (run_key,state_hash)).fetchone())
        row['result'] = json.loads(row.pop('result_json'))
    return row


def _covers(old, new):
    if (old is None or new is None or old['run_key'] == new['run_key']
            or old['news_id'] != new['news_id'] or old['created_at'] > new['created_at']
            or old['updated_at'] > time.time()):
        return False
    a, b = old['input'], new['input']
    x, y = a['network'], b['network']
    return (digest(a) == old['run_key'] and digest(b) == new['run_key']
        and x['source'] == y['source'] and x['events'] == y['events']
        and all(y['profiles'].get(k) == v for k, v in x['profiles'].items())
        and all(v in y['graph']['profiles'] for v in x['graph']['profiles'])
        and all(v in y['graph']['edges'] for v in x['graph']['edges'])
        and set(a['recall']['entry_ids']) <= set(b['recall']['entry_ids'])
        and b['recall']['retrieval_status'] == 'complete')


def _consumed(conn, key, as_of):
    receipt = get_receipt(conn, key, as_of=as_of)
    run = get_run(conn, key, as_of=as_of)
    if receipt is None or receipt['status'] != 'complete' or run is None:
        return None
    current = _snapshot(conn, key)
    if (current['status'] == 'complete' and current == receipt['result']
            and digest(current) == receipt['state_hash']
            and all(o.get('decided_at', 0) <= as_of.timestamp() for o in current['objects'])
            and all(ScreeningStore(conn).get(k)['decided_at'] <= as_of.timestamp()
                    for k in run['result']['task_keys'])):
        return receipt
    return None


def supersede_run(conn, old_key, replacement_key):
    """Release an unfinished scope only with a fully consumed covering replacement."""
    from datetime import datetime, timezone
    with _transaction(conn):
        old, new = get_run(conn, old_key), get_run(conn, replacement_key)
        if not _covers(old, new):
            raise ValueError('replacement_scope_not_covering')
        receipt = _consumed(conn, replacement_key, datetime.now(timezone.utc))
        if receipt is None:
            raise ValueError('replacement_not_consumed')
        if old['status'] not in {'pending', 'no_entry'}:
            raise ValueError('only_unfinished_scope_can_exit')
        proof = (replacement_key, digest(old), receipt['state_hash'])
        row = conn.execute('SELECT * FROM news_screening_supersession_v2 WHERE run_key=?', (old_key,)).fetchone()
        if row is not None:
            if (row['replacement_key'], row['old_run_hash'], row['replacement_state_hash']) != proof:
                raise ValueError('immutable_supersession_changed')
            return dict(row)
        conn.execute('''INSERT INTO news_screening_supersession_v2
            (run_key,replacement_key,old_run_hash,replacement_state_hash,created_at) VALUES (?,?,?,?,?)''',
            (old_key, *proof, time.time()))
        return dict(conn.execute('SELECT * FROM news_screening_supersession_v2 WHERE run_key=?', (old_key,)).fetchone())


def supersede_covered_runs(conn, replacement_key):
    new = get_run(conn, replacement_key)
    if new is None:
        raise ValueError('unknown_screening_scope')
    for row in conn.execute("""SELECT run_key FROM news_screening_run_v2 r WHERE news_id=? AND status IN ('pending','no_entry')
        AND NOT EXISTS (SELECT 1 FROM news_screening_supersession_v2 s WHERE s.run_key=r.run_key)""",
                            (new['news_id'],)).fetchall():
        old = get_run(conn, row['run_key'])
        if _covers(old, new):
            supersede_run(conn, old['run_key'], replacement_key)


def protected_news_ids(conn,*,as_of,news_id=None):
    """Release only this stage's hold; other lifecycle gates remain authoritative."""
    if as_of.tzinfo is None:
        raise ValueError('timezone_aware_cutoff_required')
    protected,consumed_tasks = set(),set()
    clause,params = ('',()) if news_id is None else (' WHERE news_id=?',(news_id,))
    for row in conn.execute('SELECT run_key,news_id FROM news_screening_run_v2'+clause,params).fetchall():
        valid = False
        try:
            valid = _consumed(conn, row['run_key'], as_of) is not None
            if not valid:
                proof = conn.execute('SELECT * FROM news_screening_supersession_v2 WHERE run_key=? AND created_at<=?',
                                     (row['run_key'], as_of.timestamp())).fetchone()
                if proof is not None:
                    old, new = get_run(conn, row['run_key']), get_run(conn, proof['replacement_key'])
                    receipt = _consumed(conn, proof['replacement_key'], as_of)
                    valid = (_covers(old, new) and digest(old) == proof['old_run_hash'] and receipt is not None
                             and receipt['state_hash'] == proof['replacement_state_hash'])
        except (ValueError,KeyError,TypeError):
            valid = False
        if valid:
            consumed_tasks.update(get_run(conn,row['run_key'])['result']['task_keys'])
        else:
            # Preserve even later-created work when executing cleanup at an old cutoff.
            protected.add(row['news_id'])
    for row in conn.execute('SELECT task_key,news_id,status,decided_at FROM news_screening_task_v2'+clause,params):
        if row['task_key'] not in consumed_tasks or row['status']!='success' or row['decided_at']>as_of.timestamp():
            protected.add(row['news_id'])
    return protected
