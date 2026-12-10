import json
from app.db import connection
from app.news_policy.live_snapshot import ArticleObserver
from app.news_policy.routing import _dispatch_shared
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.driver_eligibility import ensure_eligibility
from app.shared.llm.observation import bind
from test_profiled_news_dispatch import world
from test_driver_eligibility import response


def test_shared_and_eligibility_recovery_are_separate(world,tmp_path):
    nid,catalog,ids=world
    observer=ArticleObserver(tmp_path/'obs.sqlite3','shared',[])
    conn=connection.get_conn()
    def fail(_): raise ConnectionError('fixture')
    try:
        ensure_profile(conn,news_id=nid,executor=lambda _:{'raw':'{"events":[],"unknowns":[]}','model':'fixture'})
        news={'news_id':nid,'published_at':'2026-09-01T09:00:00+08:00','source':'fixture',
              'material_kind':'summary','spans':{'s0':'Policy news','s1':'A policy statement.'}}
        with bind(observer,nid):
            assert ensure_eligibility(conn,news_id=nid,catalog=catalog,driver_ids=ids,executor=fail)['status']=='failed'
            assert ensure_eligibility(conn,news_id=nid,catalog=catalog,driver_ids=ids,
                executor=lambda t:response(t['packet']))['status']=='succeeded'
            assert _dispatch_shared(conn,news=news,catalog=catalog,driver_ids=ids,proposed_driver_keys=['pboc'],shared_executor=fail)['status']=='pending'
            result=_dispatch_shared(conn,news=news,catalog=catalog,driver_ids=ids,proposed_driver_keys=['pboc'],
                shared_executor=lambda _:{'raw':json.dumps({'impacts':[],'limitations':[]}), 'model':'fixture'})
            assert result['status']=='complete'
        for stage in ('shared_eligibility','shared'):
            ev=[e for e in observer.transitions if e['stage']==stage]
            assert [e['kind'] for e in ev]==['attempt_started','hold','resume','resolved']
            assert ev[1]['issue_id']==ev[2]['issue_id']==ev[3]['issue_id']
        assert not observer.issues
    finally:
        conn.close()
        observer.close()
