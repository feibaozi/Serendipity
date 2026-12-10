from app.data_history import coverage
from app.data_history import financial_coverage
from app.data_history import news, overseas_facts, stock_basic, stock_financial
from app.market_universe import choice_industry_membership, service


def _patch_source_readers(monkeypatch, *, universe_status="ready", basic_missing=0, table_status="passed"):
    calendar = {
        "market": "CN_A_SHARE",
        "row_count": 3,
        "date_count": 3,
        "source_count": 1,
        "open_date_count": 2,
        "min_trade_date": "2026-09-08",
        "max_trade_date": "2026-09-10",
        "latest_fetched_at": "2026-09-10T18:00:00",
        "calendar_status": "ready",
    }
    monkeypatch.setattr(coverage, "get_trade_calendar_quality", lambda *, market: calendar)
    monkeypatch.setattr(
        coverage,
        "get_official_history_scope",
        lambda *, market: {
            "market": market,
            "start_date": "2026-09-08",
            "end_date": "2026-09-10",
            "expected_date_count": 2,
            "calendar_status": "ready",
            "calendar_available": True,
        },
    )

    def fake_table(table_key, **kwargs):
        return {
            "table_key": table_key,
            "coverage_status": table_status,
            "coverage_pct": 100.0 if table_status == "passed" else 50.0,
            "start_date": "2026-09-08",
            "end_date": "2026-09-10",
            "latest_business_date": "2026-09-10",
            "latest_ingested_at": "2026-09-10T18:00:00",
            "expected_date_count": 2,
            "covered_date_count": 2 if table_status == "passed" else 1,
            "missing_date_count": 0 if table_status == "passed" else 1,
            "missing_dates": [] if table_status == "passed" else ["2026-09-09"],
            "observed_date_count": 2 if table_status == "passed" else 1,
            "row_count": 2,
            "source_count": 1,
        }

    monkeypatch.setattr(coverage, "get_table_coverage", fake_table)
    monkeypatch.setattr(
        stock_basic,
        "get_stock_basic_quality",
        lambda: {
            "row_count": 5,
            "stock_count": 5,
            "source_count": 1,
            "min_list_date": "2010-01-01",
            "max_list_date": "2026-09-10",
            "latest_fetched_at": "2026-09-10T18:00:00",
            "missing_name_count": basic_missing,
        },
    )
    monkeypatch.setattr(
        stock_financial,
        "get_stock_financial_quality",
        lambda **kwargs: {
            "row_count": 10,
            "stock_count": 5,
            "report_count": 1,
            "min_report_period": "2025-12-31",
            "max_report_period": "2025-12-31",
            "latest_fetched_at": "2026-09-10T18:00:00",
            "missing_roe_count": 0,
            "missing_profit_growth_count": 0,
            "sources": [{"source_id": "choice"}],
        },
    )
    monkeypatch.setattr(
        financial_coverage,
        "get_financial_coverage",
        lambda **kwargs: {
            "coverage_status": "passed",
            "coverage_pct": 100.0,
            "expected_cell_count": 10,
            "usable_cell_count": 10,
            "reported_incomplete_count": 0,
            "missing_overdue_count": 0,
            "eligible_stock_count": 5,
        },
    )
    monkeypatch.setattr(
        service,
        "list_universe_snapshots",
        lambda **kwargs: [
            {"as_of_date": "2026-09-09", "built_at": "2026-09-09T18:00:00"},
            {"as_of_date": "2026-09-10", "built_at": "2026-09-10T18:00:00"},
        ] if universe_status == "ready" else [],
    )
    monkeypatch.setattr(
        choice_industry_membership,
        "get_choice_industry_membership_quality",
        lambda: {
            "coverage_status": "verified",
            "min_in_date": "2024-09-02",
            "max_out_date": "2026-09-10",
            "sector_count": 389,
            "row_count": 1000,
            "source_count": 1,
            "quality_note": "ok",
        },
    )
    monkeypatch.setattr(
        news,
        "get_news_quality",
        lambda: {
            "row_count": 10,
            "date_count": 2,
            "source_count": 1,
            "min_event_date": "2026-09-08",
            "max_event_date": "2026-09-10",
            "missing_title_count": 0,
            "missing_text_count": 0,
            "missing_url_count": 0,
        },
    )
    monkeypatch.setattr(
        overseas_facts,
        "get_overseas_fact_coverage",
        lambda *args, **kwargs: {
            "start_date": "2026-09-08",
            "end_date": "2026-09-10",
            "expected_date_count": 2,
            "status": "passed",
            "by_series": {
                "brent": {
                    "coverage_pct": 100.0,
                    "covered_date_count": 2,
                    "missing_dates": [],
                }
            },
        },
    )


def test_source_fact_matrix_has_stable_rows_and_summary(monkeypatch):
    _patch_source_readers(monkeypatch)

    result = coverage.get_source_fact_matrix(
        start_date="2026-09-08",
        end_date="2026-09-10",
    )

    rows = {row["table_key"]: row for row in result["source_facts"]}
    assert set(rows) == set(coverage._SOURCE_FACT_METADATA)
    assert len(result["source_facts"]) == len(coverage._SOURCE_FACT_METADATA)
    assert rows["stock_daily_v2"]["data_layer"] == "source_fact"
    assert rows["stock_daily_v2"]["source_policy"] == "approved_stock_daily"
    assert rows["trade_calendar_v2"]["coverage_status"] == "passed"
    assert rows["stock_financial_v2"]["coverage_dimension"] == "report_period"
    assert result["source_fact_summary"]["status"] == "passed"

    matrix = coverage.get_coverage_matrix(
        start_date="2026-09-08",
        end_date="2026-09-10",
    )
    assert matrix["tables"]
    assert matrix["source_facts"]
    assert matrix["source_fact_summary"] == result["source_fact_summary"]


def test_source_fact_matrix_blocks_required_source_gap(monkeypatch):
    _patch_source_readers(monkeypatch, universe_status="pending_snapshots", basic_missing=1, table_status="failed")

    result = coverage.get_source_fact_matrix(
        start_date="2026-09-08",
        end_date="2026-09-10",
    )
    rows = {row["table_key"]: row for row in result["source_facts"]}

    assert rows["stock_daily_v2"]["coverage_status"] == "blocked"
    assert rows["market_universe_member_v2"]["coverage_status"] == "blocked"
    assert rows["stock_basic_v2"]["coverage_status"] == "partial"
    assert result["source_fact_summary"]["status"] == "blocked"
    assert result["source_fact_summary"]["required_incomplete_count"] > 0
