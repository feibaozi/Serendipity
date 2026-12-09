import pandas as pd

from db import connection


def test_upsert_stock_basic_records_normalizes_tushare_shape(tmp_path, monkeypatch):
    from core.stock.stock_basic import stock_basic_name_map, upsert_stock_basic_records

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    conn = connection.get_conn()
    try:
        result = upsert_stock_basic_records(
            [{"ts_code": "000001.SZ", "symbol": "000001", "name": "\u5e73\u5b89\u94f6\u884c"}],
            conn,
            source="test",
        )
        assert result["records_seen"] == 1
        row = dict(conn.execute("SELECT * FROM stock_basic WHERE stock_code='000001'").fetchone())
        assert row["stock_name"] == "\u5e73\u5b89\u94f6\u884c"
        assert row["ts_code"] == "000001.SZ"
        assert row["exchange"] == "SZ"
        assert stock_basic_name_map(conn)["000001"] == "\u5e73\u5b89\u94f6\u884c"
    finally:
        conn.close()


def test_bootstrap_stock_basic_from_local_uses_fallback_for_blank_names(tmp_path, monkeypatch):
    from core.stock.stock_basic import backfill_stock_names_from_stock_basic, bootstrap_stock_basic_from_local

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute(
            """INSERT INTO stock_daily
               (date, stock_code, stock_name, close)
               VALUES ('2026-07-24', '000001', '', 10.0)"""
        )
        conn.commit()

        bootstrap_result = bootstrap_stock_basic_from_local(conn)
        backfill_result = backfill_stock_names_from_stock_basic(conn)

        assert bootstrap_result["table_rows"] >= 1
        assert backfill_result["rows_updated"] == 1
        daily_name = conn.execute("SELECT stock_name FROM stock_daily WHERE stock_code='000001'").fetchone()[0]
        assert daily_name == "\u5e73\u5b89\u94f6\u884c"
    finally:
        conn.close()


def test_refresh_stock_basic_from_tushare_uses_direct_api_contract(tmp_path, monkeypatch):
    from core.stock.stock_basic import refresh_stock_basic_from_tushare

    class FakeFetcher:
        def __init__(self):
            self.calls = []

        def _post_api(self, api_name, params=None, fields=""):
            self.calls.append((api_name, params, fields))
            return pd.DataFrame([
                {"ts_code": "600036.SH", "symbol": "600036", "name": "\u62db\u5546\u94f6\u884c"}
            ])

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    conn = connection.get_conn()
    try:
        fetcher = FakeFetcher()
        result = refresh_stock_basic_from_tushare(fetcher, conn)
        assert result["records_seen"] == 1
        assert fetcher.calls[0][0] == "stock_basic"
        row = dict(conn.execute("SELECT * FROM stock_basic WHERE stock_code='600036'").fetchone())
        assert row["stock_name"] == "\u62db\u5546\u94f6\u884c"
        assert row["exchange"] == "SH"
    finally:
        conn.close()
