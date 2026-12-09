"""View-model helpers for graph navigation and filtered graph slices."""

from __future__ import annotations

from typing import Any, Optional

from core.graph.schema import GraphEdge, GraphNode, GraphPayload
from core.graph.storage import load_domain_graph_artifacts, load_project_chain_snapshot

COLOR_KEY_MAP = {
    "amber": "#f59e0b",
    "blue": "#3b82f6",
    "cyan": "#06b6d4",
    "emerald": "#10b981",
    "green": "#22c55e",
    "indigo": "#6366f1",
    "lime": "#84cc16",
    "orange": "#f97316",
    "pink": "#ec4899",
    "purple": "#8b5cf6",
    "red": "#ef4444",
    "rose": "#f43f5e",
    "sky": "#0ea5e9",
    "slate": "#64748b",
    "teal": "#14b8a6",
    "violet": "#7c3aed",
    "yellow": "#eab308",
}

FALLBACK_COLORS = [
    "#3b82f6",
    "#10b981",
    "#f59e0b",
    "#8b5cf6",
    "#ef4444",
    "#14b8a6",
    "#ec4899",
    "#0ea5e9",
]


def graph_from_payload(payload: Any) -> Optional[GraphPayload]:
    if payload is None:
        return None
    if isinstance(payload, GraphPayload):
        return payload
    if isinstance(payload, dict):
        return GraphPayload.from_dict(payload)
    raise TypeError(f"unsupported graph payload type: {type(payload)!r}")


def build_subchain_color_map(subchains: list) -> dict[str, str]:
    color_map: dict[str, str] = {}
    for index, subchain in enumerate(subchains):
        color_key = getattr(subchain, "color_key", "") or ""
        color_map[subchain.subchain_id] = COLOR_KEY_MAP.get(
            color_key,
            FALLBACK_COLORS[index % len(FALLBACK_COLORS)],
        )
    return color_map


def build_subchain_label_map(subchains: list) -> dict[str, str]:
    return {
        subchain.subchain_id: str(getattr(subchain, "label", "") or subchain.subchain_id)
        for subchain in subchains
    }


def filter_graph_by_node_ids(
    graph: GraphPayload,
    node_ids: set[str],
    *,
    scope: Optional[str] = None,
    title: Optional[str] = None,
    metadata_patch: Optional[dict[str, Any]] = None,
) -> GraphPayload:
    nodes = [node for node in graph.nodes if node.id in node_ids]
    edges = [edge for edge in graph.edges if edge.source in node_ids and edge.target in node_ids]
    metadata = dict(graph.metadata or {})
    if metadata_patch:
        metadata.update(metadata_patch)
    return GraphPayload(
        graph_id=graph.graph_id,
        domain_id=graph.domain_id,
        scope=scope or graph.scope,
        nodes=[
            GraphNode(
                id=node.id,
                label=node.label,
                kind=node.kind,
                subchain_id=node.subchain_id,
                tickers=list(node.tickers),
                tags=list(node.tags),
                confidence=node.confidence,
                metadata=dict(node.metadata or {}),
            )
            for node in nodes
        ],
        edges=[
            GraphEdge(
                source=edge.source,
                target=edge.target,
                relation=edge.relation,
                weight=edge.weight,
                confidence=edge.confidence,
                metadata=dict(edge.metadata or {}),
            )
            for edge in edges
        ],
        title=title or graph.title,
        version=graph.version,
        metadata=metadata,
        created_at=graph.created_at,
    )


def slice_graph_by_subchain(
    graph: GraphPayload,
    subchain_id: Optional[str],
    *,
    include_context: bool = True,
) -> GraphPayload:
    if not subchain_id:
        return graph
    node_ids = {
        node.id
        for node in graph.nodes
        if node.subchain_id == subchain_id
        or node.metadata.get("subchain_id") == subchain_id
    }
    if not node_ids:
        return graph

    if include_context:
        source_to_node_id = {
            str(node.metadata.get("source_node_id") or node.id): node.id
            for node in graph.nodes
        }
        node_by_id = {node.id: node for node in graph.nodes}
        for node_id in list(node_ids):
            cursor = node_by_id.get(node_id)
            visited: set[str] = set()
            while cursor is not None:
                parent_source_id = str(cursor.metadata.get("parent_source_id") or "")
                if not parent_source_id or parent_source_id in visited:
                    break
                visited.add(parent_source_id)
                parent_node_id = source_to_node_id.get(parent_source_id)
                if not parent_node_id:
                    break
                node_ids.add(parent_node_id)
                cursor = node_by_id.get(parent_node_id)

    return filter_graph_by_node_ids(
        graph,
        node_ids,
        scope="subchain",
        title=f"{graph.title} / " + "\u5b50\u4ea7\u4e1a\u94fe",
        metadata_patch={"focus_subchain_id": subchain_id, "includes_context": include_context},
    )


def graph_focus_keys(graph: Optional[GraphPayload]) -> dict[str, set[str]]:
    if graph is None:
        return {"node_ids": set(), "source_node_ids": set(), "labels": set()}
    node_ids = {node.id for node in graph.nodes}
    source_node_ids = {
        str(node.metadata.get("source_node_id"))
        for node in graph.nodes
        if node.metadata.get("source_node_id")
    }
    labels = {node.label for node in graph.nodes if node.label}
    return {
        "node_ids": node_ids,
        "source_node_ids": source_node_ids,
        "labels": labels,
    }


def load_graph_workspace(
    domain_id: str,
    *,
    graph_root=None,
    project_chain_id: Optional[str] = None,
) -> dict[str, Any]:
    try:
        manifest, global_graph, subchains = load_domain_graph_artifacts(domain_id, root=graph_root)
    except FileNotFoundError:
        return {
            "available": False,
            "domain_id": domain_id,
            "manifest": None,
            "global_graph": None,
            "subchains": [],
            "subchain_lookup": {},
            "subchain_color_map": {},
            "project_graph": None,
        }

    project_graph = None
    if project_chain_id:
        project_graph = graph_from_payload(load_project_chain_snapshot(project_chain_id))

    subchain_lookup = {item.subchain_id: item for item in subchains}
    subchain_color_map = build_subchain_color_map(subchains)
    return {
        "available": True,
        "domain_id": domain_id,
        "manifest": manifest,
        "global_graph": global_graph,
        "subchains": subchains,
        "subchain_lookup": subchain_lookup,
        "subchain_color_map": subchain_color_map,
        "project_graph": project_graph,
    }
