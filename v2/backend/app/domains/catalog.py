from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from datetime import date
from statistics import median
from pathlib import Path
from threading import Lock
from typing import Any

import yaml

from app.db.connection import get_project_root

PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.shared.graph.standards import normalize_chain_structure, resolve_mapping_scope


def _domains_dir() -> Path:
    return get_project_root() / "config" / "domains"


def _chains_dir() -> Path:
    return get_project_root() / "config" / "chains"


_yaml_cache_lock = Lock()
_yaml_cache: dict[tuple[str, int, int], dict[str, Any]] = {}


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        st = path.stat()
        key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {}
    with _yaml_cache_lock:
        cached = _yaml_cache.get(key)
        if cached is not None:
            return copy.deepcopy(cached)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    parsed = data if isinstance(data, dict) else {}
    with _yaml_cache_lock:
        if len(_yaml_cache) > 128:
            _yaml_cache.clear()
        _yaml_cache[key] = parsed
    return copy.deepcopy(parsed)


def _domain_file(domain_id: str) -> Path:
    return _domains_dir() / f"{domain_id}.yaml"


def _chain_file_from_ref(ref: str) -> Path:
    value = str(ref or "").strip().replace("\\", "/")
    if value.startswith("chains/"):
        return get_project_root() / "config" / value
    return _chains_dir() / value


DOMAIN_HISTORY_POLICY_VERSION = "domain_history_policy_v1"


def get_domain_history_metadata(domain_id: str) -> dict[str, Any]:
    """Return the explicit config-version boundary used by strict replay."""
    cfg = load_domain_config(domain_id)
    history = cfg.get("history")
    if not isinstance(history, dict):
        return {
            "policy_version": DOMAIN_HISTORY_POLICY_VERSION,
            "status": "blocked",
            "strict_ready": False,
            "effective_from": None,
            "config_version": None,
            "chain_version": None,
            "blocking_reasons": ["domain_history_missing"],
        }

    effective_from = str(history.get("effective_from") or "").strip()[:10]
    blocking_reasons: list[str] = []
    try:
        effective_from = date.fromisoformat(effective_from).isoformat()
    except ValueError:
        effective_from = None
        blocking_reasons.append("domain_effective_from_invalid")

    config_version = str(history.get("config_version") or "").strip()
    chain_version = str(history.get("chain_version") or "").strip()
    if not config_version:
        blocking_reasons.append("domain_config_version_missing")
    if not chain_version:
        blocking_reasons.append("domain_chain_version_missing")
    if effective_from is None and "domain_effective_from_invalid" not in blocking_reasons:
        blocking_reasons.append("domain_effective_from_missing")
    return {
        "policy_version": DOMAIN_HISTORY_POLICY_VERSION,
        "status": "passed" if not blocking_reasons else "blocked",
        "strict_ready": not blocking_reasons,
        "effective_from": effective_from,
        "config_version": config_version or None,
        "chain_version": chain_version or None,
        "blocking_reasons": blocking_reasons,
    }


def load_domain_config(domain_id: str) -> dict[str, Any]:
    path = _domain_file(domain_id)
    if not path.exists():
        raise FileNotFoundError(f"Domain config not found: {domain_id}")
    data = _read_yaml(path)
    domain = data.get("domain") if isinstance(data.get("domain"), dict) else {}
    origin = data.get("origin") if isinstance(data.get("origin"), dict) else {}
    research_preferences = (
        data.get("research_preferences")
        if isinstance(data.get("research_preferences"), dict)
        else {}
    )
    return {
        "domain_id": str(domain.get("id") or domain_id),
        "name": domain.get("name") or domain_id,
        "description": domain.get("description") or "",
        "icon": domain.get("icon") or "",
        "keywords": data.get("keywords") or {},
        "chains": data.get("chains") or [],
        "data_sources": data.get("data_sources") or {},
        "international_signals": data.get("international_signals") or [],
        "catalyst_calendar": data.get("catalyst_calendar") or [],
        "scoring_overrides_v2": data.get("scoring_overrides_v2") or {},
        "history": data.get("history") or {},
        "origin": origin,
        "creation_mode": str(origin.get("type") or "direct_creation"),
        "research_preferences": research_preferences,
        "config_path": str(path),
    }


def list_domains() -> list[dict[str, Any]]:
    rows = []
    for path in sorted(_domains_dir().glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        try:
            cfg = load_domain_config(path.stem)
            rows.append(
                {
                    "domain_id": cfg["domain_id"],
                    "name": cfg["name"],
                    "description": cfg["description"],
                    "chain_count": len(cfg.get("chains") or []),
                    "keyword_count": sum(len(v or []) for v in (cfg.get("keywords") or {}).values() if isinstance(v, list)),
                    "history": get_domain_history_metadata(path.stem),
                    "creation_mode": cfg.get("creation_mode"),
                    "origin": cfg.get("origin") or {},
                    "config_path": cfg["config_path"],
                }
            )
        except Exception as exc:
            rows.append({"domain_id": path.stem, "name": path.stem, "error": exc.__class__.__name__, "config_path": str(path)})
    return rows


def load_domain_chain(domain_id: str) -> dict[str, Any]:
    cfg = load_domain_config(domain_id)
    refs = cfg.get("chains") or []
    candidates = [_chain_file_from_ref(str(ref)) for ref in refs]
    candidates.append(_chains_dir() / f"{domain_id}.json")
    for path in candidates:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"Chain JSON must be an object: {path}")
            data = normalize_chain_structure(data)
            data["chain_path"] = str(path)
            return data
    raise FileNotFoundError(f"No chain JSON found for domain: {domain_id}")


_VALID_EXPOSURE_TIERS = frozenset({"core", "partial", "concept"})


def normalize_stock_weights(raw_weights: Any) -> dict[str, dict[str, Any]]:
    """Normalize optional node ``stock_weights`` mapping (code6 -> {tier, weight, basis?})."""
    if not isinstance(raw_weights, dict):
        return {}
    normalized: dict[str, dict[str, Any]] = {}
    for raw_code, raw_entry in raw_weights.items():
        code6 = str(raw_code or "").strip().split(".", 1)[0]
        if not code6:
            continue
        if isinstance(raw_entry, (int, float)):
            weight = round(max(0.05, min(1.0, float(raw_entry))), 4)
            tier = "core" if weight >= 0.75 else ("partial" if weight >= 0.35 else "concept")
            normalized[code6] = {"tier": tier, "weight": weight}
            continue
        if not isinstance(raw_entry, dict):
            continue
        try:
            weight = round(max(0.05, min(1.0, float(raw_entry.get("weight", 1.0)))), 4)
        except (TypeError, ValueError):
            weight = 1.0
        raw_tier = str(raw_entry.get("tier") or "").strip().lower()
        tier = (
            raw_tier
            if raw_tier in _VALID_EXPOSURE_TIERS
            else ("core" if weight >= 0.75 else ("partial" if weight >= 0.35 else "concept"))
        )
        entry: dict[str, Any] = {"tier": tier, "weight": weight}
        basis = str(raw_entry.get("basis") or "").strip()
        if basis:
            entry["basis"] = basis
        normalized[code6] = entry
    return normalized


def get_stock_exposure(stock_weights: dict[str, dict[str, Any]] | None, code6: str) -> dict[str, Any]:
    """Return normalized exposure {tier, weight} for a ticker; defaults to core / 1.0."""
    clean = str(code6 or "").strip().split(".", 1)[0]
    if stock_weights and clean in stock_weights:
        entry = stock_weights[clean]
        return {
            "tier": str(entry.get("tier") or "core"),
            "weight": float(entry.get("weight", 1.0)),
            **({"basis": str(entry["basis"])} if entry.get("basis") else {}),
        }
    return {"tier": "core", "weight": 1.0}


def flatten_chain_nodes(chain: dict[str, Any]) -> list[dict[str, Any]]:
    chain = normalize_chain_structure(chain)
    rows: list[dict[str, Any]] = []
    for layer in chain.get("layers") or []:
        layer_index = layer.get("layer")
        layer_name = layer.get("name")
        for raw in layer.get("nodes") or []:
            if not isinstance(raw, dict):
                continue
            node_id = str(raw.get("id") or raw.get("node_id") or raw.get("name") or "").strip()
            if not node_id:
                continue
            stocks = raw.get("stocks") if isinstance(raw.get("stocks"), dict) else {}
            tickers = list(raw.get("a_share_tickers") or [])
            names = list(stocks.get("a_share") or [])
            rows.append(
                {
                    "node_id": node_id,
                    "name": raw.get("name") or node_id,
                    "layer": layer_index,
                    "layer_name": layer_name,
                    "parent": raw.get("parent"),
                    "children": list(raw.get("children") or []),
                    "node_type": raw.get("type"),
                    "description": raw.get("description") or "",
                    "mapping_scope": resolve_mapping_scope(raw),
                    "a_share_tickers": [str(item) for item in tickers],
                    "a_share_names": [str(item) for item in names],
                    "stock_weights": normalize_stock_weights(raw.get("stock_weights")),
                    "key_suppliers": list(raw.get("key_suppliers") or []),
                    "supply_data": raw.get("supply_data") or {},
                    "raw_node": raw,
                }
            )

    by_id = {str(row["node_id"]): row for row in rows}

    def descendants(node_id: str, visited: set[str] | None = None) -> list[dict[str, Any]]:
        seen = visited or set()
        if node_id in seen:
            return []
        seen.add(node_id)
        result: list[dict[str, Any]] = []
        node = by_id.get(node_id)
        if node is None:
            return result
        for child_id in node.get("children") or []:
            child = by_id.get(str(child_id))
            if child is None:
                continue
            result.append(child)
            result.extend(descendants(str(child_id), seen))
        return result

    def first_present(values: list[Any]) -> Any:
        present = [value for value in values if value not in (None, "", [])]
        if not present:
            return None
        if all(isinstance(value, bool) for value in present):
            return any(present)
        numeric_values: list[float] = []
        numeric = True
        for value in present:
            if isinstance(value, bool):
                numeric = False
                break
            try:
                numeric_values.append(float(value))
            except (TypeError, ValueError):
                numeric = False
                break
        if numeric:
            result = median(numeric_values)
            return int(result) if result.is_integer() else round(result, 6)
        if all(isinstance(value, str) for value in present):
            return Counter(str(value) for value in present).most_common(1)[0][0]
        return present[0]

    # A four-layer chain often stores mappings and supply facts only on leaves.
    # Expose an auditable union/aggregate on mapped intermediate nodes so every
    # domain uses the same scoring and display granularity without editing JSON.
    for row in rows:
        if not row.get("children"):
            row["mapping_source"] = "explicit" if row.get("a_share_tickers") else "missing"
            row["supply_data_source"] = "explicit" if row.get("supply_data") else "missing"
            continue
        child_rows = descendants(str(row["node_id"]))
        if not child_rows:
            row["mapping_source"] = "explicit" if row.get("a_share_tickers") else "missing"
            row["supply_data_source"] = "explicit" if row.get("supply_data") else "missing"
            continue

        explicit_tickers = list(row.get("a_share_tickers") or [])
        explicit_names = list(row.get("a_share_names") or [])
        names_by_code = {
            str(code): str(explicit_names[index])
            for index, code in enumerate(explicit_tickers)
            if index < len(explicit_names) and str(explicit_names[index]).strip()
        }
        tickers: list[str] = []
        for child in child_rows:
            child_tickers = list(child.get("a_share_tickers") or [])
            child_names = list(child.get("a_share_names") or [])
            for index, code in enumerate(child_tickers):
                normalized_code = str(code or "").strip()
                if not normalized_code:
                    continue
                if normalized_code not in tickers:
                    tickers.append(normalized_code)
                if normalized_code not in names_by_code and index < len(child_names):
                    child_name = str(child_names[index] or "").strip()
                    if child_name:
                        names_by_code[normalized_code] = child_name
        if not explicit_tickers and tickers:
            row["a_share_tickers"] = tickers
            row["a_share_names"] = [names_by_code.get(code, "") for code in tickers]
            row["mapping_source"] = "descendant_union"
        else:
            row["mapping_source"] = "explicit"

        explicit_supply = dict(row.get("supply_data") or {})
        child_supply = [child.get("supply_data") or {} for child in child_rows]
        for key in sorted({str(key) for supply in child_supply for key in supply}):
            if explicit_supply.get(key) not in (None, "", []):
                continue
            value = first_present([supply.get(key) for supply in child_supply if key in supply])
            if value is not None:
                explicit_supply[key] = value
        if explicit_supply and not row.get("supply_data"):
            row["supply_data"] = explicit_supply
            row["supply_data_source"] = "descendant_aggregate"
        elif explicit_supply:
            row["supply_data"] = explicit_supply
            row["supply_data_source"] = "explicit"
        else:
            row["supply_data_source"] = "missing"
    return rows


def get_chain_summary(domain_id: str) -> dict[str, Any]:
    chain = load_domain_chain(domain_id)
    nodes = flatten_chain_nodes(chain)
    leaf_nodes = [node for node in nodes if not node.get("children")]
    mapped_nodes = [node for node in nodes if node.get("a_share_tickers")]
    stock_codes = []
    for node in mapped_nodes:
        for code in node.get("a_share_tickers") or []:
            if code not in stock_codes:
                stock_codes.append(code)
    return {
        "chain_id": chain.get("chain_id") or domain_id,
        "chain_name": chain.get("chain_name") or domain_id,
        "root_product": chain.get("root_product"),
        "chain_path": chain.get("chain_path"),
        "schema_version": chain.get("schema_version"),
        "generation_rule_version": chain.get("generation_rule_version"),
        "generation_status": chain.get("generation_status"),
        "layer_count": len(chain.get("layers") or []),
        "node_count": len(nodes),
        "leaf_node_count": len(leaf_nodes),
        "mapped_node_count": len(mapped_nodes),
        "mapped_stock_count": len(stock_codes),
    }
