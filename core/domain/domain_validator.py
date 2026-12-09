"""Domain configuration validator.

The validator is intentionally read-only. It checks whether a domain config can be
loaded, whether its referenced chain files are usable, and whether runtime data
coverage exists for the domain.
"""

from __future__ import annotations

import json
from datetime import date
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import yaml

from core.domain.domain_loader import DomainLoader
from core.graph.granularity import assess_chain_granularity
from core.graph.standards import DEFAULT_GRANULARITY_PROFILE
from core.stock.stock_resolver import build_a_share_records_for_node, normalize_company_name


@dataclass
class DomainValidationIssue:
    severity: str
    category: str
    message: str
    detail: str = ""
    code: str = ""


@dataclass
class DomainValidationReport:
    domain_id: str
    display_name: str = ""
    issues: List[DomainValidationIssue] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return not any(issue.severity == "ERROR" for issue in self.issues)

    @property
    def error_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "ERROR")

    @property
    def warning_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "WARNING")

    @property
    def info_count(self) -> int:
        return sum(1 for issue in self.issues if issue.severity == "INFO")

    def add(self, severity: str, category: str, message: str, detail: str = "", code: str = "") -> None:
        self.issues.append(DomainValidationIssue(severity, category, message, detail, code))


class DomainValidator:
    """Validate domain YAML, chain references, and optional DB coverage."""

    THEME_HOT_KEYS = {
        "weight_limit_up", "limit_up_weight",
        "weight_capital", "capital_flow_weight",
        "weight_catalyst", "news_catalyst_weight", "sentiment_weight",
        "weight_continuity", "continuity_weight",
    }
    STOCK_KEYS = {
        "weight_purity", "purity",
        "weight_financial", "financial", "fundamental",
        "weight_capital", "capital_flow",
        "weight_technical", "technical",
        "weight_risk", "risk", "valuation", "sentiment",
    }
    BOTTLENECK_KEYS = {"dimensions"}

    DOMAIN_TABLES = [
        "theme_hot_score",
        "stock_five_dim_score",
        "bottleneck_ranking",
        "user_watchlist",
    ]

    def __init__(self, domains_dir: str = "config/domains", include_data: bool = True):
        self.domains_dir = Path(domains_dir)
        self.include_data = include_data
        self.loader = DomainLoader(domains_dir)

    def validate_all(self) -> Dict[str, DomainValidationReport]:
        reports: Dict[str, DomainValidationReport] = {}
        if not self.domains_dir.exists():
            return reports
        for yaml_file in sorted(self.domains_dir.glob("*.yaml")):
            if yaml_file.name.startswith("_"):
                continue
            reports[yaml_file.stem] = self.validate_domain(yaml_file.stem)
        return reports

    def validate_domain(self, domain_id: str) -> DomainValidationReport:
        report = DomainValidationReport(domain_id=domain_id)
        yaml_path = self.domains_dir / f"{domain_id}.yaml"
        raw: Dict[str, Any] = {}

        if not yaml_path.exists():
            report.add("ERROR", "yaml", f"Domain YAML not found: {yaml_path}")
            return report

        try:
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            report.add("ERROR", "yaml", "YAML parse failed", str(exc))
            return report

        self._validate_raw_contract(raw, domain_id, report)

        chains_validated = False
        try:
            config = self.loader.load(domain_id)
            report.display_name = config.name
            report.metrics["keyword_high_count"] = len(config.keywords_high)
            report.metrics["keyword_medium_count"] = len(config.keywords_medium)
            report.metrics["chain_count"] = len(config.chains)
            report.metrics["international_signal_count"] = len(config.international_signals)
            report.metrics["bottleneck_dimension_count"] = len(config.bottleneck_dimensions)
            self._validate_config_object(config, report)
            self._validate_chains(config.chains, report)
            chains_validated = True
            self._validate_graph_artifacts(domain_id, config.chains, report)
        except Exception as exc:
            report.add("ERROR", "loader", "DomainLoader cannot load this config", str(exc))

        # Keep structural chain diagnostics visible even when an unrelated
        # domain-level contract error prevents DomainLoader from returning a
        # config object.
        if not chains_validated:
            raw_chains = raw.get("chains") or []
            if isinstance(raw_chains, list):
                self._validate_chains(raw_chains, report)

        if self.include_data:
            self._validate_data_coverage(domain_id, raw.get("chains") or [], report)

        if not report.issues:
            report.add("INFO", "summary", "OK")
        return report

    def _validate_raw_contract(self, raw: Dict[str, Any], domain_id: str, report: DomainValidationReport) -> None:
        dom = raw.get("domain") or {}
        if not isinstance(dom, dict):
            report.add("ERROR", "yaml", "domain section must be a map")
            return
        if not dom.get("name"):
            report.add("ERROR", "yaml", "domain.name is required")
        raw_id = dom.get("id")
        if raw_id and raw_id != domain_id:
            report.add("WARNING", "yaml", "domain.id differs from filename", f"domain.id={raw_id}, filename={domain_id}.yaml")

        history = raw.get("history")
        if not isinstance(history, dict):
            report.add("ERROR", "history", "history must be a map", "Strict historical replay requires an explicit domain config boundary.", code="DOMAIN_HISTORY_MISSING")
        else:
            effective_from = str(history.get("effective_from") or "").strip()[:10]
            try:
                date.fromisoformat(effective_from)
            except ValueError:
                report.add("ERROR", "history", "history.effective_from must be YYYY-MM-DD", effective_from or "<empty>", code="DOMAIN_EFFECTIVE_FROM_INVALID")
            for key, code in (("config_version", "DOMAIN_CONFIG_VERSION_MISSING"), ("chain_version", "DOMAIN_CHAIN_VERSION_MISSING")):
                if not str(history.get(key) or "").strip():
                    report.add("ERROR", "history", f"history.{key} is required", "The config and chain versions must be explicit for historical replay.", code=code)

        keywords = raw.get("keywords") or {}
        high = keywords.get("high") or []
        medium = keywords.get("medium") or []
        if not high and not medium:
            report.add("WARNING", "keywords", "No domain keywords configured", "News and signal filtering may be weak.")

        chains = raw.get("chains") or []
        if not chains:
            report.add("WARNING", "chains", "No chain references configured", "Chain workbench and stock universe will be thin.")
        elif not isinstance(chains, list):
            report.add("ERROR", "chains", "chains must be a list")

        overrides = raw.get("scoring_overrides") or {}
        self._warn_unknown_keys(overrides.get("theme_hot") or {}, self.THEME_HOT_KEYS, "theme_hot", report)
        self._warn_unknown_keys(overrides.get("stock_five_dim") or {}, self.STOCK_KEYS, "stock_five_dim", report)
        bottleneck = overrides.get("bottleneck") or {}
        if isinstance(bottleneck, dict) and "dimensions" not in bottleneck:
            recognized = {k for k in bottleneck if k.startswith("weight_")}
            unknown = set(bottleneck) - recognized
            for key in sorted(unknown):
                report.add("WARNING", "bottleneck", f"Unknown bottleneck override key: {key}")
        elif isinstance(bottleneck, dict):
            self._validate_bottleneck_dimensions(bottleneck.get("dimensions"), report)

    def _warn_unknown_keys(self, data: Dict[str, Any], recognized: set, category: str, report: DomainValidationReport) -> None:
        if not isinstance(data, dict):
            report.add("ERROR", category, f"scoring_overrides.{category} must be a map")
            return
        for key in sorted(set(data) - recognized):
            report.add("WARNING", category, f"Unknown scoring override key: {key}")

    def _validate_bottleneck_dimensions(self, dimensions: Any, report: DomainValidationReport) -> None:
        if not isinstance(dimensions, list) or not dimensions:
            report.add("WARNING", "bottleneck", "bottleneck.dimensions is empty or not a list")
            return
        total = 0.0
        names: List[str] = []
        for item in dimensions:
            if not isinstance(item, dict):
                report.add("ERROR", "bottleneck", "Each bottleneck dimension must be a map")
                continue
            dim_items = [(k, v) for k, v in item.items() if k != "note"]
            if len(dim_items) != 1:
                report.add("ERROR", "bottleneck", "Each bottleneck dimension should define exactly one weight", str(item))
                continue
            name, weight = dim_items[0]
            names.append(str(name))
            try:
                total += float(weight)
            except (TypeError, ValueError):
                report.add("ERROR", "bottleneck", f"Invalid bottleneck weight for {name}", str(weight))
        if len(names) != len(set(names)):
            report.add("WARNING", "bottleneck", "Duplicate bottleneck dimension names")
        if total and abs(total - 1.0) > 0.02:
            report.add("ERROR", "bottleneck", "Bottleneck weights should sum to 1.0", f"actual={total:.2f}")

    def _validate_config_object(self, config: Any, report: DomainValidationReport) -> None:
        if not config.keywords_high and not config.keywords_medium:
            report.add("WARNING", "keywords", "Parsed config has no keywords")
        if not config.bottleneck_dimensions:
            report.add("WARNING", "bottleneck", "Parsed config has no bottleneck dimensions")
        stock_weight_sum = (
            config.stock_five_dim_weights.weight_purity
            + config.stock_five_dim_weights.weight_financial
            + config.stock_five_dim_weights.weight_capital
            + config.stock_five_dim_weights.weight_technical
            + config.stock_five_dim_weights.weight_risk
        )
        report.metrics["stock_weight_sum"] = round(stock_weight_sum, 4)
        if abs(stock_weight_sum - 1.0) > 0.05:
            report.add("WARNING", "stock_five_dim", "Stock five-dimension weights do not sum near 1.0", f"actual={stock_weight_sum:.2f}")

    def _validate_chains(self, chains: List[str], report: DomainValidationReport) -> None:
        if not chains:
            return
        try:
            from core.chain.chain_loader import get_chain_loader
            loader = get_chain_loader()
        except Exception as exc:
            report.add("ERROR", "chains", "Cannot initialize ChainLoader", str(exc))
            return
        total_nodes = 0
        total_suppliers = 0
        total_a_share_refs = 0
        resolved_a_share_refs = 0
        unresolved_names: List[str] = []
        max_depth = 0
        max_branch_count = 0
        granularity_issue_count = 0
        for ref in chains:
            chain_id = str(ref).replace("chains/", "").replace(".json", "")
            try:
                data = loader.load(chain_id)
                nodes = loader.get_flat_node_list(chain_id)
            except Exception as exc:
                report.add("ERROR", "chains", f"Chain reference cannot be loaded: {ref}", str(exc))
                continue
            if not nodes:
                report.add("WARNING", "chains", f"Chain has no nodes: {ref}")
            total_nodes += len(nodes)
            granularity = assess_chain_granularity(data, domain_id=chain_id, profile=DEFAULT_GRANULARITY_PROFILE)
            max_depth = max(max_depth, int(granularity["metrics"].get("max_depth", 0) or 0))
            max_branch_count = max(max_branch_count, int(granularity["metrics"].get("top_level_branch_count", 0) or 0))
            granularity_issue_count += len(granularity["issues"])
            for issue in granularity["issues"]:
                report.add(issue.severity, "chains", f"{ref}: {issue.message}", issue.detail, code=issue.code)
            supplier_count = 0
            for node in nodes:
                stocks = node.get("stocks", {}) or {}
                a_share_names = list(stocks.get("a_share", []) or [])
                supplier_count += len(node.get("key_suppliers", []) or [])
                supplier_count += len(a_share_names)
                supplier_count += len(stocks.get("overseas", []) or [])

                total_a_share_refs += len(a_share_names)
                resolved_records = [
                    item for item in build_a_share_records_for_node(node)
                    if item.get("source") == "stocks.a_share" and item.get("stock_code")
                ]
                resolved_names = {str(item.get("stock_name", "")).strip() for item in resolved_records}
                resolved_a_share_refs += len(resolved_records)

                if a_share_names and not resolved_records:
                    report.add(
                        "WARNING",
                        "chains",
                        f"Node has A-share names but none can be resolved: {node.get('name', node.get('id', 'unknown'))}",
                    )
                for name in a_share_names:
                    normalized = normalize_company_name(name)
                    if normalized and normalized not in resolved_names:
                        unresolved_names.append(normalized)
            total_suppliers += supplier_count
            if supplier_count == 0:
                report.add(
                    "INFO",
                    "chains",
                    f"Chain has no suppliers/stocks: {data.get('chain_name', ref)}",
                    "This will not block graph generation, but it will weaken stock research and watchlist coverage.",
                )
        report.metrics["chain_node_count"] = total_nodes
        report.metrics["chain_supplier_count"] = total_suppliers
        report.metrics["chain_a_share_ref_count"] = total_a_share_refs
        report.metrics["chain_resolved_a_share_count"] = resolved_a_share_refs
        report.metrics["chain_unresolved_a_share_count"] = len(set(unresolved_names))
        report.metrics["chain_max_depth"] = max_depth
        report.metrics["chain_max_top_level_branch_count"] = max_branch_count
        report.metrics["chain_granularity_issue_count"] = granularity_issue_count
        report.metrics["chain_granularity_profile"] = DEFAULT_GRANULARITY_PROFILE.name
        if total_a_share_refs and resolved_a_share_refs == 0:
            report.add("WARNING", "chains", "No A-share references can be resolved from chain configs")
        elif total_a_share_refs and resolved_a_share_refs < total_a_share_refs:
            sample = ", ".join(sorted(set(unresolved_names))[:5])
            report.add(
                "WARNING",
                "chains",
                "Some A-share names in chains are not resolvable",
                sample,
            )

    def _validate_graph_artifacts(self, domain_id: str, chains: List[str], report: DomainValidationReport) -> None:
        graph_dir = Path("config/graphs") / domain_id
        global_graph_path = graph_dir / "global_graph.json"
        subchains_path = graph_dir / "subchains.json"
        manifest_path = graph_dir / "graph_manifest.json"

        report.metrics["graph_dir_exists"] = graph_dir.exists()
        report.metrics["global_graph_exists"] = global_graph_path.exists()
        report.metrics["subchains_exists"] = subchains_path.exists()
        report.metrics["graph_manifest_exists"] = manifest_path.exists()

        if not chains:
            return
        if not global_graph_path.exists():
            report.add("WARNING", "graph", "Global graph artifact is missing", str(global_graph_path))
        if not subchains_path.exists():
            report.add("WARNING", "graph", "Subchain artifact is missing", str(subchains_path))

    def _validate_data_coverage(self, domain_id: str, chains: List[str], report: DomainValidationReport) -> None:
        try:
            from db.connection import get_conn
            conn = get_conn()
        except Exception as exc:
            report.add("WARNING", "data", "Cannot open runtime DB", str(exc))
            return

        try:
            for table in self.DOMAIN_TABLES:
                if not self._table_exists(conn, table):
                    report.add("WARNING", "data", f"Runtime table missing: {table}")
                    continue
                count = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE domain_id=?", (domain_id,)).fetchone()[0]
                report.metrics[f"{table}_rows"] = count
                if table in ("theme_hot_score", "stock_five_dim_score") and count == 0:
                    report.add("WARNING", "data", f"No rows for {domain_id} in {table}")
                if self._column_exists(conn, table, "date") and count:
                    row = conn.execute(f"SELECT MIN(date), MAX(date) FROM {table} WHERE domain_id=?", (domain_id,)).fetchone()
                    report.metrics[f"{table}_date_range"] = f"{row[0]}..{row[1]}"

            financial_coverage = get_domain_financial_coverage(domain_id, chains, conn=conn)
            stock_score_coverage = get_domain_stock_score_coverage(domain_id, chains, conn=conn)
            report.metrics.update(financial_coverage)
            report.metrics.update(stock_score_coverage)
            covered = int(financial_coverage.get("financial_covered_ticker_count", 0) or 0)
            total = int(financial_coverage.get("chain_ticker_count", 0) or 0)
            missing = int(financial_coverage.get("financial_missing_ticker_count", 0) or 0)
            sample = str(financial_coverage.get("financial_missing_ticker_sample", "") or "")
            if total and covered == 0:
                report.add(
                    "WARNING",
                    "financial_data",
                    "Chain tickers have no financial coverage yet",
                    f"missing={missing}/{total}" + (f" | sample: {sample}" if sample else ""),
                )
            elif total and missing > 0:
                report.add(
                    "INFO",
                    "financial_data",
                    "Some chain tickers are still missing financial coverage",
                    f"missing={missing}/{total}" + (f" | sample: {sample}" if sample else ""),
                )

            stock_covered = int(stock_score_coverage.get("stock_score_covered_ticker_count", 0) or 0)
            stock_missing = int(stock_score_coverage.get("stock_score_missing_ticker_count", 0) or 0)
            stock_sample = str(stock_score_coverage.get("stock_score_missing_ticker_sample", "") or "")
            if total and stock_covered == 0:
                report.add(
                    "WARNING",
                    "stock_five_dim",
                    "Chain tickers have no stock score coverage yet",
                    f"missing={stock_missing}/{total}" + (f" | sample: {stock_sample}" if stock_sample else ""),
                )
            elif total and stock_missing > 0:
                report.add(
                    "INFO",
                    "stock_five_dim",
                    "Some chain tickers are still missing stock score coverage",
                    f"missing={stock_missing}/{total}" + (f" | sample: {stock_sample}" if stock_sample else ""),
                )
        finally:
            conn.close()

    def _table_exists(self, conn: Any, table: str) -> bool:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        return row is not None

    def _column_exists(self, conn: Any, table: str, column: str) -> bool:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return any(row[1] == column for row in rows)


def validate_all_domains(include_data: bool = True) -> Dict[str, DomainValidationReport]:
    return DomainValidator(include_data=include_data).validate_all()


def validate_domain(domain_id: str, include_data: bool = True) -> DomainValidationReport:
    return DomainValidator(include_data=include_data).validate_domain(domain_id)


def collect_domain_chain_tickers(chains: List[str]) -> Set[str]:
    if not chains:
        return set()
    try:
        from core.chain.chain_loader import get_chain_loader

        loader = get_chain_loader()
    except Exception:
        return set()

    tickers: Set[str] = set()
    for ref in chains:
        chain_id = str(ref).replace("chains/", "").replace(".json", "")
        try:
            tickers.update(str(code).strip() for code in loader.get_chain_a_share_tickers(chain_id) if str(code).strip())
        except Exception:
            continue
    return tickers


def get_domain_stock_score_coverage(domain_id: str, chains: List[str], conn: Any | None = None) -> Dict[str, Any]:
    tickers = sorted(collect_domain_chain_tickers(chains))
    total = len(tickers)
    summary = {
        "stock_score_covered_ticker_count": 0,
        "stock_score_missing_ticker_count": total,
        "stock_score_coverage_pct": 0.0,
        "stock_score_missing_ticker_sample": "",
    }
    if not total:
        return summary

    owns_conn = conn is None
    if owns_conn:
        try:
            from db.connection import get_conn

            conn = get_conn()
        except Exception:
            return summary

    try:
        validator = DomainValidator(include_data=False)
        if not validator._table_exists(conn, "stock_five_dim_score"):
            return summary
        placeholders = ",".join("?" for _ in tickers)
        rows = conn.execute(
            f"SELECT DISTINCT stock_code FROM stock_five_dim_score WHERE domain_id=? AND stock_code IN ({placeholders})",
            [domain_id, *tickers],
        ).fetchall()
        covered_codes = {str(row[0]).strip() for row in rows if str(row[0]).strip()}
        missing_codes = [code for code in tickers if code not in covered_codes]
        return {
            "stock_score_covered_ticker_count": len(covered_codes),
            "stock_score_missing_ticker_count": len(missing_codes),
            "stock_score_coverage_pct": round(len(covered_codes) / total * 100, 1),
            "stock_score_missing_ticker_sample": ", ".join(missing_codes[:8]),
        }
    finally:
        if owns_conn and conn is not None:
            conn.close()


def get_domain_financial_coverage(domain_id: str, chains: List[str], conn: Any | None = None) -> Dict[str, Any]:
    tickers = sorted(collect_domain_chain_tickers(chains))
    total = len(tickers)
    summary = {
        "chain_ticker_count": total,
        "financial_covered_ticker_count": 0,
        "financial_missing_ticker_count": total,
        "financial_coverage_pct": 0.0,
        "financial_missing_ticker_sample": "",
    }
    if not total:
        return summary

    owns_conn = conn is None
    if owns_conn:
        try:
            from db.connection import get_conn

            conn = get_conn()
        except Exception:
            return summary

    try:
        validator = DomainValidator(include_data=False)
        if not validator._table_exists(conn, "financial_data"):
            return summary
        placeholders = ",".join("?" for _ in tickers)
        rows = conn.execute(
            f"SELECT DISTINCT stock_code FROM financial_data WHERE stock_code IN ({placeholders})",
            tickers,
        ).fetchall()
        covered_codes = {str(row[0]).strip() for row in rows if str(row[0]).strip()}
        missing_codes = [code for code in tickers if code not in covered_codes]
        return {
            "chain_ticker_count": total,
            "financial_covered_ticker_count": len(covered_codes),
            "financial_missing_ticker_count": len(missing_codes),
            "financial_coverage_pct": round(len(covered_codes) / total * 100, 1),
            "financial_missing_ticker_sample": ", ".join(missing_codes[:8]),
        }
    finally:
        if owns_conn and conn is not None:
            conn.close()


def summarize_domain_readiness(report: DomainValidationReport) -> Dict[str, Any]:
    metrics = report.metrics or {}
    chain_count = int(metrics.get("chain_count", 0) or 0)
    global_graph_exists = bool(metrics.get("global_graph_exists"))
    subchains_exists = bool(metrics.get("subchains_exists"))
    theme_rows = int(metrics.get("theme_hot_score_rows", 0) or 0)
    stock_rows = int(metrics.get("stock_five_dim_score_rows", 0) or 0)
    bottleneck_rows = int(metrics.get("bottleneck_ranking_rows", 0) or 0)

    if not report.is_valid:
        return {
            "status": "blocked",
            "label": "不可用",
            "message": "存在阻断性配置错误，当前领域还不能进入正式使用流程。",
        }
    if chain_count == 0:
        return {
            "status": "missing_chain",
            "label": "待补产业链",
            "message": "领域配置已经保存，但还没有产业链 JSON，暂时不建议进入正式使用流程。",
        }
    if not global_graph_exists or not subchains_exists:
        return {
            "status": "missing_graph",
            "label": "待生成图谱",
            "message": "产业链配置已经存在，但图谱产物还不完整，需要先生成全局图谱和子链图谱。",
        }
    if theme_rows == 0:
        return {
            "status": "bootstrap_pending",
            "label": "待初始化",
            "message": "图谱已经具备，但题材热度历史尚未初始化，领域监控台里的监控与候选内容会偏空。",
        }
    if stock_rows == 0 or bottleneck_rows == 0:
        return {
            "status": "runtime_pending",
            "label": "待补运行数据",
            "message": "基础配置和图谱已经就绪，但个股五维分或瓶颈分还没生成，暂时还不算完全可用。",
        }
    return {
        "status": "operational",
        "label": "已就绪",
        "message": "领域配置、图谱产物和关键运行数据都已齐备，可以进入正式使用流程。",
    }
