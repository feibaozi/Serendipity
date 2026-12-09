"""Build and persist canonical domain graphs from configured chain references."""

from __future__ import annotations

from copy import deepcopy
from typing import Optional

from core.chain.chain_loader import ChainLoader, get_chain_loader
from core.domain.domain_loader import DomainConfig, load_domain
from core.graph.domain_graph_generator import build_domain_global_graph
from core.graph.storage import save_domain_graph_artifacts


def _iter_raw_nodes(chain_data: dict):
    if chain_data.get("layers"):
        for layer in chain_data.get("layers", []) or []:
            for node in layer.get("nodes", []) or []:
                yield node
    else:
        for node in chain_data.get("nodes", []) or []:
            yield node


def _namespace_chain_nodes(chain_data: dict, namespace: str) -> dict:
    data = deepcopy(chain_data)
    mapping: dict[str, str] = {}
    for node in _iter_raw_nodes(data):
        raw_id = str(node.get("id") or "")
        namespaced_id = f"{namespace}__{raw_id}"
        mapping[raw_id] = namespaced_id
        node["id"] = namespaced_id

    for node in _iter_raw_nodes(data):
        parent = node.get("parent")
        if parent is not None:
            node["parent"] = mapping.get(str(parent), f"{namespace}__{parent}")
        children = node.get("children") or []
        if children:
            node["children"] = [mapping.get(str(child), f"{namespace}__{child}") for child in children]
    data["chain_id"] = f"{namespace}_{data.get('chain_id', namespace)}"
    return data


def _as_layers(chain_data: dict) -> list[dict]:
    if chain_data.get("layers"):
        return deepcopy(chain_data.get("layers", []) or [])
    return [{
        "layer": 0,
        "name": chain_data.get("chain_name") or chain_data.get("root_product") or chain_data.get("chain_id") or "chain",
        "nodes": deepcopy(chain_data.get("nodes", []) or []),
    }]


def build_domain_chain_data(
    domain_id: str,
    *,
    config: Optional[DomainConfig] = None,
    chain_loader: Optional[ChainLoader] = None,
) -> tuple[dict, str]:
    config = config or load_domain(domain_id)
    chain_loader = chain_loader or get_chain_loader()
    chain_refs = list(config.chains or [])
    if not chain_refs:
        raise ValueError(f"domain {domain_id} has no configured chains")

    loaded = []
    normalized_refs = []
    for ref in chain_refs:
        normalized = str(ref).replace("chains/", "").replace(".json", "")
        normalized_refs.append(normalized)
        loaded.append(chain_loader.load(normalized))

    if len(loaded) == 1:
        single = deepcopy(loaded[0])
        single["chain_id"] = domain_id
        single["chain_name"] = config.name
        single["description"] = config.description or single.get("description", "")
        return single, normalized_refs[0]

    merged_layers = []
    source_refs = []
    for chain in loaded:
        namespace = str(chain.get("chain_id") or "chain")
        namespaced = _namespace_chain_nodes(chain, namespace)
        merged_layers.extend(_as_layers(namespaced))
        source_refs.append(namespace)

    merged = {
        "chain_id": domain_id,
        "chain_name": config.name,
        "root_product": config.name,
        "description": config.description,
        "layers": merged_layers,
    }
    return merged, ",".join(source_refs)


def generate_and_persist_domain_graph(
    domain_id: str,
    *,
    graph_root=None,
    persist_db: bool = True,
    version: int = 1,
) -> dict:
    chain_data, source_chain_path = build_domain_chain_data(domain_id)
    graph, subchains = build_domain_global_graph(domain_id, chain_data)
    manifest = save_domain_graph_artifacts(
        domain_id,
        graph,
        subchains,
        root=graph_root,
        version=version,
        source_chain_path=source_chain_path,
        persist_db=persist_db,
    )
    return {
        "manifest": manifest.to_dict(),
        "graph": graph.to_dict(),
        "subchains": [item.to_dict() for item in subchains],
        "source_chain_path": source_chain_path,
    }
