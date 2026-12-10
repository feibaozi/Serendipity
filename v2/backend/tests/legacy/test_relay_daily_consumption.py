import pytest
from app.db.connection import get_conn, init_db
from app.data_history.stock_daily import upsert_stock_daily_records
from app.market_universe import price_backfill


def test_relay_writer_and_wrong_date_boundary():
    result = price_backfill.materialize_daily_price_snapshot(
        as_of_date='2026-10-23', write=True, max_retries=0,
        reader=lambda *a: [{'ts_code':'000001.SZ','trade_date':'20261023','close':12}],
    )
    assert result['source_id'] == 'tushare_relay/daily'
    with pytest.raises(ValueError, match='trade date'):
        price_backfill.materialize_daily_price_snapshot(
            as_of_date='2026-10-23', write=True, max_retries=0,
            reader=lambda *a: [{'ts_code':'000002.SZ','trade_date':'20261022','close':10}],
        )


def test_daily_reader_uses_relay(monkeypatch):
    import pandas as pd
    import requests
    def no_network(*a, **k):
        raise AssertionError('Test must not use network')
    monkeypatch.setattr(requests.sessions.Session, 'request', no_network)
    calls = []
    def read(api, **kw):
        calls.append((api, kw))
        return pd.DataFrame()
    monkeypatch.setattr(price_backfill, 'query_quant_df', read, raising=False)
    price_backfill._default_reader('daily', {'trade_date':'20261023'}, 'ts_code,trade_date,close')
    assert calls[0][1]['page_size'] == 500
    assert calls[0][1]['identity_fields'] == ('ts_code','trade_date')


def test_relay_history_and_canonical_do_not_duplicate_dates():
    from app.themes.historical_stock_alpha import _load_daily_rows
    from app.data_history.sector_daily_canonical import _stock_daily_for_date
    from app.data_history.market_breadth import derive_market_breadth_from_stock_daily
    for source, close, captured in [
        ('tushare/daily', 10, '2026-10-23T16:00:00+00:00'),
        ('tushare_relay/daily', 12, '2026-10-23T17:00:00+00:00'),
        ('derived/suspension_carry_forward_v1', 8, '2026-10-24T17:00:00+00:00'),
    ]:
        upsert_stock_daily_records([
            {'ts_code':'000001.SZ','trade_date':'20261023','close':close,'pct_chg':1,'amount':100},
        ], source_id=source, fetched_at=captured, quality_status='passed')
    conn = get_conn()
    try:
        history = _load_daily_rows(conn, ['000001'], ['2026-10-23'])['000001']
        assert len(history) == 1
        assert history[0]['close'] == 12
        assert _stock_daily_for_date(conn, '2026-10-23')['000001']['close'] == 12
    finally:
        conn.close()
    breadth = derive_market_breadth_from_stock_daily('2026-10-23')
    assert breadth['total_stock_count'] == 1
    assert breadth['amount'] == 100000
    assert breadth['derivation']['input_source_ids'] == ['tushare_relay/daily']
