"""估值引擎单元测试"""
from core.stock.valuation_engine import (
    pe_percentile_valuation, peg_valuation, peer_valuation,
    profit_elasticity_scenario, comprehensive_valuation
)


class TestPEPercentile:
    def test_mid_range(self):
        hist = [20, 22, 25, 28, 30, 32, 35, 38, 40, 42, 45, 48, 50]
        r = pe_percentile_valuation(32, hist)
        assert 30 < r['percentile'] < 60
        assert r['zone'] in ('fair', 'fair_low', 'fair_high')

    def test_undervalued_at_bottom(self):
        hist = [30, 35, 40, 45, 50]
        r = pe_percentile_valuation(28, hist)
        assert r['zone'] == 'undervalued'
        assert r['percentile'] < 20

    def test_overvalued_at_top(self):
        hist = [30, 35, 40, 45, 50]
        r = pe_percentile_valuation(55, hist)
        assert r['zone'] == 'overvalued'
        assert r['percentile'] > 80


class TestPEG:
    def test_growth_discount(self):
        r = peg_valuation(30, 50)
        assert r['peg'] == 0.6
        assert r['zone'] in ('undervalued', 'fair_low')

    def test_negative_growth(self):
        r = peg_valuation(30, -5)
        assert r['zone'] == 'overvalued'
        assert r['peg'] is None


class TestPeer:
    def test_discount_to_peers(self):
        r = peer_valuation(20, 30)
        assert r['ratio'] < 1.0
        assert r['zone'] in ('undervalued', 'fair_low')

    def test_premium_to_peers(self):
        r = peer_valuation(50, 30)
        assert r['ratio'] > 1.5


class TestElasticity:
    def test_high_elasticity(self):
        r = profit_elasticity_scenario(100, 25, 0.30, 0.10)
        assert len(r['scenarios']) == 4
        # 乐观情景: +30%价格 → 利润弹性 = 30% * 0.3 * (1/0.1) = 90%
        optimistic = [s for s in r['scenarios'] if s['label'] == '乐观'][0]
        assert optimistic['profit_elasticity_pct'] > 50


class TestComprehensive:
    def test_returns_final_zone(self):
        hist = [20, 22, 25, 28, 30, 32, 35, 38, 40]
        r = comprehensive_valuation(32, hist, 150, 25)
        assert r['final_zone'] in ('undervalued', 'fair_low', 'fair', 'fair_high', 'overvalued')
        assert len(r['zone_votes']) == 5
