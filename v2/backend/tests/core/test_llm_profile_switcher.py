"""Core unit tests for DPAPI-encrypted LLM Profile Switcher & Task Routing."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from app.api.text_research import (
    LlmProfileCreateRequest,
    LlmProfileTestRequest,
    LlmTaskRouteUpdateRequest,
    create_llm_profile_endpoint,
    probe_llm_profile_endpoint,
    update_llm_task_routing_endpoint,
)
from app.llm.profile_store import (
    activate_profile,
    clear_profile_store_cache,
    create_profile,
    delete_profile,
    list_profiles_payload,
    resolve_runtime_override,
    set_task_route,
    update_profile,
)
from app.llm.slot_health import get_llm_slot_health

pytestmark = pytest.mark.core


def _fake_request(host: str = "127.0.0.1") -> SimpleNamespace:
    return SimpleNamespace(
        client=SimpleNamespace(host=host),
        url=SimpleNamespace(hostname=host),
        headers={},
    )


def test_dpapi_profile_crud_write_only_secret_and_routing_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store_file = tmp_path / ".secrets" / "llm_profiles.dpapi.json"
    monkeypatch.setenv("SERENDIPITY_LLM_PROFILES_PATH", str(store_file))
    clear_profile_store_cache()

    secret_1 = "sk-test-secret-alpha-987654321"
    secret_2 = "sk-test-secret-beta-123456789"

    p1 = create_profile(
        name="DeepSeek 主力",
        provider="deepseek",
        base_url="https://api.deepseek.com/v1",
        model_name="deepseek-chat",
        api_key=secret_1,
        thinking_enabled=True,
        max_tokens=32768,
        activate=True,
    )
    assert p1["configured"] is True
    assert p1["is_active"] is True
    assert secret_1 not in json.dumps(p1, ensure_ascii=False)
    assert "987654321" not in json.dumps(p1, ensure_ascii=False)

    # On-disk file MUST NOT contain plaintext API key
    raw_disk = store_file.read_text(encoding="utf-8")
    assert secret_1 not in raw_disk
    assert "dpapi:" in raw_disk or "b64:" in raw_disk

    # Second profile for same provider with activate=True deactivates first
    p2 = create_profile(
        name="DeepSeek 备用",
        provider="deepseek",
        base_url="https://api.deepseek.com/v1",
        model_name="deepseek-reasoner",
        api_key=secret_2,
        thinking_enabled=True,
        max_tokens=32768,
        activate=True,
    )
    payload = list_profiles_payload()
    assert secret_1 not in json.dumps(payload, ensure_ascii=False)
    assert secret_2 not in json.dumps(payload, ensure_ascii=False)
    active_ids = [p["profile_id"] for p in payload["profiles"] if p["is_active"]]
    assert active_ids == [p2["profile_id"]]

    # Provider active resolution returns decrypted p2
    ov_prov = resolve_runtime_override(task_id="unmapped_task", provider_hint="deepseek")
    assert ov_prov is not None
    assert ov_prov["profile_id"] == p2["profile_id"]
    assert ov_prov["api_key"] == secret_2
    assert ov_prov["source"] == "ui_active_profile"

    # Explicit task route overrides active provider profile
    set_task_route("L0a_domain_wizard", profile_id=p1["profile_id"])
    ov_task = resolve_runtime_override(task_id="L0a_domain_wizard", provider_hint="deepseek")
    assert ov_task is not None
    assert ov_task["profile_id"] == p1["profile_id"]
    assert ov_task["api_key"] == secret_1
    assert ov_task["source"] == "ui_task_route"

    # Updating metadata with empty api_key preserves existing encrypted key
    update_profile(p1["profile_id"], name="DeepSeek 主力改名", api_key="")
    ov_after = resolve_runtime_override(task_id="L0a_domain_wizard", provider_hint="deepseek")
    assert ov_after is not None
    assert ov_after["api_key"] == secret_1
    assert ov_after["profile_name"] == "DeepSeek 主力改名"

    # Slot health reflects UI binding without ever leaking secrets
    health = get_llm_slot_health(None)
    health_dump = json.dumps(health, ensure_ascii=False)
    assert secret_1 not in health_dump
    assert secret_2 not in health_dump
    wizard_row = next(r for r in health["task_routing_summary"] if r["task_id"] == "L0a_domain_wizard")
    assert wizard_row["bound_profile_id"] == p1["profile_id"]
    assert wizard_row["active_profile_source"] == "ui_task_route"

    # Re-activating p1 and deleting both falls back cleanly to None (.env fallback)
    activate_profile(p1["profile_id"])
    delete_profile(p1["profile_id"])
    delete_profile(p2["profile_id"])
    assert resolve_runtime_override(task_id="L0a_domain_wizard", provider_hint="deepseek") is None


def test_llm_profile_endpoints_enforce_loopback_and_confirm_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store_file = tmp_path / ".secrets" / "llm_profiles.dpapi.json"
    monkeypatch.setenv("SERENDIPITY_LLM_PROFILES_PATH", str(store_file))
    clear_profile_store_cache()

    req_remote = _fake_request("192.168.1.99")
    with pytest.raises(HTTPException) as exc_remote:
        create_llm_profile_endpoint(
            LlmProfileCreateRequest(
                name="Remote Blocked",
                provider="deepseek",
                base_url="https://api.deepseek.com/v1",
                model_name="deepseek-chat",
                api_key="sk-remote-blocked",
            ),
            req_remote,  # type: ignore[arg-type]
        )
    assert exc_remote.value.status_code == 403

    req_local = _fake_request("127.0.0.1")
    created = create_llm_profile_endpoint(
        LlmProfileCreateRequest(
            name="Local Qwen",
            provider="qwen",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model_name="qwen-plus",
            api_key="sk-local-qwen-test",
        ),
        req_local,  # type: ignore[arg-type]
    )
    assert created["ok"] is True
    pid = created["profile"]["profile_id"]

    # Ping without confirm_paid_llm=true MUST return 403
    with pytest.raises(HTTPException) as exc_gate:
        probe_llm_profile_endpoint(pid, LlmProfileTestRequest(confirm_paid_llm=False), req_local)  # type: ignore[arg-type]
    assert exc_gate.value.status_code == 403

    # Task routing update via endpoint works on loopback
    routed = update_llm_task_routing_endpoint(
        "text_research_ask",
        LlmTaskRouteUpdateRequest(profile_id=pid),
        req_local,  # type: ignore[arg-type]
    )
    assert routed["ok"] is True
    assert routed["route"]["profile_id"] == pid
