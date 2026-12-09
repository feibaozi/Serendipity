from app.data_history.corporate_actions import normalize_adj_factor_record, normalize_dividend_record


def test_corporate_action_normalization():
    factor = normalize_adj_factor_record({"ts_code": "000001.SZ", "trade_date": "20260821", "adj_factor": 139.008})
    dividend = normalize_dividend_record({"ts_code": "000001.SZ", "end_date": "20251231", "ann_date": "20260821", "cash_div": 1.0})
    assert factor["stock_code"] == "000001"
    assert factor["adj_factor"] == 139.008
    assert dividend["ann_date"] == "2026-08-21"
    assert dividend["action_id"].startswith("div-")


def test_adjustment_fetch_uses_relay_without_changing_dividend_channel(monkeypatch):
    import pandas as pd
    from app.data_history import corporate_actions as module

    monkeypatch.setattr(module, 'get_open_trade_dates', lambda *a, **k: ['2026-10-23'])
    calls = []
    def relay(api, **kwargs):
        calls.append(api)
        assert kwargs['identity_fields'] == ('ts_code', 'trade_date')
        return pd.DataFrame([{'ts_code': '000001.SZ', 'trade_date': '20261023', 'adj_factor': 2}])
    def dividend(api, **kwargs):
        assert api == 'dividend'
        raise RuntimeError('dividend unavailable')
    monkeypatch.setattr(module, 'query_quant_df', relay, raising=False)
    monkeypatch.setattr(module, 'query_tushare_df', dividend)
    result = module.fetch_corporate_actions('2026-10-23', '2026-10-23')
    assert calls == ['adj_factor']
    assert result['adj_rows'][0]['source_id'] == 'tushare_relay/adj_factor'
    assert result['adj_rows'][0]['data_version'] == 'relay_get_v1'
    assert result['status'] == 'partial'


def test_adjustment_wrong_date_rejected(monkeypatch):
    import pandas as pd
    from app.data_history import corporate_actions as module

    monkeypatch.setattr(module, 'get_open_trade_dates', lambda *a, **k: ['2026-10-23'])
    monkeypatch.setattr(module, 'query_quant_df', lambda *a, **k: pd.DataFrame([
        {'ts_code': '000001.SZ', 'trade_date': '20261022', 'adj_factor': 2},
    ]), raising=False)
    monkeypatch.setattr(module, 'query_tushare_df', lambda *a, **k: pd.DataFrame())
    result = module.fetch_corporate_actions('2026-10-23', '2026-10-23')
    assert result['adj_rows'] == []
    assert result['date_results'][0]['errors']


def test_factor_only_import_does_not_claim_dividend_coverage():
    from app.data_history.corporate_actions import persist_corporate_actions
    from app.db.connection import get_conn

    result = persist_corporate_actions({
        'adj_rows': [normalize_adj_factor_record({'ts_code': '000001.SZ', 'trade_date': '20261023', 'adj_factor': 2})],
        'date_results': [{'trade_date': '2026-10-23', 'adj_factor_rows': 1, 'errors': []}],
        'status': 'passed',
    })
    assert result['coverage_rows'] == 1
    conn = get_conn()
    try:
        rows = conn.execute('SELECT fact_type,source_id FROM corporate_action_fact_coverage_v2').fetchall()
        assert [(row['fact_type'], row['source_id']) for row in rows] == [('adj_factor', 'tushare_relay/adj_factor')]
    finally:
        conn.close()
