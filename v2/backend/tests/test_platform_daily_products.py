import importlib
import importlib.util
import sqlite3

import pytest

from app.platform_data.daily_store import initialize, import_daily, read_daily, read_pending


def api():
    assert importlib.util.find_spec('app.platform_data.daily_products') is not None, 'Daily product API is missing'
    return importlib.import_module('app.platform_data.daily_products')


def row(symbol='600519.SH', day='2026-09-01', volume=100):
    return dict(instrument_id=symbol, trade_day=day, open=10, high=12,
                low=9, close=11, volume=volume, amount=1100)


def manifest(symbols=('600519.SH',), start='2026-09-01', end='2026-10-31'):
    return dict(symbols=list(symbols), aliases={s: s for s in symbols}, start=start, end=end,
                mapping_version='qdc-daily-v1', source_units={'volume': 'shares', 'amount': 'yuan'})


def definition(symbols=('600519.SH',), start='2026-09-01', end='2026-10-31'):
    return {k: v for k, v in manifest(symbols, start, end).items() if k != 'source_units'} | {
        'value_units': {'open': 'source_value', 'high': 'source_value', 'low': 'source_value', 'close': 'source_value',
                        'volume': 'shares', 'amount': 'yuan'},
        'limitations': ['Historical universe completeness and market-known time are not established.']}


@pytest.fixture
def store(tmp_path):
    path = tmp_path / 'facts.sqlite'
    initialize(path)
    return path


def test_products_share_revisions_but_only_intersecting_changes_advance(store):
    products = api()
    first = import_daily(store, [row(), row('000001.SZ')], batch_key='first',
                         input_manifest=manifest(('600519.SH', '000001.SZ')))
    for name, symbols in [('a', ('600519.SH', '000001.SZ')), ('b', ('600519.SH',))]:
        initial = import_daily(store, [row(s) for s in symbols], batch_key=name,
                               input_manifest=manifest(symbols))
        products.create_daily_product(store, name, purpose='stock_profile', publication_id=initial['id'])
    a = products.read_daily_product(store, 'a')
    assert a['manifest'] == definition(('600519.SH', '000001.SZ'))
    assert a['production_enabled'] is False
    assert a['pause_reason'] is None
    assert a['reference_path'] is a['reference_publication_id'] is None
    before_b = products.read_daily_product(store, 'b')['publication_id']
    unrelated = import_daily(store, [row('other')], batch_key='unrelated', input_manifest=manifest(('other',)))
    same = import_daily(store, [row()], batch_key='same')
    assert products.read_daily_product(store, 'a')['publication_id'] == a['publication_id']
    assert products.read_daily_product(store, 'b')['publication_id'] == before_b
    revised = import_daily(store, [row(volume=200)], batch_key='revised', input_manifest=manifest())
    assert revised['id'] > same['id'] > unrelated['id']
    for name in ('a', 'b'):
        assert products.read_daily_product(store, name)['publication_id'] == revised['id']
    assert products.read_daily_product(store, 'a')['manifest'] == a['manifest']
    assert read_daily(store, instrument_id='600519.SH', start='2026-09-01', end='2026-10-31',
                      publication_id=first['id'])[0]['volume'] == 100
    # A change to only A's other stock must not move B.
    specific = import_daily(store, [row('000001.SZ', volume=300)], batch_key='a-only')
    assert products.read_daily_product(store, 'a')['publication_id'] == specific['id']
    assert products.read_daily_product(store, 'b')['publication_id'] == revised['id']
    # Same security outside the fixed product window is unrelated too.
    import_daily(store, [row(day='2026-11-01')], batch_key='later-month')
    assert products.read_daily_product(store, 'a')['publication_id'] == specific['id']


def test_pause_resume_queries_latest_relevant_revision_not_last_batch(store):
    products = api()
    initial = import_daily(store, [row()], batch_key='initial', input_manifest=manifest())
    products.create_daily_product(store, 'a', purpose='profile', publication_id=initial['id'])
    products.set_daily_product_paused(store, 'a', 'review correction')
    relevant = import_daily(store, [row(volume=200)], batch_key='relevant')
    import_daily(store, [row('other')], batch_key='irrelevant')
    paused = products.read_daily_product(store, 'a')
    assert paused['publication_id'] == initial['id']
    assert paused['pause_reason'] == 'review correction'
    resumed = products.set_daily_product_paused(store, 'a', None)
    assert resumed['publication_id'] == relevant['id']
    assert resumed['pause_reason'] is None
    assert resumed['production_enabled'] is False
    assert products.set_daily_product_production_enabled(store, 'a', True)['production_enabled'] is True


def test_product_pointer_failure_rolls_back_facts_publication_and_pending(store):
    products = api()
    initial = import_daily(store, [row()], batch_key='initial', input_manifest=manifest())
    products.create_daily_product(store, 'a', purpose='profile', publication_id=initial['id'])
    products.create_daily_product(store, 'b', purpose='evidence', publication_id=initial['id'])
    before_pending = read_pending(store)
    with sqlite3.connect(store) as conn:
        conn.execute("CREATE TRIGGER fail_product BEFORE UPDATE OF publication_id ON daily_product "
                     "WHEN new.product_id='b' BEGIN SELECT RAISE(ABORT,'product failure'); END")
    with pytest.raises(sqlite3.IntegrityError, match='product failure'):
        import_daily(store, [row(volume=200)], batch_key='failure')
    assert products.read_daily_product(store, 'a')['publication_id'] == initial['id']
    assert products.read_daily_product(store, 'b')['publication_id'] == initial['id']
    assert read_daily(store, instrument_id='600519.SH', start='2026-09-01', end='2026-10-31')[0]['volume'] == 100
    assert read_pending(store) == before_pending
    with sqlite3.connect(store) as conn:
        assert conn.execute('SELECT COUNT(*) FROM daily_publication').fetchone()[0] == 1


def test_product_creation_and_mutation_validation(store):
    products = api()
    initial = import_daily(store, [row()], batch_key='initial', input_manifest=manifest())
    with pytest.raises(ValueError, match='Unknown publication'):
        products.create_daily_product(store, 'bad', purpose='profile', publication_id=999)
    with pytest.raises(ValueError, match='together'):
        products.create_daily_product(store, 'bad', purpose='profile', publication_id=initial['id'], reference_path='ref.sqlite')
    products.create_daily_product(store, 'a', purpose='profile', publication_id=initial['id'])
    with pytest.raises(ValueError, match='exists'):
        products.create_daily_product(store, 'a', purpose='other', publication_id=initial['id'])
    with pytest.raises(ValueError, match='Unknown product'):
        products.read_daily_product(store, 'missing')
    with pytest.raises(ValueError, match='boolean'):
        products.set_daily_product_production_enabled(store, 'a', 1)
    with pytest.raises(ValueError, match='reason'):
        products.set_daily_product_paused(store, 'a', '')


def test_product_definition_does_not_freeze_first_batch_evidence_or_unknown_units(store):
    products = api()
    original = manifest() | {'source_units': {'volume': 'lots', 'amount': 'unconfirmed'},
        'files': [{'path': 'old.parquet', 'sha256': 'old'}], 'distinct_keys': 1,
        'limitations': ['Source amount unit unconfirmed; normalized amount is null.']}
    first = import_daily(store, [row()], batch_key='initial', input_manifest=original)
    product = products.create_daily_product(store, 'a', purpose='profile', publication_id=first['id'])
    assert product['manifest'] == definition()
    assert product['manifest']['value_units']['amount'] == 'yuan'
    assert product['manifest']['value_units']['close'] == 'source_value'
    for key in ('files', 'distinct_keys', 'source_units', 'unit_evidence'):
        assert key not in product['manifest']


def test_reference_binding_is_explicit_and_stays_fixed(store, tmp_path):
    products = api()
    reference = tmp_path / 'reference.sqlite'
    with sqlite3.connect(reference) as conn:
        conn.execute('CREATE TABLE reference_publication(id INTEGER PRIMARY KEY)')
        conn.execute('INSERT INTO reference_publication VALUES(1)')
    first = import_daily(store, [row()], batch_key='initial', input_manifest=manifest())
    product = products.create_daily_product(store, 'a', purpose='profile', publication_id=first['id'],
        reference_path=reference, reference_publication_id=1)
    assert product['reference_path'] == str(reference.resolve())
    with sqlite3.connect(reference) as conn:
        conn.execute('INSERT INTO reference_publication VALUES(2)')
    import_daily(store, [row(volume=200)], batch_key='corrected')
    assert products.read_daily_product(store, 'a')['reference_publication_id'] == 1
    with pytest.raises(ValueError, match='Unknown reference publication'):
        products.create_daily_product(store, 'bad', purpose='profile', publication_id=first['id'],
            reference_path=reference, reference_publication_id=999)
