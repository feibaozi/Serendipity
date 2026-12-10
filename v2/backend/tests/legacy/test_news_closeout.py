from copy import deepcopy
from datetime import datetime, timezone
from importlib import import_module
import json

import pytest

from test_news_pipeline import world, setup, run, reject, eligibility_reply
from test_news_pipeline import answer


def module():
    return import_module('app.news_policy.lifecycle')


def context(world, setup):
    return dict(news_id=world.source['news_id'], graph=world.graph, profiles=world.profiles,
        index_hash=setup[3].index_hash, driver_object_ids=list(setup[2].values()),
        as_of=datetime.now(timezone.utc))


def finish(world, setup, *, related=False, selected=(), shared=None):
    result = run(world, setup,
        eligibility_executor=lambda task: eligibility_reply(task, selected),
        shared_executor=shared,
        screening_executor=lambda _: {'decision': 'include' if related else 'exclude'},
        navigation_executor=(lambda _: {'raw': json.dumps(answer()),
                                    'model': 'fixture'}) if related else reject)
    return result


def age(setup):
    setup[0].execute("UPDATE news_intake_state_v2 SET first_seen_at='2026-09-01T10:00:00+08:00'")
    setup[0].commit()


def test_pipeline_returns_one_verified_completion_without_legacy_matching(world, setup):
    result = finish(world, setup)
    assert result['completion']['status'] == 'unrelated'
    assert result['coverage_complete'] and not result['cleanup_authorized']
    assert setup[0].execute('SELECT COUNT(*) FROM news_object_match_v2').fetchone()[0] == 0


def test_expiration_needs_no_legacy_match_rows_and_removes_new_payload_copies(world, setup):
    finish(world, setup)
    age(setup)
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['status'] == 'unrelated' and result['action'] == 'expired'
    for table in ['news_policy_raw_v2', 'news_event_profile_v2', 'news_screening_run_v2',
                  'news_routing_scope_v2', 'news_driver_eligibility_v2']:
        assert setup[0].execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] == 0
    assert setup[0].execute('SELECT lifecycle_status FROM news_intake_state_v2').fetchone()[0] == 'expired'
    assert module().finalize_news(setup[0], **context(world, setup))['action'] == 'already_expired'
    from app.data_history.news import upsert_news_records
    duplicate = upsert_news_records([{'title': 'Update', 'summary': 'An event occurred.',
        'published_at': '2026-09-01T09:00:00+08:00'}], source_id='fixture')
    assert duplicate['expired_duplicate_count'] == 1


def test_valid_ordinary_relationship_keeps_news(world, setup):
    finish(world, setup, related=True)
    age(setup)
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['status'] == 'related' and result['action'] == 'retain'
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 1


@pytest.mark.parametrize('related', [True, False])
def test_old_scope_hold_only_blocks_cleanup_not_current_completion(world, setup, monkeypatch, related):
    finish(world, setup, related=related)
    age(setup)
    monkeypatch.setattr(module(), 'screening_holds', lambda *a, **kw: {world.source['news_id']})
    result=module().finalize_news(setup[0],**context(world,setup))
    assert result['status']==('related' if related else 'unrelated')
    assert result['action']=='retain' and not result['cleanup_authorized']
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0]==1


@pytest.mark.parametrize('change', ['index', 'graph', 'profile', 'source', 'source_version', 'historical', 'receipt'])
def test_old_success_cannot_authorize_a_different_current_scope(world, setup, change):
    finish(world, setup)
    age(setup)
    kw = context(world, setup)
    if change == 'index': kw['index_hash'] = 'new-index'
    if change == 'graph':
        kw['graph'] = deepcopy(world.graph)
        kw['graph']['edges'].append({**world.graph['edges'][0], 'id': 'new-edge'})
    if change == 'profile':
        kw['profiles'] = deepcopy(world.profiles)
        kw['profiles']['b']['identity']['name'] = 'Changed'
    if change == 'source':
        setup[0].execute("UPDATE news_policy_raw_v2 SET summary='Changed'")
        setup[0].commit()
    if change == 'historical': kw['as_of'] = datetime(2026, 9, 2, tzinfo=timezone.utc)
    if change == 'source_version':
        setup[0].execute("UPDATE news_event_profile_v2 SET prompt_version='Changed'")
        setup[0].commit()
    if change == 'receipt':
        setup[0].execute("UPDATE news_screening_consumption_v2 SET state_hash='Changed'")
        setup[0].commit()
    result = module().finalize_news(setup[0], **kw)
    assert result['status'] == 'pending' and result['action'] == 'retain'
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 1


def test_young_unrelated_news_remains_available_for_new_objects(world, setup):
    finish(world, setup)
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['status'] == 'unrelated' and result['reason'] == 'retention_not_elapsed'


def test_empty_retrieval_is_scope_completion_not_per_object_exclusion(world, setup):
    setup[3].entries=[]
    result=finish(world,setup)
    assert result['targeted']['screening_status']=='no_entry'
    assert result['targeted']['consumption']['result']['reason']=='no_candidates_in_current_scope'
    assert result['completion']['status']=='unrelated'
    assert not result['cleanup_authorized']
    assert setup[0].execute('SELECT COUNT(*) FROM news_screening_task_v2').fetchone()[0]==0
    assert setup[0].execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0]==0
    age(setup)
    changed=context(world,setup)
    changed['index_hash']='new-object-index'
    assert module().finalize_news(setup[0],**changed)['status']=='pending'
    assert module().finalize_news(setup[0],**context(world,setup))['action']=='expired'


def test_empty_retrieval_cannot_hide_shared_pending_or_partial_retrieval(world,setup):
    setup[3].entries=[]
    finish(world,setup,selected=('pboc',))
    age(setup)
    assert module().finalize_news(setup[0],**context(world,setup))['status']=='pending'


def test_empty_retrieval_tampered_to_contain_candidates_is_not_consumed(world,setup):
    setup[3].entries=[]
    result=finish(world,setup)
    key=result['targeted']['check_coverage']['run_key']
    row=setup[0].execute('SELECT result_json FROM news_screening_run_v2 WHERE run_key=?',(key,)).fetchone()
    frozen=json.loads(row[0])
    frozen['candidates']=['a']
    setup[0].execute('UPDATE news_screening_run_v2 SET result_json=? WHERE run_key=?',(json.dumps(frozen),key))
    setup[0].commit()
    from app.news_policy.consumption import consume_run
    with pytest.raises(ValueError,match='invalid_empty_retrieval_result'):
        consume_run(setup[0],key)
    assert module().assess_news(setup[0],**context(world,setup))['status']=='pending'


def test_market_explanation_pending_keeps_the_whole_news(world, setup):
    finish(world, setup, selected=('pboc',))
    age(setup)
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['status'] == 'pending' and result['action'] == 'retain'


def test_valid_archive_reference_is_not_overridden_by_unrelated_result(world, setup, tmp_path):
    finish(world, setup)
    age(setup)
    setup[0].execute('''INSERT INTO news_archive_index_v2
        (archive_id,news_id,content_hash,archive_uri,archive_format,archived_at)
        VALUES ('fixture',?,'fixture','archive://fixture.jsonl.gz','jsonl.gz','2026-09-02')''',
        (world.source['news_id'],))
    setup[0].commit()
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['action'] == 'retain' and result['reason'] == 'referenced'


def test_new_standard_relation_can_enter_existing_compressed_archive(world, setup, tmp_path):
    from app.data_history.news_archive import archive_news_records, read_archived_news
    finish(world, setup, related=True)
    result = archive_news_records(news_ids=[world.source['news_id']], archive_root=tmp_path/'archive')
    assert result['archived_count'] == 1
    assert read_archived_news(news_id=world.source['news_id'], archive_root=tmp_path/'archive')['verified_count'] == 1


def test_empty_shared_explanation_payload_is_removed_only_after_legal_expiration(world, setup):
    from test_driver_negative_coverage import explain
    from app.news_policy.driver_eligibility import ensure_eligibility
    from test_driver_eligibility import response
    conn, catalog, ids, _ = setup
    ensure_eligibility(conn, news_id=world.source['news_id'], catalog=catalog, driver_ids=ids,
        executor=lambda task: response(task['packet'], ['pboc']))
    explain((conn, world.source['news_id'], catalog, ids))
    finish(world, setup)
    assert module().finalize_news(conn, **context(world, setup))['action'] == 'retain'
    assert conn.execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 1
    age(setup)
    assert module().finalize_news(conn, **context(world, setup))['action'] == 'expired'
    assert conn.execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 0


@pytest.mark.parametrize('direction', ['positive', 'negative'])
def test_market_impact_in_either_direction_is_related_and_preserved(world, setup, direction):
    def explain(packet):
        return {'model': 'fixture', 'raw': json.dumps({'impacts': [{'outcome': 'Financing effect',
            'direction': direction, 'markets': ['CN_A'], 'mechanism': 'Policy transmission',
            'conditions': ['If implemented'], 'news_refs': [next(iter(packet['news']['spans']))],
            'horizon': 'Unknown'}], 'limitations': []})}
    finish(world, setup, selected=('pboc',), shared=explain)
    age(setup)
    result = module().finalize_news(setup[0], **context(world, setup))
    assert result['status'] == 'related' and result['action'] == 'retain'
    assert setup[0].execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 1


def test_failed_delete_rolls_back_payload_removal_and_tombstone(world, setup):
    import sqlite3
    finish(world, setup, selected=('pboc',), shared=lambda _: {
        'model': 'fixture', 'raw': '{"impacts":[],"limitations":[]}'})
    age(setup)
    setup[0].executescript('''CREATE TRIGGER fixture_block BEFORE DELETE ON news_policy_raw_v2
        BEGIN SELECT RAISE(ABORT, 'fixture_delete_failed'); END;''')
    with pytest.raises(sqlite3.IntegrityError, match='fixture_delete_failed'):
        module().finalize_news(setup[0], **context(world, setup))
    assert setup[0].execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 1
    assert setup[0].execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 1
    assert setup[0].execute('SELECT lifecycle_status FROM news_intake_state_v2').fetchone()[0] == 'active'


def test_single_article_check_does_not_scan_other_news_scopes(world, setup, monkeypatch):
    from app.news_policy import consumption
    finish(world, setup)
    original = consumption.get_run
    checked = []
    def tracked(conn, key, **kwargs):
        checked.append(key)
        return original(conn, key, **kwargs)
    monkeypatch.setattr(consumption, 'get_run', tracked)
    assert consumption.protected_news_ids(setup[0], as_of=datetime.now(timezone.utc), news_id='not-this-news') == set()
    assert checked == []
