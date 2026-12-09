from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.usefixtures('creation_stock_registry')

from app.domains.configuration import validate_domain_draft
from test_domain_configuration import _draft


@pytest.mark.parametrize("mutation,code", [
    (lambda chain: chain.pop("stock_profiles"), "STOCK_PROFILE_INPUT_INVALID"),
    (lambda chain: chain["stock_profiles"].pop(), "STOCK_PROFILE_COVERAGE_INVALID"),
    (lambda chain: chain["stock_profiles"][0].update(profile_materials=[]), "STOCK_PROFILE_INPUT_INVALID"),
    (lambda chain: chain["stock_profiles"][0].update(profile_materials=["资料缺口：上下文仅提供公司名称与代码，未提供公司自身业务资料。"]), "STOCK_PROFILE_MATERIALS_MISSING"),
    (lambda chain: chain["stock_profiles"].append(dict(chain["stock_profiles"][0])), "STOCK_PROFILE_INPUT_INVALID"),
    (lambda chain: chain["stock_profiles"][0].update(symbol="010101"), "STOCK_PROFILE_INPUT_INVALID"),
    (lambda chain: chain["stock_profiles"][0].update(symbol="999999.SH"), "STOCK_PROFILE_COVERAGE_INVALID"),
    (lambda chain: chain["stock_profiles"][0].update(object_id="invented"), "STOCK_PROFILE_INPUT_INVALID"),
])
def test_stock_material_contract_rejects_incomplete_or_forged_input(mutation, code):
    yaml_text, chain_text = _draft()
    chain = json.loads(chain_text)
    mutation(chain)
    result = validate_domain_draft("demo_domain", yaml_text, json.dumps(chain))
    assert not result["passed"]
    assert code in {issue["code"] for issue in result["issues"]}


def test_multiple_nodes_mapping_one_stock_only_require_one_profile():
    yaml_text, chain_text = _draft()
    chain = json.loads(chain_text)
    nodes = chain["layers"][2]["nodes"]
    nodes[1]["a_share_tickers"] = nodes[0]["a_share_tickers"]
    nodes[1]["stocks"] = nodes[0]["stocks"]
    del chain["stock_profiles"][1]
    assert validate_domain_draft("demo_domain", yaml_text, json.dumps(chain))["passed"]


def test_unknown_qualification_does_not_erase_actual_business_material():
    from app.object_graph.creation import StockProfileInput
    profile = StockProfileInput(symbol='010101.SZ', profile_materials=[
        '公司主营服务器研发和销售；具体客户、订单与收入占比未知。'])
    assert len(profile.profile_materials) == 1
