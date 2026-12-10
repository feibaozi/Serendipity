from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest

from test_standard_readings import world, run_key, ensure, answer, reply
from app.db import connection
from app.data_history.news import upsert_news_records
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.event_profile import traversal_source,traversal_events
from app.news_policy.screening_store import run_screening
from app.news_policy.traversal import Network
from test_screening_store import recall


def module():
    return import_module('app.news_policy.standard_relations')


def cutoff():
    return datetime.now(timezone.utc)+timedelta(seconds=1)


def test_low_confidence_reasonable_ordinary_relation_is_admitted_once(run_key):
    reading = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        first = module().admit_reading(conn,reading['reading_id'])
        second = module().admit_reading(conn,reading['reading_id'])
        assert first == second and first['status'] == 'accepted'
        assert conn.execute('SELECT COUNT(*) FROM standard_text_relation_v2').fetchone()[0] == 1
        assert conn.execute('SELECT COUNT(*) FROM evidence_relation_v2').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM catalyst_event_v2').fetchone()[0] == 0
    finally: conn.close()


@pytest.mark.parametrize('admit_before_upgrade', [False, True])
def test_prompt_upgrade_preserves_frozen_success_and_consumption(run_key, monkeypatch, admit_before_upgrade):
    reading = ensure(run_key, executor=reply)
    conn = connection.get_conn()
    try:
        m = module()
        if admit_before_upgrade:
            m.admit_reading(conn, reading['reading_id'])
        readings = import_module('app.news_policy.standard_readings')
        monkeypatch.setattr(readings, 'PROMPT_VERSION', 'future_prompt_fixture')
        monkeypatch.setattr(readings, 'COMMON_PROMPT', 'New prompt for new jobs only')
        monkeypatch.setattr(m, 'PROMPT_VERSION', 'future_prompt_fixture', raising=False)
        assert ensure(run_key, executor=lambda _: pytest.fail('Frozen success rejudged')) == reading
        assert m.admit_reading(conn, reading['reading_id'])['status'] == 'accepted'
        view = m.object_view(conn, 'a', as_of=cutoff())
        assert view['relations'][0]['answer'] == reading['answer']
        assert view['relations'][0]['published_at'] == reading['published_at']
    finally:
        conn.close()


@pytest.mark.parametrize('field', ['prompt_version', 'schema_version'])
def test_record_version_must_match_its_frozen_input(run_key, field):
    reading = ensure(run_key, executor=reply)
    conn = connection.get_conn()
    try:
        conn.execute(f'UPDATE news_standard_reading_v2 SET {field}=? WHERE reading_id=?',
                     ('tampered', reading['reading_id']))
        conn.commit()
        with pytest.raises(ValueError, match='frozen_reading_input_mismatch'):
            module().admit_reading(conn, reading['reading_id'])
    finally:
        conn.close()


@pytest.mark.parametrize('mode',['queued','failed','unrelated','insufficient'])
def test_unready_unrelated_or_insufficient_does_not_become_accepted(run_key,mode):
    value = answer(False)
    if mode=='insufficient': value['a']['status']='insufficient_information'
    executor = None if mode=='queued' else (lambda _:{'model':'fixture',
        'raw':'broken' if mode=='failed' else json.dumps(value)})
    reading = ensure(run_key,executor=executor)
    conn = connection.get_conn()
    try:
        result = module().admit_reading(conn,reading['reading_id'])
        assert result['status'] == {'queued':'pending','failed':'pending',
            'unrelated':'unrelated','insufficient':'needs_review'}[mode]
        assert conn.execute('SELECT COUNT(*) FROM standard_text_relation_v2').fetchone()[0] == 0
    finally: conn.close()


def test_complete_object_view_preserves_opposing_outcomes_and_original_clock(world,run_key):
    reading = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        module().admit_reading(conn,reading['reading_id'])
        before = module().object_view(conn,'a',as_of=datetime(2026,9,2,tzinfo=timezone.utc))
        assert not before['relations']
        now = cutoff()
        first = module().object_view(conn,'a',as_of=now)
        later = module().object_view(conn,'a',as_of=now+timedelta(days=3))
        assert len(first['by_direction']['positive']) == len(first['by_direction']['negative']) == 1
        assert first['impact_ids'] == later['impact_ids']
        assert later['relations'][0]['age_days']-first['relations'][0]['age_days'] == pytest.approx(3)
        assert first['relations'][0]['published_at'] == world.source['published_at']
        assert first['numeric_evaluation'] == 'text_evidence_decay_v1'
        assert first['evaluation']['positive']>0 and first['evaluation']['negative']>0
        assert later['evaluation']['positive']==pytest.approx(first['evaluation']['positive']/2)
        assert later['evaluation']['negative']==pytest.approx(first['evaluation']['negative']/2)
        assert first['relations'][0]['evaluation']['half_life_days']==3
        assert first['relations'][0]['citations']['s1']['text'] == 'An event occurred.'
    finally: conn.close()


def test_acceptance_time_is_not_backdated_to_model_completion(run_key,monkeypatch):
    reading = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        m = module()
        admitted_at = reading['decided_at']+10
        monkeypatch.setattr(m.time,'time',lambda:admitted_at)
        m.admit_reading(conn,reading['reading_id'])
        assert not m.object_view(conn,'a',as_of=datetime.fromtimestamp(admitted_at-1,timezone.utc))['relations']
        assert m.object_view(conn,'a',as_of=datetime.fromtimestamp(admitted_at+1,timezone.utc))['relations']
    finally: conn.close()


def bind_fixture(conn,domain,node,oid='a'):
    conn.execute('''INSERT OR IGNORE INTO standard_object_v2 VALUES
        (?,'product_technology',?,'Fixture',?,'{}','[]','[]',?,?)''',
        (oid,oid,'fixture:'+oid,'2026-09-01T00:00:00+00:00','2026-09-01T00:00:00+00:00'))
    conn.execute('''INSERT INTO domain_node_binding_v2
        (binding_id,domain_id,node_id,object_id,config_hash,research_profile_json,reason,evidence_json,created_at)
        VALUES (?,?,?,?,'fixture','{}','fixture','[]','2026-09-01T00:00:00+00:00')''',
        (domain+':'+node,domain,node,oid))
    conn.commit()


def test_explicit_bindings_reference_same_complete_object_without_graph_inheritance(run_key):
    reading = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        module().admit_reading(conn,reading['reading_id'])
        bind_fixture(conn,'first','same-name')
        bind_fixture(conn,'second','same-name')
        bind_fixture(conn,'first','parent','b')
        now = cutoff()
        a = module().bound_node_view(conn,'first','same-name',config_hash='fixture',as_of=now)
        b = module().bound_node_view(conn,'second','same-name',config_hash='fixture',as_of=now)
        parent = module().bound_node_view(conn,'first','parent',config_hash='fixture',as_of=now)
        assert a['object_view'] == b['object_view']
        assert len(a['object_view']['impact_ids']) == 2
        assert not parent['object_view']['relations']
        assert module().bound_node_view(conn,'first','same-name',config_hash='changed',as_of=now)['status']=='stale'
        assert module().bound_node_view(conn,'third','same-name',config_hash='fixture',as_of=now)['status']=='unbound'
    finally: conn.close()


def test_run_admission_reports_missing_objects_without_false_completion(run_key):
    ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        result = module().admit_run(conn,run_key)
        assert result['status']=='pending'
        assert {r['status'] for r in result['relations']} == {'accepted','missing'}
        assert result['cleanup_authorized'] is False
    finally: conn.close()


@pytest.mark.parametrize('field',['relation_level','published_at'])
def test_stored_answer_corruption_is_not_admitted(run_key,field):
    reading = ensure(run_key,executor=reply)
    conn = connection.get_conn()
    try:
        if field=='relation_level':
            conn.execute("UPDATE news_standard_reading_v2 SET relation_level='strong'")
        else:
            conn.execute("UPDATE news_standard_reading_v2 SET published_at='2026-09-02T09:00:00+08:00'")
        conn.commit()
        with pytest.raises(ValueError): module().admit_reading(conn,reading['reading_id'])
    finally: conn.close()


def test_different_news_can_affect_same_object_in_opposite_directions(world,run_key):
    first = ensure(run_key,executor=reply)
    nid = upsert_news_records([{'title':'Other update','summary':'An event occurred.',
        'published_at':'2026-09-03T09:00:00+08:00'}],source_id='fixture')['news_ids'][0]
    conn = connection.get_conn()
    try:
        source = ensure_profile(conn,news_id=nid,executor=lambda _:{'model':'fixture',
            'raw':json.dumps({'events':world.events,'unknowns':[]})})['record']
        net = Network(world.graph,world.profiles,traversal_source(source['material']),traversal_events(source['profile']))
        stage = run_screening(conn,network=net,recall=recall(net),executor=lambda _:{'decision':'include'})
        value = answer()
        value['evaluations'] = value['evaluations'][1:]
        second = import_module('app.news_policy.standard_readings').ensure_reading(conn,
            run_key=stage['check_coverage']['run_key'],object_id='a',
            executor=lambda _:{'model':'fixture','raw':json.dumps(value)})
        for reading in (first,second): module().admit_reading(conn,reading['reading_id'])
        result = module().object_view(conn,'a',as_of=cutoff())
        assert len(result['relations']) == 2
        assert len(result['by_direction']['positive']) == 1
        assert len(result['by_direction']['negative']) == 2
        assert len(set(result['impact_ids'])) == 3
        assert {r['news_id'] for r in result['relations']} == {world.source['news_id'],nid}
    finally: conn.close()


def test_valid_relation_without_outcome_is_context_not_an_invented_impact(run_key):
    value = answer()
    value['evaluations'] = []
    reading = ensure(run_key,executor=lambda _:{'model':'fixture','raw':json.dumps(value)})
    conn = connection.get_conn()
    try:
        assert module().admit_reading(conn,reading['reading_id'])['status']=='accepted'
        result = module().object_view(conn,'a',as_of=cutoff())
        assert len(result['relations']) == 1 and not result['impact_ids']
    finally: conn.close()
