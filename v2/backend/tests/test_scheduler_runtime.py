from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connection
from app.main import app
from app.scheduler import runtime


def _use_temp_db(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(connection, "get_v2_db_path", lambda: tmp_path / "runtime.db")


def test_runtime_is_manual_until_explicitly_enabled(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    runtime.stop_runtime()
    initial = runtime.get_runtime_state()
    assert initial["enabled"] is False
    assert initial["mode"] == "manual_until_validated"

    started = runtime.start_runtime(poll_seconds=5)
    assert started["enabled"] is True
    assert started["active"] is True
    assert started["poll_seconds"] == 5

    stopped = runtime.stop_runtime()
    assert stopped["enabled"] is False
    assert stopped["mode"] == "manual_until_validated"
    assert stopped["active"] is False


def test_runtime_api_exposes_explicit_toggle(monkeypatch, tmp_path):
    _use_temp_db(monkeypatch, tmp_path)
    runtime.stop_runtime()
    client = TestClient(app)

    status = client.get("/api/v2/scheduler/runtime")
    started = client.post("/api/v2/scheduler/runtime", json={"enabled": True, "poll_seconds": 5})
    stopped = client.post("/api/v2/scheduler/runtime", json={"enabled": False})

    assert status.status_code == 200
    assert status.json()["data"]["enabled"] is False
    assert started.json()["data"]["enabled"] is True
    assert stopped.json()["data"]["enabled"] is False
