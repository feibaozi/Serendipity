import sqlite3

from app.market_universe.cutover_audit import build_cutover_audit, scan_legacy_references


def test_scan_separates_audit_and_critical_legacy_references(tmp_path):
    app_root = tmp_path / "app"
    (app_root / "api").mkdir(parents=True)
    (app_root / "data_sources").mkdir()
    (app_root / "market_data").mkdir()
    (app_root / "api" / "data_browser.py").write_text(
        "TABLE = 'sector_daily_v2'\n", encoding="utf-8"
    )
    (app_root / "data_sources" / "router.py").write_text(
        "SOURCE = 'tushare/ths_daily'\n", encoding="utf-8"
    )
    (app_root / "market_data" / "consumer.py").write_text(
        "TABLE = 'sector_daily_system_v2'\n", encoding="utf-8"
    )

    report = scan_legacy_references(app_root)

    assert len(report["audit_only_hits"]) == 2
    assert len(report["critical_hits"]) == 1
    assert report["critical_hits"][0]["path"] == "market_data/consumer.py"


def test_cutover_audit_is_read_only_and_inventories_tables(tmp_path):
    app_root = tmp_path / "app"
    app_root.mkdir()
    db_path = tmp_path / "cutover.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sector_daily_v2 (trade_date TEXT, sector_code TEXT)")
    conn.execute("INSERT INTO sector_daily_v2 VALUES ('2026-09-10', '004001')")
    conn.commit()
    conn.close()

    before = db_path.stat().st_size
    report = build_cutover_audit(app_root, db_path)

    assert report["read_only"] is True
    assert report["status"] == "passed"
    assert report["physical_cleanup_allowed"] is True
    table = next(item for item in report["database"]["tables"] if item["table"] == "sector_daily_v2")
    assert table["row_count"] == 1
    assert table["min_date"] == "2026-09-10"
    assert db_path.stat().st_size == before


def test_cutover_audit_keeps_schema_drop_blocked_when_allowlisted_legacy_reads_remain(tmp_path):
    app_root = tmp_path / "app"
    (app_root / "data_history").mkdir(parents=True)
    (app_root / "data_history" / "legacy_quality.py").write_text(
        "TABLE = 'sector_daily_v2'\n", encoding="utf-8"
    )
    db_path = tmp_path / "cutover.db"
    sqlite3.connect(db_path).close()

    report = build_cutover_audit(app_root, db_path)

    assert report["status"] == "passed"
    assert report["physical_cleanup_allowed"] is True
    assert report["schema_drop_allowed"] is False
    assert "audit_or_browser_paths_still_reference_legacy_objects" in report["schema_drop_blockers"]
    assert report["policy"]["review_rule"]


def test_cutover_audit_separates_historical_evidence_from_deletable_rows(tmp_path):
    app_root = tmp_path / "app"
    app_root.mkdir()
    db_path = tmp_path / "cutover.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sector_membership_v2 (source_id TEXT, as_of_date TEXT)")
    conn.executemany(
        "INSERT INTO sector_membership_v2 VALUES (?, ?)",
        [
            ("derived/historical_membership_exact_name_v1", "2026-07-15"),
            ("tushare/ths_member", "2026-09-10"),
        ],
    )
    conn.commit()
    conn.close()

    report = build_cutover_audit(app_root, db_path)

    table = next(item for item in report["database"]["tables"] if item["table"] == "sector_membership_v2")
    assert table["row_count"] == 2
    assert table["protected_row_count"] == 1
    assert table["deletable_row_count"] == 1
    assert report["database"]["protected_row_count"] == 1
    assert report["database"]["deletable_row_count"] == 1
