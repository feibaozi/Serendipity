"""Bounded article workers; private SQLite/local state, shared network capacity."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
import sqlite3
import threading
from contextvars import copy_context
from app.shared.llm.observation import bind, WorkerPoolObserver
from uuid import uuid4

from app.news_policy.screening_executor import JevScreening

SCREENING_WORKERS=32
SHARED_WORKERS=16


def connection_factory(conn):
    if conn.in_transaction:
        raise ValueError('workflow_requires_idle_connection')
    path = next((row[2] for row in conn.execute('PRAGMA database_list') if row[1] == 'main'), '')
    if not path:
        raise ValueError('workflow_requires_file_database')
    if conn.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'wal':
        raise ValueError('workflow_requires_wal')

    def connect():
        # mode=rw prevents accidentally creating a fresh database on a wrong path.
        from pathlib import Path
        worker = sqlite3.connect(Path(path).as_uri() + '?mode=rw', uri=True, timeout=30)
        worker.row_factory = sqlite3.Row
        worker.execute('PRAGMA foreign_keys=ON')
        return worker
    return connect


class NewsWorkflow:
    def __init__(self, conn, *, index, client, encoder=None, validate=None, article_slots=32,
                 generation_unavailable=None, screening_factory=JevScreening, screening_for=None, observer=None):
        if type(article_slots) is not int or article_slots < 1 or article_slots > 32:
            raise ValueError('article_slots_must_be_1_to_32')
        self.connect = connection_factory(conn)
        self.index, self.client, self.encoder = index, client, encoder
        self.screening_factory = screening_factory
        self.screening_for = screening_for
        self.validate = validate or (lambda _: None)
        self.generation_unavailable = generation_unavailable or (lambda: False)
        self.article_slots = article_slots
        self.observer = observer
        self.writes_performed = False
        self._changes_lock = threading.Lock()

    def _record_changes(self, conn):
        if conn.total_changes:
            with self._changes_lock:
                self.writes_performed = True

    def map(self, news_ids, process):
        def observe(news_id, state):
            if self.observer is not None:
                try:
                    self.observer(news_id, state, threading.current_thread().name)
                except Exception:
                    pass  # Observation must not change scheduling or business results.
        # Only the bounded active articles may enqueue branch and JEV work.
        with ThreadPoolExecutor(max_workers=SCREENING_WORKERS, thread_name_prefix='news-jev') as io_pool, \
             ThreadPoolExecutor(max_workers=SHARED_WORKERS, thread_name_prefix='news-shared') as shared_pool, \
             ThreadPoolExecutor(max_workers=self.article_slots, thread_name_prefix='news-article') as articles:

            article_observation=WorkerPoolObserver('article',self.article_slots)
            shared_observation=WorkerPoolObserver('shared',SHARED_WORKERS)
            screening_observation=WorkerPoolObserver('screening',SCREENING_WORKERS)
            with bind(self.observer,None):
                for pool_observer in (article_observation,shared_observation,screening_observation):
                    pool_observer.register()

            def shared_work(work):
                with closing(self.connect()) as branch_conn:
                    try:
                        self.validate(branch_conn)
                        return work(branch_conn)
                    finally:
                        self._record_changes(branch_conn)

            def submit_shared(work):
                key=uuid4().hex
                shared_observation.queued(key)
                return shared_pool.submit(copy_context().run,shared_observation.run,key,shared_work,work)

            def work(news_id):
                observe(news_id, 'running')
                if self.generation_unavailable():
                    return {'news_id':news_id, 'processing':{
                        'status':'pending', 'reason':'generation_service_unavailable'}}
                with closing(self.connect()) as worker_conn:
                    try:
                        if self.observer is not None:
                            try:
                                title=worker_conn.execute('SELECT title FROM news_policy_raw_v2 WHERE news_id=?',(news_id,)).fetchone()
                                if title:self.observer.title(news_id,title[0])
                            except Exception:
                                pass
                        self.validate(worker_conn)
                        try:
                            factory, client = (self.screening_for(worker_conn,news_id) if self.screening_for
                                               else (self.screening_factory,self.client))
                        except ValueError as exc:
                            return {'news_id':news_id,'processing':{'status':'pending',
                                'reason':'screening_route_unavailable','error':str(exc)}}
                        if getattr(client, 'unavailable', False):
                            return {'news_id':news_id,'processing':{'status':'pending','reason':'screening_service_unavailable'}}
                        screening = factory(self.index, client=client, encoder=self.encoder, io_pool=io_pool,
                                            io_observer=screening_observation)
                        result = process(worker_conn, news_id, screening,
                                         submit_shared)
                        self.validate(worker_conn)
                        return result
                    finally:
                        self._record_changes(worker_conn)

            def run(news_id,key):
                with bind(self.observer,news_id):
                    return article_observation.run(key,work,news_id)

            remaining = iter(news_ids)
            pending = {}
            exhausted = False
            while pending or not exhausted:
                while not exhausted and len(pending) < self.article_slots:
                    news_id = next(remaining, None)
                    if news_id is None:
                        exhausted = True
                        break
                    observe(news_id, 'queued')
                    key=uuid4().hex
                    with bind(self.observer,news_id):
                        article_observation.queued(key)
                        context=copy_context()
                    pending[articles.submit(context.run,run, news_id,key)] = news_id
                if not pending:
                    break
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    news_id = pending.pop(future)
                    # Graph/connection failures stop admission; no cleanup follows.
                    try:
                        result = future.result()
                    except Exception:
                        observe(news_id, 'failed')
                        from app.shared.llm.observation import transition
                        with bind(self.observer,news_id):
                            transition('hold',stage='processing_batch',work_key=news_id,
                                       attempt_id=uuid4().hex,scope='batch',reason_code='article_worker_exception_stops_batch')
                        raise
                    observe(news_id, 'returned')
                    yield news_id, result
