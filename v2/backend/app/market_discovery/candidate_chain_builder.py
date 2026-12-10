from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import date
from typing import Any

from app.db.connection import get_conn, init_db
from app.domains.catalog import load_domain_chain
from app.domains.configuration import validate_domain_draft
from app.market_universe.sector_source_contract import resolve_business_sector_source
from app.shared.graph.standards import (
    MAPPING_SCOPE_A_SHARE,
    MAPPING_SCOPE_NON_A_SHARE_REFERENCE,
    MAPPING_SCOPE_OVERSEAS_REFERENCE,
    MAPPING_SCOPE_VALUES,
    normalize_chain_structure,
)


CANDIDATE_CHAIN_RULE_VERSION = "candidate_chain_rule_v3"
_DETAILS_PER_SUBCHAIN = 4
_SCAFFOLD_SUBCHAINS = (
    ("upstream", "上游资源与原料"),
    ("core_process", "核心设备与工艺"),
    ("midstream", "中游制造与加工"),
    ("downstream", "下游应用与系统"),
    ("support", "配套服务与回收"),
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _unique(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        item = _text(value)
        if item and item not in result:
            result.append(item)
    return result


def _normalize_code(value: Any) -> str:
    match = re.search(r"(?<!\d)(\d{6})(?!\d)", _text(value))
    return match.group(1) if match else ""


def _valid_code(value: Any) -> bool:
    return bool(re.fullmatch(r"\d{6}", _text(value)))


def _usable_name(value: Any) -> bool:
    name = _text(value)
    return bool(name) and not _valid_code(name) and name not in {"未知", "待核验", "暂无"}


def _resolve_sector_source_id(source_sectors: list[dict[str, Any]]) -> str:
    source_ids = {
        _text(item.get("sector_source_id"))
        for item in source_sectors
        if _text(item.get("sector_source_id"))
    }
    if len(source_ids) > 1:
        raise ValueError("candidate source sectors must use one sector source")
    return resolve_business_sector_source(next(iter(source_ids), None))


def _suggested_domain_id(candidate_id: str) -> str:
    safe_id = re.sub(r"[^a-z0-9]+", "_", _text(candidate_id).lower()).strip("_")
    return f"reverse_{safe_id}"[:64]


def _load_stock_names(codes: list[str]) -> dict[str, str]:
    normalized_codes = sorted({_text(code) for code in codes if _valid_code(code)})
    if not normalized_codes:
        return {}
    init_db()
    placeholders = ",".join("?" for _ in normalized_codes)
    conn = get_conn()
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stock_basic_v2'"
        ).fetchone()
        if not has_table:
            return {}
        rows = conn.execute(
            f"""
            SELECT stock_code, stock_name, quality_status, fetched_at
            FROM stock_basic_v2
            WHERE stock_code IN ({placeholders})
            ORDER BY stock_code,
                     CASE lower(COALESCE(quality_status, ''))
                         WHEN 'passed' THEN 0
                         WHEN 'verified' THEN 1
                         ELSE 2
                     END,
                     fetched_at DESC
            """,
            normalized_codes,
        ).fetchall()
    finally:
        conn.close()
    result: dict[str, str] = {}
    for row in rows:
        code = _normalize_code(row["stock_code"])
        name = _text(row["stock_name"])
        if code and code not in result and _usable_name(name):
            result[code] = name
    return result


def _load_sector_member_codes(
    source_sectors: list[dict[str, Any]],
    trigger_date: str,
    sector_source_id: str | None,
) -> list[str]:
    if not source_sectors:
        return []
    sector_source_id = resolve_business_sector_source(sector_source_id)
    clauses: list[str] = []
    params: list[Any] = []
    for sector in source_sectors:
        sector_type = _text(sector.get("sector_type"))
        sector_code = _text(sector.get("sector_code"))
        if not sector_type or not sector_code:
            continue
        clauses.append("(sector_type=? AND sector_code=? AND as_of_date=?)")
        params.extend([sector_type, sector_code, trigger_date])
    if not clauses:
        return []
    init_db()
    conn = get_conn()
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='choice_sector_membership_v2'"
        ).fetchone()
        if not has_table:
            return []
        rows = conn.execute(
            f"""
            SELECT stock_code
            FROM choice_sector_membership_v2
            WHERE source_id=?
              AND is_member=1
              AND lower(COALESCE(quality_status, '')) IN ('passed', 'verified')
              AND ({' OR '.join(clauses)})
            ORDER BY stock_code
            """,
            [sector_source_id, *params],
        ).fetchall()
    finally:
        conn.close()
    return sorted({_normalize_code(row["stock_code"]) for row in rows if _normalize_code(row["stock_code"])})


def _mapping_pairs(node: dict[str, Any], names_by_code: dict[str, str]) -> tuple[list[str], list[str]]:
    stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
    raw_codes = list(node.get("a_share_tickers") or [])
    raw_names = list(stocks.get("a_share") or [])
    codes = [_normalize_code(value) for value in raw_codes]
    codes = [code for code in codes if _valid_code(code)]
    if not codes:
        codes = [_normalize_code(value) for value in raw_names]
        codes = [code for code in codes if _valid_code(code)]
    paired_names: list[str] = []
    paired_codes: list[str] = []
    for index, code in enumerate(codes):
        existing_name = raw_names[index] if index < len(raw_names) else ""
        name = names_by_code.get(code) or (_text(existing_name) if _usable_name(existing_name) else "")
        if not name or code in paired_codes:
            continue
        paired_codes.append(code)
        paired_names.append(name)
    return paired_codes, paired_names


def _source_refs(
    source_sectors: list[dict[str, Any]],
    trigger_date: str,
    sector_source_id: str | None,
) -> list[dict[str, Any]]:
    sector_source_id = resolve_business_sector_source(sector_source_id)
    membership_table = "choice_sector_membership_v2"
    membership_fields = ["sector_type", "sector_code", "stock_code", "as_of_date", "is_member"]
    membership_fields.insert(0, "source_id")
    return [
        {
            "table": membership_table,
            "fields": membership_fields,
            "trade_dates": [trigger_date],
            "quality_status": "passed/verified",
            "source_id": sector_source_id,
            "source_sectors": [
                {
                    "sector_type": _text(item.get("sector_type")),
                    "sector_code": _text(item.get("sector_code")),
                    "sector_name": _text(item.get("sector_name")),
                    "sector_source_id": _text(item.get("sector_source_id")) or None,
                }
                for item in source_sectors
            ],
        },
        {
            "table": "stock_basic_v2",
            "fields": ["stock_code", "stock_name"],
            "selection_rule": "passed_then_verified_then_latest_fetched_at",
        },
    ]


def _scaffold_chain(
    *,
    chain_id: str,
    chain_name: str,
    source_sectors: list[dict[str, Any]],
    member_codes: list[str],
    names_by_code: dict[str, str],
    sector_source_id: str | None,
) -> dict[str, Any]:
    root_id = "candidate_root"
    layers: list[dict[str, Any]] = [
        {
            "layer": 0,
            "name": "全局主线",
            "nodes": [
                {
                    "id": root_id,
                    "name": chain_name,
                    "parent": None,
                    "type": "root",
                    "description": "由市场板块异动生成的候选产业链根节点。",
                }
            ],
        }
    ]
    subchain_nodes: list[dict[str, Any]] = []
    detail_nodes: list[dict[str, Any]] = []
    source_pairs = [(code, names_by_code[code]) for code in member_codes if code in names_by_code]
    pair_codes = [code for code, _ in source_pairs]
    pair_names = [name for _, name in source_pairs]
    for subchain_index, (subchain_key, subchain_name) in enumerate(_SCAFFOLD_SUBCHAINS, start=1):
        subchain_id = f"candidate_{subchain_key}"
        detail_ids: list[str] = []
        subchain_nodes.append(
            {
                "id": subchain_id,
                "name": subchain_name,
                "parent": root_id,
                "type": "subchain",
            }
        )
        for detail_index in range(1, _DETAILS_PER_SUBCHAIN + 1):
            detail_id = f"{subchain_id}_detail_{detail_index}"
            detail_ids.append(detail_id)
            node: dict[str, Any] = {
                "id": detail_id,
                "name": "板块成分观察池（待归因）" if subchain_index == 1 and detail_index == 1 else f"{subchain_name}·待核验环节{detail_index}",
                "parent": subchain_id,
                "type": "detail",
                "mapping_scope": MAPPING_SCOPE_A_SHARE,
                "mapping_status": "pending_node_attribution",
                "notes": ["该节点由候选生成规则创建，未将板块成分股强行归入具体环节。"],
            }
            if subchain_index == 1 and detail_index == 1 and pair_codes:
                node["stocks"] = {"a_share": pair_names}
                node["a_share_tickers"] = pair_codes
                node["mapping_source"] = "choice_sector_membership_v2+stock_basic_v2"
            detail_nodes.append(node)
        subchain_nodes[-1]["children"] = detail_ids
    layers.append({"layer": 1, "name": "一级子产业链", "nodes": subchain_nodes})
    layers.append({"layer": 2, "name": "关键细分环节", "nodes": detail_nodes})
    return {
        "domain_id": chain_id,
        "chain_id": chain_id,
        "chain_name": chain_name,
        "root_product": chain_name,
        "generation_rule_version": CANDIDATE_CHAIN_RULE_VERSION,
        "generation_status": "scaffold_pending_review",
        "source_sectors": [
            {
                "sector_type": _text(item.get("sector_type")),
                "sector_code": _text(item.get("sector_code")),
                "sector_name": _text(item.get("sector_name")),
                "sector_source_id": _text(item.get("sector_source_id")) or None,
            }
            for item in source_sectors
        ],
        "sector_source_id": sector_source_id,
        "layers": layers,
    }


def _sanitize_existing_chain(
    chain: dict[str, Any],
    *,
    chain_id: str,
    chain_name: str,
    names_by_code: dict[str, str],
    sector_source_id: str | None,
) -> dict[str, Any] | None:
    raw_layers = chain.get("layers")
    if not isinstance(raw_layers, list):
        return None
    normalized_layers: list[dict[str, Any]] = []
    known_ids: set[str] = set()
    layer_nodes: list[tuple[int, dict[str, Any]]] = []
    for raw_layer in raw_layers:
        if not isinstance(raw_layer, dict):
            continue
        try:
            layer_index = int(raw_layer.get("layer"))
        except (TypeError, ValueError):
            continue
        for node_index, raw_node in enumerate(raw_layer.get("nodes") or []):
            if not isinstance(raw_node, dict):
                continue
            node = deepcopy(raw_node)
            base_id = _text(node.get("id") or node.get("node_id") or node.get("name")) or f"candidate_node_{layer_index}_{node_index}"
            node_id = base_id
            suffix = 2
            while node_id in known_ids:
                node_id = f"{base_id}_{suffix}"
                suffix += 1
            known_ids.add(node_id)
            node["id"] = node_id
            node.pop("node_id", None)
            node["name"] = _text(node.get("name")) or node_id
            node["_candidate_layer"] = layer_index
            layer_nodes.append((layer_index, node))
    if not layer_nodes:
        return None
    ids_by_layer = {layer: [node["id"] for current_layer, node in layer_nodes if current_layer == layer] for layer in sorted({item[0] for item in layer_nodes})}
    all_ids = set(known_ids)
    for layer_index, node in layer_nodes:
        if layer_index == 0:
            node["parent"] = None
        else:
            parent = _text(node.get("parent"))
            if parent not in all_ids:
                previous_ids = ids_by_layer.get(layer_index - 1) or ids_by_layer.get(0) or []
                node["parent"] = previous_ids[0] if previous_ids else None
        codes, names = _mapping_pairs(node, names_by_code)
        stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
        scope = _text(node.get("mapping_scope"))
        if codes:
            node["mapping_scope"] = MAPPING_SCOPE_A_SHARE
            node["stocks"] = {**stocks, "a_share": names}
            node["a_share_tickers"] = codes
            node["mapping_source"] = "choice_sector_membership_v2+stock_basic_v2"
        elif layer_index >= 2:
            if scope not in MAPPING_SCOPE_VALUES:
                has_overseas = bool(stocks.get("overseas") or node.get("international_mapping"))
                has_reference = bool(stocks.get("non_a_share") or node.get("key_suppliers"))
                scope = MAPPING_SCOPE_OVERSEAS_REFERENCE if has_overseas else MAPPING_SCOPE_NON_A_SHARE_REFERENCE if has_reference else MAPPING_SCOPE_A_SHARE
            node["mapping_scope"] = scope
            if scope != MAPPING_SCOPE_A_SHARE:
                node.pop("a_share_tickers", None)
                if isinstance(node.get("stocks"), dict):
                    node["stocks"].pop("a_share", None)
        node.pop("_candidate_layer", None)
    children_by_parent: dict[str, list[str]] = {}
    for layer_index, node in layer_nodes:
        parent = _text(node.get("parent"))
        if parent:
            children_by_parent.setdefault(parent, []).append(node["id"])
    for _, node in layer_nodes:
        node["children"] = _unique(children_by_parent.get(node["id"], []))
    for layer_index in sorted({item[0] for item in layer_nodes}):
        def _layer_name(raw_layer: Any) -> str:
            if not isinstance(raw_layer, dict):
                return ""
            try:
                raw_index = int(raw_layer.get("layer", -1))
            except (TypeError, ValueError):
                return ""
            return _text(raw_layer.get("name")) if raw_index == layer_index else ""

        normalized_layers.append(
            {
                "layer": layer_index,
                "name": next((name for name in (_layer_name(raw_layer) for raw_layer in raw_layers) if name), f"第 {layer_index} 层"),
                "nodes": [node for current_layer, node in layer_nodes if current_layer == layer_index],
            }
        )
    return {
        **{key: deepcopy(value) for key, value in chain.items() if key not in {"layers", "chain_path", "domain_id", "chain_id", "chain_name"}},
        "domain_id": chain_id,
        "chain_id": chain_id,
        "chain_name": chain_name,
        "root_product": _text(chain.get("root_product")) or chain_name,
        "generation_rule_version": CANDIDATE_CHAIN_RULE_VERSION,
        "generation_status": "matched_existing_chain_normalized",
        "sector_source_id": sector_source_id,
        "layers": normalized_layers,
    }


def _candidate_domain_yaml(candidate_id: str, domain_id: str, domain_name: str, trigger_date: str, source_refs: list[dict[str, Any]]) -> str:
    import yaml

    return yaml.safe_dump(
        {
            "domain": {
                "id": domain_id,
                "name": domain_name,
                "description": "由市场板块异动候选生成，正式保存前必须完成用户审阅。",
            },
            "history": {
                "effective_from": trigger_date,
                "config_version": "reverse_discovery_candidate_v2",
                "chain_version": CANDIDATE_CHAIN_RULE_VERSION,
            },
            "chains": [f"chains/{domain_id}.json"],
            "keywords": {"aliases": [domain_name]},
            "data_sources": {
                "reverse_discovery": {
                    "candidate_id": candidate_id,
                    "source_refs": source_refs,
                    "future_data_used": False,
                }
            },
        },
        allow_unicode=True,
        sort_keys=False,
    )


def _formal_readiness(
    *,
    candidate_id: str,
    candidate_name: str,
    trigger_date: str,
    chain: dict[str, Any],
    source_refs: list[dict[str, Any]],
) -> dict[str, Any]:
    domain_id = _suggested_domain_id(candidate_id)
    chain_json = json.dumps(chain, ensure_ascii=False, indent=2)
    domain_yaml = _candidate_domain_yaml(candidate_id, domain_id, candidate_name, trigger_date, source_refs)
    result = validate_domain_draft(domain_id, domain_yaml, chain_json)
    return {
        "status": "passed" if result.get("passed") else "partial",
        "passed": bool(result.get("passed")),
        "issues": result.get("issues", []),
        "metrics": result.get("metrics", {}),
        "blocking_reasons": [item.get("code", "formal_configuration_validation_blocked") for item in result.get("issues", [])],
    }


def assess_candidate_chain(
    *,
    candidate_id: str,
    candidate_name: str,
    trigger_date: str,
    proposed_chain: dict[str, Any],
    source_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run the same formal gate used by candidate preview without writing files."""
    if not isinstance(proposed_chain, dict):
        return {
            "status": "blocked",
            "passed": False,
            "issues": [{"code": "CHAIN_JSON_NOT_OBJECT", "message": "proposed_chain 必须是对象。"}],
            "metrics": {},
            "blocking_reasons": ["CHAIN_JSON_NOT_OBJECT"],
        }
    refs = source_refs or []
    try:
        normalized_date = date.fromisoformat(_text(trigger_date)[:10]).isoformat()
    except ValueError:
        return {
            "status": "blocked",
            "passed": False,
            "issues": [{"code": "DOMAIN_EFFECTIVE_FROM_INVALID", "message": "候选触发日必须是 YYYY-MM-DD。"}],
            "metrics": {},
            "blocking_reasons": ["DOMAIN_EFFECTIVE_FROM_INVALID"],
        }
    return _formal_readiness(
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        trigger_date=normalized_date,
        chain=proposed_chain,
        source_refs=refs,
    )


def build_candidate_chain(
    *,
    candidate_id: str,
    candidate_name: str,
    trigger_date: str,
    source_sectors: list[dict[str, Any]],
    domain_matches: list[dict[str, Any]],
    related_stock_codes: list[str],
) -> dict[str, Any]:
    normalized_date = date.fromisoformat(_text(trigger_date)[:10]).isoformat()
    domain_id = _suggested_domain_id(candidate_id)
    sector_source_id = _resolve_sector_source_id(source_sectors)
    source_member_codes = _load_sector_member_codes(source_sectors, normalized_date, sector_source_id)
    related_codes = [_normalize_code(code) for code in related_stock_codes]
    member_codes = sorted({code for code in source_member_codes + related_codes if _valid_code(code)})
    names_by_code = _load_stock_names(member_codes)
    chain: dict[str, Any] | None = None
    matched_domain_id = ""
    for relation in sorted(domain_matches, key=lambda item: _text(item.get("domain_id"))):
        relation_domain_id = _text(relation.get("domain_id"))
        if not relation_domain_id:
            continue
        try:
            existing = load_domain_chain(relation_domain_id)
        except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError):
            continue
        chain = _sanitize_existing_chain(
            existing,
            chain_id=domain_id,
            chain_name=candidate_name,
            names_by_code=names_by_code,
            sector_source_id=sector_source_id,
        )
        if chain is not None:
            matched_domain_id = relation_domain_id
            break
    if chain is None:
        chain = _scaffold_chain(
            chain_id=domain_id,
            chain_name=candidate_name,
            source_sectors=source_sectors,
            member_codes=member_codes,
            names_by_code=names_by_code,
            sector_source_id=sector_source_id,
        )
    refs = _source_refs(source_sectors, normalized_date, sector_source_id)
    chain = normalize_chain_structure(chain)
    chain["sector_source_id"] = sector_source_id
    chain["source_sectors"] = [
        {
            "sector_type": _text(item.get("sector_type")),
            "sector_code": _text(item.get("sector_code")),
            "sector_name": _text(item.get("sector_name")),
            "sector_source_id": _text(item.get("sector_source_id")) or None,
        }
        for item in source_sectors
    ]
    chain["source_refs"] = refs
    formal_readiness = _formal_readiness(
        candidate_id=candidate_id,
        candidate_name=candidate_name,
        trigger_date=normalized_date,
        chain=chain,
        source_refs=refs,
    )
    mapped_codes = {
        _normalize_code(code)
        for layer in chain.get("layers") or []
        if isinstance(layer, dict)
        for node in layer.get("nodes") or []
        if isinstance(node, dict)
        for code in node.get("a_share_tickers") or []
        if _valid_code(code)
    }
    return {
        "proposed_chain": chain,
        "chain_generation": {
            "rule_version": CANDIDATE_CHAIN_RULE_VERSION,
            "strategy": "existing_domain_reference" if matched_domain_id else "deterministic_market_sector_scaffold",
            "matched_domain_id": matched_domain_id or None,
            "sector_source_id": sector_source_id,
            "source_member_count": len(source_member_codes),
            "source_member_named_count": len(set(source_member_codes) & set(names_by_code)),
            "related_code_count": len(member_codes),
            "mapped_code_count": len(mapped_codes),
            "unmapped_codes": sorted(set(member_codes) - mapped_codes),
            "source_refs": refs,
        },
        "formal_readiness": formal_readiness,
    }


__all__ = ["CANDIDATE_CHAIN_RULE_VERSION", "assess_candidate_chain", "build_candidate_chain"]
