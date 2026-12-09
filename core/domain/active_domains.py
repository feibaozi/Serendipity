from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


SETTINGS_PATH = Path("config/settings.yaml")


def _load_settings() -> dict[str, Any]:
    if not SETTINGS_PATH.exists():
        return {}
    return yaml.safe_load(SETTINGS_PATH.read_text(encoding="utf-8")) or {}


def _save_settings(data: dict[str, Any]) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def get_active_domains_from_settings() -> list[str]:
    raw = _load_settings()
    return [str(item).strip() for item in raw.get("active_domains", []) if str(item).strip()]


def ensure_domain_active(domain_id: str) -> list[str]:
    domain_id = str(domain_id or "").strip()
    if not domain_id:
        return get_active_domains_from_settings()

    raw = _load_settings()
    active = [str(item).strip() for item in raw.get("active_domains", []) if str(item).strip()]
    if domain_id not in active:
        active.append(domain_id)
        raw["active_domains"] = active
        _save_settings(raw)
    return active


def sync_active_domains(loaded_domains: list[str]) -> list[str]:
    raw = _load_settings()
    existing = [str(item).strip() for item in raw.get("active_domains", []) if str(item).strip()]
    merged = list(dict.fromkeys(existing + [str(item).strip() for item in loaded_domains if str(item).strip()]))
    raw["active_domains"] = merged
    _save_settings(raw)
    return merged
