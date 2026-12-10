from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib import import_module, util
import json

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.news_policy.market_drivers import make_packet
from app.object_graph.market_drivers import load_catalog, register_catalog


def repository():
    return import_module('app.news_policy.driver_repository')


def payload():
    return {'impacts': [{'outcome': 'Financing expectations', 'direction': 'positive', 'markets': ['CN_A'],
             'mechanism': 'Policy expectations', 'conditions': ['If implemented'],
             'news_refs': ['s1'], 'horizon': 'Conditional'}], 'limitations': []}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'drivers.db')
    catalog = load_catalog()
    connection.init_db()
    news_id = upsert_news_records([{'title': 'Policy', 'summary': 'A policy statement.',
        'published_at': '2026-09-07T09:00:00+08:00'}], source_id='fixture',
        fetched_at='2026-09-07T10:00:00+08:00')['news_ids'][0]
    conn = connection.get_conn()
    try:
        ids = register_catalog(conn, catalog)
        conn.commit()
    finally:
        conn.close()
    driver = next(d for d in catalog.drivers if d.key == 'pboc')
    return make_packet({'news_id': news_id, 'published_at': '2026-09-07T09:00:00+08:00',
                        'source': 'fixture', 'material_kind': 'summary',
                        'spans': {'s0': 'Policy', 's1': 'A policy statement.'}}, driver, ids['pboc'])


def test_driver_repository_exists():
    assert util.find_spec('app.news_policy.driver_repository') is not None


def test_shared_only_freezes_once_reads_same_ids_and_protects_news(setup):
    conn = connection.get_conn()
    try:
        owner = repository().claim(conn, setup)
        repository().finish(conn, setup, owner, raw=json.dumps(payload()), model='fixture')
        future = datetime.now(timezone.utc) + timedelta(seconds=1)
        first = repository().list_impacts(conn, market='CN_A', as_of=future)
        assert first == repository().list_impacts(conn, market='CN_A', as_of=future)
        assert len(first) == 1 and 'score' not in first[0]
        assert first[0]['citations'] == {'s1': 'A policy statement.'}
        changed = json.loads(json.dumps(setup))
        changed['driver']['profile']['boundaries'].append('New profile boundary')
        changed['prompt_version'] = 'future_prompt_not_authorized_to_replace_success'
        assert repository().claim(conn, changed) is None
        assert first == repository().list_impacts(conn, market='CN_A', as_of=future)
        assert setup['news']['news_id'] in repository().protected_news_ids(conn, as_of=future)
        assert repository().list_impacts(conn, market='CN_A', as_of=datetime(2026, 9, 8, tzinfo=timezone.utc)) == []
        assert repository().list_impacts(conn, market='US_EQUITY', as_of=future) == []
        assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM news_object_reading_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM domain_node_binding_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_pending_protects_but_successful_empty_result_does_not(setup):
    conn = connection.get_conn()
    try:
        owner = repository().claim(conn, setup)
        future = datetime.now(timezone.utc) + timedelta(seconds=1)
        assert setup['news']['news_id'] in repository().protected_news_ids(conn, as_of=future)
        repository().finish(conn, setup, owner, raw='{"impacts":[],"limitations":[]}', model='fixture')
        assert setup['news']['news_id'] not in repository().protected_news_ids(conn, as_of=future)
        assert repository().claim(conn, setup) is None
    finally:
        conn.close()


def test_invalid_answer_preserved_as_failure_not_as_negative(setup):
    conn = connection.get_conn()
    try:
        owner = repository().claim(conn, setup)
        with pytest.raises(ValueError):
            repository().finish(conn, setup, owner, raw='{"score":100}', model='fixture')
        row = repository().get_reading(conn, setup['news']['news_id'], setup['driver']['object_id'])
        assert row['status'] == 'failed' and row['raw_answer'] == '{"score":100}'
        assert row['answer_json'] is None
    finally:
        conn.close()


def test_only_one_concurrent_worker_can_claim(setup):
    def attempt(_):
        conn = connection.get_conn()
        try:
            return repository().claim(conn, setup)
        finally:
            conn.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        owners = list(pool.map(attempt, range(2)))
    assert sum(owner is not None for owner in owners) == 1


def test_source_cannot_be_rewritten_in_packet(setup):
    conn = connection.get_conn()
    try:
        setup['news']['spans']['s1'] = 'Fabricated source.'
        with pytest.raises(ValueError, match='source'):
            repository().claim(conn, setup)
    finally:
        conn.close()


def test_past_pending_is_protected_even_after_later_negative_answer(setup):
    conn = connection.get_conn()
    start = datetime(2026, 9, 8, tzinfo=timezone.utc).timestamp()
    try:
        owner = repository().claim(conn, setup, now=start)
        repository().finish(conn, setup, owner, raw='{"impacts":[],"limitations":[]}',
                            model='fixture', now=start + 60)
        assert setup['news']['news_id'] in repository().protected_news_ids(
            conn, as_of=datetime.fromtimestamp(start + 30, timezone.utc))
        assert setup['news']['news_id'] not in repository().protected_news_ids(
            conn, as_of=datetime.fromtimestamp(start + 61, timezone.utc))
    finally:
        conn.close()


def test_expired_owner_cannot_finish_reclaimed_task(setup):
    from app.news_policy import GENERATION_LEASE_SECONDS
    conn = connection.get_conn()
    start = datetime(2026, 9, 8, tzinfo=timezone.utc).timestamp()
    reclaimed_at = start + GENERATION_LEASE_SECONDS + 1
    try:
        old = repository().claim(conn, setup, now=start)
        owner = repository().claim(conn, setup, now=reclaimed_at)
        assert old != owner
        with pytest.raises(ValueError, match='claim_not_owned'):
            repository().finish(conn, setup, old, raw=json.dumps(payload()),
                                model='fixture', now=reclaimed_at + 1)
        changed = json.loads(json.dumps(setup))
        changed['news']['material_kind'] = 'changed'
        with pytest.raises(ValueError, match='claimed_input_changed'):
            repository().finish(conn, changed, owner, raw=json.dumps(payload()),
                                model='fixture', now=reclaimed_at + 1)
        repository().finish(conn, setup, owner, raw=json.dumps(payload()),
                            model='fixture', now=reclaimed_at + 2)
        row = repository().get_reading(conn, setup['news']['news_id'], setup['driver']['object_id'])
        assert row['status'] == 'succeeded' and row['attempt_count'] == 2
        assert json.loads(row['history_json'])[0]['status'] == 'expired'
    finally:
        conn.close()
