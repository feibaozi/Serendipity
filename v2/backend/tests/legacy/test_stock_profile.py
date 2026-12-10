from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.stock_research.profile import build_stock_profile


@pytest.fixture(autouse=True)
def initialized_profile_database(isolated_v2_database):
    from app.db.connection import init_db
    init_db()


def test_build_stock_profile_combines_core_data():
    def basic_reader(limit=5000):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/basic"},
                "records": [{"ts_code": "000001.SZ", "symbol": "000001", "name": "平安银行", "industry": "银行"}],
                "quality_flags": [],
            },
            "error": None,
        }

    def daily_reader(symbol, start_date=None, end_date=None, limit=500):
        rows = []
        for index in range(60):
            rows.append({"trade_date": f"202607{31-index:02d}" if index < 31 else f"202606{60-index:02d}", "close": 100 - index, "pct_chg": 1.0})
        return {"ok": True, "data": {"source": {"source_id": "fake/daily"}, "records": rows, "quality_flags": []}, "error": None}

    def financial_reader(symbol, start_date=None, end_date=None, limit=20):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/financial"},
                "records": [{"end_date": "20260630", "ann_date": "20260715", "roe": 12.3, "or_yoy": 8.8}],
                "quality_flags": [],
            },
            "error": None,
        }

    def quote_reader(symbols, limit=5):
        return {
            "ok": True,
            "data": {"source": {"source_id": "fake/quote"}, "records": [{"stock_code": symbols[0], "stock_name": "平安银行", "price": "10.5"}], "quality_flags": []},
            "error": None,
        }

    result = build_stock_profile(
        "000001",
        basic_reader=basic_reader,
        daily_reader=daily_reader,
        financial_reader=financial_reader,
        quote_reader=quote_reader,
    )

    assert result["ok"] is True
    assert result["data"]["identity"]["stock_name"] == "平安银行"
    assert result["data"]["daily_summary"]["return_20d"] is not None
    assert result["data"]["financial_summary"]["roe"] == 12.3
    assert result["data"]["quote"]["price"] == 10.5


def test_build_stock_profile_reads_full_stock_basic_catalog_for_late_codes():
    calls = {}

    def basic_reader(limit=5000):
        calls["limit"] = limit
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/basic"},
                "records": [{"ts_code": "688256.SH", "symbol": "688256", "name": "寒武纪"}],
            },
            "error": None,
        }

    def daily_reader(symbol, start_date=None, end_date=None, limit=500):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/daily"},
                "records": [{"trade_date": "20260910", "close": 100, "pct_chg": 1.0}],
            },
            "error": None,
        }

    def financial_reader(symbol, start_date=None, end_date=None, limit=20):
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/financial"},
                "records": [{"end_date": "20260630", "ann_date": "20260828", "roe": 10}],
            },
            "error": None,
        }

    result = build_stock_profile(
        "688256",
        as_of_date="2026-09-10",
        basic_reader=basic_reader,
        daily_reader=daily_reader,
        financial_reader=financial_reader,
    )

    assert calls["limit"] == 10000
    assert result["ok"] is True
    assert result["data"]["identity"]["stock_symbol"] == "688256"


def test_build_stock_profile_exposes_exact_financial_boundary(monkeypatch):
    monkeypatch.setattr(
        "app.stock_research.profile.list_confirmed_financial_exemption_cells",
        lambda: [{
            "case_id": "exc-1",
            "stock_code": "002731",
            "report_period": "2026-06-30",
            "field": "netprofit_yoy",
            "last_checked_at": "2026-09-20T00:00:00+00:00",
            "evidence": {"source_ids": ["tushare/fina_indicator", "baostock/financial"]},
        }],
    )

    result = build_stock_profile(
        "002731",
        basic_reader=lambda limit=5000: {
            "ok": True,
            "data": {"source": {"source_id": "fake/basic"}, "records": [{"ts_code": "002731.SZ", "name": "边界个股"}]},
        },
        daily_reader=lambda **kwargs: {
            "ok": True,
            "data": {"source": {"source_id": "fake/daily"}, "records": [{"trade_date": "20260910", "close": 10}]},
        },
        financial_reader=lambda **kwargs: {
            "ok": True,
            "data": {"source": {"source_id": "fake/financial"}, "records": [{"end_date": "20260630", "ann_date": "20260830"}]},
        },
        quote_reader=lambda **kwargs: {
            "ok": True,
            "data": {"source": {"source_id": "fake/quote"}, "records": [{"stock_code": "002731", "price": 10}]},
        },
    )

    boundary = result["data"]["financial_boundary"]
    assert boundary["is_boundary"] is True
    assert boundary["cell_count"] == 1
    assert boundary["cells"][0]["field"] == "netprofit_yoy"
    assert "individual_financial_boundary" in result["data"]["quality_flags"]


def test_stock_profile_api_endpoint(monkeypatch):
    from app.api import stocks as api_stocks

    monkeypatch.setattr(
        api_stocks,
        "build_stock_profile",
        lambda symbol, lookback_days=180, daily_reader=None: {"ok": True, "data": {"symbol": symbol, "lookback_days": lookback_days}, "error": None},
    )
    client = TestClient(app)

    response = client.get("/api/v2/stocks/000001/profile?lookback_days=60")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["symbol"] == "000001"
    assert payload["data"]["lookback_days"] == 60


def test_stock_search_api_returns_only_library_candidates(monkeypatch):
    from app.api import stocks as api_stocks

    monkeypatch.setattr(
        api_stocks,
        "search_stock_basic_records",
        lambda query, limit=20: [{"stock_code": "000001", "stock_name": "平安银行"}] if query == "平安" else [],
    )
    client = TestClient(app)

    found = client.get("/api/v2/stocks/search?query=平安&limit=5")
    missing = client.get("/api/v2/stocks/search?query=不存在的股票&limit=5")

    assert found.status_code == 200
    assert found.json()["data"]["items"] == [{"stock_code": "000001", "stock_name": "平安银行"}]
    assert missing.status_code == 200
    assert missing.json()["data"]["items"] == []


def test_build_stock_profile_historical_cutoff_does_not_use_realtime_or_future_financials():
    calls = {}

    def basic_reader(limit=5000):
        return {"ok": True, "data": {"source": {"source_id": "fake/basic"}, "records": []}, "error": None}

    def daily_reader(symbol, start_date=None, end_date=None, limit=500):
        calls["daily_end_date"] = end_date
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/daily"},
                "latest_date": "20260821",
                "records": [{"trade_date": "20260821", "close": 12.5, "pct_chg": 2.0, "amount": 100}],
            },
            "error": None,
        }

    def financial_reader(symbol, start_date=None, end_date=None, limit=20):
        calls["financial_args"] = (start_date, end_date)
        return {
            "ok": True,
            "data": {
                "source": {"source_id": "fake/financial"},
                "records": [
                    {"end_date": "20260630", "ann_date": "20260822", "roe": 10},
                    {"end_date": "20260331", "ann_date": "20260501", "roe": 8},
                ],
            },
            "error": None,
        }

    def quote_reader(**kwargs):
        raise AssertionError("historical profile must not call realtime quote")

    result = build_stock_profile(
        "000001",
        lookback_days=180,
        as_of_date="2026-08-21",
        basic_reader=basic_reader,
        daily_reader=daily_reader,
        financial_reader=financial_reader,
        quote_reader=quote_reader,
    )

    data = result["data"]
    assert calls["daily_end_date"] == "20260821"
    assert calls["financial_args"] == (None, "20260821")
    assert data["as_of_date"] == "2026-08-21"
    assert data["quote"]["price"] == 12.5
    assert data["financial_summary"]["roe"] == 8
    assert data["financial_summary"]["publish_date"] == "20260501"
    assert data["profile_at"] == "2026-08-21T23:59:59+08:00"
