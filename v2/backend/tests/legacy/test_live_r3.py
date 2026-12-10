from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from importlib import import_module
import threading

from app.news_policy.live_snapshot import ArticleObserver, observe_batch, read_snapshot
from app.shared.llm.observation import bind, emit
from test_news_batch import world, setup, call


def test_collection_records_only_committed_callback_and_resumes_same_batch(tmp_path, monkeypatch):
    collect=import_module('app.data_history.news_incremental')
    monkeypatch.setattr(collect,'datahubco_news_settings',lambda:{'api_key':'fixture'})
    monkeypatch.setattr(collect,'tushare_relay_settings',lambda:{})
    order=[]
    def adapter(**kwargs):
        order.append(kwargs['source_id'])
        if len(order)==2:
            raise RuntimeError('fixture source failure')
        kwargs['on_news_ids'](['n'])
        return {'status':'succeeded','news_ids':['n'],'written_count':1}
    monkeypatch.setattr(collect,'import_datahubco_news_incremental',adapter)
    path=tmp_path/'observation.sqlite3'
    ownership=[]
    with observe_batch(path,'run','collection'):
        result=collect.collect_news_incremental(cutoff_at='fixture',on_news_ids=ownership.extend)
    saved=read_snapshot(path)
    assert result['status']=='partial' and ownership==['n']
    assert saved['status']=='awaiting_processing'
    assert [a['news_id'] for a in saved['articles']]==['n']
    assert all(a['news_id'] is not None for a in saved['articles'])
    assert order==['akshare_news/news_cctv','datahubco/news']
    assert saved['batch_activities']['collect:datahubco/news']['outcome']=='failed'
    with observe_batch(path,'run','processing_batch') as observer:
        assert observer.rows['n']['state']=='collected'
        observer('n','running','fixture')
        observer('n','returned','fixture')
        emit('batch_outcome','batch_outcome','returned',outcome='partial')
    saved=read_snapshot(path)
    assert saved['status']=='finished'
    assert saved['batch_activities']['batch_outcome']['outcome']=='partial'
    assert 'collect:datahubco/news' in saved['batch_activities']
    with observe_batch(path,'different','collection') as observer:
        assert not observer.rows and not any(k.startswith('collect:') for k in observer.batch_activities)


def test_failed_ownership_does_not_create_article(tmp_path, monkeypatch):
    collect=import_module('app.data_history.news_incremental')
    monkeypatch.setattr(collect,'datahubco_news_settings',lambda:{})
    monkeypatch.setattr(collect,'tushare_relay_settings',lambda:{})
    monkeypatch.setattr(collect,'import_datahubco_news_incremental',lambda **kw:kw['on_news_ids'](['n']))
    def fail(_):raise RuntimeError('ownership failed')
    path=tmp_path/'observation.sqlite3'
    with observe_batch(path,'run','collection'):
        assert collect.collect_news_incremental(cutoff_at='fixture',on_news_ids=fail)['status']=='failed'
    assert read_snapshot(path)['articles']==[]


def test_scheduler_collection_uses_real_run_identity(tmp_path, monkeypatch):
    from app.scheduler import runs
    from app.db import connection
    monkeypatch.setattr(connection,'get_v2_db_path',lambda:tmp_path/'business.sqlite3')
    def collect(**kwargs):
        emit('source','collection_source','returned',outcome='empty')
        return {'status':'empty'}
    monkeypatch.setattr(runs,'collect_news_incremental',collect)
    result=runs._run_datahubco_news_daily_update({'end_date':'2026-09-01'},observation_batch_id='actual-run-id')
    assert result['status']=='succeeded'
    snapshot=read_snapshot(tmp_path/'news_observation.sqlite3')
    assert snapshot['batch_id']=='actual-run-id'
    assert snapshot['batch_activities']['source']['outcome']=='empty'
    assert not (tmp_path/'business.sqlite3').exists()


def test_empty_batch_and_interrupted_closeout(tmp_path):
    import pytest
    path=tmp_path/'observation.sqlite3'
    with observe_batch(path,'empty','processing_batch'):
        emit('batch_outcome','batch_outcome','returned',outcome='complete')
    assert read_snapshot(path)['status']=='finished'
    with pytest.raises(RuntimeError), observe_batch(path,'failed','processing_batch'):
        emit('closeout','batch_closeout','running')
        raise RuntimeError('fixture')
    snapshot=read_snapshot(path)
    assert snapshot['status']=='interrupted'
    assert snapshot['batch_activities']['closeout']['state']=='interrupted'
    assert not snapshot['articles']


def test_recall_channel_outcomes_do_not_invent_event_queries(tmp_path):
    from test_targeted_recall import engine, material, Encoder
    observer=ArticleObserver(tmp_path/'observation.sqlite3','recall',[])
    with bind(observer,'n'):
        result=engine().recall(material('GPU server memory'),None,encoder=Encoder())
    observer.close()
    activities=observer.rows['n']['activities']
    assert result['retrieval_status']=='complete'
    assert activities['recall:vector_event']['outcome']=='not_applicable'
    assert activities['recall:vector_raw']['outcome']=='complete'


def test_batch_closeout_and_branch_join_are_actual_results(world, setup, tmp_path):
    observer=ArticleObserver(tmp_path/'observation.sqlite3','batch',[])
    with bind(observer,None):
        result=call(world,setup,tmp_path,news_ids=[world.source['news_id']])
    observer.close()
    snapshot=read_snapshot(tmp_path/'observation.sqlite3')
    activities=snapshot['articles'][0]['activities']
    assert activities['branch_join']['state']=='returned'
    assert activities['article_outcome']['outcome']==result['items'][0]['processing']['status']
    assert activities['closeout']['action']=='retain'
    assert activities['closeout']['reason']=='explicit_scope_no_cleanup'
    assert snapshot['batch_activities']['closeout']['outcome']==result['status']


def test_shared_join_waits_without_changing_concurrency(world, setup, tmp_path, monkeypatch):
    routing=import_module('app.news_policy.routing')
    started=threading.Event();release=threading.Event()
    def shared(*args,**kwargs):
        started.set();assert release.wait(3)
        return {'status':'pending','jobs':[],'unresolved_driver_keys':['fixture']}
    monkeypatch.setattr(routing,'_dispatch_shared',shared)
    observer=ArticleObserver(tmp_path/'observation.sqlite3','batch',[])
    conn,catalog,ids,index=setup
    news={k:v for k,v in world.source.items() if k!='text_level'}
    news.update(source='fixture',material_kind='news')
    def targeted():
        assert started.wait(3)
        release.set()
        return {'news_id':world.source['news_id'],'status':'complete'}
    with ThreadPoolExecutor(max_workers=1) as pool, bind(observer,world.source['news_id']):
        result=routing.dispatch_channels(conn,news=news,catalog=catalog,driver_ids=ids,
            proposed_driver_keys=[],targeted=targeted,
            shared_submit=lambda work:pool.submit(copy_context().run,work,None))
    observer.close()
    assert result['targeted']['status']=='complete' and result['shared']['status']=='pending'
    activity=observer.rows[world.source['news_id']]['activities']['branch_join']
    assert activity['state']=='returned' and activity['shared_status']=='pending'
