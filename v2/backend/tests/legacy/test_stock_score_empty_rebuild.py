import sqlite3
from pathlib import Path

import pytest

from app.db import connection
from scripts.rebuild_empty_stock_score_snapshot import rebuild


def test_empty_rebuild_preserves_other_tables_and_rejects_populated_table(tmp_path, monkeypatch):
    db = tmp_path / 'empty.db'
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: db)
    connection.init_db()
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_basic_v2 (stock_code,source_id,fetched_at) VALUES ('000001','protected','2026-09-10')")
    conn.commit()
    conn.close()
    schema = Path(__file__).resolve().parents[2] / 'db/schema.sql'
    result = rebuild(db, schema)
    assert result['status'] == 'passed' and result['dml_changes'] == 0
    assert result['before_counts']['stock_basic_v2'] == result['after_counts']['stock_basic_v2'] == 1
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO stock_score_snapshot_v2 "
        "(snapshot_id,stock_code,score_version,universe_snapshot_id,scope_status,snapshot_date,as_of,total_score,created_at,updated_at,score_kind,analysis_cutoff,domain_id,chain_node_id,config_hash) "
        "VALUES ('test','000001','stock_fact_rule_v2','uv-test','resolved','2026-09-10','2026-09-10T08:00:00+00:00',70,'now','now','fact','2026-09-10T08:00:00+00:00','','','')")
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match='empty'):
        rebuild(db, schema)
