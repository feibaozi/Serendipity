import sqlite3
import pytest

from fastapi.testclient import TestClient

from app.evidence.facts import get_fact_coverage_summary, get_fact_evidence
from app.main import app


def _setup_db(tmp_path, monkeypatch):
    db_path = tmp_path / "facts.db"

    def connect():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        return conn

    conn = connect()
    conn.executescript(
        """
        CREATE TABLE stock_daily_v2 (trade_date TEXT, stock_code TEXT, stock_name TEXT, open REAL, high REAL, low REAL, close REAL, pre_close REAL, pct_change REAL, volume REAL, amount REAL, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_hash TEXT);
        CREATE TABLE stock_moneyflow_daily_v2 (trade_date TEXT, stock_code TEXT, stock_name TEXT, buy_sm_amount REAL, buy_md_amount REAL, buy_lg_amount REAL, buy_elg_amount REAL, net_mf_amount REAL, amount_unit TEXT, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE stock_valuation_daily_v2 (trade_date TEXT, stock_code TEXT, close REAL, turnover_rate REAL, turnover_rate_f REAL, volume_ratio REAL, pe REAL, pe_ttm REAL, pb REAL, ps REAL, ps_ttm REAL, dv_ratio REAL, dv_ttm REAL, total_share REAL, float_share REAL, free_share REAL, total_mv REAL, circ_mv REAL, value_unit TEXT, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE stock_adjustment_factor_daily_v2 (trade_date TEXT, stock_code TEXT, adj_factor REAL, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE stock_corporate_action_v2 (action_id TEXT, stock_code TEXT, end_date TEXT, ann_date TEXT, ex_date TEXT, pay_date TEXT, div_proc TEXT, stk_div REAL, stk_bo_rate REAL, stk_co_rate REAL, cash_div REAL, cash_div_tax REAL, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE market_moneyflow_daily_v2 (trade_date TEXT, ggt_ss REAL, ggt_sz REAL, hgt REAL, sgt REAL, north_money REAL, south_money REAL, value_unit TEXT, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE overseas_commodity_daily_v2 (trade_date TEXT, series_id TEXT, series_name TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, position REAL, settlement REAL, value_unit TEXT, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        CREATE TABLE macro_series_daily_v2 (trade_date TEXT, series_id TEXT, series_name TEXT, value REAL, value_unit TEXT, source_id TEXT, fetched_at TEXT, quality_status TEXT, raw_json TEXT);
        """
    )
    values = ("2026-08-21", "000001", "测试", 10, 11, 9, 10.5, 10, 5, 100, 1000, "test/source", "2026-08-22T00:00:00", "passed", "{}")
    conn.execute("INSERT INTO stock_daily_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values)
    conn.execute("INSERT INTO stock_moneyflow_daily_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", ("2026-08-21", "000001", "测试", 1, 2, 3, 4, 10, "source_native", "test/moneyflow", "2026-08-22T00:00:00", "passed", "{}"))
    conn.execute("INSERT INTO stock_valuation_daily_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("2026-08-21", "000001", 10.5, 2, None, 1.2, None, 10, 1.5, None, None, None, None, None, None, None, 100, 80, "source_native", "test/valuation", "2026-08-22T00:00:00", "passed", "{}"))
    conn.execute("INSERT INTO stock_adjustment_factor_daily_v2 VALUES (?,?,?,?,?,?,?)", ("2026-08-21", "000001", 1.2, "test/adj", "2026-08-22T00:00:00", "passed", "{}"))
    conn.execute("INSERT INTO market_moneyflow_daily_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", ("2026-08-21", 1, 2, 3, 4, 5, 6, "source_native", "test/market", "2026-08-22T00:00:00", "passed", "{}"))
    conn.commit()
    conn.close()
    monkeypatch.setattr("app.evidence.facts.get_conn", connect)


def test_fact_evidence_returns_layers_and_marks_sparse_events(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    result = get_fact_evidence(trade_date="20260821", stock_code="000001")

    assert result["status"] == "partial"
    assert result["facts"]["stock_daily"]["status"] == "passed"
    assert result["facts"]["capital_flow"]["rows"][0]["net_mf_amount"] == 10
    assert result["facts"]["corporate_actions"]["status"] == "not_applicable"
    assert "overseas_commodity" in result["incomplete_layers"]


def test_fact_evidence_rejects_invalid_date(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    try:
        get_fact_evidence(trade_date="2026-99-01")
    except ValueError as exc:
        assert "month must be in 1..12" in str(exc)
    else:
        raise AssertionError("invalid date should fail")


def test_fact_coverage_summary_normalizes_codes_and_reports_layer_gaps(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)

    result = get_fact_coverage_summary(
        trade_date="2026-08-21",
        stock_codes=["000001.SZ", "600519"],
    )

    assert result["trade_date"] == "2026-08-21"
    assert result["stock_count"] == 2
    assert result["complete_stock_count"] == 1
    assert result["status"] == "partial"
    daily = next(item for item in result["layers"] if item["key"] == "stock_daily")
    assert daily["covered_stock_count"] == 1
    assert daily["coverage_pct"] == 50.0
    assert daily["missing_stock_codes"] == ["600519"]


def test_published_daily_evidence_and_refresh_share_values(tmp_path, monkeypatch):
    from app.platform_data.daily_store import initialize, import_daily
    from app.platform_data.daily_reader import stock_daily_reader
    from app.api.evidence import fact_daily_reader
    _setup_db(tmp_path, monkeypatch)
    path = tmp_path / 'published.sqlite'
    initialize(path)
    row = dict(instrument_id='000001.XSHE', trade_day='2026-08-21', open=20., high=22.,
               low=19., close=21., volume=321., amount=None)
    published = import_daily(path, [row], batch_key='shared-daily', input_manifest={
        'aliases': {'000001': '000001.XSHE', '000001.SZ': '000001.XSHE'},
        'start': '2026-08-21', 'end': '2026-08-21'})
    reader = stock_daily_reader(path, published['id'])
    direct = get_fact_evidence('2026-08-21', '000001', published_daily_reader=reader)
    layer = direct['facts']['stock_daily']
    assert layer['rows'][0]['close'] == 21
    assert layer['publication_id'] == published['id']
    assert layer['status'] == 'partial' and layer['missing_fields'] == ['amount']
    assert direct['facts']['capital_flow']['rows'][0]['net_mf_amount'] == 10
    app.dependency_overrides[fact_daily_reader] = lambda: reader
    try:
        response = TestClient(app).get('/api/v2/evidence/facts?trade_date=2026-08-21&stock_code=000001.SZ&stock_limit=20')
    finally:
        app.dependency_overrides.pop(fact_daily_reader, None)
    assert response.status_code == 200
    assert response.json()['data']['facts']['stock_daily'] == layer
    assert response.json()['data']['stock_code'] == '000001'


@pytest.mark.parametrize('code', ['1600519', 'SH600519', '600519.XX', 'garbage600519'])
def test_fact_evidence_rejects_arbitrary_code_substrings(code):
    assert TestClient(app).get('/api/v2/evidence/facts', params={'stock_code': code}).status_code == 422


def test_fact_evidence_service_normalizes_supported_market_suffix(tmp_path, monkeypatch):
    _setup_db(tmp_path, monkeypatch)
    qualified = get_fact_evidence('2026-08-21', '000001.SZ')
    assert qualified['stock_code'] == '000001'
    assert qualified['facts']['stock_daily']['rows'][0]['close'] == 10.5
    with pytest.raises(ValueError, match='six-digit'):
        get_fact_evidence('2026-08-21', 'noise000001')


def test_fact_evidence_api_contract(monkeypatch):
    monkeypatch.setattr(
        "app.api.evidence.get_fact_evidence",
        lambda trade_date=None, stock_code=None, stock_limit=20, published_daily_reader=None, published_valuation_reader=None, published_main_order_flow_reader=None: {
            "trade_date": trade_date,
            "stock_code": stock_code,
            "status": "passed",
            "available_layer_count": 8,
            "layer_count": 8,
            "incomplete_layers": [],
            "facts": {},
            "source_policy": "test",
        },
    )

    response = TestClient(app).get("/api/v2/evidence/facts?trade_date=2026-08-21&stock_code=000001")

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["data"]["stock_code"] == "000001"
