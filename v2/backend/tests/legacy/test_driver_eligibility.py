from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib import import_module
import json
from threading import Event

import pytest

from test_screening_store import world
from app.db import connection
from app.object_graph.market_drivers import load_catalog, register_catalog


@pytest.fixture
def context(world):
    conn=connection.get_conn()
    catalog=load_catalog()
    ids=register_catalog(conn,catalog)
    conn.commit()
    yield conn,world.source['news_id'],catalog,ids
    conn.close()


def module():
    return import_module('app.news_policy.driver_eligibility')


def response(packet, selected=()):
    return {'raw':json.dumps({'decisions':[
        {'driver_key':d['key'],'decision':'include' if d['key'] in selected else 'exclude',
         'reason':'Potential mechanism' if d['key'] in selected else 'No applicable mechanism',
         'news_refs':['s1'] if d['key'] in selected else []}
        for d in packet['drivers']], 'limitations':[]}), 'model':'fixture'}


def ensure(context, executor=None):
    conn,nid,catalog,ids=context
    return module().ensure_eligibility(conn,news_id=nid,catalog=catalog,driver_ids=ids,executor=executor)


def test_without_executor_only_queues_one_batch_and_no_explanations(context):
    first=ensure(context)
    assert first['status']=='queued' and first['record']['attempt_count']==0
    assert len(first['record']['input']['packet']['drivers'])==13
    assert first==ensure(context)
    assert context[0].execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0]==0


def test_one_batch_checks_entire_directory_and_success_is_frozen(context):
    packets=[]
    def execute(task):
        packets.append(task)
        return response(task['packet'],['fomc'])
    first=ensure(context,execute)
    assert first['status']=='succeeded'
    assert len(packets)==1 and len(first['record']['answer']['decisions'])==13
    assert ensure(context,lambda _:pytest.fail('Rejudged'))==first
    assert first['record']['input']['packet']['events']
    assert first['record']['decided_at']>datetime(2026,9,2,tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize('bad',['missing','duplicate','unknown','bad_ref','include_without_ref','score'])
def test_invalid_classification_does_not_become_a_negative(context,bad):
    def execute(task):
        result=response(task['packet'],['fomc'])
        answer=json.loads(result['raw'])
        if bad=='missing': answer['decisions'].pop()
        if bad=='duplicate': answer['decisions'].append(answer['decisions'][0])
        if bad=='unknown': answer['decisions'][0]['driver_key']='not_in_catalog'
        if bad=='score': answer['score']=90
        for d in answer['decisions']:
            if d['driver_key']=='fomc':
                if bad=='bad_ref': d['news_refs']=['invented']
                if bad=='include_without_ref': d['news_refs']=[]
        return {**result,'raw':json.dumps(answer)}
    result=ensure(context,execute)
    assert result['status']=='failed' and result['record']['answer'] is None
    assert result['record']['raw_answer'] and result['record']['error']


def test_failed_attempts_are_explicit_and_bounded(context):
    for _ in range(3):
        assert ensure(context,lambda _:{'raw':'invalid','model':'fixture'})['status']=='failed'
    result=ensure(context,lambda _:pytest.fail('Retry budget exceeded'))
    assert result['record']['attempt_count']==3


def test_source_changed_during_response_is_not_frozen(context):
    def execute(task):
        conn=context[0]
        conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed'")
        conn.commit()
        return response(task['packet'])
    result=ensure(context,execute)
    assert result['status']=='failed' and result['record']['answer'] is None


def test_catalog_change_does_not_silently_rejudge_old_decisions(context):
    first=ensure(context,lambda task:response(task['packet']))
    catalog=context[2].model_copy(deep=True)
    catalog.drivers[0].triggers.append('New trigger')
    changed=module().ensure_eligibility(context[0],news_id=context[1],catalog=catalog,
        driver_ids=context[3],executor=lambda _:pytest.fail('Changed scope rejudged'))
    assert changed['status']=='scope_changed'
    assert changed['record']==first['record']


def test_true_creation_time_and_changed_data_remain_protected(context):
    ensure(context,lambda task:response(task['packet']))
    conn,nid,*_=context
    cutoff=datetime(2026,9,2,tzinfo=timezone.utc)
    assert module().get_eligibility(conn,nid,as_of=cutoff) is None
    assert nid in module().protected_news_ids(conn,as_of=cutoff)
    assert nid not in module().protected_news_ids(conn,as_of=datetime.now(timezone.utc)+timedelta(seconds=1))
    conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed'")
    conn.commit()
    assert nid in module().protected_news_ids(conn,as_of=datetime.now(timezone.utc)+timedelta(seconds=1))


def test_concurrent_workers_only_execute_one_batch(context):
    entered,release=Event(),Event()
    def slow(task):
        entered.set()
        assert release.wait(5)
        return response(task['packet'])
    def worker():
        conn=connection.get_conn()
        try:
            return module().ensure_eligibility(conn,news_id=context[1],catalog=context[2],
                driver_ids=context[3],executor=slow)
        finally: conn.close()
    with ThreadPoolExecutor(max_workers=1) as pool:
        job=pool.submit(worker)
        assert entered.wait(5)
        assert ensure(context,lambda _:pytest.fail('Duplicate batch'))['status']=='running'
        release.set()
        assert job.result()['status']=='succeeded'


def test_stored_answer_tampering_is_not_accepted_as_valid_coverage(context):
    first=ensure(context,lambda task:response(task['packet'],['fomc']))
    changed=first['record']['answer']
    changed['decisions'][0]['reason']='Changed'
    context[0].execute('UPDATE news_driver_eligibility_v2 SET answer_json=?',(json.dumps(changed),))
    context[0].commit()
    with pytest.raises(ValueError,match='eligibility_answer_changed'):
        ensure(context)
    assert context[1] in module().protected_news_ids(context[0],as_of=datetime.now(timezone.utc)+timedelta(seconds=1))


def test_pending_eligibility_prevents_real_cleanup_even_if_old_scopes_are_negative(context):
    from app.data_history.news_lifecycle import _expire_unmatched_news
    from app.news_policy.matching_repository import record_match
    ensure(context)
    context[0].execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    context[0].commit()
    record_match(news_id=context[1],target_type='domain',target_id='fixture',input_hash='fixture',
        text_level='summary',model='fixture',prompt_version='fixture',schema_version='fixture',
        match_result='no_relation',decided_at='2026-09-02T10:00:00+08:00')
    cutoff=datetime.now(timezone.utc)+timedelta(seconds=1)
    result=_expire_unmatched_news(scopes={'domain:fixture':[{'target_type':'domain','target_id':'fixture'}]},
        cutoff=cutoff,source_cutoff=cutoff,driver_object_ids=[])
    assert result['expired_count']==0
