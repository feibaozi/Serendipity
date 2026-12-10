from __future__ import annotations

import json
import re
from typing import Any

from app.db.connection import get_conn, init_db
from app.market_discovery.candidates import get_candidate_draft
from app.shared.graph.standards import (
    MAPPING_SCOPE_A_SHARE,
    MAPPING_SCOPE_VALUES,
    has_reference_evidence,
    resolve_mapping_scope,
)


CANDIDATE_VALIDATION_RULE_VERSION = "candidate_structure_rule_v1"
IMMUTABLE_CANDIDATE_KEYS = {
    "source_snapshot_ids",
    "source_sectors",
    "scores",
    "diffusion_view",
    "related_stock_codes",
    "stock_intersection_codes",
}
ALLOWED_CANDIDATE_TYPES = {"candidate_theme", "candidate_chain", "candidate_domain"}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _json_load(value: Any, fallback: Any) -> Any:
    try:
        parsed = json.loads(value or "") if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return fallback
    return parsed if isinstance(parsed, type(fallback)) else fallback


def _candidate_payload(candidate: dict[str, Any]) -> dict[str, Any]:
    value = candidate.get("candidate")
    return value if isinstance(value, dict) else {}


def _load_revisions(candidate_id: str) -> list[dict[str, Any]]:
    init_db()
    conn = get_conn()
    try:
        rows = conn.execute(
            """
            SELECT revision_id, candidate_id, revision_no, source,
                   candidate_json, validation_json, created_at
            FROM market_discovery_candidate_revision_v2
            WHERE candidate_id=?
            ORDER BY revision_no
            """,
            (candidate_id,),
        ).fetchall()
    finally:
        conn.close()
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["candidate"] = _json_load(item.pop("candidate_json", "{}"), {})
        item["validation"] = _json_load(item.pop("validation_json", "{}"), {})
        result.append(item)
    return result


def _error(errors: list[dict[str, str]], field: str, code: str, message: str) -> None:
    errors.append({"field": field, "code": code, "message": message})


def _validate_required_chain(payload: dict[str, Any], errors: list[dict[str, str]]) -> None:
    proposed_chain = payload.get("proposed_chain")
    if proposed_chain is None:
        _error(errors, "proposed_chain", "chain_layers_missing", "候选必须在生成阶段提供标准 proposed_chain.layers。")
        return
    if not isinstance(proposed_chain, dict):
        _error(errors, "proposed_chain", "chain_not_object", "proposed_chain 必须是对象。")
        return
    layers = proposed_chain.get("layers")
    if not isinstance(layers, list):
        _error(errors, "proposed_chain.layers", "chain_layers_not_list", "产业链必须使用 layers 数组，而不是扁平 nodes/edges。")
        return
    node_rows: list[tuple[int, dict[str, Any]]] = []
    known_ids: set[str] = set()
    for layer_index, layer in enumerate(layers):
        if not isinstance(layer, dict):
            _error(errors, f"proposed_chain.layers[{layer_index}]", "chain_layer_invalid", "产业链层级必须是对象。")
            continue
        try:
            resolved_layer = int(layer.get("layer", layer_index))
        except (TypeError, ValueError):
            resolved_layer = layer_index
        nodes = layer.get("nodes")
        if not isinstance(nodes, list):
            _error(errors, f"proposed_chain.layers[{layer_index}].nodes", "chain_nodes_not_list", "产业链层级的 nodes 必须是数组。")
            continue
        for node_index, node in enumerate(nodes):
            if not isinstance(node, dict):
                _error(errors, f"proposed_chain.layers[{layer_index}].nodes[{node_index}]", "chain_node_invalid", "产业链节点必须是对象。")
                continue
            node_id = _text(node.get("id") or node.get("node_id"))
            name = _text(node.get("name"))
            if not node_id or not name:
                _error(errors, f"proposed_chain.layers[{layer_index}].nodes[{node_index}]", "chain_node_invalid", "产业链节点必须包含稳定 id 和 name。")
                continue
            if node_id in known_ids:
                _error(errors, f"proposed_chain.{node_id}", "chain_node_duplicate", "产业链节点 id 必须唯一。")
            known_ids.add(node_id)
            node_rows.append((resolved_layer, node))

    root_nodes = [node for layer, node in node_rows if layer == 0]
    if len(root_nodes) != 1:
        _error(errors, "proposed_chain.layers", "chain_root_invalid", "产业链必须且只能包含一个 layer 0 根节点。")
    for layer, node in node_rows:
        node_id = _text(node.get("id") or node.get("node_id")) or "<unknown>"
        parent = _text(node.get("parent"))
        if layer > 0 and parent not in known_ids:
            _error(errors, f"proposed_chain.{node_id}.parent", "chain_parent_invalid", "非根节点必须引用已存在的 parent。")
        if layer < 2:
            continue
        scope = resolve_mapping_scope(node)
        if scope not in MAPPING_SCOPE_VALUES:
            _error(errors, f"proposed_chain.{node_id}.mapping_scope", "mapping_scope_invalid", "细分环节必须使用标准 mapping_scope。")
            continue
        stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
        tickers = [_text(item) for item in node.get("a_share_tickers") or [] if _text(item)]
        names = [_text(item) for item in stocks.get("a_share") or [] if _text(item)]
        if scope == MAPPING_SCOPE_A_SHARE:
            if tickers or names:
                if len(tickers) != len(names) or not all(re.fullmatch(r"\d{6}", ticker) for ticker in tickers) or any(re.fullmatch(r"\d{6}", name) for name in names):
                    _error(errors, f"proposed_chain.{node_id}", "chain_mapping_invalid", "a_share 节点必须使用等长的六位代码 + 公司名数组。")
        elif tickers or names:
            _error(errors, f"proposed_chain.{node_id}", "reference_mapping_invalid", "参考节点不得填写 A 股代码或公司名映射。")
        elif not has_reference_evidence(node, scope):
            _error(errors, f"proposed_chain.{node_id}", "reference_evidence_missing", "参考节点必须提供与 mapping_scope 对应的参考证据。")


def _validate_optional_list(payload: dict[str, Any], key: str, errors: list[dict[str, str]]) -> None:
    value = payload.get(key)
    if value is not None and not isinstance(value, list):
        _error(errors, key, f"{key}_not_list", f"{key} 必须是数组。")


def validate_candidate_payload(
    candidate: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    existing = _candidate_payload(candidate)
    errors: list[dict[str, str]] = []
    source_ids = sorted({_text(item) for item in candidate.get("source_snapshot_ids") or [] if _text(item)})
    payload_ids = sorted({_text(item) for item in payload.get("source_snapshot_ids") or [] if _text(item)})
    if not payload_ids or payload_ids != source_ids:
        _error(errors, "source_snapshot_ids", "source_snapshot_ids_mismatch", "来源快照 ID 必须与候选原始来源一致。")

    candidate_type = _text(payload.get("candidate_type"))
    if candidate_type not in ALLOWED_CANDIDATE_TYPES:
        _error(errors, "candidate_type", "candidate_type_invalid", "候选类型不属于标准候选类型。")
    if not _text(payload.get("candidate_name")):
        _error(errors, "candidate_name", "candidate_name_missing", "候选名称不能为空。")
    if bool(payload.get("future_data_used")) or bool(candidate.get("future_data_used")):
        _error(errors, "future_data_used", "future_data_used", "候选不得声明使用未来数据。")

    immutable_checks: dict[str, dict[str, Any]] = {}
    for key in IMMUTABLE_CANDIDATE_KEYS:
        if key not in existing:
            immutable_checks[key] = {"status": "not_applicable", "present": False}
            continue
        unchanged = payload.get(key) == existing.get(key)
        immutable_checks[key] = {"status": "preserved" if unchanged else "changed", "present": True}
        if not unchanged:
            _error(errors, key, "immutable_field_changed", f"不可变字段 {key} 不得被修订。")

    if "unknowns" in payload and not isinstance(payload.get("unknowns"), list):
        _error(errors, "unknowns", "unknowns_not_list", "unknowns 必须是数组。")
    _validate_required_chain(payload, errors)
    _validate_optional_list(payload, "proposed_hypotheses", errors)
    _validate_optional_list(payload, "research_scope", errors)
    evidence = candidate.get("evidence") if isinstance(candidate.get("evidence"), dict) else {}
    source_refs = evidence.get("source_refs") if isinstance(evidence.get("source_refs"), list) else []
    attribution_evidence = evidence.get("attribution_evidence") if isinstance(evidence.get("attribution_evidence"), list) else []

    return {
        "status": "passed" if not errors else "blocked",
        "rule_version": CANDIDATE_VALIDATION_RULE_VERSION,
        "candidate_id": _text(candidate.get("candidate_id")),
        "source_snapshot_ids": source_ids,
        "source_snapshot_count": len(source_ids),
        "immutable_fields_preserved": not any(item["code"] == "immutable_field_changed" for item in errors),
        "immutable_field_checks": immutable_checks,
        "source_evidence": {
            "source_refs_count": len(source_refs),
            "attribution_evidence_count": len(attribution_evidence),
            "future_data_used": bool(evidence.get("future_data_used")),
        },
        "future_data_used": bool(payload.get("future_data_used")) or bool(candidate.get("future_data_used")),
        "errors": errors,
    }


def _diff_fields(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any]:
    if before is None:
        return {
            "baseline_available": False,
            "changed_fields": [],
            "protected_fields_unchanged": [],
            "protected_fields_changed": [],
        }
    changed_fields: list[dict[str, Any]] = []
    protected_unchanged: list[str] = []
    protected_changed: list[str] = []
    for key in sorted(set(before) | set(after)):
        old_value = before.get(key)
        new_value = after.get(key)
        if old_value == new_value:
            if key in IMMUTABLE_CANDIDATE_KEYS:
                protected_unchanged.append(key)
            continue
        if key in IMMUTABLE_CANDIDATE_KEYS:
            protected_changed.append(key)
        changed_fields.append({"field": key, "before": old_value, "after": new_value})
    return {
        "baseline_available": True,
        "changed_fields": changed_fields,
        "protected_fields_unchanged": protected_unchanged,
        "protected_fields_changed": protected_changed,
    }


def build_revision_diffs(candidate_id: str) -> list[dict[str, Any]]:
    revisions = _load_revisions(candidate_id)
    diffs: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    previous_revision_no: int | None = None
    for revision in revisions:
        current = revision.get("candidate") if isinstance(revision.get("candidate"), dict) else {}
        revision_no = int(revision.get("revision_no") or 0)
        if revision_no == 0 and revision.get("source") == "system_initial":
            previous = current
            previous_revision_no = 0
            continue
        diff = _diff_fields(previous, current)
        diffs.append(
            {
                "revision_id": revision.get("revision_id"),
                "revision_no": revision_no,
                "source": revision.get("source"),
                "created_at": revision.get("created_at"),
                "compared_to_revision_no": previous_revision_no,
                **diff,
            }
        )
        previous = current
        previous_revision_no = revision_no
    return list(reversed(diffs))


def validate_candidate(candidate_id: str, revision_id: str | None = None) -> dict[str, Any] | None:
    candidate = get_candidate_draft(candidate_id)
    if candidate is None:
        return None
    payload = _candidate_payload(candidate)
    revisions = _load_revisions(candidate_id)
    selected_revision = None
    if revision_id:
        selected_revision = next((item for item in revisions if item.get("revision_id") == revision_id), None)
        if selected_revision is None:
            return {
                "status": "blocked",
                "rule_version": CANDIDATE_VALIDATION_RULE_VERSION,
                "candidate_id": candidate_id,
                "errors": [{"field": "revision_id", "code": "revision_not_found", "message": "修订版本不存在。"}],
                "writes_performed": False,
            }
        payload = selected_revision.get("candidate") if isinstance(selected_revision.get("candidate"), dict) else {}
    result = validate_candidate_payload(candidate, payload)
    result["revision_id"] = selected_revision.get("revision_id") if selected_revision else None
    result["revision_no"] = selected_revision.get("revision_no") if selected_revision else candidate.get("candidate_version")
    result["revision_diffs"] = build_revision_diffs(candidate_id)
    result["writes_performed"] = False
    return result


__all__ = [
    "CANDIDATE_VALIDATION_RULE_VERSION",
    "build_revision_diffs",
    "validate_candidate",
    "validate_candidate_payload",
]
