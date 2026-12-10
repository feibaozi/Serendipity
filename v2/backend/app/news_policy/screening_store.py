"""Finite screening reservations and snapshot coverage, never final relation decisions."""
from contextlib import contextmanager
import json
import time
from uuid import uuid4

from app.news_policy.event_profile import make_material, traversal_source, screening_units
from app.news_policy.event_profile_store import get_profile
from app.news_policy.traversal import screening_prompt, digest, encoded


@contextmanager
def _transaction(conn):
    if conn.in_transaction:
        raise ValueError('screening_requires_idle_connection')
    conn.execute('BEGIN IMMEDIATE')
    try:
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _validate_source(conn, source, events, *, require_all=False):
    record = get_profile(conn,source['news_id'])
    row = conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?',(source['news_id'],)).fetchone()
    if (not record or record['status'] != 'succeeded' or not row
            or record['decided_at'] > time.time()
            or digest(make_material(dict(row))) != record['input_hash']
            or traversal_source(record['material']) != source
            or any(event not in screening_units(record['profile'],source) for event in events)):
        raise ValueError('screening_source_not_frozen_or_changed')
    if require_all and events != screening_units(record['profile'],source):
        raise ValueError('screening_event_scope_incomplete')


def _validate_packet(conn, packet):
    allowed = {'contract','prompt','news','source_version','event','operation','target_id','target_profile'}
    edge = packet.get('operation') == 'edge'
    if edge:
        allowed |= {'edge','source_profile'}
    if (set(packet) != allowed or packet['prompt'] != screening_prompt(packet['contract'])
            or packet['operation'] not in {'entry','edge'}
            or packet['source_version'] != digest(packet['news'])
            or packet['target_id'] != packet['target_profile']['object_id']):
        raise ValueError('invalid_screening_packet')
    if edge and (packet['edge']['target'] != packet['target_id']
                 or packet['edge']['source'] != packet['source_profile']['object_id']):
        raise ValueError('invalid_screening_edge_identity')
    _validate_source(conn,packet['news'],[packet['event']])


class ScreeningStore:
    """Caller supplies an initialized, idle connection; no provider or DB discovery."""
    def __init__(self,conn):
        self.conn = conn

    def get(self,key):
        row = self.conn.execute('SELECT * FROM news_screening_task_v2 WHERE task_key=?',(key,)).fetchone()
        if row is None:
            raise ValueError('unknown_screening_task')
        result = dict(row)
        for field,target in [('payload_json','payload'),('history_json','history'),('output_json','output')]:
            value = result.pop(field)
            result[target] = json.loads(value) if value is not None else None
        return result

    def declare(self,packet):
        payload,key = encoded(packet),digest(packet)
        with _transaction(self.conn):
            _validate_packet(self.conn,packet)
            self.conn.execute('''INSERT OR IGNORE INTO news_screening_task_v2
                (task_key,news_id,payload_json,status,created_at) VALUES (?,?,?,'queued',?)''',
                (key,packet['news']['news_id'],payload,time.time()))
            if self.get(key)['payload'] != packet:
                raise ValueError('immutable_screening_task_collision')
        return key

    def claim(self,key):
        with _transaction(self.conn):
            row = self.get(key)
            now = time.time()
            if row['status'] == 'success' or row['attempt_count'] >= 3 or (
                    row['status'] == 'running' and row['lease_until'] > now):
                return None
            _validate_packet(self.conn,row['payload'])
            history = row['history']
            if row['status'] == 'running':
                history[-1].update(status='expired',error='lease_expired')
            owner = uuid4().hex
            history.append({'owner':owner,'started_at':now,'status':'running'})
            self.conn.execute('''UPDATE news_screening_task_v2 SET status='running',owner=?,lease_until=?,
                attempt_count=attempt_count+1,history_json=?,error=NULL WHERE task_key=?''',
                (owner,now+900,encoded(history),key))
        return owner

    def finish(self,key,owner,answer=None,*,error=None):
        if (answer is None) == (error is None):
            raise ValueError('exactly_one_answer_or_error')
        raw,output = None,None
        if answer is not None:
            try:
                raw = encoded(answer)
            except (ValueError,TypeError):
                raw = repr(answer)
            if type(answer) is dict and set(answer) == {'decision'} and answer['decision'] in ('include','exclude'):
                output = answer
            else:
                error = 'invalid_binary_answer'
        with _transaction(self.conn):
            row = self.get(key)
            now = time.time()
            if row['status'] != 'running' or row['owner'] != owner or row['lease_until'] <= now:
                raise ValueError('screening_claim_not_owned')
            try:
                _validate_packet(self.conn,row['payload'])
            except (ValueError,KeyError,TypeError) as exc:
                error,output = 'source_or_packet_changed: '+str(exc)[:300],None
            status = 'success' if output is not None and error is None else 'failed'
            history = row['history']
            history[-1].update(status=status,finished_at=now,raw_answer=raw,error=error)
            self.conn.execute('''UPDATE news_screening_task_v2 SET status=?,owner=NULL,lease_until=NULL,
                raw_answer=?,output_json=?,error=?,history_json=?,decided_at=? WHERE task_key=?''',
                (status,raw,encoded(output) if status=='success' else None,str(error) if error else None,
                 encoded(history),now if status=='success' else None,key))


def get_run(conn,key,*,as_of=None):
    row = conn.execute('SELECT * FROM news_screening_run_v2 WHERE run_key=?',(key,)).fetchone()
    if row is None:
        return None
    if as_of is not None:
        if as_of.tzinfo is None:
            raise ValueError('timezone_aware_cutoff_required')
        if row['updated_at'] > as_of.timestamp():
            return None
    result = dict(row)
    result['input'] = json.loads(result.pop('input_json'))
    raw = result.pop('result_json')
    result['result'] = json.loads(raw) if raw is not None else None
    return result


from app.shared.llm.observation import observed


@observed('screening')
def run_screening(conn,*,network,recall,executor=None,batch_executor=None):
    """Persist one fixed scope; pending resumes, completed scopes are immutable."""
    if (digest(network.input) != network.input_hash or recall['news_id'] != network.source['news_id']
            or recall['retrieval_status'] not in {'complete','partial'} or not recall.get('index_hash')
            or set(recall['entry_ids']) - set(network.nodes)):
        raise ValueError('invalid_screening_scope')
    payload = encoded({'network':network.input,'recall':recall})
    scope = json.loads(payload)
    key = digest(scope)
    recall = scope['recall']
    with _transaction(conn):
        _validate_source(conn,network.source,network.events,require_all=True)
        now = time.time()
        conn.execute('''INSERT OR IGNORE INTO news_screening_run_v2
            (run_key,news_id,input_json,status,created_at,updated_at) VALUES (?,?,?,'pending',?,?)''',
            (key,network.source['news_id'],payload,now,now))
        prior = get_run(conn,key)
        if conn.execute('SELECT 1 FROM news_screening_supersession_v2 WHERE run_key=?', (key,)).fetchone():
            raise ValueError('screening_scope_superseded')
        if prior['input'] != scope:
            raise ValueError('immutable_screening_scope_collision')
        if prior['status'] in {'complete','no_entry'}:
            return prior['result']
    store = ScreeningStore(conn)
    if executor is not None and batch_executor is not None:
        raise ValueError('choose_one_screening_executor')
    attempted = set()
    while True:
        result = network.run(recall['entry_ids'],store,executor=executor)
        if batch_executor is None or not result['pending_tasks']:
            break
        waiting = [key for key in result['pending_tasks'] if key not in attempted]
        if not waiting:
            break
        executed = batch_executor.execute(store,waiting)
        if not executed:
            break
        attempted.update(executed)
    if digest(network.input) != network.input_hash:
        raise ValueError('screening_snapshot_changed_during_execution')
    result['traversal_status'] = result['status']
    if recall['retrieval_status'] != 'complete':
        result['status'] = 'pending'
    rows = [store.get(task) for task in result['task_keys']]
    result['recall'] = recall
    result['check_coverage'] = {'run_key':key,'status':result['status'],'declared_tasks':len(rows),
        'successful_tasks':sum(row['status']=='success' for row in rows),
        'pending_task_keys':[row['task_key'] for row in rows if row['status']!='success'],
        'final_relation_status':'not_evaluated','cleanup_authorized':False}
    with _transaction(conn):
        _validate_source(conn,network.source,network.events,require_all=True)
        prior = get_run(conn,key)
        if conn.execute('SELECT 1 FROM news_screening_supersession_v2 WHERE run_key=?', (key,)).fetchone():
            raise ValueError('screening_scope_superseded')
        if prior['status'] in {'complete','no_entry'}:
            return prior['result']
        now = time.time()
        conn.execute('''UPDATE news_screening_run_v2 SET status=?,result_json=?,updated_at=?,completed_at=?
            WHERE run_key=?''',(result['status'],encoded(result),now,
                now if result['status']!='pending' else None,key))
    return result


