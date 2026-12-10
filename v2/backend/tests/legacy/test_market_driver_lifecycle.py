import json
from datetime import datetime
from unittest.mock import patch

import pytest

from app.data_history import news_lifecycle
from app.data_history.news import upsert_news_records
from app.db import connection
from app.evidence.repository import create_evidence_relation, upsert_raw_evidence
from app.news_policy import driver_repository as repo
from app.news_policy.market_drivers import make_packet
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.driver_eligibility import ensure_eligibility
from app.news_policy.matching_repository import record_match
from app.object_graph.market_drivers import load_catalog, register_catalog


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'lifecycle.db')
    connection.init_db()
    conn = connection.get_conn()
    try:
        ids = register_catalog(conn, load_catalog())
        conn.commit()
    finally:
        conn.close()
    return ids, tmp_path


def source(world, name):
    ids, _ = world
    article = {'title': name, 'summary': 'A policy statement.',
               'published_at': '2026-09-01T09:00:00+08:00'}
    nid = upsert_news_records([article], source_id='fixture',
        fetched_at='2026-09-01T10:00:00+08:00')['news_ids'][0]
    conn=connection.get_conn()
    try:
        # This fixture's whole pipeline ran before its explicit historical cleanup.
        with patch('time.time',return_value=datetime.fromisoformat('2026-09-02T09:00:00+08:00').timestamp()):
            ensure_profile(conn,news_id=nid,executor=lambda _:{'raw':'{"events":[],"unknowns":[]}','model':'fixture'})
            ensure_eligibility(conn,news_id=nid,catalog=load_catalog(),driver_ids=ids,
                executor=lambda task:{'raw':json.dumps({'decisions':[
                    {'driver_key':d['key'],'decision':'include' if d['key']=='pboc' else 'exclude',
                     'reason':'Fixture scope','news_refs':['s1'] if d['key']=='pboc' else []}
                    for d in task['packet']['drivers']],'limitations':[]}), 'model':'fixture'})
    finally: conn.close()
    driver = next(d for d in load_catalog().drivers if d.key == 'pboc')
    return make_packet({'news_id': nid, 'published_at': article['published_at'],
        'source': 'fixture', 'material_kind': 'summary',
        'spans': {'s0': name, 's1': article['summary']}}, driver, ids['pboc'])


def decide(packet, state):
    conn = connection.get_conn()
    now = datetime.fromisoformat('2026-09-02T10:00:00+08:00').timestamp()
    try:
        owner = repo.claim(conn, packet, now=now)
        if state == 'running':
            return
        if state == 'failed':
            repo.finish(conn, packet, owner, error='fixture-failure', model='fixture', now=now+1)
            return
        impacts = [] if state == 'negative' else [{'outcome': 'Financing expectations may improve',
            'direction': 'positive', 'markets': ['CN_A'], 'mechanism': 'Policy channel',
            'conditions': ['If implemented'], 'news_refs': ['s1'], 'horizon': 'Conditional'}]
        repo.finish(conn, packet, owner, raw=json.dumps({'impacts': impacts, 'limitations': []}),
                    model='fixture', now=now+1)
    finally:
        conn.close()


def finalize(world, **kwargs):
    ids, root = world
    return news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25',
        cutoff_at='2026-09-25T18:00:00+08:00', scopes={},
        driver_object_ids=list(ids.values()), archive_root=root / 'archive', **kwargs)


@pytest.mark.parametrize('state', ['positive', 'running', 'failed', 'missing'])
def test_shared_or_unresolved_news_survives_real_cleanup_without_domains(world, state):
    packet = source(world, state)
    if state != 'missing':
        decide(packet, state)
    result = finalize(world)
    assert result['status'] == 'succeeded' and result['expired_count'] == 0
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?',
                            (packet['news']['news_id'],)).fetchone()
        assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM domain_node_binding_v2').fetchone()[0] == 0
        archived = conn.execute('SELECT COUNT(*) FROM news_archive_index_v2').fetchone()[0]
        assert archived == (1 if state == 'positive' else 0)
    finally:
        conn.close()


def test_completed_negative_can_expire_and_keeps_frozen_judgment(world):
    packet = source(world, 'negative')
    decide(packet, 'negative')
    result = finalize(world)
    assert result['expired_count'] == 1
    conn = connection.get_conn()
    try:
        assert not conn.execute('SELECT 1 FROM news_policy_raw_v2').fetchone()
        assert repo.get_reading(conn, packet['news']['news_id'], packet['driver']['object_id'])['status'] == 'succeeded'
        assert repo.claim(conn, packet) is None
    finally:
        conn.close()


def test_partial_driver_scope_cannot_authorize_deletion_after_old_negative(world):
    packet = source(world, 'expanded scope')
    decide(packet, 'negative')
    ids, root = world
    result = news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25',
        cutoff_at='2026-09-25T18:00:00+08:00', scopes={},
        driver_object_ids=[ids['pboc'], ids['fomc']], archive_root=root / 'archive')
    assert result['expired_count'] == 0 and result['cleanup_status']=='failed'
    assert 'complete_current_driver_scope_required' in result['errors'][0]


def test_empty_scope_is_not_proof_of_completed_processing(world):
    _, root = world
    result = news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25',
        scopes={}, driver_object_ids=[], archive_root=root / 'archive')
    assert result['cleanup_status'] == 'failed' and result['expired_count'] == 0
    assert 'complete_current_driver_scope_required' in result['errors'][0]


def test_unregistered_catalog_fails_closed_without_expiration(world):
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM standard_object_v2')
        conn.commit()
    finally:
        conn.close()
    result = news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25', scopes={})
    assert result['status'] == 'partial' and result['cleanup_status'] == 'failed'
    assert result['expired_count'] == 0
    assert 'driver_catalog_not_registered' in result['errors'][0]


@pytest.mark.parametrize('ordinary', ['missing', 'failed', 'direct', 'no_relation'])
def test_both_channels_must_finish_negative_before_expiration(world, ordinary):
    packet = source(world, ordinary)
    decide(packet, 'negative')
    if ordinary != 'missing':
        relation_id = None
        if ordinary == 'direct':
            evidence_id = upsert_raw_evidence(evidence_type='news_policy_article', source_id='fixture',
                title=packet['news']['spans']['s0'], summary=packet['news']['spans']['s1'],
                published_at=packet['news']['published_at'],
                llm_extract={'source_news_id': packet['news']['news_id']})
            relation_id = create_evidence_relation(evidence_id=evidence_id, target_type='domain',
                target_id='solar_pv', relation_type='mentions', match_method='rule')['relation_id']
        record_match(news_id=packet['news']['news_id'], target_type='domain', target_id='solar_pv',
            input_hash='fixture', text_level='summary', model='fixture', prompt_version='fixture',
            schema_version='fixture', error='failure' if ordinary == 'failed' else None,
            match_result=None if ordinary == 'failed' else ordinary,
            relation_id=relation_id,
            decided_at=None if ordinary == 'failed' else '2026-09-02T10:00:00+08:00')
    ids, root = world
    result = news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25',
        cutoff_at='2026-09-25T18:00:00+08:00',
        scopes={'domain:solar_pv': [{'target_type': 'domain', 'target_id': 'solar_pv'}]},
        driver_object_ids=list(ids.values()), archive_root=root / 'archive')
    assert result['expired_count'] == (1 if ordinary == 'no_relation' else 0)


def test_positive_outside_required_driver_subset_still_protects(world):
    packet = source(world, 'outside selected scope')
    decide(packet, 'positive')
    _, root = world
    result = news_lifecycle.finalize_news_intake_lifecycle(as_of='2026-09-25',
        cutoff_at='2026-09-25T18:00:00+08:00',
        scopes={'domain:lab': [{'target_type': 'domain', 'target_id': 'lab'}]},
        driver_object_ids=[], archive_root=root / 'archive')
    assert result['expired_count'] == 0 and result['shared_article_count'] == 1


def test_later_negative_answer_does_not_authorize_earlier_cleanup(world):
    packet = source(world, 'decision cutoff')
    conn = connection.get_conn()
    timestamp = datetime.fromisoformat('2026-09-25T18:00:00+08:00').timestamp()
    try:
        owner = repo.claim(conn, packet, now=timestamp-60)
        repo.finish(conn, packet, owner, raw='{"impacts":[],"limitations":[]}',
                    model='fixture', now=timestamp+0.000001)
    finally:
        conn.close()
    assert finalize(world)['expired_count'] == 0


def test_raw_deletion_and_tombstone_rollback_together(world):
    packet = source(world, 'rollback')
    decide(packet, 'negative')
    conn = connection.get_conn()
    try:
        conn.execute("CREATE TRIGGER prevent_expiration BEFORE UPDATE ON news_intake_state_v2 "
                     "WHEN NEW.lifecycle_status='expired' BEGIN SELECT RAISE(ABORT,'fixture'); END")
        conn.commit()
    finally:
        conn.close()
    result = finalize(world)
    assert result['cleanup_status'] == 'failed'
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT 1 FROM news_policy_raw_v2').fetchone()
        assert conn.execute('SELECT lifecycle_status FROM news_intake_state_v2').fetchone()[0] == 'active'
    finally:
        conn.close()
