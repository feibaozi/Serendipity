from datetime import datetime, timezone, timedelta
from importlib import import_module
import json

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.object_graph.views import index_profile
from app.object_graph.market_drivers import load_catalog, register_catalog
from test_matching_network import world, subject, Encoder, publish, write
from test_object_profiles import claim
from test_news_pipeline import source_reply, eligibility_reply


def module():
    return import_module('app.news_policy.daily')


@pytest.fixture
def configured(subject):
    snapshot = publish(subject)['snapshot']
    index_profile(subject, embedder=Encoder())
    conn = connection.get_conn()
    register_catalog(conn, load_catalog())
    conn.commit()
    upsert_news_records([{'title':'Memory', 'summary':'An event occurred.',
        'published_at':'2026-09-01T09:00:00+08:00'}], source_id='fixture')
    yield conn, snapshot
    conn.close()


def executors(**changes):
    values = dict(source=source_reply, eligibility=lambda t:eligibility_reply(t,()),
        shared=lambda _:pytest.fail('No shared qualification'),
        screening=lambda _:{'decision':'include'},
        navigation=navigation_reply)
    values.update(changes)
    return module().NewsExecutors(**values)


def navigation_reply(task):
    return {'raw': json.dumps({'groups': [
        {'direction': direction, 'path': 'Event -> conditional effect', 'condition': 'If applicable',
         'objects': list(task['packet']['objects'])} for direction in ('positive', 'negative')],
        'unknown': [], 'excluded': []}), 'model': 'fixture'}


def run(configured, tmp_path, **changes):
    conn, _ = configured
    return module().run_daily_news(conn, source_cutoff=datetime.now(timezone.utc),
        archive_root=tmp_path/'archive', executors=executors(**changes),
        tagger=lambda _:[], encoder=Encoder())


def test_daily_uses_real_published_runtime_and_reuses_all_success(configured, tmp_path):
    conn, snapshot = configured
    first = run(configured, tmp_path)
    assert first['status'] == 'complete' and first['related_count'] == 1
    assert first['network_id'] == snapshot['network_id']
    saved = [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_job_v2')]
    def no_call(_):
        pytest.fail('First successful judgment repeated')
    second = run(configured, tmp_path, **{stage:no_call for stage in
        ('source','eligibility','shared','screening','navigation')})
    assert second['status'] == 'complete' and second['archived_count'] == 0
    assert saved == [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_job_v2')]
    assert conn.execute('SELECT count(*) FROM standard_text_relation_v2').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM news_standard_reading_v2').fetchone()[0] == 0
    assert first['navigation_contract'] == 'article_navigation_v1'
    assert 'numeric_evaluation' not in first


def test_failed_source_recovers_without_rejudging_success(configured, tmp_path):
    def fail(_):
        raise RuntimeError('fixture transport failure')
    first = run(configured, tmp_path, source=fail)
    assert first['status'] == 'partial' and first['expired_count'] == 0
    second = run(configured, tmp_path)
    assert second['status'] == 'complete'
    assert second['related_count'] == 1


def test_unknown_is_completed_research_not_failure_or_cleanup(configured, tmp_path):
    conn, _ = configured
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    def model(task):
        return {'raw': json.dumps({'groups': [], 'unknown': list(task['packet']['objects']), 'excluded': []})}
    first = run(configured, tmp_path, navigation=model)
    assert first['status'] == 'complete' and first['research_count'] == 1
    assert first['related_count'] == first['expired_count'] == first['archived_count'] == 0
    second = run(configured, tmp_path, navigation=lambda _: pytest.fail('unknown repeated'))
    assert second['status'] == 'complete' and second['research_count'] == 1
    assert conn.execute('SELECT count(*) FROM news_policy_raw_v2').fetchone()[0] == 1


def test_excluded_navigation_can_expire_and_reclaim_text_payload(configured, tmp_path):
    conn, _ = configured
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    def model(task):
        return {'raw': json.dumps({'groups': [], 'unknown': [], 'excluded': list(task['packet']['objects'])})}
    result = run(configured, tmp_path, navigation=model)
    assert result['status'] == 'complete' and result['expired_count'] == 1
    assert conn.execute('SELECT count(*) FROM news_navigation_pair_v2').fetchone()[0] == 0
    assert conn.execute('SELECT count(*) FROM news_navigation_job_v2').fetchone()[0] == 0


def test_graph_rematch_adds_new_object_and_reuses_frozen_judgments(configured, subject, world, tmp_path):
    from app.object_graph.repository import create_object
    from app.object_graph.network import publish_network, NetworkPublication
    conn, initial = configured
    first = run(configured, tmp_path)
    assert first['status'] == 'complete'
    frozen = tuple(conn.execute('SELECT * FROM news_navigation_pair_v2').fetchone())
    upsert_news_records([{'title': 'Unprocessed historical inventory', 'summary': 'An event occurred.',
        'published_at': '2026-09-01T10:00:00+08:00'}], source_id='fixture')
    raw_before = [tuple(r) for r in conn.execute('SELECT * FROM news_policy_raw_v2')]
    _, draft = world
    other = create_object(draft.model_copy(update={'name': 'New memory product',
        'identity': {'definition': 'new memory product', 'scope': 'distinct memory use'}}))['object']['object_id']
    write(other, claims=[claim('Memory product for accelerator')])
    index_profile(other, embedder=Encoder())
    publish_network(conn, NetworkPublication.model_validate({
        'expected_network_id': initial['network_id'], 'edges': [],
        'nodes': [{'id': oid, 'terminal': False} for oid in (subject, other)]}))
    calls = []
    def no_repeat(_):
        pytest.fail('Source and shared eligibility must remain frozen')
    def read(task):
        calls.append(task)
        return navigation_reply(task)
    result = module().run_daily_news(conn, source_cutoff=datetime.now(timezone.utc),
        archive_root=tmp_path/'archive', rematch_current_graph=True,
        executors=executors(source=no_repeat, eligibility=no_repeat, navigation=read),
        tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'complete' and result['selected_count'] == 1
    assert result['source_scope'] == 'current_graph_unresolved'
    assert result['cleanup_authorized'] is False
    assert len(calls) == 1
    assert tuple(conn.execute('SELECT * FROM news_navigation_pair_v2 WHERE object_id=?', (subject,)).fetchone()) == frozen
    assert [tuple(r) for r in conn.execute('SELECT * FROM news_policy_raw_v2')] == raw_before
    assert len(calls[0]['packet']['objects']) == 1
    repeat = module().run_daily_news(conn, source_cutoff=datetime.now(timezone.utc),
        archive_root=tmp_path/'archive', rematch_current_graph=True,
        executors=executors(**{key: no_repeat for key in ('source', 'eligibility', 'shared', 'screening', 'navigation')}),
        tagger=lambda _: [], encoder=Encoder())
    assert repeat['selected_count'] == 0 and repeat['status'] == 'complete'


def test_graph_rematch_does_not_start_unprocessed_historical_inventory(configured, tmp_path):
    conn, _ = configured
    upsert_news_records([{'title': 'Unknown date', 'summary': 'Unresolved publication'}], source_id='fixture')
    result = module().run_daily_news(conn, source_cutoff=datetime.now(timezone.utc),
        archive_root=tmp_path/'archive', rematch_current_graph=True,
        executors=executors(), tagger=lambda _: [], encoder=Encoder())
    assert result['status'] == 'complete'
    assert result['selected_count'] == 0
    assert conn.execute('SELECT COUNT(*) FROM news_event_profile_v2').fetchone()[0] == 0


def test_scope_change_stops_batch_before_cleanup(configured, subject, tmp_path):
    conn, _ = configured
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    def source(task):
        write(subject, 1, [claim('New profile contribution')])
        return source_reply(task)
    result = run(configured, tmp_path, source=source, screening=lambda _:{'decision':'exclude'})
    assert result['status'] == 'scope_changed' and result['expired_count'] == 0
    assert conn.execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 1


def test_missing_runtime_does_not_run_models_or_cleanup(subject, tmp_path):
    conn = connection.get_conn()
    try:
        def fail(_): pytest.fail('Model called before runtime readiness')
        result = module().run_daily_news(conn, source_cutoff=datetime.now(timezone.utc),
            archive_root=tmp_path/'archive', executors=executors(**{stage:fail for stage in
            ('source','eligibility','shared','screening','navigation')}), tagger=lambda _:[])
        assert result['status'] == 'blocked'
        assert result['error_code'] == 'matching_network_not_published'
        assert not (tmp_path/'archive').exists()
    finally:
        conn.close()


def test_scope_is_rechecked_inside_the_final_delete_transaction(configured, subject, tmp_path, monkeypatch):
    conn, _ = configured
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    batch = import_module('app.news_policy.batch')
    original = batch.finalize_news
    def just_before_delete(conn, **context):
        write(subject, 1, [claim('Concurrent contribution before delete')])
        return original(conn, **context)
    monkeypatch.setattr(batch, 'finalize_news', just_before_delete)
    result = run(configured, tmp_path, screening=lambda _:{'decision':'exclude'})
    assert result['expired_count'] == 0
    assert result['status'] != 'complete'
    assert conn.execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 1
