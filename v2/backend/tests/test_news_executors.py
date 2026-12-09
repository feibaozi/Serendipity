from datetime import datetime, timezone
import json
import pytest
import threading

from app.news_policy import executors as module
from app.object_graph.network import prepare_runtime
from app.db import connection
from test_standard_news_daily import configured, subject, navigation_reply
from test_matching_network import world, Encoder
from test_news_pipeline import source_reply, eligibility_reply
from test_news_screening_executor import Client


def model(task):
    if 'material_id' in task['packet']: return source_reply(task)
    if 'drivers' in task['packet']: return eligibility_reply(task,())
    return navigation_reply(task)


def run(conn,tmp_path,provider=model,client=None,**kw):
    return module.run_with_models(conn,runtime=prepare_runtime(conn,tagger=lambda _:[]),
        source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive',
        model=provider,jev=client or Client(),tagger=lambda _:[],encoder=Encoder(),**kw)


def test_configured_bundle_one_article_call_and_repeat_zero(configured,tmp_path):
    conn,_=configured
    calls=[]
    def provider(task):
        calls.append(task)
        return model(task)
    result=run(conn,tmp_path,provider)
    assert result['status']=='complete' and result['related_count']==1 and len(calls)==3
    assert len([t for t in calls if 'objects' in t['packet'] and 'schema' in t['packet']])==1
    source_tasks = [t for t in calls if 'material_id' in t['packet']]
    assert len(source_tasks) == 1 and source_tasks[0]['execution_mode'] == 'source_low'
    assert all('execution_mode' not in t for t in calls if 'material_id' not in t['packet'])
    second=run(conn,tmp_path,lambda _:pytest.fail('repeat'))
    assert second['status']=='complete'
    assert conn.execute('SELECT count(*) FROM news_standard_reading_v2').fetchone()[0]==0


def test_source_correction_keeps_low_mode_and_completes_consumption(configured,tmp_path):
    conn,_=configured
    source_tasks=[]
    def provider(task):
        if 'material_id' in task['packet']:
            source_tasks.append(task)
            if len(source_tasks)==1:
                reply=source_reply(task)
                body=json.loads(reply['raw'])
                body['events'][0]['objects']=['Not present in the source']
                return {**reply,'raw':json.dumps(body)}
            assert 'validation_feedback' in task
        return model(task)
    first=run(conn,tmp_path,provider)
    assert first['status']=='complete' and first['related_count']==1
    assert len(source_tasks)==2
    assert all(t['execution_mode']=='source_low' for t in source_tasks)
    assert source_tasks[0]['packet']==source_tasks[1]['packet']
    assert run(conn,tmp_path,lambda _:pytest.fail('Repaired full pipeline reasked'))['status']=='complete'


def test_deepseek_bundle_uses_independent_route_and_reuses_navigation(configured, tmp_path):
    from app.news_policy.deepseek_screening import DeepSeekScreeningClient
    from app.news_policy.traversal import DEEPSEEK_CONTRACT
    conn, _ = configured
    assert run(conn, tmp_path)['status'] == 'complete'

    class BinaryClient(DeepSeekScreeningClient):
        def __init__(self): self.calls = []
        @property
        def unavailable(self): return False
        def post(self, body):
            self.calls.append(body)
            return {'body': {'model': 'deepseek-flash', 'finish_reason': 'stop',
                             'raw': json.dumps({q: 'include' for q in body['questions']})}}

    client = BinaryClient()
    result = run(conn, tmp_path, lambda _: pytest.fail('frozen source/navigation must be reused'), client=client)
    assert result['status'] == 'complete' and client.calls
    assert result['pending_count'] == 0
    assert all(json.loads(b['state'])['contract'] == DEEPSEEK_CONTRACT for b in client.calls)
    before = len(client.calls)
    assert run(conn, tmp_path, lambda _: pytest.fail('repeat'), client=client)['status'] == 'complete'
    assert len(client.calls) == before


def test_unavailable_generation_bundle_preserves_pending_for_later_resume(configured,tmp_path):
    conn,_=configured
    class Unavailable:
        unavailable = True
        def __call__(self,task):
            pytest.fail('No requests after all generation channels are unavailable')
    result = run(conn,tmp_path,Unavailable())
    assert result['status']=='partial' and result['pending_count']==1
    assert conn.execute('SELECT count(*) FROM news_event_profile_v2').fetchone()[0]==0
    assert run(conn,tmp_path)['status']=='complete'


def test_configured_screening_switch_preserves_existing_scopes(configured,tmp_path,monkeypatch):
    from app.news_policy.screening_route import write_screening_default, scoped_provider
    conn,_=configured
    assert run(conn,tmp_path)['status']=='complete'
    with conn:
        write_screening_default(conn,'deepseek')
    seen=[]
    class UnexpectedClient:
        def __init__(self):
            seen.append('deepseek')
            pytest.fail('Existing completed scope must keep JEV')
    class CachedClient(Client):
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def post(self,body): pytest.fail('Completed screening must not call JEV again')
    monkeypatch.setattr(module,'DeepSeekScreeningClient',UnexpectedClient)
    monkeypatch.setattr(module,'JevClient',CachedClient)
    monkeypatch.setattr(module.GenerativeTransport,'configured',lambda:lambda _:pytest.fail('repeat generation'))
    result=module.run_configured_daily_news(conn,source_cutoff=datetime.now(timezone.utc),
        archive_root=tmp_path/'archive')
    assert result['status']=='complete' and result['related_count']==1 and not seen
    runtime=prepare_runtime(conn,tagger=lambda _:[])
    original=conn.execute('SELECT news_id FROM news_screening_run_v2').fetchone()[0]
    with conn:
        conn.execute("UPDATE news_screening_run_v2 SET status='pending' WHERE news_id=?",(original,))
    assert scoped_provider(conn,original,runtime,'deepseek')=='jev'
    assert scoped_provider(conn,'new-news',runtime,'deepseek')=='deepseek'


def test_explicit_scope_preserves_unselected_news(configured,tmp_path):
    from app.data_history.news import upsert_news_records
    conn,_=configured
    selected=conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]
    other=upsert_news_records([{'title':'Unselected','summary':'Other event.',
        'published_at':'2026-09-02T09:00:00+08:00'}],source_id='fixture')['news_ids'][0]
    assert run(conn,tmp_path,news_ids=[selected])['status']=='complete'
    result=run(conn,tmp_path,lambda _:pytest.fail('repeat'),news_ids=[selected])
    assert result['source_scope']=='explicit_news_ids' and not result['cleanup_authorized']
    assert not conn.execute('SELECT 1 FROM news_event_profile_v2 WHERE news_id=?',(other,)).fetchone()


def test_runtime_before_credentials(subject,tmp_path,monkeypatch):
    monkeypatch.setattr(module.GenerativeTransport,'configured',lambda:pytest.fail('loaded credentials'))
    conn=connection.get_conn()
    try:
        result=module.run_configured_daily_news(conn,source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive')
        assert result['error_code']=='matching_network_not_published'
    finally: conn.close()


def test_process_batch_mutex(subject,tmp_path):
    conn=connection.get_conn()
    assert module.MODEL_BATCH_LOCK.acquire(blocking=False)
    try:
        assert module.run_configured_daily_news(conn,source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive')['error_code']=='news_model_run_in_progress'
    finally:
        module.MODEL_BATCH_LOCK.release()
        conn.close()


def test_shared_failure_recovers_using_frozen_prompt(configured,tmp_path,monkeypatch):
    from app.news_policy import market_drivers
    conn,_=configured
    prompt=market_drivers.PROMPT
    def fail_shared(task):
        if 'drivers' in task['packet']: return eligibility_reply(task,('pboc',))
        if 'driver' in task['packet']: return {'raw':'broken','model':'fixture'}
        return model(task)
    assert run(conn,tmp_path,fail_shared)['status']=='partial'
    monkeypatch.setattr(market_drivers,'PROMPT','Changed future prompt')
    monkeypatch.setattr(market_drivers,'PROMPT_VERSION','future')
    def recover(task):
        assert 'driver' in task['packet'] and task['prompt']==prompt
        return {'raw':json.dumps({'impacts':[],'limitations':[]}), 'model':'fixture'}
    assert run(conn,tmp_path,recover)['status']=='complete'


def test_macro_qualification_does_not_delay_targeted_navigation(configured,tmp_path):
    conn,_=configured
    navigation_done = threading.Event()
    def provider(task):
        if 'drivers' in task['packet']:
            assert navigation_done.wait(10), 'targeted branch was blocked by macro eligibility'
            return eligibility_reply(task,())
        if 'objects' in task['packet'] and 'schema' in task['packet']:
            navigation_done.set()
        return model(task)
    result = run(conn,tmp_path,provider)
    assert navigation_done.is_set() and result['status']=='complete'
    assert result['related_count']==1


def test_articles_parse_concurrently_and_resume_without_model_calls(configured,tmp_path):
    from app.data_history.news import upsert_news_records
    conn,_=configured
    upsert_news_records([{'title':'Memory second', 'summary':'An event occurred.',
        'published_at':'2026-09-02T09:00:00+08:00'}],source_id='fixture')
    parsing = threading.Barrier(2)
    def provider(task):
        if 'material_id' in task['packet']:
            parsing.wait(timeout=10)
        return model(task)
    first = run(conn,tmp_path,provider)
    assert first['status']=='complete' and first['related_count']==2
    frozen = [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2 ORDER BY news_id,object_id')]
    second = run(conn,tmp_path,lambda _:pytest.fail('successful task repeated'))
    assert second['status']=='complete' and second['related_count']==2
    assert frozen==[tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2 ORDER BY news_id,object_id')]
