"""Batched JEV I/O with coordinator-owned SQLite claims and durable request evidence."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import nullcontext
import json
import time
from uuid import uuid4
from contextvars import copy_context
from app.shared.llm.observation import packet as observation_packet, emit, parent_activity, WorkerPoolObserver, register_resource

from app.news_policy.local_channels import LocalChannels
from app.news_policy.model_transport import RateGate
from app.news_policy.screening_store import _transaction
from app.news_policy.screening_wire import make_body, unpack, local_input, validate_response
from app.news_policy.traversal import digest, encoded


# Default JEV context is 32k per question, including the shared state.
# This conservative estimate is distinct from the 80k/second throughput gate.
CONTEXT_BUDGET = 28000
MAX_PENDING_PACKETS = 4


class JevScreening:
    from app.news_policy.traversal import CONTRACT as contract
    validate = staticmethod(validate_response)
    context_budget = CONTEXT_BUDGET
    def __init__(self, index, *, client, encoder=None, io_pool=None, io_observer=None):
        self.client = client
        self.channels = LocalChannels(index, encoder=encoder)
        self.halted = False
        self.failed_news_ids = set()
        self.io_pool = io_pool
        self.io_observer=io_observer

    def _previous(self, conn, key, packet):
        rows = conn.execute('''SELECT * FROM news_screening_call_v2 WHERE news_id=?
            AND EXISTS(SELECT 1 FROM json_each(input_json,'$.task_keys') WHERE value=?)
            ORDER BY started_at,call_id''', (packet['news']['news_id'],key)).fetchall()
        evidence = answer = None
        for row in rows:
            request = json.loads(row['input_json'])
            if digest(request) != row['input_hash']:
                raise ValueError('screening_call_input_changed')
            label = 'q' + str(request['task_keys'].index(key))
            state = json.loads(request['body']['state'])
            if unpack(state)[label] != packet:
                raise ValueError('screening_call_packet_changed')
            original = local_input(state,label)
            if evidence is not None and evidence != original:
                raise ValueError('screening_local_input_changed')
            evidence = original
            if row['status'] == 'succeeded':
                saved = json.loads(row['result_json'])
                answer = self.validate(saved['body'],request['body']['questions'])[label]
        return evidence, answer

    @staticmethod
    def _body(items):
        return make_body({f'q{i}':packet for i,(_,packet,_) in enumerate(items)},
                         {f'q{i}':evidence for i,(_,_,evidence) in enumerate(items)})

    def _single_task_context_budget(self) -> int:
        """Maximum input token budget for an isolated single-task packet (express lane)."""
        return int(self.context_budget)

    def _batch_context_budget(self) -> int:
        """Target input token budget for multi-task batch packing (comfort lane)."""
        return min(int(self.context_budget), self._single_task_context_budget())

    def _groups(self, items):
        batch_budget = self._batch_context_budget()
        group = []
        for item in items:
            try:
                candidate = self._body(group + [item])
                kind = lambda entry: entry[1].get('edge',{}).get('kind','entry')
                fits = (len(group) < 32 and RateGate.estimate(candidate) <= batch_budget
                        and (not group or kind(group[0])==kind(item)))
            except ValueError:
                fits = False
            if not fits and group:
                yield group
                group = []
            group.append(item)
        if group: yield group

    def _fetch(self, client, body):
        result = {}
        try:
            result = client.post(body)
            self.validate(result['body'],body['questions'])
            return {**result,'status':'succeeded','error':None}
        except Exception as error:
            return {**result,'status':'failed','error':type(error).__name__ + (
                ': '+str(error) if isinstance(error,ValueError) else ''),
                'execution':getattr(error,'execution',result.get('execution',{}))}

    def execute(self, store, keys):
        if self.halted: return []
        conn = store.conn
        rows = [(key, store.get(key)) for key in sorted(set(keys))]
        if not rows: return []
        if any(row['payload']['contract'] != self.contract for _, row in rows):
            raise ValueError('screening_executor_contract_mismatch')
        news_ids = {row['payload']['news']['news_id'] for _, row in rows}
        if len(news_ids) != 1:
            raise ValueError('single_news_screening_scope_required')
        news_id = next(iter(news_ids))
        if news_id in self.failed_news_ids: return []
        prepared = []
        for key, row in rows:
            if row['status'] == 'success': continue
            evidence, answer = self._previous(conn,key,row['payload'])
            prepared.append((key,row['payload'],evidence,answer))
        if not prepared: return []
        if any(item[2] is None for item in prepared):
            self.channels.prepare(conn,next(iter(news_ids)))
        items, recovered = [], {}
        for key,packet,evidence,answer in prepared:
            items.append((key,packet,evidence if evidence is not None else self.channels.evidence(packet)))
            if answer is not None: recovered[key] = answer
        order = {'entry':0,'horizontal':1,'vertical':2,'company':3}
        items.sort(key=lambda item:(order[item[1].get('edge',{}).get('kind','entry')],item[0]))
        groups, attempted = iter(self._groups(items)), []

        def submit(pool, group):
            owned, active = {}, []
            for item in group:
                key = item[0]
                owner = store.claim(key)
                if owner is None: continue
                attempted.append(key)
                if key in recovered:
                    store.finish(key,owner,recovered[key])
                else:
                    owned[key] = owner
                    active.append(item)
            if not active: return None
            try:
                body = self._body(active)
                budget = (
                    self._single_task_context_budget()
                    if len(active) == 1
                    else self._batch_context_budget()
                )
                if RateGate.estimate(body) > budget:
                    raise ValueError('jev_single_task_exceeds_context_capacity_no_truncation')
            except ValueError as error:
                for key,owner in owned.items(): store.finish(key,owner,error=str(error))
                return None
            request = {'task_keys':[item[0] for item in active], 'body':body}
            call_id = 'jev_call_' + uuid4().hex
            with _transaction(conn):
                conn.execute('''INSERT INTO news_screening_call_v2
                    (call_id,news_id,input_hash,input_json,status,started_at) VALUES (?,?,?,?,'running',?)''',
                    (call_id,next(iter(news_ids)),digest(request),encoded(request),time.time()))
            context=copy_context()
            operations=sorted({item[1].get('edge',{}).get('kind','entry') for item in active})
            def fetch():
                token=observation_packet.set({'call_ref':call_id,'operations':operations,'task_count':len(active)})
                emit(call_id,'screening_packet','running')
                owner=parent_activity.get()
                activity_token=parent_activity.set(call_id)
                try:
                    from app.shared.llm.observation import attempt
                    with attempt('screening',digest(sorted(request['task_keys'])),call_id):
                        result=self._fetch(self.client,body)
                    emit(call_id,'screening_packet',result['status'],parent_activity_id=owner)
                    return result
                finally:
                    parent_activity.reset(activity_token)
                    observation_packet.reset(token)
            worker_id=uuid4().hex
            context.run(lambda: emit(call_id,'screening_packet','queued',call_ref=call_id,operations=operations,
                                    task_count=len(active),parent_activity_id=worker_id if pool_observer else parent_activity.get()))
            if pool_observer is not None:
                context.run(pool_observer.queued,worker_id)
            return (pool.submit(context.run,pool_observer.run,worker_id,fetch) if pool_observer is not None
                    else pool.submit(context.run,fetch)), (call_id,request,owned)

        pool_observer=self.io_observer if self.io_pool is not None else WorkerPoolObserver('screening',MAX_PENDING_PACKETS)
        if pool_observer is not None:
            register_resource(pool_observer.id,kind='worker_pool',role='screening',capacity=pool_observer.capacity,
                              max_pending_per_article=MAX_PENDING_PACKETS)
        with (nullcontext(self.io_pool) if self.io_pool is not None else ThreadPoolExecutor(max_workers=MAX_PENDING_PACKETS)) as pool:
            pending, exhausted, failed = {}, False, False
            while pending or not exhausted:
                while not failed and not exhausted and len(pending) < MAX_PENDING_PACKETS:
                    group = next(groups,None)
                    if group is None:
                        exhausted = True
                        break
                    submitted = submit(pool,group)
                    if submitted is not None:
                        future, metadata = submitted
                        pending[future] = metadata
                if not pending: break
                completed,_ = wait(pending,return_when=FIRST_COMPLETED)
                for future in completed:
                    call_id,request,owned = pending.pop(future)
                    result = future.result()
                    with _transaction(conn):
                        conn.execute('UPDATE news_screening_call_v2 SET status=?,result_json=?,error=?,finished_at=? WHERE call_id=?',
                            (result['status'],encoded(result),result['error'],time.time(),call_id))
                    answers = self.validate(result['body'],request['body']['questions']) if result['status']=='succeeded' else {}
                    for i,key in enumerate(request['task_keys']):
                        if result['status']=='succeeded': store.finish(key,owned[key],answers[f'q{i}'])
                        else: store.finish(key,owned[key],error=result['error'])
                    from app.shared.llm.observation import transition
                    transition('resolved' if result['status']=='succeeded' else 'hold',stage='screening',
                               work_key=digest(sorted(request['task_keys'])),attempt_id=call_id,scope='branch',
                               reason_code='screening_'+result['status'])
                    if result['status']!='succeeded':
                        failed = True
                        self.failed_news_ids.add(news_id)
                        attempts = (result.get('execution') or {}).get('attempts', [])
                        # Only a known service-wide credential failure stops later articles.
                        self.halted = self.halted or any(
                            attempt.get('error_type') == 'all_keys_exhausted'
                            or (attempt.get('http_status') in {401, 403} and not attempt.get('credit_exhausted'))
                            for attempt in attempts)
        return attempted
