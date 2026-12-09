from app.knowledge import daily_update
from app.main import app
from fastapi.testclient import TestClient


def test_daily_knowledge_update_registers_preview_without_vault_write(monkeypatch, tmp_path):
    monkeypatch.setattr(
        daily_update,
        "list_evidence_relations",
        lambda **kwargs: {
            "relations": [
                {"relation_id": "rel-1", "review_status": "confirmed", "formal_eligible": True},
                {"relation_id": "rel-2", "review_status": "confirmed", "formal_eligible": True},
            ],
            "total_count": 2,
            "history_missing_count": 0,
        },
    )
    monkeypatch.setattr(
        daily_update,
        "materialize_missing_confirmed_interpretations",
        lambda **kwargs: {"status": "normal_empty", "llm_calls": 0},
    )
    registered = []
    monkeypatch.setattr(daily_update, "register_knowledge_change_set", lambda result, vault: registered.append((result, vault)))
    monkeypatch.setattr(
        daily_update,
        "build_knowledge_summary_patch_batch_preview",
        lambda **kwargs: {
            "status": "previewed",
            "change_set_id": "kb_summary_batch_test",
            "write_performed": False,
            "operations": [{"operation_id": "op-1", "action": "create"}],
        },
    )

    result = daily_update.run_daily_knowledge_update(
        as_of="2026-10-04",
        vault_path=str(tmp_path / "vault"),
    )

    assert result["status"] == "passed"
    assert result["change_set_ids"] == ["kb_summary_batch_test"]
    assert result["write_performed"] is False
    assert len(registered) == 1


def test_daily_knowledge_update_is_empty_without_confirmed_relations(monkeypatch, tmp_path):
    monkeypatch.setattr(
        daily_update,
        "list_evidence_relations",
        lambda **kwargs: {"relations": [], "total_count": 0, "history_missing_count": 0},
    )
    result = daily_update.run_daily_knowledge_update(
        as_of="2026-10-04",
        vault_path=str(tmp_path / "vault"),
    )
    assert result["status"] == "normal_empty"
    assert result["change_set_ids"] == []
    assert result["write_performed"] is False


def test_daily_knowledge_update_processes_all_relations_in_batches(monkeypatch, tmp_path):
    relation_ids = [f"rel-{index}" for index in range(21)]
    monkeypatch.setattr(
        daily_update,
        "list_evidence_relations",
        lambda **kwargs: {
            "relations": [{"relation_id": relation_id, "review_status": "confirmed", "formal_eligible": True} for relation_id in relation_ids],
            "total_count": len(relation_ids),
            # This audit-wide value must not leak into the knowledge result.
            "history_missing_count": 269,
        },
    )
    monkeypatch.setattr(
        daily_update,
        "materialize_missing_confirmed_interpretations",
        lambda **kwargs: {"status": "passed", "llm_calls": 0},
    )
    monkeypatch.setattr(daily_update, "register_knowledge_change_set", lambda *args: None)
    monkeypatch.setattr(
        daily_update,
        "build_knowledge_summary_patch_batch_preview",
        lambda **kwargs: {
            "status": "previewed",
            "change_set_id": f"batch-{len(kwargs['relation_ids'])}",
            "write_performed": False,
            "operations": [{"operation_id": "op-1", "action": "create"}],
        },
    )
    monkeypatch.setattr(
        daily_update,
        "build_knowledge_summary_patch_preview",
        lambda **kwargs: {
            "status": "previewed",
            "change_set_id": "single-1",
            "write_performed": False,
            "operations": [{"operation_id": "op-1", "action": "create"}],
        },
    )

    result = daily_update.run_daily_knowledge_update(
        as_of="2026-10-04",
        vault_path=str(tmp_path / "vault"),
        relation_limit=20,
    )

    assert result["status"] == "passed"
    assert result["relation_count"] == 21
    assert result["batch_count"] == 2
    assert result["truncated"] is False
    assert len(result["previews"]) == 2
    assert len(result["change_set_ids"]) == 2
    assert "history_missing_count" not in result
    assert result["write_performed"] is False


def test_daily_knowledge_update_does_not_register_unchanged_batches(monkeypatch, tmp_path):
    monkeypatch.setattr(
        daily_update,
        "list_evidence_relations",
        lambda **kwargs: {
            "relations": [{"relation_id": "rel-1", "review_status": "confirmed", "formal_eligible": True}],
            "total_count": 1,
        },
    )
    monkeypatch.setattr(
        daily_update,
        "materialize_missing_confirmed_interpretations",
        lambda **kwargs: {"status": "normal_empty", "llm_calls": 0},
    )
    registered = []
    monkeypatch.setattr(daily_update, "register_knowledge_change_set", lambda *args: registered.append(args))
    monkeypatch.setattr(
        daily_update,
        "build_knowledge_summary_patch_preview",
        lambda **kwargs: {
            "status": "previewed",
            "change_set_id": "kb-summary-noop",
            "operations": [{"operation_id": "op-1", "action": "unchanged"}],
        },
    )

    result = daily_update.run_daily_knowledge_update(
        as_of="2026-10-05",
        vault_path=str(tmp_path / "vault"),
    )

    assert result["status"] == "passed"
    assert result["unchanged_batch_count"] == 1
    assert result["change_set_ids"] == []
    assert registered == []


def test_daily_knowledge_update_api_uses_backend_orchestration(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.api.evidence.run_daily_knowledge_update",
        lambda **kwargs: {
            "status": "passed",
            "as_of": kwargs["as_of"],
            "change_set_ids": ["kb-summary-test"],
            "write_performed": False,
        },
    )
    response = TestClient(app).post(
        "/api/v2/evidence/knowledge-daily-update",
        json={
            "as_of": "2026-10-04",
            "vault_path": str(tmp_path / "vault"),
            "relation_limit": 1,
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "data": {
            "status": "passed",
            "as_of": "2026-10-04",
            "change_set_ids": ["kb-summary-test"],
            "write_performed": False,
        },
        "error": None,
    }
