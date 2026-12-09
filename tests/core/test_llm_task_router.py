import uuid
from pathlib import Path

import yaml

from db import connection


def make_workspace_tmp_dir() -> Path:
    base = Path(__file__).resolve().parents[2] / "data_cache" / "pytest_tmp"
    base.mkdir(parents=True, exist_ok=True)
    path = base / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    return path


def setup_isolated_db(tmp_dir: Path, monkeypatch):
    db_path = tmp_dir / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


class FakeGateway:
    def __init__(self):
        self.models = {
            "agnes-2.0-flash": {"api_key_env": "AGNES_API_KEY"},
            "glm-4.7-flash": {"api_key_env": "ZHIPU_API_KEY"},
        }
        self.calls = []
        self.fallback_calls = []

    def get_active_model_ids(self):
        return list(self.models.keys())

    def get_task_chain(self, task_id):
        return ["agnes-2.0-flash", "glm-4.7-flash"]

    def call_model(self, model_id, messages, temperature=None, task_id="unknown", **kwargs):
        self.calls.append({
            "model": model_id,
            "task_id": task_id,
            "messages": messages,
            "max_tokens": kwargs.get("max_tokens"),
        })
        return f"{model_id}:{task_id}"

    def chat(self, task_id, messages, temperature=None, **kwargs):
        self.fallback_calls.append({"task_id": task_id, "messages": messages})
        return f"fallback:{task_id}"


def write_runtime_config(tmp_dir: Path, payload):
    config_path = tmp_dir / "llm_routing.yaml"
    config_path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return config_path


def test_task_router_logs_successful_runs(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "max_workers": 2,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    result = router.run_task(
        LLMTask(
            task_type="L2_anomaly_narrative",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "hello"}],
        )
    )

    assert result["status"] == "success"
    assert result["model"] == "agnes-2.0-flash"
    assert result["key_slot"] == "agnes_primary"
    assert result["selection_reason"] == "model_chain"
    assert gateway.calls[0]["task_id"] == "L2_anomaly_narrative"

    conn = connection.get_conn()
    rows = conn.execute("SELECT task_type, domain_id, model, key_slot, status FROM llm_task_run").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["task_type"] == "L2_anomaly_narrative"
    assert rows[0]["domain_id"] == "demo_domain"
    assert rows[0]["status"] == "success"


def test_task_router_falls_back_to_gateway_chat(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.delenv("AGNES_API_KEY", raising=False)

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "api_key_env": "AGNES_API_KEY",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    result = router.run_task(
        LLMTask(
            task_type="L2_anomaly_narrative",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "hello"}],
        )
    )

    assert result["status"] == "success"
    assert result["model"] == "gateway:auto"
    assert result["selection_reason"] == "gateway_fallback"
    assert gateway.calls == []
    assert gateway.fallback_calls[0]["task_id"] == "L2_anomaly_narrative"


def test_task_router_marks_empty_gateway_fallback_as_failed(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    class EmptyFallbackGateway(FakeGateway):
        def chat(self, task_id, messages, temperature=None, **kwargs):
            self.fallback_calls.append({"task_id": task_id, "messages": messages})
            return "   "

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.delenv("AGNES_API_KEY", raising=False)

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "api_key_env": "AGNES_API_KEY",
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = EmptyFallbackGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    result = router.run_task(
        LLMTask(
            task_type="L2_anomaly_narrative",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "hello"}],
        )
    )

    assert result["status"] == "failed"
    assert result["error_category"] == "empty_response"
    assert result["selection_reason"] == "gateway_fallback"
    assert gateway.fallback_calls

    conn = connection.get_conn()
    rows = conn.execute("SELECT status, error_text FROM llm_task_run ORDER BY id ASC").fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0]["status"] == "failed"
    assert "Empty content returned" in rows[0]["error_text"]


def test_task_router_dedupes_identical_batch_payloads(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "max_workers": 2,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    tasks = [
        LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "same"}]),
        LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "same"}]),
    ]
    results = router.run_batch(tasks)

    assert len(results) == 2
    assert results[0]["content"] == results[1]["content"]
    assert len(gateway.calls) == 1


def test_task_router_summary_reports_recent_runs(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs, summarize_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "max_workers": 2,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    router.run_task(
        LLMTask(
            task_type="L2_anomaly_narrative",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "hello"}],
        )
    )

    rows = list_task_runs(limit=10, task_types=["L2_anomaly_narrative"], domain_id="demo_domain", statuses=["success"])
    summary = summarize_task_runs(limit=10, task_types=["L2_anomaly_narrative"], domain_id="demo_domain", statuses=["success"])

    assert len(rows) == 1
    assert rows[0]["task_type"] == "L2_anomaly_narrative"
    assert rows[0]["status"] == "success"
    assert summary["total"] == 1
    assert summary["success"] == 1
    assert summary["failed"] == 0
    assert summary["by_task"][0]["name"] == "L2_anomaly_narrative"
    assert summary["by_slot"][0]["name"] == "agnes_primary"


def test_list_task_runs_can_filter_status(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.delenv("AGNES_API_KEY", raising=False)

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "api_key_env": "AGNES_API_KEY",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    router.run_task(
        LLMTask(
            task_type="L2_anomaly_narrative",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "hello"}],
        )
    )

    success_rows = list_task_runs(limit=10, statuses=["success"])
    failed_rows = list_task_runs(limit=10, statuses=["failed"])

    assert len(success_rows) == 1
    assert failed_rows == []


def test_summarize_task_runs_groups_failure_reasons(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import summarize_task_runs

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L2_anomaly_narrative", "demo_domain", "hash-1", "gateway:auto", "gateway_fallback", "failed", 1200, "Slot agnes_primary acquire timed out"),
    )
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L1_news_nlp", "demo_domain", "hash-2", "agnes-2.0-flash", "agnes_primary", "failed", 300, "env var AGNES_API_KEY not set"),
    )
    conn.commit()
    conn.close()

    summary = summarize_task_runs(limit=10)

    reason_map = {item["name"]: item["total"] for item in summary["by_failure_reason"]}
    assert reason_map["\u8d85\u65f6"] == 1
    assert reason_map["\u51ed\u8bc1\u95ee\u9898"] == 1


def test_list_task_runs_can_filter_failure_reason(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import list_task_runs

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L2_anomaly_narrative", "demo_domain", "hash-1", "gateway:auto", "gateway_fallback", "failed", 1200, "Slot agnes_primary acquire timed out"),
    )
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L1_news_nlp", "demo_domain", "hash-2", "agnes-2.0-flash", "agnes_primary", "failed", 300, "env var AGNES_API_KEY not set"),
    )
    conn.commit()
    conn.close()

    timeout_rows = list_task_runs(limit=10, statuses=["failed"], failure_reasons=["超时"])
    cred_rows = list_task_runs(limit=10, statuses=["failed"], failure_reasons=["凭证问题"])

    assert len(timeout_rows) == 1
    assert timeout_rows[0]["failure_reason"] == "超时"
    assert len(cred_rows) == 1
    assert cred_rows[0]["failure_reason"] == "凭证问题"


def test_task_router_opens_circuit_and_switches_slot(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    class FlakyGateway(FakeGateway):
        def call_model(self, model_id, messages, temperature=None, task_id="unknown", **kwargs):
            self.calls.append({"model": model_id, "task_id": task_id, "messages": messages, "max_tokens": kwargs.get("max_tokens")})
            if model_id == "agnes-2.0-flash":
                raise RuntimeError("rate limit 429")
            return f"{model_id}:{task_id}"

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 1,
            "default_failure_threshold": 1,
            "default_cooldown_sec": 60,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "failure_threshold": 1,
                    "cooldown_sec": 60,
                    "task_types": ["L2_anomaly_narrative"],
                },
                {
                    "slot_id": "glm_backup",
                    "model": "glm-4.7-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                },
            ],
        }
    })
    gateway = FlakyGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    first = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "hello-1"}]))
    second = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "hello-2"}]))
    third = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "hello-3"}]))

    assert first["status"] == "success"
    assert first["model"] == "glm-4.7-flash"
    assert second["status"] == "success"
    assert second["model"] == "glm-4.7-flash"
    assert third["status"] == "success"
    assert third["model"] == "glm-4.7-flash"

    slot_rows = {row["slot_id"]: row for row in router.pool.summarize_slots()}
    assert slot_rows["agnes_primary"]["circuit_state"] == "open"
    assert slot_rows["agnes_primary"]["consecutive_failures"] == 1
    assert slot_rows["agnes_primary"]["cooldown_remaining_sec"] > 0


def test_key_pool_summary_exposes_circuit_fields(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.key_pool import KeyPool

    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_failure_threshold": 4,
            "default_cooldown_sec": 90,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                }
            ],
        }
    })

    pool = KeyPool(gateway=FakeGateway(), config_path=str(config_path))
    slot = pool.slots[0]
    slot.record_failure("rate limit 429")
    rows = pool.summarize_slots()

    assert rows[0]["failure_threshold"] == 4
    assert rows[0]["cooldown_sec"] == 90
    assert rows[0]["consecutive_failures"] == 1
    assert rows[0]["circuit_state"] == "closed"
    assert rows[0]["last_error"] == "rate limit 429"


def test_task_router_reuses_recent_cached_result(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs, summarize_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "cache_enabled": True,
            "cache_ttl_sec": 900,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))
    task = LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "cache-me"}], metadata={"log_prefix": "run-a"})

    first = router.run_task(task)
    second = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "cache-me"}], metadata={"log_prefix": "run-b"}))

    assert first["status"] == "success"
    assert first["cache_hit"] is False
    assert second["status"] == "success"
    assert second["cache_hit"] is True
    assert second["key_slot"] == "router_cache"
    assert second["content"] == first["content"]
    assert len(gateway.calls) == 1

    rows = list_task_runs(limit=10)
    assert rows[0]["cache_hit"] is True
    summary = summarize_task_runs(limit=10)
    assert summary["cache_hits"] == 1
    assert summary["cache_hit_rate"] > 0


def test_task_router_cache_respects_ttl(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "cache_enabled": True,
            "cache_ttl_sec": 1,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))
    task = LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "expire-me"}])

    first = router.run_task(task)
    assert first["cache_hit"] is False

    conn = connection.get_conn()
    conn.execute("UPDATE llm_task_run SET created_at = datetime('now', '-2 minutes') WHERE key_slot != ?", ("router_cache",))
    conn.commit()
    conn.close()

    second = router.run_task(task)
    assert second["cache_hit"] is False
    assert len(gateway.calls) == 2


def test_invalidate_llm_task_cache_marks_matching_success_rows(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.cache_control import invalidate_llm_task_cache

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L2_anomaly_narrative", "demo_domain", "hash-1", "agnes-2.0-flash", "agnes_primary", "success", 100, "cache_store:ok"),
    )
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L5_daily_brief", "other_domain", "hash-2", "agnes-2.0-flash", "agnes_primary", "success", 100, "cache_store:ok"),
    )
    conn.commit()
    conn.close()

    changed = invalidate_llm_task_cache(domain_id="demo_domain")
    assert changed == 1

    conn = connection.get_conn()
    rows = conn.execute("SELECT domain_id, status FROM llm_task_run ORDER BY id ASC").fetchall()
    conn.close()
    assert rows[0]["status"] == "invalidated"
    assert rows[1]["status"] == "success"


def test_router_reconciles_routing_signature_and_invalidates_old_cache(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    payload = {
        "llm_runtime": {
            "default_timeout_sec": 5,
            "retry_count": 0,
            "cache_enabled": True,
            "cache_ttl_sec": 900,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "max_concurrency": 1,
                    "requests_per_minute": 20,
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    }
    config_path = write_runtime_config(tmp_dir, payload)
    gateway = FakeGateway()
    router1 = LLMTaskRouter(gateway=gateway, config_path=str(config_path))
    task = LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "sig-change"}])
    first = router1.run_task(task)
    assert first["cache_hit"] is False

    payload["llm_runtime"]["cache_ttl_sec"] = 901
    config_path.write_text(yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")

    router2 = LLMTaskRouter(gateway=gateway, config_path=str(config_path))
    second = router2.run_task(task)
    assert second["cache_hit"] is False
    assert router2.cache_reconcile["changed"] is True
    assert router2.cache_reconcile["invalidated"] >= 1

    rows = list_task_runs(limit=10)
    statuses = [row["status"] for row in rows]
    assert "invalidated" in statuses


def test_key_pool_prefers_task_specific_slot(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.key_pool import KeyPool

    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")
    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "key_slots": [
                {
                    "slot_id": "glm_batch",
                    "model": "glm-4.7-flash",
                    "priority": 20,
                    "task_types": ["L2_anomaly_narrative"],
                },
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "priority": 50,
                    "task_types": ["L2_anomaly_narrative"],
                },
            ],
            "task_preferences": {
                "L2_anomaly_narrative": {
                    "preferred_slots": ["agnes_primary", "glm_batch"]
                }
            },
        }
    })

    pool = KeyPool(gateway=FakeGateway(), config_path=str(config_path))
    chosen = pool.choose_slot("L2_anomaly_narrative", "demo_domain", ["glm-4.7-flash", "agnes-2.0-flash"])
    assert chosen is not None
    assert chosen.slot_id == "agnes_primary"




def test_task_router_records_preferred_slot_selection_reason(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs, summarize_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "glm_batch",
                    "model": "glm-4.7-flash",
                    "priority": 20,
                    "task_types": ["L2_anomaly_narrative"],
                },
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "priority": 50,
                    "task_types": ["L2_anomaly_narrative"],
                },
            ],
            "task_preferences": {
                "L2_anomaly_narrative": {
                    "preferred_slots": ["agnes_primary", "glm_batch"]
                }
            },
        }
    })
    router = LLMTaskRouter(gateway=FakeGateway(), config_path=str(config_path))

    result = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "preferred-slot"}]))

    assert result["selection_reason"] == "preferred_slot"
    rows = list_task_runs(limit=5)
    assert rows[0]["selection_reason"] == "preferred_slot"
    summary = summarize_task_runs(limit=5)
    selection_map = {item["name"]: item["total"] for item in summary["by_selection_reason"]}
    assert selection_map["preferred_slot"] == 1


def test_task_router_records_domain_override_selection_reason(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "priority": 10,
                    "task_types": ["L5_daily_brief"],
                },
                {
                    "slot_id": "glm_batch",
                    "model": "glm-4.7-flash",
                    "priority": 30,
                    "task_types": ["L5_daily_brief"],
                },
            ],
            "task_preferences": {
                "L5_daily_brief": {
                    "preferred_slots": ["agnes_primary"],
                    "domain_slot_overrides": {
                        "solar_pv": ["glm_batch"]
                    }
                }
            },
        }
    })
    router = LLMTaskRouter(gateway=FakeGateway(), config_path=str(config_path))

    result = router.run_task(LLMTask(task_type="L5_daily_brief", domain_id="solar_pv", messages=[{"role": "user", "content": "domain-override"}]))

    assert result["selection_reason"] == "domain_override"
    rows = list_task_runs(limit=5)
    assert rows[0]["selection_reason"] == "domain_override"


def test_task_router_records_router_cache_selection_reason(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter, list_task_runs, summarize_task_runs

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 0,
            "cache_enabled": True,
            "cache_ttl_sec": 900,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    router = LLMTaskRouter(gateway=FakeGateway(), config_path=str(config_path))
    task = LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "cache-tag"}])

    first = router.run_task(task)
    second = router.run_task(task)

    assert first["selection_reason"] == "model_chain"
    assert second["selection_reason"] == "router_cache"
    rows = list_task_runs(limit=5)
    assert rows[0]["selection_reason"] == "router_cache"
    summary = summarize_task_runs(limit=5)
    selection_map = {item["name"]: item["total"] for item in summary["by_selection_reason"]}
    assert selection_map["router_cache"] == 1

def test_key_pool_prefers_domain_override_slot(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.key_pool import KeyPool

    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")
    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "priority": 10,
                    "task_types": ["L5_daily_brief"],
                },
                {
                    "slot_id": "glm_batch",
                    "model": "glm-4.7-flash",
                    "priority": 30,
                    "task_types": ["L5_daily_brief"],
                },
            ],
            "task_preferences": {
                "L5_daily_brief": {
                    "preferred_slots": ["agnes_primary"],
                    "domain_slot_overrides": {
                        "solar_pv": ["glm_batch"]
                    }
                }
            },
        }
    })

    pool = KeyPool(gateway=FakeGateway(), config_path=str(config_path))
    chosen = pool.choose_slot("L5_daily_brief", "solar_pv", ["agnes-2.0-flash", "glm-4.7-flash"])
    assert chosen is not None
    assert chosen.slot_id == "glm_batch"


def test_task_router_retries_next_slot_when_first_slot_returns_empty(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    class EmptyFirstGateway(FakeGateway):
        def call_model(self, model_id, messages, temperature=None, task_id="unknown", **kwargs):
            self.calls.append({"model": model_id, "task_id": task_id, "messages": messages, "max_tokens": kwargs.get("max_tokens")})
            if model_id == "glm-4.7-flash":
                return ""
            return f"{model_id}:{task_id}"

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")
    monkeypatch.setenv("ZHIPU_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 1,
            "key_slots": [
                {
                    "slot_id": "glm_batch",
                    "model": "glm-4.7-flash",
                    "priority": 10,
                    "task_types": ["L5_governance_digest"],
                },
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "priority": 20,
                    "task_types": ["L5_governance_digest"],
                },
            ],
            "task_preferences": {
                "L5_governance_digest": {
                    "preferred_slots": ["glm_batch", "agnes_primary"]
                }
            },
        }
    })

    router = LLMTaskRouter(gateway=EmptyFirstGateway(), config_path=str(config_path))
    result = router.run_task(
        LLMTask(
            task_type="L5_governance_digest",
            domain_id="demo_domain",
            messages=[{"role": "user", "content": "digest please"}],
        )
    )

    assert result["status"] == "success"
    assert result["model"] == "agnes-2.0-flash"
    assert result["key_slot"] == "agnes_primary"

    conn = connection.get_conn()
    rows = conn.execute(
        "SELECT model, key_slot, status, error_text FROM llm_task_run WHERE task_type='L5_governance_digest' ORDER BY id ASC"
    ).fetchall()
    conn.close()

    assert len(rows) == 2
    assert rows[0]["model"] == "glm-4.7-flash"
    assert rows[0]["status"] == "failed"
    assert "Empty content returned" in rows[0]["error_text"]
    assert rows[1]["model"] == "agnes-2.0-flash"
    assert rows[1]["status"] == "success"


def test_task_router_ignores_empty_cached_payload(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTask, LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 0,
            "cache_enabled": True,
            "cache_ttl_sec": 900,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })
    gateway = FakeGateway()
    router = LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    conn = connection.get_conn()
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            "L2_anomaly_narrative",
            "demo_domain",
            LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "cache-me"}]).payload_hash(),
            "agnes-2.0-flash",
            "agnes_primary",
            "success",
            10,
            "cache_store:",
        ),
    )
    conn.commit()
    conn.close()

    result = router.run_task(LLMTask(task_type="L2_anomaly_narrative", domain_id="demo_domain", messages=[{"role": "user", "content": "cache-me"}]))

    assert result["status"] == "success"
    assert result["cache_hit"] is False
    assert len(gateway.calls) == 1


def test_invalidate_empty_cached_success_rows_marks_empty_payload_runs(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.cache_control import invalidate_empty_cached_success_rows

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L5_governance_digest", "demo_domain", "hash-empty", "glm-4.7-flash", "glm_batch", "success", 10, "cache_store:"),
    )
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L5_governance_digest", "demo_domain", "hash-ok", "agnes-2.0-flash", "agnes_primary", "success", 10, "cache_store:hello"),
    )
    conn.commit()
    conn.close()

    changed = invalidate_empty_cached_success_rows(task_types=["L5_governance_digest"])
    assert changed == 1

    conn = connection.get_conn()
    rows = conn.execute("SELECT payload_hash, status FROM llm_task_run ORDER BY id ASC").fetchall()
    conn.close()
    assert rows[0]["status"] == "invalidated"
    assert rows[1]["status"] == "success"


def test_task_router_initialization_cleans_empty_cached_success_rows(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import LLMTaskRouter

    setup_isolated_db(tmp_dir, monkeypatch).close()
    monkeypatch.setenv("AGNES_API_KEY", "test-key")

    config_path = write_runtime_config(tmp_dir, {
        "llm_runtime": {
            "retry_count": 0,
            "key_slots": [
                {
                    "slot_id": "agnes_primary",
                    "model": "agnes-2.0-flash",
                    "task_types": ["L2_anomaly_narrative"],
                }
            ],
        }
    })

    conn = connection.get_conn()
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L2_anomaly_narrative", "demo_domain", "hash-empty-init", "agnes-2.0-flash", "agnes_primary", "success", 10, "cache_store:"),
    )
    conn.commit()
    conn.close()

    router = LLMTaskRouter(gateway=FakeGateway(), config_path=str(config_path))
    assert router.cache_hygiene["empty_invalidated"] >= 1

    conn = connection.get_conn()
    row = conn.execute("SELECT status FROM llm_task_run WHERE payload_hash='hash-empty-init'").fetchone()
    conn.close()
    assert row["status"] == "invalidated"


def test_summarize_task_runs_groups_empty_response_failures(monkeypatch):
    tmp_dir = make_workspace_tmp_dir()
    from core.llm.task_router import summarize_task_runs

    conn = setup_isolated_db(tmp_dir, monkeypatch)
    conn.execute(
        """INSERT INTO llm_task_run
           (task_type, domain_id, payload_hash, model, key_slot, status, latency_ms, error_text)
           VALUES (?,?,?,?,?,?,?,?)""",
        ("L5_governance_digest", "demo_domain", "hash-empty-resp", "glm-4.7-flash", "glm_batch", "failed", 400, "Empty content returned"),
    )
    conn.commit()
    conn.close()

    summary = summarize_task_runs(limit=10)
    reason_map = {item["name"]: item["total"] for item in summary["by_failure_reason"]}
    assert reason_map["空响应"] == 1



def test_gateway_uses_prefix_override_for_task_chain(tmp_path, monkeypatch):
    from core.llm.llm_gateway import LLMGateway

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    config_path = tmp_path / "llm_routing.yaml"
    config_path.write_text(yaml.safe_dump({
        "available_models": {
            "deepseek-chat": {
                "active": True,
                "api_key_env": "DEEPSEEK_API_KEY",
                "context_window": 131072,
                "supports_reasoning": False,
                "supports_json_mode": True,
                "language_quality": {"zh": 5},
            },
            "deepseek-r1": {
                "active": True,
                "api_key_env": "DEEPSEEK_API_KEY",
                "context_window": 131072,
                "supports_reasoning": True,
                "supports_json_mode": True,
                "language_quality": {"zh": 5},
            },
        },
        "routing": [{
            "rule_id": "r_default",
            "tasks": ["L9"],
            "llm_chain": [{"model": "deepseek-chat", "priority": 1}],
            "overrides": {
                "L9": {
                    "llm_chain": [{"model": "deepseek-r1", "priority": 1}],
                    "temperature": 0.7,
                }
            },
            "temperature": 0.3,
        }],
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")

    gateway = LLMGateway(config_path=str(config_path))

    assert gateway.get_task_chain("L9_earnings_call") == ["deepseek-r1"]
    assert gateway.get_task_temperature("L9_earnings_call") == 0.7
