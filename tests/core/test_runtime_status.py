from types import SimpleNamespace


def test_runtime_status_exposes_governance_counts(tmp_path, monkeypatch):
    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_registry (domain_id, theme_name, status, source, first_seen_date, last_seen_date, confidence) VALUES (?,?,?,?,?,?,?)",
        ("solar_pv", "TOPCon", "official", "test", "2026-07-01", "2026-07-10", 0.9),
    )
    conn.execute(
        "INSERT INTO theme_registry (domain_id, theme_name, status, source, first_seen_date, last_seen_date, confidence) VALUES (?,?,?,?,?,?,?)",
        ("solar_pv", "BC Cell", "candidate", "test", "2026-07-01", "2026-07-10", 0.8),
    )
    conn.execute(
        "INSERT INTO chain_candidate_node (domain_id, candidate_id, target_scope, target_subchain_id, node_name, reason, confidence, source_payload, status) VALUES (?,?,?,?,?,?,?,?,?)",
        ("solar_pv", "cand-1", "subchain", "cell_chain", "Silver Paste", "test", 0.7, "{}", "pending"),
    )
    conn.execute(
        "INSERT INTO stock_candidate_pool (domain_id, stock_code, stock_name, theme_name, chain_node_id, reason, confidence, status) VALUES (?,?,?,?,?,?,?,?)",
        ("solar_pv", "600438", "Tongwei", "TOPCon", "cell", "test", 0.85, "pending"),
    )
    conn.execute(
        "INSERT INTO governance_followup_task (domain_id, entity_type, entity_key, task_type, title, status, details_json, note) VALUES (?,?,?,?,?,?,?,?)",
        ("solar_pv", "stock", "600438", "stock_score_backfill", "Backfill", "pending", "{}", ""),
    )
    conn.execute(
        "INSERT INTO domain_change_report (domain_id, report_date, report_type, summary_json, status) VALUES (?,?,?,?,?)",
        ("solar_pv", "2026-07-10", "mixed", "{}", "pending"),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"solar_pv": SimpleNamespace(name="Solar PV")}),
    )

    status = runtime_status.get_runtime_status()
    row = status["domains"][0]

    assert row["official_themes"] == 1
    assert row["candidate_themes"] == 1
    assert row["pending_chain_nodes"] == 1
    assert row["pending_stock_candidates"] == 1
    assert row["pending_followups"] == 1
    assert row["latest_report_status"] == "pending"



def test_runtime_status_exposes_recent_governance_runs(tmp_path, monkeypatch):
    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    conn = connection.get_conn()
    conn.execute(
        """INSERT INTO governance_refresh_run
           (run_date, domain_id, status, runtime_theme_count, theme_inserts, theme_updates,
            official_theme_count, candidate_theme_count, chain_candidate_inserts, stock_candidate_inserts,
            pending_chain_nodes, pending_stock_candidates, pending_followups, report_status, error_text)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-10", "solar_pv", "success", 12, 2, 4, 3, 5, 1, 2, 2, 4, 1, "pending", ""),
    )
    conn.execute(
        """INSERT INTO governance_refresh_run
           (run_date, domain_id, status, runtime_theme_count, theme_inserts, theme_updates,
            official_theme_count, candidate_theme_count, chain_candidate_inserts, stock_candidate_inserts,
            pending_chain_nodes, pending_stock_candidates, pending_followups, report_status, error_text)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("2026-07-10", "minor_metals_all", "failed", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "", "boom"),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {}),
    )

    status = runtime_status.get_runtime_status()

    assert status["governance_run_summary"]["success"] == 1
    assert status["governance_run_summary"]["failed"] == 1
    assert status["governance_runs"][0]["domain_id"] == "minor_metals_all"
    assert status["governance_runs"][1]["pending_stock_candidates"] == 4



def test_runtime_status_quality_panel_summarizes_core_dates(tmp_path, monkeypatch):
    from datetime import date

    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    today = date.today().isoformat()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "Theme", 80),
    )
    conn.execute(
        """INSERT INTO stock_five_dim_score
           (date, domain_id, stock_code, stock_name, total_score)
           VALUES (?,?,?,?,?)""",
        (today, "demo", "300001", "Demo Stock", 70),
    )
    conn.execute(
        """INSERT INTO bottleneck_ranking
           (date, domain_id, theme_name, node_id, node_name, total_score, rank_position, score_breakdown)
           VALUES (?,?,?,?,?,?,?,?)""",
        (today, "demo", "Theme", "node", "Node", 60, 1, "{}"),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"demo": SimpleNamespace(name="Demo", chains=[])}),
    )

    status = runtime_status.get_runtime_status()
    panel = status["quality_panel"]
    domain_row = panel["domain_rows"][0]
    table_by_name = {row["table"]: row for row in panel["table_rows"]}

    assert panel["summary"]["latest_domain_date"] == today
    assert panel["summary"]["ok_domain_count"] == 1
    assert domain_row["theme_hot_latest_date"] == today
    assert domain_row["stock_score_latest_date"] == today
    assert domain_row["bottleneck_latest_date"] == today
    assert domain_row["quality_status"] == "ok"
    assert table_by_name["theme_hot_score"]["date_column"] == "date"


def test_runtime_status_reports_theme_sector_quality(tmp_path, monkeypatch):
    from datetime import date

    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    today = date.today().isoformat()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "\u0041\u0049\u7b97\u529b", 80),
    )
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "\u7f3a\u5931\u9898\u6750", 70),
    )
    conn.execute(
        """INSERT INTO sector_daily
           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio, limit_up_count, capital_net_flow)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (today, "BK001", "\u0041\u0049\u7b97\u529b", "concept", 3.5, 1200, 4.2, 5, 20),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"demo": SimpleNamespace(name="Demo", chains=[])}),
    )

    status = runtime_status.get_runtime_status()
    quality = status["quality_panel"]["theme_sector_quality_rows"][0]
    domain = status["quality_panel"]["domain_rows"][0]

    assert quality["theme_count"] == 2
    assert quality["matched_sector_count"] == 1
    assert quality["missing_sector_count"] == 1
    assert quality["sector_coverage_pct"] == 50.0
    assert quality["credibility"] == "\u90e8\u5206\u53ef\u4fe1"
    assert "\u7f3a\u5931\u9898\u6750" in quality["missing_examples"]
    assert domain["theme_sector_coverage_pct"] == 50.0



def test_runtime_status_theme_sector_quality_uses_latest_sector_date(tmp_path, monkeypatch):
    from datetime import date, timedelta

    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    theme_date = (date.today() - timedelta(days=1)).isoformat()
    sector_date = date.today().isoformat()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (theme_date, "demo", "\u6fc0\u5149\u96f7\u8fbe", 80),
    )
    conn.execute(
        """INSERT INTO sector_daily
           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio, limit_up_count, capital_net_flow)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (sector_date, "BK001", "\u6fc0\u5149\u96f7\u8fbe", "concept", 3.5, 1200, 4.2, 5, 20),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"demo": SimpleNamespace(name="Demo", chains=[])}),
    )

    status = runtime_status.get_runtime_status()
    quality = status["quality_panel"]["theme_sector_quality_rows"][0]

    assert quality["theme_hot_latest_date"] == theme_date
    assert quality["sector_latest_date"] == sector_date
    assert quality["matched_sector_count"] == 1
    assert quality["direct_match_count"] == 1
    assert quality["sector_coverage_pct"] == 100.0



def test_runtime_status_theme_sector_quality_reports_universe_defined_missing_daily(tmp_path, monkeypatch):
    from datetime import date

    from db import connection
    from core import runtime_status
    from core.theme.sector_universe import upsert_sector_universe_rows

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    today = date.today().isoformat()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "TOPCon\u7535\u6c60", 80),
    )
    conn.execute(
        """INSERT INTO sector_daily
           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio, limit_up_count, capital_net_flow)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (today, "BK001", "CPO\u6982\u5ff5", "concept", 3.5, 1200, 4.2, 5, 20),
    )
    upsert_sector_universe_rows(
        conn,
        [{"sector_code": "BKPV", "sector_name": "TOPCon\u7535\u6c60", "sector_type": "concept", "source": "test"}],
        seen_date=today,
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"demo": SimpleNamespace(name="Demo", chains=[])}),
    )

    status = runtime_status.get_runtime_status()
    quality = status["quality_panel"]["theme_sector_quality_rows"][0]
    domain = status["quality_panel"]["domain_rows"][0]

    assert quality["matched_sector_count"] == 0
    assert quality["universe_match_count"] == 1
    assert quality["unconfigured_theme_count"] == 0
    assert quality["sector_coverage_pct"] == 0.0
    assert quality["sector_universe_coverage_pct"] == 100.0
    assert "TOPCon\u7535\u6c60->TOPCon\u7535\u6c60" in quality["universe_examples"]
    assert domain["theme_sector_universe_coverage_pct"] == 100.0
    assert status["quality_panel"]["summary"]["sector_universe_count"] == 1



def test_runtime_status_theme_sector_quality_uses_alias_mapping(tmp_path, monkeypatch):
    from datetime import date

    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    today = date.today().isoformat()
    conn = connection.get_conn()
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "\u0041\u0049\u7b97\u529b", 80),
    )
    conn.execute(
        "INSERT INTO theme_hot_score (date, domain_id, theme_name, total_score) VALUES (?,?,?,?)",
        (today, "demo", "\u7b97\u529b\u66ff\u4ee3", 70),
    )
    conn.execute(
        """INSERT INTO sector_daily
           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio, limit_up_count, capital_net_flow)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (today, "BK001", "\u0041\u0049\u7b97\u529b", "concept", 3.5, 1200, 4.2, 5, 20),
    )
    conn.execute(
        """INSERT INTO sector_daily
           (date, sector_code, sector_name, sector_type, pct_change, volume, volume_ratio, limit_up_count, capital_net_flow)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (today, "BK002", "\u4eba\u5de5\u667a\u80fd", "concept", 1.2, 900, 2.1, 2, 8),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {"demo": SimpleNamespace(name="Demo", chains=[])}),
    )
    monkeypatch.setattr(
        "core.theme.sector_aliases.load_theme_sector_alias_map",
        lambda: {"demo": {"\u7b97\u529b\u66ff\u4ee3": ["\u4eba\u5de5\u667a\u80fd"]}},
    )

    status = runtime_status.get_runtime_status()
    quality = status["quality_panel"]["theme_sector_quality_rows"][0]
    domain = status["quality_panel"]["domain_rows"][0]

    assert quality["theme_count"] == 2
    assert quality["matched_sector_count"] == 2
    assert quality["direct_match_count"] == 1
    assert quality["alias_match_count"] == 1
    assert quality["missing_sector_count"] == 0
    assert quality["sector_coverage_pct"] == 100.0
    assert quality["credibility"] == "\u53ef\u4fe1"
    assert "\u7b97\u529b\u66ff\u4ee3->\u4eba\u5de5\u667a\u80fd" in quality["matched_examples"]
    assert domain["theme_sector_coverage_pct"] == 100.0



def test_runtime_status_exposes_stock_quality_gate_runs(tmp_path, monkeypatch):
    from db import connection
    from core import runtime_status

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()

    conn = connection.get_conn()
    conn.execute(
        """INSERT INTO stock_quality_gate_run
           (run_date, status, domain_count, repaired_count, skipped_count, error_count, summary_json, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("2026-07-17", "success", 4, 1, 3, 0, "{}", ""),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(
        "core.domain.domain_loader.get_domain_loader",
        lambda: SimpleNamespace(load_all=lambda: {}),
    )

    status = runtime_status.get_runtime_status()

    assert status["stock_quality_gate_runs"][0]["run_date"] == "2026-07-17"
    assert status["stock_quality_gate_runs"][0]["repaired_count"] == 1
    assert runtime_status.list_stock_quality_gate_runs(limit=1)[0]["skipped_count"] == 3

def test_worker_health_reports_offline_when_api_unreachable(monkeypatch):
    import urllib.error

    from core import runtime_status

    def fake_urlopen(url, timeout):
        raise urllib.error.URLError("not running")

    monkeypatch.setattr(runtime_status.urllib.request, "urlopen", fake_urlopen)

    health = runtime_status.get_worker_health(timeout_sec=0.01)

    assert health["status"] == "offline"
    assert health["url"].endswith(":8000/api/health")
    assert "not running" in health["error"]


def test_worker_health_reports_ok_from_worker_api(monkeypatch):
    from core import runtime_status

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self):
            return b'{"status":"ok","service":"worker"}'

    monkeypatch.setattr(runtime_status.urllib.request, "urlopen", lambda url, timeout: FakeResponse())

    health = runtime_status.get_worker_health(timeout_sec=0.01)

    assert health["status"] == "ok"
    assert health["detail"]["service"] == "worker"



def test_international_signal_health_only_marks_table_degraded(tmp_path, monkeypatch):
    import sqlite3

    from core import runtime_status

    db_path = tmp_path / "runtime.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE international_signal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT,
        signal_type TEXT
    )""")
    conn.execute("INSERT INTO international_signal(date, signal_type) VALUES (?, ?)", ("2026-07-30", "source_health"))
    conn.commit()

    assert runtime_status._international_signal_degradation(conn, "2026-07-30") == "latest_international_signal_is_source_health_only"
    conn.close()


def test_international_signal_actionable_row_is_not_degraded(tmp_path):
    import sqlite3

    from core import runtime_status

    db_path = tmp_path / "runtime.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE international_signal (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT,
        signal_type TEXT
    )""")
    conn.execute("INSERT INTO international_signal(date, signal_type) VALUES (?, ?)", ("2026-07-30", "source_health"))
    conn.execute("INSERT INTO international_signal(date, signal_type) VALUES (?, ?)", ("2026-07-30", "us_index_move"))
    conn.commit()

    assert runtime_status._international_signal_degradation(conn, "2026-07-30") == ""
    conn.close()
