from copy import deepcopy
from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest

from test_screening_store import world, recall
from app.db import connection
from app.object_graph.market_drivers import load_catalog, register_catalog


class Index:
    index_hash = 'fixture'

    def __init__(self, world, *, entries=None, status='complete'):
        self.world, self.entries, self.status = world, entries, status
        self.calls = 0

    def validate_profiles(self, profiles):
        if profiles != self.world.profiles:
            raise ValueError('recall_profile_scope_mismatch')

    def recall(self, material, profile, *, encoder=None):
        self.calls += 1
        return recall(self.world, self.entries, self.status)


@pytest.fixture
def setup(world):
    conn = connection.get_conn()
    from app.news_policy.traversal import encoded,digest
    from app.object_graph.cards import ensure_card
    for oid,profile in world.profiles.items():
        profile['identity']['kind']='product_technology'
        profile['claims']=[{'claim_id':'c1','value':'Fixture product','sources':[{'source_ref':'fixture/'+oid}]}]
        content={k:v for k,v in profile.items() if k!='object_id'}
        conn.execute('INSERT INTO standard_object_v2 VALUES(?,?,?,?,?,?,?,?,?,?)',
            (oid,'product_technology',oid,'Fixture product',digest(oid),'{}','[]','[]',datetime.now(timezone.utc).isoformat(),datetime.now(timezone.utc).isoformat()))
        conn.execute('INSERT INTO object_profile_snapshot_v2 VALUES(?,?,?,?,?)',
            (oid,1,digest(content),encoded(content),datetime.now(timezone.utc).isoformat()))
    conn.commit()
    for oid in world.profiles:
        ensure_card(oid,transport=lambda task:{'raw':json.dumps({'cards':[{'id':'O1','definition':'Fixture product','business':[],'limits':[],'refs':['c1']}]})})
    catalog = load_catalog()
    ids = register_catalog(conn, catalog)
    conn.commit()
    yield conn, catalog, ids, Index(world)
    conn.close()


def run(world, setup, **kw):
    conn, catalog, ids, index = setup
    result = import_module('app.news_policy.pipeline').run_news_pipeline(conn,
        news_id=kw.pop('news_id', world.source['news_id']), catalog=catalog, driver_ids=ids, index=index,
        graph=kw.pop('graph', world.graph), profiles=kw.pop('profiles', world.profiles), **kw)
    if 'navigation' in result.get('targeted',{}):
        result['targeted']['navigation'].pop('llm_calls',None)
    return result


def answer(related=True):
    return {'groups':[{'direction':'positive','path':'Cause -> effect','condition':'If applicable','objects':['O1','O2']}] if related else [],
            'unknown':[],'excluded':[] if related else ['O1','O2']}


def reject(task):
    return {'raw':json.dumps({'groups':[],'unknown':[],'excluded':list(task['packet']['objects'])}), 'model':'fixture'}


def test_pipeline_queues_unique_readings_and_freezes_actual_route_scope(world, setup):
    conn, catalog, ids, index = setup
    result = run(world, setup, screening_executor=lambda _:{'decision':'include'})
    assert result['targeted']['status']=='pending'
    assert result['targeted']['navigation']['status']=='pending'
    assert result['shared']['status']=='pending'
    assert result['shared']['eligibility']['status']=='queued'
    assert not result['coverage_complete'] and not result['cleanup_authorized']
    route = result['route']
    assert route['input']['catalog']==catalog.model_dump(mode='json')
    assert route['input']['driver_ids']==ids
    assert route['input']['index_hash']==index.index_hash
    assert route['input']['targeted_run_key']==result['targeted']['check_coverage']['run_key']
    assert route['input']['shared_recall']['proposals']==[]
    assert conn.execute('SELECT COUNT(*) FROM news_routing_scope_v2').fetchone()[0]==1


def test_pipeline_repeat_reuses_recall_and_successful_judgments(world, setup):
    calls = []
    def screening(task):
        calls.append(task)
        return {'decision':'include'}
    first = run(world, setup, screening_executor=screening, navigation_executor=reject)
    second = run(world, setup, screening_executor=lambda _:pytest.fail('Screened twice'),
                 navigation_executor=lambda _:pytest.fail('Read twice'))
    assert first==second
    assert setup[3].calls==1 and len(calls)==2
    assert first['targeted']['status']=='complete'
    assert not first['coverage_complete']


def test_new_graph_reuses_first_reading_without_retiring_old_scope(world, setup):
    first = run(world, setup, screening_executor=lambda _:{'decision':'include'}, navigation_executor=reject)
    graph = deepcopy(world.graph)
    graph['edges'].append({**graph['edges'][0],'id':'ab2','mechanism':'Another mechanism'})
    second = run(world, setup, graph=graph, screening_executor=lambda _:{'decision':'include'},
                 navigation_executor=lambda _:pytest.fail('First reading replaced'))
    assert first['route']['route_key']!=second['route']['route_key']
    assert setup[0].execute('SELECT COUNT(*) FROM news_navigation_pair_v2').fetchone()[0]==2
    assert setup[0].execute('SELECT COUNT(*) FROM news_routing_scope_v2').fetchone()[0]==2


def test_completed_pipeline_retires_covered_incomplete_scope_without_rejudgment(world, setup):
    index = setup[3]
    index.status, index.index_hash = 'partial', 'old-index'
    first = run(world, setup, screening_executor=lambda _: {'decision': 'exclude'})
    old_key = first['targeted']['check_coverage']['run_key']
    snapshot = setup[0].execute('SELECT result_json FROM news_screening_run_v2 WHERE run_key=?', (old_key,)).fetchone()[0]
    index.status, index.index_hash = 'complete', 'full-index'
    second = run(world, setup, screening_executor=lambda _: pytest.fail('Successful judgment repeated'))
    assert second['targeted']['status'] == 'complete'
    proof = setup[0].execute('SELECT * FROM news_screening_supersession_v2 WHERE run_key=?', (old_key,)).fetchone()
    assert proof['replacement_key'] == second['targeted']['check_coverage']['run_key']
    assert snapshot == setup[0].execute('SELECT result_json FROM news_screening_run_v2 WHERE run_key=?', (old_key,)).fetchone()[0]
    assert second == run(world, setup, screening_executor=lambda _: pytest.fail('Repeated call'))


@pytest.mark.parametrize('status,entries', [('partial',['a']), ('complete',[])])
def test_retrieval_completion_does_not_forge_object_negatives_or_shared_completion(world,setup,status,entries):
    setup[3].status,setup[3].entries = status,entries
    result = run(world,setup,screening_executor=lambda _:{'decision':'exclude'})
    assert result['targeted']['status']==('complete' if status=='complete' else 'pending')
    assert not result['coverage_complete']  # Shared eligibility is still queued.
    assert setup[0].execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0]==0


def test_partial_retrieval_is_retried_but_successful_tasks_are_not(world,setup):
    setup[3].status='partial'
    first = run(world,setup,screening_executor=lambda _:{'decision':'exclude'})
    setup[3].status='complete'
    second = run(world,setup,screening_executor=lambda _:pytest.fail('Successful task repeated'))
    assert first['targeted']['status']=='pending'
    assert second['targeted']['status']=='complete' and setup[3].calls==2


def test_targeted_failure_does_not_cancel_shared_queue(world,setup):
    setup[3].recall=lambda *_args,**_kw: (_ for _ in ()).throw(RuntimeError('Recall unavailable'))
    # The common source has no exact driver mention, but the shared scan must finish.
    result = run(world,setup)
    assert result['shared']['status']=='pending' and result['shared']['mention_scan_complete']
    assert 'Recall unavailable' in result['targeted']['error']
    assert result['route'] is None and not result['coverage_complete']


def test_wrong_index_profile_scope_rejected_before_any_shared_or_reading_jobs(world,setup):
    profiles = deepcopy(world.profiles)
    profiles['a']['identity']['name']='Different'
    result = run(world,setup,profiles=profiles)
    assert 'recall_profile_scope_mismatch' in result['preparation_error']
    for table in ['news_screening_task_v2','news_standard_reading_v2','market_driver_reading_v2','news_routing_scope_v2']:
        assert setup[0].execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==0


def test_changed_source_does_not_write_successful_route(world,setup):
    conn=setup[0]
    conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed'")
    conn.commit()
    result = run(world,setup,source_executor=lambda _:pytest.fail('Source changed'))
    assert result['source']['status']=='source_changed' and result['route'] is None
    assert conn.execute('SELECT COUNT(*) FROM news_routing_scope_v2').fetchone()[0]==0


def policy_news():
    from app.data_history.news import upsert_news_records
    return upsert_news_records([{'title':'人民银行', 'summary':'An event occurred.',
        'published_at':'2026-09-01T09:00:00+08:00'}], source_id='fixture')['news_ids'][0]


def source_reply(_):
    return {'model':'fixture', 'raw':json.dumps({'events':[{'event_id':'e0','category':'other',
        'actors':[], 'action_text':'An event occurred.', 'objects':[], 'mode':'reported',
        'negated':False, 'negation_text':'', 'event_time_text':'', 'condition_text':'',
        'claim':'An event occurred.', 'evidence_ids':['s1']}], 'unknowns':[]})}


def eligibility_reply(task, selected=('pboc',)):
    from test_driver_eligibility import response
    return response(task['packet'],selected)


def test_implicit_selection_not_name_match_controls_shared_explanation_queue(world,setup):
    result=run(world,setup,eligibility_executor=lambda task:eligibility_reply(task,('fomc',)),
        screening_executor=lambda _:{'decision':'exclude'})
    assert result['route']['input']['shared_recall']['proposals']==[]
    assert result['shared']['eligibility_complete']
    assert [j['driver_key'] for j in result['shared']['jobs']]==['fomc']
    assert result['shared']['jobs'][0]['status']=='queued'
    assert not result['coverage_complete']


def test_explicit_all_excluded_needs_no_thirteen_explanation_calls(world,setup):
    first=run(world,setup,eligibility_executor=lambda task:eligibility_reply(task,()),
        shared_executor=lambda _:pytest.fail('Excluded driver explained'),
        screening_executor=lambda _:{'decision':'exclude'})
    second=run(world,setup,eligibility_executor=lambda _:pytest.fail('Eligibility repeated'),
        shared_executor=lambda _:pytest.fail('Excluded driver explained'))
    assert first==second
    assert first['shared']['status']=='not_applicable' and not first['shared']['jobs']
    assert first['coverage_complete'] and not first['cleanup_authorized']


def test_failed_eligibility_does_not_block_targeted_or_forge_all_excluded(world,setup):
    first=run(world,setup,eligibility_executor=lambda _:{'raw':'bad','model':'fixture'},
        screening_executor=lambda _:{'decision':'exclude'})
    assert first['targeted']['status']=='complete'
    assert first['shared']['eligibility']['status']=='failed'
    assert first['shared']['status']=='pending' and not first['coverage_complete']
    assert not first['shared']['jobs']


def test_shared_failure_still_allows_targeted_consumption(world,setup):
    nid=policy_news()
    # This index adapter represents a real recall result for the newly parsed source.
    original=setup[3].recall
    setup[3].recall=lambda material,profile,**kw:{**original(material,profile,**kw),'news_id':nid}
    def fail(_): raise RuntimeError('Shared provider failed')
    result=run(world,setup,news_id=nid,source_executor=source_reply,shared_executor=fail,
               eligibility_executor=eligibility_reply,
               screening_executor=lambda _:{'decision':'exclude'})
    assert result['targeted']['status']=='complete'
    assert result['shared']['jobs'][0]['status']=='failed'
    assert result['shared']['jobs'][0]['driver_key']=='pboc'
    assert result['route']['input']['shared_recall']['proposals'][0]['driver_key']=='pboc'
    assert result['shared']['eligibility_complete'] and not result['coverage_complete']


def test_targeted_failure_preserves_a_real_shared_proposal(world,setup):
    setup[3].recall=lambda *_args,**_kw:(_ for _ in ()).throw(RuntimeError('Target unavailable'))
    result=run(world,setup,news_id=policy_news(),source_executor=source_reply,eligibility_executor=eligibility_reply)
    assert result['shared']['jobs'][0]['status']=='queued'
    assert result['shared']['jobs'][0]['driver_key']=='pboc'
    assert result['targeted']['status']=='pending' and result['route'] is None


def test_unparsed_source_does_not_create_targeted_negative(world,setup):
    result=run(world,setup,news_id=policy_news())
    assert result['targeted']['status']=='pending' and result['route'] is None
    assert setup[0].execute('SELECT COUNT(*) FROM news_screening_run_v2').fetchone()[0]==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0]==0
    assert not result['coverage_complete']


def test_eventless_text_uses_original_context_without_creating_factual_events(world,setup):
    nid=policy_news()
    original=setup[3].recall
    setup[3].recall=lambda material,profile,**kw:{**original(material,profile,**kw),'news_id':nid}
    seen=[]
    def screen(task):
        seen.append(task)
        assert task['event']['kind']=='source_text_context'
        assert 'claim' not in task['event']
        return {'decision':'include'}
    result=run(world,setup,news_id=nid,
        source_executor=lambda _:{'raw':'{"events":[],"unknowns":[]}', 'model':'fixture'},
        eligibility_executor=lambda task:eligibility_reply(task,()),
        screening_executor=screen,navigation_executor=reject)
    assert seen and result['targeted']['status']=='complete'
    assert result['coverage_complete']
    from app.news_policy.event_profile_store import get_profile
    assert get_profile(setup[0],nid)['profile']['events']==[]
    assert len(result['targeted']['navigation']['objects'])==2
    again=run(world,setup,news_id=nid,
        source_executor=lambda _:pytest.fail('Frozen source reinterpreted'),
        screening_executor=lambda _:pytest.fail('Screened again'),
        navigation_executor=lambda _:pytest.fail('Read again'))
    assert again==result


@pytest.mark.parametrize('retrieval_status',['complete','partial'])
def test_eventless_empty_retrieval_requires_all_channels_to_finish(world,setup,retrieval_status):
    nid=policy_news()
    original=setup[3].recall
    setup[3].entries,setup[3].status=[],retrieval_status
    setup[3].recall=lambda material,profile,**kw:{**original(material,profile,**kw),'news_id':nid}
    result=run(world,setup,news_id=nid,
        source_executor=lambda _:{'raw':'{"events":[],"unknowns":[]}', 'model':'fixture'},
        eligibility_executor=lambda task:eligibility_reply(task,()),
        screening_executor=lambda _:pytest.fail('Empty recall must not call screening'))
    assert result['coverage_complete']==(retrieval_status=='complete')
    assert result['targeted']['status']==('complete' if retrieval_status=='complete' else 'pending')


def test_original_context_cannot_replace_existing_frozen_events(world,setup):
    from app.news_policy.screening_store import _validate_source
    context={'event_id':'source_context','kind':'source_text_context',
        'evidence_ids':list(world.source['spans']),
        'scope':'Original text only. No event was extracted; do not infer an occurred fact.'}
    with pytest.raises(ValueError,match='screening_source_not_frozen_or_changed'):
        _validate_source(setup[0],world.source,[context],require_all=True)


def test_route_record_is_immutable_and_not_visible_before_real_creation(world,setup):
    result = run(world,setup,screening_executor=lambda _:{'decision':'exclude'})
    get = import_module('app.news_policy.pipeline').get_route
    conn = setup[0]
    assert get(conn,result['route']['route_key'])==result['route']
    assert get(conn,result['route']['route_key'],as_of=datetime(2026,9,2,tzinfo=timezone.utc)) is None
    assert get(conn,result['route']['route_key'],as_of=datetime.now(timezone.utc)+timedelta(seconds=1))==result['route']
    assert conn.execute('SELECT COUNT(*) FROM news_screening_consumption_v2').fetchone()[0]==1
