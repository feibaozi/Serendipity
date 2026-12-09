"""机会排序引擎 —— 综合瓶颈分+时间窗口+利润弹性+确定性"""
from typing import List

def rank_opportunities(bottleneck_scores: List[dict], timing_scores: List[float] = None, elasticity_scores: List[float] = None, certainty_scores: List[float] = None) -> List[dict]:
    """对瓶颈环节进行机会排序。每个输入list长度应相等，对应同一组节点。"""
    n = len(bottleneck_scores)
    if timing_scores is None: timing_scores = [0.5] * n
    if elasticity_scores is None: elasticity_scores = [0.5] * n
    if certainty_scores is None: certainty_scores = [0.5] * n
    results = []
    for i in range(n):
        total = (bottleneck_scores[i] * 0.40 + timing_scores[i] * 0.25 + elasticity_scores[i] * 0.20 + certainty_scores[i] * 0.15)
        results.append({'node': f'node_{i}', 'bottleneck_score': bottleneck_scores[i], 'timing_score': timing_scores[i], 'elasticity_score': elasticity_scores[i], 'certainty_score': certainty_scores[i], 'opportunity_score': round(total, 1)})
    return sorted(results, key=lambda r: r['opportunity_score'], reverse=True)
