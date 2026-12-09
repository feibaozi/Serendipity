from app.scheduler import runs


def test_old_observations_do_not_fill_recent_open_day_window(monkeypatch):
    def row(day):
        return {"trade_date": day, "source_id": "derived/stock_daily_v2", "amount": 100,
                "up_count": 300, "down_count": 100, "limit_up_count": 10, "limit_down_count": 1,
                "total_stock_count": 400}
    monkeypatch.setattr(runs, "list_market_breadth_records", lambda **kw: [
        row("2026-10-23"), *[row(f"2026-09-{day:02d}") for day in range(1, 21)],
    ])
    monkeypatch.setattr(runs, "get_open_trade_dates", lambda *a, **kw: ["2026-09-30", "2026-10-08", "2026-10-09", "2026-10-23"])
    monkeypatch.setattr(runs, "_benchmark_context", lambda day: (0, []))
    captured = {}
    def persist(score):
        captured.update(score)
        return {"snapshot_id": "test", "trade_date": "2026-10-23", "quality_status": score["quality_status"]}
    monkeypatch.setattr(runs, "persist_market_environment_score", persist)
    result = runs._run_market_environment_update({"analysis_as_of_date": "2026-10-23"})
    assert result["status"] == "partial" and result["history_count"] == 1
    assert "market_breadth_history_window" in result["missing_items"]
    assert captured["source_quality"]["market_breadth_window"]["missing_dates"] == ["2026-09-30", "2026-10-08", "2026-10-09"]
