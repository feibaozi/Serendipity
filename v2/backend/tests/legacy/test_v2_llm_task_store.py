from __future__ import annotations

import yaml
import pytest

from app.db import connection as v2_connection
from app.llm.task_router import V2LLMTaskRouter
from app.shared.llm.task_router import LLMTask


class FakeGateway:
    def __init__(self) -> None:
        self.models = {"agnes-2.5-flash": {"api_key_env": "AGNES_API_KEY"}}
        self.calls: list[dict[str, object]] = []

    def get_active_model_ids(self) -> list[str]:
        return ["agnes-2.5-flash"]

    def get_task_chain(self, task_id: str) -> list[str]:
        return ["agnes-2.5-flash"]

    def call_model(self, model_id, messages, temperature=None, task_id="unknown", **kwargs):
        self.calls.append({"model": model_id, "task_id": task_id, "messages": messages})
        return f"response:{task_id}"

    def chat(self, task_id, messages, temperature=None, **kwargs):
        raise AssertionError("the configured V2 slot should handle this test")


def _config(tmp_path):
    path = tmp_path / "llm_routing.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "llm_runtime": {
                    "retry_count": 0,
                    "cache_enabled": True,
                    "cache_ttl_sec": 900,
                    "key_slots": [
                        {
                            "slot_id": "agnes_primary",
                            "model": "agnes-2.5-flash",
                            "task_types": ["source_extract_v1"],
                        }
                    ],
                }
            },
            allow_unicode=True,
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def _task(*, schema_version: str = "source_extract_schema_v1") -> LLMTask:
    return LLMTask(
        task_type="source_extract_v1",
        domain_id="demo_domain",
        messages=[{"role": "user", "content": "extract facts"}],
        prompt_version="source_extract_v1",
        schema_version=schema_version,
    )


def test_v2_router_writes_auditable_runs_to_v2_database(monkeypatch, tmp_path):
    monkeypatch.setattr(v2_connection, "get_v2_db_path", lambda: tmp_path / "v2.db")
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    router = V2LLMTaskRouter(gateway=FakeGateway(), config_path=str(_config(tmp_path)))
    result = router.run_task(_task())

    assert result["status"] == "success"
    conn = v2_connection.get_conn()
    row = conn.execute(
        """
        SELECT task_type, prompt_version, schema_version, output_text,
               error_text, input_hash, output_hash
        FROM llm_task_run_v2
        """
    ).fetchone()
    tables = {
        str(item[0])
        for item in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()

    assert row["task_type"] == "source_extract_v1"
    assert row["prompt_version"] == "source_extract_v1"
    assert row["schema_version"] == "source_extract_schema_v1"
    assert row["output_text"] == "response:source_extract_v1"
    assert row["error_text"] in (None, "")
    assert row["input_hash"]
    assert row["output_hash"]
    assert "llm_task_run" not in tables


def test_v2_router_cache_is_versioned_and_does_not_call_gateway_twice(monkeypatch, tmp_path):
    monkeypatch.setattr(v2_connection, "get_v2_db_path", lambda: tmp_path / "v2.db")
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    gateway = FakeGateway()
    router = V2LLMTaskRouter(gateway=gateway, config_path=str(_config(tmp_path)))

    first = router.run_task(_task())
    second = router.run_task(_task())
    changed_schema = router.run_task(_task(schema_version="source_extract_schema_v2"))

    assert first["cache_hit"] is False
    assert second["cache_hit"] is True
    assert changed_schema["cache_hit"] is False
    assert len(gateway.calls) == 2

    conn = v2_connection.get_conn()
    rows = conn.execute(
        "SELECT schema_version, cache_hit FROM llm_task_run_v2 ORDER BY task_run_id"
    ).fetchall()
    conn.close()
    assert [(row["schema_version"], row["cache_hit"]) for row in rows] == [
        ("source_extract_schema_v1", 0),
        ("source_extract_schema_v1", 1),
        ("source_extract_schema_v2", 0),
    ]


@pytest.mark.parametrize(('task_type', 'fallback_allowed'), [
    ('object_identity_resolve_v1', False),
    ('object_profile_extract_v1', False),
    ('object_relation_proposal_v1', False),
    ('source_extract_v1', True),
])
def test_explicit_creation_route_never_reenters_gateway(monkeypatch, tmp_path, task_type, fallback_allowed):
    monkeypatch.setenv('AGNES_API_KEY', 'test-key')
    path = _config(tmp_path)
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    config['llm_runtime']['key_slots'][0]['task_types'] = [task_type]
    path.write_text(yaml.safe_dump(config), encoding='utf-8')
    gateway = FakeGateway()
    calls = []

    def fail(*args, **kwargs):
        calls.append('slot')
        raise ValueError('ark_incomplete_response')

    def fallback(*args, **kwargs):
        calls.append('gateway')
        return 'fallback result'

    monkeypatch.setattr(gateway, 'call_model', fail)
    monkeypatch.setattr(gateway, 'chat', fallback)
    result = V2LLMTaskRouter(gateway=gateway, config_path=str(path)).run_task(
        LLMTask(task_type=task_type, messages=[{'role': 'user', 'content': 'test'}]))
    assert calls == (['slot', 'gateway'] if fallback_allowed else ['slot'])
    assert result['status'] == ('success' if fallback_allowed else 'failed')
    assert result['fallback_used'] is fallback_allowed
