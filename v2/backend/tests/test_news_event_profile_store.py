from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import importlib
import json
from threading import Event
from zoneinfo import ZoneInfo

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection


def store():
    return importlib.import_module('app.news_policy.event_profile_store')


@pytest.fixture
def news(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'source.db')
    return upsert_news_records([{'title':'Source update', 'summary':'An event occurred.',
        'published_at':'2026-09-01T09:00:00+08:00'}], source_id='fixture',
        fetched_at='2026-09-01T11:00:00+08:00')['news_ids'][0]


def good(packet):
    return {'raw':json.dumps({'events':[{'event_id':'e0','category':'other','actors':[],
        'action_text':'An event occurred.','objects':[],'mode':'reported','negated':False,
        'negation_text':'','event_time_text':'','condition_text':'','claim':'An event occurred.',
        'evidence_ids':['s1']}], 'unknowns':[]}), 'model':'fixture'}


def ensure(news, executor=None):
    conn = connection.get_conn()
    try:
        return store().ensure_profile(conn, news_id=news, executor=executor)
    finally:
        conn.close()


def test_without_executor_queues_without_attempt_or_fake_profile(news):
    result = ensure(news)
    assert result['status'] == 'queued'
    assert result['record']['attempt_count'] == 0 and result['record']['profile'] is None


def test_success_is_frozen_and_repeated_days_do_not_reparse(news):
    calls = []
    first = ensure(news, lambda p: calls.append(p) or good(p))
    second = ensure(news, lambda _: pytest.fail('Frozen source was parsed again'))
    assert first['status'] == second['status'] == 'succeeded'
    assert len(calls) == 1 and second['record']['profile'] == first['record']['profile']
    conn = connection.get_conn()
    try:
        assert store().get_profile(conn, news, as_of=datetime(2026,9,2,tzinfo=timezone.utc)) is None
        assert store().get_profile(conn, news, as_of=datetime.now(timezone.utc)+timedelta(seconds=1))['profile']
    finally:
        conn.close()


def test_provider_failure_is_pending_and_explicit_next_attempt_can_succeed(news):
    def fail(_):
        raise RuntimeError('Fixture unavailable')
    first = ensure(news, fail)
    assert first['status'] == 'failed' and first['record']['profile'] is None
    second = ensure(news, good)
    assert second['status'] == 'succeeded' and second['record']['attempt_count'] == 2
    assert len(second['record']['history']) == 2


@pytest.mark.parametrize('already_succeeded', [True, False])
def test_prompt_upgrade_keeps_first_source_input(news, monkeypatch, already_succeeded):
    first = ensure(news, good if already_succeeded else None)
    monkeypatch.setattr(store(), 'VERSION', 'future_source_prompt_fixture')
    monkeypatch.setattr(store(), 'PROMPT', 'Only new articles use this prompt')
    def execute(task):
        assert task['prompt'] == first['record']['prompt_text']
        assert task['packet'] == first['record']['request']
        return good(task)
    result = ensure(news, (lambda _: pytest.fail('Frozen source rejudged')) if already_succeeded else execute)
    assert result['status'] == 'succeeded'
    assert result['record']['prompt_version'] == first['record']['prompt_version']
    assert result['record']['prompt_text'] == first['record']['prompt_text']
    if already_succeeded:
        assert result == first


def test_invalid_raw_is_retained_without_freezing_a_negative(news):
    result = ensure(news, lambda _: {'raw':'{"events":[],"unknowns":[],"score":10}', 'model':'fixture'})
    assert result['status'] == 'failed' and result['record']['profile'] is None
    assert 'score' in result['record']['raw_answer']


def test_concurrent_workers_only_parse_once(news):
    entered, release = Event(), Event()
    calls = []
    def slow(packet):
        calls.append(packet)
        entered.set()
        assert release.wait(5)
        return good(packet)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(ensure, news, slow)
        assert entered.wait(5)
        try:
            second = pool.submit(ensure, news, good).result(timeout=5)
            assert second['status'] == 'running'
        finally:
            release.set()
        assert first.result(timeout=5)['status'] == 'succeeded'
    assert len(calls) == 1


def test_changed_source_requires_explicit_revision_not_silent_rejudgment(news):
    frozen = ensure(news, good)['record']['profile']
    conn = connection.get_conn()
    try:
        conn.execute('UPDATE news_policy_raw_v2 SET summary=? WHERE news_id=?', ('Changed content.', news))
        conn.commit()
    finally:
        conn.close()
    result = ensure(news, lambda _: pytest.fail('Changed source silently rejudged'))
    assert result['status'] == 'source_changed' and result['record']['profile'] == frozen


def test_expired_source_is_not_recreated_or_reparsed(news):
    ensure(news, good)
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM news_policy_raw_v2 WHERE news_id=?', (news,))
        conn.commit()
    finally:
        conn.close()
    assert ensure(news, lambda _: pytest.fail('Expired source parsed'))['status'] == 'source_not_retained'


@pytest.mark.parametrize('state', ['queued','failed','succeeded'])
def test_real_cleanup_protects_unfinished_profile_but_expires_completed_unrelated_text(news, tmp_path, state):
    from app.data_history.news_lifecycle import finalize_news_intake_lifecycle
    from app.news_policy.matching_repository import record_match
    from app.news_policy.driver_eligibility import ensure_eligibility
    from app.object_graph.market_drivers import load_catalog, register_catalog
    if state == 'queued':
        ensure(news)
    elif state == 'failed':
        ensure(news, lambda _: {'raw':'invalid','model':'fixture'})
    else:
        ensure(news, good)
    conn = connection.get_conn()
    try:
        catalog = load_catalog()
        ids = register_catalog(conn, catalog)
        conn.commit()
        if state == 'succeeded':
            ensure_eligibility(conn, news_id=news, catalog=catalog, driver_ids=ids,
                executor=lambda task: {'raw': json.dumps({'decisions': [
                    {'driver_key': d['key'], 'decision': 'exclude', 'reason': 'No mechanism', 'news_refs': []}
                    for d in task['packet']['drivers']], 'limitations': []}), 'model': 'fixture'})
    finally:
        conn.close()
    record_match(news_id=news,target_type='domain',target_id='fixture',input_hash='fixture',
        text_level='summary',model='fixture',prompt_version='fixture',schema_version='fixture',
        match_result='no_relation',decided_at='2026-09-02T10:00:00+08:00')
    now = datetime.now(ZoneInfo('Asia/Shanghai'))
    result = finalize_news_intake_lifecycle(as_of=now.date().isoformat(),cutoff_at=now.isoformat(),
        scopes={'fixture':[{'target_type':'domain','target_id':'fixture'}]},
        driver_object_ids=list(ids.values()),archive_root=tmp_path/'archive')
    assert result['expired_count'] == (1 if state == 'succeeded' else 0)
    conn = connection.get_conn()
    try:
        count = conn.execute('SELECT COUNT(*) FROM news_event_profile_v2').fetchone()[0]
        assert count == (0 if state == 'succeeded' else 1)
    finally:
        conn.close()


def test_source_corrected_during_provider_call_does_not_freeze_stale_result(news):
    def change(packet):
        conn = connection.get_conn()
        try:
            conn.execute('UPDATE news_policy_raw_v2 SET published_at=NULL WHERE news_id=?', (news,))
            conn.commit()
        finally:
            conn.close()
        return good(packet)
    result = ensure(news, change)
    assert result['status'] == 'failed'
    assert result['record']['owner'] is None and result['record']['profile'] is None
    assert 'source_changed_during_interpretation' in result['record']['error']


def test_future_publication_does_not_start_a_model_task(news):
    conn = connection.get_conn()
    try:
        conn.execute('UPDATE news_policy_raw_v2 SET published_at=? WHERE news_id=?',
                     ((datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),news))
        conn.commit()
    finally:
        conn.close()
    assert ensure(news, lambda _: pytest.fail('Future news parsed'))['status'] == 'source_not_available'


@pytest.mark.parametrize('reply', [{'raw':{'unexpected':True},'model':'fixture'},
                                  {'raw':'{"events":[],"unknowns":[]}','model':123}])
def test_bad_executor_shape_fails_and_releases_lease_without_sql_binding_errors(news, reply):
    result = ensure(news, lambda _: reply)
    assert result['status'] == 'failed' and result['record']['profile'] is None
    assert result['record']['owner'] is None
    assert 'source_executor_reply_invalid' in result['record']['error']
    assert result['record']['attempt_count'] == 1


def invalid_phrase():
    reply = good(None)
    body = json.loads(reply['raw'])
    body['events'][0]['objects'] = ['invented object']
    return {**reply, 'raw': json.dumps(body), 'execution': {'usage': {'total_tokens': 11}}}


def test_validation_repair_preserves_both_responses_and_freezes_success(news):
    calls = []
    def execute(task):
        calls.append(task)
        if len(calls) == 1:
            return invalid_phrase()
        assert task['packet'] == calls[0]['packet'] and task['prompt'] == calls[0]['prompt']
        assert task['validation_feedback']['fields'][0]['field'] == 'objects'
        conn = connection.get_conn()
        try:
            checkpoint = store().get_profile(conn, news)
            assert checkpoint['status'] == 'running' and checkpoint['attempt_count'] == 2
            assert checkpoint['history'][0]['status'] == 'failed'
            assert checkpoint['history'][0]['raw_answer'] == invalid_phrase()['raw']
            assert checkpoint['history'][0]['owner'] == checkpoint['owner'] == checkpoint['history'][1]['owner']
        finally:
            conn.close()
        return {**good(task), 'execution': {'usage': {'total_tokens': 22}}}
    result = ensure(news, execute)
    record = result['record']
    assert result['status'] == 'succeeded' and record['attempt_count'] == 2
    assert [h['execution']['usage']['total_tokens'] for h in record['history']] == [11, 22]
    assert ensure(news, lambda _: pytest.fail('Repaired success reasked')) == result
    assert len(calls) == 2


def test_invalid_repair_stops_and_obeys_existing_total_three_call_cap(news):
    calls = []
    execute = lambda task: calls.append(task) or invalid_phrase()
    first = ensure(news, execute)
    assert first['status'] == 'failed' and len(calls) == first['record']['attempt_count'] == 2
    second = ensure(news, execute)
    assert second['status'] == 'failed' and len(calls) == second['record']['attempt_count'] == 3
    assert len(second['record']['history']) == 3
    assert ensure(news, lambda _: pytest.fail('Total cap bypassed'))['status'] == 'failed'


def test_transport_failure_during_repair_is_not_retried(news):
    from app.news_policy.model_transport import ModelTransportError
    calls = []
    def execute(task):
        calls.append(task)
        if len(calls) == 1:
            return invalid_phrase()
        raise ModelTransportError('fixture', [{'http_status': 429}])
    result = ensure(news, execute)
    assert result['status'] == 'failed' and len(calls) == 2
    history = result['record']['history']
    assert history[0]['execution']['usage']['total_tokens'] == 11
    assert history[1]['execution']['attempts'][0]['http_status'] == 429
    assert result['record']['owner'] is None


def test_changed_source_prevents_repair_request(news):
    calls = []
    def execute(task):
        calls.append(task)
        conn = connection.get_conn()
        try:
            conn.execute('UPDATE news_policy_raw_v2 SET summary=? WHERE news_id=?', ('Corrected source.', news))
            conn.commit()
        finally:
            conn.close()
        return invalid_phrase()
    result = ensure(news, execute)
    assert result['status'] == 'failed' and len(calls) == 1
    assert result['record']['error'] == 'source_changed_during_interpretation'


@pytest.mark.parametrize('lost', ['expired', 'new_owner'])
def test_lost_lease_prevents_repair_request(news, lost):
    calls = []
    def execute(task):
        calls.append(task)
        conn = connection.get_conn()
        try:
            if lost == 'expired':
                conn.execute('UPDATE news_event_profile_v2 SET lease_until=0 WHERE news_id=?', (news,))
            else:
                conn.execute('UPDATE news_event_profile_v2 SET owner=? WHERE news_id=?', ('another-worker', news))
            conn.commit()
        finally:
            conn.close()
        return invalid_phrase()
    assert ensure(news, execute)['status'] == 'claim_not_owned'
    assert len(calls) == 1


def test_concurrent_worker_cannot_duplicate_validation_repair(news):
    entered, release = Event(), Event()
    calls = []
    def execute(task):
        calls.append(task)
        if len(calls) == 1:
            return invalid_phrase()
        entered.set()
        assert release.wait(5)
        return good(task)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(ensure, news, execute)
        assert entered.wait(5)
        try:
            assert pool.submit(ensure, news, lambda _: pytest.fail('Concurrent repair')).result(timeout=5)['status'] == 'running'
        finally:
            release.set()
        assert first.result(timeout=5)['status'] == 'succeeded'
    assert len(calls) == 2


def test_interrupted_repair_keeps_first_answer_and_recovers_within_call_cap(news):
    calls = []
    def execute(task):
        calls.append(task)
        if len(calls) == 1:
            return invalid_phrase()
        raise SystemExit('Fixture interruption during correction')
    with pytest.raises(SystemExit):
        ensure(news, execute)
    conn = connection.get_conn()
    try:
        checkpoint = store().get_profile(conn, news)
        assert checkpoint['status'] == 'running' and checkpoint['attempt_count'] == 2
        assert checkpoint['history'][0]['raw_answer'] == invalid_phrase()['raw']
        assert checkpoint['history'][0]['execution']['usage']['total_tokens'] == 11
        conn.execute('UPDATE news_event_profile_v2 SET lease_until=0 WHERE news_id=?', (news,))
        conn.commit()
    finally:
        conn.close()
    recovered = ensure(news, good)
    assert recovered['status'] == 'succeeded' and recovered['record']['attempt_count'] == 3
    assert [h['status'] for h in recovered['record']['history']] == ['failed', 'expired', 'succeeded']
