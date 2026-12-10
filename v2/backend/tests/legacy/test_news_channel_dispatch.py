import importlib

import pytest

from app.data_history.news import upsert_news_records
from app.db import connection
from app.news_policy import driver_repository as repo
from app.object_graph.market_drivers import load_catalog, register_catalog


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'routing.db')
    connection.init_db()
    catalog = load_catalog()
    conn = connection.get_conn()
    try:
        ids = register_catalog(conn, catalog)
        conn.commit()
    finally:
        conn.close()
    nid = upsert_news_records([{'title': 'Policy statement', 'summary': 'A retained policy statement.',
        'published_at': '2026-09-01T09:00:00+08:00'}], source_id='fixture')['news_ids'][0]
    news = {'news_id':nid, 'published_at':'2026-09-01T09:00:00+08:00',
            'source':'fixture', 'material_kind':'summary',
            'spans':{'s0':'Policy statement', 's1':'A retained policy statement.'}}
    return conn, news, catalog, ids


def dispatch(setup, keys, *, executor=None, targeted=None):
    _, news, catalog, ids = setup
    conn = connection.get_conn()
    try:
        def targeted_result():
            result = targeted() if targeted else {'status':'no_entry','reading_jobs':[]}
            return {'news_id':news['news_id'], **result}
        return importlib.import_module('app.news_policy.routing').dispatch_channels(conn,
            news=news, catalog=catalog, driver_ids=ids, proposed_driver_keys=keys,
            shared_executor=executor,
            targeted=targeted_result)
    finally:
        conn.close()


def test_proposal_is_queued_not_negative_or_completed_coverage(setup):
    result = dispatch(setup, ['pboc','pboc'])
    assert result['shared']['status'] == 'pending'
    assert len(result['shared']['jobs']) == 1
    conn = connection.get_conn()
    try:
        row = repo.get_reading(conn, setup[1]['news_id'], setup[3]['pboc'])
        assert row['status'] == 'queued' and row['attempt_count'] == 0
        assert row['answer_json'] is None
    finally:
        conn.close()
    assert result['targeted']['status'] == 'no_entry'
    assert result['coverage_complete'] is False


def test_empty_recall_is_not_a_negative_for_unproposed_drivers(setup):
    result = dispatch(setup, [])
    assert result['shared']['status'] == 'no_proposal' and not result['coverage_complete']
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_successful_shared_answer_is_frozen_and_targeted_still_runs(setup):
    calls = []
    executor = lambda p: calls.append('shared') or {'raw':'{"impacts":[],"limitations":[]}', 'model':'fixture'}
    target = lambda: calls.append('target') or {'status':'complete','reading_jobs':[{'object_id':'fixture'}]}
    first = dispatch(setup, ['pboc'], executor=executor, targeted=target)
    second = dispatch(setup, ['pboc'], executor=executor, targeted=target)
    assert calls == ['target','shared','target']
    assert first['shared']['jobs'][0]['reading_id'] == second['shared']['jobs'][0]['reading_id']
    assert first['targeted']['reading_jobs'] == second['targeted']['reading_jobs']
    assert not first['coverage_complete']  # One negative is not full catalog coverage.


def test_shared_failure_does_not_block_targeted_branch(setup):
    def fail(_):
        raise RuntimeError('Fixture provider unavailable')
    result = dispatch(setup, ['pboc'], executor=fail,
                      targeted=lambda: {'status':'complete','reading_jobs':[{'object_id':'kept'}]})
    assert result['shared']['status'] == 'pending' and result['targeted']['status'] == 'complete'
    assert result['targeted']['reading_jobs'][0]['object_id'] == 'kept'
    conn = connection.get_conn()
    try:
        assert repo.get_reading(conn, setup[1]['news_id'], setup[3]['pboc'])['status'] == 'failed'
    finally:
        conn.close()


def test_targeted_failure_does_not_revoke_successful_shared_result(setup):
    def fail():
        raise RuntimeError('Fixture graph failure')
    result = dispatch(setup, ['pboc'],
        executor=lambda p: {'raw':'{"impacts":[],"limitations":[]}', 'model':'fixture'}, targeted=fail)
    assert result['shared']['status'] == 'complete' and result['targeted']['status'] == 'pending'


def test_unregistered_role_is_rejected_before_work_is_created(setup):
    with pytest.raises(ValueError, match='unknown_driver_key'):
        dispatch(setup, ['invented'])
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT COUNT(*) FROM market_driver_reading_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_duplicate_identity_map_cannot_forge_complete_driver_coverage(setup):
    setup[3]['fomc'] = setup[3]['pboc']
    with pytest.raises(ValueError, match='canonical_driver_identity_mismatch'):
        dispatch(setup, ['pboc'])


def test_successful_negative_is_not_rejudged_after_source_expiration(setup):
    calls = []
    executor = lambda p: calls.append(p) or {'raw':'{"impacts":[],"limitations":[]}', 'model':'fixture'}
    dispatch(setup, ['pboc'], executor=executor)
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM news_policy_raw_v2')
        conn.commit()
    finally:
        conn.close()
    result = dispatch(setup, ['pboc'], executor=executor)
    assert result['shared']['status'] == 'complete' and len(calls) == 1


def test_foreign_news_result_cannot_be_bound_to_current_shared_branch(setup):
    result = dispatch(setup, [], targeted=lambda: {'news_id':'other', 'status':'complete', 'reading_jobs':[]})
    assert result['targeted']['status'] == 'pending'
    assert 'targeted_news_identity_mismatch' in result['targeted']['error']


def test_no_shared_proposal_does_not_skip_source_validation(setup):
    setup[1]['spans']['s1'] = 'Not the retained article.'
    with pytest.raises(ValueError, match='source_span_not_exact'):
        dispatch(setup, [])
