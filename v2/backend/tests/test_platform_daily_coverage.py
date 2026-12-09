from app.platform_data.daily_reader import stock_daily_reader
from app.platform_data.daily_store import initialize, import_daily
from app.platform_data.reference_import import publish_reference_import


def setup_publications(tmp_path):
    daily = tmp_path / 'daily.sqlite'
    reference = tmp_path / 'reference.sqlite'
    initialize(daily)
    manifest = dict(aliases={'600519.SH': '600519.XSHG'}, start='2026-09-01', end='2026-09-03')
    publication = import_daily(daily, [dict(instrument_id='600519.XSHG', trade_day=day,
        open=1, high=1, low=1, close=1, volume=10, amount=None)
        for day in ('2026-09-01', '2026-09-03')], batch_key='coverage', input_manifest=manifest)
    prepared = dict(source_root=str(tmp_path / 'source'), manifest=dict(**manifest, exchanges={'600519.XSHG': 'SSE'}),
        data=dict(shares=[], factors=[], suspensions=[], calendar=[
            ('SSE', day, 1, 1) for day in ('2026-09-01', '2026-09-02', '2026-09-03')]))
    ref = publish_reference_import(reference, prepared)
    return daily, publication['id'], reference, ref['publication_id'], prepared


def test_coverage_uses_all_observations_before_response_limit_and_pins_calendar(tmp_path):
    daily, publication, reference, ref, prepared = setup_publications(tmp_path)
    reader = stock_daily_reader(daily, publication, reference_path=reference, reference_publication_id=ref)
    prepared['data']['calendar'][1] = ('SSE', '2026-09-02', 0, 1)
    newer = publish_reference_import(reference, prepared)['publication_id']
    result = reader('600519.SH', limit=1)['data']
    coverage = result['observation_coverage']
    assert len(result['records']) == 1
    assert coverage['observed_day_count'] == 2
    assert coverage['confirmed_open_day_count'] == 3
    assert coverage['missing_observation_days'] == ['2026-09-02']
    assert coverage['continuous_observed_through'] == '2026-09-01'
    assert coverage['latest_observed_day'] == '2026-09-03'
    assert coverage['status'] == 'partial'
    assert coverage['reference_publication_id'] == ref
    current = stock_daily_reader(daily, publication, reference_path=reference,
        reference_publication_id=newer)('600519.SH')['data']['observation_coverage']
    assert current['status'] == 'observed_complete'
    assert current['continuous_observed_through'] == '2026-09-03'


def test_unknown_calendar_and_outside_scope_never_establish_complete_coverage(tmp_path):
    daily, publication, reference, ref, prepared = setup_publications(tmp_path)
    prepared['data']['calendar'][1] = ('SSE', '2026-09-02', 1, 0)
    unknown_ref = publish_reference_import(reference, prepared)['publication_id']
    reader = stock_daily_reader(daily, publication, reference_path=reference,
        reference_publication_id=unknown_ref)
    coverage = reader('600519.SH')['data']['observation_coverage']
    assert coverage['status'] == 'calendar_unknown'
    assert coverage['unknown_calendar_days'] == ['2026-09-02']
    assert coverage['continuous_observed_through'] == '2026-09-01'
    outside = reader('600519.SH', start_date='2026-08-31')['data']['observation_coverage']
    assert outside['status'] == 'calendar_unknown'
    assert '2026-08-31' in outside['unknown_calendar_days']


def test_absent_calendar_is_explicitly_unverified(tmp_path):
    daily, publication, *_ = setup_publications(tmp_path)
    coverage = stock_daily_reader(daily, publication)('600519.SH')['data']['observation_coverage']
    assert coverage['status'] == 'calendar_unverified'
    assert coverage['continuous_observed_through'] is None
    assert coverage['confirmed_open_day_count'] is None
