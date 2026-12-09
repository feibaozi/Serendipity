"""五维评分引擎单元测试"""
import pytest
from datetime import date
from core.stock.five_dim_scorer import score_stock
from core.domain.domain_loader import load_domain


@pytest.fixture
def config():
    return load_domain('ai_hardware')


@pytest.fixture
def perfect_stock_params():
    """S级标的参数"""
    return dict(
        stock_code='300308', stock_name='TestPerfect', theme_name='CPO',
        domain_id='ai_hardware', d=date.today(),
        theme_revenue_pct=90, has_core_customer_cert=True, has_expansion_plan=True, is_top3_in_sector=True,
        revenue_yoy=200, net_profit_yoy=300, gross_margin=50, roe=30,
        operating_cf_ratio=1.5, debt_ratio=20, goodwill_ratio=0, pledge_ratio=0,
        lhb_net_buy_30d=20000, lhb_institution_count=5, north_flow_30d=50000,
        institution_visit_count=15, shareholder_count_change=-40,
        pct_from_ma20=1, volume_trend=2.0,
        monthly_return=5, has_violation_record=False,
        config=None,
    )


class TestScoreStock:
    def test_perfect_stock_s_grade(self, config, perfect_stock_params):
        s = score_stock(**{**perfect_stock_params, 'config': config})
        assert s.total_score >= 80
        assert s.purity_grade == 'S'

    def test_veto_for_high_pledge(self, config, perfect_stock_params):
        s = score_stock(**{**perfect_stock_params, 'pledge_ratio': 85, 'config': config})
        assert s.total_score <= 30  # 一票否决
        assert s.purity_grade == 'C'

    def test_veto_for_high_goodwill(self, config, perfect_stock_params):
        s = score_stock(**{**perfect_stock_params, 'goodwill_ratio': 60, 'config': config})
        assert s.total_score <= 30

    def test_veto_for_extreme_monthly_return(self, config, perfect_stock_params):
        s = score_stock(**{**perfect_stock_params, 'monthly_return': 120, 'config': config})
        assert s.total_score <= 30

    def test_weak_stock_c_grade(self, config):
        s = score_stock(
            '000001', 'Weak', 'None', 'ai_hardware', date.today(),
            5, False, False, False, -10, -20, 15, 2, 0.3, 70, 40, 60,
            0, 0, -5000, 1, 20, 25, 0.5, 80, True, config)
        assert s.total_score < 40  # 各方面都差
        assert s.purity_grade in ('B', 'C')

    def test_dimension_ranges(self, config, perfect_stock_params):
        s = score_stock(**{**perfect_stock_params, 'config': config})
        assert 0 <= s.score_purity <= 25
        assert 0 <= s.score_financial <= 20
        assert 0 <= s.score_capital <= 20
        assert 0 <= s.score_technical <= 20
        assert 0 <= s.score_risk <= 15
