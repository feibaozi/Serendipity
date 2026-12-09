from core.graph.schema import GraphEdge, GraphNode, GraphPayload, SubchainPayload
from core.graph.storage import record_project_chain_snapshot, save_domain_graph_artifacts
from core.graph.view_models import (
    build_subchain_color_map,
    graph_from_payload,
    graph_focus_keys,
    load_graph_workspace,
    slice_graph_by_subchain,
)


def _sample_graph():
    graph = GraphPayload(
        graph_id="graph_demo",
        domain_id="solar_demo",
        scope="global",
        title="Solar Demo",
        nodes=[
            GraphNode(id="n1", label="硅料", subchain_id="sub_a", metadata={"source_node_id": "mat_1"}),
            GraphNode(id="n2", label="硅片", subchain_id="sub_a", metadata={"source_node_id": "mat_2"}),
            GraphNode(id="n3", label="电池片", subchain_id="sub_b", metadata={"source_node_id": "cell_1"}),
        ],
        edges=[
            GraphEdge(source="n1", target="n2"),
            GraphEdge(source="n2", target="n3"),
        ],
    )
    subchains = [
        SubchainPayload(subchain_id="sub_a", label="上游材料", color_key="amber", node_ids=["n1", "n2"], edge_ids=[]),
        SubchainPayload(subchain_id="sub_b", label="电池环节", color_key="blue", node_ids=["n3"], edge_ids=[]),
    ]
    return graph, subchains


def test_slice_graph_by_subchain_filters_nodes_and_edges():
    graph, subchains = _sample_graph()

    sub_graph = slice_graph_by_subchain(graph, subchains[0].subchain_id)

    assert sub_graph.scope == "subchain"
    assert [node.id for node in sub_graph.nodes] == ["n1", "n2"]
    assert [(edge.source, edge.target) for edge in sub_graph.edges] == [("n1", "n2")]


def test_load_graph_workspace_includes_project_snapshot(tmp_path):
    graph, subchains = _sample_graph()
    save_domain_graph_artifacts("solar_demo", graph, subchains, root=tmp_path)
    record_project_chain_snapshot(
        "project_graph_demo",
        "solar_demo",
        "TOPCon",
        "sub_b",
        {
            "graph_id": "project_graph_demo",
            "domain_id": "solar_demo",
            "scope": "project",
            "title": "TOPCon 项目图",
            "nodes": [{"id": "n3", "label": "电池片", "subchain_id": "sub_b", "kind": "node", "metadata": {"source_node_id": "cell_1"}}],
            "edges": [],
            "metadata": {},
        },
    )

    workspace = load_graph_workspace("solar_demo", graph_root=tmp_path, project_chain_id="project_graph_demo")

    assert workspace["available"] is True
    assert workspace["manifest"].domain_id == "solar_demo"
    assert workspace["project_graph"].scope == "project"
    assert workspace["subchain_lookup"]["sub_a"].label == "上游材料"


def test_graph_helpers_expose_focus_keys_and_colors():
    graph, subchains = _sample_graph()

    colors = build_subchain_color_map(subchains)
    keys = graph_focus_keys(graph_from_payload(graph.to_dict()))

    assert colors["sub_a"].startswith("#")
    assert keys["source_node_ids"] == {"mat_1", "mat_2", "cell_1"}
    assert "硅片" in keys["labels"]


def test_slice_graph_by_subchain_keeps_parent_context():
    graph = GraphPayload(
        graph_id="graph_context",
        domain_id="demo",
        scope="global",
        title="Demo",
        nodes=[
            GraphNode(id="root", label="Root", subchain_id="sub_root", metadata={"source_node_id": "root", "layer_index": 0}),
            GraphNode(id="branch", label="Branch", subchain_id="sub_a", metadata={"source_node_id": "branch", "parent_source_id": "root", "layer_index": 1}),
            GraphNode(id="leaf", label="Leaf", subchain_id="sub_a", metadata={"source_node_id": "leaf", "parent_source_id": "branch", "layer_index": 2}),
        ],
        edges=[GraphEdge(source="root", target="branch"), GraphEdge(source="branch", target="leaf")],
    )

    sub_graph = slice_graph_by_subchain(graph, "sub_a")

    assert [node.id for node in sub_graph.nodes] == ["root", "branch", "leaf"]
    assert sub_graph.metadata["includes_context"] is True
