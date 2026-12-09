from core.graph.render_plan import build_graph_render_plan, filter_graph_by_density, has_standard_overview_shape
from core.graph.schema import GraphEdge, GraphNode, GraphPayload, SubchainPayload


def _node(node_id: str, layer_index: int, parent_id: str = "", *, subchain_id: str | None = None, tickers=None, tags=None) -> GraphNode:
    return GraphNode(
        id=node_id,
        label=node_id,
        kind="chain_node",
        subchain_id=subchain_id or f"sub_{node_id}",
        tickers=list(tickers or []),
        tags=list(tags or []),
        metadata={"layer_index": layer_index, "source_node_id": node_id, "parent_source_id": parent_id},
    )


def _standard_graph() -> tuple[GraphPayload, list[SubchainPayload]]:
    nodes = [_node("root", 0, subchain_id="sub_root")]
    edges = []
    subchains = []
    for branch_index in range(3):
        branch_id = f"branch_{branch_index}"
        subchain_id = f"sub_branch_{branch_index}"
        nodes.append(_node(branch_id, 1, "root", subchain_id=subchain_id))
        edges.append(GraphEdge(source="root", target=branch_id))
        node_ids = [branch_id]
        for detail_index in range(4):
            detail_id = f"detail_{branch_index}_{detail_index}"
            nodes.append(_node(detail_id, 2, branch_id, subchain_id=subchain_id, tickers=["300001"] if detail_index == 0 else []))
            edges.append(GraphEdge(source=branch_id, target=detail_id))
            node_ids.append(detail_id)
        subchains.append(SubchainPayload(subchain_id=subchain_id, label=f"Branch {branch_index}", color_key="blue", node_ids=node_ids))
    return GraphPayload(graph_id="g", domain_id="demo", scope="global", nodes=nodes, edges=edges), subchains


def test_render_plan_resolves_standard_global_overview_and_maps_labels():
    graph, subchains = _standard_graph()

    plan = build_graph_render_plan(graph, subchains, density_mode="all", search_query="detail_1_0")

    assert has_standard_overview_shape(graph)
    assert plan.layout_mode == "standard_global_overview"
    assert plan.matched_node_id == "detail_1_0"
    assert plan.effective_focus_node_id == "detail_1_0"
    assert plan.label_map[subchains[0].subchain_id] == "Branch 0"


def test_render_plan_density_overview_reduces_detail_nodes():
    graph, subchains = _standard_graph()

    filtered = filter_graph_by_density(graph, "overview")
    plan = build_graph_render_plan(graph, subchains, density_mode="overview")

    assert len(filtered.nodes) == 7
    assert plan.node_count == 7
    assert plan.edge_count < len(graph.edges)
    assert plan.density_mode == "overview"


def test_render_plan_reports_search_no_match():
    graph, subchains = _standard_graph()

    plan = build_graph_render_plan(graph, subchains, search_query="not-exists")

    assert plan.matched_node_id is None
    assert plan.warnings == ["search_no_match"]


def test_render_plan_resolves_node_grid_for_edgeless_graph():
    graph = GraphPayload(
        graph_id="flat",
        domain_id="demo",
        scope="global",
        nodes=[GraphNode(id="a", label="A"), GraphNode(id="b", label="B")],
        edges=[],
    )

    plan = build_graph_render_plan(graph, [])

    assert plan.layout_mode == "node_grid"


def test_render_plan_exposes_selected_node_and_adjacent_nodes():
    graph, subchains = _standard_graph()

    plan = build_graph_render_plan(graph, subchains, search_query="detail_0_0")
    selected = plan.selected_node()
    adjacent = plan.adjacent_nodes(selected.id if selected else None)

    assert selected is not None
    assert selected.id == "detail_0_0"
    assert [node.id for node in adjacent["upstream"]] == ["branch_0"]
    assert adjacent["downstream"] == []
