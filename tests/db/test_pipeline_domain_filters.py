"""Regression tests for dashboard domain-specific side panels."""

import json
from datetime import date


TODAY = date(2026, 6, 29)
SOLAR_NEWS = "\u5149\u4f0f\u7ec4\u4ef6\u51fa\u53e3\u589e\u957f"
AI_NEWS = "GPU demand drives AI server orders"


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_dashboard_news_and_international_signals_follow_domain(tmp_path, monkeypatch):
    from core.pipeline import DataPipeline

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute("""INSERT OR IGNORE INTO news_flash
        (news_id, title, content, ctime, date, source, url, importance)
        VALUES (?,?,?,?,?,?,?,?)""",
        ("solar-news", SOLAR_NEWS, "solar", "09:30", TODAY.isoformat(), "test", "", "urgent"))
    conn.execute("""INSERT OR IGNORE INTO news_flash
        (news_id, title, content, ctime, date, source, url, importance)
        VALUES (?,?,?,?,?,?,?,?)""",
        ("ai-news", AI_NEWS, "AI GPU", "09:31", TODAY.isoformat(), "test", "", "urgent"))
    conn.execute("""INSERT INTO international_signal
        (timestamp, date, signal_type, source_ticker, change_pct, mapped_domains,
         mapped_themes, confidence, severity, narrative)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (f"{TODAY.isoformat()}T04:05:00", TODAY.isoformat(), "us_move", "FSLR", 3.2,
         json.dumps(["solar_pv"]), json.dumps(["solar"]), 0.9, "P1", "solar move"))
    conn.execute("""INSERT INTO international_signal
        (timestamp, date, signal_type, source_ticker, change_pct, mapped_domains,
         mapped_themes, confidence, severity, narrative)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (f"{TODAY.isoformat()}T04:05:00", TODAY.isoformat(), "us_move", "NVDA", 2.1,
         json.dumps(["ai_hardware"]), json.dumps(["GPU"]), 0.9, "P1", "ai move"))
    conn.execute("""INSERT INTO international_signal
        (timestamp, date, signal_type, source_ticker, change_pct, mapped_domains,
         mapped_themes, confidence, severity, narrative)
        VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (f"{TODAY.isoformat()}T04:05:00", TODAY.isoformat(), "north_flow", "N/A", 1.0,
         json.dumps(["solar_pv"]), json.dumps(["GPU"]), 0.95, "P1", "generic AI flow"))
    conn.commit()
    conn.close()

    pipeline = DataPipeline()

    solar_news = pipeline._get_recent_news(TODAY, "solar_pv", limit=10)
    ai_news = pipeline._get_recent_news(TODAY, "ai_hardware", limit=10)
    solar_intl = pipeline._get_international_signals(TODAY, "solar_pv")
    ai_intl = pipeline._get_international_signals(TODAY, "ai_hardware")

    assert [item["news_id"] for item in solar_news] == ["solar-news"]
    assert [item["news_id"] for item in ai_news] == ["ai-news"]
    assert [item["source_ticker"] for item in solar_intl] == ["FSLR"]
    assert [item["source_ticker"] for item in ai_intl] == ["NVDA"]


def test_dashboard_block_trades_and_catalysts_follow_domain(tmp_path, monkeypatch):
    from core.pipeline import DataPipeline

    conn = setup_isolated_db(tmp_path, monkeypatch)
    conn.execute("""INSERT INTO user_watchlist
        (stock_code, stock_name, domain_id, theme_name, added_date, status)
        VALUES (?,?,?,?,?,?)""",
        ("111111", "SolarCo", "solar_pv", "solar", TODAY.isoformat(), "watching"))
    conn.execute("""INSERT INTO user_watchlist
        (stock_code, stock_name, domain_id, theme_name, added_date, status)
        VALUES (?,?,?,?,?,?)""",
        ("222222", "AiCo", "ai_hardware", "ai", TODAY.isoformat(), "watching"))
    conn.execute("""INSERT OR IGNORE INTO block_trade
        (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat)
        VALUES (?,?,?,?,?,?,?,?)""",
        (TODAY.isoformat(), "111111", "SolarCo", 10.0, 100.0, 6.0, "buyer", "seller"))
    conn.execute("""INSERT OR IGNORE INTO block_trade
        (date, stock_code, stock_name, price, volume, premium_pct, buyer_seat, seller_seat)
        VALUES (?,?,?,?,?,?,?,?)""",
        (TODAY.isoformat(), "222222", "AiCo", 20.0, 100.0, 7.0, "buyer", "seller"))
    conn.commit()
    conn.close()

    pipeline = DataPipeline()

    solar_trades = pipeline._get_block_trades(TODAY, "solar_pv")
    ai_trades = pipeline._get_block_trades(TODAY, "ai_hardware")
    solar_catalysts = pipeline._get_catalyst_today(TODAY, "solar_pv")
    ai_catalysts = pipeline._get_catalyst_today(TODAY, "ai_hardware")

    assert [item["stock_code"] for item in solar_trades] == ["111111"]
    assert [item["stock_code"] for item in ai_trades] == ["222222"]
    assert solar_catalysts and all("event" in item for item in solar_catalysts)
    assert ai_catalysts and all("event" in item for item in ai_catalysts)
    assert solar_catalysts != ai_catalysts



def test_resolve_domain_id_prefers_loaded_domains_when_missing(monkeypatch):
    from types import SimpleNamespace

    from core.pipeline import resolve_domain_id

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"solar_pv": object(), "minor_metals_all": object()}),
    )

    assert resolve_domain_id(None) == "solar_pv"
    assert resolve_domain_id("minor_metals_all") == "minor_metals_all"
