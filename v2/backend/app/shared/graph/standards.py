"""Reusable standards for domain graph generation and validation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any


MAPPING_SCOPE_A_SHARE = "a_share"
MAPPING_SCOPE_OVERSEAS_REFERENCE = "overseas_reference"
MAPPING_SCOPE_NON_A_SHARE_REFERENCE = "non_a_share_reference"
MAPPING_SCOPE_VALUES = frozenset(
    {
        MAPPING_SCOPE_A_SHARE,
        MAPPING_SCOPE_OVERSEAS_REFERENCE,
        MAPPING_SCOPE_NON_A_SHARE_REFERENCE,
    }
)

CHAIN_SCHEMA_VERSION = "domain_chain_v2"

_DEFAULT_LAYER_NAMES = {
    0: "全局产业链",
    1: "一级子产业链",
    2: "关键细分环节",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def normalize_chain_structure(chain: dict[str, Any]) -> dict[str, Any]:
    """Convert a chain draft into the single canonical layered tree shape.

    ``parent`` is the persisted relationship source of truth. ``children`` is
    rebuilt from it so a hand-written or LLM-generated draft cannot preserve
    contradictory edge lists. The ``level`` spelling is accepted only while
    normalizing a draft; the returned structure always uses ``layer``.
    """
    if not isinstance(chain, dict):
        raise ValueError("产业链必须是对象")
    raw_layers = chain.get("layers")
    if not isinstance(raw_layers, list):
        raise ValueError("产业链必须使用 layers 数组")

    chain_id = _text(chain.get("chain_id"))
    chain_name = _text(chain.get("chain_name")) or chain_id or _text(chain.get("domain_id")) or "产业链"
    records: list[tuple[int, dict[str, Any], list[str]]] = []
    by_id: dict[str, dict[str, Any]] = {}
    layer_names: dict[int, str] = {}

    for fallback_layer, raw_layer in enumerate(raw_layers):
        if not isinstance(raw_layer, dict):
            raise ValueError("产业链层级必须是对象")
        raw_index = raw_layer.get("layer", raw_layer.get("level", fallback_layer))
        try:
            layer_index = int(raw_index)
        except (TypeError, ValueError) as exc:
            raise ValueError("产业链层级必须是整数") from exc
        if layer_index < 0:
            raise ValueError("产业链层级不能小于 0")
        layer_names[layer_index] = _text(raw_layer.get("name")) or _DEFAULT_LAYER_NAMES.get(
            layer_index,
            f"第 {layer_index} 层",
        )
        for raw_node in raw_layer.get("nodes") or []:
            if not isinstance(raw_node, dict):
                continue
            node = deepcopy(raw_node)
            node_id = _text(node.get("id") or node.get("node_id") or node.get("name"))
            if not node_id:
                raise ValueError(f"第 {layer_index} 层存在缺少 id 的节点")
            if node_id in by_id:
                raise ValueError(f"产业链节点 ID 重复：{node_id}")
            node["id"] = node_id
            node.pop("node_id", None)
            node["name"] = _text(node.get("name")) or node_id
            parent = _text(node.get("parent"))
            node["parent"] = parent or None
            raw_children = [
                _text(child_id)
                for child_id in node.get("children") or []
                if _text(child_id)
            ]
            node.pop("children", None)
            by_id[node_id] = node
            records.append((layer_index, node, raw_children))

    # Use explicit parents first, then fill only genuinely missing parents
    # from the draft's edge list. Conflicting edges are rejected.
    for _, node, raw_children in records:
        for child_id in raw_children:
            child = by_id.get(child_id)
            if child is None:
                raise ValueError(f"节点 {node['id']} 引用了不存在的 child：{child_id}")
            if child.get("parent") and child["parent"] != node["id"]:
                raise ValueError(
                    f"节点 {child_id} 的 parent 与 children 关系冲突："
                    f"{child['parent']} != {node['id']}"
                )
            child["parent"] = node["id"]

    node_ids = set(by_id)
    for _, node, _ in records:
        parent = _text(node.get("parent"))
        if parent and parent not in node_ids:
            raise ValueError(f"节点 {node['id']} 的 parent 不存在：{parent}")

    children_by_parent: dict[str, list[str]] = {}
    for _, node, _ in records:
        parent = _text(node.get("parent"))
        if parent:
            children_by_parent.setdefault(parent, []).append(node["id"])
    for _, node, _ in records:
        node["children"] = children_by_parent.get(node["id"], [])

    normalized_layers = []
    for layer_index in sorted(layer_names):
        normalized_layers.append(
            {
                "layer": layer_index,
                "name": layer_names[layer_index],
                "nodes": [node for current, node, _ in records if current == layer_index],
            }
        )

    normalized = {
        key: deepcopy(value)
        for key, value in chain.items()
        if key not in {"layers", "chain_path", "level"}
    }
    normalized["domain_id"] = _text(chain.get("domain_id")) or chain_id
    normalized["chain_id"] = chain_id
    normalized["chain_name"] = chain_name
    normalized["root_product"] = _text(chain.get("root_product")) or chain_name
    normalized["schema_version"] = CHAIN_SCHEMA_VERSION
    normalized["generation_rule_version"] = _text(chain.get("generation_rule_version")) or "domain_chain_v2_normalizer"
    normalized["generation_status"] = _text(chain.get("generation_status")) or "canonicalized"
    normalized["layers"] = normalized_layers
    return normalized


def resolve_mapping_scope(node: dict) -> str:
    """Return the canonical mapping scope declared by a chain node."""
    return str(node.get("mapping_scope") or "").strip()


CHAIN_INPUT_RULES = """Canonical supply and reference contract:
- supply_data contains metrics, not provenance metadata. Put evidence_status: "proxy" on the NODE itself (alongside supply_data), not inside supply_data; notes do not replace evidence_status. These are configuration estimates, not verified source facts. sanctions_risk, when supplied, is a JSON boolean, as required by existing scoring consumers.
- supply_gap_pct and price_change_6m use percentage points, e.g. 10 means 10%, not 0.10. supply_gap_pct may be negative; price_change_6m must be >= -100. expansion_cycle_months is a non-negative number of months.
- domestic_substitution_rate and supplier_concentration use the 0-100 percentage scale, e.g. 65 means 65%, not 0.65. Never infer or convert units from magnitude. Missing optional metrics are omitted, not fabricated as zero. All supplied metrics must be finite JSON numbers, not strings or booleans.
- Example: {"evidence_status":"proxy","supply_data":{"supply_gap_pct":10,"expansion_cycle_months":12,"price_change_6m":-5,"domestic_substitution_rate":65,"supplier_concentration":80}}.
- overseas_reference requires international_mapping or stocks.overseas; key_suppliers alone does not satisfy this scope. non_a_share_reference requires stocks.non_a_share or key_suppliers. Both reference scopes must have empty A-share mappings. Supplier names are configuration reference material, not independently verified citations.
"""


def has_reference_evidence(node: dict, scope: str = "") -> bool:
    """Check that a reference node carries evidence matching its scope."""
    stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
    if scope == MAPPING_SCOPE_OVERSEAS_REFERENCE:
        keys = ("international_mapping", "overseas")
    elif scope == MAPPING_SCOPE_NON_A_SHARE_REFERENCE:
        keys = ("non_a_share", "key_suppliers")
    else:
        keys = ("international_mapping", "key_suppliers", "overseas", "non_a_share")
    return any(
        bool(node.get(key)) or bool(stocks.get(key))
        for key in keys
    )


@dataclass(frozen=True, slots=True)
class DomainGraphProfile:
    name: str
    label: str
    min_nodes_error: int = 6
    min_nodes_warning: int = 12
    recommended_node_max: int = 36
    min_top_level_subchains: int = 3
    min_depth: int = 2
    dense_graph_threshold: int = 8
    min_internal_nodes: int = 3
    max_leaf_ratio_warning: float = 0.78
    leaf_ratio_min_node_count: int = 10

    def to_dict(self) -> dict:
        return asdict(self)


DEFAULT_GRANULARITY_PROFILE = DomainGraphProfile(
    name="default_domain_graph_v2",
    label="领域产业链通用标准",
)


def build_generation_standard_text(profile: DomainGraphProfile = DEFAULT_GRANULARITY_PROFILE) -> str:
    lines = [
        f"领域产业链生成标准：{profile.label} / {profile.name}",
        f"- 全局产业链建议控制在 12-36 个节点，少于 {profile.min_nodes_error} 个节点通常不可用。",
        "- 默认至少形成 3 层结构：全局链路 -> 子产业链 -> 关键节点。",
        f"- 默认至少覆盖 {profile.min_top_level_subchains} 条一级子产业链，避免整张图过于扁平。",
        "- 不要让所有节点都直接挂在根节点下，需保留中间承接环节。",
        "- 优先补齐上游材料、中游工艺/设备、下游应用或系统集成。",
        "- 对宽泛题材，项目图谱可以聚焦局部，但领域总图仍应保留完整全景。",
        "- Chain JSON must not contain only node names; every key node should include stocks.a_share, a_share_tickers, or key_suppliers for stock-pool and financial backfill workflows.",
        "- A-share mappings should use equal-length string arrays of company short names plus six-digit tickers; in JSON use the nested field \"stocks\": {\"a_share\": [\"Zhongji Innolight\"]}, never the literal key \"stocks.a_share\". Never use code/name objects or mix names into a_share_tickers.",
        "- Every layer-2 or deeper node must declare mapping_scope: a_share, overseas_reference, or non_a_share_reference. a_share nodes require paired A-share mappings; reference-only nodes follow the scope-specific contract below.",
        "- Every bottleneck-relevant node should include supply_data with supply_gap_pct, expansion_cycle_months, price_change_6m, domestic_substitution_rate, and supplier_concentration.",
        "- For exploratory graphs, unknown supply metrics may be missing. New-domain final drafts require conservative proxy coverage under the canonical contract below; never present estimates as sourced facts.",
        CHAIN_INPUT_RULES,
        "- For a new-domain final draft, the stricter creation gate overrides this visualization baseline: exactly 1 layer-0 root, at least 5 layer-1 subchains, at least 20 layer-2 details, at least 25 total nodes, 15 unique six-digit A-share codes, 60% mapping coverage among a_share-scoped layer-2 and deeper details, and 70% layer-2 and deeper supply_data coverage.",
        "- The domain ID, YAML chain reference, JSON chain_id, and chain file name must be identical; use chains/{domain_id}.json without an extra _chain suffix.",
    ]
    return "\n".join(lines)
