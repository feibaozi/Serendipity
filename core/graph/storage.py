"""Storage helpers for generated graph artifacts and metadata."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from db.connection import get_conn
from core.graph.schema import GraphManifest, GraphPayload, SubchainPayload, validate_graph_payload


DEFAULT_GRAPH_ROOT = Path("config/graphs")


def get_graph_root(root: Optional[str | Path] = None) -> Path:
    target = Path(root) if root is not None else DEFAULT_GRAPH_ROOT
    target.mkdir(parents=True, exist_ok=True)
    return target


def ensure_graph_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS domain_graph_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain_id VARCHAR(30) NOT NULL,
                version INT NOT NULL,
                graph_id VARCHAR(120) NOT NULL,
                manifest_path TEXT NOT NULL,
                source_chain_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status VARCHAR(20) DEFAULT 'active',
                UNIQUE(domain_id, version)
            );

            CREATE TABLE IF NOT EXISTS domain_subchains (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain_id VARCHAR(30) NOT NULL,
                version INT NOT NULL,
                subchain_id VARCHAR(120) NOT NULL,
                label VARCHAR(120) NOT NULL,
                node_count INT DEFAULT 0,
                edge_count INT DEFAULT 0,
                color_key VARCHAR(40),
                payload_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(domain_id, version, subchain_id)
            );

            CREATE TABLE IF NOT EXISTS project_chain_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_chain_id VARCHAR(120) UNIQUE NOT NULL,
                domain_id VARCHAR(30) NOT NULL,
                theme_name VARCHAR(80) NOT NULL,
                subchain_id VARCHAR(120),
                payload_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS project_chain_reconciliation_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id VARCHAR(36) UNIQUE NOT NULL,
                project_chain_id VARCHAR(120) NOT NULL,
                domain_id VARCHAR(30) NOT NULL,
                subchain_id VARCHAR(120),
                result_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS graph_supplement_suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                suggestion_id VARCHAR(36) UNIQUE NOT NULL,
                domain_id VARCHAR(30) NOT NULL,
                subchain_id VARCHAR(120),
                project_chain_id VARCHAR(120),
                confidence REAL,
                status VARCHAR(20) DEFAULT 'pending',
                payload_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def save_domain_graph_artifacts(
    domain_id: str,
    graph: GraphPayload,
    subchains: list[SubchainPayload],
    *,
    root: Optional[str | Path] = None,
    version: int = 1,
    source_chain_path: str | None = None,
    persist_db: bool = False,
) -> GraphManifest:
    validate_graph_payload(graph)
    graph_root = get_graph_root(root)
    domain_root = graph_root / domain_id
    global_path = domain_root / "global_graph.json"
    subchains_path = domain_root / "subchains.json"
    manifest_path = domain_root / "graph_manifest.json"

    _write_json(global_path, graph.to_dict())
    _write_json(subchains_path, {"domain_id": domain_id, "version": version, "items": [item.to_dict() for item in subchains]})

    manifest = GraphManifest(
        domain_id=domain_id,
        version=version,
        global_graph_path=str(global_path).replace("\\", "/"),
        subchains_path=str(subchains_path).replace("\\", "/"),
        graph_id=graph.graph_id,
        source_chain_path=source_chain_path,
        metadata={"subchain_count": len(subchains)},
    )
    _write_json(manifest_path, manifest.to_dict())

    if persist_db:
        record_domain_graph_manifest(manifest, subchains)

    return manifest


def load_domain_graph_artifacts(domain_id: str, *, root: Optional[str | Path] = None) -> tuple[GraphManifest, GraphPayload, list[SubchainPayload]]:
    graph_root = get_graph_root(root)
    domain_root = graph_root / domain_id
    manifest = GraphManifest.from_dict(json.loads((domain_root / "graph_manifest.json").read_text(encoding="utf-8")))
    graph = GraphPayload.from_dict(json.loads((domain_root / "global_graph.json").read_text(encoding="utf-8")))
    subchain_payload = json.loads((domain_root / "subchains.json").read_text(encoding="utf-8"))
    items = [SubchainPayload(**item) for item in subchain_payload.get("items", [])]
    return manifest, graph, items


def record_domain_graph_manifest(
    manifest: GraphManifest,
    subchains: list[SubchainPayload],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        ensure_graph_schema(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO domain_graph_versions
                (domain_id, version, graph_id, manifest_path, source_chain_path, status)
            VALUES (?,?,?,?,?,?)
            """,
            (
                manifest.domain_id,
                manifest.version,
                manifest.graph_id,
                manifest.global_graph_path.rsplit("/", 1)[0] + "/graph_manifest.json",
                manifest.source_chain_path,
                "active",
            ),
        )
        for item in subchains:
            conn.execute(
                """
                INSERT OR REPLACE INTO domain_subchains
                    (domain_id, version, subchain_id, label, node_count, edge_count, color_key, payload_json)
                VALUES (?,?,?,?,?,?,?,?)
                """,
                (
                    manifest.domain_id,
                    manifest.version,
                    item.subchain_id,
                    item.label,
                    len(item.node_ids),
                    len(item.edge_ids),
                    item.color_key,
                    json.dumps(item.to_dict(), ensure_ascii=False),
                ),
            )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()



def record_project_chain_snapshot(
    project_chain_id: str,
    domain_id: str,
    theme_name: str,
    subchain_id: str | None,
    payload: dict,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        ensure_graph_schema(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO project_chain_snapshots
                (project_chain_id, domain_id, theme_name, subchain_id, payload_json)
            VALUES (?,?,?,?,?)
            """,
            (
                project_chain_id,
                domain_id,
                theme_name,
                subchain_id,
                json.dumps(payload, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()


def load_project_chain_snapshot(
    project_chain_id: str,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[dict]:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        ensure_graph_schema(conn)
        row = conn.execute(
            "SELECT payload_json FROM project_chain_snapshots WHERE project_chain_id=?",
            (project_chain_id,),
        ).fetchone()
        if not row or not row[0]:
            return None
        return json.loads(row[0])
    finally:
        if owns_conn:
            conn.close()


def record_reconciliation_run(
    run_id: str,
    project_chain_id: str,
    domain_id: str,
    subchain_id: str | None,
    result: dict,
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        ensure_graph_schema(conn)
        conn.execute(
            """
            INSERT OR REPLACE INTO project_chain_reconciliation_runs
                (run_id, project_chain_id, domain_id, subchain_id, result_json)
            VALUES (?,?,?,?,?)
            """,
            (
                run_id,
                project_chain_id,
                domain_id,
                subchain_id,
                json.dumps(result, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()


def record_graph_supplement_suggestions(
    suggestions: list[dict],
    *,
    conn: Optional[sqlite3.Connection] = None,
) -> None:
    if not suggestions:
        return
    owns_conn = conn is None
    conn = conn or get_conn()
    try:
        ensure_graph_schema(conn)
        for suggestion in suggestions:
            conn.execute(
                """
                INSERT OR REPLACE INTO graph_supplement_suggestions
                    (suggestion_id, domain_id, subchain_id, project_chain_id, confidence, status, payload_json)
                VALUES (?,?,?,?,?,?,?)
                """,
                (
                    suggestion["suggestion_id"],
                    suggestion["domain_id"],
                    suggestion.get("subchain_id"),
                    suggestion.get("project_chain_id"),
                    suggestion.get("confidence"),
                    suggestion.get("status", "pending"),
                    json.dumps(suggestion, ensure_ascii=False),
                ),
            )
        conn.commit()
    finally:
        if owns_conn:
            conn.close()
