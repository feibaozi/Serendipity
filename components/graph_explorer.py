"""Reusable graph rendering helpers for Streamlit pages."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from math import ceil, sqrt
from typing import Optional

import plotly.graph_objects as go
import streamlit as st

from core.graph.render_plan import (
    GraphRenderPlan,
    build_graph_render_plan,
    filter_graph_by_density as plan_filter_graph_by_density,
    find_matching_node_id as plan_find_matching_node_id,
    has_standard_overview_shape as plan_has_standard_overview_shape,
    node_layer_index as plan_node_layer_index,
)
from core.graph.schema import GraphEdge, GraphNode, GraphPayload
from core.graph.view_models import build_subchain_color_map, build_subchain_label_map
from core.stock.stock_resolver import is_a_share_code, resolve_a_share_name, resolve_a_share_ticker


@dataclass(slots=True)
class GraphPanelResult:
    selected_subchain_id: Optional[str]
    selected_node_id: Optional[str]
    matched_node_id: Optional[str]
    density_mode: str
    search_query: str
    plan: GraphRenderPlan

    @property
    def active_node_id(self) -> Optional[str]:
        return self.matched_node_id or self.selected_node_id or self.plan.effective_focus_node_id


def _hex_to_rgba(value: str, alpha: float) -> str:
    raw = str(value or "").lstrip("#")
    if len(raw) != 6:
        return f"rgba(100, 116, 139, {alpha})"
    red = int(raw[0:2], 16)
    green = int(raw[2:4], 16)
    blue = int(raw[4:6], 16)
    return f"rgba({red}, {green}, {blue}, {alpha})"


_FALLBACK_SUBCHAIN_COLORS = [
    "#2563eb",
    "#16a34a",
    "#dc2626",
    "#9333ea",
    "#ea580c",
    "#0891b2",
    "#be123c",
    "#4f46e5",
    "#65a30d",
    "#c2410c",
]


def _stable_color_for_key(value: str) -> str:
    text = str(value or "")
    if not text:
        return "#64748b"
    index = sum((idx + 1) * ord(ch) for idx, ch in enumerate(text)) % len(_FALLBACK_SUBCHAIN_COLORS)
    return _FALLBACK_SUBCHAIN_COLORS[index]


def _resolve_subchain_color_map(graph: GraphPayload, subchains: list) -> dict[str, str]:
    color_map = dict(build_subchain_color_map(subchains))
    for node in graph.nodes:
        subchain_id = node.subchain_id or ""
        if subchain_id and subchain_id not in color_map:
            color_map[subchain_id] = _stable_color_for_key(subchain_id)
    return color_map


def _enrich_graph_edges_for_display(graph: GraphPayload) -> GraphPayload:
    if not graph.nodes:
        return graph
    source_to_node_id = {_source_node_id(node): node.id for node in graph.nodes}
    existing = {(edge.source, edge.target) for edge in graph.edges}
    inferred_edges: list[GraphEdge] = []
    for node in graph.nodes:
        parent_source_id = _parent_source_id(node)
        parent_node_id = source_to_node_id.get(parent_source_id)
        if not parent_node_id or parent_node_id == node.id or (parent_node_id, node.id) in existing:
            continue
        inferred_edges.append(
            GraphEdge(
                source=parent_node_id,
                target=node.id,
                relation="parent_child",
                weight=0.6,
                confidence=0.65,
                metadata={"inferred_for_display": True},
            )
        )
        existing.add((parent_node_id, node.id))
    if not inferred_edges:
        return graph
    metadata = dict(graph.metadata or {})
    metadata["inferred_display_edge_count"] = len(inferred_edges)
    return GraphPayload(
        graph_id=graph.graph_id,
        domain_id=graph.domain_id,
        scope=graph.scope,
        nodes=list(graph.nodes),
        edges=list(graph.edges) + inferred_edges,
        title=graph.title,
        version=graph.version,
        metadata=metadata,
        created_at=graph.created_at,
    )


def _resolve_graph_density(graph: GraphPayload) -> tuple[int, int, int]:
    if not graph.nodes:
        return 0, 0, 0
    if not graph.edges:
        columns = min(6, max(2, ceil(sqrt(len(graph.nodes) * 1.6))))
        rows = ceil(len(graph.nodes) / columns)
        return len(graph.nodes), rows, columns
    depths = _compute_depths(graph)
    grouped: dict[int, int] = defaultdict(int)
    for node in graph.nodes:
        grouped[depths.get(node.id, 0)] += 1
    return len(graph.nodes), max(grouped.values(), default=0), len(grouped)


def _resolve_graph_height(graph: GraphPayload, requested_height: int) -> int:
    node_count, max_lane_count, depth_count = _resolve_graph_density(graph)
    if node_count <= 0:
        return requested_height
    lane_height = 190 + max_lane_count * 68
    total_height = 340 + int(sqrt(node_count) * 58)
    depth_height = 320 + max(depth_count - 3, 0) * 56
    return min(max(int(requested_height), lane_height, total_height, depth_height), 1480)


def _resolve_marker_size(max_lane_count: int) -> tuple[int, int, int]:
    if max_lane_count >= 18:
        return 22, 28, 11
    if max_lane_count >= 11:
        return 24, 30, 12
    return 28, 34, 13


def _compute_depths(graph: GraphPayload) -> dict[str, int]:
    indegree = {node.id: 0 for node in graph.nodes}
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in graph.edges:
        if edge.source not in indegree or edge.target not in indegree:
            continue
        outgoing[edge.source].append(edge.target)
        indegree[edge.target] += 1

    roots = [node_id for node_id, degree in indegree.items() if degree == 0] or [graph.nodes[0].id]
    queue = deque((node_id, 0) for node_id in roots)
    depths: dict[str, int] = {}

    while queue:
        node_id, depth = queue.popleft()
        if node_id in depths and depths[node_id] >= depth:
            continue
        depths[node_id] = depth
        for target_id in outgoing.get(node_id, []):
            queue.append((target_id, depth + 1))

    fallback_depth = max(depths.values(), default=0) + 1
    for node in graph.nodes:
        if node.id not in depths:
            depths[node.id] = fallback_depth
    return depths




def _node_layer_index(node: GraphNode) -> int:
    return plan_node_layer_index(node)


def _has_standard_overview_shape(graph: GraphPayload) -> bool:
    return plan_has_standard_overview_shape(graph)


def _use_standard_global_overview(graph: GraphPayload, focus_subchain_id: Optional[str], focus_node_id: Optional[str]) -> bool:
    return (
        graph.scope == "global"
        and focus_subchain_id is None
        and _has_standard_overview_shape(graph)
    )


def _build_global_overview_graph(graph: GraphPayload) -> GraphPayload:
    metadata = dict(graph.metadata or {})
    metadata.update(
        {
            "display_mode": "standard_global_overview",
            "source_node_count": len(graph.nodes),
            "source_edge_count": len(graph.edges),
        }
    )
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
            for node in graph.nodes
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
            for edge in graph.edges
        ],
        title=graph.title,
        version=graph.version,
        metadata=metadata,
        created_at=graph.created_at,
    )


def _wrap_label(label: str, width: int = 8) -> str:
    text = str(label or "")
    if len(text) <= width:
        return text
    return "<br>".join(text[index:index + width] for index in range(0, len(text), width))


def _subchain_order_map(subchains: list) -> dict[str, int]:
    return {item.subchain_id: index for index, item in enumerate(subchains)}


def _subchain_display_name(node: GraphNode, label_map: dict[str, str]) -> str:
    subchain_id = node.subchain_id or ""
    return label_map.get(subchain_id) or str((node.metadata or {}).get("subchain_label") or subchain_id or "--")


def _source_node_id(node: GraphNode) -> str:
    return str((node.metadata or {}).get("source_node_id") or node.id)


def _parent_source_id(node: GraphNode) -> str:
    return str((node.metadata or {}).get("parent_source_id") or "")


def _ordered_subchain_ids(graph: GraphPayload, subchains: list) -> list[str]:
    configured = [item.subchain_id for item in subchains if getattr(item, "subchain_id", None)]
    seen: set[str] = set()
    ordered: list[str] = []
    for subchain_id in configured:
        if subchain_id and subchain_id not in seen and any(node.subchain_id == subchain_id for node in graph.nodes):
            ordered.append(subchain_id)
            seen.add(subchain_id)
    for node in sorted(graph.nodes, key=lambda item: (_node_layer_index(item), item.label)):
        subchain_id = node.subchain_id or ""
        if subchain_id and subchain_id not in seen and _node_layer_index(node) > 0:
            ordered.append(subchain_id)
            seen.add(subchain_id)
    return ordered


def _lane_ranges(lane_ids: list[str]) -> dict[str, tuple[float, float, float]]:
    if not lane_ids:
        return {}
    top = 0.96
    bottom = 0.04
    gap = 0.026 if len(lane_ids) <= 5 else 0.016
    usable = top - bottom - gap * max(len(lane_ids) - 1, 0)
    lane_height = max(0.035, usable / len(lane_ids))
    ranges: dict[str, tuple[float, float, float]] = {}
    cursor = top
    for lane_id in lane_ids:
        lane_top = cursor
        lane_bottom = cursor - lane_height
        center = (lane_top + lane_bottom) / 2
        ranges[lane_id] = (lane_bottom, lane_top, center)
        cursor = lane_bottom - gap
    return ranges


def _spread_values(count: int, lower: float, upper: float) -> list[float]:
    if count <= 0:
        return []
    if count == 1:
        return [(lower + upper) / 2]
    padding = min(0.035, max((upper - lower) * 0.12, 0.008))
    low = lower + padding
    high = upper - padding
    if high <= low:
        low, high = lower, upper
    return [high - ((high - low) * index / max(count - 1, 1)) for index in range(count)]


def _hierarchical_sort_key(node: GraphNode, parent_y: dict[str, float]) -> tuple[float, int, str]:
    parent = _parent_source_id(node)
    return (parent_y.get(parent, 0.5), _node_layer_index(node), node.label)


def _build_lane_background_shapes(
    graph: GraphPayload,
    subchains: list,
    *,
    x0: float = 0.16,
    x1: float = 0.98,
) -> list[dict]:
    lane_ids = _ordered_subchain_ids(graph, subchains)
    if len(lane_ids) <= 1:
        return []
    ranges = _lane_ranges(lane_ids)
    color_map = _resolve_subchain_color_map(graph, subchains)
    shapes: list[dict] = []
    for lane_id in lane_ids:
        lower, upper, _center = ranges[lane_id]
        shapes.append(
            {
                "type": "rect",
                "xref": "x",
                "yref": "y",
                "x0": x0,
                "x1": x1,
                "y0": lower,
                "y1": upper,
                "layer": "below",
                "line": {"width": 0},
                "fillcolor": _hex_to_rgba(color_map.get(lane_id, "#64748b"), 0.055),
            }
        )
    return shapes


def _build_layered_lane_positions(
    graph: GraphPayload,
    subchains: list,
    *,
    root_x: float = 0.07,
    right_x: float = 0.93,
) -> tuple[dict[str, float], dict[str, float]]:
    depths = _compute_depths(graph)
    max_depth = max(depths.values(), default=0)
    x_positions: dict[str, float] = {}
    y_positions: dict[str, float] = {}
    source_by_node_id = {_source_node_id(node): node.id for node in graph.nodes}
    root_nodes = [node for node in graph.nodes if depths.get(node.id, 0) == 0 or _node_layer_index(node) == 0]
    lane_ids = _ordered_subchain_ids(graph, subchains)
    lane_map = _lane_ranges(lane_ids)

    for root_index, node in enumerate(root_nodes):
        x_positions[node.id] = root_x
        y_positions[node.id] = 0.5 if len(root_nodes) == 1 else _spread_values(len(root_nodes), 0.32, 0.68)[root_index]

    if not lane_ids:
        grouped: dict[int, list[GraphNode]] = defaultdict(list)
        for node in graph.nodes:
            grouped[depths.get(node.id, 0)].append(node)
        for depth, nodes in grouped.items():
            ordered = sorted(nodes, key=lambda item: item.label)
            y_values = _spread_values(len(ordered), 0.08, 0.92)
            x = root_x if max_depth == 0 else root_x + ((right_x - root_x) * depth / max(max_depth, 1))
            for node, y in zip(ordered, y_values):
                x_positions.setdefault(node.id, x)
                y_positions.setdefault(node.id, y)
        return x_positions, y_positions

    nodes_by_lane_depth: dict[tuple[str, int], list[GraphNode]] = defaultdict(list)
    for node in graph.nodes:
        if node.id in x_positions:
            continue
        lane_id = node.subchain_id or ""
        if lane_id not in lane_map:
            lane_id = lane_ids[0]
        nodes_by_lane_depth[(lane_id, depths.get(node.id, 0))].append(node)

    for lane_id in lane_ids:
        lower, upper, center = lane_map[lane_id]
        lane_depths = sorted({depth for (candidate_lane, depth) in nodes_by_lane_depth if candidate_lane == lane_id})
        for depth in lane_depths:
            nodes = nodes_by_lane_depth[(lane_id, depth)]
            parent_y = {
                _source_node_id(candidate): y_positions[candidate.id]
                for candidate in graph.nodes
                if candidate.id in y_positions
            }
            ordered = sorted(nodes, key=lambda item: _hierarchical_sort_key(item, parent_y))
            y_values = _spread_values(len(ordered), lower, upper)
            x = root_x if max_depth == 0 else root_x + ((right_x - root_x) * depth / max(max_depth, 1))
            if depth == 1:
                y_values = [center] if len(ordered) == 1 else y_values
            for node, y in zip(ordered, y_values):
                x_positions[node.id] = x
                y_positions[node.id] = y

    for node in graph.nodes:
        if node.id not in x_positions:
            x_positions[node.id] = right_x
            y_positions[node.id] = 0.5
    return x_positions, y_positions


def _filter_graph_by_density(graph: GraphPayload, density_mode: str) -> GraphPayload:
    return plan_filter_graph_by_density(graph, density_mode)


def _find_matching_node_id(graph: GraphPayload, query: str) -> Optional[str]:
    return plan_find_matching_node_id(graph, query)


def _build_standard_overview_figure(
    graph: GraphPayload,
    subchains: list,
    *,
    focus_node_id: Optional[str] = None,
    height: int = 440,
) -> go.Figure:
    actual_height = max(_resolve_graph_height(graph, height), 620)
    color_map = _resolve_subchain_color_map(graph, subchains)
    label_map = build_subchain_label_map(subchains)
    x_positions, y_positions = _build_layered_lane_positions(
        graph,
        subchains,
        root_x=0.08,
        right_x=0.92,
    )

    positioned_ids = set(x_positions)
    edge_x: list[float | None] = []
    edge_y: list[float | None] = []
    for edge in graph.edges:
        if edge.source not in positioned_ids or edge.target not in positioned_ids:
            continue
        edge_x.extend([x_positions[edge.source], x_positions[edge.target], None])
        edge_y.extend([y_positions[edge.source], y_positions[edge.target], None])

    ordered_nodes = [node for node in graph.nodes if node.id in positioned_ids]
    node_x = [x_positions[node.id] for node in ordered_nodes]
    node_y = [y_positions[node.id] for node in ordered_nodes]
    node_labels = [_wrap_label(node.label, 9 if _node_layer_index(node) <= 1 else 8) for node in ordered_nodes]
    node_custom = [
        [
            node.kind,
            _subchain_display_name(node, label_map),
            _format_node_mapping_preview(node),
        ]
        for node in ordered_nodes
    ]
    node_colors = []
    node_sizes = []
    for node in ordered_nodes:
        if node.id == focus_node_id:
            node_colors.append(_hex_to_rgba("#0f172a", 0.96))
            node_sizes.append(42)
        elif _node_layer_index(node) == 0:
            node_colors.append(_hex_to_rgba("#0f172a", 0.92))
            node_sizes.append(38)
        else:
            base_color = color_map.get(node.subchain_id or "", "#64748b")
            node_colors.append(_hex_to_rgba(base_color, 0.88 if _node_layer_index(node) == 1 else 0.72))
            node_sizes.append(32 if _node_layer_index(node) == 1 else 24)

    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=edge_x,
            y=edge_y,
            mode="lines",
            line=dict(color="rgba(148, 163, 184, 0.32)", width=1.3),
            hoverinfo="skip",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            text=node_labels,
            textposition="bottom center",
            customdata=node_custom,
            hovertemplate="<b>%{text}</b><br>类型: %{customdata[0]}<br>子产业链: %{customdata[1]}<br>关联标的: %{customdata[2]}<extra></extra>",
            marker=dict(
                size=node_sizes,
                color=node_colors,
                line=dict(color="rgba(15, 23, 42, 0.22)", width=1),
            ),
        )
    )
    figure.update_xaxes(visible=False, range=[0, 1])
    figure.update_yaxes(visible=False, range=[0, 1])
    figure.update_layout(
        height=actual_height,
        margin=dict(l=18, r=18, t=28, b=36),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=12, color="#0f172a"),
        showlegend=False,
        shapes=_build_lane_background_shapes(graph, subchains, x0=0.18),
    )
    return figure

def _build_node_only_figure(
    graph: GraphPayload,
    subchains: list,
    *,
    focus_subchain_id: Optional[str] = None,
    focus_node_id: Optional[str] = None,
    height: int = 440,
) -> go.Figure:
    color_map = _resolve_subchain_color_map(graph, subchains)
    label_map = build_subchain_label_map(subchains)
    ordered_nodes = list(graph.nodes)
    count = len(ordered_nodes)
    actual_height = _resolve_graph_height(graph, height)
    if count == 1:
        x_positions = [0.5]
        y_positions = [0.5]
    else:
        columns = min(6, max(2, ceil(sqrt(count * 1.6))))
        rows = ceil(count / columns)
        x_positions = []
        y_positions = []
        for index, _node in enumerate(ordered_nodes):
            column = index % columns
            row = index // columns
            x_positions.append(0.08 + (0.84 * column / max(columns - 1, 1)))
            y_positions.append(0.88 - (0.76 * row / max(rows - 1, 1)) if rows > 1 else 0.5)

    _, max_lane_count, _ = _resolve_graph_density(graph)
    base_marker_size, focus_marker_size, font_size = _resolve_marker_size(max_lane_count)

    marker_colors = []
    marker_sizes = []
    hover_text = []
    text_labels = []
    for node in ordered_nodes:
        base_color = color_map.get(node.subchain_id or "", "#64748b")
        if focus_subchain_id and node.subchain_id != focus_subchain_id:
            marker_colors.append(_hex_to_rgba(base_color, 0.28))
        elif focus_node_id and node.id == focus_node_id:
            marker_colors.append(_hex_to_rgba("#0f172a", 0.92))
        else:
            marker_colors.append(_hex_to_rgba(base_color, 0.9))
        marker_sizes.append(focus_marker_size if node.id == focus_node_id else base_marker_size)
        hover_text.append(
            "<b>{label}</b><br>类型: {kind}<br>子产业链: {subchain}<br>关联标的: {tickers}".format(
                label=node.label,
                kind=node.kind,
                subchain=_subchain_display_name(node, label_map),
                tickers=_format_node_mapping_preview(node),
            )
        )
        text_labels.append(node.label)

    figure = go.Figure(
        data=[
            go.Scatter(
                x=x_positions,
                y=y_positions,
                mode="markers+text",
                text=text_labels,
                textposition="bottom center",
                hovertext=hover_text,
                hovertemplate="%{hovertext}<extra></extra>",
                marker=dict(
                    size=marker_sizes,
                    color=marker_colors,
                    line=dict(color="rgba(15, 23, 42, 0.25)", width=1),
                ),
            )
        ]
    )
    figure.update_xaxes(visible=False, range=[0, 1])
    figure.update_yaxes(visible=False, range=[0, 1])
    figure.update_layout(
        height=actual_height,
        margin=dict(l=18, r=18, t=28, b=28),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=font_size, color="#0f172a"),
        showlegend=False,
        shapes=_build_lane_background_shapes(graph, subchains, x0=0.14),
    )
    return figure


def build_graph_figure(
    graph: GraphPayload,
    subchains: list,
    *,
    focus_subchain_id: Optional[str] = None,
    focus_node_id: Optional[str] = None,
    density_mode: str = "all",
    search_query: str = "",
    height: int = 440,
) -> go.Figure:
    plan = build_graph_render_plan(
        graph,
        subchains,
        focus_subchain_id=focus_subchain_id,
        focus_node_id=focus_node_id,
        density_mode=density_mode,
        search_query=search_query,
    )
    graph = _enrich_graph_edges_for_display(plan.display_graph)
    effective_focus_node_id = plan.effective_focus_node_id
    if plan.layout_mode == "standard_global_overview":
        graph = _build_global_overview_graph(graph)
        return _build_standard_overview_figure(graph, subchains, focus_node_id=effective_focus_node_id, height=height)

    if not graph.nodes:
        figure = go.Figure()
        figure.update_layout(
            height=height,
            margin=dict(l=12, r=12, t=24, b=12),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
        )
        return figure

    if not graph.edges:
        return _build_node_only_figure(
            graph,
            subchains,
            focus_subchain_id=focus_subchain_id,
            focus_node_id=effective_focus_node_id,
            height=height,
        )

    actual_height = _resolve_graph_height(graph, height)
    color_map = _resolve_subchain_color_map(graph, subchains)
    label_map = build_subchain_label_map(subchains)
    _, max_lane_count, _ = _resolve_graph_density(graph)
    base_marker_size, focus_marker_size, font_size = _resolve_marker_size(max_lane_count)
    x_positions, y_positions = _build_layered_lane_positions(graph, subchains)

    edge_x: list[float | None] = []
    edge_y: list[float | None] = []
    for edge in graph.edges:
        source_x = x_positions.get(edge.source)
        source_y = y_positions.get(edge.source)
        target_x = x_positions.get(edge.target)
        target_y = y_positions.get(edge.target)
        if None in (source_x, source_y, target_x, target_y):
            continue
        edge_x.extend([source_x, target_x, None])
        edge_y.extend([source_y, target_y, None])

    ordered_nodes = list(graph.nodes)
    node_colors = []
    node_labels = []
    node_custom = []
    node_sizes = []
    node_x = []
    node_y = []
    for node in ordered_nodes:
        base_color = color_map.get(node.subchain_id or "", "#64748b")
        if focus_subchain_id and node.subchain_id != focus_subchain_id:
            node_colors.append(_hex_to_rgba(base_color, 0.28))
        elif effective_focus_node_id and node.id == effective_focus_node_id:
            node_colors.append(_hex_to_rgba("#0f172a", 0.92))
        else:
            node_colors.append(_hex_to_rgba(base_color, 0.86))
        node_labels.append(node.label)
        node_custom.append([
            node.kind,
            _subchain_display_name(node, label_map),
            _format_node_mapping_preview(node),
        ])
        node_sizes.append(focus_marker_size if node.id == effective_focus_node_id else base_marker_size)
        node_x.append(x_positions[node.id])
        node_y.append(y_positions[node.id])

    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=edge_x,
            y=edge_y,
            mode="lines",
            line=dict(color="rgba(148, 163, 184, 0.45)", width=1.5),
            hoverinfo="skip",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=node_x,
            y=node_y,
            mode="markers+text",
            text=node_labels,
            textposition="bottom center",
            customdata=node_custom,
            hovertemplate="<b>%{text}</b><br>类型: %{customdata[0]}<br>子产业链: %{customdata[1]}<br>关联标的: %{customdata[2]}<extra></extra>",
            marker=dict(
                size=node_sizes,
                color=node_colors,
                line=dict(color="rgba(15, 23, 42, 0.25)", width=1),
            ),
        )
    )
    figure.update_xaxes(visible=False, range=[0, 1])
    figure.update_yaxes(visible=False, range=[0, 1])
    figure.update_layout(
        height=actual_height,
        margin=dict(l=18, r=18, t=28, b=28),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(size=font_size, color="#0f172a"),
        showlegend=False,
        shapes=_build_lane_background_shapes(graph, subchains, x0=0.14),
    )
    return figure


def _format_node_list(nodes: list[GraphNode]) -> str:
    labels = [node.label for node in nodes if node.label]
    return " / ".join(labels[:6]) if labels else "--"


def _dedupe_text_items(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _format_a_share_record(code: str, name: str = "") -> str:
    normalized_code = str(code or "").strip()
    normalized_name = str(name or "").strip()
    if not normalized_name or normalized_name == normalized_code:
        normalized_name = resolve_a_share_name(normalized_code)
    return f"{normalized_code} {normalized_name}" if normalized_name and normalized_name != normalized_code else normalized_code


def _node_a_share_records(node: GraphNode) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    seen_codes: set[str] = set()

    def add(code: str, name: str = "", source: str = "") -> None:
        normalized_code = str(code or "").strip()
        if not is_a_share_code(normalized_code) or normalized_code in seen_codes:
            return
        normalized_name = str(name or "").strip() or resolve_a_share_name(normalized_code)
        records.append({"stock_code": normalized_code, "stock_name": normalized_name, "source": str(source or "")})
        seen_codes.add(normalized_code)

    for item in (node.metadata or {}).get("a_share_records") or []:
        if isinstance(item, dict):
            add(item.get("stock_code", ""), item.get("stock_name", ""), item.get("source", ""))

    for raw_value in node.tickers or []:
        value = str(raw_value or "").strip()
        if is_a_share_code(value):
            add(value, resolve_a_share_name(value), "tickers")
            continue
        resolved_code = resolve_a_share_ticker(value)
        if resolved_code:
            add(resolved_code, value, "legacy_tickers")

    return records


def _format_node_mapping_preview(node: GraphNode, limit: int = 3) -> str:
    labels = [_format_a_share_record(item.get("stock_code", ""), item.get("stock_name", "")) for item in _node_a_share_records(node)]
    return ", ".join(labels[:limit]) if labels else "--"


def _descendant_node_ids(graph: GraphPayload, node_id: str) -> list[str]:
    children_by_source: dict[str, list[str]] = defaultdict(list)
    known_ids = {node.id for node in graph.nodes}
    for edge in graph.edges:
        if edge.source in known_ids and edge.target in known_ids:
            children_by_source[edge.source].append(edge.target)

    seen: set[str] = set()
    descendants: list[str] = []
    pending: deque[str] = deque(children_by_source.get(node_id, []))
    while pending:
        current_id = pending.popleft()
        if current_id in seen:
            continue
        seen.add(current_id)
        descendants.append(current_id)
        pending.extend(children_by_source.get(current_id, []))
    return descendants


def _dedupe_a_share_records(records: list[dict[str, str]]) -> list[dict[str, str]]:
    seen_codes: set[str] = set()
    result: list[dict[str, str]] = []
    for item in records:
        code = str(item.get("stock_code") or "").strip()
        if not is_a_share_code(code) or code in seen_codes:
            continue
        name = str(item.get("stock_name") or "").strip() or resolve_a_share_name(code)
        result.append({"stock_code": code, "stock_name": name, "source": str(item.get("source") or "")})
        seen_codes.add(code)
    return result


def _resolve_node_ticker_context(plan: GraphRenderPlan, node: GraphNode) -> tuple[list[str], list[str], list[str]]:
    source_node_by_id = {item.id: item for item in plan.source_graph.nodes}
    source_node = source_node_by_id.get(node.id, node)
    direct_records = _dedupe_a_share_records(_node_a_share_records(source_node) or _node_a_share_records(node))

    direct_codes = {item["stock_code"] for item in direct_records}
    descendant_records: list[dict[str, str]] = []
    for descendant_id in _descendant_node_ids(plan.source_graph, node.id):
        descendant = source_node_by_id.get(descendant_id)
        if descendant is not None:
            descendant_records.extend(_node_a_share_records(descendant))
    descendant_records = [item for item in _dedupe_a_share_records(descendant_records) if item["stock_code"] not in direct_codes]

    direct_items = [_format_a_share_record(item["stock_code"], item.get("stock_name", "")) for item in direct_records]
    descendant_items = [_format_a_share_record(item["stock_code"], item.get("stock_name", "")) for item in descendant_records]
    all_items = _dedupe_text_items(direct_items + descendant_items)
    return direct_items, descendant_items, all_items


def _render_node_detail(plan: GraphRenderPlan, selected_node_id: Optional[str]) -> None:
    node = plan.selected_node(selected_node_id)
    st.subheader("节点详情")
    if node is None:
        st.info("可在左侧搜索或选择一个图谱节点查看详情。")
        return

    adjacent = plan.adjacent_nodes(node.id)
    subchain_label = plan.label_map.get(node.subchain_id or "", node.subchain_id or "--")
    source_node_id = str((node.metadata or {}).get("source_node_id") or "--")
    layer_name = str((node.metadata or {}).get("layer_name") or "--")
    direct_tickers, descendant_tickers, all_tickers = _resolve_node_ticker_context(plan, node)

    st.markdown(f"**{node.label}**")
    st.caption(f"类型：{node.kind} | 子产业链：{subchain_label} | 源节点：{source_node_id}")
    m1, m2, m3 = st.columns(3)
    m1.metric("关联 A 股", len(all_tickers))
    m2.metric("上游节点", len(adjacent["upstream"]))
    m3.metric("下游节点", len(adjacent["downstream"]))
    st.caption(f"所属层级：{layer_name}")
    st.caption(f"上游：{_format_node_list(adjacent['upstream'])}")
    st.caption(f"下游：{_format_node_list(adjacent['downstream'])}")

    if all_tickers:
        if direct_tickers:
            st.caption("直接映射 A 股")
            for ticker in direct_tickers[:8]:
                st.markdown(f"- `{ticker}`")
        if descendant_tickers:
            st.caption("下属节点映射 A 股")
            for ticker in descendant_tickers[:12]:
                st.markdown(f"- `{ticker}`")
            if len(descendant_tickers) > 12:
                st.caption(f"已省略 {len(descendant_tickers) - 12} 个更多映射。")
        if not direct_tickers and descendant_tickers:
            st.info("当前节点无直接 A 股映射，已汇总其下属节点的映射。")
    else:
        st.info("当前节点及其下属节点还没有 A 股映射。")

    if node.tags:
        st.caption("标签：" + " / ".join(node.tags[:8]))

def render_graph_panel(
    graph: Optional[GraphPayload],
    subchains: list,
    *,
    title: str,
    caption: Optional[str] = None,
    focus_subchain_id: Optional[str] = None,
    focus_node_id: Optional[str] = None,
    level_label: Optional[str] = None,
    focus_label: Optional[str] = None,
    show_legend: bool = True,
    show_controls: bool = True,
    default_density_mode: str = "all",
    height: int = 440,
    key_prefix: str = "graph_panel",
    detail_layout: str = "side",
) -> GraphPanelResult | None:
    st.subheader(title)
    if caption:
        st.caption(caption)

    if graph is None or not graph.nodes:
        st.info("当前没有可展示的产业链图谱。")
        return None

    level_text = level_label or {
        "global": "全局产业链",
        "subchain": "子产业链",
        "project": "研究项目产业链",
    }.get(graph.scope, graph.scope)
    focus_text = focus_label or ""
    breadcrumb = " > ".join([item for item in [level_text, focus_text] if item])
    if breadcrumb:
        st.caption(f"当前视图：{breadcrumb} | 节点 {len(graph.nodes)} | 关系 {len(graph.edges)}")

    density_mode = default_density_mode
    search_query = ""
    selected_node_id: Optional[str] = None
    matched_node_id: Optional[str] = None
    density_options = ["overview", "key", "all"]
    density_labels = {
        "overview": "概览",
        "key": "关键节点",
        "all": "全部节点",
    }
    if density_mode not in density_options:
        density_mode = "all"
    control_plan = build_graph_render_plan(
        graph,
        subchains,
        focus_subchain_id=focus_subchain_id,
        focus_node_id=focus_node_id,
        density_mode=density_mode,
        search_query=search_query,
    )

    if show_controls:
        control_col1, control_col2, control_col3 = st.columns([1, 1.4, 1.6])
        density_mode = control_col1.selectbox(
            "显示密度",
            density_options,
            index=density_options.index(density_mode),
            format_func=lambda key: density_labels.get(key, key),
            key=f"{key_prefix}_density",
        )
        search_query = control_col2.text_input(
            "搜索节点",
            value="",
            placeholder="输入节点、标的或关键词",
            key=f"{key_prefix}_search",
        )
        control_plan = build_graph_render_plan(
            graph,
            subchains,
            focus_subchain_id=focus_subchain_id,
            focus_node_id=focus_node_id,
            density_mode=density_mode,
            search_query=search_query,
        )
        matched_node_id = control_plan.matched_node_id
        node_options = ["__none__"] + [node.id for node in control_plan.display_graph.nodes]
        node_labels = {"__none__": "未选择节点"}
        node_labels.update({node.id: node.label for node in control_plan.display_graph.nodes})
        default_node_id = matched_node_id or focus_node_id or "__none__"
        if default_node_id not in node_options:
            default_node_id = "__none__"
        selector_key = f"{key_prefix}_node_selector"
        current_node_id = st.session_state.get(selector_key, default_node_id)
        if current_node_id not in node_options:
            current_node_id = default_node_id
        selected_node_id = control_col3.selectbox(
            "节点详情",
            node_options,
            index=node_options.index(current_node_id),
            format_func=lambda key: node_labels.get(key, key),
            key=selector_key,
        )
        selected_node_id = None if selected_node_id == "__none__" else selected_node_id
        if "search_no_match" in control_plan.warnings:
            st.warning("未找到匹配的图谱节点。")

    figure = build_graph_figure(
        graph,
        subchains,
        focus_subchain_id=focus_subchain_id,
        focus_node_id=matched_node_id or selected_node_id or focus_node_id,
        density_mode=density_mode,
        search_query=search_query,
        height=height,
    )
    active_detail_node_id = matched_node_id or selected_node_id or focus_node_id
    if detail_layout == "below":
        st.plotly_chart(figure, width="stretch", key=f"{key_prefix}_plot")
        with st.expander("节点详情", expanded=bool(active_detail_node_id)):
            _render_node_detail(control_plan, active_detail_node_id)
    else:
        graph_col, detail_col = st.columns([2.2, 1])
        with graph_col:
            st.plotly_chart(figure, width="stretch", key=f"{key_prefix}_plot")
        with detail_col:
            _render_node_detail(control_plan, active_detail_node_id)
    if not show_legend or not subchains:
        return GraphPanelResult(None, selected_node_id, matched_node_id, density_mode, search_query, control_plan)

    color_map = _resolve_subchain_color_map(graph, subchains)
    selected_subchain_id: Optional[str] = None
    st.caption("子产业链图例")
    for start_index in range(0, len(subchains), 4):
        row_items = subchains[start_index:start_index + 4]
        columns = st.columns(len(row_items))
        for column, item in zip(columns, row_items):
            color = color_map.get(item.subchain_id, "#64748b")
            help_text = f"{item.label}：{len(item.node_ids)} 个节点。点击聚焦该子产业链。"
            with column:
                st.markdown(
                    f"<span style='color:{color};font-weight:700'>●</span> {item.label}",
                    unsafe_allow_html=True,
                )
                if st.button("聚焦", key=f"{key_prefix}_legend_{item.subchain_id}", help=help_text, width="stretch"):
                    selected_subchain_id = item.subchain_id
    return GraphPanelResult(selected_subchain_id, selected_node_id, matched_node_id, density_mode, search_query, control_plan)
