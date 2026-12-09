from datetime import datetime, timezone
import json
import pytest

from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder
from app.news_policy.daily import run_daily_news
from app.news_policy.research import ask, get_research, list_research
from app.knowledge.navigation_patch import preview, accept
from app.knowledge.knowledge_rollback import rollback_knowledge_change_set
from app.knowledge.change_set_repository import get_knowledge_change_set


@pytest.fixture
def ready(configured,tmp_path):
    conn,_=configured
    assert run_daily_news(conn,source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive',
        executors=executors(),tagger=lambda _:[],encoder=Encoder())['status']=='complete'
    row=conn.execute('SELECT news_id,object_id FROM news_navigation_pair_v2').fetchone()
    return conn,dict(row)


def answer(task):
    return {'raw':json.dumps({'answer':'给定材料支持事件；产品适用性仍待确认。正向机会与负向成本可能并存。'}),'model':'fixture'}


def question(ready,**changes):
    conn,scope=ready
    return ask(conn,**scope,question='如何影响当前对象？',as_of=datetime.now(timezone.utc),**changes)


def test_cache_followup_and_navigation_unchanged(ready):
    conn,scope=ready
    before=[tuple(r) for r in conn.execute('SELECT * FROM news_navigation_job_v2')]
    first=question(ready,transport=answer)
    assert first['status']=='succeeded'
    assert question(ready,transport=lambda _:pytest.fail('cache miss'))==first
    follow=question(ready,parent_id=first['research_id'],transport=answer)
    assert follow['research_id']!=first['research_id'] and len(follow['input']['history'])==1
    assert len(list_research(conn,**scope,as_of=datetime.now(timezone.utc)))==2
    assert [tuple(r) for r in conn.execute('SELECT * FROM news_navigation_job_v2')]==before


def test_failure_and_one_protocol_retry(ready):
    calls=[]
    def model(task):
        calls.append(task)
        return {'raw':'{}'} if len(calls)==1 else answer(task)
    assert question(ready,transport=model)['status']=='succeeded' and len(calls)==2


def test_routes_pin_followup_and_isolate_cache(ready):
    from app.news_policy.research_routes import set_default
    conn,_=ready
    first=question(ready,transport=answer)
    assert first['input']['route']=='qwen'
    set_default(conn,'deepseek')
    other=question(ready,transport=answer)
    assert other['input']['route']=='deepseek' and other['research_id']!=first['research_id']
    assert question(ready,route='qwen',transport=lambda _:pytest.fail('cache miss'))==first
    follow=question(ready,parent_id=first['research_id'],transport=answer)
    assert follow['input']['route']=='qwen'
    with pytest.raises(ValueError,match='research_route_locked'):
        question(ready,parent_id=first['research_id'],route='deepseek',transport=answer)


def test_routes_http_round_trip(ready,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.text_research import router
    from app.llm import workflow_routes as workflow_catalog
    from app.news_policy import research, model_transport, research_routes
    from app.news_policy import screening_route
    config={'DASHSCOPE_API_KEY':'test','DEEPSEEK_API_KEY':'test','NEWS_SCREENING_PROVIDER':'deepseek'}
    monkeypatch.setattr(research_routes,'settings',lambda:config)
    monkeypatch.setattr(model_transport,'settings',lambda:config)
    monkeypatch.setattr(workflow_catalog,'settings',lambda:config)
    monkeypatch.setattr(screening_route,'settings',lambda:config)
    calls=[]
    def transport_for(route):
        def run(task):
            calls.append(route)
            return {**answer(task),'model':research_routes.ROUTES[route][0]}
        return run
    monkeypatch.setattr(research,'transport_for',transport_for)
    app=FastAPI()
    app.include_router(router)
    async def local_app(scope,receive,send):
        await app({**scope,'client':('127.0.0.1',5000)},receive,send)
    client=TestClient(local_app,base_url='http://127.0.0.1:8703')
    routes='/text-research/routes'
    workflow='/text-research/workflow-routes'
    assert client.get(routes).json()['default_route']=='qwen'
    catalog=client.get(workflow).json()['tasks']
    assert catalog['source']['options'][0]['mode']=='低推理'
    assert [item['id'] for item in catalog['screening']['options']]==['deepseek','jev']
    assert client.put(workflow,json={'research':'deepseek'},
        headers={'Origin':'https://untrusted.example'}).status_code==403
    assert client.put(workflow,json={'research':'deepseek','screening':'jev'}).status_code==409
    assert client.get(routes).json()['default_route']=='qwen'
    config['TYPESAFE_API_KEY']='test-jev'
    assert client.put(workflow,json={'screening':'jev'}).status_code==200
    assert client.get(routes).json()['screening']=='jev'
    _,scope=ready
    payload={**scope,'question':'route control','as_of':datetime.now(timezone.utc).isoformat()}
    first=client.post('/text-research/ask',json=payload).json()
    assert first['route']=='qwen' and first['model']=='qwen3.7-flash'
    assert client.put(workflow,json={'research':'deepseek'},
        headers={'Origin':'http://127.0.0.1:5173'}).status_code==200
    assert calls==['qwen']
    other=client.post('/text-research/ask',json=payload).json()
    assert other['route']=='deepseek' and other['model']=='deepseek-flash'
    payload['as_of']=datetime.now(timezone.utc).isoformat()
    follow=client.post('/text-research/ask',json={**payload,'parent_id':first['research_id']}).json()
    assert follow['route']=='qwen'
    assert client.post('/text-research/ask',json={**payload,'route':'qwen'}).json()==first
    payload['as_of']=datetime.now(timezone.utc).isoformat()
    del payload['question']
    assert len(client.get('/text-research/answers',params=payload).json()['items'])==3
    assert calls==['qwen','deepseek','qwen']


def test_transport_failure_no_retry_then_explicit_restore(ready):
    calls=[]
    def fail(task):
        calls.append(task)
        raise ConnectionError('fixture')
    assert question(ready,transport=fail)['status']=='failed' and len(calls)==1
    assert question(ready,transport=answer)['status']=='succeeded'


def test_tampered_saved_answer_rejected(ready):
    conn,_=ready
    first=question(ready,transport=answer)
    conn.execute("UPDATE news_navigation_research_v2 SET answer='tampered'")
    conn.commit()
    with pytest.raises(ValueError,match='answer_changed'): get_research(conn,first['research_id'])


def vault(tmp_path):
    root=tmp_path/'vault'
    root.mkdir()
    for name in ('README.md','SCHEMA.md','index.md','log.md'):
        (root/name).write_text('# '+name+'\n',encoding='utf-8')
    return root


def test_preview_accept_reopen_rollback_and_first_judgment_frozen(ready,tmp_path):
    conn,_=ready
    before=[tuple(r) for r in conn.execute('SELECT * FROM news_navigation_job_v2')]
    first=question(ready,transport=answer)
    root=vault(tmp_path)
    paths={p.relative_to(root).as_posix():p.read_text(encoding='utf-8') for p in root.rglob('*.md')}
    draft=preview(research_id=first['research_id'],vault_path=str(root))
    assert draft['status']=='previewed' and len(list(root.rglob('*.md')))==len(paths)
    assert get_knowledge_change_set(draft['change_set_id'])['source_kind']=='navigation_research'
    arguments=dict(research_id=first['research_id'],vault_path=str(root),change_set_id=draft['change_set_id'])
    with pytest.raises(ValueError): accept(**arguments,confirm_write=False)
    written=accept(**arguments,confirm_write=True)
    assert written['status']=='accepted' and written['rollback_available']
    reopened=preview(research_id=first['research_id'],vault_path=str(root))
    assert reopened['change_set_id']==draft['change_set_id'] and reopened['rollback_available']
    assert not accept(**arguments,confirm_write=True)['write_performed']
    rolled=rollback_knowledge_change_set(change_set_id=draft['change_set_id'],vault_path=str(root),confirm_rollback=True)
    assert rolled['status']=='rolled_back'
    assert preview(research_id=first['research_id'],vault_path=str(root))['status']=='rolled_back'
    for path,text in paths.items(): assert (root/path).read_text(encoding='utf-8')==text
    assert [tuple(r) for r in conn.execute('SELECT * FROM news_navigation_job_v2')]==before


def test_conflicting_page_blocks_accept(ready,tmp_path):
    first=question(ready,transport=answer)
    root=vault(tmp_path)
    draft=preview(research_id=first['research_id'],vault_path=str(root))
    target=root/draft['operations'][0]['path']
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('User edited text',encoding='utf-8')
    with pytest.raises(ValueError): accept(research_id=first['research_id'],vault_path=str(root),change_set_id=draft['change_set_id'],confirm_write=True)
    assert target.read_text(encoding='utf-8')=='User edited text'


def test_profile_change_invalidates_cache_and_stale_followup(ready):
    from app.object_graph.profiles import get_profile,update_profile,ProfileUpdate
    conn,scope=ready
    first=question(ready,transport=answer)
    profile=get_profile(scope['object_id'])
    ref=profile['content']['claims'][0]['sources'][0]['source_ref']
    update_profile(scope['object_id'],ProfileUpdate(expected_version=profile['version'],source_changes=[
        {'source_ref':ref,'status':'retracted','reason':'Explicit test change'}]))
    second=question(ready,transport=answer)
    assert first['research_id']!=second['research_id']
    with pytest.raises(ValueError,match='parent_scope_changed'):
        question(ready,parent_id=first['research_id'],transport=lambda _:pytest.fail('stale followup sent'))


def test_rollback_refuses_to_overwrite_later_user_edit(ready,tmp_path):
    first=question(ready,transport=answer)
    root=vault(tmp_path)
    draft=preview(research_id=first['research_id'],vault_path=str(root))
    accept(research_id=first['research_id'],vault_path=str(root),change_set_id=draft['change_set_id'],confirm_write=True)
    target=root/draft['operations'][1]['path']
    target.write_text('Later user edit',encoding='utf-8')
    result=rollback_knowledge_change_set(change_set_id=draft['change_set_id'],vault_path=str(root),confirm_rollback=True)
    assert result['status']=='rollback_conflicted'
    assert target.read_text(encoding='utf-8')=='Later user edit'


def test_live_owner_prevents_duplicate_question(ready):
    import time
    conn,_=ready
    first=question(ready,transport=answer)
    conn.execute("UPDATE news_navigation_research_v2 SET status='running',claimed_at=?",(time.time(),))
    conn.commit()
    assert question(ready,transport=lambda _:pytest.fail('duplicate'))['status']=='running'


def test_api_iso_timestamp_and_strict_confirmation():
    from app.api.text_research import Question,Decision
    from pydantic import ValidationError
    body={'news_id':'a'*64,'object_id':'object','question':'question','as_of':'2026-11-04T00:00:00+08:00'}
    assert Question.model_validate(body).as_of.tzinfo is not None
    with pytest.raises(ValidationError): Question.model_validate({**body,'as_of':'2026-11-04T00:00:00'})
    with pytest.raises(ValidationError): Question.model_validate({**body,'as_of':123})
    with pytest.raises(ValidationError): Decision.model_validate({'research_id':'navresearch_'+'a'*64,
        'vault_path':'D:/fixture','change_set_id':'kb_navigation_'+'a'*24,'confirm':'true'})
    from datetime import timedelta
    from app.news_policy.research import context
    with pytest.raises(ValueError,match='cutoff_in_future'):
        context(None,'unused','unused',datetime.now(timezone.utc)+timedelta(days=1))


def test_unknown_research_export_never_promotes_to_confirmed(configured,tmp_path):
    conn,_=configured
    def unknown(task):
        return {'raw':json.dumps({'groups':[],'unknown':list(task['packet']['objects']),'excluded':[]})}
    result=run_daily_news(conn,source_cutoff=datetime.now(timezone.utc),archive_root=tmp_path/'archive',
        executors=executors(navigation=unknown),tagger=lambda _:[],encoder=Encoder())
    assert result['research_count']==1
    scope=dict(conn.execute('SELECT news_id,object_id FROM news_navigation_pair_v2').fetchone())
    item=ask(conn,**scope,question='这条待研究线索有何限制？',as_of=datetime.now(timezone.utc),transport=answer)
    draft=preview(research_id=item['research_id'],vault_path=str(vault(tmp_path)))
    text=draft['operations'][1]['content']
    assert 'unknown' in text and '待研究不表示已确认关联' in text
    assert conn.execute('SELECT count(*) FROM standard_text_relation_v2').fetchone()[0]==0


def test_native_reject_records_decision_without_writing_knowledge(ready,tmp_path):
    from app.knowledge.navigation_patch import reject
    first=question(ready,transport=answer)
    root=vault(tmp_path)
    draft=preview(research_id=first['research_id'],vault_path=str(root))
    args=dict(research_id=first['research_id'],vault_path=str(root),change_set_id=draft['change_set_id'])
    assert reject(**args,confirm=True)['status']=='rejected'
    assert preview(research_id=first['research_id'],vault_path=str(root))['status']=='rejected'
    assert not (root/'02_Knowledge').exists()
    with pytest.raises(ValueError,match='not_pending'): accept(**args,confirm_write=True)
