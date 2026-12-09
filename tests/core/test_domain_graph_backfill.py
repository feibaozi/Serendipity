import json

from core.domain.domain_loader import DomainConfig


def test_build_domain_chain_data_namespaces_multi_chain_nodes(tmp_path):
    from core.chain.chain_loader import ChainLoader
    from core.graph.domain_graph_backfill import build_domain_chain_data

    chains_dir = tmp_path / "chains"
    chains_dir.mkdir(parents=True, exist_ok=True)

    (chains_dir / "alpha.json").write_text(json.dumps({
        "chain_id": "alpha",
        "chain_name": "Alpha Chain",
        "nodes": [
            {"id": "shared", "name": "Shared A", "children": ["leaf_a"]},
            {"id": "leaf_a", "name": "Leaf A", "parent": "shared"},
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    (chains_dir / "beta.json").write_text(json.dumps({
        "chain_id": "beta",
        "chain_name": "Beta Chain",
        "nodes": [
            {"id": "shared", "name": "Shared B", "children": ["leaf_b"]},
            {"id": "leaf_b", "name": "Leaf B", "parent": "shared"},
        ],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    config = DomainConfig(
        id="multi_domain",
        name="Multi Domain",
        description="Merged",
        chains=["chains/alpha.json", "chains/beta.json"],
    )
    chain_data, source_path = build_domain_chain_data(
        "multi_domain",
        config=config,
        chain_loader=ChainLoader(str(chains_dir)),
    )

    ids = []
    for layer in chain_data["layers"]:
        for node in layer["nodes"]:
            ids.append(node["id"])

    assert source_path == "alpha,beta"
    assert len(ids) == len(set(ids))
    assert "alpha__shared" in ids
    assert "beta__shared" in ids


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_generate_project_chain_can_target_specific_duplicate_row(tmp_path, monkeypatch):
    from core.graph.project_chain_generator import generate_and_persist_project_chain
    from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id
    from core.graph.storage import save_domain_graph_artifacts
    from core.graph.subchain_partition import build_subchain_payloads
    from db.connection import get_conn

    setup_isolated_db(tmp_path, monkeypatch).close()

    graph = GraphPayload(
        graph_id=stable_id("ai_hardware", "global", prefix="graph"),
        domain_id="ai_hardware",
        scope="global",
        nodes=[
            GraphNode(id="optical", label="CPO Optics", subchain_id="sub_optical"),
            GraphNode(id="engine", label="Optical Engine", subchain_id="sub_optical"),
        ],
        edges=[GraphEdge(source="optical", target="engine", relation="contains")],
        title="AI Hardware",
    )
    subchains = build_subchain_payloads(graph)
    save_domain_graph_artifacts("ai_hardware", graph, subchains, root=tmp_path / "graphs")

    conn = get_conn()
    conn.execute(
        "INSERT INTO research_projects (created_date, domain_id, theme_name, source, status) VALUES (?,?,?,?,?)",
        ("2026-06-25", "ai_hardware", "CPO Optics", "from_pool", "active"),
    )
    conn.execute(
        "INSERT INTO research_projects (created_date, domain_id, theme_name, source, status) VALUES (?,?,?,?,?)",
        ("2026-06-26", "ai_hardware", "CPO Optics", "from_pool", "active"),
    )
    conn.commit()
    rows = conn.execute(
        "SELECT id, project_chain_id FROM research_projects WHERE domain_id=? AND theme_name=? ORDER BY id",
        ("ai_hardware", "CPO Optics"),
    ).fetchall()
    first_id = rows[0]["id"]
    second_id = rows[1]["id"]
    conn.close()

    result = generate_and_persist_project_chain(
        "CPO Optics",
        "ai_hardware",
        graph_root=tmp_path / "graphs",
        project_id=first_id,
    )

    conn = get_conn()
    first_row = conn.execute(
        "SELECT project_chain_id, project_chain_status FROM research_projects WHERE id=?",
        (first_id,),
    ).fetchone()
    second_row = conn.execute(
        "SELECT project_chain_id, project_chain_status FROM research_projects WHERE id=?",
        (second_id,),
    ).fetchone()
    conn.close()

    assert first_row["project_chain_id"] == result["project_chain_id"]
    assert first_row["project_chain_status"] == "ready"
    assert second_row["project_chain_id"] is None



def test_subchain_partition_skips_single_root_bucket():
    from core.graph.schema import GraphEdge, GraphNode, GraphPayload
    from core.graph.subchain_partition import build_subchain_payloads

    graph = GraphPayload(
        graph_id="g",
        domain_id="standard_domain",
        scope="global",
        nodes=[
            GraphNode(id="root", label="Root", subchain_id="sub_root", metadata={"layer_index": 0}),
            GraphNode(id="sub", label="Sub", subchain_id="sub_a", metadata={"layer_index": 1}),
            GraphNode(id="detail", label="Detail", subchain_id="sub_a", metadata={"layer_index": 2}),
        ],
        edges=[GraphEdge(source="root", target="sub"), GraphEdge(source="sub", target="detail")],
    )

    subchains = build_subchain_payloads(graph)

    assert [item.label for item in subchains] == ["Sub"]
    assert subchains[0].node_ids == ["sub", "detail"]


def test_subchain_partition_keeps_multi_node_root_bucket():
    from core.graph.schema import GraphNode, GraphPayload
    from core.graph.subchain_partition import build_subchain_payloads

    graph = GraphPayload(
        graph_id="g",
        domain_id="combo_domain",
        scope="global",
        nodes=[
            GraphNode(id="root", label="Root", subchain_id="sub_root", metadata={"layer_index": 0}),
            GraphNode(id="child", label="Child", subchain_id="sub_root", metadata={"layer_index": 1}),
        ],
        edges=[],
    )

    subchains = build_subchain_payloads(graph)

    assert [item.label for item in subchains] == ["Root"]
