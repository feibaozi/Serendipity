import json
import pytest

from app.news_policy.navigation import navigate_run
from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder
from app.news_policy.daily import run_daily_news
from datetime import datetime, timezone


@pytest.fixture
def screened(configured, tmp_path):
    conn, _ = configured
    result = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path/'archive',
                            executors=executors(navigation=lambda _: (_ for _ in ()).throw(ConnectionError('defer navigation'))), tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'partial'
    key = conn.execute('SELECT run_key FROM news_screening_run_v2').fetchone()[0]
    return conn, key


def reply(task, disposition='related'):
    objects = list(task['packet']['objects'])
    return {'raw': json.dumps({'groups': [
        {'direction': d, 'path': 'Change -> possible effect', 'condition': 'If applicable', 'objects': objects}
        for d in ('positive', 'negative')] if disposition == 'related' else [],
        'unknown': objects if disposition == 'unknown' else [],
        'excluded': objects if disposition == 'excluded' else []})}


@pytest.mark.parametrize('disposition', ['related', 'unknown', 'excluded'])
def test_frozen_article_projection_and_zero_repeat(screened, disposition):
    conn, key = screened
    calls = []
    def model(task):
        calls.append(task)
        return reply(task, disposition)
    before = [tuple(r) for r in conn.execute('SELECT * FROM standard_text_relation_v2')]
    result = navigate_run(conn, key, transport=model)
    assert result['status'] == 'complete' and len(calls) == 1
    assert result['objects'][0]['disposition'] == disposition
    if disposition == 'related':
        assert len(result['objects'][0]['groups']) == 2
    assert navigate_run(conn, key, transport=lambda _: pytest.fail('repeat'))['llm_calls'] == 0
    assert [tuple(r) for r in conn.execute('SELECT * FROM standard_text_relation_v2')] == before
    card = next(iter(calls[0]['packet']['objects'].values()))
    assert set(card) == {'name','kind','definition','business','limits','links'}


def test_protocol_one_feedback_retry(screened):
    conn, key = screened
    calls = []
    def model(task):
        calls.append(task)
        return {'raw': '{}'} if len(calls) == 1 else reply(task)
    assert navigate_run(conn, key, transport=model)['status'] == 'complete'
    assert len(calls) == 2 and 'validation_feedback' in calls[1]


def test_transport_failure_preserved_then_explicit_resume(screened):
    conn, key = screened
    calls = []
    def fail(task):
        calls.append(task)
        raise ConnectionError('fixture')
    assert navigate_run(conn, key, transport=fail)['status'] == 'pending'
    assert len(calls) == 1
    assert navigate_run(conn, key, transport=reply)['status'] == 'complete'
    assert [r[0] for r in conn.execute('SELECT status FROM news_navigation_job_v2 ORDER BY rowid')][-2:] == ['failed','succeeded']


def test_parallel_article_lease_does_not_call_model(screened):
    import time
    conn, key = screened
    news_id = conn.execute('SELECT news_id FROM news_screening_run_v2 WHERE run_key=?', (key,)).fetchone()[0]
    conn.execute('INSERT INTO news_navigation_lease_v2 VALUES(?,?,?)', (news_id, 'other', time.time()))
    conn.commit()
    assert navigate_run(conn, key, transport=lambda _: pytest.fail('duplicate'))['reason'] == 'navigation_running'


def test_binding_tamper_is_rejected_not_regenerated(screened):
    conn, key = screened
    navigate_run(conn, key, transport=reply)
    conn.execute("UPDATE news_navigation_job_v2 SET bindings_json='{}'")
    conn.commit()
    with pytest.raises(ValueError, match='binding_changed'):
        navigate_run(conn, key, transport=lambda _: pytest.fail('tampered cache regenerated'))


def test_new_graph_only_navigates_new_object_and_freezes_old_pair(screened, world, tmp_path):
    from app.object_graph.repository import create_object
    from app.object_graph.network import read_network, publish_network, NetworkPublication
    from app.object_graph.views import index_profile
    from test_matching_network import write, claim
    conn, key = screened
    first = navigate_run(conn, key, transport=reply)
    from app.news_policy.consumption import consume_run
    assert consume_run(conn, key)['status'] == 'complete'
    old = first['objects'][0]
    snapshot = read_network(conn)
    _, draft = world
    oid = create_object(draft.model_copy(update={'name': 'Another memory product',
        'identity': {'definition': 'another memory product', 'scope': 'independent use'}}))['object']['object_id']
    write(oid, claims=[claim('Memory product for accelerator')])
    index_profile(oid, embedder=Encoder())
    publish_network(conn, NetworkPublication.model_validate({'expected_network_id': snapshot['network_id'],
        'nodes': snapshot['graph']['profiles'] + [{'id': oid, 'terminal': False}], 'edges': []}))
    result = run_daily_news(conn, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path/'rematch',
        executors=executors(navigation=lambda _: (_ for _ in ()).throw(ConnectionError('defer navigation'))), tagger=lambda _: [], encoder=Encoder(), rematch_current_graph=True)
    assert result['status'] == 'partial'
    new_key = conn.execute('SELECT run_key FROM news_screening_run_v2 WHERE run_key!=?', (key,)).fetchone()[0]
    calls = []
    def model(task):
        calls.append(task)
        return reply(task, 'unknown')
    current = navigate_run(conn, new_key, transport=model)
    assert current['status'] == 'complete' and len(calls) == 1
    assert len(calls[0]['packet']['objects']) == 1
    assert next(p for p in current['objects'] if p['object_id'] == old['object_id']) == old
    assert next(p for p in current['objects'] if p['object_id'] == oid)['disposition'] == 'unknown'
