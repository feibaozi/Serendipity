"""Build domain-level canonical graph artifacts from legacy chain JSON."""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from core.graph.schema import GraphEdge, GraphNode, GraphPayload, stable_id
from core.stock.stock_resolver import build_a_share_records_for_node, is_a_share_code, resolve_a_share_name
from core.graph.subchain_partition import build_subchain_payloads


def _iter_chain_nodes(chain_data: dict) -> Iterable[tuple[dict, str, int]]:
    if chain_data.get("layers"):
        for layer_index, layer in enumerate(chain_data.get("layers", []) or []):
            layer_name = layer.get("name") or layer.get("layer") or f"layer_{layer_index}"
            for node in layer.get("nodes", []) or []:
                yield node, str(layer_name), layer_index
        return

    global_chain = ((chain_data.get("structure") or {}).get("global_chain") or {})
    children = global_chain.get("children") or []
    if children:
        for subchain_index, subchain in enumerate(children, start=1):
            subchain_id = str(subchain.get("sub_chain_id") or subchain.get("id") or f"subchain_{subchain_index}")
            subchain_node = {
                "id": subchain_id,
                "name": subchain.get("name") or subchain_id,
                "description": subchain.get("description", ""),
                "children": [str(node.get("node_id") or node.get("id") or node.get("name")) for node in subchain.get("nodes", []) or []],
            }
            yield subchain_node, str(subchain_node["name"]), subchain_index
            for node in subchain.get("nodes", []) or []:
                payload = dict(node)
                payload["id"] = payload.get("id") or payload.get("node_id") or payload.get("name")
                payload.setdefault("parent", subchain_id)
                yield payload, str(subchain_node["name"]), subchain_index + 1
        return

    root_layer = chain_data.get("root_product") or chain_data.get("chain_name") or "chain"
    for node in chain_data.get("nodes", []) or []:
        yield node, str(root_layer), 0


def _select_subchain_roots(node_records: list[dict]) -> set[str]:
    children_by_parent: dict[str, list[str]] = defaultdict(list)
    root_ids: list[str] = []
    for record in node_records:
        parent = record.get("parent")
        node_id = record["source_node_id"]
        if parent:
            children_by_parent[str(parent)].append(node_id)
        else:
            root_ids.append(node_id)

    if len(root_ids) == 1 and len(children_by_parent.get(root_ids[0], [])) >= 2:
        return set(children_by_parent[root_ids[0]])
    if len(root_ids) >= 1:
        return set(root_ids)
    return {record["source_node_id"] for record in node_records[:1]}


def _assign_subchain(
    node_record: dict,
    record_map: dict[str, dict],
    subchain_roots: set[str],
) -> tuple[str, str]:
    cursor = node_record["source_node_id"]
    lineage = [cursor]
    while cursor and cursor not in subchain_roots:
        parent = record_map.get(cursor, {}).get("parent")
        if not parent or parent == cursor:
            break
        cursor = str(parent)
        lineage.append(cursor)

    anchor = cursor if cursor in subchain_roots else lineage[-1]
    anchor_record = record_map.get(anchor, node_record)
    label = anchor_record.get("name") or anchor_record.get("layer_name") or anchor
    return (
        stable_id(node_record["domain_id"], anchor, prefix="subchain"),
        str(label),
    )


def _build_graph_a_share_records(raw_node: dict) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    seen_codes: set[str] = set()

    def add(code: str, name: str = "", source: str = "") -> None:
        normalized_code = str(code or "").strip()
        if not is_a_share_code(normalized_code) or normalized_code in seen_codes:
            return
        normalized_name = str(name or "").strip() or resolve_a_share_name(normalized_code)
        records.append({"stock_code": normalized_code, "stock_name": normalized_name, "source": str(source or "")})
        seen_codes.add(normalized_code)

    tickers = [str(code or "").strip() for code in raw_node.get("a_share_tickers", []) or [] if is_a_share_code(code)]
    names = [str(name or "").strip() for name in ((raw_node.get("stocks") or {}).get("a_share") or []) if str(name or "").strip()]
    if names and len(names) == len(tickers):
        for name, code in zip(names, tickers):
            add(code, name, "stocks.a_share")

    for item in build_a_share_records_for_node(raw_node):
        add(item.get("stock_code", ""), item.get("stock_name", ""), item.get("source", ""))

    return records


def build_domain_global_graph(domain_id: str, chain_data: dict) -> tuple[GraphPayload, list]:
    node_records: list[dict] = []
    for raw_node, layer_name, layer_index in _iter_chain_nodes(chain_data):
        source_node_id = str(raw_node.get("id") or stable_id(domain_id, raw_node.get("name"), prefix="node"))
        node_records.append(
            {
                "domain_id": domain_id,
                "source_node_id": source_node_id,
                "name": raw_node.get("name") or source_node_id,
                "layer_name": layer_name,
                "layer_index": layer_index,
                "parent": str(raw_node.get("parent")) if raw_node.get("parent") else None,
                "children": [str(child) for child in raw_node.get("children", []) or []],
                "stocks": raw_node.get("stocks") or {},
                "raw": raw_node,
            }
        )

    record_map = {record["source_node_id"]: record for record in node_records}
    subchain_roots = _select_subchain_roots(node_records)

    nodes: list[GraphNode] = []
    for record in node_records:
        subchain_id, subchain_label = _assign_subchain(record, record_map, subchain_roots)
        a_share_records = _build_graph_a_share_records(record["raw"])
        nodes.append(
            GraphNode(
                id=stable_id(domain_id, record["source_node_id"], prefix="node"),
                label=str(record["name"]),
                kind="chain_node",
                subchain_id=subchain_id,
                tickers=[item["stock_code"] for item in a_share_records],
                tags=["bottleneck_candidate"] if record["raw"].get("supply_data") else [],
                confidence=0.95,
                metadata={
                    "source_node_id": record["source_node_id"],
                    "layer_name": record["layer_name"],
                    "layer_index": record["layer_index"],
                    "parent_source_id": record["parent"],
                    "subchain_label": subchain_label,
                    "a_share_records": a_share_records,
                },
            )
        )

    id_map = {node.metadata["source_node_id"]: node.id for node in nodes}
    edges: list[GraphEdge] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for record in node_records:
        source_id = id_map[record["source_node_id"]]
        if record["parent"] and record["parent"] in id_map:
            key = (id_map[record["parent"]], source_id, "contains")
            if key not in seen_edges:
                edges.append(GraphEdge(source=key[0], target=key[1], relation=key[2], weight=1.0, confidence=0.95))
                seen_edges.add(key)
        for child in record["children"]:
            if child in id_map:
                key = (source_id, id_map[child], "contains")
                if key not in seen_edges:
                    edges.append(GraphEdge(source=key[0], target=key[1], relation=key[2], weight=1.0, confidence=0.95))
                    seen_edges.add(key)

    global_chain = ((chain_data.get("structure") or {}).get("global_chain") or {})
    title = chain_data.get("chain_name") or chain_data.get("root_product") or global_chain.get("name") or domain_id
    graph = GraphPayload(
        graph_id=stable_id(domain_id, "global", prefix="graph"),
        domain_id=domain_id,
        scope="global",
        nodes=nodes,
        edges=edges,
        title=str(title),
        metadata={
            "source_chain_id": chain_data.get("chain_id"),
            "source_chain_name": chain_data.get("chain_name") or global_chain.get("name"),
            "root_product": chain_data.get("root_product", ""),
        },
    )
    return graph, build_subchain_payloads(graph)

