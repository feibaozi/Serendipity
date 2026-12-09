from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib import import_module
import json
from threading import Event
from copy import deepcopy

import pytest

from test_screening_store import world, recall
from app.db import connection
from app.news_policy.screening_store import run_screening
from app.news_policy.traversal import Network


def module():
    return import_module('app.news_policy.standard_readings')


def answer(related=True):
    state = 'satisfied' if related else 'not_satisfied'
    return {'a':{'status':state,'reason':'Potential transmission' if related else 'No support',
        'news_refs':['s1'] if related else [],'fact_refs':[]},
        'b':{'status':'not_satisfied','reason':'No specific evidence provided','news_refs':[],'fact_refs':[]},
        'confidence':'low','evaluations':[
            {'outcome':'Demand may improve','direction':'positive','explanation':'If demand transmits',
             'news_refs':['s1'],'fact_refs':[]},
            {'outcome':'Costs may increase','direction':'negative','explanation':'If costs transmit',
             'news_refs':['s1'],'fact_refs':[]}] if related else [],'limitations':[]}


def reply(task):
    return {'raw':json.dumps(answer()),'model':'fixture'}


@pytest.fixture
def run_key(world):
    conn = connection.get_conn()
    try:
        result = run_screening(conn,network=world,recall=recall(world),executor=lambda _:{'decision':'include'})
        return result['check_coverage']['run_key']
    finally: conn.close()


def ensure(run_key,object_id='a',executor=None):
    conn = connection.get_conn()
    try:
        return module().ensure_reading(conn,run_key=run_key,object_id=object_id,executor=executor)
    finally: conn.close()


def test_only_completed_persisted_handoff_can_queue(world):
    conn = connection.get_conn()
    try:
        pending = run_screening(conn,network=world,recall=recall(world))
        with pytest.raises(ValueError):
            module().ensure_reading(conn,run_key=pending['check_coverage']['run_key'],object_id='a')
    finally: conn.close()


def test_queued_has_no_answer_or_attempt_and_unknown_target_is_rejected(run_key):
    result = ensure(run_key)
    assert result['status'] == 'queued' and result['answer'] is None and result['attempt_count'] == 0
    with pytest.raises(ValueError): ensure(run_key,'not-in-handoff')


def test_first_success_preserves_opposing_outcomes_citations_and_publication_origin(run_key):
    first = ensure(run_key,executor=reply)
    second = ensure(run_key,executor=lambda _:pytest.fail('Repeated successful reading'))
    assert first == second and first['status'] == 'succeeded'
    assert first['relation_level'] == 'ordinary'
    assert [item['direction'] for item in first['answer']['evaluations']] == ['positive','negative']
    assert first['published_at'] == first['input']['decay_origin'] == '2026-09-01T09:00:00+08:00'
    assert first['citations']['s1']['text'] == 'An event occurred.'
    assert first['decided_at'] > datetime(2026,9,2,tzinfo=timezone.utc).timestamp()
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM catalyst_event_v2').fetchone()[0] == 0
    finally: conn.close()


def test_unrelated_success_is_frozen_not_rejudged(run_key):
    first = ensure(run_key,executor=lambda _:{'raw':json.dumps(answer(False)),'model':'fixture'})
    assert first['relation_level'] == 'unrelated'
    assert ensure(run_key,executor=lambda _:pytest.fail('Negative was rejudged')) == first


def test_prompt_upgrade_retries_failed_job_with_its_original_input(run_key, monkeypatch):
    first = ensure(run_key, executor=lambda _: {'raw': 'invalid json', 'model': 'fixture'})
    m = module()
    monkeypatch.setattr(m, 'PROMPT_VERSION', 'future_prompt_fixture')
    monkeypatch.setattr(m, 'COMMON_PROMPT', 'Only new jobs use this prompt')
    def recover(task):
        feedback = task.pop('validation_feedback')
        assert feedback['error'].startswith('JSONDecodeError:')
        assert task == first['input']
        return reply(task)
    recovered = ensure(run_key, executor=recover)
    assert recovered['status'] == 'succeeded' and recovered['attempt_count'] == 2
    assert recovered['input'] == first['input']
    newer = ensure(run_key, 'b')
    assert newer['prompt_version'] == 'future_prompt_fixture'
    assert newer['input']['prompt'] == 'Only new jobs use this prompt'


@pytest.mark.parametrize('mode',['bad_json','unknown_ref','duplicate_key','invalid_model'])
def test_invalid_answer_is_failed_with_raw_not_frozen_negative(run_key,mode):
    def bad(_):
        raw = json.dumps(answer())
        if mode == 'bad_json': raw = 'not json'
        if mode == 'unknown_ref': raw = raw.replace('s1','invented')
        if mode == 'duplicate_key': raw = raw.replace('"confidence": "low"','"confidence": "low", "confidence": "high"')
        return {'raw':raw,'model':{} if mode=='invalid_model' else 'fixture'}
    failed = ensure(run_key,executor=bad)
    assert failed['status'] == 'failed' and failed['answer'] is None and failed['raw_answer']
    assert failed['relation_level'] is None
    fixed = ensure(run_key,executor=reply)
    assert fixed['status'] == 'succeeded' and fixed['attempt_count'] == 2


def test_retry_cap_is_explicit_and_transport_failure_not_unrelated(run_key):
    def fail(_): raise RuntimeError('fixture transport')
    for _ in range(3): assert ensure(run_key,executor=fail)['status'] == 'failed'
    assert ensure(run_key,executor=lambda _:pytest.fail('Exceeded attempts'))['attempt_count'] == 3


def test_failed_shape_repair_is_not_repeated_indefinitely(run_key):
    def invalid(_):
        return {'raw': json.dumps({**answer(), 'type': 'json_object'}), 'model': 'fixture'}
    assert ensure(run_key, executor=invalid)['status'] == 'failed'
    second = ensure(run_key, executor=invalid)
    assert second['status'] == 'failed' and second['attempt_count'] == 2
    final = ensure(run_key, executor=lambda _: pytest.fail('Only one shape repair'))
    assert final['attempt_count'] == 2


def test_concurrent_workers_only_call_executor_once(run_key):
    entered,release = Event(),Event()
    calls = []
    def slow(task):
        calls.append(task)
        entered.set()
        assert release.wait(5)
        return reply(task)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(ensure,run_key,'a',slow)
        assert entered.wait(5)
        current = ensure(run_key,executor=lambda _:pytest.fail('Duplicate owner'))
        assert current['status'] == 'running'
        release.set()
        assert first.result()['status'] == 'succeeded'
    assert len(calls) == 1


def test_source_change_during_reading_does_not_freeze_stale_result(world,run_key):
    def change(task):
        conn = connection.get_conn()
        conn.execute('UPDATE news_policy_raw_v2 SET summary=? WHERE news_id=?',('Changed',world.source['news_id']))
        conn.commit()
        conn.close()
        return reply(task)
    result = ensure(run_key,executor=change)
    assert result['status'] == 'failed' and result['answer'] is None
    assert 'source' in result['error']


def test_actual_availability_cutoff_does_not_rebase_decay(world,run_key):
    result = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        assert module().get_reading(conn,world.source['news_id'],'a',
            as_of=datetime(2026,9,2,tzinfo=timezone.utc)) is None
        assert module().get_reading(conn,world.source['news_id'],'a',
            as_of=datetime.now(timezone.utc)+timedelta(seconds=1)) == result
        assert world.source['news_id'] in module().protected_news_ids(conn,as_of=datetime.now(timezone.utc)+timedelta(seconds=1))
    finally: conn.close()


def test_run_summary_reports_missing_and_failed_instead_of_whole_success(run_key):
    ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        result = module().read_run(conn,run_key)
        assert result['status'] == 'pending' and len(result['readings']) == 2
        assert {r['status'] for r in result['readings']} == {'succeeded','missing'}
    finally: conn.close()


@pytest.mark.parametrize('initially_succeeded',[True,False])
def test_new_path_to_same_object_does_not_replace_first_input(world,run_key,initially_succeeded):
    first = ensure(run_key,'b',executor=reply if initially_succeeded else None)
    graph = deepcopy(world.graph)
    graph['edges'].append({**graph['edges'][0],'id':'ab2','mechanism':'Another independent path'})
    net = Network(graph,world.profiles,world.source,world.events)
    conn = connection.get_conn()
    try:
        new = run_screening(conn,network=net,recall=recall(net),executor=lambda _:{'decision':'include'})
        new_key = new['check_coverage']['run_key']
        def execute(task):
            assert task == first['input']
            return reply(task)
        result = module().ensure_reading(conn,run_key=new_key,object_id='b',
            executor=(lambda _:pytest.fail('Repeated successful object')) if initially_succeeded else execute)
        assert result['status'] == 'succeeded' and result['run_key'] == run_key
        assert conn.execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0] == 1
    finally: conn.close()


def test_expired_worker_cannot_override_new_owner(run_key,monkeypatch):
    m = module()
    now = m.time.time()
    def slow(task):
        monkeypatch.setattr(m.time,'time',lambda:now+m.GENERATION_LEASE_SECONDS+1)
        replacement = ensure(run_key,executor=reply)
        assert replacement['status'] == 'succeeded' and replacement['attempt_count'] == 2
        return {'raw':json.dumps(answer(False)),'model':'stale-worker'}
    result = ensure(run_key,executor=slow)
    assert result['relation_level'] == 'ordinary' and result['model'] == 'fixture'
    assert result['history'][0]['status'] == 'expired'


def test_authorized_source_delete_does_not_leave_duplicate_article_snapshot(world,run_key):
    ensure(run_key,executor=lambda _:{'raw':json.dumps(answer(False)),'model':'fixture'})
    conn = connection.get_conn()
    try:
        # Direct database deletion tests FK cleanup only, not lifecycle authorization.
        conn.execute('DELETE FROM news_policy_raw_v2 WHERE news_id=?',(world.source['news_id'],))
        conn.commit()
        assert conn.execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0] == 0
    finally: conn.close()
