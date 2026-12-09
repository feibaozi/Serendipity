"""领域配置质量评分 (DCQS) —— 量化每个领域模板的有效性"""
import numpy as np
from scipy.stats import spearmanr

def compute_dcqs(bottleneck_scores: list, actual_returns: list, quantile_spread: float, data_coverage: float, signal_stability: float) -> dict:
    """计算领域配置质量总分(0-100)"""
    rho, _ = spearmanr(bottleneck_scores, actual_returns) if len(bottleneck_scores) > 5 else (0, 1)
    bv_score = max(0, min(40, rho * 50 + 10)) if rho > 0 else max(0, min(40, 5))
    qm_score = max(0, min(35, quantile_spread * 35))
    dc_score = max(0, min(15, data_coverage * 15))
    ss_score = max(0, min(10, signal_stability * 10))
    total = round(bv_score + qm_score + dc_score + ss_score, 1)
    verdict = 'excellent' if total >= 80 else ('good' if total >= 60 else ('fair' if total >= 40 else 'poor'))
    return {'dcqs_total': total, 'verdict': verdict, 'bottleneck_validity': round(bv_score, 1),
            'quantile_monotonicity': round(qm_score, 1), 'data_coverage': round(dc_score, 1),
            'signal_stability': round(ss_score, 1)}
