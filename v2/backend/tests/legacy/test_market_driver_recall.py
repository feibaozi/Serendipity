from importlib import import_module

from app.news_policy.event_profile import make_material
from app.object_graph.market_drivers import load_catalog


def propose(text):
    material = make_material({'news_id':'fixture','title':text,'summary':'','content':'',
        'source_id':'fixture','published_at':'2026-09-01T09:00:00+08:00'})
    return import_module('app.news_policy.recall').propose_market_drivers(material, load_catalog())


def test_thirty_year_yield_recall_does_not_merge_ten_year_identity():
    result = propose('美国30年期国债收益率一度升破5.7%。')
    assert [p['driver_key'] for p in result['proposals']] == ['us_30y']
    assert result['coverage_complete'] is False
    assert result['proposals'][0]['evidence'][0]['text'] == '美国30年期国债收益率'


def test_empty_mentions_are_not_negative_judgments_or_complete_coverage():
    result = propose('公司签署服务器销售合同。')
    assert result['proposals'] == [] and result['coverage_complete'] is False


def test_union_keeps_multiple_roles_without_scores_or_ranking_cutoff():
    result = propose('中国人民银行关注人民币汇率和铜价；布伦特上涨。')
    assert {p['driver_key'] for p in result['proposals']} == {'pboc','usd_cny','refined_copper','brent_futures'}
    assert all('score' not in p and p['decision'] == 'proposal_only' for p in result['proposals'])


def test_ascii_aliases_require_token_boundaries():
    assert not propose('DFFake and BTCCompany are not the named series or asset.')['proposals']
    assert {p['driver_key'] for p in propose('DFF and BTC changed.')['proposals']} == {'us_effective_funds','bitcoin'}
