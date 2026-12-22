"""Local encrypted LLM Provider Profile & Task Routing Store (CC-Switch style).

SECURITY RED LINES:
- Stored OUTSIDE Git, OUTSIDE serendipity_app.sqlite, and OUTSIDE personal_backup.py:
  default path is `<app_db_dir>/.secrets/llm_profiles.dpapi.json` (overridable via
  `SERENDIPITY_LLM_PROFILES_PATH` for isolated tests).
- On Windows, API keys are encrypted at rest via native DPAPI (CryptProtectData,
  current-user scope, zero third-party deps).
- Write-Only Secret contract: NO list/get/test/health response ever returns plaintext
  API keys, prefixes, suffixes, or ciphertexts — only `configured: bool` and metadata.
- Priority: Active UI Profile (task route > active provider profile) > `.env` fallback.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from threading import Lock
import time
from typing import Any
import uuid


PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "provider": "deepseek",
        "label": "DeepSeek 官方",
        "default_base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "default_thinking": True,
        "default_max_tokens": 32768,
    },
    "qwen": {
        "provider": "qwen",
        "label": "阿里百炼 Qwen",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "default_thinking": False,
        "default_max_tokens": 8192,
    },
    "volcengine_ark": {
        "provider": "volcengine_ark",
        "label": "火山方舟 Ark",
        "default_base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "deepseek-v3",
        "default_thinking": False,
        "default_max_tokens": 16384,
    },
    "zhipu": {
        "provider": "zhipu",
        "label": "智谱 GLM",
        "default_base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4.7-flash",
        "default_thinking": False,
        "default_max_tokens": 8192,
    },
    "custom": {
        "provider": "custom",
        "label": "自定义 OpenAI 兼容",
        "default_base_url": "",
        "default_model": "",
        "default_thinking": False,
        "default_max_tokens": 16384,
    },
}

ALLOWED_PROVIDERS = frozenset(PROVIDER_PRESETS.keys())

_store_lock = Lock()
_cache_path: str = ""
_cache_mtime_ns: int = -1
_cache_data: dict[str, Any] | None = None


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_protect(plaintext: str) -> str:
    raw = plaintext.encode("utf-8")
    if not raw:
        return ""
    if sys.platform == "win32":
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x1
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "SerendipityLLMProfile",
            None,
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise RuntimeError("Windows DPAPI CryptProtectData failed")
        try:
            encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    return "b64:" + base64.b64encode(raw).decode("ascii")


def _dpapi_unprotect(stored: str) -> str:
    text = str(stored or "").strip()
    if not text:
        return ""
    if text.startswith("dpapi:"):
        if sys.platform != "win32":
            raise RuntimeError("Cannot decrypt Windows DPAPI secret on non-Windows platform")
        encrypted = base64.b64decode(text[len("dpapi:"):].encode("ascii"))
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(encrypted, len(encrypted))
        in_blob = _DATA_BLOB(len(encrypted), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise RuntimeError("Windows DPAPI CryptUnprotectData failed")
        try:
            decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return decrypted.decode("utf-8")
        finally:
            kernel32.LocalFree(out_blob.pbData)
    if text.startswith("b64:"):
        return base64.b64decode(text[len("b64:"):].encode("ascii")).decode("utf-8")
    return ""


def get_profile_store_path() -> Path:
    explicit = (os.environ.get("SERENDIPITY_LLM_PROFILES_PATH") or "").strip()
    if explicit:
        return Path(explicit)
    app_db = (
        os.environ.get("SERENDIPITY_APP_DB")
        or os.environ.get("SERENDIPITY_V2_DB_PATH")
        or ""
    ).strip()
    if app_db:
        return Path(app_db).resolve().parent / ".secrets" / "llm_profiles.dpapi.json"
    default_dir = Path(r"D:\数据\SerendipityDATAbase")
    if default_dir.exists():
        return default_dir / ".secrets" / "llm_profiles.dpapi.json"
    return Path(__file__).resolve().parents[4] / "data" / ".secrets" / "llm_profiles.dpapi.json"


def _empty_store() -> dict[str, Any]:
    return {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "profiles": [],
        "task_routes": {},
    }


def _read_store_unlocked() -> dict[str, Any]:
    global _cache_path, _cache_mtime_ns, _cache_data
    path = get_profile_store_path()
    path_str = str(path)
    if not path.exists():
        _cache_path = path_str
        _cache_mtime_ns = -1
        _cache_data = _empty_store()
        return json.loads(json.dumps(_cache_data))
    stat = path.stat()
    if _cache_data is not None and _cache_path == path_str and _cache_mtime_ns == stat.st_mtime_ns:
        return json.loads(json.dumps(_cache_data))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raw = _empty_store()
        raw.setdefault("version", 1)
        raw.setdefault("profiles", [])
        raw.setdefault("task_routes", {})
    except Exception:
        raw = _empty_store()
    _cache_path = path_str
    _cache_mtime_ns = stat.st_mtime_ns
    _cache_data = raw
    return json.loads(json.dumps(raw))


def _write_store_unlocked(data: dict[str, Any]) -> None:
    global _cache_path, _cache_mtime_ns, _cache_data
    path = get_profile_store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)
    _cache_path = str(path)
    _cache_mtime_ns = path.stat().st_mtime_ns
    _cache_data = json.loads(json.dumps(data))


def clear_profile_store_cache() -> None:
    global _cache_path, _cache_mtime_ns, _cache_data
    with _store_lock:
        _cache_path = ""
        _cache_mtime_ns = -1
        _cache_data = None


def _sanitize_profile(p: dict[str, Any]) -> dict[str, Any]:
    enc = str(p.get("api_key_encrypted") or "").strip()
    encryption_mode = "dpapi" if enc.startswith("dpapi:") else ("b64" if enc.startswith("b64:") else "none")
    return {
        "profile_id": str(p.get("profile_id") or ""),
        "name": str(p.get("name") or ""),
        "provider": str(p.get("provider") or "custom"),
        "base_url": str(p.get("base_url") or ""),
        "model_name": str(p.get("model_name") or ""),
        "configured": bool(enc),
        "encryption": encryption_mode,
        "thinking_enabled": bool(p.get("thinking_enabled", False)),
        "max_tokens": int(p.get("max_tokens") or 16384),
        "is_active": bool(p.get("is_active", False)),
        "notes": str(p.get("notes") or ""),
        "created_at": str(p.get("created_at") or ""),
        "updated_at": str(p.get("updated_at") or ""),
    }


def list_profiles_payload() -> dict[str, Any]:
    with _store_lock:
        store = _read_store_unlocked()
    profiles = [_sanitize_profile(p) for p in store.get("profiles") or []]
    task_routes = dict(store.get("task_routes") or {})
    return {
        "store_mode": "dpapi_local_encrypted" if sys.platform == "win32" else "local_encoded",
        "fallback_mode": "env_readonly_fallback",
        "updated_at": str(store.get("updated_at") or ""),
        "presets": list(PROVIDER_PRESETS.values()),
        "profiles": profiles,
        "task_routes": task_routes,
        "security_note": "密钥经本机 DPAPI 加密独立存储于 .secrets/，不入 Git、不入业务库、不进个人资产冷备；所有接口永不回显明文密钥。",
    }


def _validate_provider(provider: str) -> str:
    norm = str(provider or "").strip().lower()
    if norm not in ALLOWED_PROVIDERS:
        raise ValueError(f"unsupported_provider:{norm}")
    return norm


def _validate_base_url(base_url: str) -> str:
    url = str(base_url or "").strip().rstrip("/")
    if not url or not (url.startswith("https://") or url.startswith("http://")):
        raise ValueError("base_url must start with http:// or https://")
    return url


def create_profile(
    *,
    name: str,
    provider: str,
    base_url: str,
    model_name: str,
    api_key: str,
    thinking_enabled: bool = False,
    max_tokens: int = 16384,
    activate: bool = True,
    notes: str = "",
) -> dict[str, Any]:
    prov = _validate_provider(provider)
    clean_name = str(name or "").strip()[:80]
    if not clean_name:
        raise ValueError("profile name is required")
    clean_url = _validate_base_url(base_url)
    clean_model = str(model_name or "").strip()[:120]
    if not clean_model:
        raise ValueError("model_name is required")
    clean_key = str(api_key or "").strip()
    if not clean_key:
        raise ValueError("api_key is required when creating a profile")
    clamped_tokens = max(256, min(int(max_tokens or 16384), 131072))
    now_iso = datetime.now(timezone.utc).isoformat()
    profile_id = f"prof_{uuid.uuid4().hex[:10]}"

    new_item = {
        "profile_id": profile_id,
        "name": clean_name,
        "provider": prov,
        "base_url": clean_url,
        "model_name": clean_model,
        "api_key_encrypted": _dpapi_protect(clean_key),
        "thinking_enabled": bool(thinking_enabled),
        "max_tokens": clamped_tokens,
        "is_active": bool(activate),
        "notes": str(notes or "").strip()[:240],
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    with _store_lock:
        store = _read_store_unlocked()
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        if activate:
            for item in profiles:
                if item.get("provider") == prov:
                    item["is_active"] = False
        profiles.append(new_item)
        store["profiles"] = profiles
        _write_store_unlocked(store)
    return _sanitize_profile(new_item)


def update_profile(
    profile_id: str,
    *,
    name: str | None = None,
    provider: str | None = None,
    base_url: str | None = None,
    model_name: str | None = None,
    api_key: str | None = None,
    thinking_enabled: bool | None = None,
    max_tokens: int | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    with _store_lock:
        store = _read_store_unlocked()
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        target = next((p for p in profiles if p.get("profile_id") == profile_id), None)
        if target is None:
            raise KeyError(f"profile_not_found:{profile_id}")
        if name is not None:
            clean_name = str(name).strip()[:80]
            if not clean_name:
                raise ValueError("profile name cannot be empty")
            target["name"] = clean_name
        if provider is not None:
            target["provider"] = _validate_provider(provider)
        if base_url is not None:
            target["base_url"] = _validate_base_url(base_url)
        if model_name is not None:
            clean_model = str(model_name).strip()[:120]
            if not clean_model:
                raise ValueError("model_name cannot be empty")
            target["model_name"] = clean_model
        if api_key is not None and str(api_key).strip():
            target["api_key_encrypted"] = _dpapi_protect(str(api_key).strip())
        if thinking_enabled is not None:
            target["thinking_enabled"] = bool(thinking_enabled)
        if max_tokens is not None:
            target["max_tokens"] = max(256, min(int(max_tokens), 131072))
        if notes is not None:
            target["notes"] = str(notes).strip()[:240]
        target["updated_at"] = datetime.now(timezone.utc).isoformat()
        store["profiles"] = profiles
        _write_store_unlocked(store)
        return _sanitize_profile(target)


def activate_profile(profile_id: str) -> dict[str, Any]:
    with _store_lock:
        store = _read_store_unlocked()
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        target = next((p for p in profiles if p.get("profile_id") == profile_id), None)
        if target is None:
            raise KeyError(f"profile_not_found:{profile_id}")
        prov = target.get("provider")
        now_iso = datetime.now(timezone.utc).isoformat()
        for item in profiles:
            if item.get("provider") == prov:
                item["is_active"] = item.get("profile_id") == profile_id
        target["updated_at"] = now_iso
        store["profiles"] = profiles
        _write_store_unlocked(store)
        return _sanitize_profile(target)


def delete_profile(profile_id: str) -> dict[str, Any]:
    with _store_lock:
        store = _read_store_unlocked()
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        before = len(profiles)
        profiles = [p for p in profiles if p.get("profile_id") != profile_id]
        if len(profiles) == before:
            raise KeyError(f"profile_not_found:{profile_id}")
        task_routes: dict[str, Any] = dict(store.get("task_routes") or {})
        cleaned_routes = {
            tid: route
            for tid, route in task_routes.items()
            if not (isinstance(route, dict) and route.get("profile_id") == profile_id)
        }
        store["profiles"] = profiles
        store["task_routes"] = cleaned_routes
        _write_store_unlocked(store)
        return {"deleted": True, "profile_id": profile_id}


def set_task_route(
    task_id: str,
    *,
    profile_id: str | None = None,
    fallback_enabled: bool = False,
    max_tokens_override: int | None = None,
    thinking_override: bool | None = None,
) -> dict[str, Any]:
    clean_task = str(task_id or "").strip()[:80]
    if not clean_task:
        raise ValueError("task_id is required")
    with _store_lock:
        store = _read_store_unlocked()
        task_routes: dict[str, Any] = dict(store.get("task_routes") or {})
        clean_profile_id = str(profile_id or "").strip()
        if not clean_profile_id:
            task_routes.pop(clean_task, None)
            store["task_routes"] = task_routes
            _write_store_unlocked(store)
            return {"task_id": clean_task, "profile_id": None, "mode": "default_env_yaml"}
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        target = next((p for p in profiles if p.get("profile_id") == clean_profile_id), None)
        if target is None:
            raise KeyError(f"profile_not_found:{clean_profile_id}")
        route_entry = {
            "profile_id": clean_profile_id,
            "fallback_enabled": bool(fallback_enabled),
            "max_tokens_override": (
                max(256, min(int(max_tokens_override), 131072))
                if max_tokens_override is not None
                else None
            ),
            "thinking_override": bool(thinking_override) if thinking_override is not None else None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        task_routes[clean_task] = route_entry
        store["task_routes"] = task_routes
        _write_store_unlocked(store)
        return {"task_id": clean_task, **route_entry, "profile_name": target.get("name")}


def resolve_runtime_override(
    task_id: str | None = None,
    provider_hint: str | None = None,
) -> dict[str, Any] | None:
    """Resolve active UI profile credentials for a task or provider (decrypted in-memory only).

    Returns None if no matching UI profile is active/bound, letting callers fall back to `.env`.
    """
    with _store_lock:
        store = _read_store_unlocked()
    profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
    if not profiles:
        return None
    by_id = {str(p.get("profile_id") or ""): p for p in profiles}
    task_routes = store.get("task_routes") or {}

    chosen: dict[str, Any] | None = None
    route_cfg: dict[str, Any] = {}
    if task_id and isinstance(task_routes, dict):
        # Match exact task_id or mapped task family
        route_entry = task_routes.get(task_id)
        if isinstance(route_entry, dict) and route_entry.get("profile_id") in by_id:
            chosen = by_id[str(route_entry["profile_id"])]
            route_cfg = route_entry

    if chosen is None and provider_hint:
        norm_prov = str(provider_hint).strip().lower()
        chosen = next(
            (p for p in profiles if str(p.get("provider") or "").lower() == norm_prov and p.get("is_active")),
            None,
        )

    if chosen is None:
        return None
    enc = str(chosen.get("api_key_encrypted") or "").strip()
    if not enc:
        return None
    api_key = _dpapi_unprotect(enc)
    if not api_key:
        return None

    thinking = (
        route_cfg["thinking_override"]
        if route_cfg.get("thinking_override") is not None
        else bool(chosen.get("thinking_enabled", False))
    )
    max_tokens = (
        int(route_cfg["max_tokens_override"])
        if route_cfg.get("max_tokens_override") is not None
        else int(chosen.get("max_tokens") or 16384)
    )
    return {
        "profile_id": str(chosen.get("profile_id") or ""),
        "profile_name": str(chosen.get("name") or ""),
        "provider": str(chosen.get("provider") or "custom"),
        "base_url": str(chosen.get("base_url") or ""),
        "model_name": str(chosen.get("model_name") or ""),
        "api_key": api_key,
        "thinking_enabled": bool(thinking),
        "max_tokens": max_tokens,
        "source": "ui_task_route" if route_cfg else "ui_active_profile",
    }


def test_profile_connection(profile_id: str) -> dict[str, Any]:
    """Run a minimal connectivity probe against a saved UI profile (requires caller confirm_paid_llm)."""
    from openai import OpenAI
    from app.llm.slot_health import record_runtime_slot_status

    with _store_lock:
        store = _read_store_unlocked()
    profiles = list(store.get("profiles") or [])
    target = next((p for p in profiles if p.get("profile_id") == profile_id), None)
    if target is None:
        raise KeyError(f"profile_not_found:{profile_id}")
    enc = str(target.get("api_key_encrypted") or "").strip()
    if not enc:
        raise ValueError("profile has no api_key configured")
    api_key = _dpapi_unprotect(enc)
    provider = str(target.get("provider") or "custom")
    base_url = str(target.get("base_url") or "")
    model_name = str(target.get("model_name") or "")

    started = time.monotonic()
    try:
        with OpenAI(base_url=base_url, api_key=api_key, timeout=18.0, max_retries=0) as client:
            resp = client.chat.completions.create(
                model=model_name,
                messages=[{"role": "user", "content": "Reply with OK."}],
                max_tokens=16,
                temperature=0,
            )
        latency_ms = int((time.monotonic() - started) * 1000)
        record_runtime_slot_status(provider, 1, "healthy")
        return {
            "ok": True,
            "profile_id": profile_id,
            "provider": provider,
            "model_name": getattr(resp, "model", None) or model_name,
            "health_status": "healthy",
            "http_status": 200,
            "latency_ms": latency_ms,
            "message": "连通性探测通过",
        }
    except Exception as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        status_code = getattr(exc, "status_code", None)
        text = str(exc or "").lower()
        if status_code == 402 or "402" in text or "insufficient" in text or "balance" in text:
            health = "quota_exhausted_402"
        elif status_code in {401, 403} or "401" in text or "403" in text or "unauthorized" in text:
            health = "auth_forbidden_403"
        elif status_code == 429 or "429" in text or "rate limit" in text:
            health = "rate_limited_429"
        else:
            health = "error"
        record_runtime_slot_status(provider, 1, health)
        return {
            "ok": False,
            "profile_id": profile_id,
            "provider": provider,
            "model_name": model_name,
            "health_status": health,
            "http_status": status_code,
            "latency_ms": latency_ms,
            "message": f"连通性探测失败 ({health})",
        }
