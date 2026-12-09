from importlib import import_module
import json

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.object_graph.market_drivers import load_catalog, register_catalog


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path/'profiled.db')
    connection.init_db()
    catalog = load_catalog()
    conn = connection.get_conn()
    try:
        ids = register_catalog(conn,catalog)
        conn.commit()
    finally:
        conn.close()
    news_id = upsert_news_records([{'title':'Policy news','summary':'A policy statement.',
        'published_at':'2026-09-01T09:00:00+08:00'}], source_id='fixture')['news_ids'][0]
    return news_id, catalog, ids


def run(world, *, prepare, executor=None):
    nid,catalog,ids = world
    conn = connection.get_conn()
    try:
        return import_module('app.news_policy.routing').dispatch_profiled_channels(conn,
            news_id=nid,catalog=catalog,driver_ids=ids,prepare=prepare,source_executor=executor)
    finally:
        conn.close()


def test_queued_source_does_not_prepare_or_invent_branch_decisions(world):
    result = run(world,prepare=lambda *_: pytest.fail('Source not ready'))
    assert result['source']['status'] == 'queued'
    assert result['shared']['status'] == result['targeted']['status'] == 'pending'
    assert not result['coverage_complete']


def test_one_frozen_profile_feeds_both_channels_and_raw_event_retrieval_union(world):
    calls, prepared = [], []
    def execute(task):
        calls.append(task)
        return {'model':'fixture','raw':json.dumps({'events':[], 'unknowns':['No identifiable event']})}
    def prepare(material, profile, inputs):
        prepared.append((material,profile,inputs))
        return {'driver_keys':['pboc'], 'targeted':lambda: {
            'news_id':world[0], 'status':'no_entry', 'reading_jobs':[]}}
    first = run(world,prepare=prepare,executor=execute)
    second = run(world,prepare=prepare,executor=lambda _: pytest.fail('Source parsed twice'))
    assert len(calls) == 1 and len(prepared) == 2
    assert first == second
    assert first['source']['status'] == 'succeeded' and first['shared']['status'] == 'pending'
    assert {u['kind'] for u in prepared[0][2]['units']} == {'raw'}


def test_source_provider_failure_is_not_frozen_as_no_relation(world):
    def fail(_):
        raise RuntimeError('Fixture provider unavailable')
    result = run(world,prepare=lambda *_: pytest.fail('Source failed'),executor=fail)
    assert result['source']['status'] == 'failed' and not result['coverage_complete']


def test_preparation_failure_does_not_discard_valid_source_profile(world):
    def fail(*_):
        raise RuntimeError('Fixture retrieval unavailable')
    result = run(world,prepare=fail,executor=lambda _: {'model':'fixture','raw':'{"events":[],"unknowns":[]}'})
    assert result['source']['status'] == 'succeeded'
    assert result['targeted']['status'] == 'pending'
    assert 'Fixture retrieval unavailable' in result['preparation_error']


def test_invalid_common_metadata_does_not_run_models_or_claim_no_relation(world):
    conn = connection.get_conn()
    try:
        conn.execute('UPDATE news_policy_raw_v2 SET published_at=NULL WHERE news_id=?',(world[0],))
        conn.commit()
    finally:
        conn.close()
    result = run(world,prepare=lambda *_: pytest.fail('Metadata invalid'),
                 executor=lambda _: pytest.fail('Metadata invalid'))
    assert result['source']['status'] == 'input_invalid'
    assert result['targeted']['status'] == 'pending' and not result['coverage_complete']


@pytest.mark.parametrize('retrieval_status', ['complete','partial'])
def test_recalled_targeted_preserves_partial_retrieval_and_does_not_call_llm(retrieval_status, monkeypatch):
    routing = import_module('app.news_policy.routing')
    class Index:
        def recall(self,material,profile,*,encoder):
            return {'news_id':'fixture','entry_ids':['a'],'retrieval_status':retrieval_status,
                    'candidates':{'a':[]},'coverage_complete':False}
    class Finite:
        def __init__(self,graph,profiles,source,events):
            assert source['news_id'] == 'fixture' and events
        def run(self,entries,store):
            assert entries == ['a'] and store == 'saved'
            return {'news_id':'fixture','status':'complete','reading_jobs':[{'object_id':'a'}]}
    monkeypatch.setattr(routing,'Network',Finite,raising=False)
    m = {'material_id':'fixture','published_at':'2026-09-01','material_kind':'summary',
         'spans':{'s0':{'text':'Original'}}}
    from app.news_policy.event_profile import Event
    event = {'event_id':'e0','category':'other','actors':[],'action_text':'Original',
             'objects':[],'mode':'reported','negated':False,'negation_text':'','event_time_text':'',
             'condition_text':'','claim':'Original','evidence_ids':['s0']}
    assert set(event) == set(Event.model_fields)
    result = routing.run_recalled_targeted(material=m,profile={'events':[event]},index=Index(),
        graph={},profiles={},store='saved')
    assert result['status'] == ('complete' if retrieval_status == 'complete' else 'pending')
    assert result['reading_jobs'] == [{'object_id':'a'}]
    assert result['traversal_status'] == 'complete'


def test_no_source_event_cannot_become_negative_coverage():
    routing = import_module('app.news_policy.routing')
    class Index:
        def recall(self,*args,**kwargs):
            return {'news_id':'fixture','entry_ids':[],'retrieval_status':'complete'}
    result = routing.run_recalled_targeted(material={'material_id':'fixture'},profile={'events':[]},
        index=Index(),graph={},profiles={},store=None)
    assert result['status'] == 'pending' and result['reason'] == 'no_identifiable_source_events'
