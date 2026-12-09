def test_reconcile_project_graph_adds_context_and_leaves_low_confidence_pending():
    from core.graph.reconciliation import reconcile_project_graph
    from core.graph.schema import GraphEdge, GraphNode, GraphPayload
    from core.graph.subchain_partition import build_subchain_payloads

    global_graph = GraphPayload(
        graph_id="graph_global",
        domain_id="ai_hardware",
        scope="global",
        nodes=[
            GraphNode(id="node_a", label="光模块", subchain_id="sub_optical"),
            GraphNode(id="node_b", label="EML激光器", subchain_id="sub_optical"),
            GraphNode(id="node_c", label="DSP芯片", subchain_id="sub_optical"),
        ],
        edges=[
            GraphEdge(source="node_a", target="node_b", relation="contains"),
            GraphEdge(source="node_a", target="node_c", relation="contains"),
        ],
    )
    subchain = build_subchain_payloads(global_graph)[0]

    project_graph = GraphPayload(
        graph_id="graph_project",
        domain_id="ai_hardware",
        scope="project",
        nodes=[
            GraphNode(id="node_a", label="光模块", subchain_id="sub_optical", metadata={"canonical_node_id": "node_a"}),
            GraphNode(id="node_x", label="液冷连接器", subchain_id="sub_optical", confidence=0.42),
        ],
        edges=[],
        title="CPO项目产业链",
    )

    result = reconcile_project_graph(project_graph, global_graph, subchain=subchain.to_dict())

    assert len(result["exact_matches"]) == 1
    assert result["pending_suggestion_count"] == 1
    assert result["added_context_node_ids"]
    enriched_labels = {node["label"] for node in result["enriched_graph"]["nodes"]}
    assert "EML激光器" in enriched_labels or "DSP芯片" in enriched_labels

