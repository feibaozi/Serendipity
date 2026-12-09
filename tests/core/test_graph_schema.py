from pathlib import Path


def setup_isolated_db(tmp_path, monkeypatch):
    from db import connection

    db_path = tmp_path / "serendipity.db"
    monkeypatch.setattr(connection, "get_db_path", lambda: str(db_path))
    connection.init_db()
    return connection.get_conn()


def test_graph_schema_validation_and_stable_ids():
    from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id, validate_graph_payload

    graph = GraphPayload(
        graph_id=stable_id("solar_pv", "global", prefix="graph"),
        domain_id="solar_pv",
        scope="global",
        nodes=[
            GraphNode(id="node_a", label="多晶硅", subchain_id="sub_a"),
            GraphNode(id="node_b", label="硅片", subchain_id="sub_a"),
        ],
        edges=[GraphEdge(source="node_a", target="node_b", relation="supplies_to")],
    )

    validate_graph_payload(graph)
    assert stable_id("solar_pv", "global", prefix="graph") == stable_id("solar_pv", "global", prefix="graph")


def test_graph_artifact_manifest_roundtrip_and_metadata_persistence(tmp_path, monkeypatch):
    from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id
    from core.graph.storage import (
        ensure_graph_schema,
        load_domain_graph_artifacts,
        record_domain_graph_manifest,
        save_domain_graph_artifacts,
    )
    from core.graph.subchain_partition import build_subchain_payloads

    conn = setup_isolated_db(tmp_path, monkeypatch)
    ensure_graph_schema(conn)

    graph = GraphPayload(
        graph_id=stable_id("solar_pv", "global", prefix="graph"),
        domain_id="solar_pv",
        scope="global",
        nodes=[
            GraphNode(id="node_a", label="多晶硅", subchain_id="sub_a"),
            GraphNode(id="node_b", label="硅片", subchain_id="sub_a"),
        ],
        edges=[GraphEdge(source="node_a", target="node_b", relation="supplies_to")],
        title="光伏产业链",
    )
    subchains = build_subchain_payloads(graph)
    manifest = save_domain_graph_artifacts(
        "solar_pv",
        graph,
        subchains,
        root=tmp_path / "graphs",
        source_chain_path="config/chains/solar_pv.json",
    )
    record_domain_graph_manifest(manifest, subchains, conn=conn)

    loaded_manifest, loaded_graph, loaded_subchains = load_domain_graph_artifacts("solar_pv", root=tmp_path / "graphs")

    assert loaded_manifest.domain_id == "solar_pv"
    assert loaded_graph.title == "光伏产业链"
    assert len(loaded_subchains) == 1

    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('domain_graph_versions','domain_subchains','project_chain_snapshots','project_chain_reconciliation_runs','graph_supplement_suggestions')"
        ).fetchall()
    }
    assert tables == {
        "domain_graph_versions",
        "domain_subchains",
        "project_chain_snapshots",
        "project_chain_reconciliation_runs",
        "graph_supplement_suggestions",
    }

    row = conn.execute("SELECT domain_id, version, graph_id FROM domain_graph_versions").fetchone()
    assert row["domain_id"] == "solar_pv"
    assert row["version"] == 1
    assert row["graph_id"] == manifest.graph_id
    conn.close()

