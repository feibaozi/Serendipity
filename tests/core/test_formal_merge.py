import json


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_approve_theme_candidate_marks_theme_official(tmp_path, monkeypatch):
    from core.domain.candidate_registry import list_theme_registry, set_theme_registry_status
    from core.domain.followup_tasks import list_followup_tasks
    from core.domain.formal_merge import approve_theme_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()
    set_theme_registry_status("solar_pv", "TOPCon", "candidate", note="seed")

    monkeypatch.setattr("scripts.backfill_theme_hot_score.backfill", lambda domain_id, days: None)

    updated = approve_theme_candidate("solar_pv", "TOPCon", note="manual approve")

    assert updated["status"] == "official"
    assert updated["followup_status"] == "completed"
    assert updated["auto_backfill"]["status"] == "completed"
    rows = list_theme_registry("solar_pv")
    assert rows[0]["theme_name"] == "TOPCon"
    assert rows[0]["status"] == "official"
    followups = list_followup_tasks("solar_pv", statuses=["completed"])
    assert followups[0]["entity_key"] == "TOPCon"


def test_approve_stock_candidate_inserts_watchlist_row(tmp_path, monkeypatch):
    from core.domain.candidate_registry import register_stock_candidate
    from core.domain.followup_tasks import list_followup_tasks
    from core.domain.formal_merge import approve_stock_candidate
    from db.connection import get_conn

    setup_isolated_db(tmp_path, monkeypatch).close()
    candidate = register_stock_candidate(
        "solar_pv",
        "600438",
        "Demo Solar",
        theme_name="TOPCon",
        chain_node_id="cell",
        reason="score candidate",
        confidence=0.88,
        source="test",
    )

    monkeypatch.setattr(
        "scripts.backfill_stock_five_dim.backfill",
        lambda domain_id, days: {"scored_rows": 12, "covered_stocks": 3, "pool_size": 4},
    )

    updated = approve_stock_candidate(candidate["id"], note="promote")

    assert updated["status"] == "applied"
    assert updated["followup_status"] == "completed"
    assert updated["auto_backfill"]["status"] == "completed"
    assert updated["auto_backfill"]["scored_rows"] == 12
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT stock_code, stock_name, domain_id, theme_name, chain_node_id, status FROM user_watchlist WHERE stock_code = ?",
            ("600438",),
        ).fetchone()
    finally:
        conn.close()

    assert row is not None
    assert dict(row) == {
        "stock_code": "600438",
        "stock_name": "Demo Solar",
        "domain_id": "solar_pv",
        "theme_name": "TOPCon",
        "chain_node_id": "cell",
        "status": "watching",
    }
    followups = list_followup_tasks("solar_pv", statuses=["completed"])
    assert any(item["entity_key"] == "600438" for item in followups)



def test_approve_stock_candidate_replaces_existing_watchlist_row(tmp_path, monkeypatch):
    from core.domain.candidate_registry import register_stock_candidate
    from core.domain.formal_merge import approve_stock_candidate
    from db.connection import get_conn

    setup_isolated_db(tmp_path, monkeypatch).close()
    conn = get_conn()
    try:
        conn.execute(
            """INSERT INTO user_watchlist
               (stock_code, stock_name, domain_id, theme_name, chain_node_id, added_date, status)
               VALUES (?,?,?,?,?,?,?)""",
            ("600438", "Old Name", "solar_pv", "Old", "cell", "2026-07-01", "watching"),
        )
        conn.commit()
    finally:
        conn.close()

    candidate = register_stock_candidate(
        "solar_pv",
        "600438",
        "Demo Solar",
        theme_name="TOPCon",
        chain_node_id="cell",
        reason="score candidate",
        confidence=0.88,
        source="test",
    )
    monkeypatch.setattr(
        "scripts.backfill_stock_five_dim.backfill",
        lambda domain_id, days: {"scored_rows": 12, "covered_stocks": 3, "pool_size": 4},
    )

    approve_stock_candidate(candidate["id"], note="promote")

    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT stock_code, stock_name, theme_name FROM user_watchlist WHERE domain_id=? AND stock_code=? AND chain_node_id=?",
            ("solar_pv", "600438", "cell"),
        ).fetchall()
    finally:
        conn.close()

    assert len(rows) == 1
    assert dict(rows[0]) == {"stock_code": "600438", "stock_name": "Demo Solar", "theme_name": "TOPCon"}


def test_approve_stock_candidate_rejects_unresolved_reference_stock(tmp_path, monkeypatch):
    import pytest

    from core.domain.candidate_registry import register_stock_candidate
    from core.domain.formal_merge import approve_stock_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()
    candidate = register_stock_candidate(
        "solar_pv",
        "NAME:Coherent(?)",
        "Coherent(?)",
        theme_name="CPO",
        chain_node_id="optical_module",
        reason="reference company",
        confidence=0.5,
        source="test",
    )

    with pytest.raises(ValueError, match="6-digit A-share"):
        approve_stock_candidate(candidate["id"], note="promote")


def test_approve_chain_candidate_merges_into_formal_chain(tmp_path, monkeypatch):
    from core.domain.candidate_registry import list_chain_candidates, register_chain_candidate
    from core.domain.formal_merge import approve_chain_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()

    domains_dir = tmp_path / "config" / "domains"
    chains_dir = tmp_path / "config" / "chains"
    domains_dir.mkdir(parents=True)
    chains_dir.mkdir(parents=True)

    (domains_dir / "solar_pv.yaml").write_text(
        "chains:\n  - chains/solar_pv_chain.json\n",
        encoding="utf-8",
    )
    chain_path = chains_dir / "solar_pv_chain.json"
    chain_path.write_text(
        json.dumps(
            {
                "layers": [
                    {"id": "root", "nodes": [{"id": "solar_pv", "name": "光伏"}]},
                    {"id": "subchains", "nodes": [{"id": "cell_chain", "name": "电池片", "children": []}]},
                    {"id": "details", "nodes": []},
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    candidate = register_chain_candidate(
        "solar_pv",
        "银包铜浆料",
        target_scope="subchain",
        target_subchain_id="cell_chain",
        reason="graph supplement",
        confidence=0.81,
        source_payload={
            "description": "用于降低银耗的新材料",
            "tickers": ["300123"],
            "tags": ["material"],
        },
    )

    backfill_calls = []
    import scripts.backfill_graph_artifacts as graph_backfill

    monkeypatch.setattr(graph_backfill, "backfill_domains", lambda domain_ids: backfill_calls.append(domain_ids) or [])

    updated = approve_chain_candidate(
        candidate["id"],
        note="merge",
        domains_dir=domains_dir,
        chains_dir=chains_dir,
    )

    assert updated["status"] == "applied"
    assert backfill_calls == [["solar_pv"]]

    merged = json.loads(chain_path.read_text(encoding="utf-8"))
    subchain_node = merged["layers"][1]["nodes"][0]
    detail_nodes = merged["layers"][2]["nodes"]

    assert len(detail_nodes) == 1
    assert detail_nodes[0]["name"] == "银包铜浆料"
    assert detail_nodes[0]["parent"] == "cell_chain"
    assert detail_nodes[0]["a_share_tickers"] == ["300123"]
    assert detail_nodes[0]["tags"] == ["material"]
    assert detail_nodes[0]["id"] in subchain_node["children"]

    rows = list_chain_candidates("solar_pv", statuses=["applied"])
    assert rows[0]["node_name"] == "银包铜浆料"


def test_approve_theme_candidate_keeps_followup_pending_when_backfill_fails(tmp_path, monkeypatch):
    from core.domain.candidate_registry import set_theme_registry_status
    from core.domain.followup_tasks import list_followup_tasks
    from core.domain.formal_merge import approve_theme_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()
    set_theme_registry_status("solar_pv", "HJT", "candidate", note="seed")

    monkeypatch.setattr(
        "scripts.backfill_theme_hot_score.backfill",
        lambda domain_id, days: (_ for _ in ()).throw(RuntimeError("theme backfill failed")),
    )

    updated = approve_theme_candidate("solar_pv", "HJT", note="approve")

    assert updated["status"] == "official"
    assert updated["followup_status"] == "pending"
    assert updated["auto_backfill"]["status"] == "failed"
    assert "theme backfill failed" in updated["auto_backfill"]["error"]
    followups = list_followup_tasks("solar_pv", statuses=["pending"])
    assert any(item["entity_key"] == "HJT" for item in followups)



def test_approve_stock_candidate_keeps_followup_pending_when_backfill_fails(tmp_path, monkeypatch):
    from core.domain.candidate_registry import register_stock_candidate
    from core.domain.followup_tasks import list_followup_tasks
    from core.domain.formal_merge import approve_stock_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()
    candidate = register_stock_candidate(
        "solar_pv",
        "300999",
        "Demo Solar",
        theme_name="BC Cell",
        chain_node_id="wafer",
        reason="score candidate",
        confidence=0.72,
        source="test",
    )

    monkeypatch.setattr(
        "scripts.backfill_stock_five_dim.backfill",
        lambda domain_id, days: (_ for _ in ()).throw(RuntimeError("stock backfill failed")),
    )

    updated = approve_stock_candidate(candidate["id"], note="approve")

    assert updated["status"] == "applied"
    assert updated["followup_status"] == "pending"
    assert updated["auto_backfill"]["status"] == "failed"
    assert "stock backfill failed" in updated["auto_backfill"]["error"]
    followups = list_followup_tasks("solar_pv", statuses=["pending"])
    assert any(item["entity_key"] == "300999" for item in followups)


def test_reject_theme_candidate_invalidates_domain_llm_cache(tmp_path, monkeypatch):
    from core.domain.candidate_registry import set_theme_registry_status
    from core.domain.formal_merge import reject_theme_candidate
    from db.connection import get_conn

    setup_isolated_db(tmp_path, monkeypatch).close()
    set_theme_registry_status("solar_pv", "TOPCon", "candidate", note="seed")

    conn = get_conn()
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L5_daily_brief", "solar_pv", "hash-1", "agnes-2.0-flash", "agnes_primary", "success", 100, "cache_store:ok"),
    )
    conn.commit()
    conn.close()

    updated = reject_theme_candidate("solar_pv", "TOPCon", note="reject")

    assert updated["status"] == "rejected"
    assert updated["llm_cache_invalidated"] == 1

    conn = get_conn()
    row = conn.execute("SELECT status FROM llm_task_run WHERE domain_id=?", ("solar_pv",)).fetchone()
    conn.close()
    assert row["status"] == "invalidated"
