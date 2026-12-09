"""Schema smoke tests for SQL used by runtime pages and schedulers."""

from datetime import date


def test_schema_supports_runtime_ingestion_tables(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))

    connection.init_db()
    conn = connection.get_conn()
    today = date(2026, 6, 29).isoformat()

    conn.execute("""INSERT OR REPLACE INTO financial_data
        (stock_code, stock_name, report_period, publish_date,
         revenue, revenue_yoy, net_profit, net_profit_yoy,
         gross_margin, net_margin, roe, debt_ratio,
         operating_cf, goodwill_ratio, pledge_ratio, source)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            "300308", "Demo Corp", "2026Q1", today,
            100.0, 20.0, 10.0, 30.0,
            40.0, 10.0, 15.0, 35.0,
            8.0, 0.0, 0.0, "test",
        ))

    conn.execute("""INSERT OR IGNORE INTO news_flash
        (news_id, title, content, ctime, date, source, url, importance)
        VALUES (?,?,?,?,?,?,?,?)""",
        ("n1", "Morning Brief", "body", "09:30", today, "test", "", "urgent"))

    conn.execute("""INSERT OR IGNORE INTO block_trade
        (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat)
        VALUES (?,?,?,?,?,?,?,?)""",
        (today, "300308", "Demo Corp", 100.0, 50.0, 8.5, "Buyer Seat", "Seller Seat"))
    conn.commit()

    fin = conn.execute(
        """SELECT report_period, publish_date, revenue, revenue_yoy, net_profit,
                  net_profit_yoy, gross_margin, net_margin, roe, debt_ratio,
                  eps, bps
           FROM financial_data
           WHERE stock_code=? OR stock_name=?
           ORDER BY report_period DESC LIMIT 5""",
        ("300308", "Demo Corp"),
    ).fetchall()
    news = conn.execute(
        "SELECT news_id, title, content, ctime, date, source, importance FROM news_flash WHERE date=?",
        (today,),
    ).fetchall()
    trades = conn.execute(
        "SELECT date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat FROM block_trade WHERE date=?",
        (today,),
    ).fetchall()
    conn.close()

    assert len(fin) == 1
    assert fin[0]["eps"] == 0
    assert fin[0]["bps"] == 0
    assert len(news) == 1
    assert len(trades) == 1


def test_pipeline_reads_news_and_block_trades(tmp_path, monkeypatch):
    from db import connection
    from core.pipeline import DataPipeline

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    today = date(2026, 6, 29)
    conn = connection.get_conn()
    conn.execute("""INSERT OR IGNORE INTO news_flash
        (news_id, title, content, ctime, date, source, url, importance)
        VALUES (?,?,?,?,?,?,?,?)""",
        ("n1", "Morning Brief", "body", "09:30", today.isoformat(), "test", "", "urgent"))
    conn.execute("""INSERT OR IGNORE INTO block_trade
        (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat)
        VALUES (?,?,?,?,?,?,?,?)""",
        (today.isoformat(), "300308", "Demo Corp", 100.0, 50.0, 8.5, "Buyer Seat", "Seller Seat"))
    conn.commit()
    conn.close()

    pipeline = DataPipeline()

    assert pipeline._get_recent_news(today, limit=10)[0]["title"] == "Morning Brief"
    assert pipeline._get_block_trades(today)[0]["premium_pct"] == 8.5
