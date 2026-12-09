from db import connection


def test_build_score_quality_marks_complete_market_and_financial(tmp_path, monkeypatch):
    from core.stock.score_quality import build_score_quality, ensure_score_quality_columns

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    conn = connection.get_conn()
    try:
        ensure_score_quality_columns(conn)
        conn.execute(
            "INSERT INTO stock_daily (date, stock_code, stock_name, close) VALUES (?,?,?,?)",
            ("2026-07-15", "300001", "Demo", 10.0),
        )
        conn.execute(
            "INSERT INTO financial_data (stock_code, stock_name, report_period, publish_date, eps) VALUES (?,?,?,?,?)",
            ("300001", "Demo", "2026Q1", "2026-07-10", 0.5),
        )
        quality = build_score_quality(conn, "300001", "2026-07-15", "2026-07-10")
    finally:
        conn.close()

    assert quality["market_data_status"] == "complete"
    assert quality["market_data_date"] == "2026-07-15"
    assert quality["financial_data_status"] == "complete"
    assert quality["financial_data_date"] == "2026-07-10"
    assert quality["score_quality_flags"] == "[]"


def test_build_score_quality_marks_missing_market(tmp_path, monkeypatch):
    from core.stock.score_quality import build_score_quality, ensure_score_quality_columns

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    conn = connection.get_conn()
    try:
        ensure_score_quality_columns(conn)
        conn.execute(
            "INSERT INTO financial_data (stock_code, stock_name, report_period, publish_date, eps) VALUES (?,?,?,?,?)",
            ("300002", "Demo2", "2026Q1", "2026-07-10", 0.4),
        )
        quality = build_score_quality(conn, "300002", "2026-07-15", "2026-07-10")
    finally:
        conn.close()

    assert quality["market_data_status"] == "missing"
    assert quality["financial_data_status"] == "complete"
    assert "missing_market_data" in quality["score_quality_flags"]
