import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import connection
from app.stock_research import evaluation


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "evaluation.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: path)
    connection.init_db()
    conn = connection.get_conn()
    conn.execute("INSERT INTO stock_basic_v2 (stock_code,stock_name,list_date,source_id,fetched_at) "
                 "VALUES ('000001','Future current name','1991-01-01','fixture/basic','2026-10-24')")
    for day, name in (("2026-09-10", "Historical name"), ("2026-09-11", "Future name")):
        conn.execute("INSERT INTO stock_master_history_v2 "
            "(stock_code,as_of_date,canonical_name,source_id,fetched_at,data_version) VALUES (?,?,?,?,?,?)",
            ("000001", day, name, "fixture/history", "2026-10-24", "test"))
    for day, close in (("2026-09-09", 9), ("2026-09-10", 10), ("2026-09-11", 999)):
        conn.execute("INSERT INTO stock_daily_v2 (stock_code,trade_date,close,amount,source_id,fetched_at,quality_status) "
            "VALUES ('000001',?,?,100000,'tushare/daily','2026-10-24','passed')", (day, close))
        conn.execute("INSERT INTO trade_calendar_v2 (trade_date,market,is_open,source_id,fetched_at) "
            "VALUES (?,'CN_A_SHARE',1,'fixture/calendar','2026-10-24')", (day,))
    for period, announce, roe in (("2026-03-31", "2026-09-09", 10), ("2026-06-30", "2026-09-11", 99)):
        conn.execute("INSERT INTO stock_financial_v2 "
            "(stock_code,report_period,announce_date,roe,source_id,fetched_at,quality_status) "
            "VALUES ('000001',?,?,?,'fixture/financial','2026-10-24','passed')", (period, announce, roe))
    conn.execute("INSERT INTO trade_calendar_v2 (trade_date,market,is_open,source_id,fetched_at) "
                 "VALUES ('2026-09-12','CN_A_SHARE',0,'fixture/calendar','2026-10-24')")
    conn.commit()
    conn.close()
    return path


def test_local_profile_reads_explicit_published_daily_version(database, tmp_path):
    from app.platform_data.daily_store import initialize, import_daily
    from app.platform_data.daily_reader import stock_daily_reader
    path = tmp_path / 'published.sqlite'
    initialize(path)
    row = dict(instrument_id='000001.XSHE', trade_day='2026-09-10',
               open=10, high=12, low=9, close=11, volume=321, amount=None)
    first = import_daily(path, [row], batch_key='evaluation', input_manifest={
        'aliases': {'000001': '000001.XSHE'}, 'start': '2026-09-01', 'end': '2026-09-10'})
    result = evaluation._local_profile('000001', '2026-09-10T08:00:00+00:00',
        '2026-09-10', 180, stock_daily_reader(path, first['id']))
    assert result['data']['daily_summary']['latest_close'] == 11
    assert result['data']['daily_summary']['recent_rows'][0]['volume'] == 321


@pytest.mark.parametrize('amount,expected_status', [(None, 'partial'), (3210., 'passed')])
def test_evaluation_daily_facts_follow_same_publication_as_profile(database, tmp_path, monkeypatch, amount, expected_status):
    from app.platform_data.daily_store import initialize, import_daily
    from app.platform_data.daily_reader import stock_daily_reader
    path = tmp_path / 'same-publication.sqlite'
    initialize(path)
    row = dict(instrument_id='000001.XSHE', trade_day='2026-09-10',
               open=10, high=12, low=9, close=11, volume=321, amount=amount)
    first = import_daily(path, [row], batch_key='evaluation-facts', input_manifest={
        'aliases': {'000001': '000001.XSHE'}, 'start': '2026-09-01', 'end': '2026-09-10'})
    monkeypatch.setattr(evaluation, 'resolve_universe_scope', lambda identity: {
        'status': 'resolved', 'trade_date': '2026-09-10', 'universe_snapshot_id': identity})
    result = evaluation.evaluate_stock('000001', as_of='2026-09-10T16:00:00+08:00',
        universe_snapshot_id='fixture-scope', published_daily_reader=stock_daily_reader(path, first['id']))
    data = result['data']
    daily = data['fact_evidence']['facts']['stock_daily']
    assert daily['rows'][0]['close'] == data['profile']['daily_summary']['latest_close'] == 11
    assert daily['rows'][0]['volume'] == 321
    assert daily['rows'][0]['amount'] == amount
    assert daily['publication_id'] == first['id']
    assert data['provenance']['daily_publication_id'] == first['id']
    assert daily['status'] == expected_status
    assert ('amount' in daily['missing_fields']) == (amount is None)
    coverage = next(layer for layer in data['fact_score']['source_quality']['fact_coverage']['layers']
                    if layer['key'] == 'stock_daily')
    assert coverage['status'] == expected_status
    assert coverage['observed_stock_count'] == 1
    assert data['fact_evidence']['facts']['capital_flow']['status'] == 'missing'


def test_local_profile_excludes_later_name_price_and_financial_disclosure(database):
    result = evaluation._local_profile("000001", "2026-09-10T08:00:00+00:00", "2026-09-10", 180)
    assert result["ok"] is True
    data = result["data"]
    assert data["identity"]["stock_name"] == "Historical name"
    assert data["quote"]["price"] == 10
    assert data["financial_summary"]["roe"] == 10
    assert data["profile_at"] == "2026-09-10T08:00:00+00:00"
    assert {item["source_id"] for item in data["source_summary"]} == {
        "v2/stock_basic_v2", "v2/stock_daily_v2", "v2/stock_financial_v2"}


def test_intraday_and_weekend_calendar_are_not_resolved_from_available_prices(database):
    assert evaluation._trade_date_at("2026-09-10T04:00:00+00:00") == "2026-09-09"
    assert evaluation._trade_date_at("2026-09-10T08:00:00+00:00") == "2026-09-10"
    assert evaluation._trade_date_at("2026-09-12T08:00:00+00:00") == "2026-09-11"
    with pytest.raises(ValueError, match="calendar_missing_for_observation_date"):
        evaluation._trade_date_at("2026-09-13T08:00:00+00:00")


def test_local_profile_reads_relay_without_counting_same_day_twice(database):
    from app.data_history.stock_daily import upsert_stock_daily_records
    upsert_stock_daily_records([
        {'stock_code': '000001', 'trade_date': '2026-09-10', 'close': 12, 'amount': 100000},
    ], source_id='tushare_relay/daily', fetched_at='2026-10-25', quality_status='passed')
    result = evaluation._local_profile('000001', '2026-09-10T08:00:00+00:00', '2026-09-10', 180)
    assert result['data']['quote']['price'] == 12


def test_local_profile_prefers_verified_state_over_stale_same_day_source(database):
    from app.market_universe.state import upsert_stock_master_history_records
    upsert_stock_master_history_records([
        {"ts_code": "000001.SZ", "as_of_date": "2026-09-10", "name": "Verified name",
         "list_status": "L", "is_st": 0, "is_suspended": 0},
    ], source_id="tushare_relay/history-state-materialized", quality_status="verified")
    result = evaluation._local_profile("000001", "2026-09-10T08:00:00+00:00", "2026-09-10", 180)
    assert result["data"]["identity"]["stock_name"] == "Verified name"
    assert result["data"]["identity"]["is_suspended"] == 0


def test_missing_expected_daily_does_not_jump_to_earlier_price(database, monkeypatch):
    conn = sqlite3.connect(database)
    conn.execute("DELETE FROM stock_daily_v2 WHERE trade_date='2026-09-10'")
    conn.commit()
    conn.close()
    monkeypatch.setattr(evaluation, "resolve_universe_scope", lambda identity: {
        "status": "resolved", "universe_snapshot_id": identity, "trade_date": "2026-09-10"})
    monkeypatch.setattr(evaluation, "get_fact_evidence", lambda **kwargs: pytest.fail("Missing daily must stop before score inputs"))
    data = evaluation.evaluate_stock("000001", as_of="2026-09-10T16:00:00+08:00", universe_snapshot_id="uv-test")["data"]
    assert data["context"]["trade_date"] == "2026-09-10"
    assert data["fact_score"] is None and data["quality"]["status"] == "blocked"


def test_day_only_disclosure_is_available_only_at_end_of_publication_day(database):
    conn = sqlite3.connect(database)
    conn.execute("UPDATE stock_financial_v2 SET announce_date='2026-09-10' WHERE report_period='2026-06-30'")
    conn.commit()
    conn.close()
    before = evaluation._local_profile("000001", "2026-09-10T08:00:00+00:00", "2026-09-10", 180)["data"]
    after = evaluation._local_profile("000001", "2026-09-10T15:59:59+00:00", "2026-09-10", 180)["data"]
    assert before["financial_summary"]["roe"] == 10
    assert after["financial_summary"]["roe"] == 99


def test_added_evaluation_endpoint_delegates_one_explicit_context(monkeypatch):
    from app.api import stocks
    calls = []
    def evaluate(symbol, **kwargs):
        calls.append((symbol, kwargs))
        return {"ok": True, "data": {"context": kwargs}, "error": None}
    monkeypatch.setattr(stocks, "evaluate_stock", evaluate)
    app = FastAPI()
    app.include_router(stocks.router, prefix="/api/v2")
    with TestClient(app) as client:
        result = client.get("/api/v2/stocks/000001/evaluation", params={
            "as_of": "2026-09-10T16:00:00+08:00", "universe_snapshot_id": "uv-test",
            "domain_id": "solar", "chain_node_id": "n1"})
    assert result.status_code == 200 and result.json()["ok"] is True
    assert len(calls) == 1 and calls[0][1]["chain_node_id"] == "n1"


def test_local_evaluation_does_not_run_schema_initialization(database, monkeypatch):
    from app.data_history import exceptions
    from app.market_universe import scope
    monkeypatch.setattr(exceptions, "init_db", lambda: pytest.fail("read must not initialize schema"))
    conn = connection.get_conn()
    conn.execute("INSERT INTO market_universe_snapshot_v2 "
        "(snapshot_id,rule_id,rule_version,market,as_of_date,built_at,status,quality_status,state_quality_status) "
        "VALUES ('uv-test','BACKTEST_A','v1','A_SHARE','2026-09-10','2026-09-10','completed','verified','verified')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(evaluation, "resolve_universe_scope", scope.resolve_universe_scope)
    result = evaluation.evaluate_stock("000001", as_of="2026-09-10T23:59:59+08:00", universe_snapshot_id="uv-test")
    assert result["ok"] is True and result["data"]["provenance"]["read_only"] is True
