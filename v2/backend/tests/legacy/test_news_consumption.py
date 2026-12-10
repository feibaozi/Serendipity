from copy import deepcopy
from datetime import datetime,timedelta,timezone
from importlib import import_module
import json

import pytest

from test_standard_readings import world as screen_world,run_key
from test_screening_store import recall
from app.db import connection
from app.news_policy.screening_store import get_run,run_screening
from app.news_policy.traversal import Network


@pytest.fixture
def world(screen_world):
    from test_news_pipeline import setup
    generator=setup.__wrapped__(screen_world)
    next(generator)
    yield Network(screen_world.graph,screen_world.profiles,screen_world.source,screen_world.events)
    generator.close()


def module():
    return import_module('app.news_policy.consumption')


def now():
    return datetime.now(timezone.utc)+timedelta(seconds=1)


def finish(run_key,positive=False):
    from app.news_policy.navigation import navigate_run
    conn=connection.get_conn()
    try:
        def model(task):
            ids=list(task['packet']['objects'])
            chosen=[label for label,obj in task['packet']['objects'].items() if positive and obj['name']=='a']
            return {'raw':json.dumps({'groups':[{'direction':'positive','path':'Cause -> effect','condition':'If applicable','objects':chosen}] if chosen else [],
                'unknown':[],'excluded':[label for label in ids if label not in chosen]})}
        assert navigate_run(conn,run_key,transport=model)['status']=='complete'
    finally:conn.close()


def test_pending_receipt_is_idempotent_and_does_not_change_screening_snapshot(run_key):
    conn = connection.get_conn()
    try:
        before = get_run(conn,run_key)
        first = module().consume_run(conn,run_key)
        assert first['result']['status']=='pending'
        assert first==module().consume_run(conn,run_key)
        assert get_run(conn,run_key)==before
        assert conn.execute('SELECT COUNT(*) FROM news_screening_consumption_v2').fetchone()[0]==1
    finally: conn.close()


def test_complete_receipt_does_not_itself_authorize_news_deletion(world,run_key):
    finish(run_key,positive=True)
    conn = connection.get_conn()
    try:
        result = module().consume_run(conn,run_key)
        assert result['result']['status']=='complete' and not result['result']['cleanup_authorized']
        assert {r['status'] for r in result['result']['objects']}=={'related','excluded'}
        assert world.source['news_id'] not in module().protected_news_ids(conn,as_of=now())
        assert import_module('app.news_policy.lifecycle')._referenced(conn,world.source['news_id'])
    finally: conn.close()


def test_pending_to_complete_appends_receipt_without_overwriting_old_observation(run_key):
    conn = connection.get_conn()
    try:
        first = module().consume_run(conn,run_key)
        finish(run_key)
        second = module().consume_run(conn,run_key)
        assert second['receipt_id']>first['receipt_id'] and second['result']['status']=='complete'
        rows = conn.execute('SELECT result_json FROM news_screening_consumption_v2 ORDER BY receipt_id').fetchall()
        assert [json.loads(r[0])['status'] for r in rows]==['pending','complete']
        assert module().get_receipt(conn,run_key,as_of=datetime(2026,9,2,tzinfo=timezone.utc)) is None
        assert module().get_receipt(conn,run_key,as_of=now())==second
    finally: conn.close()


@pytest.mark.parametrize('kind',['no_entry','partial'])
def test_complete_empty_retrieval_finishes_but_partial_stays_protected(world,kind):
    conn = connection.get_conn()
    try:
        result = run_screening(conn,network=world,recall=recall(world,[] if kind=='no_entry' else ['a'],
            status='partial' if kind=='partial' else 'complete'),executor=lambda _:{'decision':'exclude'})
        receipt = module().consume_run(conn,result['check_coverage']['run_key'])
        assert receipt['result']['status']==('complete' if kind=='no_entry' else 'pending')
        if kind=='no_entry':
            assert receipt['result']['reason']=='no_candidates_in_current_scope'
            assert receipt['result']['objects']==[]
            assert not receipt['result']['cleanup_authorized']
        assert (world.source['news_id'] in module().protected_news_ids(conn,as_of=now()))==(kind=='partial')
    finally: conn.close()


def test_new_unfinished_scope_protects_news_after_old_scope_was_consumed(world,run_key):
    finish(run_key)
    conn = connection.get_conn()
    try:
        module().consume_run(conn,run_key)
        assert world.source['news_id'] not in module().protected_news_ids(conn,as_of=now())
        graph = deepcopy(world.graph)
        graph['edges'].append({**graph['edges'][0],'id':'ab2','mechanism':'Independent new path'})
        new = Network(graph,world.profiles,world.source,world.events)
        run_screening(conn,network=new,recall=recall(new))
        assert world.source['news_id'] in module().protected_news_ids(conn,as_of=now())
    finally: conn.close()


@pytest.mark.parametrize('change',['source','reading'])
def test_old_complete_receipt_does_not_release_changed_inputs(world,run_key,change):
    finish(run_key)
    conn = connection.get_conn()
    try:
        module().consume_run(conn,run_key)
        if change=='source':
            conn.execute("UPDATE news_policy_raw_v2 SET summary='Changed' WHERE news_id=?",(world.source['news_id'],))
        else:
            conn.execute("UPDATE news_navigation_job_v2 SET raw_answer='{}'")
        conn.commit()
        assert world.source['news_id'] in module().protected_news_ids(conn,as_of=now())
    finally: conn.close()


@pytest.mark.parametrize('positive',[False,True])
def test_real_cleanup_still_checks_final_reading_positivity_and_legacy_gates(world,run_key,positive):
    from app.data_history import news_lifecycle
    from app.news_policy.matching_repository import record_match
    finish(run_key,positive=positive)
    conn = connection.get_conn()
    try:
        module().consume_run(conn,run_key)
        conn.execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
        conn.commit()
    finally: conn.close()
    record_match(news_id=world.source['news_id'],target_type='domain',target_id='fixture',input_hash='fixture',
        text_level='summary',model='fixture',prompt_version='fixture',schema_version='fixture',
        match_result='no_relation',decided_at='2026-09-02T10:00:00+08:00')
    result = news_lifecycle._expire_unmatched_news(
        scopes={'domain:fixture':[{'target_type':'domain','target_id':'fixture'}]},
        cutoff=now(),source_cutoff=now(),driver_object_ids=[])
    assert result['expired_count']==(0 if positive else 1)


def test_historical_cleanup_cannot_delete_later_processing_evidence(world,run_key):
    finish(run_key)
    conn = connection.get_conn()
    try:
        module().consume_run(conn,run_key)
        assert world.source['news_id'] in module().protected_news_ids(conn,
            as_of=datetime(2026,9,2,tzinfo=timezone.utc))
    finally: conn.close()


def test_receipt_is_not_authority_after_its_accepted_relation_is_removed(world,run_key):
    finish(run_key,positive=True)
    conn = connection.get_conn()
    try:
        module().consume_run(conn,run_key)
        conn.execute('DELETE FROM news_navigation_pair_v2')
        conn.commit()
        assert world.source['news_id'] in module().protected_news_ids(conn,as_of=now())
    finally: conn.close()
