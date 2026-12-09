from app.data_history.stock_valuation import normalize_stock_valuation_record
from app.data_history import stock_valuation
import pandas as pd


def test_stock_valuation_normalization():
    row = normalize_stock_valuation_record({
        "ts_code": "000001.SZ", "trade_date": "20260821", "close": 11.41,
        "pe_ttm": 5.095, "pb": 0.4729, "total_mv": 22142152.6662,
    })
    assert row["stock_code"] == "000001"
    assert row["trade_date"] == "2026-08-21"
    assert row["pe_ttm"] == 5.095
    assert row["value_unit"] == "source_native"
    assert row["source_id"] == "tushare_relay/daily_basic"


def test_fetch_uses_complete_relay_pages(monkeypatch):
    monkeypatch.setattr(stock_valuation, 'get_open_trade_dates', lambda *a, **k: ['2026-10-23'])
    calls = []
    def read(api, **kwargs):
        calls.append((api, kwargs))
        return pd.DataFrame([{'ts_code':'000001.SZ','trade_date':'20261023','close':12.0}])
    monkeypatch.setattr(stock_valuation, 'query_quant_df', read)
    result = stock_valuation.fetch_stock_valuation('2026-10-23', '2026-10-23')
    assert result['status'] == 'passed'
    assert calls[0][0] == 'daily_basic'
    assert calls[0][1]['page_size'] == 100
    assert calls[0][1]['identity_fields'] == ('ts_code', 'trade_date')
    assert result['rows'][0]['source_id'] == 'tushare_relay/daily_basic'


def test_fetch_failure_does_not_return_partial_rows(monkeypatch):
    monkeypatch.setattr(stock_valuation, 'get_open_trade_dates', lambda *a, **k: ['2026-10-23'])
    def read(*args, **kwargs):
        raise RuntimeError('page read failed')
    monkeypatch.setattr(stock_valuation, 'query_quant_df', read)
    result = stock_valuation.fetch_stock_valuation('2026-10-23', '2026-10-23')
    assert result['status'] == 'partial'
    assert result['rows'] == []


def test_wrong_date_rejects_entire_slice(monkeypatch):
    monkeypatch.setattr(stock_valuation, 'get_open_trade_dates', lambda *a, **k: ['2026-10-23'])
    monkeypatch.setattr(stock_valuation, 'query_quant_df', lambda *a, **k: pd.DataFrame([
        {'ts_code':'000001.SZ','trade_date':'20261023','close':12.0},
        {'ts_code':'000002.SZ','trade_date':'20261022','close':10.0},
    ]))
    result = stock_valuation.fetch_stock_valuation('2026-10-23', '2026-10-23')
    assert result['status'] == 'partial'
    assert result['rows'] == []


def test_persist_relay_is_idempotent_and_readable_without_replacing_other_sources():
    from app.db.connection import get_conn, init_db
    from app.evidence.facts import get_fact_evidence

    init_db()
    row = normalize_stock_valuation_record({
        'ts_code': '000001.SZ', 'trade_date': '20261023', 'close': 12.0,
        'turnover_rate': 1.2, 'total_mv': 1000, 'circ_mv': 800, 'pe': None,
    })
    result = {'rows': [row], 'status': 'passed', 'date_results': [
        {'trade_date': '2026-10-23', 'row_count': 1, 'status': 'passed', 'errors': []},
    ]}
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO stock_valuation_daily_v2 "
            "(trade_date,stock_code,source_id,close,fetched_at,quality_status) "
            "VALUES (?,?,?,?,?,?)",
            ('2026-10-23', '000001', 'tushare/daily_basic', 11, '2026-10-23', 'passed'),
        )
        conn.commit()
    finally:
        conn.close()
    stock_valuation.persist_stock_valuation(result)
    stock_valuation.persist_stock_valuation(result)
    conn = get_conn()
    try:
        rows = conn.execute('SELECT source_id,close,pe FROM stock_valuation_daily_v2').fetchall()
        assert len(rows) == 2
        assert {r['source_id']: r['close'] for r in rows} == {
            'tushare/daily_basic': 11, 'tushare_relay/daily_basic': 12,
        }
        assert all(r['pe'] is None for r in rows)
        coverage = conn.execute('SELECT * FROM stock_valuation_fact_coverage_v2').fetchall()
        assert len(coverage) == 1
        assert coverage[0]['row_count'] == 1
        assert coverage[0]['fetch_status'] == 'passed'
    finally:
        conn.close()
    valuation = get_fact_evidence('2026-10-23', '000001')['facts']['valuation']
    assert valuation['status'] == 'passed'
    assert valuation['rows'][0]['source_id'] == 'tushare_relay/daily_basic'
    assert valuation['rows'][0]['pe'] is None
