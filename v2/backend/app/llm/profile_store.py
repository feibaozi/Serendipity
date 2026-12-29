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
        "default_context_window": 65536,
    },
    "qwen": {
        "provider": "qwen",
        "label": "阿里百炼 Qwen",
        "default_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "default_thinking": False,
        "default_max_tokens": 8192,
        "default_context_window": 131072,
    },
    "volcengine_ark": {
        "provider": "volcengine_ark",
        "label": "火山方舟 Ark",
        "default_base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "deepseek-v3",
        "default_thinking": False,
        "default_max_tokens": 16384,
        "default_context_window": 65536,
    },
    "zhipu": {
        "provider": "zhipu",
        "label": "智谱 GLM",
        "default_base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4.7-flash",
        "default_thinking": False,
        "default_max_tokens": 8192,
        "default_context_window": 131072,
    },
    "custom": {
        "provider": "custom",
        "label": "自定义 OpenAI 兼容",
        "default_base_url": "",
        "default_model": "",
        "default_thinking": False,
        "default_max_tokens": 16384,
        "default_context_window": 65536,
    },
}

DEFAULT_CONTEXT_WINDOW_FALLBACK = 65536
MIN_CONTEXT_WINDOW = 4096
MAX_CONTEXT_WINDOW = 2_000_000


def _default_context_window_for_provider(provider: str) -> int:
    preset = PROVIDER_PRESETS.get(str(provider or "").strip().lower())
    if preset and preset.get("default_context_window"):
        return int(preset["default_context_window"])
    return DEFAULT_CONTEXT_WINDOW_FALLBACK


def _clamp_context_window(value: int | None, provider: str) -> int:
    raw = int(value) if value is not None else _default_context_window_for_provider(provider)
    return max(MIN_CONTEXT_WINDOW, min(MAX_CONTEXT_WINDOW, raw))

ALLOWED_PROVIDERS = frozenset(PROVIDER_PRESETS.keys())

RECOMMENDED_NODE_HINTS: dict[str, dict[str, str]] = {
    "source": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 16384",
        "reason": "高频新闻原文结构化事实抽取（禁止外推），关闭思考更快更稳且不易发散。",
    },
    "screening": {
        "model": "DeepSeek Flash / Typesafe JEV",
        "mode": "Thinking 关 · max_tokens ≥ 4096",
        "reason": "高频批量判别（include/exclude），关闭思考可显著提升吞吐并降低单篇成本。",
    },
    "navigation": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "文章与图谱对象轻导航需要准确因果传导推理，适合开启思考模式。",
    },
    "eligibility": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关或低推理 · max_tokens ≥ 4096",
        "reason": "宏观新闻资格准入初筛，结构简洁、响应优先。",
    },
    "shared": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "宏观共享影响机制解释与条件限制生成，深度推理质量更稳健。",
    },
    "research": {
        "model": "阿里百炼 Qwen / DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "用户按需多轮精读追问，关闭思考响应快、性价比高。",
    },
    "L0a_domain_wizard": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 32768",
        "reason": "领域边界讨论与标准产业链 JSON 生成，需较大 max_tokens 防止思考链截断正文。",
    },
    "object_identity_resolve_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "全局标准对象同名异物消歧，要求高准确度判断。",
    },
    "object_profile_extract_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 16384",
        "reason": "忠实于给定资料原文的结构化画像抽取（单领域 60+ 次），关闭思考配合 16 并发提速 5 倍且不易过度脑补。",
    },
    "card": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "由母画像压缩生成对象简卡，结构固定、关闭思考配合 16 并发极速完成。",
    },
    "object_relation_proposal_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 16384",
        "reason": "高频批量对象对产业链关系判边（单领域 150+ 批），关闭思考配合 16 并发可将耗时从 1 小时压至 1–2 分钟，且有严格证据引用校验兜底。",
    },
    "object_edge_role_classify_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 关 · max_tokens ≥ 16384",
        "reason": "rev=4 固定枚举三字段（role_type/polarity/lag）批量补标，关闭思考配合 16 并发吞吐提升 4–5 倍且质量稳健。",
    },
    "L0b_preview_chat": {
        "model": "DeepSeek Flash / Qwen",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "题材预览交互问答，侧重低延迟流式体验。",
    },
    "L5_research_event_report": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "研究事件阶段复盘与归因报告，适合开启思考整理多维证据。",
    },
    "L5_daily_brief_comment": {
        "model": "DeepSeek Flash / Qwen",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "盘后每日简报点评，篇幅精炼、快速输出即可。",
    },
    "research_synthesis_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "跨样本综合研究归纳，需要较强推理整合能力。",
    },
    "impact_mechanism_v1": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 16384",
        "reason": "产业影响机制链路拆解，推荐开启思考。",
    },
    "knowledge_patch_v1": {
        "model": "DeepSeek Flash / Qwen",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "知识摘要变更集提案，结构化整理为主。",
    },
    "L1_exception_evidence_review": {
        "model": "DeepSeek Flash / Qwen",
        "mode": "Thinking 关 · max_tokens ≥ 8192",
        "reason": "个股财务/数据源异常证据复核，轻量快速判断。",
    },
    "L0b_v2_data_source_audit_smoke": {
        "model": "DeepSeek Flash / Qwen",
        "mode": "Thinking 关 · max_tokens ≥ 2048",
        "reason": "模型 JSON 连通性冒烟探针，最小成本快速验证。",
    },
    "quant_copilot": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 32768",
        "reason": "量化工作坊 AI 副驾四件套（Paper-to-Factor / 投委会诊断 / Alpha-Evolve / BL 草案）。",
    },
    "single_agent_lab": {
        "model": "DeepSeek Flash",
        "mode": "Thinking 开 · max_tokens ≥ 32768",
        "reason": "单 Agent 量化研究实验室规划与代码生成，开启思考显著降低计划返工率。",
    },
}


def build_extra_body_for_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Build provider-appropriate thinking extra_body from a resolved UI profile."""
    provider = str(profile.get("provider") or "").lower()
    thinking = bool(profile.get("thinking_enabled", False))
    if provider == "qwen":
        return {"enable_thinking": thinking}
    if provider == "deepseek":
        return {"thinking": {"type": "enabled" if thinking else "disabled"}}
    return {"thinking": {"type": "enabled"}} if thinking else {}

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
    prov = str(p.get("provider") or "custom")
    return {
        "profile_id": str(p.get("profile_id") or ""),
        "name": str(p.get("name") or ""),
        "provider": prov,
        "base_url": str(p.get("base_url") or ""),
        "model_name": str(p.get("model_name") or ""),
        "configured": bool(enc),
        "encryption": encryption_mode,
        "thinking_enabled": bool(p.get("thinking_enabled", False)),
        "max_tokens": int(p.get("max_tokens") or 16384),
        "context_window": _clamp_context_window(p.get("context_window"), prov),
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
        "recommended_hints": RECOMMENDED_NODE_HINTS,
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
    context_window: int | None = None,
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
    clamped_tokens = max(1, int(max_tokens or 16384))
    clamped_ctx = _clamp_context_window(context_window, prov)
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
        "context_window": clamped_ctx,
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
    context_window: int | None = None,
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
            target["max_tokens"] = max(1, int(max_tokens))
        if context_window is not None:
            target["context_window"] = _clamp_context_window(
                context_window, str(target.get("provider") or "custom")
            )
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
        cleaned_routes: dict[str, Any] = {}
        for tid, route in task_routes.items():
            if not isinstance(route, dict):
                continue
            if route.get("profile_id") == profile_id:
                continue
            updated_route = dict(route)
            if updated_route.get("backup_profile_id") == profile_id:
                updated_route["backup_profile_id"] = None
            cleaned_routes[tid] = updated_route
        store["profiles"] = profiles
        store["task_routes"] = cleaned_routes
        _write_store_unlocked(store)
        return {"deleted": True, "profile_id": profile_id}


def set_task_route(
    task_id: str,
    *,
    profile_id: str | None = None,
    backup_profile_id: str | None = None,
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
        clean_backup_id = str(backup_profile_id or "").strip()
        if not clean_profile_id and not clean_backup_id:
            task_routes.pop(clean_task, None)
            store["task_routes"] = task_routes
            _write_store_unlocked(store)
            return {"task_id": clean_task, "profile_id": None, "backup_profile_id": None, "mode": "default_env_yaml"}
        profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
        by_id = {str(p.get("profile_id") or ""): p for p in profiles}
        target = by_id.get(clean_profile_id) if clean_profile_id else None
        if clean_profile_id and target is None:
            raise KeyError(f"profile_not_found:{clean_profile_id}")
        if clean_backup_id and clean_backup_id not in by_id:
            raise KeyError(f"backup_profile_not_found:{clean_backup_id}")
        if clean_backup_id and clean_backup_id == clean_profile_id:
            clean_backup_id = ""
        route_entry = {
            "profile_id": clean_profile_id or None,
            "backup_profile_id": clean_backup_id or None,
            "fallback_enabled": bool(clean_backup_id) or bool(fallback_enabled),
            "max_tokens_override": (
                max(1, int(max_tokens_override))
                if max_tokens_override is not None
                else None
            ),
            "thinking_override": bool(thinking_override) if thinking_override is not None else None,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        task_routes[clean_task] = route_entry
        store["task_routes"] = task_routes
        _write_store_unlocked(store)
        return {
            "task_id": clean_task,
            **route_entry,
            "profile_name": target.get("name") if target else None,
            "backup_profile_name": by_id[clean_backup_id].get("name") if clean_backup_id else None,
        }


def _decrypt_profile_entry(
    chosen: dict[str, Any],
    *,
    source: str,
    route_cfg: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    enc = str(chosen.get("api_key_encrypted") or "").strip()
    if not enc:
        return None
    api_key = _dpapi_unprotect(enc)
    if not api_key:
        return None
    cfg = route_cfg or {}
    thinking = (
        cfg["thinking_override"]
        if cfg.get("thinking_override") is not None
        else bool(chosen.get("thinking_enabled", False))
    )
    max_tokens = (
        int(cfg["max_tokens_override"])
        if cfg.get("max_tokens_override") is not None
        else int(chosen.get("max_tokens") or 16384)
    )
    prov = str(chosen.get("provider") or "custom")
    return {
        "profile_id": str(chosen.get("profile_id") or ""),
        "profile_name": str(chosen.get("name") or ""),
        "provider": prov,
        "base_url": str(chosen.get("base_url") or ""),
        "model_name": str(chosen.get("model_name") or ""),
        "api_key": api_key,
        "thinking_enabled": bool(thinking),
        "max_tokens": max_tokens,
        "context_window": _clamp_context_window(chosen.get("context_window"), prov),
        "source": source,
    }


def resolve_runtime_candidates(
    task_id: str | None = None,
    provider_hint: str | None = None,
) -> list[dict[str, Any]]:
    """Return ordered list [primary, optional_backup] of decrypted UI profiles for a task/provider.

    Returns [] when no UI profile is configured/active so callers fall back to `.env`.
    Backup profile is ONLY included when explicitly configured on `task_routes[task_id]`.
    """
    with _store_lock:
        store = _read_store_unlocked()
    profiles: list[dict[str, Any]] = list(store.get("profiles") or [])
    if not profiles:
        return []
    by_id = {str(p.get("profile_id") or ""): p for p in profiles}
    task_routes = store.get("task_routes") or {}

    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    route_entry = task_routes.get(task_id) if (task_id and isinstance(task_routes, dict)) else None

    if isinstance(route_entry, dict):
        primary_id = str(route_entry.get("profile_id") or "")
        if primary_id and primary_id in by_id:
            dec = _decrypt_profile_entry(by_id[primary_id], source="ui_task_route", route_cfg=route_entry)
            if dec:
                candidates.append(dec)
                seen_ids.add(primary_id)

    if not candidates and provider_hint:
        norm_prov = str(provider_hint).strip().lower()
        active_prov = next(
            (p for p in profiles if str(p.get("provider") or "").lower() == norm_prov and p.get("is_active")),
            None,
        )
        if active_prov is not None:
            dec = _decrypt_profile_entry(active_prov, source="ui_active_profile")
            if dec:
                candidates.append(dec)
                seen_ids.add(dec["profile_id"])

    if isinstance(route_entry, dict):
        backup_id = str(route_entry.get("backup_profile_id") or "")
        if backup_id and backup_id not in seen_ids and backup_id in by_id:
            dec_b = _decrypt_profile_entry(by_id[backup_id], source="ui_task_backup", route_cfg=route_entry)
            if dec_b:
                candidates.append(dec_b)

    return candidates


def resolve_runtime_override(
    task_id: str | None = None,
    provider_hint: str | None = None,
) -> dict[str, Any] | None:
    """Return the primary decrypted UI profile (or None for `.env` fallback)."""
    candidates = resolve_runtime_candidates(task_id=task_id, provider_hint=provider_hint)
    return candidates[0] if candidates else None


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
