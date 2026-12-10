from app.news_policy.live_snapshot import publish, read_snapshot

def test_snapshot(tmp_path):
    path=tmp_path/'observation.sqlite3'
    assert read_snapshot(path)['status']=='idle'
    assert not path.exists()
    assert publish(path,'test',[dict(news_id='n',title='test',state='running',slot=1)])
    result=read_snapshot(path)
    assert result['status']=='active'
    assert read_snapshot(path,now=result['updated_at']+16)['status']=='stale'
    assert publish(path,'test',[dict(news_id='n',title='test',state='returned')])
    assert read_snapshot(path)['status']=='finished'

def test_existing_worker_observer(tmp_path):
    import sqlite3
    from contextlib import closing
    from app.news_policy.workflow import NewsWorkflow
    from app.news_policy.live_snapshot import ArticleObserver
    path=tmp_path/'observation.sqlite3'
    observer=ArticleObserver(path,'isolated',[dict(news_id='n',title='test')])
    with closing(sqlite3.connect(tmp_path/'isolated.sqlite3')) as conn:
        conn.execute('PRAGMA journal_mode=WAL')
        workflow=NewsWorkflow(conn,index=None,client=None,article_slots=1,
                              screening_factory=lambda *a,**k:None,observer=observer)
        def process(c,n,*args):
            assert observer.rows['n']['state']=='running'
            return {'news_id':n,'status':'fixture'}
        assert list(workflow.map(['n'],process))[0][1]['status']=='fixture'
    observer.close()
    assert read_snapshot(path)['articles'][0]['state']=='returned'

def test_account_slots_context_and_nonblocking_writer(tmp_path, monkeypatch):
    import threading,time
    from concurrent.futures import ThreadPoolExecutor
    from app.news_policy import live_snapshot
    from app.news_policy.account_pool import AccountPool,AccountLimit
    from app.shared.llm.observation import bind,phase
    entered=threading.Event();release=threading.Event()
    def slow(*args):
        entered.set();release.wait(2);return False
    monkeypatch.setattr(live_snapshot,'publish',slow)
    observer=live_snapshot.ArticleObserver(tmp_path/'obs','batch-real',[])
    assert entered.wait(1)
    start=time.monotonic()
    observer('a','running','worker-a')
    assert time.monotonic()-start<.2
    pool=AccountPool([AccountLimit('account-1',1)])
    first=threading.Event();finish=threading.Event()
    def work(news):
        with bind(observer,news),phase('screening'):
            with pool.lease(timeout=2):
                if news=='a':first.set();finish.wait(1)
    with ThreadPoolExecutor(max_workers=2) as executor:
        a=executor.submit(work,'a');assert first.wait(1)
        b=executor.submit(work,'b')
        deadline=time.monotonic()+1
        while time.monotonic()<deadline:
            with observer.lock:
                waiting=any(v['state']=='waiting' for v in observer.rows.get('b',{}).get('activities',{}).values())
            if waiting:break
            time.sleep(.01)
        assert waiting
        finish.set();a.result();b.result()
    assert pool.active==[0] and pool.occupied==[set()]
    for row in observer.rows.values():
        account=[v for v in row['activities'].values() if v['stage']=='account']
        assert account[0]['state']=='released' and account[0]['request_slot']==1
    release.set();observer.close()
