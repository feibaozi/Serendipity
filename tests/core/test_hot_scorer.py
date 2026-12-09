"""题材热度引擎单元测试"""
import pytest
import pandas as pd
from datetime import date
from core.theme.hot_scorer import score_theme, score_all, compute_consecutive_days
from core.domain.domain_loader import load_domain


@pytest.fixture
def config():
    return load_domain('ai_hardware')


class TestScoreTheme:
    def test_high_limit_up_gives_high_score(self, config):
        """10只涨停应该给高分"""
        sector = pd.DataFrame([{'date': '2026-06-24', 'theme_name': 'CPO', 'pct_change': 5.0, 'volume': 500, 'volume_ratio': 10.0, 'limit_up_count': 10, 'capital_net_flow': 60}])
        anomaly = pd.DataFrame([{'event_type': 'limit_up_anomaly', 'theme_name': 'CPO', 'severity': 'P1'}])
        capital = pd.DataFrame([{'theme_name': 'CPO', 'capital_net_flow': 60}])
        s = score_theme('CPO', sector, anomaly, capital, config)
        assert s.total_score > 50
        assert s.score_limit_up > 20
        assert s.lifecycle_stage in ('budding', 'surging', 'diffusing', 'receding')

    def test_zero_limit_up_gives_low_score(self, config):
        """0只涨停应该给低分"""
        sector = pd.DataFrame([{'date': '2026-06-24', 'theme_name': 'DEAD', 'pct_change': 0.1, 'volume': 10, 'volume_ratio': 1.0, 'limit_up_count': 0, 'capital_net_flow': 0}])
        anomaly = pd.DataFrame()
        capital = pd.DataFrame([{'theme_name': 'DEAD', 'capital_net_flow': 0}])
        s = score_theme('DEAD', sector, anomaly, capital, config)
        assert s.total_score < 40

    def test_surging_when_high_score(self, config):
        """分数>80应该是主升期（需要足够天数累积连续性得分）"""
        # Build 30+ days of data to max continuity score
        rows = []
        for i in range(35):
            rows.append({'date': f'2026-{(6*30+i)//30:02d}-{(6*30+i)%30+1:02d}', 'theme_name': 'HOT',
                         'pct_change': 8.0, 'volume': 800, 'volume_ratio': 12.0, 'limit_up_count': 15, 'capital_net_flow': 80})
        sector = pd.DataFrame(rows)
        anomaly = pd.DataFrame([{'event_type': 'limit_up_anomaly', 'theme_name': 'HOT', 'severity': 'P1'}])
        capital = pd.DataFrame([{'theme_name': 'HOT', 'capital_net_flow': 80}])
        s = score_theme('HOT', sector, anomaly, capital, config)
        assert s.lifecycle_stage == 'surging'


class TestScoreAll:
    def test_returns_sorted_by_score(self, config):
        sector = pd.DataFrame([
            {'date': '2026-06-24', 'theme_name': 'A', 'pct_change': 3, 'volume': 300, 'volume_ratio': 6, 'limit_up_count': 12, 'capital_net_flow': 50},
            {'date': '2026-06-24', 'theme_name': 'B', 'pct_change': 1, 'volume': 100, 'volume_ratio': 2, 'limit_up_count': 2, 'capital_net_flow': 5},
        ])
        anomaly = pd.DataFrame()
        capital = pd.DataFrame([
            {'theme_name': 'A', 'capital_net_flow': 50},
            {'theme_name': 'B', 'capital_net_flow': 5},
        ])
        scores = score_all(date.today(), 'ai_hardware', sector, anomaly, capital, config)
        assert len(scores) == 2
        assert scores[0].total_score >= scores[1].total_score


class TestConsecutiveDays:
    def test_empty_returns_zero(self):
        assert compute_consecutive_days('X', pd.DataFrame()) == 0

    def test_continuous_days(self):
        hist = pd.DataFrame([
            {'date': '2026-06-24', 'theme_name': 'CPO', 'total_score': 88},
            {'date': '2026-06-23', 'theme_name': 'CPO', 'total_score': 85},
            {'date': '2026-06-22', 'theme_name': 'CPO', 'total_score': 82},
        ])
        assert compute_consecutive_days('CPO', hist) == 3
