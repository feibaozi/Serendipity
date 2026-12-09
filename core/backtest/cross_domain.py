"""跨领域相关性矩阵 —— 多领域策略收益的相关性分析"""
import pandas as pd
import numpy as np

def compute_cross_domain_correlation(domain_returns: dict) -> dict:
    """计算领域间收益相关性矩阵。
    domain_returns: {'solar_pv': [0.05, -0.02, ...], 'minor_metals_all': [0.01, 0.03, ...]}
    """
    domains = list(domain_returns.keys())
    if len(domains) < 2: return {'matrix': {}, 'suggestions': []}
    n = len(domains)
    matrix = [[1.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            try:
                corr = round(np.corrcoef(domain_returns[domains[i]], domain_returns[domains[j]])[0, 1], 3)
            except Exception:
                corr = 0
            matrix[i][j] = corr
            matrix[j][i] = corr
    suggestions = []
    for i in range(n):
        for j in range(i + 1, n):
            if matrix[i][j] < 0.2:
                suggestions.append(f'{domains[i]} + {domains[j]}: excellent diversification (r={matrix[i][j]:.2f})')
    return {'matrix': {domains[i]: {domains[j]: matrix[i][j] for j in range(n)} for i in range(n)}, 'suggestions': suggestions[:3]}
