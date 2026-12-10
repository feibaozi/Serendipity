import copy
import json
from importlib import import_module, util

import pytest

from app.object_graph.market_drivers import load_catalog


def module():
    return import_module('app.news_policy.market_drivers')


def packet():
    driver = next(d for d in load_catalog().drivers if d.key == 'pboc')
    news = {'news_id': 'test-news', 'published_at': '2026-09-07T09:00:00+08:00',
            'source': 'local fixture', 'material_kind': 'summary',
            'spans': {'s0': 'Policy guidance', 's1': 'Policy guidance may lower financing costs but signals growth concerns.'}}
    return module().make_packet(news, driver, 'obj_test')


def answer():
    return {'impacts': [
        {'outcome': 'Financing expectations may improve', 'direction': 'positive', 'markets': ['CN_A'],
         'mechanism': 'Financing channel', 'conditions': ['If guidance is implemented'],
         'news_refs': ['s1'], 'horizon': 'Near term, conditional'},
        {'outcome': 'Growth concerns may increase', 'direction': 'negative', 'markets': ['CN_A'],
         'mechanism': 'Expectations channel', 'conditions': ['If interpreted as weak demand'],
         'news_refs': ['s1'], 'horizon': 'Uncertain'}], 'limitations': ['Fixture only']}


def test_driver_reading_contract_exists():
    assert util.find_spec('app.news_policy.market_drivers') is not None


def test_shared_prompt_defines_exposure_absence_and_conditional_admission():
    contract = module()
    assert contract.PROMPT_VERSION == 'market_driver_impact_v3'
    assert contract.SCHEMA_VERSION == 'market_driver_impact_schema_v1'
    for rule in ('实际风险暴露', 'GLOBAL_EQUITY', '未披露', '不等于市场没有反应',
                 '具体触发', '量化实现数据', 'neutral'):
        assert rule in contract.PROMPT
    assert packet()['prompt_version'] == contract.PROMPT_VERSION


def test_opposing_effects_keep_scope_and_original_references_without_ab_or_score():
    p = packet()
    before = copy.deepcopy(p)
    result = module().validate_answer(json.dumps(answer()), p)
    assert [i.direction for i in result.impacts] == ['positive', 'negative']
    assert p == before
    assert 'score' not in result.model_dump() and 'a' not in result.model_dump()
    assert p['driver']['object_id'] == 'obj_test'
    assert p['news']['spans']['s1'].startswith('Policy guidance')


@pytest.mark.parametrize('change', ['score', 'ab', 'unknown_ref', 'unknown_market', 'duplicate_ref', 'empty_outcome', 'duplicate_key'])
def test_invalid_market_answer_is_rejected(change):
    value = answer()
    if change == 'score':
        value['score'] = 100
    elif change == 'ab':
        value['a'] = 'satisfied'
    elif change == 'unknown_ref':
        value['impacts'][0]['news_refs'] = ['invented']
    elif change == 'unknown_market':
        value['impacts'][0]['markets'] = ['US_EQUITY']
    elif change == 'duplicate_ref':
        value['impacts'][0]['news_refs'] = ['s1', 's1']
    elif change == 'empty_outcome':
        value['impacts'][0]['outcome'] = ' '
    raw = json.dumps(value)
    if change == 'duplicate_key':
        raw = raw[:-1] + ',"limitations":[]}'
    with pytest.raises(ValueError):
        module().validate_answer(raw, packet())


def test_unrelated_mention_may_produce_no_shared_impacts():
    assert not module().validate_answer('{"impacts":[],"limitations":[]}', packet()).impacts


def test_missing_source_is_an_input_error_not_a_negative_judgement():
    p = packet()
    driver = next(d for d in load_catalog().drivers if d.key == 'pboc')
    p['news']['spans'] = {}
    with pytest.raises(ValueError):
        module().make_packet(p['news'], driver, 'obj_test')


def test_source_whitespace_is_preserved_exactly():
    p = packet()
    original = '  Policy guidance.\n'
    p['news']['spans']['s1'] = original
    driver = next(d for d in load_catalog().drivers if d.key == 'pboc')
    rebuilt = module().make_packet(p['news'], driver, 'obj_test')
    assert rebuilt['news']['spans']['s1'] == original
