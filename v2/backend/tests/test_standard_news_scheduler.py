from datetime import datetime, timezone, timedelta

import pytest

from app.db import connection
from app.scheduler import runs
from test_matching_network import world, subject, Encoder
from test_standard_news_daily import configured, executors, navigation_reply


@pytest.fixture(autouse=True)
def isolated_scheduler_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, 'get_project_root', lambda: tmp_path)


def test_default_closeout_has_one_canonical_news_stage():
    tasks = runs._resolve_pipeline_tasks(None, profile='daily_closeout')
    stage = runs.STANDARD_NEWS_TASK
    assert tasks.count(stage) == 1
    assert tasks.index(runs.DATAHUBCO_NEWS_DAILY_TASK) < tasks.index(stage)
    assert tasks.index(stage) < tasks.index('daily_brief_update')
    retired = {'news_llm_candidate_linkage_update', 'text_evidence_input_update',
               'news_intake_lifecycle_update'}
    assert not retired.intersection(runs.ALLOWED_TASKS)
    assert 'catalyst_event_update' not in tasks
    assert not retired.intersection(runs.ANALYSIS_SNAPSHOT_TASKS)


def test_graph_rematch_is_explicit_and_not_a_daily_stage(configured, monkeypatch):
    from app.news_policy.daily import run_daily_news
    task = 'standard_news_graph_rematch'
    assert task in runs.ALLOWED_TASKS
    assert task not in runs.DAILY_CLOSEOUT_TASKS
    assert task not in runs.DOMAIN_CREATION_TASKS
    monkeypatch.setattr(runs, 'run_configured_daily_news', lambda db, **kwargs:
        run_daily_news(db, **kwargs, executors=executors(), tagger=lambda _: [], encoder=Encoder()))
    counts = []
    for _ in range(2):
        job = runs.create_daily_run(symbols=[], end_date=datetime.now().date().isoformat(), task_names=[task])
        runs.execute_daily_run(job['run_id'])
        saved = runs.get_pipeline_run(job['run_id'])
        assert saved['status'] == 'succeeded'
        result = saved['summary'][task]
        assert result['source_scope'] == 'current_graph_unresolved'
        assert result['cleanup_authorized'] is False
        counts.append(result['selected_count'])
    assert counts == [0, 0]


@pytest.mark.parametrize('profile', ['daily_closeout', 'legacy', 'analysis_snapshot', 'core_daily'])
def test_closeout_requires_collection_scope_before_opening_database(monkeypatch, profile):
    monkeypatch.setattr(runs, 'get_conn', lambda: pytest.fail('No unbounded batch'))
    result = runs._run_standard_news_daily_update({
        'profile': profile, 'end_date': '2026-09-01'})
    assert result['error_code'] == 'news.collection_scope_required'
    assert result['cleanup_authorized'] is False


@pytest.mark.parametrize('news_ids', ['article', [None], [''], ['   '], {'article': True}])
def test_news_stage_rejects_invalid_manifest_before_opening_database(monkeypatch, news_ids):
    monkeypatch.setattr(runs, 'get_conn', lambda: pytest.fail('Invalid scope must not open a batch'))
    result = runs._run_standard_news_daily_update({
        'end_date': '2026-09-01', 'collected_news_ids': news_ids})
    assert result['status'] == 'blocked'
    assert result['error_code'] == 'news.collection_scope_invalid'
    assert result['cleanup_authorized'] is False


@pytest.mark.parametrize('empty, fail_first', [(False, False), (True, False), (False, True)])
def test_collection_scope_persists_and_retry_keeps_original_ids(configured, monkeypatch, empty, fail_first):
    from app.data_history.news import upsert_news_records
    conn, _ = configured
    ids = [] if empty else [row[0] for row in conn.execute('SELECT news_id FROM news_policy_raw_v2')]
    upsert_news_records([{'title': 'Outside this collection', 'summary': 'Do not process.',
        'published_at': '2026-09-01T09:00:00+08:00'}], source_id='fixture')
    calls = []

    def model_bundle(db, **kwargs):
        from app.news_policy.daily import run_daily_news
        calls.append(kwargs['news_ids'])
        def failure(_):
            raise RuntimeError('fixture transport failure')
        def repeated(_):
            pytest.fail('Successful judgments must not repeat')
        changes = ({'source': failure} if fail_first and len(calls) == 1 else
                   {key: repeated for key in ('source', 'eligibility', 'shared', 'screening', 'navigation')}
                   if not fail_first and len(calls) > 1 else {})
        return run_daily_news(db, **kwargs, executors=executors(**changes),
                              tagger=lambda _: [], encoder=Encoder())

    monkeypatch.setattr(runs, 'run_configured_daily_news', model_bundle)
    monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
        'status': 'succeeded', 'news_ids': ids + ids})
    run = runs.create_daily_run(symbols=[], end_date=datetime.now().date().isoformat(),
        task_names=[runs.DATAHUBCO_NEWS_DAILY_TASK, runs.STANDARD_NEWS_TASK])
    runs.execute_daily_run(run['run_id'])
    saved = runs.get_pipeline_run(run['run_id'])
    assert saved['config']['collected_news_ids'] == ids
    result = saved['summary'][runs.STANDARD_NEWS_TASK]
    assert result['status'] == ('partial' if fail_first else 'succeeded')
    assert result['source_scope'] == 'collected_news_ids'
    assert result['cleanup_authorized'] is False
    assert result['selected_count'] == len(ids)
    frozen = [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2')]
    monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
        'status': 'succeeded', 'news_ids': []})
    retry = runs.retry_daily_run(run['run_id'])
    assert retry['config']['collected_news_ids'] == ids
    runs.execute_daily_run(retry['run_id'])
    assert calls == [ids, ids]
    assert runs.get_pipeline_run(retry['run_id'])['summary'][runs.STANDARD_NEWS_TASK]['status'] == 'succeeded'
    if not fail_first:
        assert frozen == [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2')]
    assert conn.execute('SELECT COUNT(*) FROM news_navigation_pair_v2').fetchone()[0] == len(ids)
    assert conn.execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0] == 0


def test_scheduled_batch_runs_published_graph_and_reuses_success(configured, tmp_path, monkeypatch):
    from app.news_policy.daily import run_daily_news

    conn, snapshot = configured
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=1)
    calls = []
    def configured_models(db, **kwargs):
        calls.append(kwargs)
        return run_daily_news(db, **kwargs, executors=executors(),
                              tagger=lambda _: [], encoder=Encoder())
    monkeypatch.setattr(runs, 'run_configured_daily_news', configured_models)
    target = datetime.now().date().isoformat()
    ids = [r[0] for r in conn.execute('SELECT news_id FROM news_policy_raw_v2')]
    config = {'end_date': target, 'news_source_cutoff_at': cutoff.isoformat(), 'collected_news_ids': ids}
    run = runs.create_daily_run(symbols=[], end_date=target,
                               task_names=[runs.STANDARD_NEWS_TASK])
    # Exercise the actual scheduler, not only its handler.
    runs._update_run(run['run_id'], config_json={**run['config'], **config})
    runs.execute_daily_run(run['run_id'])
    saved = runs.get_pipeline_run(run['run_id'])
    result = saved['summary'][runs.STANDARD_NEWS_TASK]
    assert saved['status'] == 'succeeded'
    assert result['network_id'] == snapshot['network_id']
    assert result['related_count'] == 1
    assert result['navigation_contract'] == 'article_navigation_v1'
    assert 'numeric_evaluation' not in result
    assert calls[0]['source_cutoff'] == cutoff
    assert calls[0]['archive_root'].is_relative_to(tmp_path)
    old = [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2')]
    def no_call(_):
        pytest.fail('Successful judgments must not repeat')
    def reuse(db, **kwargs):
        return run_daily_news(db, **kwargs, executors=executors(**{
            name: no_call for name in ('source', 'eligibility', 'shared', 'screening', 'navigation')}),
            tagger=lambda _: [], encoder=Encoder())
    monkeypatch.setattr(runs, 'run_configured_daily_news', reuse)
    assert runs._run_standard_news_daily_update(config)['status'] == 'succeeded'
    assert old == [tuple(row) for row in conn.execute('SELECT * FROM news_navigation_pair_v2')]


def test_unpublished_graph_blocks_without_models_or_cleanup(subject, monkeypatch):
    def no_models():
        pytest.fail('No model transport before readiness')
    monkeypatch.setattr('app.news_policy.executors.GenerativeTransport.configured', no_models)
    result = runs._run_standard_news_daily_update({'end_date': '2026-09-01', 'collected_news_ids': []})
    assert result['status'] == 'blocked'
    assert result['error_code'] == 'matching_network_not_published'
    assert result['writes_performed'] is False
    assert result['cleanup_authorized'] is False


def test_pending_scope_uses_source_timezone_and_excludes_future_news(configured):
    from app.data_history.news import upsert_news_records
    from app.scheduler.news_scope import pending_collected_news_ids
    conn, _ = configured
    saved = upsert_news_records([
        {'title': 'Local publication', 'summary': 'Inside', 'published_at': '2026-09-01T09:00:00'},
        {'title': 'Future publication', 'summary': 'Outside', 'published_at': '2026-09-01T11:00:00'},
    ], source_id='fixture')
    manifest = saved['news_ids']
    run = runs.create_daily_run(symbols=[], end_date='2026-09-01',
        task_names=[runs.STANDARD_NEWS_TASK], collected_news_ids=manifest,
        news_source_cutoff_at='2026-09-01T09:45:00+08:00')
    runs._update_run(run['run_id'], status='failed')
    result = pending_collected_news_ids(conn,
        cutoff=datetime.fromisoformat('2026-09-01T10:00:00+08:00'), exclude_run_id='new')
    assert result == [manifest[0]]


def test_next_run_recovers_only_durable_unfinished_articles(configured, monkeypatch):
    from app.data_history.news import upsert_news_records
    conn, _ = configured
    article = conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]
    upsert_news_records([{'title': 'Unassigned historical backlog', 'summary': 'Do not process.',
        'published_at': '2026-09-01T09:00:00+08:00'}], source_id='fixture')
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=1)
    first = runs.create_daily_run(symbols=[], end_date=datetime.now().date().isoformat(),
        task_names=[runs.STANDARD_NEWS_TASK], news_source_cutoff_at=cutoff.isoformat(),
        collected_news_ids=[article])
    runs._update_run(first['run_id'], status='failed', summary_json={})
    saved_before_checkpoint = []
    def collect(*, cutoff_at, on_news_ids=None):
        assert callable(on_news_ids)
        on_news_ids([])
        active = runs._load_run(second['run_id'])
        saved_before_checkpoint.append(active['config']['collected_news_ids'])
        return {'status': 'succeeded', 'news_ids': []}
    monkeypatch.setattr(runs, 'collect_news_incremental', collect)
    calls = []
    def model_bundle(db, **kwargs):
        from app.news_policy.daily import run_daily_news
        calls.append(kwargs['news_ids'])
        return run_daily_news(db, **kwargs, executors=executors(),
            tagger=lambda _: [], encoder=Encoder())
    monkeypatch.setattr(runs, 'run_configured_daily_news', model_bundle)
    def new_run():
        return runs.create_daily_run(symbols=[], end_date=datetime.now().date().isoformat(),
            task_names=[runs.DATAHUBCO_NEWS_DAILY_TASK, runs.STANDARD_NEWS_TASK])
    second = new_run()
    runs.execute_daily_run(second['run_id'])
    assert saved_before_checkpoint == [[article]]
    assert calls == [[article]]
    assert runs._load_run(second['run_id'])['status'] == 'succeeded'
    second = new_run()
    runs.execute_daily_run(second['run_id'])
    assert calls == [[article], []]
    assert conn.execute('SELECT COUNT(*) FROM news_navigation_pair_v2').fetchone()[0] == 1
    assert conn.execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0] == 0


@pytest.mark.parametrize('batch_status, expected', [
    ('complete', 'succeeded'), ('partial', 'partial'),
    ('scope_changed', 'partial'), ('blocked', 'blocked')])
def test_stage_normalizes_batch_states(subject, monkeypatch, batch_status, expected):
    monkeypatch.setattr(runs, 'run_configured_daily_news', lambda *args, **kwargs: {
        'status': batch_status, 'selected_count': 0, 'pending_count': 0,
        'error_code': 'fixture_not_ready' if batch_status == 'blocked' else None})
    result = runs._run_standard_news_daily_update({'end_date': '2026-09-01', 'collected_news_ids': []})
    assert result['status'] == expected
    assert result['quality_status'] == ('passed' if expected == 'succeeded' else expected)


def test_gate_uses_new_stage_and_never_requires_retired_stages():
    results = {task: {'status': 'succeeded'} for task in runs.DAILY_CLOSEOUT_TASKS}
    assert runs._build_daily_closeout_gate(results)['stages']['analysis_snapshot'] == 'passed'
    results[runs.STANDARD_NEWS_TASK] = {'status': 'partial'}
    assert runs._build_daily_closeout_gate(results)['stages']['analysis_snapshot'] == 'partial'
    del results[runs.STANDARD_NEWS_TASK]
    assert runs._build_daily_closeout_gate(results)['stages']['analysis_snapshot'] == 'blocked'


def test_retired_scheduler_tasks_and_candidate_route_are_not_aliases(subject):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.news_policy import router

    for task in ('news_llm_candidate_linkage_update', 'text_evidence_input_update',
                 'news_intake_lifecycle_update'):
        with pytest.raises(ValueError, match='Unsupported'):
            runs.create_daily_run(symbols=[], end_date='2026-09-01', task_names=[task])
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    with TestClient(app) as client:
        response = client.post('/api/v2/news-policy/llm-candidate-linkage',
                               json={'domain_id': 'alpha', 'as_of': '2026-09-01'})
    assert response.status_code == 404


def test_application_api_schedules_batch_and_reads_both_bound_nodes(configured, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router as scheduler_router
    from app.api.object_graph import router as graph_router
    from app.news_policy.daily import run_daily_news

    def model_bundle(db, **kwargs):
        return run_daily_news(db, **kwargs, executors=executors(),
                              tagger=lambda _: [], encoder=Encoder())
    monkeypatch.setattr(runs, 'run_configured_daily_news', model_bundle)
    ids = [r[0] for r in configured[0].execute('SELECT news_id FROM news_policy_raw_v2')]
    monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
        'status': 'succeeded', 'news_ids': ids})
    app = FastAPI()
    app.include_router(scheduler_router, prefix='/api/v2')
    app.include_router(graph_router, prefix='/api/v2')
    with TestClient(app) as client:
        posted = client.post('/api/v2/scheduler/runs', json={
            'tasks': [runs.DATAHUBCO_NEWS_DAILY_TASK, runs.STANDARD_NEWS_TASK],
            'end_date': datetime.now().date().isoformat()})
        assert posted.status_code == 200, posted.text
        run_id = posted.json()['data']['run_id']
        saved = client.get('/api/v2/scheduler/runs/' + run_id).json()['data']
        assert saved['status'] == 'succeeded', saved
        cutoff = datetime.now(timezone.utc).isoformat()
        views = []
        for domain in ('alpha', 'beta'):
            response = client.get('/api/v2/object-graph/node-impacts', params={
                'domain_id': domain, 'node_id': 'memory', 'as_of': cutoff})
            assert response.status_code == 200, response.text
            views.append(response.json()['object_view'])
        assert views[0] == views[1]
        assert len(views[0]['items']) == 1
        assert {g['direction'] for g in views[0]['items'][0]['groups']} == {'positive', 'negative'}


def test_target_day_collection_to_consumption_and_api_retry(configured, monkeypatch):
    from zoneinfo import ZoneInfo
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router as scheduler_router
    from app.api.object_graph import router as graph_router
    from app.data_history import datahubco_news_import as importer, news_incremental as collector
    from app.data_history.news_lifecycle import advance_news_source_checkpoint
    from app.data_sources.news_window import NewsWindowResult
    from app.news_policy.daily import run_daily_news
    conn, _ = configured
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
    outside = conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]
    monkeypatch.setattr(collector, 'datahubco_news_settings', lambda: {'api_key': 'fixture'})
    monkeypatch.setattr(collector, 'tushare_relay_settings', lambda: {'api_key': 'fixture'})
    sources = ['akshare_news/news_cctv', 'datahubco/news', 'tushare_relay/news', 'tushare_relay/cctv_news']
    for source in sources:
        advance_news_source_checkpoint(source, '2026-09-01T00:00:00+08:00')
    requests = []
    def read(start, end, **kwargs):
        assert start == end == today
        requests.append(kwargs['source_id'])
        return NewsWindowResult(records=[{
            'title': kwargs['source_id'], 'summary': 'An event occurred.',
            'published_at': today + 'T00:00:00+08:00'}],
            next_cursor=None, requested_window={'start_date': start, 'end_date': end},
            returned_window={'start_date': start, 'end_date': end}, source_status='ready',
            source_request_id='fixture', source_id=kwargs['source_id'], page_count=1, truncated=False)
    monkeypatch.setattr(importer, 'read_news_window', read)
    repeated = False
    def no_model(_):
        pytest.fail('Same-scope retry must not repeat successful model judgments')
    def models(db, **kwargs):
        bundle = executors(**{key: no_model for key in ('source', 'eligibility', 'shared', 'screening', 'navigation')}) if repeated else executors()
        return run_daily_news(db, **kwargs, executors=bundle, tagger=lambda _: [], encoder=Encoder())
    monkeypatch.setattr(runs, 'run_configured_daily_news', models)
    app = FastAPI()
    app.include_router(scheduler_router, prefix='/api/v2')
    app.include_router(graph_router, prefix='/api/v2')
    with TestClient(app) as client:
        posted = client.post('/api/v2/scheduler/runs', json={
            'tasks': [runs.DATAHUBCO_NEWS_DAILY_TASK, runs.STANDARD_NEWS_TASK], 'end_date': today})
        assert posted.status_code == 200, posted.text
        run_id = posted.json()['data']['run_id']
        saved = runs.get_pipeline_run(run_id)
        assert saved['status'] == 'succeeded', saved['summary']
        assert len(saved['config']['collected_news_ids']) == 4
        assert outside not in saved['config']['collected_news_ids']
        assert all(s['deferred_history']['status'] == 'not_collected'
                   for s in saved['summary'][runs.DATAHUBCO_NEWS_DAILY_TASK]['sources'])
        assert saved['summary'][runs.STANDARD_NEWS_TASK]['cleanup_authorized'] is False
        views = []
        observed_at = datetime.now(timezone.utc).isoformat()
        for domain in ('alpha', 'beta'):
            response = client.get('/api/v2/object-graph/node-impacts', params={
                'domain_id': domain, 'node_id': 'memory', 'as_of': observed_at})
            assert response.status_code == 200, response.text
            views.append(response.json()['object_view'])
        assert len(views[0]['items']) == 4
        assert views[0]['items'] == views[1]['items']
        assert 'numeric_evaluation' not in views[0]
        frozen = [tuple(r) for r in conn.execute('SELECT * FROM news_navigation_pair_v2 ORDER BY news_id,object_id')]
        repeated = True
        retried = client.post('/api/v2/scheduler/runs/' + run_id + '/retry')
        assert retried.status_code == 200, retried.text
        assert runs.get_pipeline_run(retried.json()['data']['run_id'])['status'] == 'succeeded'
        assert frozen == [tuple(r) for r in conn.execute('SELECT * FROM news_navigation_pair_v2 ORDER BY news_id,object_id')]
        assert conn.execute('SELECT COUNT(*) FROM news_policy_raw_v2').fetchone()[0] == 5
        assert requests == sources


def test_api_standalone_news_stage_does_not_scan_retained_inventory(configured, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router
    monkeypatch.setattr(runs, 'run_configured_daily_news',
                        lambda *args, **kwargs: pytest.fail('Unscoped API request must not run models'))
    app = FastAPI()
    app.include_router(router, prefix='/api/v2')
    with TestClient(app) as client:
        posted = client.post('/api/v2/scheduler/runs', json={
            'tasks': [runs.STANDARD_NEWS_TASK], 'end_date': datetime.now().date().isoformat()})
        assert posted.status_code == 200
        saved = runs.get_pipeline_run(posted.json()['data']['run_id'])
        stage = saved['summary'][runs.STANDARD_NEWS_TASK]
        assert stage['error_code'] == 'news.collection_scope_required'
        assert stage['cleanup_authorized'] is False
        assert configured[0].execute('SELECT COUNT(*) FROM news_standard_reading_v2').fetchone()[0] == 0


def test_api_partial_reading_retry_preserves_success_and_original_manifest(configured, monkeypatch):
    import json
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.scheduler import router as scheduler_router
    from app.api.object_graph import router as graph_router
    from app.data_history.news import upsert_news_records
    from app.news_policy.daily import run_daily_news

    conn, _ = configured
    selected = [conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]]
    selected += upsert_news_records([{'title': 'Second selected article', 'summary': 'An event occurred.',
        'published_at': '2026-09-01T09:10:00+08:00'}], source_id='fixture')['news_ids']
    outside = upsert_news_records([{'title': 'Unassigned old inventory', 'summary': 'An event occurred.',
        'published_at': '2026-09-01T09:20:00+08:00'}], source_id='fixture')['news_ids'][0]
    calls = dict(source=0, eligibility=0, screening=0, navigation=0)
    base = executors()
    def wrap(name):
        def execute(task):
            calls[name] += 1
            return getattr(base, name)(task)
        return execute
    def read(task):
        calls['navigation'] += 1
        if calls['navigation'] == 2:
            raise RuntimeError('isolated transport failure, not a format error')
        return navigation_reply(task)
    def models(db, **kwargs):
        assert kwargs['news_ids'] == selected
        return run_daily_news(db, **kwargs, tagger=lambda _: [], encoder=Encoder(),
            executors=executors(source=wrap('source'), eligibility=wrap('eligibility'),
                                screening=wrap('screening'), navigation=read))
    monkeypatch.setattr(runs, 'run_configured_daily_news', models)
    monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
        'status': 'succeeded', 'news_ids': selected})
    app = FastAPI()
    app.include_router(scheduler_router, prefix='/api/v2')
    app.include_router(graph_router, prefix='/api/v2')
    with TestClient(app) as client:
        request = {'tasks': [runs.DATAHUBCO_NEWS_DAILY_TASK, runs.STANDARD_NEWS_TASK],
                   'end_date': datetime.now().date().isoformat()}
        first = client.post('/api/v2/scheduler/runs', json=request).json()['data']
        saved = runs.get_pipeline_run(first['run_id'])
        assert saved['status'] == 'partial'
        stage = saved['summary'][runs.STANDARD_NEWS_TASK]
        assert stage['related_count'] == stage['pending_count'] == 1
        assert calls['navigation'] == 2  # No automatic retry for the transport failure.
        frozen = tuple(conn.execute("SELECT * FROM news_navigation_job_v2 WHERE status='succeeded'").fetchone())
        counts = dict(calls)
        cutoff = saved['config']['news_source_cutoff_at']
        monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
            'status': 'succeeded', 'news_ids': []})
        retried = client.post('/api/v2/scheduler/runs/' + first['run_id'] + '/retry').json()['data']
        recovered = runs.get_pipeline_run(retried['run_id'])
        assert recovered['status'] == 'succeeded'
        assert recovered['config']['news_source_cutoff_at'] == cutoff
        assert recovered['config']['collected_news_ids'] == selected
        assert calls['navigation'] == 3
        for name in ('source', 'eligibility', 'screening'):
            assert calls[name] == counts[name]
        assert tuple(conn.execute('SELECT * FROM news_navigation_job_v2 WHERE job_id=?', (frozen[0],)).fetchone()) == frozen
        assert conn.execute('SELECT COUNT(*) FROM news_navigation_pair_v2 WHERE news_id=?', (outside,)).fetchone()[0] == 0
        for domain in ('alpha', 'beta'):
            view = client.get('/api/v2/object-graph/node-impacts', params={
                'domain_id': domain, 'node_id': 'memory', 'as_of': datetime.now(timezone.utc).isoformat()})
            assert view.status_code == 200
            assert len(view.json()['object_view']['items']) == 2
        calls_before_repeat = dict(calls)
        repeated = client.post('/api/v2/scheduler/runs/' + recovered['run_id'] + '/retry').json()['data']
        assert runs.get_pipeline_run(repeated['run_id'])['status'] == 'succeeded'
        assert calls == calls_before_repeat


@pytest.mark.parametrize('fail_second_reading', [False, True])
@pytest.mark.parametrize('days_ago', [0, 1])
def test_full_closeout_brief_reads_same_run_news_and_recovered_explanations(configured, monkeypatch, fail_second_reading, days_ago, record_testsuite_property):
    import json
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from app.data_history.news import upsert_news_records
    from app.news_policy.daily import run_daily_news

    conn, _ = configured
    selected = [conn.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]]
    selected += upsert_news_records([{'title': 'Second handoff article', 'summary': 'An event occurred.',
        'published_at': '2026-09-01T09:10:00+08:00'}], source_id='fixture')['news_ids']
    calls = {'reading': 0}
    def read(task):
        calls['reading'] += 1
        if fail_second_reading and calls['reading'] == 2:
            raise RuntimeError('isolated reading transport error')
        return navigation_reply(task)
    def models(db, **kwargs):
        return run_daily_news(db, **kwargs, tagger=lambda _: [], encoder=Encoder(),
            executors=executors(navigation=read))
    monkeypatch.setattr(runs, 'run_configured_daily_news', models)
    monkeypatch.setattr(runs, '_run_datahubco_news_daily_update', lambda config, **kwargs: {
        'status': 'succeeded', 'news_ids': selected})
    # Keep real collection manifests, news handling and brief construction;
    # replace unrelated market providers and quantitative calculations only.
    for name in ('_run_audit', '_run_market_universe_quality_scan',
        '_run_choice_sector_membership_update', '_run_choice_sector_canonical_update',
        '_run_formal_market_breadth_update', '_run_overseas_fact_update', '_run_overseas_fact_metrics_update',
        '_run_overseas_fact_context_linkage_update', '_run_financial_update', '_run_stock_fact_update',
        '_run_market_snapshot_update', '_run_quality_gap_review', '_run_market_environment_update',
        '_run_theme_score_snapshot_update', '_run_theme_stage_snapshot_update',
        '_run_chain_opportunity_snapshot_update', '_run_trade_signal_snapshot_update', '_run_quality_summary'):
        monkeypatch.setattr(runs, name, lambda *args, **kwargs: {'status': 'succeeded'})
    quantitative_cutoffs = []
    def quantitative(config):
        quantitative_cutoffs.append(config['analysis_cutoff'])
        return {'status': 'succeeded'}
    for name in ('_run_theme_score_snapshot_update', '_run_theme_stage_snapshot_update',
                 '_run_chain_opportunity_snapshot_update', '_run_trade_signal_snapshot_update'):
        monkeypatch.setattr(runs, name, quantitative)
    target = (datetime.now(ZoneInfo('Asia/Shanghai')).date() - timedelta(days=days_ago)).isoformat()
    monkeypatch.setattr(runs, '_run_market_universe_daily_update', lambda config: {
        'status': 'succeeded', 'as_of_date': target})
    monkeypatch.setattr(runs, '_daily_closeout_input_gate', lambda results: {'status': 'ready'})
    def bind(config, environment):
        config['analysis_universe_snapshot_id'] = 'fixture-universe'
        return {'status': 'ready', 'trade_date': target, 'universe_snapshot_id': 'fixture-universe'}
    monkeypatch.setattr(runs, '_bind_analysis_scope', bind)
    first = runs.create_daily_run(symbols=[], full_market=True, profile='daily_closeout',
        end_date=target, theme_domain_ids=['alpha'])
    assert first['task_names'] == runs.DAILY_CLOSEOUT_TASKS
    runs.execute_daily_run(first['run_id'])
    saved = runs.get_pipeline_run(first['run_id'])
    original_cutoff = saved['config']['analysis_cutoff']
    text_count = saved['summary']['daily_brief_update']['briefs'][0]['text_relation_count']
    assert text_count == (1 if fail_second_reading else 2)
    frozen = [tuple(r) for r in conn.execute("SELECT * FROM news_navigation_job_v2 WHERE status='succeeded' ORDER BY job_id")]
    repeat = runs.retry_daily_run(first['run_id'])
    runs.execute_daily_run(repeat['run_id'])
    recovered = runs.get_pipeline_run(repeat['run_id'])
    assert recovered['summary'][runs.STANDARD_NEWS_TASK]['status'] == 'succeeded'
    assert recovered['config']['news_source_cutoff_at'] == saved['config']['news_source_cutoff_at']
    assert recovered['config']['collected_news_ids'] == selected
    assert recovered['summary']['daily_brief_update']['briefs'][0]['text_relation_count'] == 2
    assert calls['reading'] == (3 if fail_second_reading else 2)
    assert quantitative_cutoffs == [original_cutoff] * 4 + [recovered['config']['analysis_cutoff']] * 4
    for row in frozen:
        assert tuple(conn.execute('SELECT * FROM news_navigation_job_v2 WHERE job_id=?', (row[0],)).fetchone()) == row
    if fail_second_reading:
        latest = conn.execute('SELECT MAX(decided_at) FROM news_navigation_job_v2').fetchone()[0]
        assert latest > datetime.fromisoformat(original_cutoff).timestamp()
        assert latest <= datetime.fromisoformat(recovered['config']['text_observation_cutoff']).timestamp()
    record_testsuite_property('handoff_' + str(days_ago) + '_' + str(fail_second_reading), json.dumps({'first_text_relations': text_count,
        'recovered_text_relations': 2, 'reading_calls': calls['reading'],
        'source_cutoff_preserved': True, 'analysis_cutoffs': quantitative_cutoffs,
        'text_observation_cutoff': recovered['config']['text_observation_cutoff'],
        'old_success_unchanged': True, 'full_task_order': first['task_names']}, ensure_ascii=False))
