from datetime import datetime, timezone, timedelta
import pytest


def test_later_text_observation_does_not_relax_quantitative_cutoff():
    from app.scoring.context import analysis_cutoff_for_date, text_observation_for_date
    later='2026-09-11T09:00:00+08:00'
    assert text_observation_for_date('2026-09-10',later)=='2026-09-11T01:00:00+00:00'
    with pytest.raises(ValueError):
        analysis_cutoff_for_date('2026-09-10',later)
    for invalid in ('2026-09-11T09:00:00','2026-09-09T23:59:59+08:00',
                    (datetime.now(timezone.utc)+timedelta(days=1)).isoformat()):
        with pytest.raises(ValueError):
            text_observation_for_date('2026-09-10',invalid)


def test_daily_cross_day_retry_resets_only_text_observation():
    from app.scheduler import runs
    first=runs.create_daily_run(symbols=[],profile='analysis_snapshot',end_date='2026-09-10',
        task_names=[runs.STANDARD_NEWS_TASK,'daily_brief_update'],collected_news_ids=['frozen'],
        analysis_cutoff='2026-09-10T08:00:00+00:00',text_observation_mode='daily',
        text_observation_cutoff='2026-09-11T01:00:00+00:00',news_source_cutoff_at='2026-09-10T07:00:00+00:00')
    runs._update_run(first['run_id'],status='partial')
    retry=runs.retry_daily_run(first['run_id'])
    assert retry['config']['analysis_cutoff']==first['config']['analysis_cutoff']
    assert retry['config']['text_observation_cutoff'] is None
    assert retry['config']['text_observation_mode']=='daily'
    assert retry['config']['news_source_cutoff_at']==first['config']['news_source_cutoff_at']
    assert retry['config']['collected_news_ids']==['frozen']


def test_explicit_historical_retry_preserves_both_observations():
    from app.scheduler import runs
    first=runs.create_daily_run(symbols=[],profile='analysis_snapshot',end_date='2026-09-10',
        task_names=['daily_brief_update'],analysis_cutoff='2026-09-10T08:00:00+00:00')
    assert first['config']['text_observation_mode']=='historical'
    runs._update_run(first['run_id'],status='partial')
    retry=runs.retry_daily_run(first['run_id'])
    assert retry['config']['analysis_cutoff']==first['config']['analysis_cutoff']
    assert retry['config']['text_observation_mode']=='historical'
    with pytest.raises(ValueError):
        runs.create_daily_run(symbols=[],end_date='2026-09-10',analysis_cutoff='2026-09-10T08:00:00+00:00',
            text_observation_mode='historical',text_observation_cutoff='2026-09-11T01:00:00+00:00')


def test_brief_separates_live_text_from_fixed_market_and_keeps_explicit_history(monkeypatch):
    from app.research import daily_brief
    observed=[]
    original=daily_brief.brief_impacts
    def capture(conn,**kwargs):
        observed.append(kwargs['as_of'])
        return original(conn,**kwargs)
    monkeypatch.setattr(daily_brief,'brief_impacts',capture)
    market='2026-09-10T15:59:59+00:00'
    later='2026-09-11T01:00:00+00:00'
    live=daily_brief.build_daily_research_brief(trade_date='2026-09-10',as_of=market,text_as_of=later)['data']
    assert live['trade_date']=='2026-09-10' and live['analysis_cutoff']==market
    assert live['text_observation_cutoff']==later
    assert live['domain']['text_impact']['as_of']==later
    historical=daily_brief.build_daily_research_brief(trade_date='2026-09-10',as_of=market)['data']
    assert historical['domain']['text_impact']['as_of']==market
    ordinary=daily_brief.build_daily_research_brief(trade_date='2026-09-10')['data']
    assert ordinary['analysis_cutoff']==market
    assert datetime.fromisoformat(ordinary['domain']['text_impact']['as_of'])>datetime.fromisoformat(market)
    assert all(o.tzinfo is not None for o in observed)


def test_scheduler_pins_actual_text_point_after_news_not_before(monkeypatch):
    from app.scheduler import runs
    seen={}
    def news(config):
        seen['news_at']=datetime.now(timezone.utc)
        assert config['text_observation_cutoff'] is None
        return {'status':'succeeded'}
    def brief(config):
        seen['brief_config']=dict(config)
        return {'status':'succeeded'}
    monkeypatch.setattr(runs,'_run_standard_news_daily_update',news)
    monkeypatch.setattr(runs,'_run_daily_brief_update',brief)
    job=runs.create_daily_run(symbols=[],profile='analysis_snapshot',end_date='2026-09-10',
        task_names=[runs.STANDARD_NEWS_TASK,'daily_brief_update'],collected_news_ids=[])
    runs.execute_daily_run(job['run_id'])
    final=runs.get_pipeline_run(job['run_id'])
    assert final['status']=='succeeded'
    cfg=seen['brief_config']
    assert cfg['analysis_cutoff']=='2026-09-10T15:59:59+00:00'
    assert datetime.fromisoformat(cfg['text_observation_cutoff'])>=seen['news_at']


def test_old_run_without_observation_semantics_requires_new_run():
    from app.scheduler import runs
    job = runs.create_daily_run(symbols=[], end_date='2026-09-10', task_names=['daily_brief_update'])
    config = dict(job['config'])
    del config['text_observation_mode']
    runs._update_run(job['run_id'], status='partial', config_json=config)
    with pytest.raises(ValueError, match='create a new run'):
        runs.retry_daily_run(job['run_id'])


def test_brief_api_forwards_explicit_text_observation(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import research
    calls = []
    def build(**kwargs):
        calls.append(kwargs)
        return {'ok': True, 'data': kwargs}
    monkeypatch.setattr(research, 'build_daily_research_brief', build)
    app = FastAPI()
    app.include_router(research.router, prefix='/api/v2')
    with TestClient(app) as client:
        response = client.get('/api/v2/research/daily-brief', params={
            'trade_date': '2026-09-10', 'as_of': '2026-09-10T08:00:00+00:00',
            'text_as_of': '2026-09-11T01:00:00+00:00'})
        assert response.status_code == 200
    assert calls[0]['as_of'] == '2026-09-10T08:00:00+00:00'
    assert calls[0]['text_as_of'] == '2026-09-11T01:00:00+00:00'
