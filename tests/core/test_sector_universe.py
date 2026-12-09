import pandas as pd

from core.theme.sector_universe import (
    is_actionable_sector_name,
    list_sector_universe_names,
    sector_universe_summary,
    upsert_sector_universe_from_dataframe,
)


def test_upsert_sector_universe_from_dataframe_filters_junk_rows(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    conn = connection.get_conn()
    df = pd.DataFrame([
        {"sector_code": "BK001", "sector_name": "CPO\u6982\u5ff5", "sector_type": "concept", "source": "test"},
        {"sector_code": "BK002", "sector_name": "\u6628\u65e5\u6da8\u505c", "sector_type": "concept", "source": "test"},
    ])
    written = upsert_sector_universe_from_dataframe(conn, df, seen_date="2026-07-29")

    names = list_sector_universe_names(conn)
    summary = sector_universe_summary(conn)
    conn.close()

    assert written == 1
    assert "CPO\u6982\u5ff5" in names
    assert "\u6628\u65e5\u6da8\u505c" not in names
    assert summary["sector_universe_count"] == 1
    assert summary["sector_universe_latest_date"] == "2026-07-29"


def test_is_actionable_sector_name_rejects_short_term_market_labels():
    assert is_actionable_sector_name("AI\u82af\u7247")
    assert not is_actionable_sector_name("\u6628\u65e5\u9996\u677f")
