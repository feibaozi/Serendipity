from app.data_history import stock_fact_refresh as refresh


def test_refresh_stock_facts_persists_all_required_components(monkeypatch):
    calls = []

    def fake_fetch(start_date, end_date):
        return {
            "status": "passed",
            "expected_dates": ["2026-09-09", "2026-09-10"],
            "date_results": [
                {"trade_date": "2026-09-09", "row_count": 2, "adj_factor_rows": 2, "stock_rows": 2},
                {"trade_date": "2026-09-10", "row_count": 2, "adj_factor_rows": 2, "stock_rows": 2},
            ],
            "rows": [{"stock_code": "000001"}],
            "adj_rows": [{"stock_code": "000001"}],
            "stock_rows": [{"stock_code": "000001"}],
        }

    def fake_persist(result):
        calls.append(result)
        return {"writes_performed": True}

    monkeypatch.setattr(
        refresh,
        "_FACT_SPECS",
        tuple((name, table, fake_fetch, fake_persist, row_key) for name, table, _, _, row_key in refresh._FACT_SPECS),
    )

    result = refresh.refresh_stock_facts("2026-09-09", "2026-09-10")

    assert result["status"] == "succeeded"
    assert result["writes_performed"] is True
    assert [item["name"] for item in result["components"]] == [
        "valuation", "adjustment_factor", "capital_flow"
    ]
    assert all(item["status"] == "passed" for item in result["components"])
    assert len(calls) == 3


def test_refresh_stock_facts_keeps_partial_component_visible(monkeypatch):
    def fake_fetch(start_date, end_date):
        return {
            "status": "partial",
            "expected_dates": ["2026-09-09", "2026-09-10"],
            "date_results": [
                {"trade_date": "2026-09-09", "row_count": 2, "adj_factor_rows": 2, "stock_rows": 2},
                {"trade_date": "2026-09-10", "row_count": 0, "adj_factor_rows": 0, "stock_rows": 0},
            ],
            "rows": [],
            "adj_rows": [],
            "stock_rows": [],
        }

    monkeypatch.setattr(
        refresh,
        "_FACT_SPECS",
        tuple((name, table, fake_fetch, lambda result: {"writes_performed": True}, row_key)
              for name, table, _, _, row_key in refresh._FACT_SPECS),
    )

    result = refresh.refresh_stock_facts("2026-09-09", "2026-09-10")

    assert result["status"] == "partial"
    assert all(item["status"] == "partial" for item in result["components"])
