"""Shared granularity heuristics for domain chain configs and graph artifacts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.graph.standards import DEFAULT_GRANULARITY_PROFILE, DomainGraphProfile


@dataclass(frozen=True, slots=True)
class GranularityIssue:
    severity: str
    message: str
    detail: str = ""
    code: str = ""


def _iter_chain_nodes(chain_data: dict[str, Any]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []

    def append_node(node: dict[str, Any], layer_index: int, parent: str | None = None) -> None:
        node_id = str(node.get("id") or node.get("node_id") or node.get("name") or f"node_{len(nodes)}")
        nodes.append(
            {
                "id": node_id,
                "name": str(node.get("name") or node_id),
                "parent": str(node.get("parent") or parent) if (node.get("parent") or parent) else None,
                "children": [str(child) for child in node.get("children", []) or []],
                "layer_index": layer_index,
            }
        )

    if chain_data.get("layers"):
        for layer_index, layer in enumerate(chain_data.get("layers", []) or []):
            for node in layer.get("nodes", []) or []:
                append_node(node, layer_index)
        return nodes

    global_chain = ((chain_data.get("structure") or {}).get("global_chain") or {})
    children = global_chain.get("children") or []
    if children:
        root_id = str(global_chain.get("id") or chain_data.get("chain_id") or "global_chain")
        append_node(
            {
                "id": root_id,
                "name": global_chain.get("name") or chain_data.get("chain_name") or root_id,
                "children": [str(item.get("sub_chain_id") or item.get("id") or item.get("name")) for item in children],
            },
            0,
        )
        for subchain_index, subchain in enumerate(children, start=1):
            subchain_id = str(subchain.get("sub_chain_id") or subchain.get("id") or f"subchain_{subchain_index}")
            append_node(
                {
                    "id": subchain_id,
                    "name": subchain.get("name") or subchain_id,
                    "parent": root_id,
                    "children": [str(node.get("node_id") or node.get("id") or node.get("name")) for node in subchain.get("nodes", []) or []],
                },
                subchain_index,
            )
            for node in subchain.get("nodes", []) or []:
                append_node(node, subchain_index + 1, parent=subchain_id)
        return nodes

    for node in chain_data.get("nodes", []) or []:
        append_node(node, 0)
    return nodes


def _compute_depth(node_id: str, parent_by_id: dict[str, str | None], memo: dict[str, int]) -> int:
    if node_id in memo:
        return memo[node_id]
    parent_id = parent_by_id.get(node_id)
    if not parent_id or parent_id == node_id or parent_id not in parent_by_id:
        memo[node_id] = 0
        return 0
    memo[node_id] = _compute_depth(parent_id, parent_by_id, memo) + 1
    return memo[node_id]


def assess_chain_granularity(
    chain_data: dict[str, Any],
    *,
    domain_id: str = "",
    profile: DomainGraphProfile = DEFAULT_GRANULARITY_PROFILE,
) -> dict[str, Any]:
    nodes = _iter_chain_nodes(chain_data)
    if not nodes:
        return {
            "status": "warning",
            "metrics": {
                "domain_id": domain_id,
                "profile_name": profile.name,
                "profile_label": profile.label,
                "node_count": 0,
                "root_count": 0,
                "leaf_count": 0,
                "internal_count": 0,
                "max_depth": 0,
                "layer_count": 0,
                "top_level_branch_count": 0,
                "leaf_ratio": 0.0,
            },
            "issues": [
                GranularityIssue(
                    "WARNING",
                    "产业链还是空的。",
                    "至少补出主链、关键环节和代表节点后再进入后续流程。",
                    code="EMPTY_CHAIN",
                )
            ],
        }

    node_ids = {node["id"] for node in nodes}
    parent_by_id = {node["id"]: node["parent"] for node in nodes}
    child_map: dict[str, set[str]] = {node["id"]: set() for node in nodes}
    for node in nodes:
        parent_id = node["parent"]
        if parent_id and parent_id in child_map:
            child_map[parent_id].add(node["id"])
        for child_id in node["children"]:
            if child_id in node_ids:
                child_map[node["id"]].add(child_id)

    root_ids = [
        node["id"]
        for node in nodes
        if not parent_by_id.get(node["id"]) or parent_by_id[node["id"]] not in node_ids
    ]
    if len(root_ids) == 1:
        top_level_branch_count = len(child_map.get(root_ids[0], set()))
    else:
        top_level_branch_count = len(root_ids)

    leaf_count = sum(1 for node in nodes if not child_map.get(node["id"]))
    internal_count = len(nodes) - leaf_count
    layer_count = len({int(node["layer_index"]) for node in nodes})
    depth_cache: dict[str, int] = {}
    max_depth = max(_compute_depth(node["id"], parent_by_id, depth_cache) for node in nodes)
    leaf_ratio = round(leaf_count / len(nodes), 4) if nodes else 0.0

    issues: list[GranularityIssue] = []
    if len(nodes) < profile.min_nodes_error:
        issues.append(
            GranularityIssue(
                "ERROR",
                "节点数量过少，当前产业链还不可用。",
                f"建议至少补到 {profile.min_nodes_warning} 个节点，并覆盖至少 3 个关键环节。",
                code="TOO_FEW_NODES_ERROR",
            )
        )
    elif len(nodes) < profile.min_nodes_warning:
        issues.append(
            GranularityIssue(
                "WARNING",
                "节点数量偏少。",
                f"建议补到 {profile.min_nodes_warning} 个节点以上，便于后续工作台导航和研究映射。",
                code="TOO_FEW_NODES_WARNING",
            )
        )

    if top_level_branch_count < profile.min_top_level_subchains:
        issues.append(
            GranularityIssue(
                "WARNING",
                "一级子产业链数量不足。",
                f"当前至少应补齐到 {profile.min_top_level_subchains} 条一级子产业链。",
                code="TOO_FEW_TOP_LEVEL_SUBCHAINS",
            )
        )

    if max_depth < profile.min_depth:
        issues.append(
            GranularityIssue(
                "WARNING",
                "层级深度偏浅。",
                "建议形成 全局链路 -> 子产业链 -> 关键节点 的 3 层结构。",
                code="SHALLOW_DEPTH",
            )
        )

    if internal_count < profile.min_internal_nodes and len(nodes) >= profile.dense_graph_threshold:
        issues.append(
            GranularityIssue(
                "WARNING",
                "中间承接节点偏少。",
                "建议增加加工、制造、材料或设备等中间环节。",
                code="TOO_FEW_INTERNAL_NODES",
            )
        )

    if leaf_ratio > profile.max_leaf_ratio_warning and len(nodes) >= profile.leaf_ratio_min_node_count:
        issues.append(
            GranularityIssue(
                "WARNING",
                "叶子节点占比过高。",
                "建议增加能承接上下游关系的中间节点，避免结构过散。",
                code="HIGH_LEAF_RATIO",
            )
        )

    status = "error" if any(issue.severity == "ERROR" for issue in issues) else "warning" if issues else "ok"
    metrics = {
        "domain_id": domain_id,
        "profile_name": profile.name,
        "profile_label": profile.label,
        "node_count": len(nodes),
        "root_count": len(root_ids),
        "leaf_count": leaf_count,
        "internal_count": internal_count,
        "max_depth": max_depth,
        "layer_count": layer_count,
        "top_level_branch_count": top_level_branch_count,
        "leaf_ratio": leaf_ratio,
    }
    return {"status": status, "metrics": metrics, "issues": issues}
