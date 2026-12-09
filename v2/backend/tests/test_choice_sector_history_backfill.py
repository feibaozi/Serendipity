from app.data_history import trade_calendar
from app.db import connection
from app.market_universe import choice_sector_history_backfill as history


def test_choice_history_coverage_uses_official_calendar_and_observation_accounting(monkeypatch, tmp_path):
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "choice-history.db")
    monkeypatch.setattr(
        trade_calendar,
        "get_open_trade_dates",
        lambda *args, **kwargs: ["2026-09-01", "2026-09-02", "2026-09-03"],
    )
    monkeypatch.setattr(history, "get_open_trade_dates", trade_calendar.get_open_trade_dates)
    connection.init_db()
    conn = connection.get_conn()
    try:
        for index, date_value in enumerate(("2026-09-01", "2026-09-02")):
            for code in ("004001", "004002"):
                conn.execute(
                    """
                    INSERT INTO choice_sector_observation_v2
                    (observation_id, sector_id, sector_type, sector_code, as_of_date,
                     catalog_version, source_status, observation_state, verification_state,
                     materialization_status, is_accounted, fetched_at, updated_at)
                    VALUES (?, ?, 'industry', ?, ?, 'choice-sector-catalog-v2',
                            'ok', 'members_observed', 'verified', 'ready', ?,
                            '2026-09-14', '2026-09-14')
                    """,
                    (f"obs-{index}-{code}", f"choice:industry:{code}", code, date_value, 1 if date_value == "2026-09-01" else 0),
                )
        conn.commit()
    finally:
        conn.close()

    report = history.get_choice_history_coverage(
        start_date="20260901",
        end_date="20260903",
        expected_sector_count=2,
    )

    assert report["expected_trade_date_count"] == 3
    assert report["covered_dates"] == ["2026-09-01"]
    assert report["partial_dates"] == ["2026-09-02"]
    assert report["missing_dates"] == ["2026-09-02", "2026-09-03"]
    assert report["status"] == "partial"


def test_choice_history_batch_selection_is_resumable():
    coverage = {"missing_dates": ["2026-09-01", "2026-09-02", "2026-09-03"]}
    assert history.select_choice_history_batch(coverage, batch_size=1, offset=0) == ["2026-09-01"]
    assert history.select_choice_history_batch(coverage, batch_size=2, offset=1) == ["2026-09-02", "2026-09-03"]
    assert history.select_choice_history_batch(coverage, batch_size=2, offset=3) == []
