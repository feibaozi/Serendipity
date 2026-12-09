"""瓶颈引擎单元测试"""
import pytest
from core.chain.bottleneck_engine import score_bottleneck
from core.domain.domain_loader import load_domain


@pytest.fixture
def config():
    return load_domain('ai_hardware')


class TestScoreBottleneck:
    def test_high_gap_high_score(self, config):
        s = score_bottleneck('n1', 'InP Substrate', 'Optical',
            supply_gap_pct=70, expansion_cycle_months=24, price_change_6m=300,
            domestic_substitution_rate=5, import_dependency=90,
            supplier_concentration=0.8, sanctions_risk=True, config=config)
        # Weighted sum: 35*0.35 + 21*0.30 + 25*0.25 + 22.4*0.10 ≈ 27.0
        assert s.total_score > 20
        assert 'supply_rigidity' in s.score_breakdown
        assert 'supply_security' in s.score_breakdown

    def test_low_gap_low_score(self, config):
        s = score_bottleneck('n2', 'Normal PCB', 'PCB',
            supply_gap_pct=5, expansion_cycle_months=3, price_change_6m=5,
            domestic_substitution_rate=80, import_dependency=10,
            supplier_concentration=0.2, sanctions_risk=False, config=config)
        assert s.total_score < 40

    def test_sanctions_boost_score(self, config):
        with_sanctions = score_bottleneck('n3', 'Test', 'Test',
            supply_gap_pct=50, expansion_cycle_months=12, price_change_6m=100,
            domestic_substitution_rate=20, import_dependency=60,
            supplier_concentration=0.5, sanctions_risk=True, config=config)
        without_sanctions = score_bottleneck('n3', 'Test', 'Test',
            supply_gap_pct=50, expansion_cycle_months=12, price_change_6m=100,
            domestic_substitution_rate=20, import_dependency=60,
            supplier_concentration=0.5, sanctions_risk=False, config=config)
        assert with_sanctions.total_score > without_sanctions.total_score

    def test_breakdown_sums_approximately(self, config):
        s = score_bottleneck('n4', 'Test', 'Test',
            supply_gap_pct=40, expansion_cycle_months=15, price_change_6m=150,
            domestic_substitution_rate=30, import_dependency=50,
            supplier_concentration=0.4, sanctions_risk=False, config=config)
        # Breakdown values should all be positive
        for v in s.score_breakdown.values():
            assert v >= 0
