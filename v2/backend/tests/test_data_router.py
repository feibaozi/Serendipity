from fastapi.testclient import TestClient
import pandas as pd

from app.data_sources import router as data_router
from app.data_sources.router import DataRouteRequest, ProviderRead, normalize_quote_symbol, normalize_ts_code
from app.main import app


def test_stock_code_normalizers():
    assert normalize_ts_code("000001") == "000001.SZ"
    assert normalize_ts_code("600519") == "600519.SH"
    assert normalize_ts_code("300750.SZ") == "300750.SZ"
    assert normalize_quote_symbol("600519.SH") == "sh600519"
    assert normalize_quote_symbol("000001") == "sz000001"


def test_tushare_stock_basic_reads_all_pages_and_maps_records(monkeypatch):
    frames = pd.DataFrame(
        [
            {
                "ts_code": "000001.SZ",
                "symbol": "000001",
                "name": "Ping An Bank",
                "list_status": "L",
                "list_date": "19910403",
            },
            {
                "ts_code": "600519.SH",
                "symbol": "600519",
                "name": "Kweichow Moutai",
                "list_status": "L",
                "list_date": "20010827",
            },
        ]
    )

    captured = {}

    def fake_paginated(api_name, **kwargs):
        captured["api_name"] = api_name
        captured.update(kwargs)
        return frames

    monkeypatch.setattr(data_router, "query_tushare_df_paginated", fake_paginated)
    result = data_router._read_tushare_stock_basic(
        DataRouteRequest(category="stock_basic", limit=200)
    )

    assert captured["api_name"] == "stock_basic"
    assert captured["strict_complete"] is True
    assert captured["dedupe_keys"] == ("ts_code",)
    assert len(result.records) == 2
    assert result.records[0]["stock_code"] == "000001.SZ"
    assert result.records[0]["stock_symbol"] == "000001"
    assert result.records[0]["stock_name"] == "Ping An Bank"


def test_stock_basic_route_allows_full_universe_limit(monkeypatch):
    read = ProviderRead(
        records=[{"stock_code": str(index)} for index in range(6000)],
        fields=["stock_code"],
    )
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/basic", lambda request: read)
    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"stock_basic": {"primary": "fake/basic", "fallback": [], "manual_review": []}},
    )
    result = data_router.get_stock_basic(limit=10000, prefer_history=False)

    assert result["ok"] is True
    assert result["data"]["row_count"] == 6000
    assert result["data"]["returned_count"] == 6000


def test_local_stock_basic_route_keeps_late_catalog_rows(monkeypatch):
    rows = [
        {"stock_code": str(index).zfill(6), "source_id": "fake/basic", "fetched_at": "2026-09-18"}
        for index in range(6000)
    ]
    monkeypatch.setattr(data_router, "list_stock_basic_records", lambda limit=10000: rows[:limit])
    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"stock_basic": {"primary": "fake/basic", "fallback": [], "manual_review": []}},
    )

    result = data_router.get_stock_basic(limit=10000)

    assert result["ok"] is True
    assert result["data"]["returned_count"] == 6000


def test_router_falls_back_when_primary_fails(monkeypatch):
    # The real V2 database may contain historical rows from a previous
    # materialization run; this test is about provider fallback, not local
    # history preference.
    monkeypatch.setattr(data_router, "_read_local_stock_daily", lambda request: None)

    def fail_provider(request: DataRouteRequest) -> ProviderRead:
        raise RuntimeError("network down")

    def pass_provider(request: DataRouteRequest) -> ProviderRead:
        return ProviderRead(
            records=[{"stock_code": request.symbol, "close": 10.5, "date": "20260801"}],
            fields=["stock_code", "close", "date"],
            latest_date="20260801",
        )

    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"stock_daily": {"primary": "fake/fail", "fallback": ["fake/pass"], "manual_review": []}},
    )
    monkeypatch.setattr(data_router, "_audit_meta", lambda category, source_id: {"source_score": 91, "status": "passed", "run_id": "run-1"})
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/fail", fail_provider)
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/pass", pass_provider)

    result = data_router.get_stock_daily("000001", limit=10)

    assert result["ok"] is True
    assert result["data"]["source"]["source_id"] == "fake/pass"
    assert result["data"]["source"]["is_fallback"] is True
    assert "fallback_source" in result["data"]["quality_flags"]
    assert result["data"]["attempted_sources"][0]["status"] == "failed"


def test_router_returns_error_when_all_sources_unusable(monkeypatch):
    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"sector_daily": {"primary": "fake/empty", "fallback": [], "manual_review": []}},
    )
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/empty", lambda request: ProviderRead(records=[], fields=[]))
    monkeypatch.setitem(data_router._DEFAULT_SOURCE_ORDER, "sector_daily", [])

    result = data_router.get_sector_daily(limit=5, prefer_history=False)

    assert result["ok"] is False
    assert result["error"] == "No usable source for category: sector_daily"
    assert result["data"]["attempted_sources"][0]["status"] == "degraded"


def test_financial_route_merges_missing_fields_from_fallback(monkeypatch):
    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"financial": {"primary": "fake/primary", "fallback": ["fake/fallback"], "manual_review": []}},
    )
    monkeypatch.setattr(
        data_router,
        "_audit_meta",
        lambda category, source_id: {"source_score": 90, "status": "passed", "run_id": "run-1"},
    )
    primary = ProviderRead(
        records=[{
            "stock_code": "000001",
            "report_period": "2026-06-30",
            "announce_date": "2026-08-20",
            "roe": 8.0,
            "grossprofit_margin": None,
            "netprofit_margin": 10.0,
            "debt_to_assets": 70.0,
            "revenue_yoy": 4.0,
            "netprofit_yoy": 5.0,
        }],
        fields=[],
    )
    fallback = ProviderRead(
        records=[{
            "stock_code": "000001",
            "report_period": "2026-06-30",
            "announce_date": "2026-08-20",
            "grossprofit_margin": 22.0,
        }],
        fields=[],
    )
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/primary", lambda request: primary)
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/fallback", lambda request: fallback)

    result = data_router.get_financial(
        "000001",
        start_date="2026-06-30",
        end_date="2026-06-30",
        prefer_history=False,
    )

    assert result["ok"] is True
    assert result["data"]["source"]["source_id"] == "router/financial_merged"
    assert result["data"]["records"][0]["grossprofit_margin"] == 22.0
    assert "field_level_source_merge" in result["data"]["quality_flags"]
    assert [item["source_id"] for item in result["data"]["attempted_sources"]][:2] == ["fake/primary", "fake/fallback"]


def test_tushare_statement_route_derives_missing_financial_fields(monkeypatch):
    frames = {
        "income": pd.DataFrame([
            {"ts_code": "000001.SZ", "ann_date": "2026-08-20", "end_date": "2026-06-30", "total_revenue": 120, "total_cogs": 90, "n_income_attr_p": 12},
            {"ts_code": "000001.SZ", "ann_date": "2025-08-20", "end_date": "2025-06-30", "total_revenue": 100, "total_cogs": 80, "n_income_attr_p": 10},
        ]),
        "balancesheet": pd.DataFrame([
            {"ts_code": "000001.SZ", "ann_date": "2026-08-20", "end_date": "2026-06-30", "total_assets": 500, "total_liab": 300, "total_hldr_eqy_exc_min_int": 200},
            {"ts_code": "000001.SZ", "ann_date": "2025-08-20", "end_date": "2025-06-30", "total_assets": 450, "total_liab": 270, "total_hldr_eqy_exc_min_int": 180},
        ]),
    }
    calls = []

    def fake_query(api_name, **kwargs):
        calls.append((api_name, kwargs))
        return frames[api_name]

    monkeypatch.setattr(data_router, "query_tushare_df", fake_query)
    result = data_router._read_tushare_financial_derived(
        DataRouteRequest(category="financial", symbol="000001", start_date="2026-06-30", end_date="2026-06-30")
    )

    assert [item[0] for item in calls] == ["income", "balancesheet"]
    assert result.quality_flags == ["derived_from_tushare_statements"]
    assert result.records[0]["revenue_yoy"] == 20.0
    assert result.records[0]["debt_to_assets"] == 60.0
    assert result.records[0]["data_version"] == "derived-v2"


def test_tushare_sector_daily_adapter_maps_daily_rows_and_names(monkeypatch):
    index_frame = pd.DataFrame([
        {"ts_code": "885001.TI", "name": "示例行业", "type": "N"},
    ])
    daily_frame = pd.DataFrame([
        {
            "ts_code": "885001.TI",
            "trade_date": "20260807",
            "pct_change": 2.1,
            "vol": 1000000,
            "turnover_rate": 1.2,
            "total_mv": 5000000000,
        },
    ])
    calls = []

    def fake_paginated(api_name, **kwargs):
        calls.append(api_name)
        return index_frame

    monkeypatch.setattr(data_router, "query_tushare_df_paginated", fake_paginated)
    monkeypatch.setattr(data_router, "query_tushare_df", lambda api_name, **kwargs: daily_frame)

    result = data_router._read_tushare_sector_daily(
        DataRouteRequest(category="sector_daily", trade_date="2026-08-07")
    )

    assert calls == ["ths_index"]
    assert result.records == [{
        "trade_date": "20260807",
        "sector_code": "885001.TI",
        "sector_name": "示例行业",
        "pct_change": 2.1,
        "amount": None,
        "volume": 1000000,
        "turnover": 1.2,
        "total_market_value": 5000000000,
        "raw_source_record": daily_frame.iloc[0].to_dict(),
    }]
    assert "source_field_gap:amount_not_provided_by_ths_daily" in result.quality_flags


def test_explicit_source_read_does_not_fallback(monkeypatch):
    calls = []

    def fail_source(request):
        calls.append(request.category)
        raise RuntimeError("primary unavailable")

    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/primary", fail_source)
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/fallback", lambda request: ProviderRead(
        records=[{"sector_code": "BK001", "sector_name": "fallback"}],
        fields=["sector_code", "sector_name"],
    ))

    result = data_router.read_source("fake/primary", "sector_daily", trade_date="2026-08-07")

    assert result["ok"] is False
    assert calls == ["sector_daily"]
    assert result["data"]["attempted_sources"][0]["source_id"] == "fake/primary"


def test_route_cursor_reads_next_page_from_the_same_source(monkeypatch):
    calls = []

    def provider(request: DataRouteRequest) -> ProviderRead:
        calls.append(request.cursor)
        return ProviderRead(
            records=[{"id": index} for index in range(5)],
            fields=["id"],
        )

    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"news_policy": {"primary": "fake/news", "fallback": [], "manual_review": []}},
    )
    monkeypatch.setattr(data_router, "_audit_meta", lambda category, source_id: {})
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/news", provider)

    first = data_router.read_category("news_policy", limit=2)
    second = data_router.read_category("news_policy", limit=2, cursor=first["data"]["next_cursor"])

    assert first["data"]["records"] == [{"id": 0}, {"id": 1}]
    assert first["data"]["next_cursor"] == "source:fake/news|offset:2"
    assert second["data"]["records"] == [{"id": 2}, {"id": 3}]
    assert second["data"]["next_cursor"] == "source:fake/news|offset:4"
    assert calls == [None, None]


def test_provider_cursor_token_is_forwarded_without_double_slicing(monkeypatch):
    calls = []

    def provider(request: DataRouteRequest) -> ProviderRead:
        calls.append(request.cursor)
        if request.cursor == "page-2":
            return ProviderRead(records=[{"id": 2}], fields=["id"])
        return ProviderRead(records=[{"id": 1}], fields=["id"], next_cursor="page-2")

    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"news_policy": {"primary": "fake/news", "fallback": [], "manual_review": []}},
    )
    monkeypatch.setattr(data_router, "_audit_meta", lambda category, source_id: {})
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/news", provider)

    first = data_router.read_category("news_policy", limit=100)
    second = data_router.read_category("news_policy", cursor=first["data"]["next_cursor"], limit=100)

    assert first["data"]["next_cursor"] == "source:fake/news|token:page-2"
    assert second["data"]["records"] == [{"id": 2}]
    assert second["data"]["next_cursor"] is None
    assert calls == [None, "page-2"]


def test_market_breadth_skips_limit_pool_payload(monkeypatch):
    monkeypatch.setattr(data_router, "_read_local_market_breadth", lambda limit, trade_date=None: None)

    def limit_pool(request: DataRouteRequest) -> ProviderRead:
        return ProviderRead(
            records=[{"代码": "000001", "名称": "示例", "成交额": 1000000}],
            fields=["代码", "名称", "成交额"],
        )

    def full_spot(request: DataRouteRequest) -> ProviderRead:
        return ProviderRead(
            records=[{
                "date": "2026-08-08",
                "up_count": 3200,
                "down_count": 1800,
                "limit_up_count": 57,
                "limit_down_count": 9,
                "amount": 603100000000,
            }],
            fields=["date", "up_count", "down_count", "limit_up_count", "limit_down_count", "amount"],
        )

    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"market_breadth": {"primary": "fake/limit-pool", "fallback": ["fake/spot"], "manual_review": []}},
    )
    monkeypatch.setattr(
        data_router,
        "_audit_meta",
        lambda category, source_id: {"source_score": 90, "status": "passed", "run_id": "run-1"},
    )
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/limit-pool", limit_pool)
    monkeypatch.setitem(data_router.DATA_PROVIDER_CALLS, "fake/spot", full_spot)

    result = data_router.get_market_breadth(limit=1, prefer_history=False)

    assert result["ok"] is True
    assert result["data"]["source"]["source_id"] == "fake/spot"
    assert result["data"]["records"][0]["amount"] == 603100000000
    assert result["data"]["attempted_sources"][0]["status"] == "degraded"
    assert "missing required fields" in result["data"]["attempted_sources"][0]["error"]


def test_data_router_api_endpoint(monkeypatch):
    from app.api import data_router as api_data_router

    monkeypatch.setattr(
        api_data_router,
        "get_stock_daily",
        lambda symbol, start_date=None, end_date=None, limit=500: {
            "ok": True,
            "data": {
                "category": "stock_daily",
                "source": {"source_id": "fake/pass"},
                "records": [{"stock_code": symbol, "date": start_date, "close": 1}],
                "fields": ["stock_code", "date", "close"],
                "row_count": 1,
                "returned_count": 1,
                "quality_flags": [],
                "attempted_sources": [],
            },
            "error": None,
        },
    )
    client = TestClient(app)

    response = client.get("/api/v2/data-router/stock-daily?symbol=000001&start_date=20260801&limit=1")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["records"][0]["stock_code"] == "000001"
    assert payload["data"]["source"]["source_id"] == "fake/pass"



def test_stock_daily_prefers_local_history(monkeypatch):
    monkeypatch.setattr(
        data_router,
        "list_stock_daily_records",
        lambda symbol, start_date=None, end_date=None, source_id=None, limit=500: [
            {
                "trade_date": "2026-08-01",
                "stock_code": "000001",
                "close": 10.5,
                "source_id": "tushare/daily",
                "fetched_at": "2026-08-02T00:00:00+00:00",
            }
        ],
    )
    monkeypatch.setattr(
        data_router,
        "load_recommended_config",
        lambda: {"stock_daily": {"primary": "tushare/daily", "fallback": [], "manual_review": []}},
    )
    result = data_router.get_stock_daily("000001", limit=10)

    assert result["ok"] is True
    assert result["data"]["source"]["source_id"] == "tushare/daily"
    assert "historical_local" in result["data"]["quality_flags"]
    assert result["data"]["records"][0]["date"] == "2026-08-01"
