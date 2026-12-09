"""Reconcile generated project graphs against canonical domain graphs."""

from __future__ import annotations

import uuid
from typing import Optional

from core.graph.schema import GraphNode, GraphPayload


def _normalize_label(value: str) -> str:
    return "".join(ch for ch in str(value or "").lower().strip() if ch.isalnum())


def reconcile_project_graph(
    project_graph: GraphPayload,
    global_graph: GraphPayload,
    *,
    subchain: Optional[dict] = None,
    auto_context_limit: int = 3,
    supplement_confidence_threshold: float = 0.8,
) -> dict:
    canonical_by_id = {node.id: node for node in global_graph.nodes}
    canonical_by_label = {_normalize_label(node.label): node for node in global_graph.nodes}
    candidate_node_ids = set(subchain.get("node_ids", [])) if subchain else {node.id for node in global_graph.nodes}

    exact_matches: list[dict] = []
    project_only_nodes: list[dict] = []
    matched_ids: set[str] = set()

    for node in project_graph.nodes:
        canonical_id = node.metadata.get("canonical_node_id")
        matched = canonical_by_id.get(canonical_id) if canonical_id else None
        if matched is None:
            matched = canonical_by_label.get(_normalize_label(node.label))
        if matched is not None:
            exact_matches.append({"project_node_id": node.id, "canonical_node_id": matched.id})
            matched_ids.add(matched.id)
        else:
            project_only_nodes.append(node.to_dict())

    context_nodes: list[GraphNode] = []
    for node in global_graph.nodes:
        if node.id in candidate_node_ids and node.id not in matched_ids:
            context_nodes.append(node)
        if len(context_nodes) >= auto_context_limit:
            break

    enriched_nodes = [*project_graph.nodes]
    for node in context_nodes:
        enriched_nodes.append(
            GraphNode(
                id=node.id,
                label=node.label,
                kind=node.kind,
                subchain_id=node.subchain_id,
                tickers=list(node.tickers),
                tags=list(node.tags),
                confidence=node.confidence,
                metadata={**node.metadata, "context_only": True},
            )
        )

    suggestion_records = []
    pending_count = 0
    for node in project_only_nodes:
        confidence = float(node.get("confidence", 0.0) or 0.0)
        status = "auto_merge" if confidence >= supplement_confidence_threshold else "pending"
        if status == "pending":
            pending_count += 1
        suggestion_records.append(
            {
                "suggestion_id": str(uuid.uuid4()),
                "domain_id": project_graph.domain_id,
                "subchain_id": subchain.get("subchain_id") if subchain else None,
                "project_chain_id": project_graph.graph_id,
                "confidence": confidence,
                "status": status,
                "payload": node,
                "node_id": node.get("id"),
                "node_label": node.get("label"),
            }
        )

    enriched_graph = GraphPayload(
        graph_id=project_graph.graph_id,
        domain_id=project_graph.domain_id,
        scope=project_graph.scope,
        nodes=enriched_nodes,
        edges=list(project_graph.edges),
        title=project_graph.title,
        version=project_graph.version,
        metadata={**project_graph.metadata, "reconciled": True},
        created_at=project_graph.created_at,
    )

    return {
        "project_chain_id": project_graph.graph_id,
        "domain_id": project_graph.domain_id,
        "subchain_id": subchain.get("subchain_id") if subchain else None,
        "exact_matches": exact_matches,
        "project_only_nodes": project_only_nodes,
        "added_context_node_ids": [node.id for node in context_nodes],
        "suggestions": suggestion_records,
        "pending_suggestion_count": pending_count,
        "enriched_graph": enriched_graph.to_dict(),
    }

