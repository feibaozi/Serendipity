"""Analysis-only consumption must not restart paused news work or hide its results."""
from app.scheduler import runs


def test_explicit_analysis_tasks_do_not_expand_to_news_or_cleanup():
    tasks = ['market_environment_update', 'theme_score_snapshot_update',
             'theme_stage_snapshot_update', 'chain_opportunity_snapshot_update',
             'trade_signal_snapshot_update', 'daily_brief_update']
    assert runs._resolve_pipeline_tasks(tasks, profile='analysis_snapshot') == tasks


def test_brief_diagnostics_separate_text_readiness_from_quantitative_block(monkeypatch):
    def brief(**kwargs):
        assert kwargs['trade_date'] == '2026-09-30'
        return {'ok': True, 'data': {'trade_date': kwargs['trade_date'], 'status': 'blocked',
            'market': {'quality_status': 'missing'}, 'domain': {'text_impact': {
                'status': 'ready', 'objects': [{'items': [{'id': 'r1'}, {'id': 'r2'}]}],
                'shared': {'impacts': [{'id': 's1'}]}}},
            'risk_flags': [{'code': 'market_environment_missing'}], 'writes_performed': False}}
    monkeypatch.setattr(runs, 'build_daily_research_brief', brief)
    result = runs._run_daily_brief_update({'end_date': '2026-09-30', 'theme_domain_ids': ['demo']})
    assert result['status'] == 'blocked'
    assert result['writes_performed'] is False
    row = result['briefs'][0]
    assert row['text_impact_status'] == 'ready'
    assert row['text_relation_count'] == 2
    assert row['shared_impact_count'] == 1
    assert '文本读取=ready' in result['input_diagnostics'][0]
    assert 'market_environment_missing' in result['input_diagnostics'][0]


def test_missing_text_summary_is_not_reported_as_ready(monkeypatch):
    monkeypatch.setattr(runs, 'build_daily_research_brief', lambda **_: {
        'ok': True, 'data': {'status': 'blocked', 'domain': {}, 'market': {}}})
    result = runs._run_daily_brief_update({'end_date': '2026-09-30'})
    assert result['briefs'][0]['text_impact_status'] == 'missing'
    assert result['briefs'][0]['text_relation_count'] == 0
