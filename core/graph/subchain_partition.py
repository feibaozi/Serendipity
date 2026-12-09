"""Partition a canonical graph into stable subchains."""

from __future__ import annotations

from collections import defaultdict

from core.graph.schema import GraphPayload, SubchainPayload, stable_id

SUBCHAIN_COLORS = [
    "amber",
    "teal",
    "rose",
    "indigo",
    "emerald",
    "orange",
    "cyan",
    "violet",
]


def build_subchain_payloads(graph: GraphPayload) -> list[SubchainPayload]:
    node_map = {node.id: node for node in graph.nodes}
    buckets: dict[str, list[str]] = defaultdict(list)

    for node in graph.nodes:
        subchain_id = node.subchain_id or stable_id(graph.domain_id, "unassigned", prefix="subchain")
        buckets[subchain_id].append(node.id)

    edge_pairs = defaultdict(list)
    for edge in graph.edges:
        source_subchain = node_map[edge.source].subchain_id
        target_subchain = node_map[edge.target].subchain_id
        if source_subchain and source_subchain == target_subchain:
            edge_pairs[source_subchain].append(f"{edge.source}->{edge.target}:{edge.relation}")

    subchains: list[SubchainPayload] = []
    visible_subchain_ids = []
    for subchain_id in buckets:
        node_ids = buckets[subchain_id]
        if len(node_ids) == 1:
            node = node_map[node_ids[0]]
            try:
                layer_index = int((node.metadata or {}).get("layer_index", 99))
            except (TypeError, ValueError):
                layer_index = 99
            if layer_index == 0:
                continue
        visible_subchain_ids.append(subchain_id)

    for index, subchain_id in enumerate(visible_subchain_ids):
        labels = [node_map[node_id].metadata.get("subchain_label") or node_map[node_id].label for node_id in buckets[subchain_id]]
        label = next((value for value in labels if value), subchain_id)
        subchains.append(
            SubchainPayload(
                subchain_id=subchain_id,
                label=str(label),
                color_key=SUBCHAIN_COLORS[index % len(SUBCHAIN_COLORS)],
                node_ids=list(buckets[subchain_id]),
                edge_ids=sorted(edge_pairs.get(subchain_id, [])),
                graph={
                    "graph_id": stable_id(graph.domain_id, subchain_id, prefix="subgraph"),
                    "scope": "subchain",
                },
                metadata={"domain_id": graph.domain_id},
            )
        )
    return subchains

