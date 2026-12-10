import json
from types import SimpleNamespace

import pytest

from test_domain_configuration import _draft

pytestmark = pytest.mark.usefixtures('creation_stock_registry')


def test_supply_metadata_has_one_canonical_location():
    from app.domains.configuration import validate_domain_draft
    yaml, text = _draft()
    chain = json.loads(text)
    node = chain['layers'][2]['nodes'][0]
    node.pop('evidence_status')
    node['notes'] = 'proxy'
    node['supply_data']['evidence_status'] = 'proxy'
    result = validate_domain_draft('demo_domain', yaml, json.dumps(chain))
    assert not result['passed']
    assert 'SUPPLY_DATA_PROXY_LABEL_MISSING' in {i['code'] for i in result['issues']}


@pytest.mark.parametrize('key,value', [
    ('supplier_concentration', 101), ('domestic_substitution_rate', -1),
    ('price_change_6m', -101), ('expansion_cycle_months', -1),
    ('supplier_concentration', True), ('domestic_substitution_rate', '80'),
])
def test_supply_units_reject_invalid_values_without_rescaling(key, value):
    from app.domains.configuration import validate_domain_draft
    yaml, text = _draft()
    chain = json.loads(text)
    chain['layers'][2]['nodes'][0]['supply_data'][key] = value
    result = validate_domain_draft('demo_domain', yaml, json.dumps(chain))
    assert 'SUPPLY_DATA_VALUE_INVALID' in {i['code'] for i in result['issues']}


def test_small_percentage_is_not_assumed_to_be_ratio():
    from app.domains.configuration import validate_domain_draft
    yaml, text = _draft()
    chain = json.loads(text)
    chain['layers'][2]['nodes'][0]['supply_data']['supplier_concentration'] = 0.5
    chain['layers'][2]['nodes'][0]['supply_data']['sanctions_risk'] = False
    result = validate_domain_draft('demo_domain', yaml, json.dumps(chain))
    assert result['passed']
    assert json.loads(result['normalized_chain_json'])['layers'][2]['nodes'][0]['supply_data']['supplier_concentration'] == 0.5


def test_generation_binds_exchange_from_exact_name_and_code_not_model_suffix():
    from app.domains.securities import bind_generated_securities
    _, text = _draft()
    chain = json.loads(text)
    chain['stock_profiles'][0]['symbol'] = '010101.SH'
    bound = bind_generated_securities(chain)
    assert bound['stock_profiles'][0]['symbol'] == '010101.SZ'
    assert chain['stock_profiles'][0]['symbol'] == '010101.SH'
    chain['layers'][2]['nodes'][0]['stocks']['a_share'] = ['wrong company']
    with pytest.raises(ValueError, match='stock_binding'):
        bind_generated_securities(chain)


def test_common_prompts_share_scope_and_unit_contract():
    from app.domains.wizard import _CANONICAL_CHAIN_SCHEMA_RULES
    from app.shared.graph.standards import CHAIN_INPUT_RULES
    from app.shared.llm.prompts.domain_wizard import SYSTEM_PROMPT
    assert CHAIN_INPUT_RULES in _CANONICAL_CHAIN_SCHEMA_RULES
    assert CHAIN_INPUT_RULES in SYSTEM_PROMPT
    assert 'stocks.overseas' in CHAIN_INPUT_RULES
    assert '0-100' in CHAIN_INPUT_RULES


@pytest.mark.parametrize('scope,stocks,suppliers,expected', [
    ('overseas_reference', {}, ['supplier'], False),
    ('overseas_reference', {'overseas': ['supplier']}, [], True),
    ('non_a_share_reference', {}, ['supplier'], True),
    ('non_a_share_reference', {'non_a_share': ['supplier']}, [], True),
])
def test_scope_specific_reference_fields(scope, stocks, suppliers, expected):
    from app.shared.graph.standards import has_reference_evidence
    assert has_reference_evidence({'stocks': stocks, 'key_suppliers': suppliers}, scope) is expected


def test_inline_and_staged_chains_share_security_binding():
    from app.domains.wizard import _validate_extracted_chain
    _, text = _draft()
    chain = json.loads(text)
    chain['stock_profiles'][0]['symbol'] = '010101.SH'
    bound, error = _validate_extracted_chain(json.dumps(chain), 'demo_domain')
    assert not error
    assert json.loads(bound)['stock_profiles'][0]['symbol'] == '010101.SZ'


def test_candidate_export_is_exact_name_only():
    from app.domains.securities import generation_security_candidates
    _, text = _draft()
    chain = json.loads(text)
    chain['layers'] = [chain['layers'][2]]
    chain['layers'][0]['nodes'] = [chain['layers'][0]['nodes'][0]]
    assert generation_security_candidates(chain) == [{'symbol': '010101.SZ', 'name': '示范公司1-1'}]
    chain['layers'][0]['nodes'][0]['stocks']['a_share'] = ['示范公司']
    assert generation_security_candidates(chain) == []


def test_invalid_json_gets_one_format_reply_not_quality_retry():
    from app.domains.wizard import _run_chain_json_stage
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response
    replies = iter(['{"chain_id":"demo_domain",', '{"chain_id":"demo_domain","layers":[{"layer":0,"nodes":[{"id":"root"}]}]}'])
    tasks = []

    def run(task):
        tasks.append(task)
        return {'status': 'success', 'content': next(replies)}

    chain, error, _ = _run_chain_json_stage(
        SimpleNamespace(run_task=run), SimpleNamespace,
        lambda **kwargs: [{'role': 'user', 'content': kwargs['user_message']}],
        extract_json_from_response, 'demo_domain', None, 'generate', 'chain_generation')
    assert chain and not error
    assert len(tasks) == 2
    assert tasks[1].metadata['stage'] == 'chain_generation_format_repair'


def test_transport_error_does_not_trigger_format_reply():
    from app.domains.wizard import _run_chain_json_stage
    tasks = []

    def run(task):
        tasks.append(task)
        return {'status': 'error', 'error_category': 'timeout'}

    chain, error, _ = _run_chain_json_stage(SimpleNamespace(run_task=run), SimpleNamespace,
        lambda **kwargs: [], lambda _: '', 'demo_domain', None, 'generate', 'chain_generation')
    assert not chain and error and len(tasks) == 1
