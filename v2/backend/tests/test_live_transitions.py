"""No external clients: observation contracts exercised with frozen fixture replies."""
import pytest
import requests
from app.news_policy.live_snapshot import ArticleObserver, read_snapshot
from app.shared.llm.observation import bind, attempt, transition, send
from test_news_event_profile_store import news, ensure, good
from test_article_navigation import screened, reply, configured, world, subject


@pytest.fixture
def observer(tmp_path):
    value=ArticleObserver(tmp_path/'observation.sqlite3','isolated',[])
    yield value
    value.close()


def events(observer):
    with observer.lock:
        return observer._transitions()['events']


def test_source_failure_resume_resolution_and_frozen_success(observer,news):
    calls=[]
    def fail(_):
        calls.append('failed')
        raise RuntimeError('private error text')
    with bind(observer,news):
        assert ensure(news,fail)['status']=='failed'
        assert ensure(news,lambda task: calls.append('success') or good(task))['status']=='succeeded'
        assert ensure(news,lambda _: pytest.fail('success re-executed'))['status']=='succeeded'
    history=events(observer)
    assert [e['kind'] for e in history]==['attempt_started','hold','resume','resolved']
    assert history[1]['issue_id']==history[2]['issue_id']==history[3]['issue_id']
    assert history[2]['previous_attempt_id']==history[1]['attempt_id']
    assert history[2]['attempt_id']==history[3]['attempt_id']
    assert not observer.issues and calls==['failed','success']
    assert 'private error text' not in str(history)


def test_source_protocol_retry_is_not_exception_recovery(observer,news):
    calls=[]
    def model(task):
        calls.append(task)
        return {'raw':'{}','model':'fixture'} if len(calls)==1 else good(task)
    with bind(observer,news):
        assert ensure(news,model)['status']=='succeeded'
    history=events(observer)
    assert [e['kind'] for e in history]==['attempt_started','retry','attempt_started']
    assert history[1]['previous_attempt_id']==history[0]['attempt_id']
    assert history[1]['next_attempt_id']==history[2]['attempt_id']
    assert len(calls)==2 and not observer.issues


def test_navigation_hold_retry_and_resolve(observer,screened):
    from app.news_policy.navigation import navigate_run
    conn,key=screened
    nid=conn.execute('SELECT news_id FROM news_screening_run_v2 WHERE run_key=?',(key,)).fetchone()[0]
    def fail(_): raise ConnectionError('fixture')
    calls=[]
    def model(task):
        calls.append(task)
        return {'raw':'{}'} if len(calls)==1 else reply(task)
    with bind(observer,nid):
        assert navigate_run(conn,key,transport=fail)['status']=='pending'
        assert navigate_run(conn,key,transport=model)['status']=='complete'
    history=events(observer)
    assert [e['kind'] for e in history]==['attempt_started','hold','resume','retry','attempt_started','resolved']
    assert history[-1]['issue_id']==history[1]['issue_id']
    assert not observer.issues


def test_fallback_matches_attempt_and_http_and_disabled_channel_is_not_replayed(observer):
    from app.news_policy.model_transport import GenerativeTransport, ModelTransportError
    def primary(_): raise requests.Timeout('fixture')
    def ark(_):
        return send(lambda: {'raw':'fixture'})
    transport=GenerativeTransport(primary=primary,ark=ark)
    with bind(observer,'n'),attempt('source','work','a',scope='article'):
        assert transport({})['raw']=='fixture'
    fallback=[e for e in events(observer) if e['kind']=='fallback']
    assert len(fallback)==1 and fallback[0]['attempt_id']=='a'
    assert fallback[0]['from_provider']=='deepseek_official' and fallback[0]['to_provider']=='volcengine_ark'
    http=[v for v in observer.rows['n']['activities'].values() if v['stage']=='http']
    assert len(http)==1 and http[0]['attempt_id']=='a' and http[0]['lease_id']
    transport._ark_disabled_status=402
    with bind(observer,'n'),attempt('source','work','b',scope='article'):
        with pytest.raises(ModelTransportError): transport({})
    assert len([e for e in events(observer) if e['kind']=='fallback'])==1


def test_issue_isolation_and_stale_completion(observer):
    with bind(observer,'n'):
        transition('hold',stage='shared',work_key='driver1',attempt_id='old',scope='branch',reason_code='failed')
        with attempt('shared','driver2','new-other'): pass
        with attempt('shared','driver1','new'): pass
        transition('resolved',stage='shared',work_key='driver1',attempt_id='old',scope='branch')
    assert len(observer.issues)==1 and next(iter(observer.issues.values()))['state']=='recovering'
    assert [e['kind'] for e in events(observer)]==['hold','attempt_started','resume']


def test_bounded_stream_and_resume_same_observed_batch(tmp_path,monkeypatch):
    from app.news_policy import live_snapshot
    monkeypatch.setattr(live_snapshot,'TRANSITION_LIMIT',4)
    path=tmp_path/'obs.sqlite3'
    obs=ArticleObserver(path,'b',[])
    with bind(obs,'n'):
        transition('hold',stage='source',work_key='w',attempt_id='failed',scope='article')
        for i in range(7):
            with attempt('source','other',str(i)): pass
    obs.close()
    saved=read_snapshot(path)['transitions']
    assert saved['first_sequence']==5 and saved['last_sequence']==8 and len(saved['issues'])==1
    again=ArticleObserver(path,'b',[],resume=True)
    try:
        with bind(again,'n'),attempt('source','w','new',scope='article'): pass
        assert events(again)[-1]['kind']=='resume'
    finally: again.close()
    different=ArticleObserver(path,'different',[],resume=True)
    try:
        with bind(different,'n'),attempt('source','w','new',scope='article'): pass
        assert [e['kind'] for e in events(different)]==['attempt_started']
    finally: different.close()


def test_broken_observer_does_not_change_business(news):
    class Broken:
        def activity(self,*a,**k): raise RuntimeError('observer broken')
        def transition(self,*a,**k): raise RuntimeError('observer broken')
    with bind(Broken(),news):
        assert ensure(news,good)['status']=='succeeded'


def test_no_context_and_unknown_identity_do_not_invent_events(observer):
    transition('fallback',from_provider='a',to_provider='b')
    with bind(observer,'n'):
        transition('fallback',from_provider='a',to_provider='b')
    assert not events(observer)


def test_batch_exception_remains_fatal(observer,tmp_path):
    import sqlite3
    from app.news_policy.workflow import NewsWorkflow
    conn=sqlite3.connect(tmp_path/'worker.sqlite3')
    conn.execute('PRAGMA journal_mode=WAL')
    seen=[]
    try:
        workflow=NewsWorkflow(conn,index=None,client=None,article_slots=1,
                              screening_factory=lambda *a,**k:None,observer=observer)
        def fail(c,n,*args):
            seen.append(n)
            raise RuntimeError('fatal fixture')
        with pytest.raises(RuntimeError,match='fatal fixture'):
            list(workflow.map(['a','b'],fail))
        assert seen==['a']
        ev=events(observer)
        assert ev[-1]['scope']=='batch' and ev[-1]['kind']=='hold'
        assert ev[-1]['reason_code']=='article_worker_exception_stops_batch'
    finally:
        conn.close()
