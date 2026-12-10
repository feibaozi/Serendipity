"""Domain configuration loader and compatibility parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from app.db.connection import get_project_root
from app.shared.logger import logger


@dataclass
class BottleneckDimension:
    """Single bottleneck scoring dimension."""

    name: str
    weight: float
    description: str = ""


@dataclass
class ScoringWeights:
    """Weights for stock five-dimension scoring."""

    weight_purity: float = 0.25
    weight_financial: float = 0.20
    weight_capital: float = 0.20
    weight_technical: float = 0.20
    weight_risk: float = 0.15


@dataclass
class ThemeHotWeights:
    """Weights for theme hot-score calculation."""

    weight_limit_up: float = 0.30
    weight_capital: float = 0.25
    weight_catalyst: float = 0.25
    weight_continuity: float = 0.20


@dataclass
class DomainConfig:
    """Normalized domain configuration used by the app runtime."""

    id: str
    name: str
    description: str = ""
    icon: str = "📊"
    commodity_prices: list[dict[str, Any]] = field(default_factory=list)
    macro_indicators: list[dict[str, Any]] = field(default_factory=list)
    international_signals: list[dict[str, Any]] = field(default_factory=list)
    theme_hot_weights: ThemeHotWeights = field(default_factory=ThemeHotWeights)
    stock_five_dim_weights: ScoringWeights = field(default_factory=ScoringWeights)
    bottleneck_dimensions: list[BottleneckDimension] = field(default_factory=list)
    keywords_high: list[str] = field(default_factory=list)
    keywords_medium: list[str] = field(default_factory=list)
    catalyst_calendar: list[dict[str, Any]] = field(default_factory=list)
    chains: list[str] = field(default_factory=list)
    history: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        """Validate the minimum integrity required for a usable domain."""
        errors: list[str] = []
        if not self.id or self.id == "change_me":
            errors.append("domain.id 未设置")
        if not self.name:
            errors.append("domain.name 为空")
        history = self.history
        if not isinstance(history, dict):
            errors.append("history 必须是字典结构")
        else:
            effective_from = str(history.get("effective_from") or "").strip()[:10]
            try:
                date.fromisoformat(effective_from)
            except ValueError:
                errors.append("history.effective_from 必须是 YYYY-MM-DD")
            if not str(history.get("config_version") or "").strip():
                errors.append("history.config_version 不能为空")
            if not str(history.get("chain_version") or "").strip():
                errors.append("history.chain_version 不能为空")
        if self.bottleneck_dimensions:
            total = sum(d.weight for d in self.bottleneck_dimensions)
            if abs(total - 1.0) > 0.02:
                errors.append(f"bottleneck 权重和为 {total:.2f}，应接近 1.0")
        return errors


class DomainLoader:
    """Load and normalize domain YAML files from config/domains."""

    def __init__(self, domains_dir: str = "config/domains"):
        domains_path = Path(domains_dir)
        has_domain_yaml = domains_path.exists() and any(domains_path.glob("*.yaml"))
        if not domains_path.is_absolute() and not has_domain_yaml:
            project_root = get_project_root()
            fallback_path = project_root / domains_dir
            if fallback_path.exists():
                domains_path = fallback_path
        self._domains_dir = domains_path
        self._cache: dict[str, DomainConfig] = {}
        self._load_errors: dict[str, str] = {}

    def load(self, domain_id: str) -> DomainConfig:
        """Load one domain config by id."""
        if domain_id in self._cache:
            return self._cache[domain_id]

        yaml_path = self._domains_dir / f"{domain_id}.yaml"
        if not yaml_path.exists():
            raise FileNotFoundError(f"领域模板不存在: {yaml_path}")

        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError(f"领域配置格式错误: {yaml_path}")

        config = self._parse(domain_id, raw)
        errors = config.validate()
        if errors:
            raise ValueError(f"领域配置校验失败 [{domain_id}]: " + "; ".join(errors))

        self._cache[domain_id] = config
        logger.info(f"加载领域: {config.name} ({config.id})")
        return config

    def load_all(self) -> dict[str, DomainConfig]:
        """Load every visible domain config and record parse failures."""
        configs: dict[str, DomainConfig] = {}
        self._load_errors = {}
        for yaml_file in self._domains_dir.glob("*.yaml"):
            if yaml_file.name.startswith("_"):
                continue
            domain_id = yaml_file.stem
            try:
                configs[domain_id] = self.load(domain_id)
            except Exception as exc:
                self._load_errors[domain_id] = str(exc)
                logger.warning(f"跳过领域 {domain_id}: {exc}")
        return configs

    def get_load_errors(self) -> dict[str, str]:
        """Return configs skipped during the last load_all() call."""
        return dict(self._load_errors)

    def validate_all(self) -> dict[str, list[str]]:
        """Validate all domain configs and return error lists."""
        results: dict[str, list[str]] = {}
        for yaml_file in self._domains_dir.glob("*.yaml"):
            if yaml_file.name.startswith("_"):
                continue
            domain_id = yaml_file.stem
            try:
                config = self.load(domain_id)
                errors = config.validate()
                results[domain_id] = errors if errors else ["OK"]
            except Exception as exc:
                results[domain_id] = [str(exc)]
        return results

    def _parse(self, domain_id: str, raw: dict[str, Any]) -> DomainConfig:
        dom = raw.get("domain", {}) or {}
        overrides = raw.get("scoring_overrides", {}) or {}
        th = overrides.get("theme_hot", {}) or {}
        sf = overrides.get("stock_five_dim", {}) or {}
        bn = overrides.get("bottleneck", {}) or {}

        def pick(src: dict[str, Any], *names: str, default: float) -> float:
            for name in names:
                if name in src:
                    return float(src[name])
            return default

        def _coerce_mapping_list(value: Any, text_key: str = "name") -> list[dict[str, Any]]:
            if not isinstance(value, list):
                return []
            normalized: list[dict[str, Any]] = []
            for item in value:
                if isinstance(item, dict):
                    normalized.append(dict(item))
                elif item is not None:
                    text = str(item).strip()
                    if text_key == "event" and text.lower().startswith("event:"):
                        text = text.split(":", 1)[1].strip()
                    if text:
                        normalized.append({text_key: text})
            return normalized

        bottleneck_dims: list[BottleneckDimension] = []

        def _add_dim(name: str, weight: Any, desc: str = "") -> None:
            clean_name = str(name).replace("weight_", "").replace("_", " ")
            if clean_name in {"note", "description", "display_name", "name"}:
                return
            try:
                numeric_weight = float(weight)
            except (TypeError, ValueError):
                return
            if numeric_weight > 0:
                bottleneck_dims.append(
                    BottleneckDimension(name=clean_name, weight=numeric_weight, description=desc)
                )

        if isinstance(bn.get("dimensions"), list):
            for item in bn.get("dimensions", []):
                if not isinstance(item, dict):
                    continue
                payload = dict(item)
                note = str(payload.pop("note", payload.pop("description", payload.pop("display_name", ""))))
                for dim_name, dim_weight in payload.items():
                    _add_dim(dim_name, dim_weight, note)

        for dim_name, dim_weight in bn.items():
            if dim_name == "dimensions":
                continue
            if isinstance(dim_weight, (int, float)):
                _add_dim(dim_name, dim_weight)

        return DomainConfig(
            id=domain_id,
            name=dom.get("name", domain_id),
            description=dom.get("description", ""),
            icon=dom.get("icon", "📊"),
            commodity_prices=_coerce_mapping_list(raw.get("data_sources", {}).get("commodity_prices", []), "name"),
            macro_indicators=_coerce_mapping_list(raw.get("data_sources", {}).get("macro_indicators", []), "name"),
            international_signals=_coerce_mapping_list(raw.get("international_signals", []), "name"),
            theme_hot_weights=ThemeHotWeights(
                weight_limit_up=pick(th, "weight_limit_up", "limit_up_weight", default=0.30),
                weight_capital=pick(th, "weight_capital", "capital_flow_weight", default=0.25),
                weight_catalyst=pick(th, "weight_catalyst", "news_catalyst_weight", "sentiment_weight", default=0.25),
                weight_continuity=pick(th, "weight_continuity", "continuity_weight", default=0.20),
            ),
            stock_five_dim_weights=ScoringWeights(
                weight_purity=pick(sf, "weight_purity", "purity", default=0.25),
                weight_financial=pick(sf, "weight_financial", "financial", "fundamental", default=0.20),
                weight_capital=pick(sf, "weight_capital", "capital_flow", default=0.20),
                weight_technical=pick(sf, "weight_technical", "technical", default=0.20),
                weight_risk=pick(sf, "weight_risk", "risk", "valuation", "sentiment", default=0.15),
            ),
            bottleneck_dimensions=bottleneck_dims,
            keywords_high=raw.get("keywords", {}).get("high", []),
            keywords_medium=raw.get("keywords", {}).get("medium", []),
            catalyst_calendar=_coerce_mapping_list(raw.get("catalyst_calendar", []), "event"),
            chains=raw.get("chains", []),
            history=raw.get("history") or {},
        )


_loader: DomainLoader | None = None


def get_domain_loader() -> DomainLoader:
    global _loader
    if _loader is None:
        _loader = DomainLoader()
    return _loader


def load_domain(domain_id: str) -> DomainConfig:
    return get_domain_loader().load(domain_id)
