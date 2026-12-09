"""Strict quality gate for newly generated domain configs."""

from __future__ import annotations

from dataclasses import dataclass
import re
from datetime import date
from typing import Any

from core.graph.domain_graph_generator import build_domain_global_graph
from core.graph.standards import (
    MAPPING_SCOPE_A_SHARE,
    MAPPING_SCOPE_VALUES,
    has_reference_evidence,
    resolve_mapping_scope,
)
from core.stock.stock_resolver import normalize_a_share_mapping_chain


@dataclass(frozen=True, slots=True)
class CreationGateIssue:
    severity: str
    code: str
    message: str
    detail: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"severity": self.severity, "code": self.code, "message": self.message, "detail": self.detail}


@dataclass(frozen=True, slots=True)
class CreationGateResult:
    passed: bool
    issues: list[CreationGateIssue]
    metrics: dict[str, Any]

    @property
    def blocking_issues(self) -> list[CreationGateIssue]:
        return [issue for issue in self.issues if issue.severity == "ERROR"]

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "issues": [issue.to_dict() for issue in self.issues], "metrics": dict(self.metrics)}


class DomainCreationGate:
    """Validate the minimum runtime contract for a new domain."""

    min_top_level_subchains = 5
    min_total_nodes = 25
    min_detail_nodes = 15
    min_tickers = 15
    min_mapping_coverage_pct = 60.0
    min_supply_coverage_pct = 70.0

    _generic_branch_names = {"上游", "中游", "下游", "市场", "应用", "材料", "设备", "服务"}

    def validate(self, *, domain_id: str, yaml_data: dict[str, Any], chain_data: dict[str, Any] | None) -> CreationGateResult:
        issues: list[CreationGateIssue] = []
        metrics: dict[str, Any] = {}

        def add(severity: str, code: str, message: str, detail: str = "") -> None:
            issues.append(CreationGateIssue(severity=severity, code=code, message=message, detail=detail))

        if not isinstance(yaml_data, dict):
            add("ERROR", "YAML_NOT_MAPPING", "领域 YAML 必须解析为字典结构。")
            return CreationGateResult(False, issues, metrics)

        yaml_domain_id = str(((yaml_data.get("domain") or {}).get("id") or "")).strip()
        if yaml_domain_id != domain_id:
            add("ERROR", "DOMAIN_ID_MISMATCH", "domain.id 必须与当前创建的领域 ID 一致。", f"期望 {domain_id}，实际为 {yaml_domain_id or '<empty>'}。")

        history = yaml_data.get("history")
        if not isinstance(history, dict):
            add("ERROR", "DOMAIN_HISTORY_MISSING", "领域必须包含历史配置边界。", "需要 history.effective_from、history.config_version 和 history.chain_version。")
        else:
            effective_from = str(history.get("effective_from") or "").strip()[:10]
            try:
                date.fromisoformat(effective_from)
            except ValueError:
                add("ERROR", "DOMAIN_EFFECTIVE_FROM_INVALID", "history.effective_from 必须是 YYYY-MM-DD。", effective_from or "<empty>")
            for key in ("config_version", "chain_version"):
                if not str(history.get(key) or "").strip():
                    add("ERROR", f"DOMAIN_{key.upper()}_MISSING", f"history.{key} 不能为空。")

        chains = yaml_data.get("chains") or []
        if not isinstance(chains, list) or not chains:
            add("ERROR", "MISSING_CHAIN_REFERENCE", "领域 YAML 必须引用本次生成的产业链 JSON。")

        if not isinstance(chain_data, dict):
            add("ERROR", "MISSING_CHAIN_JSON", "新领域必须同时生成产业链 JSON 后才能保存。")
            return CreationGateResult(False, issues, metrics)

        chain_data = normalize_a_share_mapping_chain(chain_data)

        chain_id = str(chain_data.get("chain_id") or "").strip()
        if chain_id != domain_id:
            add("ERROR", "CHAIN_ID_MISMATCH", "chain_id 必须与当前创建的领域 ID 一致。", f"期望 {domain_id}，实际为 {chain_id or '<empty>'}。")

        schema = self._detect_schema(chain_data)
        metrics["schema"] = schema
        if schema != "layers":
            add(
                "ERROR",
                "NON_STANDARD_CHAIN_SCHEMA",
                "新领域必须使用标准 layers 产业链 JSON 结构。",
                "请使用 layers：layer 0 为根节点，layer 1 为子产业链，layer 2 为细分环节。legacy nodes 或 root-only JSON 不能作为新领域正式配置。",
            )

        nodes = self._iter_layer_nodes(chain_data)
        root_nodes = [node for node in nodes if int(node.get("_layer", -1)) == 0]
        subchain_nodes = [node for node in nodes if int(node.get("_layer", -1)) == 1]
        detail_nodes = [node for node in nodes if int(node.get("_layer", -1)) >= 2]
        tickers = self._collect_tickers(nodes)
        mapping_errors = self._mapping_format_errors(nodes)
        mapping_scope_errors: list[tuple[str, str, str]] = []
        for node in detail_nodes:
            node_id = str(node.get("id") or node.get("name") or "<unknown>").strip()
            raw_scope = resolve_mapping_scope(node)
            if not raw_scope:
                mapping_scope_errors.append(("MAPPING_SCOPE_MISSING", node_id, "必须声明 mapping_scope。"))
                continue
            if raw_scope not in MAPPING_SCOPE_VALUES:
                mapping_scope_errors.append(("MAPPING_SCOPE_INVALID", node_id, f"不支持的 mapping_scope：{raw_scope}"))
                continue
            stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
            if raw_scope != MAPPING_SCOPE_A_SHARE and (stocks.get("a_share") or node.get("a_share_tickers")):
                mapping_scope_errors.append(("REFERENCE_NODE_HAS_A_SHARE_MAPPING", node_id, "参考节点不得填写 stocks.a_share 或 a_share_tickers。"))
            if raw_scope != MAPPING_SCOPE_A_SHARE and not has_reference_evidence(node, raw_scope):
                mapping_scope_errors.append(("REFERENCE_EVIDENCE_MISSING", node_id, "参考节点必须提供 international_mapping、stocks.overseas、stocks.non_a_share 或 key_suppliers。"))

        mapping_required_nodes = [
            node for node in detail_nodes if resolve_mapping_scope(node) == MAPPING_SCOPE_A_SHARE
        ]
        mapped_nodes = [node for node in mapping_required_nodes if self._has_a_share_mapping(node)]
        supply_nodes = [node for node in detail_nodes if self._has_complete_supply_data(node)]
        scope_counts = {scope: 0 for scope in MAPPING_SCOPE_VALUES}
        for node in detail_nodes:
            scope = resolve_mapping_scope(node)
            if scope in scope_counts:
                scope_counts[scope] += 1

        metrics.update(
            {
                "node_count": len(nodes),
                "root_count": len(root_nodes),
                "subchain_count": len(subchain_nodes),
                "detail_node_count": len(detail_nodes),
                "ticker_count": len(tickers),
                "mapping_format_error_count": len(mapping_errors),
                "mapping_scope_error_count": len(mapping_scope_errors),
                "mapping_scope_counts": scope_counts,
                "mapping_required_detail_node_count": len(mapping_required_nodes),
                "reference_only_detail_node_count": len(detail_nodes) - len(mapping_required_nodes),
                "reference_only_nodes": [
                    str(node.get("id") or node.get("name") or "<unknown>")
                    for node in detail_nodes
                    if resolve_mapping_scope(node) != MAPPING_SCOPE_A_SHARE
                ],
                "mapped_detail_node_count": len(mapped_nodes),
                "supply_detail_node_count": len(supply_nodes),
                "mapping_coverage_pct": round(len(mapped_nodes) / len(mapping_required_nodes) * 100, 1) if mapping_required_nodes else 0.0,
                "supply_coverage_pct": round(len(supply_nodes) / len(detail_nodes) * 100, 1) if detail_nodes else 0.0,
                "history_effective_from": ((yaml_data.get("history") or {}).get("effective_from") if isinstance(yaml_data.get("history"), dict) else None),
            }
        )

        if len(root_nodes) != 1:
            add("ERROR", "ROOT_COUNT_INVALID", "产业链 JSON 必须且只能包含 1 个 layer 0 根节点。", f"当前根节点数量：{len(root_nodes)}。")
        if len(subchain_nodes) < self.min_top_level_subchains:
            add("ERROR", "SUBCHAIN_COUNT_TOO_FEW", "新领域一级子产业链数量不足。", f"至少需要 {self.min_top_level_subchains} 条，当前为 {len(subchain_nodes)} 条。")
        if len(nodes) < self.min_total_nodes:
            add("ERROR", "TOO_FEW_NODES_ERROR", "新领域产业链总节点数不足。", f"至少需要 {self.min_total_nodes} 个节点，当前为 {len(nodes)} 个。")
        if len(detail_nodes) < self.min_detail_nodes:
            add("ERROR", "TOO_FEW_DETAIL_NODES", "细分环节数量不足，无法支撑个股研究流程。", f"至少需要 {self.min_detail_nodes} 个细分环节，当前为 {len(detail_nodes)} 个。")

        generic_names = [str(node.get("name") or "").strip() for node in subchain_nodes if str(node.get("name") or "").strip() in self._generic_branch_names]
        if len(generic_names) >= max(3, len(subchain_nodes)):
            add("ERROR", "GENERIC_SUBCHAIN_NAMES", "一级子产业链名称过于泛化。", "请使用具体业务分支名称，不要只使用上游、中游、下游、市场等泛化词。")

        parent_errors = self._parent_errors(nodes)
        if parent_errors:
            add("ERROR", "INVALID_NODE_PARENT", "部分产业链节点引用了不存在的父节点。", "; ".join(parent_errors[:5]))

        if mapping_errors:
            add("ERROR", "A_SHARE_MAPPING_FORMAT_INVALID", "A \u80a1\u6620\u5c04\u683c\u5f0f\u4e0d\u89c4\u8303\u3002", "\uff1b".join(mapping_errors[:8]))

        for code, node_id, detail in mapping_scope_errors:
            add("ERROR", code, "产业链节点的映射范围不规范。", f"{node_id}: {detail}")

        if len(tickers) < self.min_tickers:
            add("ERROR", "NO_A_SHARE_MAPPING", "A 股映射覆盖不足，无法初始化股票池。", f"至少需要 {self.min_tickers} 个去重六位 A 股代码，当前为 {len(tickers)} 个。")
        if metrics["mapping_coverage_pct"] < self.min_mapping_coverage_pct:
            add("ERROR", "LOW_A_SHARE_MAPPING_COVERAGE", "具备 A 股映射的细分节点过少。", f"至少需要 {self.min_mapping_coverage_pct:.0f}% 覆盖率，当前为 {metrics['mapping_coverage_pct']:.1f}%。")
        if metrics["supply_coverage_pct"] < self.min_supply_coverage_pct:
            add("ERROR", "LOW_SUPPLY_DATA_COVERAGE", "具备完整 supply_data 的细分节点过少。", f"至少需要 {self.min_supply_coverage_pct:.0f}% 覆盖率，当前为 {metrics['supply_coverage_pct']:.1f}%。")

        try:
            graph, subchains = build_domain_global_graph(domain_id, chain_data)
            metrics["graph_node_count"] = len(graph.nodes)
            metrics["graph_edge_count"] = len(graph.edges)
            metrics["graph_subchain_count"] = len(subchains)
            if not graph.nodes:
                add("ERROR", "GRAPH_GENERATION_EMPTY", "图谱生成结果为空。")
            if len(subchains) < self.min_top_level_subchains:
                add("ERROR", "GRAPH_SUBCHAIN_COUNT_TOO_FEW", "生成后的图谱子产业链数量不足。", f"至少需要 {self.min_top_level_subchains} 条，当前为 {len(subchains)} 条。")
        except Exception as exc:
            add("ERROR", "GRAPH_GENERATION_FAILED", "图谱生成失败。", str(exc))

        return CreationGateResult(not any(issue.severity == "ERROR" for issue in issues), issues, metrics)

    def _detect_schema(self, chain_data: dict[str, Any]) -> str:
        if isinstance(chain_data.get("layers"), list):
            return "layers"
        if isinstance(chain_data.get("nodes"), list):
            return "nodes"
        if isinstance(((chain_data.get("structure") or {}).get("global_chain") or {}).get("children"), list):
            return "structure"
        if chain_data.get("children"):
            return "root_only"
        return "unknown"

    def _iter_layer_nodes(self, chain_data: dict[str, Any]) -> list[dict[str, Any]]:
        nodes: list[dict[str, Any]] = []
        for fallback_layer, layer in enumerate(chain_data.get("layers") or []):
            if not isinstance(layer, dict):
                continue
            layer_index = int(layer.get("layer", fallback_layer) or 0)
            for raw_node in layer.get("nodes") or []:
                if isinstance(raw_node, dict):
                    node = dict(raw_node)
                    node["_layer"] = layer_index
                    nodes.append(node)
        return nodes

    def _parent_errors(self, nodes: list[dict[str, Any]]) -> list[str]:
        ids = {str(node.get("id") or "").strip() for node in nodes if str(node.get("id") or "").strip()}
        errors: list[str] = []
        for node in nodes:
            node_id = str(node.get("id") or "").strip()
            layer_index = int(node.get("_layer", -1) or -1)
            parent = str(node.get("parent") or "").strip()
            if layer_index > 0 and not parent:
                errors.append(f"{node_id}: missing parent")
            elif parent and parent not in ids:
                errors.append(f"{node_id}: parent {parent} not found")
            for child in node.get("children") or []:
                child_id = str(child or "").strip()
                if child_id and child_id not in ids:
                    errors.append(f"{node_id}: child {child_id} not found")
        return errors

    def _collect_tickers(self, nodes: list[dict[str, Any]]) -> set[str]:
        tickers: set[str] = set()
        for node in nodes:
            for code in node.get("a_share_tickers") or []:
                text = str(code or "").strip()
                if re.fullmatch(r"\d{6}", text):
                    tickers.add(text)
        return tickers

    def _mapping_format_errors(self, nodes: list[dict[str, Any]]) -> list[str]:
        errors: list[str] = []
        for node in nodes:
            node_id = str(node.get("id") or node.get("name") or "<unknown>").strip()
            stocks = node.get("stocks") or {}
            overseas_markers = ("\u6e2f\u80a1", "\u7f8e\u80a1", ".HK", ".US", "ADR")
            names = [
                str(name or "").strip()
                for name in stocks.get("a_share") or []
                if str(name or "").strip() and not any(marker in str(name or "") for marker in overseas_markers)
            ]
            tickers = [str(code or "").strip() for code in node.get("a_share_tickers") or [] if str(code or "").strip()]
            invalid_tickers = [code for code in tickers if not re.fullmatch(r"\d{6}", code)]
            if invalid_tickers:
                errors.append(f"{node_id}: a_share_tickers \u53ea\u80fd\u586b\u5199\u516d\u4f4d\u80a1\u7968\u4ee3\u7801\uff0c\u53d1\u73b0 {', '.join(invalid_tickers[:3])}")
            if tickers and not names:
                errors.append(f"{node_id}: \u6709 a_share_tickers \u4f46\u7f3a\u5c11 stocks.a_share \u516c\u53f8\u540d")
            if names and tickers and len(names) != len(tickers):
                errors.append(f"{node_id}: stocks.a_share \u4e0e a_share_tickers \u6570\u91cf\u4e0d\u4e00\u81f4\uff0c\u65e0\u6cd5\u5f62\u6210 \u4ee3\u7801+\u516c\u53f8\u540d \u6620\u5c04")
            if any(re.fullmatch(r"\d{6}", name) for name in names):
                errors.append(f"{node_id}: stocks.a_share \u5e94\u586b\u5199\u516c\u53f8\u540d\uff0c\u4e0d\u5e94\u586b\u5199\u80a1\u7968\u4ee3\u7801")
        return errors

    def _has_a_share_mapping(self, node: dict[str, Any]) -> bool:
        stocks = node.get("stocks") or {}
        overseas_markers = ("\u6e2f\u80a1", "\u7f8e\u80a1", ".HK", ".US", "ADR")
        names = [
            str(name or "").strip()
            for name in stocks.get("a_share") or []
            if str(name or "").strip() and not any(marker in str(name or "") for marker in overseas_markers)
        ]
        tickers = [str(code or "").strip() for code in node.get("a_share_tickers") or []]
        valid_tickers = [code for code in tickers if re.fullmatch(r"\d{6}", code)]
        return bool(names) and bool(valid_tickers) and len(names) == len(valid_tickers)

    def _has_complete_supply_data(self, node: dict[str, Any]) -> bool:
        supply = node.get("supply_data") or {}
        if not isinstance(supply, dict):
            return False
        required = ("supply_gap_pct", "expansion_cycle_months", "price_change_6m")
        return all(isinstance(supply.get(key), (int, float)) for key in required)
