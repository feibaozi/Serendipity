"""Typed graph payloads and validation helpers."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

VALID_GRAPH_SCOPES = {"global", "subchain", "project"}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_token(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"[^\w]+", "_", text, flags=re.UNICODE).strip("_")
    return text


def stable_id(*parts: Any, prefix: str | None = None) -> str:
    """Build a readable, deterministic identifier."""
    normalized = [_normalize_token(part) for part in parts if str(part or "").strip()]
    visible = [part for part in normalized if part]
    seed = "|".join(str(part or "").strip() for part in parts)
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]
    base = "_".join(visible)[:72] if visible else digest
    if prefix:
        return f"{_normalize_token(prefix)}_{base}_{digest}"
    return f"{base}_{digest}" if digest not in base else base


@dataclass(slots=True)
class GraphNode:
    id: str
    label: str
    kind: str = "node"
    subchain_id: str | None = None
    tickers: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GraphEdge:
    source: str
    target: str
    relation: str = "depends_on"
    weight: float = 1.0
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GraphPayload:
    graph_id: str
    domain_id: str
    scope: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    title: str = ""
    version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["nodes"] = [node.to_dict() for node in self.nodes]
        payload["edges"] = [edge.to_dict() for edge in self.edges]
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "GraphPayload":
        return cls(
            graph_id=payload["graph_id"],
            domain_id=payload["domain_id"],
            scope=payload["scope"],
            nodes=[GraphNode(**node) for node in payload.get("nodes", [])],
            edges=[GraphEdge(**edge) for edge in payload.get("edges", [])],
            title=payload.get("title", ""),
            version=int(payload.get("version", 1)),
            metadata=dict(payload.get("metadata") or {}),
            created_at=payload.get("created_at", utc_now_iso()),
        )


@dataclass(slots=True)
class SubchainPayload:
    subchain_id: str
    label: str
    color_key: str
    node_ids: list[str]
    edge_ids: list[str] = field(default_factory=list)
    graph: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class GraphManifest:
    domain_id: str
    version: int
    global_graph_path: str
    subchains_path: str
    graph_id: str
    source_chain_path: str | None = None
    created_at: str = field(default_factory=utc_now_iso)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "GraphManifest":
        return cls(
            domain_id=payload["domain_id"],
            version=int(payload["version"]),
            global_graph_path=payload["global_graph_path"],
            subchains_path=payload["subchains_path"],
            graph_id=payload["graph_id"],
            source_chain_path=payload.get("source_chain_path"),
            created_at=payload.get("created_at", utc_now_iso()),
            metadata=dict(payload.get("metadata") or {}),
        )


def validate_graph_payload(payload: GraphPayload | dict[str, Any]) -> None:
    graph = payload if isinstance(payload, GraphPayload) else GraphPayload.from_dict(payload)
    if not graph.graph_id:
        raise ValueError("graph_id is required")
    if not graph.domain_id:
        raise ValueError("domain_id is required")
    if graph.scope not in VALID_GRAPH_SCOPES:
        raise ValueError(f"unsupported graph scope: {graph.scope}")

    node_ids = [node.id for node in graph.nodes]
    if len(node_ids) != len(set(node_ids)):
        raise ValueError("graph nodes must have unique ids")

    known_node_ids = set(node_ids)
    for edge in graph.edges:
        if edge.source not in known_node_ids or edge.target not in known_node_ids:
            raise ValueError("graph edge endpoints must reference existing nodes")


def edge_id(source: str, target: str, relation: str) -> str:
    return stable_id(source, relation, target, prefix="edge")


def summarize_node_ids(nodes: Iterable[GraphNode]) -> list[str]:
    return [node.id for node in nodes]

