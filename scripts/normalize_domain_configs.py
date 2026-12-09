"""
Normalize Serendipity domain YAML configs to the canonical scoring schema.

Examples:
  python scripts/normalize_domain_configs.py
  python scripts/normalize_domain_configs.py --domains solar_pv ai_hardware
  python scripts/normalize_domain_configs.py --dry-run
"""

import argparse
import os
import sys
from pathlib import Path

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _normalize_theme_hot(theme_cfg: dict) -> dict:
    if not isinstance(theme_cfg, dict) or not theme_cfg:
        return {}

    normalized = {
        "weight_limit_up": float(theme_cfg.get("weight_limit_up", theme_cfg.get("limit_up_weight", 0.30)) or 0.0),
        "weight_capital": float(theme_cfg.get("weight_capital", theme_cfg.get("capital_flow_weight", 0.25)) or 0.0),
        "weight_catalyst": float(theme_cfg.get("weight_catalyst", theme_cfg.get("news_catalyst_weight", theme_cfg.get("sentiment_weight", 0.25))) or 0.0),
        "weight_continuity": float(theme_cfg.get("weight_continuity", theme_cfg.get("continuity_weight", 0.20)) or 0.0),
    }
    total = sum(normalized.values())
    if total > 0 and abs(total - 1.0) > 0.0001:
        normalized = {key: round(value / total, 4) for key, value in normalized.items()}
    return normalized


def _normalize_stock_five_dim(stock_cfg: dict) -> dict:
    if not isinstance(stock_cfg, dict) or not stock_cfg:
        return {}

    normalized = {
        "weight_purity": float(stock_cfg.get("weight_purity", stock_cfg.get("purity", 0.0)) or 0.0),
        "weight_financial": float(stock_cfg.get("weight_financial", stock_cfg.get("financial", stock_cfg.get("fundamental", 0.0))) or 0.0),
        "weight_capital": float(stock_cfg.get("weight_capital", stock_cfg.get("capital_flow", 0.0)) or 0.0),
        "weight_technical": float(stock_cfg.get("weight_technical", stock_cfg.get("technical", 0.0)) or 0.0),
        "weight_risk": float(stock_cfg.get("weight_risk", stock_cfg.get("risk", 0.0)) or 0.0),
    }
    if normalized["weight_risk"] == 0.0:
        normalized["weight_risk"] = float(stock_cfg.get("valuation", 0.0) or 0.0) + float(stock_cfg.get("sentiment", 0.0) or 0.0)
    total = sum(normalized.values())
    if total > 0 and abs(total - 1.0) > 0.0001:
        normalized = {key: round(value / total, 4) for key, value in normalized.items()}
    return normalized


def _normalize_bottleneck(bottleneck_cfg: dict) -> dict:
    if not isinstance(bottleneck_cfg, dict) or not bottleneck_cfg:
        return {}

    normalized = {}
    if isinstance(bottleneck_cfg.get("dimensions"), list):
        for item in bottleneck_cfg.get("dimensions", []):
            if not isinstance(item, dict):
                continue
            for name, weight in item.items():
                if name in {"note", "description", "display_name"}:
                    continue
                key = str(name)
                if not key.startswith("weight_"):
                    key = f"weight_{key}"
                try:
                    normalized[key] = float(weight)
                except (TypeError, ValueError):
                    continue

    for name, weight in bottleneck_cfg.items():
        if name == "dimensions":
            continue
        if not isinstance(weight, (int, float)):
            continue
        key = str(name)
        if not key.startswith("weight_"):
            key = f"weight_{key}"
        normalized[key] = float(weight)

    total = sum(normalized.values())
    if total > 0 and abs(total - 1.0) > 0.0001:
        normalized = {key: round(value / total, 4) for key, value in normalized.items()}
    return normalized


def normalize_domain_payload(raw: dict, filename_stem: str) -> dict:
    payload = dict(raw or {})
    payload.setdefault("domain", {})
    if filename_stem and not str(payload["domain"].get("id") or "").strip():
        payload["domain"]["id"] = filename_stem

    overrides = dict(payload.get("scoring_overrides") or {})
    overrides["theme_hot"] = _normalize_theme_hot(overrides.get("theme_hot") or {})
    overrides["bottleneck"] = _normalize_bottleneck(overrides.get("bottleneck") or {})
    overrides["stock_five_dim"] = _normalize_stock_five_dim(overrides.get("stock_five_dim") or {})
    payload["scoring_overrides"] = overrides

    chains = payload.get("chains")
    if chains is None:
        payload["chains"] = []

    return payload


def normalize_file(path: Path, dry_run: bool = False) -> dict:
    raw_text = path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text) or {}
    normalized = normalize_domain_payload(parsed, path.stem)
    normalized_text = yaml.safe_dump(normalized, allow_unicode=True, sort_keys=False)
    changed = normalized_text != raw_text
    if changed and not dry_run:
        path.write_text(normalized_text, encoding="utf-8")
    return {
        "path": str(path),
        "changed": changed,
        "domain_id": path.stem,
    }


def normalize_domains(domain_ids: list[str] | None = None, dry_run: bool = False, include_template: bool = False) -> list[dict]:
    domains_dir = Path("config/domains")
    results = []

    if domain_ids:
        candidates = [domains_dir / f"{domain_id}.yaml" for domain_id in domain_ids]
    else:
        candidates = sorted(domains_dir.glob("*.yaml"))

    for path in candidates:
        if not path.exists():
            results.append({"path": str(path), "changed": False, "missing": True, "domain_id": path.stem})
            continue
        if path.name.startswith("_") and not include_template:
            continue
        results.append(normalize_file(path, dry_run=dry_run))
    return results


def parse_args():
    parser = argparse.ArgumentParser(description="Normalize domain YAML configs to the canonical schema")
    parser.add_argument("--domains", nargs="*", help="Specific domain ids to normalize")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing files")
    parser.add_argument("--include-template", action="store_true", help="Include config/domains/_template.yaml")
    return parser.parse_args()


def main():
    args = parse_args()
    results = normalize_domains(
        domain_ids=args.domains,
        dry_run=args.dry_run,
        include_template=args.include_template,
    )
    changed_count = sum(1 for item in results if item.get("changed"))
    print(f"Normalized {len(results)} files, changed {changed_count}.")
    for item in results:
        status = "CHANGED" if item.get("changed") else "OK"
        if item.get("missing"):
            status = "MISSING"
        print(f"[{status}] {item.get('domain_id')} -> {item.get('path')}")


if __name__ == "__main__":
    main()
