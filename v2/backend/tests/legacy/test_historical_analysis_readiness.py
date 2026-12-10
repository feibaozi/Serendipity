from app.signals import historical_analysis_readiness as readiness


def _counts(*, signals: int = 2) -> dict[str, int]:
    return {
        "theme_score": 2,
        "theme_stage": 2,
        "chain_opportunity": 2,
        "trade_signal": signals,
    }


def test_materialization_readiness_requires_all_four_layers(monkeypatch):
    monkeypatch.setattr(readiness, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11", "2026-08-12"])
    monkeypatch.setattr(readiness, "_theme_ids", lambda domain_id: ["theme-a", "theme-b"])
    monkeypatch.setattr(readiness, "_existing_materialization_counts", lambda **kwargs: _counts())

    result = readiness.inspect_historical_analysis_readiness(
        start_date="2026-08-11",
        end_date="2026-08-12",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is True
    assert result["status"] == "passed"
    assert result["covered_date_count"] == 2
    assert result["coverage_pct"] == 100.0
    assert all(not item["missing_layers"] for item in result["date_results"])


def test_materialization_readiness_reports_missing_date_layers(monkeypatch):
    monkeypatch.setattr(readiness, "get_open_trade_dates", lambda *args, **kwargs: ["2026-08-11", "2026-08-12"])
    monkeypatch.setattr(readiness, "_theme_ids", lambda domain_id: ["theme-a", "theme-b"])
    monkeypatch.setattr(
        readiness,
        "_existing_materialization_counts",
        lambda **kwargs: _counts(signals=0) if kwargs["trade_date"] == "2026-08-12" else _counts(),
    )

    result = readiness.inspect_historical_analysis_readiness(
        start_date="2026-08-11",
        end_date="2026-08-12",
        domain_id="demo",
        universe_snapshot_id="scope-1",
    )

    assert result["strict_ready"] is False
    assert result["status"] == "partial"
    assert result["missing_dates"] == ["2026-08-12"]
    assert "trade_signal" in result["date_results"][1]["missing_layers"]
    assert "historical_analysis_materialization_coverage_incomplete" in result["blocking_reasons"]
