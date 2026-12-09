from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest

from test_news_pipeline import world, setup, eligibility_reply, source_reply, reject
from test_news_pipeline import answer
from app.data_history.news import upsert_news_records


def module():
    return import_module('app.news_policy.batch')


def call(world, setup, tmp_path, **overrides):
    conn, catalog, ids, index = setup
    inputs = dict(catalog=catalog, driver_ids=ids, index=index, graph=world.graph,
        profiles=world.profiles, source_cutoff=datetime.now(timezone.utc), archive_root=tmp_path/'archive',
        source_executor=source_reply, eligibility_executor=lambda t:eligibility_reply(t,()),
        screening_executor=lambda _:{'decision':'exclude'}, navigation_executor=reject)
    inputs.update(overrides)
    return module().run_news_batch(conn, **inputs)


def add_news(setup, *, published='2026-09-02T09:00:00+08:00'):
    return upsert_news_records([{'title':'Second update', 'summary':'An event occurred.',
        'published_at':published}], source_id='fixture')['news_ids'][0]


def age(setup):
    setup[0].execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    setup[0].commit()


def adapt_index(world, setup):
    index = setup[3]
    original = index.recall
    index.recall = lambda material, profile, **kwargs: {
        **original(material, profile, **kwargs), 'news_id':material['material_id']}


def test_batch_processes_every_article_before_first_expiration(world, setup, tmp_path, monkeypatch):
    second = add_news(setup)
    adapt_index(world, setup)
    age(setup)
    seen = []
    lifecycle = import_module('app.news_policy.lifecycle')
    original = lifecycle.finalize_news
    def final(conn, **kwargs):
        assert set(seen)=={world.source['news_id'], second}
        return original(conn, **kwargs)
    monkeypatch.setattr(module(), 'finalize_news', final)
    def eligible(task):
        seen.append(task['packet']['news']['news_id'])
        return eligibility_reply(task,())
    result = call(world, setup, tmp_path, eligibility_executor=eligible)
    assert result['status']=='complete' and result['selected_count']==2 and result['expired_count']==2
    assert setup[0].execute('SELECT COUNT(*) FROM news_object_match_v2').fetchone()[0]==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==0


def test_batch_uses_only_the_supplied_connection_for_archival(world, setup, tmp_path, monkeypatch):
    archive = import_module('app.data_history.news_archive')
    monkeypatch.setattr(archive,'get_conn',lambda:pytest.fail('Archive discovered another DB'))
    monkeypatch.setattr(archive,'init_db',lambda:pytest.fail('Archive initialized another DB'))
    result = call(world, setup, tmp_path, screening_executor=lambda _:{'decision':'include'},
        navigation_executor=lambda _:{'raw':json.dumps(answer()),'model':'fixture'})
    assert result['status']=='complete' and result['related_count']==1 and result['archived_count']==1
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==1
    assert list((tmp_path/'archive').rglob('*.gz'))


def test_repeat_batch_reuses_successful_judgments_and_archive(world, setup, tmp_path):
    first = call(world, setup, tmp_path, screening_executor=lambda _:{'decision':'include'},
        navigation_executor=lambda _:{'raw':json.dumps(answer()),'model':'fixture'})
    def no_call(_): pytest.fail('Successful model judgment repeated')
    second = call(world, setup, tmp_path, source_executor=no_call, eligibility_executor=no_call,
        screening_executor=no_call, navigation_executor=no_call)
    assert first['archived_count']==1 and second['archived_count']==0
    assert second['related_count']==1 and second['status']=='complete'


def test_service_halt_preserves_remaining_articles_without_more_models(world, setup, tmp_path, monkeypatch):
    from types import SimpleNamespace
    add_news(setup)
    screening = SimpleNamespace(halted=False)
    seen = []
    def process(conn, **kwargs):
        seen.append(kwargs['news_id'])
        screening.halted = True
        return {'completion': {'status': 'pending'}}
    monkeypatch.setattr(module(), 'run_news_pipeline', process)
    result = call(world, setup, tmp_path, screening_batch=screening,
        news_ids=[r[0] for r in setup[0].execute('SELECT news_id FROM news_policy_raw_v2')])
    assert len(seen) == 1
    assert result['selected_count'] == result['pending_count'] == 2
    assert result['items'][1]['processing']['reason'] == 'screening_service_unavailable'
    assert result['status'] == 'partial'
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 2


def test_future_and_invalid_publication_do_not_enter_models_or_cleanup(world, setup, tmp_path):
    future = add_news(setup, published=(datetime.now(timezone.utc)+timedelta(days=2)).isoformat())
    bad = upsert_news_records([{'title':'Undated', 'summary':'An event occurred.'}], source_id='fixture')['news_ids'][0]
    age(setup)
    result = call(world, setup, tmp_path)
    assert result['selected_count']==1 and result['expired_count']==1
    assert {r['news_id'] for r in result['skipped']}=={future,bad}
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==2


def test_source_failure_is_local_and_does_not_prevent_other_news_closeout(world, setup, tmp_path):
    failed = add_news(setup)
    adapt_index(world, setup)
    age(setup)
    def source(task):
        if task['packet']['material_id']==failed:
            raise RuntimeError('fixture unavailable')
        return source_reply(task)
    result = call(world, setup, tmp_path, source_executor=source)
    assert result['status']=='partial' and result['pending_count']==1 and result['expired_count']==1
    assert setup[0].execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]==failed
    retried = call(world, setup, tmp_path)
    assert retried['status']=='complete' and retried['selected_count']==1 and retried['expired_count']==1


def test_complete_empty_scope_can_expire_only_after_both_channels_finish(world, setup, tmp_path):
    setup[3].entries=[]
    age(setup)
    result = call(world, setup, tmp_path)
    assert result['pending_count']==0 and result['expired_count']==1


def test_index_change_during_processing_stops_archive_and_deletion(world, setup, tmp_path):
    age(setup)
    def screening(_):
        setup[3].index_hash='changed-during-batch'
        return {'decision':'exclude'}
    result = call(world, setup, tmp_path, screening_executor=screening)
    assert result['status']=='scope_changed' and result['expired_count']==0 and result['archived_count']==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==1


def test_empty_batch_does_not_archive_unselected_news(world, setup, tmp_path, monkeypatch):
    setup[0].execute('UPDATE news_policy_raw_v2 SET published_at=?',
        ((datetime.now(timezone.utc)+timedelta(days=2)).isoformat(),))
    setup[0].commit()
    monkeypatch.setattr(module(),'archive_news_records',lambda **_:pytest.fail('Empty selection archived all'))
    result = call(world, setup, tmp_path)
    assert result['selected_count']==0 and result['expired_count']==0


def test_explicit_news_scope_never_processes_or_expires_the_backlog(world, setup, tmp_path, monkeypatch):
    second=add_news(setup)
    age(setup)
    seen=[]
    def eligible(task):
        seen.append(task['packet']['news']['news_id'])
        return eligibility_reply(task,())
    monkeypatch.setattr(module(),'finalize_news',lambda *a,**k:pytest.fail('Explicit scope must not enable cleanup'))
    result=call(world,setup,tmp_path,news_ids=[world.source['news_id'],world.source['news_id']],eligibility_executor=eligible)
    assert result['status']=='complete' and result['selected_count']==1
    assert result['source_scope']=='explicit_news_ids' and result['cleanup_authorized'] is False
    assert seen==[world.source['news_id']]
    assert result['expired_count']==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==2
    assert setup[0].execute('SELECT COUNT(*) FROM news_event_profile_v2 WHERE news_id=?',(second,)).fetchone()[0]==0


def test_explicit_empty_scope_is_not_full_scope(world,setup,tmp_path):
    result=call(world,setup,tmp_path,news_ids=[],source_executor=lambda _:pytest.fail('Empty scope called model'))
    assert result['status']=='complete' and result['selected_count']==0
    assert result['source_scope']=='explicit_news_ids'


@pytest.mark.parametrize('ids',[['not-in-retained-source'],[''],[None],'not-a-list'])
def test_invalid_explicit_scope_fails_before_models(world,setup,tmp_path,ids):
    with pytest.raises(ValueError,match='news'):
        call(world,setup,tmp_path,news_ids=ids,source_executor=lambda _:pytest.fail('Invalid scope called model'))


def test_source_changed_by_later_article_is_not_archived_as_old_judgment(world, setup, tmp_path):
    add_news(setup)
    adapt_index(world, setup)
    age(setup)
    first = world.source['news_id']
    setup[0].execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-08-31T10:00:00+08:00' WHERE news_id=?",(first,))
    setup[0].commit()
    def source(task):
        setup[0].execute("UPDATE news_policy_raw_v2 SET summary='Changed since judgment' WHERE news_id=?",(first,))
        setup[0].commit()
        return source_reply(task)
    result = call(world, setup, tmp_path, source_executor=source,
        screening_executor=lambda _:{'decision':'include'},
        navigation_executor=lambda _:{'raw':json.dumps(answer()),'model':'fixture'})
    assert result['status']=='partial'
    assert setup[0].execute('SELECT COUNT(*) FROM news_archive_index_v2 WHERE news_id=?',(first,)).fetchone()[0]==0


def test_scope_change_during_archive_prevents_cleanup(world, setup, tmp_path, monkeypatch):
    def archive(**kwargs):
        setup[3].index_hash='changed-during-archive'
        return {'archived_count':0}
    monkeypatch.setattr(module(),'archive_news_records',archive)
    result = call(world, setup, tmp_path, screening_executor=lambda _:{'decision':'include'},
        navigation_executor=lambda _:{'raw':json.dumps(answer()),'model':'fixture'})
    assert result['status']=='scope_changed' and result['expired_count']==0


def test_new_arrivals_are_left_for_the_next_frozen_batch(world, setup, tmp_path):
    incoming = []
    def eligible(task):
        incoming.append(add_news(setup))
        return eligibility_reply(task,())
    result = call(world, setup, tmp_path, eligibility_executor=eligible)
    assert result['selected_count']==1
    assert setup[0].execute('SELECT COUNT(*) FROM news_event_profile_v2 WHERE news_id=?',(incoming[0],)).fetchone()[0]==0


def test_bad_driver_identity_map_is_rejected_before_processing(world, setup, tmp_path):
    wrong = {**setup[2], 'not-a-driver': setup[2]['pboc']}
    del wrong['pboc']
    with pytest.raises(ValueError, match='invalid_batch_driver_map'):
        call(world, setup, tmp_path, driver_ids=wrong,
             eligibility_executor=lambda _:pytest.fail('Invalid input reached a model'))


def test_archive_failure_preserves_the_affected_news(world, setup, tmp_path, monkeypatch):
    def broken(**kwargs): raise OSError('fixture archive unavailable')
    monkeypatch.setattr(module(),'archive_news_records',broken)
    age(setup)
    result = call(world, setup, tmp_path, screening_executor=lambda _:{'decision':'include'},
        navigation_executor=lambda _:{'raw':json.dumps(answer()),'model':'fixture'})
    assert result['status']=='partial' and result['pending_count']==1 and result['expired_count']==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==1


def test_batch_has_no_article_cap_and_archive_chunking_does_not_truncate(world, setup, tmp_path, monkeypatch):
    upsert_news_records([{'title':f'Bulk {i}', 'summary':'An event occurred.',
        'published_at':'2026-09-02T09:00:00+08:00'} for i in range(500)], source_id='fixture')
    processed, chunks = [], []
    def process(conn, **kwargs):
        processed.append(kwargs['news_id'])
        return {'completion': {'status':'related'}}
    def archive(**kwargs):
        assert kwargs['conn'] is setup[0]
        chunks.append(len(kwargs['news_ids']))
        return {'archived_count':len(kwargs['news_ids'])}
    monkeypatch.setattr(module(),'run_news_pipeline',process)
    monkeypatch.setattr(module(),'assess_news',lambda conn,**kw:{'status':'related'})
    monkeypatch.setattr(module(),'archive_news_records',archive)
    monkeypatch.setattr(module(),'finalize_news',lambda conn,**kw:{'status':'related','action':'retain'})
    result = call(world, setup, tmp_path)
    assert result['selected_count']==len(processed)==501
    assert chunks==[500,1] and result['archived_count']==result['related_count']==501


def test_archive_does_not_commit_or_close_a_callers_open_transaction(world, setup, tmp_path):
    from app.data_history.news_archive import archive_news_records
    conn = setup[0]
    conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01'")
    with pytest.raises(ValueError, match='archive_requires_idle_connection'):
        archive_news_records(conn=conn,news_ids=[world.source['news_id']],archive_root=tmp_path/'archive')
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute('SELECT 1').fetchone()[0]==1
