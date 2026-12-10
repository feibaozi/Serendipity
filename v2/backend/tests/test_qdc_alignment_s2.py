from __future__ import annotations

import importlib.util
from pathlib import Path
import sqlite3

import pytest

from app.db.connection import get_project_root


def _load_migration_module():
    script_path = get_project_root() / "v2" / "scripts" / "migrate_app_db_selective.py"
    spec = importlib.util.spec_from_file_location("migrate_app_db_selective", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_synthetic_legacy_db(path: Path) -> None:
    db_dir = get_project_root() / "v2" / "db"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        conn.executescript((db_dir / "schema_app_core.sql").read_text(encoding="utf-8"))
        conn.executescript((db_dir / "schema_legacy_compat.sql").read_text(encoding="utf-8"))
        # Layer 1 whitelisted rows
        conn.execute(
            """
            INSERT INTO standard_object_v2 (
                object_id, kind, name, definition, identity_hash, identity_json,
                aliases_json, evidence_json, created_at, updated_at
            ) VALUES ('obj-1', 'industry_segment', 'AI服务器', 'test def', 'h1', '{}', '[]', '{}', '2026-11-01', '2026-11-01')
            """
        )
        conn.execute(
            """
            INSERT INTO object_facet_embedding_v2 (facet_hash, model_revision, vector_json, created_at)
            VALUES ('fh-1', 'bge-small', '[0.1, 0.2]', '2026-11-01')
            """
        )
        conn.execute(
            """
            INSERT INTO news_policy_raw_v2 (
                news_id, published_at, event_date, title, summary, content, url, source,
                stock_code, stock_name, source_id, fetched_at, data_version, quality_status, raw_hash, raw_json
            ) VALUES (
                'n-1', '2026-11-01T10:00:00+08:00', '2026-11-01', 'Test News', 'Sum', 'Body',
                'https://example.com/1', 'cls', NULL, NULL, 'src1', '2026-11-01T10:01:00+08:00',
                'v1', 'valid', 'rh1', '{}'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO news_intake_state_v2 (news_id, source_id, first_seen_at, lifecycle_status, expired_at, content_hash)
            VALUES ('n-1', 'src1', '2026-11-01T10:01:00+08:00', 'active', NULL, 'rh1')
            """
        )
        # Layer 2 whitelisted child rows (referencing Layer 1 via FKs)
        conn.execute(
            """
            INSERT INTO domain_node_binding_v2 (
                binding_id, domain_id, node_id, object_id, config_hash, research_profile_json,
                reason, evidence_json, created_at, ended_at
            ) VALUES ('b-1', 'ai_server', 'node-1', 'obj-1', 'cfg-1', '{}', 'ok', '{}', '2026-11-01', NULL)
            """
        )
        conn.execute(
            """
            INSERT INTO news_screening_run_v2 (
                run_key, news_id, input_json, status, result_json, created_at, updated_at, completed_at
            ) VALUES ('run-1', 'n-1', '{}', 'complete', '{}', 1730419200.0, 1730419200.0, 1730419200.0)
            """
        )
        # Layer 3 whitelisted grandchild row (referencing Layer 2 via FK)
        conn.execute(
            """
            INSERT INTO news_screening_consumption_v2 (
                receipt_id, run_key, state_hash, status, result_json, created_at
            ) VALUES (1, 'run-1', 'sh-1', 'complete', '{}', 1730419200.0)
            """
        )
        # Excluded legacy tables (must NOT be migrated!)
        conn.execute(
            """
            INSERT INTO stock_daily_v2 (
                trade_date, stock_code, stock_name, open, high, low, close, pre_close, pct_change,
                volume, amount, source_id, fetched_at, data_version, quality_status, raw_hash
            ) VALUES ('2026-11-01', '600519.SH', '贵州茅台', 1500, 1510, 1490, 1505, 1500, 0.33,
                      1000, 1500000, 'legacy', '2026-11-01', 'v1', 'valid', 'h')
            """
        )
        conn.execute(
            """
            INSERT INTO research_event_v2 (
                research_event_id, event_time, event_type, domain_id, theme_id, chain_node_id,
                universe_snapshot_id, scope_status, source_score_record_key, user_note, status,
                metadata_json, created_at
            ) VALUES ('ev-1', '2026-11-01', 'note', 'ai_server', NULL, NULL, NULL,
                      'scope_missing', NULL, 'old', 'open', '{}', '2026-11-01')
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_selective_migration_28_tables_checksum_fk_and_idempotency(tmp_path):
    mod = _load_migration_module()
    assert len(mod.WHITELIST_TABLES) == 28

    src = tmp_path / "legacy_source.db"
    dst = tmp_path / "serendipity_app.sqlite"
    _create_synthetic_legacy_db(src)

    # Reject migrating onto source itself
    with pytest.raises(ValueError, match="same path"):
        mod.migrate_app_db_selective(source_path=src, target_path=src)

    receipt1 = mod.migrate_app_db_selective(source_path=src, target_path=dst)
    assert receipt1["status"] == "succeeded"
    assert receipt1["reused"] is False
    assert receipt1["source_unchanged"] is True
    assert receipt1["whitelist_table_count"] == 28
    assert receipt1["integrity_check"] == "ok"
    assert receipt1["foreign_key_violations"] == 0
    assert receipt1["total_migrated_rows"] == 7
    assert all(info["match"] is True for info in receipt1["tables"].values())
    assert receipt1["excluded_tables_zero_rows"]["stock_daily_v2"] == 0
    assert receipt1["excluded_tables_zero_rows"]["research_event_v2"] == 0
    assert all(receipt1["extra_tables_present"].values())

    # Second idempotent run reuses verified target without duplicating rows
    receipt2 = mod.migrate_app_db_selective(source_path=src, target_path=dst)
    assert receipt2["status"] == "succeeded"
    assert receipt2["reused"] is True
    assert receipt2["total_migrated_rows"] == 7

    # Mutating target and re-running without overwrite must fail cleanly
    conn = sqlite3.connect(dst)
    conn.execute("UPDATE standard_object_v2 SET definition='tampered' WHERE object_id='obj-1'")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match="already contains different rows"):
        mod.migrate_app_db_selective(source_path=src, target_path=dst, overwrite=False)

    # With overwrite=True it rebuilds cleanly
    receipt3 = mod.migrate_app_db_selective(source_path=src, target_path=dst, overwrite=True)
    assert receipt3["status"] == "succeeded"
    assert receipt3["reused"] is False
    assert receipt3["tables"]["standard_object_v2"]["sha256"] == receipt1["tables"]["standard_object_v2"]["sha256"]
