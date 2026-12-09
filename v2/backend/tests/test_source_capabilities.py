from app.data_sources.capabilities import get_source_capability_matrix
from app.db.connection import get_conn, init_db
from fastapi.testclient import TestClient


def test_capability_matrix_keeps_news_and_overseas_untested(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "capabilities.db")
    init_db()

    matrix = get_source_capability_matrix()
    groups = {group["group_id"]: group for group in matrix["groups"]}
    sources = {source["source_id"]: source for source in matrix["sources"]}

    assert matrix["audit_run_id"] is None
    assert groups["news_external"]["status"] == "untested"
    assert sources["akshare_news/news_cctv"]["status"] == "untested"
    assert sources["akshare_futures/futures_foreign_hist"]["data_layer"] == "low_frequency_extension"
    assert "published_at" in sources["akshare_news/stock_news_em"]["required_fields"]


def test_capability_matrix_merges_latest_audit_evidence(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "capabilities_audit.db")
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO data_source_audit_run
            (run_id, started_at, finished_at, overall_status, summary_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("run-1", "2026-09-13T10:00:00", "2026-09-13T10:01:00", "degraded", "{}"),
        )
        conn.execute(
            """
            INSERT INTO data_source_audit_item
            (run_id, category, provider, endpoint, status, latest_date, row_count,
             source_score, recommendation, error_type, error_message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "run-1",
                "news_policy",
                "akshare_news",
                "stock_news_em",
                "passed",
                "2026-09-12",
                8,
                82.5,
                "primary",
                None,
                None,
                "2026-09-13T10:01:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    matrix = get_source_capability_matrix()
    source = next(item for item in matrix["sources"] if item["source_id"] == "akshare_news/stock_news_em")

    assert matrix["audit_run_id"] == "run-1"
    assert matrix["audited_at"] == "2026-09-13T10:01:00"
    assert source["status"] == "passed"
    assert source["latest_date"] == "2026-09-12"
    assert source["row_count"] == 8
    assert source["source_score"] == 82.5
    assert source["recommendation"] == "primary"


def test_source_capabilities_api_is_read_only(monkeypatch, tmp_path):
    from app.db import connection
    from app.main import app

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "capabilities_api.db")
    init_db()

    response = TestClient(app).get("/api/v2/data-sources/capabilities")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["data"]["policy"]["source_audit_only"].startswith("能力矩阵只读")


def test_capability_matrix_exposes_historical_state_sources(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "state_capabilities.db")
    init_db()

    matrix = get_source_capability_matrix()
    sources = {source["source_id"]: source for source in matrix["sources"]}

    assert sources["tushare/namechange"]["category"] == "history_state"
    assert sources["tushare/suspend_d"]["category"] == "history_state"
    assert sources["tushare/stock_st"]["category"] == "history_state"
    assert all(sources[source_id]["status"] == "untested" for source_id in (
        "tushare/namechange",
        "tushare/suspend_d",
        "tushare/stock_st",
    ))


def test_stock_st_probe_treats_empty_membership_as_valid_source_response(monkeypatch):
    from app.data_sources import probes
    from app.data_sources.models import AuditCategory, AuditProbeSpec

    def fake_post(api_name, params, fields):
        if api_name == "trade_cal":
            return {"fields": ["cal_date", "is_open"], "items": [["20260911", 1]]}
        if api_name == "stock_st":
            return {
                "fields": ["ts_code", "name", "trade_date", "type", "type_name"],
                "items": [],
            }
        raise AssertionError(api_name)

    monkeypatch.setattr(probes, "_post_tushare", fake_post)
    result = probes.run_probe(
        AuditProbeSpec(
            category=AuditCategory.history_state,
            provider="tushare",
            endpoint="stock_st",
            required_fields=["stock_code", "stock_name", "date", "type", "type_name"],
            freshness_rule="trading_day",
        )
    )

    assert result.status == "passed"
    assert result.latest_date == "20260911"
    assert result.row_count == 0
    assert result.sample["empty_sample_is_valid"] is True


def test_stock_basic_probe_requests_and_accepts_listing_status(monkeypatch):
    from app.data_sources import probes
    from app.data_sources.models import AuditCategory, AuditProbeSpec

    captured = {}

    def fake_post(api_name, params, fields):
        captured["api_name"] = api_name
        captured["fields"] = fields
        return {
            "fields": ["ts_code", "symbol", "name", "list_date", "list_status"],
            "items": [["000001.SZ", "000001", "平安银行", "19910403", "L"]],
        }

    monkeypatch.setattr(probes, "_post_tushare", fake_post)
    result = probes.run_probe(
        AuditProbeSpec(
            category=AuditCategory.stock_basic,
            provider="tushare",
            endpoint="stock_basic",
            required_fields=["stock_code", "stock_name", "list_date", "status"],
            freshness_rule="daily",
        )
    )

    assert result.status == "passed"
    assert captured["api_name"] == "stock_basic"
    assert "list_status" in captured["fields"]


def test_ths_daily_probe_uses_the_latest_open_trade_date(monkeypatch):
    from app.data_sources import probes
    from app.data_sources.models import AuditCategory, AuditProbeSpec

    def fake_post(api_name, params, fields):
        if api_name == "trade_cal":
            return {"fields": ["cal_date", "is_open"], "items": [["20260911", 1]]}
        if api_name == "ths_daily":
            return {
                "fields": ["ts_code", "trade_date", "close", "pct_change", "vol", "turnover_rate"],
                "items": [["885001.TI", "20260911", 123.4, 1.2, 1000, 2.5]],
            }
        raise AssertionError(api_name)

    monkeypatch.setattr(probes, "_post_tushare", fake_post)
    result = probes.run_probe(
        AuditProbeSpec(
            category=AuditCategory.sector_daily,
            provider="tushare",
            endpoint="ths_daily",
            required_fields=["sector_code", "date", "close", "pct_change", "volume", "turnover"],
            freshness_rule="trading_day",
        )
    )

    assert result.status == "passed"
    assert result.latest_date == "20260911"
    assert result.row_count == 1


def test_ths_index_probe_accepts_tushare_name_as_sector_name(monkeypatch):
    from app.data_sources import probes
    from app.data_sources.models import AuditCategory, AuditProbeSpec

    monkeypatch.setattr(
        probes,
        "_post_tushare",
        lambda api_name, params, fields: {
            "fields": ["ts_code", "name", "type"],
            "items": [["885001.TI", "\u5149\u4f0f\u8bbe\u5907", "I"]],
        },
    )
    result = probes.run_probe(
        AuditProbeSpec(
            category=AuditCategory.sector_daily,
            provider="tushare",
            endpoint="ths_index",
            required_fields=["sector_code", "sector_name", "type"],
            freshness_rule="daily",
        )
    )

    assert result.status == "passed"
    assert result.schema_score == 100
