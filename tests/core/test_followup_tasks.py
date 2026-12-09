def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_register_and_complete_followup_task(tmp_path, monkeypatch):
    from core.domain.followup_tasks import complete_followup_tasks, list_followup_tasks, register_followup_task

    setup_isolated_db(tmp_path, monkeypatch).close()
    task = register_followup_task(
        "solar_pv",
        "theme",
        "TOPCon",
        "theme_history_backfill",
        "题材 TOPCon 的正式历史回填",
        details={"recommended_script": "python scripts/backfill_theme_hot_score.py --domain solar_pv --days 30"},
    )

    assert task["status"] == "pending"
    pending = list_followup_tasks("solar_pv", statuses=["pending"])
    assert len(pending) == 1

    completed = complete_followup_tasks(
        "solar_pv",
        task_type="theme_history_backfill",
        entity_type="theme",
        entity_keys=["TOPCon"],
        note="done",
    )
    assert completed == 1
    rows = list_followup_tasks("solar_pv", statuses=["completed"])
    assert rows[0]["entity_key"] == "TOPCon"


def test_approve_theme_candidate_creates_followup_task(tmp_path, monkeypatch):
    from core.domain.candidate_registry import set_theme_registry_status
    from core.domain.followup_tasks import list_followup_tasks
    from core.domain.formal_merge import approve_theme_candidate

    setup_isolated_db(tmp_path, monkeypatch).close()
    set_theme_registry_status("solar_pv", "TOPCon", "candidate", note="seed")
    monkeypatch.setattr("scripts.backfill_theme_hot_score.backfill", lambda domain_id, days: None)

    updated = approve_theme_candidate("solar_pv", "TOPCon", note="manual approve")

    assert updated["followup_status"] == "completed"
    rows = list_followup_tasks("solar_pv", statuses=["completed"])
    assert rows[0]["entity_type"] == "theme"
    assert rows[0]["entity_key"] == "TOPCon"


def test_register_followup_task_updates_existing_task(tmp_path, monkeypatch):
    from core.domain.followup_tasks import list_followup_tasks, register_followup_task

    setup_isolated_db(tmp_path, monkeypatch).close()
    first = register_followup_task(
        "solar_pv",
        "chain_node",
        "battery_cell",
        "chain_node_stock_mapping",
        "\u8865\u5168\u4ea7\u4e1a\u94fe\u8282\u70b9 A \u80a1\u6620\u5c04\uff1a\u7535\u6c60\u7247",
        details={"node_id": "battery_cell", "subchain_id": "cell_module"},
        note="first",
    )
    second = register_followup_task(
        "solar_pv",
        "chain_node",
        "battery_cell",
        "chain_node_stock_mapping",
        "\u8865\u5168\u4ea7\u4e1a\u94fe\u8282\u70b9 A \u80a1\u6620\u5c04\uff1a\u7535\u6c60\u7247",
        details={"node_id": "battery_cell", "subchain_id": "cell_module", "source": "graph_panel"},
        note="second",
    )

    assert second["id"] == first["id"]
    pending = list_followup_tasks("solar_pv", statuses=["pending"])
    assert len(pending) == 1
    assert pending[0]["details"]["source"] == "graph_panel"

