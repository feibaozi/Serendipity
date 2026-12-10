import json

from app.api.data_browser import list_data_browser_catalog, list_data_browser_records
from app.catalysts.effects import FORMAL_CATALYST_ORIGIN
from app.catalysts.repository import persist_catalyst_events
from app.db.connection import get_conn, init_db


def test_data_browser_catalog_describes_core_fact_tables(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "data_browser_catalog.db")
    init_db()

    catalog = list_data_browser_catalog()

    assert catalog["read_only"] is True
    assert catalog["dataset_count"] >= 10
    datasets = {item["dataset"]: item for item in catalog["datasets"]}
    assert datasets["market_snapshot"]["table"] == "market_snapshot_daily_v2"
    assert datasets["research_event"]["date_field"] == "event_time"
    assert datasets["trade_signal"]["entity_field"] == "stock_code"
    assert datasets["market_snapshot"]["available"] is True
    assert datasets["choice_sector_registry"]["table"] == "choice_sector_registry_v2"
    assert datasets["choice_sector_observation"]["date_field"] == "as_of_date"
    assert datasets["choice_sector_membership"]["entity_field"] == "stock_code"
    assert datasets["sector_daily"]["label"] == "旧来源板块日行情（THS/SW 审计）"
    assert datasets["sector_daily"]["category"] == "历史审计"
    assert datasets["sector_daily_canonical"]["table"] == "sector_daily_canonical_v2"
    assert datasets["sector_daily_canonical"]["label"] == "Choice 板块日行情（系统口径）"


def test_data_browser_records_support_filters_and_parse_json(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "data_browser_records.db")
    init_db()
    conn = get_conn()
    try:
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json,
             created_at)
            VALUES ('snap-1', '2026-08-18T15:00:00+08:00', '2026-08-18', 'close', 'passed',
                    ?, '[]', '[]', '[]', '[]', '[]', '2026-08-18T15:00:00+08:00')
            """,
            (json.dumps({"up_count": 3300}, ensure_ascii=False),),
        )
        conn.execute(
            """
            INSERT INTO market_snapshot_daily_v2
            (snapshot_id, snapshot_at, trade_date, snapshot_type, market_status,
             market_breadth_json, sector_leaders_json, watch_quotes_json,
             source_summary_json, quality_flags_json, evidence_refs_json,
             created_at)
            VALUES ('snap-2', '2026-08-17T15:00:00+08:00', '2026-08-17', 'close', 'partial',
                    '{}', '[]', '[]', '[]', '[]', '[]', '2026-08-17T15:00:00+08:00')
            """
        )
        conn.commit()
    finally:
        conn.close()

    records = list_data_browser_records(
        "market_snapshot",
        start_date="2026-08-18",
        end_date="2026-08-18",
        limit=10,
    )

    assert records["total_count"] == 1
    assert records["record_count"] == 1
    assert records["records"][0]["snapshot_id"] == "snap-1"
    assert records["records"][0]["market_breadth"] == {"up_count": 3300}
    assert records["filters"]["start_date"] == "2026-08-18"


def test_data_browser_rejects_unknown_dataset(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "data_browser_invalid.db")
    init_db()

    try:
        list_data_browser_records("not_a_dataset")
    except ValueError as exc:
        assert "Unknown data browser dataset" in str(exc)
    else:
        raise AssertionError("unknown dataset should be rejected")


def test_data_browser_only_exposes_formal_catalyst_events(monkeypatch, tmp_path):
    from app.db import connection

    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "data_browser_catalysts.db")
    persist_catalyst_events([
        {
            "event_id": "cevr-browser-1",
            "news_id": "news-browser-1",
            "event_date": "2026-09-10",
            "as_of": "2026-09-10T16:00:00+08:00",
            "source_id": "test/news",
            "event_type": "policy",
            "direction": "positive",
            "impact_scope": "theme",
            "impact_score": 80,
            "confidence": 90,
            "domain_id": "demo",
            "theme_id": "theme-a",
            "title": "正式催化事件",
            "features": {
                "formal_origin": FORMAL_CATALYST_ORIGIN,
                "evidence_relation_id": "rel-browser-1",
                "base_impact_score": 80,
            },
            "quality_status": "passed",
        }
    ])

    catalog = list_data_browser_catalog()
    records = list_data_browser_records("catalyst_event", limit=10)

    assert next(item for item in catalog["datasets"] if item["dataset"] == "catalyst_event")["row_count"] == 1
    assert records["total_count"] == 1
    assert records["records"][0]["event_id"] == "cevr-browser-1"

    conn = get_conn()
    try:
        conn.execute("UPDATE catalyst_event_v2 SET features_json='{}' WHERE event_id=?", ("cevr-browser-1",))
        conn.commit()
    finally:
        conn.close()

    assert list_data_browser_records("catalyst_event", limit=10)["total_count"] == 0
