from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
import threading

import pytest

from app.news_policy.workflow import NewsWorkflow, connection_factory


@pytest.fixture
def database(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'workflow.db')) as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE result (news TEXT PRIMARY KEY)')
        conn.commit()
        yield conn


def test_private_connections_shared_branch_and_bounded_admission(database):
    workflow = NewsWorkflow(database, index=object(), client=object(), article_slots=2)
    barrier = threading.Barrier(2)
    lock = threading.Lock()
    active = maximum = 0
    caches = []

    def process(conn, news_id, screening, submit_shared):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
            caches.append(screening.channels)
        def shared(branch):
            assert branch is not conn
            assert not branch.in_transaction
            branch.execute('INSERT INTO result VALUES (?)', ('shared-' + news_id,))
            branch.commit()
            return True
        future = submit_shared(shared)
        if news_id in {'a', 'b'}:
            barrier.wait(timeout=5)
        conn.execute('INSERT INTO result VALUES (?)', (news_id,))
        conn.commit()
        assert future.result(timeout=5)
        with lock:
            active -= 1
        return news_id

    results = list(workflow.map(['a', 'b', 'c', 'd'], process))
    assert sorted(results) == [(x, x) for x in 'abcd']
    assert maximum == 2 and active == 0
    assert workflow.writes_performed
    assert len({id(cache) for cache in caches}) == 4
    assert database.execute('SELECT count(*) FROM result').fetchone()[0] == 8


def test_completed_article_yields_before_slow_article_finishes(database):
    workflow = NewsWorkflow(database, index=object(), client=object(), article_slots=2)
    release = threading.Event()
    def process(conn, news_id, *_):
        if news_id == 'slow':
            assert release.wait(5)
        return news_id
    iterator = workflow.map(['slow', 'fast'], process)
    try:
        assert next(iterator) == ('fast', 'fast')
    finally:
        release.set()
        iterator.close()


def test_graph_failure_stops_new_admission(database):
    calls = []
    def validate(conn):
        raise ValueError('graph_changed')
    workflow = NewsWorkflow(database, index=object(), client=object(), validate=validate, article_slots=1)
    with pytest.raises(ValueError, match='graph_changed'):
        list(workflow.map(['a', 'b'], lambda *args: calls.append(args)))
    assert calls == []


def test_memory_database_cannot_be_silently_replaced():
    with closing(sqlite3.connect(':memory:')) as conn:
        with pytest.raises(ValueError, match='file_database'):
            connection_factory(conn)


def test_known_unavailable_screening_does_not_generate_more_source_profiles(database):
    from types import SimpleNamespace
    workflow = NewsWorkflow(database, index=object(), client=SimpleNamespace(unavailable=True))
    rows = list(workflow.map(['a', 'b'], lambda *args: pytest.fail('No new model work')))
    assert all(row['processing']['reason']=='screening_service_unavailable' for _,row in rows)
    assert not workflow.writes_performed


def test_generation_exhaustion_stops_new_article_work(database):
    exhausted = threading.Event()
    workflow = NewsWorkflow(database,index=object(),client=object(),article_slots=1,
                            generation_unavailable=exhausted.is_set)
    called = []
    def process(conn,news_id,*_):
        called.append(news_id)
        exhausted.set()
        return {'news_id':news_id,'processing':{'status':'pending'}}
    rows = list(workflow.map(['a','b','c'],process))
    assert called == ['a']
    assert all(row['processing']['reason']=='generation_service_unavailable' for _,row in rows[1:])
    assert not workflow.writes_performed
