import json
import sqlite3

import pytest

from app.platform_data.news_import import initialize_news_intake, ingest_news, prepare_news_import, ingest_prepared_news


@pytest.fixture
def db(tmp_path):
    conn = sqlite3.connect(tmp_path / 'news.sqlite')
    conn.executescript('''
        CREATE TABLE news_policy_raw_v2(
          news_id TEXT PRIMARY KEY,published_at,event_date,title,summary,content,url,source,
          stock_code,stock_name,source_id,fetched_at,data_version,quality_status,raw_hash,raw_json);
        CREATE TABLE news_source_observation_v2(
          news_id,source_article_id,source_id,source,url,raw_hash,first_seen_at,last_seen_at,
          PRIMARY KEY(news_id,source_article_id));
        CREATE TABLE news_intake_state_v2(
          news_id TEXT PRIMARY KEY,source_id,first_seen_at,lifecycle_status,content_hash);
    ''')
    initialize_news_intake(conn)
    yield conn
    conn.close()


def article(**changes):
    return dict(news_id='external-1', title='Original title', body='Original body',
        source='em', publish_time='2026-10-08 11:16:40', publish_precision='second', **changes)


def ingest(db, rows, **kwargs):
    return ingest_news(db, rows, observed_at='2026-12-08T10:00:00+08:00', **kwargs)


def count(db, table):
    return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]


def test_backfill_and_repeat_use_existing_material_pipeline(db):
    assert ingest(db, [article()])['inserted'] == 1
    assert ingest(db, [article()])['reused'] == 1
    assert count(db, 'news_policy_raw_v2') == 1
    assert count(db, 'qdc_news_version') == 1
    assert count(db, 'qdc_news_pending') == 0


def test_url_only_update_keeps_content_and_no_new_parse(db):
    ingest(db, [article()])
    result = ingest(db, [article(url='https://example.com/article')], historical_backfill=False)
    assert result['metadata_updated'] == 1
    assert count(db, 'news_policy_raw_v2') == 1
    assert count(db, 'qdc_news_version') == 2
    assert count(db, 'qdc_news_pending') == 0
    assert db.execute('SELECT url FROM news_policy_raw_v2').fetchone()[0] == 'https://example.com/article'


def test_body_revision_preserves_old_and_requires_authority(db):
    ingest(db, [article()])
    changed = {**article(), 'body': 'Corrected body'}
    with pytest.raises(ValueError, match='authoritative'):
        ingest(db, [changed])
    result = ingest(db, [changed], historical_backfill=False, authoritative_replacement=True)
    assert result['replaced'] == 1
    assert count(db, 'news_policy_raw_v2') == 2
    assert count(db, 'qdc_news_pending') == 1
    assert {r[0] for r in db.execute('SELECT content FROM news_policy_raw_v2')} == {'Original body', 'Corrected body'}


def test_precision_and_unknown_timezone_are_preserved(db):
    day = {**article(), 'publish_time': '2026-10-08', 'publish_precision': 'day'}
    ingest(db, [day], source_timezone='Asia/Shanghai')
    assert db.execute('SELECT published_at FROM news_policy_raw_v2').fetchone()[0] is None
    metadata = json.loads(db.execute('SELECT metadata_json FROM qdc_news_version').fetchone()[0])
    assert metadata['publish_precision'] == 'day' and metadata['intraday_usable'] is False


def test_known_second_timezone_can_enter_instant_queries(db):
    ingest(db, [article()], source_timezone='Asia/Shanghai')
    assert db.execute('SELECT published_at FROM news_policy_raw_v2').fetchone()[0].endswith('+08:00')


def test_pending_failure_rolls_back_material_and_identity(db):
    db.execute("CREATE TRIGGER fail_pending BEFORE INSERT ON qdc_news_pending BEGIN SELECT RAISE(ABORT,'injected'); END")
    with pytest.raises(sqlite3.IntegrityError, match='injected'):
        ingest(db, [article()], historical_backfill=False)
    assert count(db, 'news_policy_raw_v2') == 0
    assert count(db, 'qdc_news_current') == 0
    assert count(db, 'qdc_news_version') == 0
    assert count(db, 'qdc_news_import') == 0


def test_conflicting_batch_is_rejected_before_writing(db):
    with pytest.raises(ValueError, match='Conflicting'):
        ingest(db, [article(), {**article(), 'body': 'other'}])
    assert count(db, 'news_policy_raw_v2') == 0


def test_partition_overlap_and_manifest_are_committed_once(db, tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    folder = tmp_path / 'imai_news/full'
    folder.mkdir(parents=True)
    for name in ('2026.parquet', '2026-10.parquet'):
        pq.write_table(pa.Table.from_pylist([article()]), folder / name)
    prepared = prepare_news_import(tmp_path, ['external-1'])
    assert len(prepared['records']) == 1 and prepared['manifest']['duplicate_rows'] == 1
    ingest_prepared_news(db, prepared, observed_at='2026-12-08T10:00:00+08:00')
    ingest_prepared_news(db, prepared, observed_at='2026-12-08T11:00:00+08:00')
    assert count(db, 'qdc_news_import') == 1
    assert count(db, 'news_policy_raw_v2') == 1
    assert db.execute('SELECT input_fingerprint FROM qdc_news_version').fetchone()[0]
    pq.write_table(pa.Table.from_pylist([{**article(), 'body': 'other'}]), folder / '2026-10.parquet')
    with pytest.raises(ValueError, match='Conflicting'):
        prepare_news_import(tmp_path, ['external-1'])


@pytest.mark.parametrize('precision,time,zone,available,reason', [
    ('day','2026-10-08',None,None,'invalid_source_time'),
    ('second','2026-10-08 11:16:40',None,None,'invalid_source_time'),
    ('second','2026-10-08 07:00:00','Asia/Shanghai','2026-10-08 09:00:00','qdc_after_available_cutoff'),
    ('second','2026-10-08 07:00:00','Asia/Shanghai',None,'qdc_available_time_unknown'),
])
def test_actual_batch_skips_material_not_known_before_market_open(db, tmp_path, monkeypatch, precision, time, zone, available, reason):
    from datetime import datetime
    from types import SimpleNamespace
    from app.news_policy import batch
    db.row_factory = sqlite3.Row
    ingest(db, [{**article(), 'publish_precision': precision, 'publish_time': time,
                 'available_time': available}], source_timezone=zone)
    news_id = db.execute('SELECT news_id FROM news_policy_raw_v2').fetchone()[0]
    monkeypatch.setattr(batch, 'load_required_driver_ids', lambda conn: [])

    class Catalog:
        drivers = []

        def model_copy(self, **kwargs):
            return self

        def model_dump(self, **kwargs):
            return {'drivers': []}

    def forbidden(*args, **kwargs):
        raise AssertionError('Imprecise material reached processing')

    monkeypatch.setattr(batch, 'run_news_pipeline', forbidden)
    report = batch.run_news_batch(db, catalog=Catalog(), driver_ids={},
        index=SimpleNamespace(index_hash='test', validate_profiles=lambda profiles: None),
        graph={}, profiles={}, source_cutoff=datetime.fromisoformat('2026-10-08T08:00:00+08:00'),
        archive_root=tmp_path/'archive', news_ids=[news_id])
    assert report['selected_count'] == 0
    assert report['skipped'][0]['reason'] == reason


def test_semantic_metadata_revision_keeps_old_material_time(db):
    ingest(db, [article()], source_timezone='Asia/Shanghai')
    before = db.execute('SELECT news_id,published_at,source FROM news_policy_raw_v2').fetchone()
    changed = {**article(), 'publish_time': '2026-10-08 12:00:00', 'source': 'corrected-source'}
    ingest(db, [changed], source_timezone='Asia/Shanghai', historical_backfill=False)
    assert db.execute('SELECT news_id,published_at,source FROM news_policy_raw_v2 WHERE news_id=?', (before[0],)).fetchone() == before
    assert count(db, 'news_policy_raw_v2') == 2
    assert count(db, 'qdc_news_pending') == 1
    assert db.execute('SELECT kind FROM qdc_news_pending').fetchone()[0] == 'source_metadata_review'


def test_old_content_availability_does_not_follow_current_replacement(db):
    from datetime import datetime
    from app.platform_data.news_import import news_available_at_cutoff
    original = {**article(), 'publish_time': '2026-10-08 07:00:00', 'available_time': '2026-10-08 07:00:00'}
    ingest(db, [original], source_timezone='Asia/Shanghai')
    old_id = db.execute('SELECT news_id FROM qdc_news_current').fetchone()[0]
    ingest(db, [{**original, 'body': 'Corrected', 'available_time': '2026-10-08 10:00:00'}],
           source_timezone='Asia/Shanghai', authoritative_replacement=True)
    new_id = db.execute('SELECT news_id FROM qdc_news_current').fetchone()[0]
    cutoff = datetime.fromisoformat('2026-10-08T08:00:00+08:00')
    assert news_available_at_cutoff(db, old_id, cutoff) == (True, None)
    assert news_available_at_cutoff(db, new_id, cutoff) == (False, 'qdc_after_available_cutoff')


def test_metadata_pending_failure_restores_previous_current_and_raw(db):
    ingest(db, [article()], source_timezone='Asia/Shanghai')
    old = db.execute('SELECT * FROM qdc_news_current').fetchone()
    db.execute("CREATE TRIGGER fail_meta BEFORE INSERT ON qdc_news_pending BEGIN SELECT RAISE(ABORT,'metadata-failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='metadata-failure'):
        ingest(db, [{**article(), 'publish_time': '2026-10-08 12:00:00'}],
               source_timezone='Asia/Shanghai', historical_backfill=False)
    assert db.execute('SELECT * FROM qdc_news_current').fetchone() == old
    assert count(db, 'news_policy_raw_v2') == 1
    assert count(db, 'qdc_news_version') == 1
