"""Generate project-level chain snapshots from canonical graph artifacts."""

from __future__ import annotations

import uuid
from typing import Optional

from core.graph.reconciliation import reconcile_project_graph
from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id
from core.graph.storage import (
    load_domain_graph_artifacts,
    record_graph_supplement_suggestions,
    record_project_chain_snapshot,
    record_reconciliation_run,
)
from core.research_hub import update_research_project_graph_context

BROAD_THEME_MARKERS = ('概念', '产业链', '板块', '赛道', '主题', '方向', '全产业链', '行业')


def _is_token_char(ch: str) -> bool:
    return ch.isalnum() or "?" <= ch <= "?"


def _normalize_text(value: str) -> str:
    return "".join(ch for ch in str(value or "").lower() if _is_token_char(ch))


def _is_broad_theme(theme_name: str, graph: GraphPayload) -> bool:
    theme_key = _normalize_text(theme_name)
    if not theme_key:
        return False
    if not any(_normalize_text(marker) in theme_key for marker in BROAD_THEME_MARKERS):
        return False

    domain_terms = {
        _normalize_text(graph.domain_id),
        _normalize_text(graph.title),
        _normalize_text(graph.metadata.get("root_product", "")),
        _normalize_text(graph.metadata.get("source_chain_name", "")),
        _normalize_text(graph.metadata.get("source_chain_id", "")),
    }
    return any(term and term in theme_key for term in domain_terms)


def classify_theme_to_subchain(theme_name: str, subchains: list, graph: GraphPayload) -> Optional[dict]:
    if not subchains or _is_broad_theme(theme_name, graph):
        return None

    node_map = {node.id: node for node in graph.nodes}
    theme_key = _normalize_text(theme_name)
    if not theme_key:
        return None

    scored = []
    for subchain in subchains:
        labels = [str(getattr(subchain, "label", "") or "")]
        labels.extend(node_map[node_id].label for node_id in subchain.node_ids if node_id in node_map)

        match_score = 0
        for index, label in enumerate(labels):
            norm_label = _normalize_text(label)
            if not norm_label:
                continue
            weight = 3 if index == 0 else 2
            if norm_label == theme_key:
                match_score += 6 * weight
            elif norm_label in theme_key or theme_key in norm_label:
                match_score += 3 * weight
            elif len(norm_label) >= 2 and norm_label[:4] in theme_key:
                match_score += weight

        scored.append((match_score, len(subchain.node_ids), subchain))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_score, _, best_subchain = scored[0]
    return best_subchain if best_score > 0 else None


def _clone_graph_with_metadata(graph: GraphPayload, theme_name: str, matched_subchain_id: str | None, matched_subchain_label: str | None) -> GraphPayload:
    return GraphPayload(
        graph_id=stable_id(graph.domain_id, theme_name, "project", prefix="graph"),
        domain_id=graph.domain_id,
        scope="project",
        nodes=[
            GraphNode(
                id=node.id,
                label=node.label,
                kind=node.kind,
                subchain_id=node.subchain_id,
                tickers=list(node.tickers),
                tags=list(node.tags),
                confidence=node.confidence,
                metadata={**node.metadata, "canonical_node_id": node.id},
            )
            for node in graph.nodes
        ],
        edges=[GraphEdge(**edge.to_dict()) for edge in graph.edges],
        title=f"{theme_name}项目产业链",
        metadata={
            "theme_name": theme_name,
            "matched_subchain_id": matched_subchain_id,
            "matched_subchain_label": matched_subchain_label,
        },
    )


def build_project_graph(theme_name: str, domain_id: str, graph: GraphPayload, subchain: Optional[dict]) -> GraphPayload:
    if not subchain and _is_broad_theme(theme_name, graph):
        return _clone_graph_with_metadata(graph, theme_name, None, None)

    node_map = {node.id: node for node in graph.nodes}
    edge_candidates = list(graph.edges)
    subchain_node_ids = list(subchain.get("node_ids", [])) if subchain else [node.id for node in graph.nodes]
    theme_key = _normalize_text(theme_name)

    anchor_nodes = []
    for node_id in subchain_node_ids:
        node = node_map[node_id]
        norm_label = _normalize_text(node.label)
        if norm_label and (norm_label in theme_key or theme_key in norm_label):
            anchor_nodes.append(node)
    if not anchor_nodes:
        anchor_nodes = [node_map[node_id] for node_id in subchain_node_ids[:2]]

    selected_ids = {node.id for node in anchor_nodes}
    for edge in edge_candidates:
        if edge.source in selected_ids and edge.target in subchain_node_ids:
            selected_ids.add(edge.target)
        if edge.target in selected_ids and edge.source in subchain_node_ids:
            selected_ids.add(edge.source)

    project_nodes = []
    for node_id in subchain_node_ids:
        if node_id not in selected_ids:
            continue
        node = node_map[node_id]
        project_nodes.append(
            GraphNode(
                id=node.id,
                label=node.label,
                kind=node.kind,
                subchain_id=node.subchain_id,
                tickers=list(node.tickers),
                tags=list(node.tags),
                confidence=node.confidence,
                metadata={**node.metadata, "canonical_node_id": node.id},
            )
        )

    project_edges = [edge for edge in edge_candidates if edge.source in selected_ids and edge.target in selected_ids]
    return GraphPayload(
        graph_id=stable_id(domain_id, theme_name, "project", prefix="graph"),
        domain_id=domain_id,
        scope="project",
        nodes=project_nodes,
        edges=[GraphEdge(**edge.to_dict()) for edge in project_edges],
        title=f"{theme_name}项目产业链",
        metadata={
            "theme_name": theme_name,
            "matched_subchain_id": subchain.get("subchain_id") if subchain else None,
            "matched_subchain_label": subchain.get("label") if subchain else None,
        },
    )


def generate_and_persist_project_chain(
    theme_name: str,
    domain_id: str,
    *,
    graph_root=None,
    project_id: int | None = None,
) -> dict:
    manifest, global_graph, subchains = load_domain_graph_artifacts(domain_id, root=graph_root)
    matched_subchain = classify_theme_to_subchain(theme_name, subchains, global_graph)
    project_graph = build_project_graph(theme_name, domain_id, global_graph, matched_subchain.to_dict() if matched_subchain else None)
    reconciliation = reconcile_project_graph(
        project_graph,
        global_graph,
        subchain=matched_subchain.to_dict() if matched_subchain else None,
    )

    record_project_chain_snapshot(
        project_graph.graph_id,
        domain_id,
        theme_name,
        matched_subchain.subchain_id if matched_subchain else None,
        reconciliation["enriched_graph"],
    )
    run_id = str(uuid.uuid4())
    record_reconciliation_run(
        run_id,
        project_graph.graph_id,
        domain_id,
        matched_subchain.subchain_id if matched_subchain else None,
        reconciliation,
    )
    record_graph_supplement_suggestions(reconciliation["suggestions"])
    focus_node_id = project_graph.nodes[0].id if project_graph.nodes else None
    update_research_project_graph_context(
        theme_name,
        domain_id,
        subchain_id=matched_subchain.subchain_id if matched_subchain else None,
        project_chain_id=project_graph.graph_id,
        project_chain_status="ready",
        chain_focus_node_id=focus_node_id,
        project_id=project_id,
    )

    return {
        "manifest": manifest.to_dict(),
        "project_graph": reconciliation["enriched_graph"],
        "subchain_id": matched_subchain.subchain_id if matched_subchain else None,
        "project_chain_id": project_graph.graph_id,
        "reconciliation_run_id": run_id,
        "pending_suggestion_count": reconciliation["pending_suggestion_count"],
    }
