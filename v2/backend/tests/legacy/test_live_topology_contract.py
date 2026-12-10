"""No model calls, only temporary observation stores and existing executor fixtures."""
from contextlib import closing
import json
import socket
import sqlite3

import pytest
from app.shared.llm.observation import bind,phase,send,register_sources,WorkerPoolObserver,CapacityObserver
from app.news_policy.account_pool import AccountPool,AccountLimit
from app.news_policy.live_snapshot import ArticleObserver,read_snapshot


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def deny(*args,**kwargs):raise AssertionError('network forbidden in observation tests')
    monkeypatch.setattr(socket.socket,'connect',deny)


def test_idle_has_fixed_business_routes_but_no_guessed_capacity(tmp_path):
    path=tmp_path/'not-created.sqlite'
    result=read_snapshot(path)
    graph=result['topology']
    assert not path.exists() and result['writes_performed'] is False
    assert len(graph['edges'])==11 and graph['resources']=={}
    assert graph['capacity_status']=='unknown'
    assert graph['collection']['sources'] is None
    assert all(c['independent_timing'] is False for c in graph['recall_channels'])
    assert all(e['capacity'] is None for e in graph['edges'])


def test_shared_resource_registered_once_and_links_survive_terminal_update(tmp_path):
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    pool=AccountPool([AccountLimit('account-1',2)],provider='fixture')
    try:
        for stage in ('source','navigation'):
            with bind(obs,'news'),phase(stage) as owner:
                with pool.lease(timeout=1):
                    assert send(lambda:7)==7
                activities=obs.rows['news']['activities']
                call=next(v for v in activities.values() if v['stage']=='http' and v['parent_activity_id']==owner)
                lease=activities[call['lease_id']]
                assert lease['stage']=='account' and lease['state']=='released'
                assert lease['parent_activity_id']==owner
                assert lease['first_wait_at']<=lease['started_at']<=lease['finished_at']
                assert activities[owner]['parent_activity_id'] is None
                assert call['pool_id']==pool.observation_id and call['request_slot']==1
    finally:obs.close()
    data=read_snapshot(tmp_path/'obs')
    resources=data['topology']['resources']
    assert len(resources)==1
    row=resources[pool.observation_id]
    assert row['capacity']==2 and row['stages']==['navigation','source']
    assert row['availability']=='not_checked'


def test_same_account_pool_cache_does_not_multiply_capacity(tmp_path):
    from app.news_policy.model_transport import account_pool
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    try:
        with bind(obs,None):
            a=account_pool('deepseek',['fixture-secret-a','fixture-secret-b'])
            b=account_pool('deepseek',['fixture-secret-a','fixture-secret-b'])
        assert a is b
        assert len(obs.resources)==1
        assert obs.resources[a.observation_id]['capacity']==32
        assert 'fixture-secret' not in json.dumps(obs.resources)
    finally:obs.close()


def test_unknown_capacity_and_metadata_secret_filter(tmp_path):
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    try:
        with bind(obs,None):CapacityObserver('unknown').register()
        obs.register_resource('safe',kind='account_pool',capacity=2,api_key='secret',
            accounts=[dict(account_alias='A',capacity=2,api_key='secret')])
        assert any(v['capacity_status']=='unknown' for v in obs.resources.values())
        assert 'secret' not in json.dumps(obs.resources)
    finally:obs.close()


def test_generic_slot_registers_its_actual_capacity_and_rate(tmp_path):
    from app.shared.llm.key_pool import KeySlot
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    slot=KeySlot('fixture-slot','fixture-model',max_concurrency=3,requests_per_minute=17)
    try:
        with bind(obs,'news'):
            assert slot.acquire(.1)
            slot.release()
        row=obs.resources[slot._observation.id]
        assert row['capacity']==3 and row['configured_enabled'] is True
        assert row['accounts'][0]['requests_per_minute']==17
        assert row['availability']=='not_checked'
    finally:obs.close()


def test_sources_registered_before_any_collection_task(tmp_path,monkeypatch):
    from app.data_history import news_incremental as module
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    monkeypatch.setattr(module,'datahubco_news_settings',lambda:{'api_key':'fixture'})
    monkeypatch.setattr(module,'tushare_relay_settings',lambda:{})
    visited=[]
    def fake(**kwargs):
        assert obs.sources==['akshare_news/news_cctv','datahubco/news']
        visited.append(kwargs['source_id'])
        return {'status':'empty'}
    monkeypatch.setattr(module,'import_datahubco_news_incremental',fake)
    try:
        with bind(obs,None):module.collect_news_incremental(cutoff_at='fixture')
        assert visited==obs.sources
    finally:obs.close()


def test_shared_worker_queue_slot_and_nested_stage(tmp_path):
    from app.news_policy.workflow import NewsWorkflow
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    try:
        with closing(sqlite3.connect(tmp_path/'business.sqlite')) as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            workflow=NewsWorkflow(conn,index=None,client=None,article_slots=1,observer=obs,
                                  screening_factory=lambda *a,**k:None)
            def process(c,n,screening,submit):
                def shared(c):
                    with phase('shared_eligibility'):
                        return send(lambda:9)
                assert submit(shared).result()==9
                return {'status':'fixture'}
            with bind(obs,None):list(workflow.map(['news'],process))
        activities=obs.rows['news']['activities']
        workers=[v for v in activities.values() if v['stage']=='worker']
        assert {v['worker_role'] for v in workers}=={'article','shared'}
        assert all(v['state']=='returned' and v['worker_slot']==1 for v in workers)
        child=next(v for v in activities.values() if v['stage']=='shared_eligibility')
        assert activities[child['parent_activity_id']]['worker_role']=='shared'
        assert child['worker_pool_id']==activities[child['parent_activity_id']]['worker_pool_id']
        assert sorted(v['capacity'] for v in obs.resources.values())==[1,16,32]
    finally:obs.close()


def test_worker_failure_releases_context_without_changing_exception(tmp_path):
    from app.shared.llm.observation import parent_activity,resource
    obs=ArticleObserver(tmp_path/'obs','batch',[])
    worker=WorkerPoolObserver('fixture',1)
    try:
        with bind(obs,'news'):
            worker.queued('task')
            with pytest.raises(ValueError,match='business failure'):
                worker.run('task',lambda:(_ for _ in ()).throw(ValueError('business failure')))
            assert parent_activity.get() is None and resource.get()=={}
        assert obs.rows['news']['activities']['task']['state']=='failed'
    finally:obs.close()


def test_resumed_catalog_does_not_claim_old_pool_is_current(tmp_path):
    path=tmp_path/'obs'
    obs=ArticleObserver(path,'batch',[])
    obs.register_resource('old',kind='worker_pool',capacity=2)
    obs.close()
    resumed=ArticleObserver(path,'batch',[],resume=True)
    try:
        assert resumed.resources['old']['registration_status']=='previous_observation'
        resumed.register_resource('old',kind='worker_pool',capacity=2)
        assert resumed.resources['old']['registration_status']=='current_execution'
    finally:resumed.close()
