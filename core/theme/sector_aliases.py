"""Theme-to-sector alias mapping helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


DEFAULT_ALIAS_PATH = Path("config/theme_sector_aliases.yaml")


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def load_theme_sector_alias_records(path: str | Path = DEFAULT_ALIAS_PATH) -> list[dict[str, Any]]:
    config_path = Path(path)
    if not config_path.exists():
        return []
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    aliases = raw.get("aliases") if isinstance(raw, dict) else []
    if not isinstance(aliases, list):
        return []
    records: list[dict[str, Any]] = []
    for item in aliases:
        if not isinstance(item, dict):
            continue
        domain_id = _normalize_text(item.get("domain_id"))
        theme_name = _normalize_text(item.get("theme_name"))
        raw_aliases = item.get("sector_aliases") or []
        if isinstance(raw_aliases, str):
            raw_aliases = [raw_aliases]
        sector_aliases = [_normalize_text(alias) for alias in raw_aliases if _normalize_text(alias)]
        if not domain_id or not theme_name or not sector_aliases:
            continue
        records.append({
            "domain_id": domain_id,
            "theme_name": theme_name,
            "sector_aliases": sector_aliases,
            "confidence": float(item.get("confidence") or 0),
            "source": _normalize_text(item.get("source")) or "manual",
        })
    return records


def load_theme_sector_alias_map(path: str | Path = DEFAULT_ALIAS_PATH) -> dict[str, dict[str, list[str]]]:
    mapping: dict[str, dict[str, list[str]]] = {}
    for record in load_theme_sector_alias_records(path):
        domain_id = str(record["domain_id"])
        theme_name = str(record["theme_name"])
        aliases = [str(alias) for alias in record.get("sector_aliases") or [] if str(alias)]
        if not aliases:
            continue
        mapping.setdefault(domain_id, {}).setdefault(theme_name, [])
        for alias in aliases:
            if alias not in mapping[domain_id][theme_name]:
                mapping[domain_id][theme_name].append(alias)
    return mapping



def save_theme_sector_alias_records(records: list[dict[str, Any]], path: str | Path = DEFAULT_ALIAS_PATH) -> None:
    config_path = Path(path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    safe_records: list[dict[str, Any]] = []
    for record in records:
        domain_id = _normalize_text(record.get("domain_id"))
        theme_name = _normalize_text(record.get("theme_name"))
        raw_aliases = record.get("sector_aliases") or []
        if isinstance(raw_aliases, str):
            raw_aliases = [raw_aliases]
        aliases = [_normalize_text(alias) for alias in raw_aliases if _normalize_text(alias)]
        if not domain_id or not theme_name or not aliases:
            continue
        safe_records.append({
            "domain_id": domain_id,
            "theme_name": theme_name,
            "sector_aliases": list(dict.fromkeys(aliases)),
            "confidence": float(record.get("confidence") or 0),
            "source": _normalize_text(record.get("source")) or "manual",
        })
    config_path.write_text(yaml.safe_dump({"aliases": safe_records}, allow_unicode=True, sort_keys=False), encoding="utf-8", newline="")


def upsert_theme_sector_alias_records(new_records: list[dict[str, Any]], path: str | Path = DEFAULT_ALIAS_PATH) -> int:
    records = load_theme_sector_alias_records(path)
    by_key: dict[tuple[str, str], dict[str, Any]] = {
        (str(record["domain_id"]), str(record["theme_name"])): dict(record)
        for record in records
    }
    changed = 0
    for record in new_records:
        domain_id = _normalize_text(record.get("domain_id"))
        theme_name = _normalize_text(record.get("theme_name"))
        raw_aliases = record.get("sector_aliases") or []
        if isinstance(raw_aliases, str):
            raw_aliases = [raw_aliases]
        aliases = [_normalize_text(alias) for alias in raw_aliases if _normalize_text(alias)]
        if not domain_id or not theme_name or not aliases:
            continue
        key = (domain_id, theme_name)
        current = by_key.setdefault(key, {
            "domain_id": domain_id,
            "theme_name": theme_name,
            "sector_aliases": [],
            "confidence": 0.0,
            "source": "manual",
        })
        existing = list(current.get("sector_aliases") or [])
        before = list(existing)
        for alias in aliases:
            if alias not in existing:
                existing.append(alias)
        current["sector_aliases"] = existing
        current["confidence"] = max(float(current.get("confidence") or 0), float(record.get("confidence") or 0))
        current["source"] = _normalize_text(record.get("source")) or current.get("source") or "manual"
        if existing != before:
            changed += 1
    save_theme_sector_alias_records(list(by_key.values()), path)
    return changed


def _char_similarity(left: str, right: str) -> float:
    left_chars = {ch for ch in left if not ch.isspace() and ch not in {"/", "-", "_", "?", "?", "(", ")"}}
    right_chars = {ch for ch in right if not ch.isspace() and ch not in {"/", "-", "_", "?", "?", "(", ")"}}
    if not left_chars or not right_chars:
        return 0.0
    return len(left_chars & right_chars) / max(1, len(left_chars | right_chars))



def sector_alias_quality_tier(confidence: Any, reason: str = "") -> str:
    try:
        score = float(confidence or 0)
    except (TypeError, ValueError):
        score = 0.0
    reason_text = str(reason or "")
    if score >= 0.75 or reason_text == "name_contains":
        return "high"
    if score >= 0.45 or reason_text.startswith("keyword:"):
        return "medium"
    if score > 0:
        return "low"
    return "none"

def suggest_sector_aliases(theme_name: str, sector_names: list[str], *, limit: int = 3) -> list[dict[str, Any]]:
    theme = _normalize_text(theme_name)
    keywords = (
        "CPO", "\u5149\u4f0f", "\u7535\u6c60", "\u82af\u7247", "\u5c01\u88c5",
        "\u5b58\u50a8", "\u7535\u529b", "\u7535\u7f51", "\u50a8\u80fd", "\u7a00\u571f",
        "\u5c0f\u91d1\u5c5e", "\u534a\u5bfc\u4f53", "\u6db2\u51b7", "\u5149\u6a21\u5757",
    )
    scored: list[tuple[float, str, str]] = []
    for sector in sector_names:
        sector_name = _normalize_text(sector)
        if not sector_name or sector_name == theme:
            continue
        score = _char_similarity(theme, sector_name)
        reason = "char_overlap"
        strong_signal = False
        if theme and (theme in sector_name or sector_name in theme):
            score += 0.55
            reason = "name_contains"
            strong_signal = True
        for keyword in keywords:
            if keyword in theme and keyword in sector_name:
                score += 0.25
                reason = f"keyword:{keyword}"
                strong_signal = True
        if (strong_signal and score >= 0.28) or score >= 0.42:
            scored.append((round(score, 4), sector_name, reason))
    scored.sort(key=lambda item: (-item[0], item[1]))
    suggestions: list[dict[str, Any]] = []
    for score, sector, reason in scored[: max(1, int(limit))]:
        confidence = min(0.95, round(score, 2))
        suggestions.append({
            "sector_alias": sector,
            "confidence": confidence,
            "reason": reason,
            "quality_tier": sector_alias_quality_tier(confidence, reason),
        })
    return suggestions

def get_theme_sector_aliases(domain_id: str, theme_name: str, *, path: str | Path = DEFAULT_ALIAS_PATH) -> list[str]:
    return load_theme_sector_alias_map(path).get(str(domain_id), {}).get(str(theme_name), [])
