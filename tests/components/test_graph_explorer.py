from components.graph_explorer import build_graph_figure
from core.graph.schema import GraphNode, GraphPayload, SubchainPayload


def test_build_graph_figure_falls_back_for_node_only_subchain():
    graph = GraphPayload(
        graph_id="graph_demo",
        domain_id="solar_demo",
        scope="subchain",
        title="Node Only",
        nodes=[
            GraphNode(id="n1", label="CPO Optics", subchain_id="sub_a"),
        ],
        edges=[],
    )
    subchains = [
        SubchainPayload(subchain_id="sub_a", label="CPO Optics", color_key="blue", node_ids=["n1"]),
    ]

    figure = build_graph_figure(graph, subchains, focus_subchain_id="sub_a")

    assert len(figure.data) == 1
    assert figure.data[0].type == "scatter"
    assert list(figure.data[0].text) == ["CPO Optics"]
