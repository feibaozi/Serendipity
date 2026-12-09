import json

import yaml

from core.domain.domain_creation_gate import DomainCreationGate
from tests.test_domain_wizard import _complete_demo_chain_json


def _yaml(domain_id="demo"):
    return yaml.safe_load(
        f"""
domain:
  id: {domain_id}
  name: 测试领域
  description: 测试描述
  icon: TEST
chains:
  - chains/{domain_id}.json
history:
  effective_from: 2024-09-02
  config_version: domain_config_test_v1
  chain_version: chain_config_test_v1
""".strip()
    )


def test_creation_gate_accepts_standard_layers_chain():
    chain = json.loads(_complete_demo_chain_json())

    result = DomainCreationGate().validate(domain_id="demo", yaml_data=_yaml(), chain_data=chain)

    assert result.passed is True
    assert result.blocking_issues == []
    assert result.metrics["schema"] == "layers"
    assert result.metrics["node_count"] >= 25
    assert result.metrics["subchain_count"] >= 5
    assert result.metrics["ticker_count"] >= 15
    assert result.metrics["graph_subchain_count"] >= 5


def test_creation_gate_rejects_legacy_nodes_schema():
    chain = {
        "chain_id": "demo",
        "chain_name": "旧格式产业链",
        "nodes": [
            {"id": "root", "name": "总链"},
            {"id": "a", "name": "上游", "parent": "root"},
        ],
    }

    result = DomainCreationGate().validate(domain_id="demo", yaml_data=_yaml(), chain_data=chain)
    codes = {issue.code for issue in result.blocking_issues}

    assert result.passed is False
    assert "NON_STANDARD_CHAIN_SCHEMA" in codes
    assert "TOO_FEW_NODES_ERROR" in codes


def test_creation_gate_rejects_missing_mapping_and_supply_data():
    chain = json.loads(_complete_demo_chain_json())
    for node in chain["layers"][2]["nodes"]:
        node.pop("a_share_tickers", None)
        node["stocks"] = {"a_share": []}
        node.pop("supply_data", None)

    result = DomainCreationGate().validate(domain_id="demo", yaml_data=_yaml(), chain_data=chain)
    codes = {issue.code for issue in result.blocking_issues}

    assert result.passed is False
    assert "NO_A_SHARE_MAPPING" in codes
    assert "LOW_A_SHARE_MAPPING_COVERAGE" in codes
    assert "LOW_SUPPLY_DATA_COVERAGE" in codes


def test_creation_gate_rejects_unpaired_a_share_mapping_format():
    chain = json.loads(_complete_demo_chain_json())
    bad_node = chain["layers"][2]["nodes"][0]
    bad_node["stocks"] = {"a_share": ["\u4e2d\u9645\u65ed\u521b", "\u65b0\u6613\u76db"]}
    bad_node["a_share_tickers"] = ["300308", "\u4e2d\u9645\u65ed\u521b"]

    result = DomainCreationGate().validate(domain_id="demo", yaml_data=_yaml(), chain_data=chain)
    codes = {issue.code for issue in result.blocking_issues}

    assert result.passed is False
    assert "A_SHARE_MAPPING_FORMAT_INVALID" in codes
    assert result.metrics["mapping_format_error_count"] >= 1


def test_creation_gate_requires_explicit_mapping_scope():
    chain = json.loads(_complete_demo_chain_json())
    chain["layers"][2]["nodes"][0].pop("mapping_scope")

    result = DomainCreationGate().validate(domain_id="demo", yaml_data=_yaml(), chain_data=chain)
    codes = {issue.code for issue in result.blocking_issues}

    assert result.passed is False
    assert "MAPPING_SCOPE_MISSING" in codes

