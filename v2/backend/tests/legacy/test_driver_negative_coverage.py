from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest

from test_driver_eligibility import context, response, ensure
from test_screening_store import world
from app.news_policy import driver_repository as repo
from app.news_policy.market_drivers import make_packet


def cutoff():
    return datetime.now(timezone.utc)+timedelta(seconds=1)


def negatives(context, **kwargs):
    conn,_,_,ids=context
    return import_module('app.news_policy.driver_eligibility').negative_news_ids(conn,
        driver_object_ids=list(ids.values()),as_of=kwargs.pop('as_of',cutoff()))


def explain(context,key='pboc',positive=False):
    conn,nid,catalog,ids=context
    raw=conn.execute('SELECT * FROM news_policy_raw_v2 WHERE news_id=?',(nid,)).fetchone()
    packet=make_packet({'news_id':nid,'published_at':raw['published_at'],'source':'fixture',
        'material_kind':'summary','spans':{'s0':raw['title'],'s1':raw['summary']}},
        next(d for d in catalog.drivers if d.key==key),ids[key])
    owner=repo.claim(conn,packet)
    impacts=[{'outcome':'Conditional financing effect','direction':'positive','markets':['CN_A'],
        'mechanism':'Policy channel','conditions':['If implemented'],'news_refs':['s1'],'horizon':'Unknown'}] if positive else []
    repo.finish(conn,packet,owner,raw=json.dumps({'impacts':impacts,'limitations':[]}),model='fixture')


def test_absent_eligibility_is_not_complete_negative_coverage(context):
    assert negatives(context)==set()


def test_all_excluded_requires_no_explanation_calls(context):
    ensure(context,lambda task:response(task['packet']))
    assert negatives(context)=={context[1]}
    assert context[0].execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0]==0


def test_only_selected_drivers_require_empty_successful_explanations(context):
    ensure(context,lambda task:response(task['packet'],['pboc']))
    assert negatives(context)==set()
    explain(context)
    assert negatives(context)=={context[1]}
    assert context[0].execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0]==1


def test_positive_explanation_keeps_news(context):
    ensure(context,lambda task:response(task['packet'],['pboc']))
    explain(context,positive=True)
    assert negatives(context)==set()


def test_failed_eligibility_is_not_all_excluded(context):
    ensure(context,lambda _:{'raw':'invalid','model':'fixture'})
    assert negatives(context)==set()


@pytest.mark.parametrize('change',['answer','packet','source','catalog','future_explanation'])
def test_changed_or_unavailable_proof_never_authorizes_cleanup(context,monkeypatch,change):
    ensure(context,lambda task:response(task['packet'],['pboc']))
    explain(context)
    conn,nid,catalog,_=context
    if change=='answer':
        conn.execute("UPDATE market_driver_reading_v2 SET answer_json=?",('{"impacts":[],"limitations":["Changed"]}',))
    if change=='packet':
        conn.execute("UPDATE market_driver_reading_v2 SET input_hash='Changed'")
    if change=='source':
        conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed'")
    if change=='future_explanation':
        conn.execute('UPDATE market_driver_reading_v2 SET decided_at=?',((cutoff()+timedelta(days=1)).timestamp(),))
    if change=='catalog':
        revised=catalog.model_copy(deep=True)
        revised.drivers[0].triggers.append('Changed scope')
        monkeypatch.setattr(import_module('app.news_policy.driver_eligibility'),'load_catalog',lambda:revised)
    conn.commit()
    assert negatives(context)==set()


def test_historical_cutoff_cannot_use_later_classification(context):
    ensure(context,lambda task:response(task['packet']))
    assert negatives(context,as_of=datetime(2026,9,2,tzinfo=timezone.utc))==set()


def test_partial_or_duplicate_driver_scope_is_rejected(context):
    ensure(context,lambda task:response(task['packet']))
    module=import_module('app.news_policy.driver_eligibility')
    ids=list(context[3].values())
    for invalid in [[],ids[:1],ids+[ids[0]]]:
        with pytest.raises(ValueError,match='complete_current_driver_scope_required'):
            module.negative_news_ids(context[0],driver_object_ids=invalid,as_of=cutoff())


def test_pending_explanation_outside_selected_set_is_not_silently_retired(context):
    ensure(context,lambda task:response(task['packet']))
    conn,nid,catalog,ids=context
    raw=conn.execute('SELECT title,summary,published_at FROM news_policy_raw_v2 WHERE news_id=?',(nid,)).fetchone()
    packet=make_packet({'news_id':nid,'published_at':raw['published_at'],'source':'fixture','material_kind':'summary',
        'spans':{'s0':raw['title'],'s1':raw['summary']}},next(d for d in catalog.drivers if d.key=='fomc'),ids['fomc'])
    repo.enqueue(conn,packet)
    assert negatives(context)==set()


@pytest.mark.parametrize('selected,positive',[(False,False),(True,False),(True,True)])
def test_real_lifecycle_uses_eligibility_and_still_keeps_positive_news(context,selected,positive):
    from app.data_history.news_lifecycle import _expire_unmatched_news
    from app.news_policy.matching_repository import record_match
    conn,nid,_,ids=context
    ensure(context,lambda task:response(task['packet'],['pboc'] if selected else []))
    if selected: explain(context,positive=positive)
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    conn.commit()
    record_match(news_id=nid,target_type='domain',target_id='fixture',input_hash='fixture',text_level='summary',
        model='fixture',prompt_version='fixture',schema_version='fixture',match_result='no_relation',
        decided_at='2026-09-02T10:00:00+08:00')
    result=_expire_unmatched_news(scopes={'domain:fixture':[{'target_type':'domain','target_id':'fixture'}]},
        cutoff=cutoff(),source_cutoff=cutoff(),driver_object_ids=list(ids.values()))
    assert result['expired_count']==(0 if positive else 1)
    assert bool(conn.execute('SELECT 1 FROM news_policy_raw_v2 WHERE news_id=?',(nid,)).fetchone())==positive
    if not positive:
        assert conn.execute('SELECT COUNT(*) FROM news_driver_eligibility_v2').fetchone()[0]==0
        assert conn.execute('SELECT lifecycle_status FROM news_intake_state_v2 WHERE news_id=?',(nid,)).fetchone()[0]=='expired'


def test_old_thirteen_empty_explanations_are_not_an_eligibility_substitute(context):
    for key in context[3]: explain(context,key)
    assert negatives(context)==set()


def test_later_explanation_work_is_protected_when_cleanup_uses_an_earlier_cutoff(context):
    ensure(context,lambda task:response(task['packet']))
    conn,nid,catalog,ids=context
    raw=conn.execute('SELECT title,summary,published_at FROM news_policy_raw_v2 WHERE news_id=?',(nid,)).fetchone()
    packet=make_packet({'news_id':nid,'published_at':raw['published_at'],'source':'fixture','material_kind':'summary',
        'spans':{'s0':raw['title'],'s1':raw['summary']}},next(d for d in catalog.drivers if d.key=='fomc'),ids['fomc'])
    future=(cutoff()+timedelta(days=1)).timestamp()
    owner=repo.claim(conn,packet,now=future)
    repo.finish(conn,packet,owner,raw='{"impacts":[],"limitations":[]}',model='fixture',now=future+1)
    assert negatives(context)==set()
    assert nid in repo.protected_news_ids(conn,as_of=cutoff())


def test_public_cleanup_cannot_disable_the_market_gate_with_an_empty_scope(context,tmp_path):
    from app.data_history.news_lifecycle import finalize_news_intake_lifecycle
    from zoneinfo import ZoneInfo
    ensure(context,lambda task:response(task['packet']))
    result=finalize_news_intake_lifecycle(as_of=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat(),cutoff_at=datetime.now(timezone.utc).isoformat(),
        scopes={'domain:fixture':[{'target_type':'domain','target_id':'fixture'}]},
        driver_object_ids=[],archive_root=tmp_path/'archive')
    assert result['expired_count']==0 and result['cleanup_status']=='failed'
    assert 'complete_current_driver_scope_required' in result['errors'][0]
