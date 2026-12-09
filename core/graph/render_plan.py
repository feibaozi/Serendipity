"""Pure render planning helpers for graph visualization components."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

from core.graph.schema import GraphEdge, GraphNode, GraphPayload
from core.graph.view_models import build_subchain_color_map, build_subchain_label_map

VALID_DENSITY_MODES = {"overview", "key", "all"}


@dataclass(slots=True)
class GraphRenderPlan:
    source_graph: GraphPayload
    display_graph: GraphPayload
    subchains: list
    color_map: dict[str, str]
    label_map: dict[str, str]
    layout_mode: str
    density_mode: str
    search_query: str = ""
    focus_subchain_id: Optional[str] = None
    focus_node_id: Optional[str] = None
    matched_node_id: Optional[str] = None
    warnings: list[str] = field(default_factory=list)

    @property
    def effective_focus_node_id(self) -> Optional[str]:
        return self.matched_node_id or self.focus_node_id

    @property
    def node_count(self) -> int:
        return len(self.display_graph.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.display_graph.edges)

    @property
    def node_by_id(self) -> dict[str, GraphNode]:
        return {node.id: node for node in self.display_graph.nodes}

    def selected_node(self, selected_node_id: Optional[str] = None) -> Optional[GraphNode]:
        node_id = selected_node_id or self.effective_focus_node_id
        return self.node_by_id.get(node_id or "")

    def adjacent_nodes(self, node_id: Optional[str]) -> dict[str, list[GraphNode]]:
        if not node_id:
            return {"upstream": [], "downstream": []}
        node_by_id = self.node_by_id
        upstream_ids = [edge.source for edge in self.display_graph.edges if edge.target == node_id]
        downstream_ids = [edge.target for edge in self.display_graph.edges if edge.source == node_id]
        return {
            "upstream": [node_by_id[item] for item in upstream_ids if item in node_by_id],
            "downstream": [node_by_id[item] for item in downstream_ids if item in node_by_id],
        }


def node_layer_index(node: GraphNode) -> int:
    try:
        return int((node.metadata or {}).get("layer_index", 99))
    except (TypeError, ValueError):
        return 99


def clone_graph_with_nodes(graph: GraphPayload, node_ids: set[str], metadata_patch: Optional[dict] = None) -> GraphPayload:
    metadata = dict(graph.metadata or {})
    if metadata_patch:
        metadata.update(metadata_patch)
    nodes = [node for node in graph.nodes if node.id in node_ids]
    edges = [edge for edge in graph.edges if edge.source in node_ids and edge.target in node_ids]
    return GraphPayload(
        graph_id=graph.graph_id,
        domain_id=graph.domain_id,
        scope=graph.scope,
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
        title=graph.title,
        version=graph.version,
        metadata=metadata,
        created_at=graph.created_at,
    )


def is_key_node(node: GraphNode) -> bool:
    return bool(node.tickers or node.tags or node_layer_index(node) <= 1)


def _source_node_id(node: GraphNode) -> str:
    return str((node.metadata or {}).get("source_node_id") or node.id)


def _parent_source_id(node: GraphNode) -> str:
    return str((node.metadata or {}).get("parent_source_id") or "")


def _include_ancestor_nodes(graph: GraphPayload, node_ids: set[str]) -> set[str]:
    source_to_node = {_source_node_id(node): node for node in graph.nodes}
    node_by_id = {node.id: node for node in graph.nodes}
    expanded = set(node_ids)
    for node_id in list(node_ids):
        node = node_by_id.get(node_id)
        parent_source_id = _parent_source_id(node) if node is not None else ""
        visited: set[str] = set()
        while parent_source_id and parent_source_id not in visited:
            visited.add(parent_source_id)
            parent = source_to_node.get(parent_source_id)
            if parent is None:
                break
            expanded.add(parent.id)
            parent_source_id = _parent_source_id(parent)
    return expanded


def filter_graph_by_density(graph: GraphPayload, density_mode: str) -> GraphPayload:
    mode = str(density_mode or "all")
    if mode not in VALID_DENSITY_MODES:
        mode = "all"
    if mode == "all" or graph.scope != "global" or len(graph.nodes) <= 12:
        return graph

    required_ids = {node.id for node in graph.nodes if node_layer_index(node) <= 1}
    detail_by_subchain: dict[str, list[GraphNode]] = defaultdict(list)
    for node in graph.nodes:
        if node_layer_index(node) >= 2:
            detail_by_subchain[node.subchain_id or ""].append(node)

    for _subchain_id, nodes in detail_by_subchain.items():
        ranked = sorted(nodes, key=lambda item: (not is_key_node(item), -len(item.tickers), item.label))
        limit = 1 if mode == "overview" else 3
        selected = ranked[:limit]
        if mode == "key":
            selected = [node for node in ranked if is_key_node(node)][:limit] or ranked[:1]
        required_ids.update(node.id for node in selected)

    required_ids = _include_ancestor_nodes(graph, required_ids)
    filtered = clone_graph_with_nodes(graph, required_ids, {"display_density": mode})
    return filtered if filtered.nodes else graph


def find_matching_node_id(graph: GraphPayload, query: str) -> Optional[str]:
    needle = str(query or "").strip().lower()
    if not needle:
        return None
    for node in graph.nodes:
        haystack = " ".join([node.id, node.label, " ".join(node.tickers), " ".join(node.tags)]).lower()
        if needle in haystack:
            return node.id
    return None


def has_standard_overview_shape(graph: GraphPayload) -> bool:
    roots = [node for node in graph.nodes if node_layer_index(node) == 0]
    first_level = [node for node in graph.nodes if node_layer_index(node) == 1]
    detail_nodes = [node for node in graph.nodes if node_layer_index(node) >= 2]
    if len(roots) != 1 or len(first_level) < 2 or not detail_nodes:
        return False

    source_to_node = {str((node.metadata or {}).get("source_node_id") or node.id): node for node in graph.nodes}
    first_level_source_ids = {str((node.metadata or {}).get("source_node_id") or node.id) for node in first_level}

    for node in detail_nodes:
        parent_id = str((node.metadata or {}).get("parent_source_id") or "")
        visited: set[str] = set()
        resolved = False
        while parent_id and parent_id not in visited:
            visited.add(parent_id)
            if parent_id in first_level_source_ids:
                resolved = True
                break
            parent_node = source_to_node.get(parent_id)
            if parent_node is None:
                break
            parent_id = str((parent_node.metadata or {}).get("parent_source_id") or "")
        if not resolved:
            return False
    return True


def resolve_layout_mode(graph: GraphPayload, focus_subchain_id: Optional[str]) -> str:
    if graph.scope == "global" and focus_subchain_id is None and has_standard_overview_shape(graph):
        return "standard_global_overview"
    if not graph.edges:
        return "node_grid"
    if graph.scope == "subchain":
        return "subchain_dag"
    if graph.scope == "project":
        return "project_dag"
    return "dag"


def normalize_density_mode(value: str) -> str:
    mode = str(value or "all")
    return mode if mode in VALID_DENSITY_MODES else "all"


def build_graph_render_plan(
    graph: GraphPayload,
    subchains: list,
    *,
    focus_subchain_id: Optional[str] = None,
    focus_node_id: Optional[str] = None,
    density_mode: str = "all",
    search_query: str = "",
) -> GraphRenderPlan:
    normalized_density = normalize_density_mode(density_mode)
    display_graph = filter_graph_by_density(graph, normalized_density)
    matched_node_id = find_matching_node_id(display_graph, search_query)
    warnings: list[str] = []
    if search_query and not matched_node_id:
        warnings.append("search_no_match")

    return GraphRenderPlan(
        source_graph=graph,
        display_graph=display_graph,
        subchains=subchains,
        color_map=build_subchain_color_map(subchains),
        label_map=build_subchain_label_map(subchains),
        layout_mode=resolve_layout_mode(display_graph, focus_subchain_id),
        density_mode=normalized_density,
        search_query=str(search_query or ""),
        focus_subchain_id=focus_subchain_id,
        focus_node_id=focus_node_id,
        matched_node_id=matched_node_id,
        warnings=warnings,
    )
