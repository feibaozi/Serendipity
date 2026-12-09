from datetime import date


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_theme_pool_snapshot_respects_as_of_date(tmp_path, monkeypatch):
    from core.pipeline import DataPipeline

    conn = setup_isolated_db(tmp_path, monkeypatch)
    rows = [
        ("2026-01-01", "solar_pv", "Alpha", 70.0, 0, 0, 0, 0, "budding", 1),
        ("2026-02-01", "solar_pv", "Alpha", 90.0, 0, 0, 0, 0, "surging", 5),
        ("2026-02-01", "solar_pv", "Beta", 88.0, 0, 0, 0, 0, "surging", 4),
    ]
    for row in rows:
        conn.execute(
            """
            INSERT INTO theme_hot_score
                (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
                 score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            row,
        )
    conn.commit()
    conn.close()

    pipeline = DataPipeline()
    replay_pool = pipeline.get_theme_pool("solar_pv", days=40, as_of_date=date(2026, 1, 15))

    assert [item["theme_name"] for item in replay_pool] == ["Alpha"]
    assert replay_pool[0]["total_score"] == 70.0


def test_compute_theme_basket_replay_uses_future_market_data(tmp_path, monkeypatch):
    from core.research_hub import compute_theme_basket_replay

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-10", "solar_pv", "HJT", 80.0, 0, 0, 0, 0, "budding", 1),
    )
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-13", "solar_pv", "HJT", 96.0, 0, 0, 0, 0, "surging", 3),
    )

    for row in [
        ("2026-01-10", "solar_pv", "000001", "Solar A", "HJT", 90.0, "S"),
        ("2026-01-10", "solar_pv", "000002", "Solar B", "HJT", 80.0, "A"),
    ]:
        conn.execute(
            """
            INSERT INTO stock_five_dim_score
                (date, domain_id, stock_code, stock_name, theme_name, total_score, purity_grade)
            VALUES (?,?,?,?,?,?,?)
            """,
            row,
        )

    stock_rows = [
        ("2026-01-11", "000001", "Solar A", 10.0),
        ("2026-01-12", "000001", "Solar A", 11.0),
        ("2026-01-13", "000001", "Solar A", 12.0),
        ("2026-01-11", "000002", "Solar B", 20.0),
        ("2026-01-12", "000002", "Solar B", 20.5),
        ("2026-01-13", "000002", "Solar B", 21.0),
        ("2026-01-11", "000003", "Market C", 10.0),
        ("2026-01-12", "000003", "Market C", 9.5),
        ("2026-01-13", "000003", "Market C", 9.0),
    ]
    for trade_date, code, name, close in stock_rows:
        conn.execute(
            """
            INSERT INTO stock_daily
                (date, stock_code, stock_name, open, high, low, close, pre_close,
                 volume, amount, turnover_rate, pct_change, source)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (trade_date, code, name, close, close, close, close, close, 1000, close * 1000, 1.0, 0.0, "test"),
        )
    conn.commit()
    conn.close()

    review = compute_theme_basket_replay("HJT", "solar_pv", "2026-01-10", holding_days=3, basket_size=2)

    assert review["status"] == "settled"
    assert review["buy_date"] == "2026-01-11"
    assert review["exit_date"] == "2026-01-13"
    assert review["latest_mark_date"] == "2026-01-13"
    assert review["days_elapsed"] == 3
    assert review["theme_score_return"] == 0.2
    assert review["basket_return"] == 0.125
    assert review["current_basket_return"] == 0.125
    assert review["benchmark_return"] == 0.05
    assert review["excess_return"] == 0.075
    assert review["priced_constituent_count"] == 2


def test_compute_theme_basket_replay_tracks_running_return_before_settlement(tmp_path, monkeypatch):
    from core.research_hub import compute_theme_basket_replay

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-10", "solar_pv", "BC电池", 70.0, 0, 0, 0, 0, "budding", 1),
    )

    for row in [
        ("2026-01-10", "solar_pv", "000001", "Solar A", "BC电池", 88.0, "S"),
        ("2026-01-10", "solar_pv", "000002", "Solar B", "BC电池", 82.0, "A"),
    ]:
        conn.execute(
            """
            INSERT INTO stock_five_dim_score
                (date, domain_id, stock_code, stock_name, theme_name, total_score, purity_grade)
            VALUES (?,?,?,?,?,?,?)
            """,
            row,
        )

    stock_rows = [
        ("2026-01-11", "000001", "Solar A", 10.0),
        ("2026-01-12", "000001", "Solar A", 11.0),
        ("2026-01-11", "000002", "Solar B", 20.0),
        ("2026-01-12", "000002", "Solar B", 20.5),
        ("2026-01-11", "000003", "Market C", 10.0),
        ("2026-01-12", "000003", "Market C", 9.5),
    ]
    for trade_date, code, name, close in stock_rows:
        conn.execute(
            """
            INSERT INTO stock_daily
                (date, stock_code, stock_name, open, high, low, close, pre_close,
                 volume, amount, turnover_rate, pct_change, source)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (trade_date, code, name, close, close, close, close, close, 1000, close * 1000, 1.0, 0.0, "test"),
        )
    conn.commit()
    conn.close()

    review = compute_theme_basket_replay("BC电池", "solar_pv", "2026-01-10", holding_days=3, basket_size=2)

    assert review["status"] == "tracking"
    assert review["buy_date"] == "2026-01-11"
    assert review["exit_date"] is None
    assert review["latest_mark_date"] == "2026-01-12"
    assert review["days_elapsed"] == 2
    assert review["basket_return"] is None
    assert review["current_basket_return"] == 0.0625
    assert review["current_excess_return"] == 0.0375



def test_get_theme_basket_timeseries_returns_curve_records(tmp_path, monkeypatch):
    from core.research_hub import get_theme_basket_timeseries

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute(
        """
        INSERT INTO theme_hot_score
            (date, domain_id, theme_name, total_score, score_limit_up, score_capital,
             score_catalyst, score_continuity, lifecycle_stage, consecutive_days)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        ("2026-01-10", "solar_pv", "TOPCon", 75.0, 0, 0, 0, 0, "budding", 1),
    )
    for row in [
        ("2026-01-10", "solar_pv", "000001", "Solar A", "TOPCon", 90.0, "S"),
        ("2026-01-10", "solar_pv", "000002", "Solar B", "TOPCon", 85.0, "A"),
    ]:
        conn.execute(
            """
            INSERT INTO stock_five_dim_score
                (date, domain_id, stock_code, stock_name, theme_name, total_score, purity_grade)
            VALUES (?,?,?,?,?,?,?)
            """,
            row,
        )

    stock_rows = [
        ("2026-01-11", "000001", "Solar A", 10.0),
        ("2026-01-12", "000001", "Solar A", 10.5),
        ("2026-01-13", "000001", "Solar A", 11.0),
        ("2026-01-11", "000002", "Solar B", 20.0),
        ("2026-01-12", "000002", "Solar B", 21.0),
        ("2026-01-13", "000002", "Solar B", 22.0),
        ("2026-01-11", "000003", "Market C", 10.0),
        ("2026-01-12", "000003", "Market C", 10.0),
        ("2026-01-13", "000003", "Market C", 10.0),
    ]
    for trade_date, code, name, close in stock_rows:
        conn.execute(
            """
            INSERT INTO stock_daily
                (date, stock_code, stock_name, open, high, low, close, pre_close,
                 volume, amount, turnover_rate, pct_change, source)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (trade_date, code, name, close, close, close, close, close, 1000, close * 1000, 1.0, 0.0, "test"),
        )
    conn.commit()
    conn.close()

    series = get_theme_basket_timeseries("TOPCon", "solar_pv", "2026-01-10", holding_days=3, basket_size=2)

    assert len(series) == 3
    assert series[0]["basket_curve"] == 1.0
    assert "benchmark_curve" in series[0]
    assert "excess_curve" in series[-1]
