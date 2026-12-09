from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def _build_demo_graph():
    from core.graph.subchain_partition import build_subchain_payloads

    graph = GraphPayload(
        graph_id=stable_id("solar_pv", "global", prefix="graph"),
        domain_id="solar_pv",
        scope="global",
        nodes=[
            GraphNode(id="root", label='光伏产业链', subchain_id="sub_global"),
            GraphNode(id="cell", label='电池技术', subchain_id="sub_cell"),
            GraphNode(id="perovskite", label='钙钛矿电池', subchain_id="sub_cell"),
            GraphNode(id="system", label='系统集成与运营', subchain_id="sub_system"),
            GraphNode(id="vpp", label='虚拟电厂', subchain_id="sub_system"),
        ],
        edges=[
            GraphEdge(source="root", target="cell", relation="contains"),
            GraphEdge(source="cell", target="perovskite", relation="contains"),
            GraphEdge(source="root", target="system", relation="contains"),
            GraphEdge(source="system", target="vpp", relation="contains"),
        ],
        title='光伏产业链',
        metadata={"root_product": '光伏'},
    )
    return graph, build_subchain_payloads(graph)


def test_classify_theme_to_subchain_prefers_specific_match():
    from core.graph.project_chain_generator import classify_theme_to_subchain

    graph, subchains = _build_demo_graph()
    matched = classify_theme_to_subchain('钙钛矿电池', subchains, graph)

    assert matched is not None
    assert matched.label == '电池技术'


def test_classify_theme_to_subchain_keeps_broad_theme_global():
    from core.graph.project_chain_generator import build_project_graph, classify_theme_to_subchain

    graph, subchains = _build_demo_graph()
    matched = classify_theme_to_subchain('光伏概念', subchains, graph)

    assert matched is None

    project_graph = build_project_graph('光伏概念', "solar_pv", graph, None)
    assert len(project_graph.nodes) == len(graph.nodes)
    assert len(project_graph.edges) == len(graph.edges)


def test_generate_project_chain_snapshot_links_research_project(tmp_path, monkeypatch):
    from core.graph.project_chain_generator import generate_and_persist_project_chain
    from core.graph.storage import save_domain_graph_artifacts
    from core.research_hub import upsert_research_project
    from db.connection import get_conn

    theme_name = '钙钛矿电池'
    setup_isolated_db(tmp_path, monkeypatch).close()

    graph, subchains = _build_demo_graph()
    save_domain_graph_artifacts("solar_pv", graph, subchains, root=tmp_path / "graphs")

    upsert_research_project(theme_name, "solar_pv", created_date="2026-07-01")
    result = generate_and_persist_project_chain(theme_name, "solar_pv", graph_root=tmp_path / "graphs")

    assert result["project_chain_id"]
    assert result["subchain_id"]

    conn = get_conn()
    snapshot = conn.execute(
        "SELECT project_chain_id, subchain_id FROM project_chain_snapshots WHERE project_chain_id=?",
        (result["project_chain_id"],),
    ).fetchone()
    assert snapshot["project_chain_id"] == result["project_chain_id"]
    assert snapshot["subchain_id"] == result["subchain_id"]

    project = conn.execute(
        "SELECT subchain_id, project_chain_id, project_chain_status, chain_focus_node_id FROM research_projects WHERE domain_id=? AND theme_name=?",
        ("solar_pv", theme_name),
    ).fetchone()
    assert project["subchain_id"] == result["subchain_id"]
    assert project["project_chain_id"] == result["project_chain_id"]
    assert project["project_chain_status"] == "ready"
    assert project["chain_focus_node_id"]
    conn.close()
