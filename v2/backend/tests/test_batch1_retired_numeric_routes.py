from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.routing import Match


RETIRED_WRITERS = {
    "materialize_catalyst_events_from_evidence_relations",
    "materialize_historical_formal_action_candidates",
    "rollback_historical_formal_action_materialization",
}


@pytest.fixture
def isolated_api(monkeypatch, tmp_path):
    from app.db import connection

    db_path = tmp_path / "unused-route-test.db"
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: db_path)

    from app.api import evidence

    app = FastAPI()
    app.include_router(evidence.router, prefix="/api/v2")
    yield app, evidence
    assert not db_path.exists(), "Route boundary tests must not initialize a database"


@pytest.mark.parametrize("suffix", [
    "/catalysts/materialize",
    "/formal-action-candidates/historical-materialize",
    "/formal-action-candidates/historical-materialize/old-materialization/rollback",
])
def test_legacy_numeric_post_routes_are_not_registered(isolated_api, suffix):
    app, _ = isolated_api
    path = "/api/v2/evidence" + suffix
    scope = {"type": "http", "method": "POST", "path": path, "root_path": ""}
    assert not any(route.matches(scope)[0] == Match.FULL for route in app.routes)
    assert "post" not in app.openapi()["paths"].get(path, {})
    assert not any(
        route.path.endswith("/historical-materialize/{materialization_id}/rollback")
        for route in app.routes
    )


def test_retired_request_models_and_writer_imports_are_removed(isolated_api):
    app, evidence = isolated_api
    for name in (
        "HistoricalFormalActionMaterializationRequest",
        "HistoricalFormalActionRollbackRequest",
    ):
        assert not hasattr(evidence, name)
        assert name not in app.openapi()["components"]["schemas"]
    for name in RETIRED_WRITERS:
        assert not hasattr(evidence, name)


def test_no_api_wrapper_imports_retired_numeric_writers():
    api_root = Path(__file__).resolve().parents[1] / "app" / "api"
    for path in api_root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not RETIRED_WRITERS.intersection(alias.name for alias in node.names), path
            elif isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                assert name not in RETIRED_WRITERS, path


def test_paused_vault_routes_remain_without_retired_numeric_audits(isolated_api):
    app, _ = isolated_api
    paths = app.openapi()["paths"]
    for suffix in ("/catalyst-preview", "/text-scores/history", "/formal-score-contract", "/formal-action-candidates/historical-materialize"):
        assert "/api/v2/evidence" + suffix not in paths
    assert "get" in paths["/api/v2/evidence/vault-lint"]
    for suffix in ("/knowledge-daily-update", "/knowledge-patch-rollback"):
        assert "post" in paths["/api/v2/evidence" + suffix]
