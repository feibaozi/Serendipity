from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from importlib import import_module
import json

import pytest

from app.db import connection
from app.data_history.news import upsert_news_records
from app.news_policy.event_profile_store import ensure_profile
from app.news_policy.event_profile import traversal_source, traversal_events
from app.news_policy.traversal import Network


@pytest.fixture
def world(tmp_path,monkeypatch):
    monkeypatch.setattr(connection,'get_v2_db_path',lambda:tmp_path/'screen.db')
    nid = upsert_news_records([{'title':'Update','summary':'An event occurred.',
        'published_at':'2026-09-01T09:00:00+08:00'}],source_id='fixture')['news_ids'][0]
    conn = connection.get_conn()
    answer = {'events':[{'event_id':'e0','category':'other','actors':[],
        'action_text':'An event occurred.','objects':[],'mode':'reported','negated':False,
        'negation_text':'','event_time_text':'','condition_text':'','claim':'An event occurred.',
        'evidence_ids':['s1']}],'unknowns':[]}
    record = ensure_profile(conn,news_id=nid,executor=lambda _:{'model':'fixture','raw':json.dumps(answer)})['record']
    conn.close()
    graph = {'profiles':[{'id':oid,'terminal':False} for oid in ['a','b']],
        'edges':[{'id':'ab','source':'a','target':'b','kind':'horizontal',
                  'mechanism':'business exposure','condition':'when applicable'}]}
    profiles = {oid:{'object_id':oid,'identity':{'name':oid},'claims':[]} for oid in ['a','b']}
    return Network(graph,profiles,traversal_source(record['material']),traversal_events(record['profile']))


def module():
    return import_module('app.news_policy.screening_store')


def store(conn):
    return module().ScreeningStore(conn)


def recall(net,entries=None,status='complete'):
    return {'news_id':net.source['news_id'],'index_hash':'fixture',
        'entry_ids':['a'] if entries is None else entries,'retrieval_status':status}


def test_declare_is_queued_and_first_include_or_exclude_is_frozen(world):
    conn = connection.get_conn()
    try:
        s = store(conn)
        packet = world.packet(world.events[0],'entry','a')
        key = s.declare(packet)
        assert s.get(key)['status'] == 'queued' and s.get(key)['attempt_count'] == 0
        token = s.claim(key)
        s.finish(key,token,{'decision':'exclude'})
        assert s.claim(key) is None
        assert s.declare(packet) == key and s.get(key)['output'] == {'decision':'exclude'}
        with pytest.raises(ValueError):
            s.finish(key,token,{'decision':'include'})
    finally:
        conn.close()


@pytest.mark.parametrize('change',['news','event','prompt','identity'])
def test_wrong_source_event_prompt_or_identity_is_rejected_before_insert(world,change):
    packet = world.packet(world.events[0],'entry','a')
    if change == 'news': packet['news']['news_id'] = 'wrong'
    if change == 'event': packet['event']['claim'] = 'changed'
    if change == 'prompt': packet['prompt'] = 'changed'
    if change == 'identity': packet['target_profile']['object_id'] = 'wrong'
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError): store(conn).declare(packet)
        assert conn.execute('SELECT COUNT(*) FROM news_screening_task_v2').fetchone()[0] == 0
    finally: conn.close()


def test_bad_format_is_saved_as_failed_not_exclude_and_attempts_are_bounded(world):
    conn = connection.get_conn()
    try:
        s = store(conn)
        key = s.declare(world.packet(world.events[0],'entry','a'))
        for _ in range(3):
            owner = s.claim(key)
            assert owner
            s.finish(key,owner,{'decision':'unknown','extra':1})
        row = s.get(key)
        assert row['status'] == 'failed' and row['output'] is None and s.claim(key) is None
        assert len(row['history']) == 3 and 'unknown' in row['raw_answer']
    finally: conn.close()


def test_expired_owner_cannot_overwrite_new_claim(world,monkeypatch):
    conn = connection.get_conn()
    try:
        m = module()
        s = store(conn)
        key = s.declare(world.packet(world.events[0],'entry','a'))
        now = m.time.time()
        first = s.claim(key)
        monkeypatch.setattr(m.time,'time',lambda:now+901)
        second = s.claim(key)
        assert second and second != first
        with pytest.raises(ValueError): s.finish(key,first,{'decision':'include'})
        s.finish(key,second,{'decision':'exclude'})
        assert s.get(key)['history'][0]['status'] == 'expired'
    finally: conn.close()


def test_concurrent_claim_has_exactly_one_owner(world):
    conn = connection.get_conn()
    key = store(conn).declare(world.packet(world.events[0],'entry','a'))
    conn.close()
    def claim(_):
        c = connection.get_conn()
        try: return store(c).claim(key)
        finally: c.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        owners = list(pool.map(claim,range(2)))
    assert sum(owner is not None for owner in owners) == 1


def test_midcall_source_change_cannot_freeze_a_success(world):
    conn = connection.get_conn()
    try:
        s = store(conn)
        key = s.declare(world.packet(world.events[0],'entry','a'))
        owner = s.claim(key)
        conn.execute('UPDATE news_policy_raw_v2 SET summary=? WHERE news_id=?',('Changed',world.source['news_id']))
        conn.commit()
        s.finish(key,owner,{'decision':'include'})
        assert s.get(key)['status'] == 'failed' and 'source' in s.get(key)['error']
    finally: conn.close()


def test_coverage_resume_reuses_success_and_retains_unique_handoff(world):
    conn = connection.get_conn()
    calls = []
    try:
        def fail(packet):
            calls.append(packet['operation'])
            if packet['operation'] == 'edge': raise RuntimeError('fixture transport')
            return {'decision':'include'}
        first = module().run_screening(conn,network=world,recall=recall(world),executor=fail)
        assert first['status'] == 'pending' and first['check_coverage']['pending_task_keys']
        second = module().run_screening(conn,network=world,recall=recall(world),
            executor=lambda p:calls.append(p['operation']) or {'decision':'include'})
        assert second['status'] == 'complete' and calls == ['entry','edge','edge']
        assert len(second['reading_jobs']) == 2 and second['check_coverage']['successful_tasks'] == 2
        repeated = module().run_screening(conn,network=world,recall=recall(world),
            executor=lambda _:pytest.fail('successful judgment repeated'))
        assert repeated == second
        assert not second['check_coverage']['cleanup_authorized']
    finally: conn.close()


@pytest.mark.parametrize('entries,status',[([], 'complete'),(['a'],'partial')])
def test_no_entry_or_partial_recall_cannot_become_full_negative_coverage(world,entries,status):
    conn = connection.get_conn()
    try:
        result = module().run_screening(conn,network=world,recall=recall(world,entries,status),
            executor=lambda _:{'decision':'exclude'})
        assert result['status'] == ('no_entry' if not entries else 'pending')
        assert result['check_coverage']['final_relation_status'] == 'not_evaluated'
        assert not result['check_coverage']['cleanup_authorized']
    finally: conn.close()


def test_future_cutoff_does_not_backdate_coverage_and_pending_protects_source(world):
    conn = connection.get_conn()
    try:
        result = module().run_screening(conn,network=world,recall=recall(world))
        assert world.source['news_id'] in import_module('app.news_policy.consumption').protected_news_ids(
            conn,as_of=datetime.now(timezone.utc)+timedelta(seconds=1))
        run_key = result['check_coverage']['run_key']
        assert module().get_run(conn,run_key,as_of=datetime(2026,9,2,tzinfo=timezone.utc)) is None
    finally: conn.close()


def test_incomplete_event_scope_is_not_accepted_as_all_events_checked(world):
    changed = deepcopy(world.events)
    changed.append({**changed[0],'event_id':'invented'})
    graph = Network(world.graph,world.profiles,world.source,changed)
    conn = connection.get_conn()
    try:
        with pytest.raises(ValueError): module().run_screening(conn,network=graph,recall=recall(graph))
    finally: conn.close()


def test_new_graph_addition_only_executes_new_edge_context(world):
    conn = connection.get_conn()
    calls = []
    try:
        first = module().run_screening(conn,network=world,recall=recall(world),
            executor=lambda p:calls.append(p) or {'decision':'include'})
        graph = deepcopy(world.graph)
        graph['edges'].append({**graph['edges'][0],'id':'ab2','mechanism':'independent channel'})
        new = Network(graph,world.profiles,world.source,world.events)
        second = module().run_screening(conn,network=new,recall=recall(new),
            executor=lambda p:calls.append(p) or {'decision':'include'})
        assert len(calls) == 3 and calls[-1]['edge']['id'] == 'ab2'
        assert first['check_coverage']['run_key'] != second['check_coverage']['run_key']
        assert len(second['reading_jobs']) == 2
    finally: conn.close()


@pytest.mark.parametrize('mode',['pending','include','exclude','no_entry'])
def test_real_cleanup_cannot_bypass_unconsumed_screening_by_old_negative(world,mode):
    from app.data_history import news_lifecycle
    from app.news_policy.matching_repository import record_match
    nid = world.source['news_id']
    conn = connection.get_conn()
    try:
        conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00' WHERE news_id=?",(nid,))
        conn.commit()
        module().run_screening(conn,network=world,recall=recall(world,[] if mode=='no_entry' else ['a']),
            executor=None if mode in {'pending','no_entry'} else lambda _:{'decision':mode})
    finally: conn.close()
    record_match(news_id=nid,target_type='domain',target_id='fixture',input_hash='old',
        text_level='summary',model='fixture',prompt_version='fixture',schema_version='fixture',
        match_result='no_relation',decided_at='2026-09-02T10:00:00+08:00')
    now = datetime.now(timezone.utc)+timedelta(seconds=1)
    result = news_lifecycle._expire_unmatched_news(scopes={'domain:fixture':[{'target_type':'domain','target_id':'fixture'}]},
        cutoff=now,source_cutoff=now,driver_object_ids=[])
    assert result['expired_count'] == 0


def test_executor_cannot_mutate_recall_snapshot(world):
    conn = connection.get_conn()
    proposed = recall(world)
    try:
        def execute(_):
            proposed['retrieval_status'] = 'partial'
            proposed['entry_ids'].clear()
            return {'decision':'include'}
        result = module().run_screening(conn,network=world,recall=proposed,executor=execute)
        assert result['status'] == 'complete' and result['recall']['entry_ids'] == ['a']
    finally: conn.close()


def test_new_object_only_executes_its_unchecked_path(world):
    conn=connection.get_conn()
    calls=[]
    try:
        first=module().run_screening(conn,network=world,recall=recall(world),
            executor=lambda task:calls.append(task) or {'decision':'include'})
        previous=len(calls)
        graph,profiles=deepcopy(world.graph),deepcopy(world.profiles)
        profiles['c']={'object_id':'c','identity':{'name':'New object'},'claims':[]}
        graph['profiles'].append({'id':'c','terminal':False})
        graph['edges'].append({**graph['edges'][0],'id':'ac','target':'c'})
        expanded=Network(graph,profiles,world.source,world.events)
        second=module().run_screening(conn,network=expanded,recall=recall(expanded),
            executor=lambda task:calls.append(task) or {'decision':'include'})
        assert len(calls)==previous+1 and calls[-1]['edge']['id']=='ac'
        assert first['status']==second['status']=='complete'
        assert {r['object_id'] for r in second['reading_jobs']}=={'a','b','c'}
    finally:
        conn.close()


def test_executor_cannot_complete_a_changed_graph_snapshot(world):
    conn = connection.get_conn()
    try:
        def execute(_):
            world.graph['edges'][0]['condition'] = 'Changed during execution'
            return {'decision':'exclude'}
        with pytest.raises(ValueError,match='snapshot'):
            module().run_screening(conn,network=world,recall=recall(world),executor=execute)
        assert conn.execute('SELECT status FROM news_screening_run_v2').fetchone()[0] == 'pending'
    finally: conn.close()
