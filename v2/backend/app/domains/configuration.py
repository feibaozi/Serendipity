from __future__ import annotations

import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from datetime import date
from pathlib import Path
from threading import RLock
from typing import Any

import yaml
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.db.connection import get_project_root
from app.shared.graph.standards import (
    MAPPING_SCOPE_A_SHARE,
    MAPPING_SCOPE_VALUES,
    has_reference_evidence,
    normalize_chain_structure,
    resolve_mapping_scope,
)
from app.shared.stock.stock_resolver import normalize_a_share_mapping_chain


DOMAIN_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
MIN_SUBCHAINS = 5
MIN_TOTAL_NODES = 25
MIN_DETAIL_NODES = 15
MIN_TICKERS = 15
MIN_MAPPING_COVERAGE = 60.0
_SAVE_LOCK = RLock()
MIN_SUPPLY_COVERAGE = 70.0
SCORING_OVERRIDES_V2_KEYS = {
    "bottleneck_v2": {
        "supply_gap", "expansion_cycle", "price_signal", "substitution_gap", "concentration", "sanctions_risk",
    },
    "industrial_logic_v1": {
        "supply_gap", "expansion_cycle", "localization_gap", "supplier_concentration", "sanctions_risk", "supplier_visibility", "mapping_breadth",
    },
    "market_confirmation_v2": {
        "stock_score_quality", "stock_momentum_breadth", "capital_flow_confirmation", "fact_quality",
    },
    "mainline_components_v3": {"industrial_logic", "market_confirmation"},
    "chain_opportunity_v2": {
        "bottleneck_strength", "profit_transmission", "price_elasticity",
        "substitution_space", "a_share_mapping",
    },
}


def _issue(code: str, message: str, detail: str = "") -> dict[str, str]:
    return {"severity": "error", "code": code, "message": message, "detail": detail}


def _strip_code_fence(content: str, language: str) -> str:
    text = str(content or "").strip()
    match = re.fullmatch(rf"```{language}\s*\n?(.*?)\n?```", text, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else text


def _parse_yaml(content: str) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    try:
        value = yaml.safe_load(_strip_code_fence(content, "yaml"))
    except yaml.YAMLError as exc:
        return None, [_issue("YAML_PARSE_FAILED", "领域 YAML 无法解析。", str(exc))]
    if not isinstance(value, dict):
        return None, [_issue("YAML_NOT_MAPPING", "领域 YAML 必须解析为对象。")]
    return value, []


def _parse_json(content: str) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    text = _strip_code_fence(content, "json")
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [_issue("CHAIN_JSON_PARSE_FAILED", "产业链 JSON 无法解析。", str(exc))]
    if not isinstance(value, dict):
        return None, [_issue("CHAIN_JSON_NOT_OBJECT", "产业链 JSON 必须解析为对象。")]
    return value, []


def _iter_layer_nodes(chain: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for layer in chain.get("layers") or []:
        if not isinstance(layer, dict):
            continue
        try:
            layer_index = int(layer.get("layer"))
        except (TypeError, ValueError):
            continue
        for raw_node in layer.get("nodes") or []:
            if isinstance(raw_node, dict):
                node = dict(raw_node)
                node["_layer"] = layer_index
                rows.append(node)
    return rows


def _is_complete_mapping(node: dict[str, Any]) -> bool:
    stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
    names = [str(item or "").strip() for item in stocks.get("a_share") or [] if str(item or "").strip()]
    tickers = [str(item or "").strip() for item in node.get("a_share_tickers") or [] if str(item or "").strip()]
    return bool(names) and bool(tickers) and len(names) == len(tickers) and all(re.fullmatch(r"\d{6}", item) for item in tickers)


def _has_supply_data(node: dict[str, Any]) -> bool:
    supply = node.get("supply_data")
    if not isinstance(supply, dict):
        return False
    return all(type(supply.get(key)) in (int, float) and math.isfinite(supply[key])
               for key in ("supply_gap_pct", "expansion_cycle_months", "price_change_6m"))


def _stock_registry_issues(nodes, stock_profiles):
    from app.db.connection import get_v2_db_path
    from app.object_graph.stock_preparation import stock_record

    symbols = {item['symbol'].split('.')[0]: item['symbol'] for item in stock_profiles}
    issues = []
    try:
        conn = sqlite3.connect(get_v2_db_path().resolve().as_uri() + '?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        try:
            records = {}
            for code, symbol in symbols.items():
                try:
                    _, rows = stock_record(conn, symbol)
                    records[code] = rows[0]['stock_name']
                except ValueError as exc:
                    issues.append(_issue('STOCK_REGISTRY_MAPPING_INVALID',
                                         '映射证券必须与本地证券主表中的代码、交易所和名称一致。', f'{symbol}: {exc}'))
            for node in nodes:
                for code, name in zip(node.get('a_share_tickers') or [], (node.get('stocks') or {}).get('a_share') or []):
                    if code in records and name != records[code]:
                        issues.append(_issue('STOCK_REGISTRY_MAPPING_INVALID',
                                             'A股名称与证券主表不一致，不能凭模型猜配公司。',
                                             f'{node["id"]}: {code}, expected={records[code]}, actual={name}'))
        finally:
            conn.close()
    except sqlite3.Error:
        issues.append(_issue('STOCK_REGISTRY_UNAVAILABLE', '证券主表不可用，不能验证新领域的个股映射。'))
    return issues


def _validate_v2_scoring_overrides(
    yaml_data: dict[str, Any],
    issues: list[dict[str, str]],
    *,
    required: bool,
) -> None:
    if "scoring_overrides" in yaml_data:
        issues.append(_issue("SCORING_OVERRIDES_RETIRED", "scoring_overrides 已退役，请仅使用当前 scoring_overrides_v2。"))
    raw = yaml_data.get("scoring_overrides_v2")
    if raw is None:
        if required:
            issues.append(_issue("SCORING_OVERRIDES_V2_MISSING", "新领域必须包含 scoring_overrides_v2。", "请使用当前提示词中的五个标准评分区块。"))
        return
    if not isinstance(raw, dict):
        issues.append(_issue("SCORING_OVERRIDES_V2_INVALID", "scoring_overrides_v2 必须是对象。"))
        return
    unknown_sections = sorted(set(raw) - set(SCORING_OVERRIDES_V2_KEYS))
    if unknown_sections:
        issues.append(_issue("SCORING_OVERRIDES_V2_SECTION_INVALID", "存在已退役或未知评分区块。", ", ".join(unknown_sections)))
    for section, expected_keys in SCORING_OVERRIDES_V2_KEYS.items():
        values = raw.get(section)
        if not isinstance(values, dict):
            issues.append(_issue("SCORING_OVERRIDES_V2_SECTION_INVALID", f"scoring_overrides_v2.{section} 必须是对象。"))
            continue
        actual_keys = {str(key) for key in values}
        missing_keys = sorted(expected_keys - actual_keys)
        unknown_keys = sorted(actual_keys - expected_keys)
        if missing_keys:
            issues.append(_issue("SCORING_OVERRIDES_V2_KEYS_MISSING", f"scoring_overrides_v2.{section} 缺少标准因子。", ", ".join(missing_keys)))
        if unknown_keys:
            issues.append(_issue("SCORING_OVERRIDES_V2_KEYS_INVALID", f"scoring_overrides_v2.{section} 存在未知因子。", ", ".join(unknown_keys)))
        numeric_values: list[float] = []
        for key in expected_keys:
            if key not in values:
                continue
            try:
                if isinstance(values[key], bool) or not isinstance(values[key], (int, float)):
                    raise ValueError("weight must be a number")
                number = float(values[key])
            except (TypeError, ValueError):
                issues.append(_issue("SCORING_OVERRIDES_V2_VALUE_INVALID", f"scoring_overrides_v2.{section}.{key} 必须是非负数字。", str(values[key])))
                continue
            if not math.isfinite(number) or number < 0:
                issues.append(_issue("SCORING_OVERRIDES_V2_VALUE_INVALID", f"scoring_overrides_v2.{section}.{key} 必须是非负数字。", str(values[key])))
                continue
            numeric_values.append(number)
        if numeric_values and abs(sum(numeric_values) - 1.0) > 0.02:
            issues.append(_issue("SCORING_OVERRIDES_V2_SUM_INVALID", f"scoring_overrides_v2.{section} 权重和必须接近 1.0。", f"当前为 {sum(numeric_values):.4f}"))


def validate_domain_draft(
    domain_id: str,
    domain_yaml: str,
    chain_json: str,
    *,
    creation_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_id = str(domain_id or "").strip()
    issues: list[dict[str, str]] = []
    metrics: dict[str, Any] = {}

    if not DOMAIN_ID_PATTERN.fullmatch(normalized_id):
        issues.append(_issue("DOMAIN_ID_INVALID", "领域 ID 必须是 3-64 位小写字母、数字或下划线，且以字母开头。", normalized_id or "<empty>"))

    if creation_context:
        from app.domains.creation import apply_creation_metadata

        domain_yaml = apply_creation_metadata(domain_yaml, creation_context)
    yaml_data, yaml_issues = _parse_yaml(domain_yaml)
    issues.extend(yaml_issues)
    chain_data, chain_issues = _parse_json(chain_json)
    issues.extend(chain_issues)
    if yaml_data is None or chain_data is None:
        return {"passed": False, "issues": issues, "metrics": metrics, "normalized_domain_yaml": None, "normalized_chain_json": None}
    if not chain_data:
        issues.append(_issue("CHAIN_JSON_EMPTY", "产业链 JSON 为空，请让向导继续生成完整的标准产业链草稿。"))
        return {"passed": False, "issues": issues, "metrics": metrics, "normalized_domain_yaml": None, "normalized_chain_json": None}

    chain_data = normalize_a_share_mapping_chain(chain_data)
    try:
        chain_data = normalize_chain_structure(chain_data)
    except ValueError as exc:
        issues.append(_issue("CHAIN_SCHEMA_INVALID", "产业链 JSON 无法标准化为统一树结构。", str(exc)))
        return {
            "passed": False,
            "issues": issues,
            "metrics": metrics,
            "normalized_domain_yaml": None,
            "normalized_chain_json": None,
        }

    domain = yaml_data.get("domain")
    if not isinstance(domain, dict):
        issues.append(_issue("DOMAIN_SECTION_INVALID", "YAML 必须包含 domain 对象。"))
    else:
        if str(domain.get("id") or "").strip() != normalized_id:
            issues.append(_issue("DOMAIN_ID_MISMATCH", "domain.id 必须与领域 ID 一致。", f"期望 {normalized_id}，实际为 {domain.get('id') or '<empty>'}"))
        if not str(domain.get("name") or "").strip():
            issues.append(_issue("DOMAIN_NAME_MISSING", "domain.name 不能为空。"))

    history = yaml_data.get("history")
    if not isinstance(history, dict):
        issues.append(_issue("DOMAIN_HISTORY_MISSING", "领域必须包含 history.effective_from、config_version 和 chain_version。"))
    else:
        try:
            date.fromisoformat(str(history.get("effective_from") or "")[:10])
        except ValueError:
            issues.append(_issue("DOMAIN_EFFECTIVE_FROM_INVALID", "history.effective_from 必须是 YYYY-MM-DD。", str(history.get("effective_from") or "<empty>")))
        for key in ("config_version", "chain_version"):
            if not str(history.get(key) or "").strip():
                issues.append(_issue(f"DOMAIN_{key.upper()}_MISSING", f"history.{key} 不能为空。"))

    _validate_v2_scoring_overrides(yaml_data, issues, required=True)

    expected_chain_ref = f"chains/{normalized_id}.json"
    chain_refs = yaml_data.get("chains")
    if not isinstance(chain_refs, list) or expected_chain_ref not in [str(item).replace("\\", "/") for item in chain_refs]:
        issues.append(_issue("CHAIN_REFERENCE_INVALID", "YAML 必须引用同 ID 的标准产业链 JSON。", expected_chain_ref))

    if str(chain_data.get("chain_id") or "").strip() != normalized_id:
        issues.append(_issue("CHAIN_ID_MISMATCH", "chain_id 必须与领域 ID 一致。", f"期望 {normalized_id}，实际为 {chain_data.get('chain_id') or '<empty>'}"))
    layers = chain_data.get("layers")
    if not isinstance(layers, list):
        issues.append(_issue("CHAIN_SCHEMA_INVALID", "产业链 JSON 必须使用标准 layers 结构。"))
        return {"passed": False, "issues": issues, "metrics": metrics, "normalized_domain_yaml": None, "normalized_chain_json": None}
    if not any(
        isinstance(layer, dict)
        and any(isinstance(node, dict) for node in layer.get("nodes") or [])
        for layer in layers
    ):
        issues.append(_issue("CHAIN_LAYERS_EMPTY", "产业链 layers 不能为空，至少需要一个有效节点。"))

    nodes = _iter_layer_nodes(chain_data)
    raw_nodes = {node['id']:node for layer in chain_data.get('layers',[]) for node in layer.get('nodes',[])}
    from app.object_graph.creation import NodeIdentityInput, StockProfileInput

    for node in nodes:
        try:
            identity = NodeIdentityInput.model_validate(node.get("object_identity"))
            if identity.proposal is not None:
                if node.get('description') and node['description'] != identity.proposal.definition:
                    issues.append(_issue('OBJECT_DEFINITION_CONFLICT', '节点描述必须由唯一主定义生成，补充资料请放入profile_materials。', str(node.get('id'))))
                else:
                    node['description'] = identity.proposal.definition
                    raw_nodes[node['id']]['description'] = identity.proposal.definition
        except ValidationError as exc:
            issues.append(_issue("OBJECT_IDENTITY_INPUT_INVALID", "节点必须提供结构化身份提案、领域研究视角及有效对象的业务资料。",
                                 f"{node.get('id')}: {exc.errors(include_input=False, include_url=False)}"))
    stock_profiles = chain_data.get("stock_profiles")
    supplied_symbols: set[str] = set()
    if not isinstance(stock_profiles, list):
        issues.append(_issue("STOCK_PROFILE_INPUT_INVALID", "产业链顶层必须提供 stock_profiles 数组，逐一记录映射证券的自身业务资料。"))
    else:
        for index, value in enumerate(stock_profiles):
            try:
                profile = StockProfileInput.model_validate(value)
                if profile.symbol.split(".")[0] in supplied_symbols:
                    raise ValueError("duplicate_stock_profile")
                supplied_symbols.add(profile.symbol.split(".")[0])
            except (ValidationError, ValueError) as exc:
                detail = str(exc) if not isinstance(exc, ValidationError) else str(exc.errors(include_input=False, include_url=False))
                missing_material = 'stock_business_materials_missing' in detail
                if missing_material:
                    supplied_symbols.add(value['symbol'].split('.')[0])
                issues.append(_issue("STOCK_PROFILE_MATERIALS_MISSING" if missing_material else "STOCK_PROFILE_INPUT_INVALID",
                                     "个股自身业务资料缺失，不能以缺口说明代替。" if missing_material else "个股自身画像资料结构不完整或证券重复。",
                                     f"stock_profiles[{index}]: {detail}"))
        mapped_symbols = {str(ticker).split(".")[0] for node in nodes for ticker in node.get("a_share_tickers") or []}
        if supplied_symbols != mapped_symbols:
            issues.append(_issue("STOCK_PROFILE_COVERAGE_INVALID", "个股自身画像资料必须与产业链显式证券映射一一对应。",
                                 f"missing={sorted(mapped_symbols - supplied_symbols)}; extra={sorted(supplied_symbols - mapped_symbols)}"))
    root_nodes = [node for node in nodes if node["_layer"] == 0]
    subchains = [node for node in nodes if node["_layer"] == 1]
    details = [node for node in nodes if node["_layer"] >= 2]
    node_ids = {str(node.get("id") or "").strip() for node in nodes if str(node.get("id") or "").strip()}
    catalyst_calendar = yaml_data.get("catalyst_calendar")
    if isinstance(catalyst_calendar, list):
        for event in catalyst_calendar:
            if not isinstance(event, dict):
                continue
            event_name = str(event.get("name") or event.get("event") or "<unnamed>").strip()
            for related_node in event.get("related_nodes") or []:
                related_id = str(related_node or "").strip()
                if related_id and related_id not in node_ids:
                    issues.append(
                        _issue(
                            "CATALYST_NODE_REFERENCE_INVALID",
                            "催化日历引用了不存在的产业链节点。",
                            f"{event_name}: {related_id}",
                        )
                    )
    mapping_errors: list[str] = []
    mapping_scope_errors: list[str] = []
    for node in nodes:
        node_id = str(node.get("id") or node.get("name") or "<unknown>").strip()
        supply = node.get('supply_data')
        if isinstance(supply, dict):
            for key, value in supply.items():
                if key == 'sanctions_risk' and type(value) is bool:
                    continue
                minimum = {'expansion_cycle_months': 0, 'price_change_6m': -100,
                           'domestic_substitution_rate': 0, 'supplier_concentration': 0}.get(key)
                maximum = 100 if key in {'domestic_substitution_rate', 'supplier_concentration'} else None
                if (key in {'notes', 'evidence_status'} or key == 'sanctions_risk'
                        or type(value) not in (int, float) or not math.isfinite(value)
                        or (minimum is not None and value < minimum)
                        or (maximum is not None and value > maximum)):
                    issues.append(_issue('SUPPLY_DATA_VALUE_INVALID',
                        '供给指标必须为有限数值；百分数0—100刻度、月份非负；sanctions_risk只接受布尔值，出处放在节点外层。', f'{node_id}: {key}'))
        if isinstance(supply, dict) and supply and node.get('evidence_status') != 'proxy':
            issues.append(_issue("SUPPLY_DATA_PROXY_LABEL_MISSING",
                                 "生成配置中的供给估计必须在节点 evidence_status 填写 proxy；来源事实通过数据源流程入库。",
                                 node_id))
        if not node_id or not str(node.get("name") or "").strip():
            mapping_errors.append(f"{node_id or '<unknown>'}: node id/name is required")
        parent = str(node.get("parent") or "").strip()
        if node["_layer"] > 0 and (not parent or parent not in node_ids):
            mapping_errors.append(f"{node_id}: parent 不存在")
        for child in node.get("children") or []:
            if str(child or "").strip() and str(child).strip() not in node_ids:
                mapping_errors.append(f"{node_id}: child {child} 不存在")
        stocks = node.get("stocks") if isinstance(node.get("stocks"), dict) else {}
        tickers = [str(item or "").strip() for item in node.get("a_share_tickers") or [] if str(item or "").strip()]
        names = [str(item or "").strip() for item in stocks.get("a_share") or [] if str(item or "").strip()]
        if tickers and (not all(re.fullmatch(r"\d{6}", item) for item in tickers) or len(names) != len(tickers) or any(re.fullmatch(r"\d{6}", item) for item in names)):
            mapping_errors.append(f"{node_id}: A 股必须是等长的代码+公司名映射")

    for detail in details:
        node_id = str(detail.get("id") or detail.get("name") or "<unknown>").strip()
        scope = resolve_mapping_scope(detail)
        if not scope:
            mapping_scope_errors.append(f"{node_id}: 必须声明 mapping_scope")
        elif scope not in MAPPING_SCOPE_VALUES:
            mapping_scope_errors.append(f"{node_id}: 不支持的 mapping_scope：{scope}")
        elif scope != MAPPING_SCOPE_A_SHARE:
            stocks = detail.get("stocks") if isinstance(detail.get("stocks"), dict) else {}
            if stocks.get("a_share") or detail.get("a_share_tickers"):
                mapping_scope_errors.append(f"{node_id}: 参考节点不得填写 stocks.a_share 或 a_share_tickers")
            if not has_reference_evidence(detail, scope):
                mapping_scope_errors.append(f"{node_id}: 参考节点缺少与 scope 对应的参考证据")

    mapping_required_details = [node for node in details if resolve_mapping_scope(node) == MAPPING_SCOPE_A_SHARE]
    mapped_details = [node for node in mapping_required_details if _is_complete_mapping(node)]
    supplied_details = [node for node in details if _has_supply_data(node)]
    scope_counts = {scope: 0 for scope in MAPPING_SCOPE_VALUES}
    for detail in details:
        scope = resolve_mapping_scope(detail)
        if scope in scope_counts:
            scope_counts[scope] += 1
    metrics.update({
        "schema": "layers",
        "node_count": len(nodes),
        "root_count": len(root_nodes),
        "subchain_count": len(subchains),
        "detail_node_count": len(details),
        "ticker_count": len({item for node in nodes for item in node.get("a_share_tickers") or [] if re.fullmatch(r"\d{6}", str(item).strip())}),
        "mapping_scope_error_count": len(mapping_scope_errors),
        "mapping_scope_counts": scope_counts,
        "mapping_required_detail_node_count": len(mapping_required_details),
        "reference_only_detail_node_count": len(details) - len(mapping_required_details),
        "reference_only_nodes": [
            str(node.get("id") or node.get("name") or "<unknown>")
            for node in details
            if resolve_mapping_scope(node) != MAPPING_SCOPE_A_SHARE
        ],
        "mapped_detail_node_count": len(mapped_details),
        "supply_detail_node_count": len(supplied_details),
        "mapping_coverage_pct": round(len(mapped_details) / len(mapping_required_details) * 100, 1) if mapping_required_details else 0.0,
        "supply_coverage_pct": round(len(supplied_details) / len(details) * 100, 1) if details else 0.0,
        "mapping_error_count": len(mapping_errors),
    })
    if len(root_nodes) != 1:
        issues.append(_issue("ROOT_COUNT_INVALID", "产业链必须且只能有一个 layer 0 根节点。", str(len(root_nodes))))
    if len(subchains) < MIN_SUBCHAINS:
        issues.append(_issue("SUBCHAIN_COUNT_TOO_FEW", "一级子产业链数量不足。", f"至少 {MIN_SUBCHAINS} 条，当前 {len(subchains)} 条"))
    if len(nodes) < MIN_TOTAL_NODES:
        issues.append(_issue("TOO_FEW_NODES", "产业链总节点数不足。", f"至少 {MIN_TOTAL_NODES} 个，当前 {len(nodes)} 个"))
    if len(details) < MIN_DETAIL_NODES:
        issues.append(_issue("TOO_FEW_DETAIL_NODES", "细分环节数量不足。", f"至少 {MIN_DETAIL_NODES} 个，当前 {len(details)} 个"))
    if metrics["ticker_count"] < MIN_TICKERS:
        issues.append(_issue("A_SHARE_MAPPING_TOO_FEW", "A 股映射数量不足。", f"至少 {MIN_TICKERS} 个，当前 {metrics['ticker_count']} 个"))
    if metrics["mapping_coverage_pct"] < MIN_MAPPING_COVERAGE:
        issues.append(_issue("A_SHARE_MAPPING_COVERAGE_LOW", "细分环节 A 股映射覆盖率不足。", f"至少 {MIN_MAPPING_COVERAGE:.0f}%，当前 {metrics['mapping_coverage_pct']:.1f}%"))
    if metrics["supply_coverage_pct"] < MIN_SUPPLY_COVERAGE:
        issues.append(_issue("SUPPLY_DATA_COVERAGE_LOW", "细分环节供给数据覆盖率不足。", f"至少 {MIN_SUPPLY_COVERAGE:.0f}%，当前 {metrics['supply_coverage_pct']:.1f}%"))
    for detail in mapping_errors[:20]:
        issues.append(_issue("NODE_MAPPING_INVALID", "产业链节点结构或 A 股映射不规范。", detail))
    for detail in mapping_scope_errors[:20]:
        issues.append(_issue("MAPPING_SCOPE_INVALID", "产业链节点的映射范围不规范。", detail))

    if not issues:
        issues.extend(_stock_registry_issues(nodes, stock_profiles))

    normalized_yaml = dict(yaml_data)
    normalized_yaml["chains"] = [expected_chain_ref]
    normalized_chain = {key: value for key, value in chain_data.items() if key != "_layer"}
    return {
        "passed": not issues,
        "issues": issues,
        "metrics": metrics,
        "normalized_domain_yaml": yaml.safe_dump(normalized_yaml, allow_unicode=True, sort_keys=False),
        "normalized_chain_json": json.dumps(normalized_chain, ensure_ascii=False, indent=2),
    }


def save_domain_draft(
    domain_id: str,
    domain_yaml: str,
    chain_json: str,
    *,
    overwrite: bool = False,
    creation_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = validate_domain_draft(domain_id, domain_yaml, chain_json, creation_context=creation_context)
    if not result["passed"]:
        return result | {"saved": False}

    root = get_project_root()
    config_path = root / "config" / "domains" / f"{domain_id}.yaml"
    chain_path = root / "config" / "chains" / f"{domain_id}.json"
    try:
        with _SAVE_LOCK:
            _write_domain_pair(
                root, config_path, chain_path, result["normalized_domain_yaml"],
                result["normalized_chain_json"] + "\n", overwrite=overwrite,
            )
    except FileExistsError:
        result["issues"].append(_issue("DOMAIN_ALREADY_EXISTS", "同 ID 配置已存在；如需覆盖请显式勾选覆盖。"))
        result["passed"] = False
        return result | {"saved": False}
    except OSError as exc:
        result["issues"].append(_issue("DOMAIN_FILES_WRITE_FAILED", "领域配置未保存成功；请检查文件写入错误。", str(exc)))
        result["passed"] = False
        return result | {"saved": False}
    return result | {"saved": True, "domain_id": domain_id, "config_path": str(config_path), "chain_path": str(chain_path)}


def _write_domain_pair(
    root: Path,
    config_path: Path,
    chain_path: Path,
    config_content: str,
    chain_content: str,
    *,
    overwrite: bool,
) -> None:
    """Stage both files and restore previous bytes on a handled write failure.

    This is not a crash-atomic transaction across two filesystem entries.
    """
    targets = (config_path, chain_path)
    if not overwrite and any(target.exists() for target in targets):
        raise FileExistsError("domain configuration target already exists")
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
    temporary_root = root / "_tmp" / "domain-save"
    temporary_root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="pair-", dir=temporary_root))
    keep_recovery = False
    try:
        originals = [target.read_bytes() if target.exists() else None for target in targets]
        pending: list[Path] = []
        for index, content in enumerate((config_content, chain_content)):
            path = staging / f"new-{index}"
            with path.open("w", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            pending.append(path)
            if originals[index] is not None:
                with (staging / f"old-{index}").open("wb") as stream:
                    stream.write(originals[index])
                    stream.flush()
                    os.fsync(stream.fileno())
        installed: list[int] = []
        try:
            for index, target in enumerate(targets):
                if not overwrite and target.exists():
                    raise FileExistsError("domain configuration target already exists")
                os.replace(pending[index], target)
                installed.append(index)
        except OSError as exc:
            failures: list[str] = []
            for index in reversed(installed):
                try:
                    if originals[index] is None:
                        targets[index].unlink()
                    else:
                        os.replace(staging / f"old-{index}", targets[index])
                except OSError as rollback:
                    failures.append(str(rollback))
            if failures:
                keep_recovery = True
                raise OSError(f"domain_pair_rollback_failed; recovery={staging}: {'; '.join(failures)}; original: {exc}") from exc
            raise
    finally:
        if not keep_recovery:
            shutil.rmtree(staging)
